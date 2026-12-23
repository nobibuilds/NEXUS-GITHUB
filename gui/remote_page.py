"""NEXUS Remote — the desktop side: settings page, approvals, indicator.

RemoteController lives on the Qt thread (owned by MainWindow). The remote
service calls its listener from server threads; the listener only emits a Qt
signal, so every widget here is created and changed on the Qt thread
(AGENTS.md). Status is gathered off the Qt thread (Tailscale status can take a
moment) and delivered by signal.

Visible by design:
  * an always-on-top banner whenever a phone is connected, saying which phone
    and whether the screen is being viewed, with DISCONNECT ALL;
  * an approval prompt for every new pairing request — a pairing code alone
    never makes a trusted device.
"""
from __future__ import annotations

import threading
import time
from io import BytesIO

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QFont, QGuiApplication, QPixmap
from PyQt6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDialog, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton, QSpinBox, QTabWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from gui.style import px_font
from gui.theme import C


def _qr_pixmap(text: str, size: int = 220) -> QPixmap | None:
    try:
        import qrcode
        qr = qrcode.QRCode(box_size=6, border=2, error_correction=qrcode.constants.ERROR_CORRECT_M)
        qr.add_data(text)
        qr.make(fit=True)
        buf = BytesIO()
        qr.make_image(fill_color="black", back_color="white").save(buf, format="PNG")
        px = QPixmap()
        px.loadFromData(buf.getvalue())
        return px.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
    except Exception:
        return None


def _ago(ts: float) -> str:
    if not ts:
        return "never"
    d = time.time() - ts
    if d < 60:
        return "just now"
    if d < 3600:
        return f"{int(d // 60)} min ago"
    if d < 86400:
        return f"{int(d // 3600)} h ago"
    return time.strftime("%Y-%m-%d", time.localtime(ts))


def _bytes(n) -> str:
    n = float(n or 0)
    for u in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f} {u}"
        n /= 1024
    return f"{n:.1f} TB"


# ── banner ───────────────────────────────────────────────────────────────────

class RemoteBanner(QWidget):
    """Always-on-top strip shown while any phone is connected."""

    def __init__(self, on_disconnect, on_stop_screen):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setStyleSheet(f"QWidget{{background:{C.DEEP};color:{C.WHITE};}}"
                           f"QPushButton{{background:{C.PRI_GHO};color:{C.PRI};border:1px solid {C.BORDER_B};"
                           "border-radius:4px;padding:3px 10px;}"
                           f"QPushButton#danger{{color:{C.RED};border-color:{C.RED};}}")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 5, 8, 5)
        self.dot = QLabel("●")
        self.text = QLabel("")
        self.text.setFont(px_font(12, QFont.Weight.DemiBold))
        self.stop_screen = QPushButton("STOP SCREEN VIEW")
        self.stop_screen.clicked.connect(on_stop_screen)
        b = QPushButton("DISCONNECT ALL")
        b.setObjectName("danger")
        b.clicked.connect(on_disconnect)
        lay.addWidget(self.dot)
        lay.addWidget(self.text, 1)
        lay.addWidget(self.stop_screen)
        lay.addWidget(b)

    def update_state(self, devices: list[str], screen: bool) -> None:
        if not devices and not screen:
            self.hide()
            return
        who = ", ".join(sorted(set(devices))) or "a phone"
        if screen:
            self.dot.setStyleSheet(f"color:{C.RED};")
            self.text.setText(f"NEXUS Remote — your SCREEN is being viewed from {who}")
        else:
            self.dot.setStyleSheet(f"color:{C.GREEN};")
            self.text.setText(f"NEXUS Remote — connected: {who}")
        self.stop_screen.setVisible(screen)
        self.adjustSize()
        scr = QGuiApplication.primaryScreen().availableGeometry()
        w = max(520, self.sizeHint().width())
        self.setGeometry(scr.x() + (scr.width() - w) // 2, scr.y() + 4, w, self.sizeHint().height())
        self.show()
        self.raise_()


# ── controller ───────────────────────────────────────────────────────────────

class RemoteController(QObject):
    event_sig = pyqtSignal(str, object)
    status_sig = pyqtSignal(object)

    def __init__(self, win, service):
        super().__init__(win)
        self.win = win
        self.svc = service
        self.dialog: RemoteDialog | None = None
        self._prompts: dict[str, QMessageBox] = {}
        self.banner = RemoteBanner(self.emergency, self.stop_screen)
        self.event_sig.connect(self._on_event)
        self.status_sig.connect(self._on_status)
        service.listeners.append(lambda e, d: self.event_sig.emit(e, d))
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(2000)
        self._busy = False

    # status polling off the Qt thread
    def refresh(self) -> None:
        if self._busy:
            return
        self._busy = True

        def work():
            try:
                st = self.svc.status()
            except Exception as exc:
                st = {"error": str(exc)}
            self._busy = False
            self.status_sig.emit(st)
        threading.Thread(target=work, daemon=True, name="remote-status").start()

    def _on_status(self, st: dict) -> None:
        conn = [s.get("device_name", "") for s in st.get("sessions", []) if s.get("ws")]
        self.banner.update_state(conn, bool((st.get("screen") or {}).get("active")))
        for req in st.get("pending", []):
            if req["id"] not in self._prompts:
                self._ask_approval(req)
        if self.dialog is not None and self.dialog.isVisible():
            self.dialog.show_status(st)

    def _on_event(self, event: str, data) -> None:
        if event == "pair_request" and isinstance(data, dict):
            self._ask_approval(data)
        if event in ("sessions", "screen_active", "devices", "status", "permissions"):
            self.refresh()

    def _ask_approval(self, req: dict) -> None:
        if req["id"] in self._prompts:
            return
        box = QMessageBox(self.win)
        box.setWindowTitle("NEXUS Remote — approve new device?")
        box.setIcon(QMessageBox.Icon.Question)
        box.setText(f"<b>{req['name']}</b> wants to pair with NEXUS.")
        box.setInformativeText(
            f"From address {req.get('addr', '?')}\nKey fingerprint {req.get('fingerprint', '')}\n\n"
            "The phone shows the same fingerprint. Approve only if this is your phone — "
            "it will be able to use every capability you allow in NEXUS Remote.")
        box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
        box.button(QMessageBox.StandardButton.Yes).setText("Approve")
        box.button(QMessageBox.StandardButton.No).setText("Deny")
        box.setDefaultButton(QMessageBox.StandardButton.No)
        box.setWindowModality(Qt.WindowModality.NonModal)
        box.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)

        def done(btn):
            approve = box.standardButton(btn) == QMessageBox.StandardButton.Yes
            self.svc.decide_pairing(req["id"], approve)
            self.win._log.append_log(f"SYS: NEXUS Remote — {req['name']} {'approved' if approve else 'denied'}.")
            self.refresh()
        box.buttonClicked.connect(done)
        self._prompts[req["id"]] = box
        box.show()
        box.raise_()
        box.activateWindow()

    def emergency(self) -> None:
        n = self.svc.emergency_disconnect("DISCONNECT ALL pressed on the desktop")
        self.win._log.append_log(f"SYS: NEXUS Remote — all remote sessions ended ({n}).")
        self.refresh()

    def stop_screen(self) -> None:
        self.svc.stop_screen()
        self.refresh()

    def open(self) -> None:
        if self.dialog is None:
            self.dialog = RemoteDialog(self.win, self)
        self.dialog.show()
        self.dialog.raise_()
        self.dialog.activateWindow()
        self.refresh()


# ── the page ─────────────────────────────────────────────────────────────────

class RemoteDialog(QDialog):
    serve_done = pyqtSignal(object)

    def __init__(self, win, ctl: RemoteController):
        super().__init__(win)
        self.serve_done.connect(self._serve_result)
        self.ctl, self.svc = ctl, ctl.svc
        self.setWindowTitle("NEXUS Remote — phone control")
        self.setMinimumSize(760, 620)
        self.setStyleSheet(f"QDialog{{background:{C.BG};color:{C.WHITE};}} QLabel{{color:{C.TEXT_MED};}}"
                           f"QGroupBox{{color:{C.PRI};border:1px solid {C.BORDER};border-radius:6px;margin-top:10px;padding-top:8px;}}"
                           f"QGroupBox::title{{subcontrol-origin:margin;left:8px;}}"
                           f"QPushButton{{background:{C.PRI_GHO};color:{C.PRI};border:1px solid {C.BORDER_B};border-radius:4px;padding:5px 12px;}}"
                           f"QPushButton:hover{{border-color:{C.PRI};}}"
                           f"QPushButton:disabled{{color:{C.TEXT_DIM};border-color:{C.BORDER};background:transparent;}}"
                           f"QPushButton#danger{{color:{C.RED};border-color:{C.RED};}}"
                           f"QTableWidget,QListWidget,QLineEdit,QSpinBox{{background:{C.PANEL};color:{C.WHITE};border:1px solid {C.BORDER};}}"
                           f"QCheckBox{{color:{C.WHITE};}} QTabBar::tab{{background:{C.PANEL};color:{C.TEXT_MED};padding:6px 12px;}}"
                           f"QTabBar::tab:selected{{color:{C.PRI};border-bottom:2px solid {C.PRI};}}"
                           f"QTabWidget::pane{{background:{C.BG};border:1px solid {C.BORDER};}}"
                           f"QStackedWidget,QStackedWidget>QWidget,QScrollArea,QScrollArea>QWidget>QWidget{{background:{C.BG};}}")
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        self.enabled = QCheckBox("Enable remote access (off until you switch it on)")
        self.enabled.setFont(px_font(13, QFont.Weight.DemiBold))
        self.enabled.toggled.connect(self._toggle_enabled)
        self.state = QLabel("")
        self.state.setFont(px_font(12, QFont.Weight.DemiBold))
        kill = QPushButton("⛔ DISCONNECT ALL")
        kill.setObjectName("danger")
        kill.clicked.connect(ctl.emergency)
        top.addWidget(self.enabled)
        top.addStretch(1)
        top.addWidget(self.state)
        top.addWidget(kill)
        root.addLayout(top)
        tabs = QTabWidget()
        tabs.addTab(self._build_connect(), "Connect a phone")
        tabs.addTab(self._build_devices(), "Devices && sessions")
        tabs.addTab(self._build_permissions(), "Permissions")
        tabs.addTab(self._build_folders(), "Folders && options")
        tabs.addTab(self._build_history(), "History")
        root.addWidget(tabs, 1)
        self._loading = True
        cfg = self.svc.cfg()
        self.enabled.setChecked(cfg["enabled"])
        self._loading = False
        self._code_exp = 0.0
        self._tick = QTimer(self)
        self._tick.timeout.connect(self._countdown)
        self._tick.start(1000)

    # ── tabs ─────────────────────────────────────────────────────────────────
    def _build_connect(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        left = QVBoxLayout()
        self.qr = QLabel("Press PAIR NEW DEVICE")
        self.qr.setFixedSize(236, 236)
        self.qr.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.qr.setStyleSheet("background:white;color:#333;border-radius:8px;")
        left.addWidget(self.qr)
        self.code = QLabel("")
        self.code.setFont(px_font(22, QFont.Weight.Bold, mono=True))
        self.code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.code.setStyleSheet(f"color:{C.PRI};")
        left.addWidget(self.code)
        self.expiry = QLabel("")
        self.expiry.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left.addWidget(self.expiry)
        pair = QPushButton("PAIR NEW DEVICE")
        pair.clicked.connect(self._pair)
        left.addWidget(pair)
        left.addStretch(1)
        lay.addLayout(left)
        right = QVBoxLayout()
        box = QGroupBox("Addresses")
        f = QFormLayout(box)
        self.addr_lan = QLabel("—")
        self.addr_ts = QLabel("—")
        self.addr_dns = QLabel("—")
        self.addr_serve = QLabel("—")
        for l in (self.addr_lan, self.addr_ts, self.addr_dns, self.addr_serve):
            l.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        f.addRow("Same Wi-Fi", self.addr_lan)
        f.addRow("Tailscale", self.addr_ts)
        f.addRow("Tailscale name", self.addr_dns)
        f.addRow("Private HTTPS", self.addr_serve)
        right.addWidget(box)
        box = QGroupBox("Security")
        f = QFormLayout(box)
        self.fp = QLabel("—")
        self.fp.setWordWrap(True)
        self.fp.setFont(px_font(10, mono=True))
        self.fp.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.ts_state = QLabel("—")
        self.ts_state.setWordWrap(True)
        f.addRow("Certificate\n(SHA-256)", self.fp)
        f.addRow("Tailscale", self.ts_state)
        self.serve_btn = QPushButton("Turn on private HTTPS (Tailscale Serve)")
        self.serve_btn.setToolTip("Gives this PC a real https://….ts.net address that only devices signed in "
                                  "to your own Tailscale account can open. Lets the phone install NEXUS as an "
                                  "app. Nothing is opened to the public internet.")
        self.serve_btn.clicked.connect(self._toggle_serve)
        self.serve_btn.setEnabled(False)
        f.addRow("", self.serve_btn)
        right.addWidget(box)
        help_ = QLabel(
            "1. Press PAIR NEW DEVICE and scan the QR code with your phone camera.\n"
            "2. The phone browser warns about the certificate the first time (it is this PC's own "
            "self-signed certificate — compare the fingerprint above) — continue.\n"
            "3. Approve the phone here when asked. It stays paired until you revoke it.\n"
            "Away from home: install Tailscale on the PC and the phone (docs/REMOTE_SETUP_INTERNET.md). "
            "No router port forwarding is needed or wanted.")
        help_.setWordWrap(True)
        right.addWidget(help_)
        right.addStretch(1)
        lay.addLayout(right, 1)
        return w

    def _table(self, headers) -> QTableWidget:
        t = QTableWidget(0, len(headers))
        t.setHorizontalHeaderLabels(headers)
        t.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.verticalHeader().setVisible(False)
        return t

    def _build_devices(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Paired devices"))
        self.devices = self._table(["Name", "Paired", "Last seen", "Last address", "Key fingerprint"])
        lay.addWidget(self.devices, 1)
        row = QHBoxLayout()
        b = QPushButton("REVOKE SELECTED DEVICE")
        b.setObjectName("danger")
        b.clicked.connect(self._revoke)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(QLabel("Active sessions"))
        self.sessions = self._table(["Device", "Address", "Connected", "Latency", "Data in", "Data out"])
        lay.addWidget(self.sessions, 1)
        row = QHBoxLayout()
        b = QPushButton("END SELECTED SESSION")
        b.clicked.connect(self._end_session)
        row.addWidget(b)
        self.traffic = QLabel("")
        row.addWidget(self.traffic, 1)
        lay.addLayout(row)
        return w

    def _build_permissions(self) -> QWidget:
        from remote.settings import PERMISSION_LABELS
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("What a paired phone may do. Changes apply instantly to connected phones."))
        self.perm_boxes = {}
        snap = self.svc.perms.snapshot()
        grid = QFormLayout()
        for key, label in PERMISSION_LABELS.items():
            cb = QCheckBox(label)
            cb.setChecked(snap.get(key, False))
            cb.toggled.connect(lambda v, k=key: self.svc.perms.set(k, v))
            self.perm_boxes[key] = cb
            grid.addRow(cb)
        lay.addLayout(grid)
        note = QLabel("Never available remotely, whatever is switched on: a command line or shell, "
                      "running programs or scripts from the file manager, bypassing the Windows lock "
                      "screen, sign-in or UAC.")
        note.setWordWrap(True)
        lay.addWidget(note)
        lay.addStretch(1)
        return w

    def _build_folders(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Folders the phone may browse (and change, if File transfers is on):"))
        self.roots = QListWidget()
        lay.addWidget(self.roots, 1)
        row = QHBoxLayout()
        b = QPushButton("ADD FOLDER")
        b.clicked.connect(self._add_root)
        row.addWidget(b)
        b = QPushButton("REMOVE SELECTED")
        b.clicked.connect(self._remove_root)
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        box = QGroupBox("Options")
        f = QFormLayout(box)
        self.port = QSpinBox()
        self.port.setRange(1024, 65535)
        self.port.setValue(self.svc.cfg()["port"])
        self.port.editingFinished.connect(lambda: self._save(port=self.port.value()))
        f.addRow("Port (restart remote access to apply)", self.port)
        self.idle = QSpinBox()
        self.idle.setRange(5, 1440)
        self.idle.setSuffix(" min")
        self.idle.setValue(self.svc.cfg()["idle_minutes"])
        self.idle.editingFinished.connect(lambda: self._save(idle_minutes=self.idle.value()))
        f.addRow("Sign out an idle phone after", self.idle)
        self.upload = QSpinBox()
        self.upload.setRange(1, 16384)
        self.upload.setSuffix(" MB")
        self.upload.setValue(self.svc.cfg()["max_upload_mb"])
        self.upload.editingFinished.connect(lambda: self._save(max_upload_mb=self.upload.value()))
        f.addRow("Largest upload", self.upload)
        self.projects = QLineEdit("; ".join(self.svc.cfg()["project_dirs"]))
        self.projects.setPlaceholderText("Extra project folders, separated by ;")
        self.projects.editingFinished.connect(lambda: self._save(
            project_dirs=[p.strip() for p in self.projects.text().split(";") if p.strip()]))
        f.addRow("Projects", self.projects)
        lay.addWidget(box)
        self._load_roots()
        return w

    def _build_history(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.history = self._table(["Time", "Event", "Device", "Detail", "Address"])
        lay.addWidget(self.history)
        return w

    # ── actions ──────────────────────────────────────────────────────────────
    def _save(self, **fields):
        from remote import settings
        settings.save(**fields)

    def _toggle_enabled(self, on: bool) -> None:
        if self._loading:
            return
        self._save(enabled=on)
        if on:
            self.state.setText("Starting…")
            threading.Thread(target=self._start_bg, daemon=True).start()
        else:
            threading.Thread(target=lambda: self.svc.stop("remote access switched off"), daemon=True).start()
            self.qr.clear()
            self.qr.setText("Remote access is off")
            self.code.setText("")
        self.ctl.refresh()

    def _start_bg(self):
        self.svc.start()
        if self.svc.running and self.svc.cfg()["lan"]:
            try:
                from dashboard.server import fix_network_access
                fix_network_access(self.svc.cfg()["port"])
            except Exception as exc:
                print(f"[Remote] firewall check skipped: {exc}")
        self.ctl.refresh()

    def _toggle_serve(self) -> None:
        enable = not getattr(self, "_serve_on", False)
        self._serve_busy = True
        self.serve_btn.setEnabled(False)
        self.serve_btn.setText("Working…")
        threading.Thread(target=lambda: self.serve_done.emit(self.svc.set_tailscale_serve(enable)),
                         daemon=True, name="remote-serve").start()

    def _serve_result(self, r: dict) -> None:
        self._serve_busy = False
        if r.get("ok"):
            msg = (f"Private HTTPS is on:\n{r['url']}\n\nPair the phone again from this page (the QR "
                   "now uses this address), then use \"Add to Home screen\" to install NEXUS.")\
                if r.get("url") else "Private HTTPS is off."
            QMessageBox.information(self, "NEXUS Remote", msg)
        elif r.get("consent_url"):
            from PyQt6.QtCore import QUrl
            from PyQt6.QtGui import QDesktopServices
            QMessageBox.information(self, "NEXUS Remote — one-time Tailscale step",
                                    f"{r['error']}\n\n{r['consent_url']}\n\nThe link opens in your browser now.")
            QDesktopServices.openUrl(QUrl(r["consent_url"]))
        else:
            QMessageBox.warning(self, "NEXUS Remote", "Tailscale Serve could not be changed.\n\n"
                                + (r.get("error") or "unknown error"))
        self.ctl.refresh()

    def _pair(self) -> None:
        if not self.svc.running:
            QMessageBox.information(self, "NEXUS Remote", "Switch on remote access first."
                                    + (f"\n\n{self.svc.error}" if self.svc.error else ""))
            return
        if not self.svc.cfg()["lan"] and not self.svc.serve_url(max_age=0):
            QMessageBox.information(self, "NEXUS Remote",
                                    "Sign in to Tailscale and turn on private HTTPS before pairing.")
            return
        info = self.svc.create_pairing()
        px = _qr_pixmap(info["url"])
        if px:
            self.qr.setPixmap(px)
        else:
            self.qr.setText(info["url"])
        self.code.setText(info["code"][:4] + "-" + info["code"][4:])
        self._code_exp = info["expires"]
        self._countdown()

    def _countdown(self) -> None:
        if not self._code_exp:
            return
        left = int(self._code_exp - time.time())
        if left <= 0:
            self._code_exp = 0
            self.qr.clear()
            self.qr.setText("Code expired —\npress PAIR NEW DEVICE")
            self.code.setText("")
            self.expiry.setText("")
        else:
            self.expiry.setText(f"Single-use code · expires in {left // 60}:{left % 60:02d}")

    def _selected_id(self, table) -> str | None:
        r = table.currentRow()
        if r < 0:
            return None
        it = table.item(r, 0)
        return it.data(Qt.ItemDataRole.UserRole) if it else None

    def _revoke(self) -> None:
        did = self._selected_id(self.devices)
        if not did:
            return
        self.svc.revoke_device(did)
        self.ctl.refresh()

    def _end_session(self) -> None:
        sid = self._selected_id(self.sessions)
        if sid:
            self.svc.end_session(sid)
            self.ctl.refresh()

    def _load_roots(self) -> None:
        self.roots.clear()
        for r in self.svc.cfg()["file_roots"]:
            self.roots.addItem(r)

    def _add_root(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "Folder the phone may access")
        if d:
            roots = self.svc.cfg()["file_roots"]
            if d not in roots:
                self._save(file_roots=roots + [d])
            self._load_roots()

    def _remove_root(self) -> None:
        it = self.roots.currentItem()
        if it:
            self._save(file_roots=[r for r in self.svc.cfg()["file_roots"] if r != it.text()])
            self._load_roots()

    # ── status ───────────────────────────────────────────────────────────────
    def show_status(self, st: dict) -> None:
        if st.get("running"):
            n = len([s for s in st.get("sessions", []) if s.get("ws")])
            self.state.setText(f"● ONLINE · {n} connected")
            self.state.setStyleSheet(f"color:{C.GREEN};")
        elif st.get("enabled"):
            self.state.setText("● NOT RUNNING" + (f" — {st['error']}" if st.get("error") else ""))
            self.state.setStyleSheet(f"color:{C.AMB};")
        else:
            self.state.setText("● OFF")
            self.state.setStyleSheet(f"color:{C.TEXT_DIM};")
        a = st.get("addresses") or {}
        self.addr_lan.setText(a.get("lan") or "—")
        self.addr_ts.setText(a.get("tailscale") or "—")
        self.addr_dns.setText(a.get("magicdns") or "—")
        self.addr_serve.setText(a.get("serve") or "off")
        self._serve_on = bool(a.get("serve"))
        if not getattr(self, "_serve_busy", False):
            ts_ok = bool((st.get("tailscale") or {}).get("running")) and bool(st.get("running"))
            self.serve_btn.setEnabled(ts_ok)
            self.serve_btn.setText("Turn off private HTTPS" if self._serve_on
                                   else "Turn on private HTTPS (Tailscale Serve)")
        fp = st.get("fingerprint") or "—"
        parts = fp.split(":")
        self.fp.setText(":".join(parts[:16]) + ("\n" + ":".join(parts[16:]) if len(parts) > 16 else ""))
        ts = st.get("tailscale") or {}
        self.ts_state.setText("Connected" if ts.get("running") else
                              (ts.get("error") or ("Not installed" if not ts.get("installed") else "Not running")))
        devs = st.get("devices", [])
        self.devices.setRowCount(len(devs))
        for i, d in enumerate(devs):
            vals = [d["name"], _ago(d.get("paired")), _ago(d.get("last_seen")), d.get("last_addr", ""),
                    d.get("fingerprint", "")]
            for j, v in enumerate(vals):
                it = QTableWidgetItem(str(v))
                if j == 0:
                    it.setData(Qt.ItemDataRole.UserRole, d["id"])
                self.devices.setItem(i, j, it)
        ss = st.get("sessions", [])
        self.sessions.setRowCount(len(ss))
        for i, s in enumerate(ss):
            lat = f"{s['latency_ms']} ms" if s.get("latency_ms") is not None else "—"
            vals = [s["device_name"] + ("" if s.get("ws") else " (idle)"), s["addr"], _ago(s["created"]), lat,
                    _bytes(s["bytes_in"]), _bytes(s["bytes_out"])]
            for j, v in enumerate(vals):
                it = QTableWidgetItem(str(v))
                if j == 0:
                    it.setData(Qt.ItemDataRole.UserRole, s["id"])
                self.sessions.setItem(i, j, it)
        tr = st.get("traffic") or {}
        scr = st.get("screen") or {}
        self.traffic.setText(f"Network: {_bytes(tr.get('bytes_in'))} in · {_bytes(tr.get('bytes_out'))} out"
                             + (f" · screen {scr.get('fps')} fps q{scr.get('quality')} {scr.get('rtt_ms')} ms"
                                if scr.get("active") else ""))
        snap = st.get("permissions") or {}
        for k, cb in self.perm_boxes.items():
            if cb.isChecked() != snap.get(k, False):
                cb.blockSignals(True)
                cb.setChecked(snap.get(k, False))
                cb.blockSignals(False)
        hist = st.get("history", [])
        self.history.setRowCount(len(hist))
        for i, h in enumerate(hist):
            vals = [time.strftime("%m-%d %H:%M:%S", time.localtime(h["t"])), h["event"], h.get("device", ""),
                    h.get("detail", ""), h.get("addr", "")]
            for j, v in enumerate(vals):
                self.history.setItem(i, j, QTableWidgetItem(str(v)))
