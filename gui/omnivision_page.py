"""Omnivision dashboard. The Qt thread owns all widgets, including the capture badge."""
import threading
import time
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPixmap
from PyQt6.QtWidgets import (QWidget, QLabel, QVBoxLayout, QHBoxLayout, QPushButton,
    QCheckBox, QComboBox, QLineEdit, QTreeWidget, QTreeWidgetItem, QPlainTextEdit)
from gui.theme import C
from gui.style import px_font
from core import desktop_session as session
from core.omnivision import engine


class OmnivisionPage(QWidget):
    ready = pyqtSignal(object, str, int)

    def __init__(self, center):
        super().__init__()
        self.center = center
        self.busy = False
        self.delay = 700
        self.key = None
        self.last_notice = 0
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26,18,26,18)
        title = QLabel("NEXUS  /  Omnivision")
        title.setFont(px_font(24))
        title.setStyleSheet(f"color:{C.PRI}")
        layout.addWidget(title)
        def row(*widgets):
            line = QHBoxLayout()
            for widget in widgets:
                line.addWidget(widget)
            layout.addLayout(line)
        def button(label, fn):
            b = QPushButton(label)
            b.clicked.connect(fn)
            return b
        self.mode = QComboBox()
        self.mode.addItems(["On demand","Smart","Live"])
        self.mode.currentTextChanged.connect(self.set_mode)
        self.start = button("Inspect in 3s", self.begin)
        self.start.setToolTip("Share screen must be enabled. The foreground window is inspected locally.")
        row(self.mode,self.start,button("Pause capture",self.pause),button("Emergency stop",self.stop))
        self.status = QLabel("Enable Share screen, then switch to the target app within three seconds.")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.status)
        self.preview = QLabel("Local window preview")
        self.preview.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.preview.setFixedHeight(165)
        self.preview.setStyleSheet(f"border:1px solid {C.BORDER}")
        layout.addWidget(self.preview)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Source","Role","Visible text","Confidence","Available"])
        self.tree.setColumnWidth(2,270)
        self.tree.setMinimumHeight(145)
        layout.addWidget(self.tree)
        self.ocr = QCheckBox("Local OCR")
        self.overlay = QCheckBox("Highlight targets")
        self.overlay.toggled.connect(lambda v:setattr(engine,"overlay",v))
        self.tips = QCheckBox("Error alerts")
        self.hours = QLineEdit("22-07")
        self.hours.setToolTip("Quiet hours, local time")
        self.interval = QComboBox()
        self.interval.addItems(["5 min","15 min","60 min"])
        row(self.ocr,self.overlay,self.tips,self.hours,self.interval)
        self.exclude = QLineEdit(", ".join(sorted(engine.exclusions)))
        self.exclude.setPlaceholderText("Excluded applications, e.g. bank.exe, mail.exe")
        row(self.exclude, button("Apply exclusions",self.exclude_apps),button("Clear",self.pause))
        self.question = QLineEdit()
        self.question.setPlaceholderText("Question about the last preview")
        row(self.question,button("Send preview to AI",self.ask))
        self.answer = QPlainTextEdit()
        self.answer.setReadOnly(True)
        self.answer.setMaximumHeight(94)
        layout.addWidget(self.answer)
        self.mission = QLabel()
        self.mission.setTextFormat(Qt.TextFormat.PlainText)
        self.mission.setWordWrap(True)
        layout.addWidget(self.mission)
        self.badge = button("●  NEXUS LIVE   /   Stop",self.pause)
        self.badge.setWindowFlags(Qt.WindowType.Tool|Qt.WindowType.FramelessWindowHint|Qt.WindowType.WindowStaysOnTopHint)
        self.badge.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.badge.setStyleSheet(f"color:{C.PRI};background:{C.BG};padding:8px")
        self.badge.move(16,16)
        self.ready.connect(self.receive)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(750)
        self.capture = QTimer(self)
        self.capture.setSingleShot(True)
        self.capture.timeout.connect(self.scan)
        from PyQt6.QtWidgets import QApplication
        QApplication.instance().aboutToQuit.connect(self.pause)

    def set_mode(self, value):
        self.pause()
        engine.mode = value
        self.start.setText("Start live" if value=="Live" else "Inspect in 3s")
        self.status.setText("Smart observes during Operator steps only." if value=="Smart" else "Ready")

    def exclude_apps(self):
        from memory.config_manager import save_plugin_config
        self.pause()
        engine.exclusions = frozenset(s.strip().casefold() for s in self.exclude.text().split(",") if s.strip())
        save_plugin_config("omnivision", {"excluded":sorted(engine.exclusions)})
        self.status.setText("Exclusions saved")

    def begin(self):
        try:
            session.capture("screen")
        except Exception as exc:
            self.status.setText(str(exc))
            return
        self.pause()
        engine.live = engine.mode=="Live"
        if engine.live:
            self.badge.show()
        self.status.setText("Switch to the target window now")
        self.capture.start(3000)

    def pause(self):
        engine.clear()
        self.capture.stop()
        self.badge.hide()
        self.preview.clear()
        self.tree.clear()
        self.answer.clear()
        self.key = None
        self.status.setText("Capture paused · context cleared")

    def stop(self):
        if not session.stopped():
            self.center.emergency_stop()
        self.pause()

    def scan(self):
        self.work(False)

    def ask(self):
        if self.busy or not self.question.text().strip() or not engine.latest or not engine.latest.preview:
            self.status.setText("Inspect a window and enter a question first")
            return
        self.capture.stop()
        engine.live = False
        self.badge.hide()
        self.work(True)

    def work(self, ask):
        if self.busy:
            self.capture.start(750)
            return
        self.busy = True
        gen, ocr, q, last = engine.generation, self.ocr.isChecked(), self.question.text(), engine.latest
        def run():
            try:
                if gen!=engine.generation:
                    self.ready.emit(None,"Stopped",gen)
                    return
                if ask:
                    from core.omni_tools import ask_image
                    self.ready.emit(last,ask_image(last,q),gen)
                else:
                    self.ready.emit(engine.observe(pixels=True,ocr=ocr),"",gen)
            except Exception as exc:
                self.ready.emit(None,str(exc)[:240],gen)
        threading.Thread(target=run,daemon=True,name="Omnivision").start()

    def receive(self, scene, message, gen):
        self.busy = False
        if gen != engine.generation:
            return
        if scene:
            self.render_scene(scene)
            if message:
                self.answer.setPlainText(message)
        else:
            self.status.setText(message)
            self.preview.clear()
            self.tree.clear()
            self.key = None
        if engine.live:
            self.capture.start(self.delay if scene else 1800)

    def render_scene(self, s):
        key = s.digest, hash(s.preview)
        self.delay = min(4500,self.delay+550) if self.key==key else 700
        self.status.setText(f"{engine.mode}   •   {s.target[0]}   /   {s.monitor}   •   {len(s.items)} elements   •   "
                            f"{s.issue or s.warning or 'Observed'}   •   AI requests {engine.requests}")
        if key==self.key:
            return
        self.key = key
        self.tree.clear()
        self.preview.clear()
        if s.preview:
            pix = QPixmap()
            pix.loadFromData(s.preview)
            self.preview.setPixmap(pix.scaled(540,160,Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation))
        for e in s.items:
            row = QTreeWidgetItem([e.source,e.role,e.text[:280], "Native" if e.confidence else "Unscored",
                                   ", ".join(e.actions)])
            row.setToolTip(2,str(e.rect))
            self.tree.addTopLevelItem(row)
        if self.tips.isChecked() and s.issue and engine.live:
            try:
                a,b = map(int,self.hours.text().split("-"))
                if not (0<=a<=23 and 0<=b<=23):
                    raise ValueError("Invalid quiet hours")
                h = time.localtime().tm_hour
                quiet = a<=h<b if a<=b else h>=a or h<b
                if not quiet and time.monotonic()-self.last_notice >= int(self.interval.currentText().split()[0])*60:
                    hint = {"program error":"The project repair tool can inspect an authorized source folder.",
                            "network":"The current connection failed. Research can resume when connectivity returns.",
                            "permission":"Access was denied. No privileges were changed.",
                            "save dialog":"A Save As dialog is visible. Existing files stay protected.",
                            "unresponsive":"The window is not responding. Input should wait."}.get(s.issue,"No changes were made.")
                    self.center.win._log_sig.emit("SYS: Omnivision detected "+s.issue+". "+hint)
                    self.last_notice = time.monotonic()
            except ValueError:
                self.status.setText("Use quiet hours in the form 22-07")

    def refresh(self):
        if engine.live and not self.badge.isVisible():
            self.pause()
        if not engine.live and self.badge.isVisible():
            self.pause()
        if not engine.latest and self.key:
            self.tree.clear()
            self.preview.clear()
            self.answer.clear()
            self.key = None
            self.status.setText(engine.status)
        if not self.isVisible():
            return
        if engine.latest and self.key != (engine.latest.digest,hash(engine.latest.preview)):
            self.render_scene(engine.latest)
        from core.tasks import desktop
        eng = desktop.engine()
        recent = next((r for r in eng.store.missions(12) if r.get("operator")),None) if eng else None
        if recent:
            state = recent.get("op_state",{})
            last = (state.get("attempts") or [{}])[-1]
            self.mission.setText(f"Operator   /   {recent['status']}   •   {state.get('completed',0)} steps   "
                                 f"{state.get('tool','')}   {last.get('target','')}   {last.get('evidence','')}"[:260])
