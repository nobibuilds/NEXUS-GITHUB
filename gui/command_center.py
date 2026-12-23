"""Native dashboard and window chrome. All methods run on the Qt thread."""
from pathlib import Path
from datetime import datetime

from PyQt6.QtCore import Qt, QSize, QTimer, QPropertyAnimation
from PyQt6.QtGui import QFont, QTextCursor
from PyQt6.QtWidgets import (
    QApplication, QFrame, QProgressBar, QGraphicsOpacityEffect, QHBoxLayout, QLabel, QLineEdit,
    QMenu, QMessageBox, QPushButton, QSizeGrip, QScrollArea, QStackedWidget, QSystemTrayIcon, QTabWidget,
    QTextEdit, QVBoxLayout, QWidget,
)

from core import branding, desktop_session, sensors
from core.tasks import desktop
from gui.look import LOOK
from gui.nexus_reactor import NexusReactor
from gui.style import px_font
from gui.theme import C


def label(text, size=13, color=None, bold=False):
    w = QLabel(text)
    w.setFont(px_font(size, QFont.Weight.DemiBold if bold else QFont.Weight.Normal))
    w.setStyleSheet(f"color:{color or C.WHITE}; background:transparent;")
    return w


def button(text, action, tip):
    w = QPushButton(text)
    w.setFont(px_font(12))
    w.setToolTip(tip)
    w.setAccessibleName(tip)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.clicked.connect(action)
    return w


class TitleBar(QFrame):
    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle:
                handle.startSystemMove()

    def mouseDoubleClickEvent(self, event):
        win = self.window()
        win.showNormal() if win.isMaximized() else win.showMaximized()


class CommandCenter:
    def __init__(self, win, root, workspace, legacy_body):
        self.win = win
        self.legacy_body = legacy_body
        self.compact = False
        self.online = False
        self.base_state = "Idle"
        self.tool_count = 0
        self.normal_geometry = None
        self.page = QWidget()
        self.page.setObjectName("NexusHome")
        self.pages = QStackedWidget()
        self.pages.addWidget(self.page)
        self.workspace = QScrollArea()
        self.workspace.setWidgetResizable(True)
        self.workspace.setFrameShape(QFrame.Shape.NoFrame)
        workspace.setMinimumSize(810, 610)
        self.workspace.setWidget(workspace)
        self.pages.addWidget(self.workspace)
        self.bar = TitleBar()
        self.bar.setObjectName("NexusTitle")
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(12, 4, 8, 4)
        from gui.identity import glyph, icon_button
        from gui.experience import Experience
        from gui.transcript import Transcript
        icon = glyph("logo")
        win.setWindowIcon(icon)
        QApplication.instance().setWindowIcon(icon)
        mark = QLabel()
        mark.setPixmap(icon.pixmap(30,30))
        row.addWidget(mark)
        self.wordmark = label(branding.WORDMARK, 15, bold=True)
        row.addWidget(self.wordmark)
        self.title = label("Command Center",13,C.TEXT_MED)
        row.addSpacing(15)
        row.addWidget(self.title)
        row.addStretch()
        self.privacy = label("",11,C.PRI)
        self.privacy.hide()
        row.addWidget(self.privacy)
        self.view = icon_button(button("",self.switch_page,"Extended workspace"),"workspace")
        self.mode = icon_button(button("",self.toggle_compact,"Toggle floating assistant"),"overlay")
        self.full = icon_button(button("",win._toggle_fullscreen,"Fullscreen (F11)"),"full")
        self.to_tray = icon_button(button("",self.hide_to_tray,"Hide to system tray"),"tray")
        for widget in (self.view,self.mode,self.to_tray,self.full):
            row.addWidget(widget)
        row.addSpacing(8)
        row.addWidget(button("−", win.showMinimized, "Minimize"))
        row.addWidget(button("□", self.maximize, "Maximize or restore"))
        row.addWidget(button("×", win.close, f"Close {branding.NAME}"))
        root.addWidget(self.bar)
        self.experience = Experience(self)
        self.demo = QPushButton("Demo")
        self.demo.setFont(px_font(12))
        self.demo.setToolTip("Live demonstration menu (Ctrl+Shift+D)")
        self.demo.setAccessibleName("Live demonstration menu")
        self.demo.setMenu(self.experience.demo_menu())
        row.insertWidget(row.indexOf(self.view), self.demo)
        self.settings = self.experience.nav["settings"]
        self.planner = self.experience.nav["tasks"]
        pane = QHBoxLayout()
        pane.setSpacing(0)
        pane.addWidget(self.experience.rail)
        pane.addWidget(self.pages,1)
        root.addLayout(pane,1)
        self.tray = QSystemTrayIcon(icon, win)
        self.tray.setToolTip(f"{branding.NAME} • Command center")
        self.tray_menu = QMenu(win)
        self.tray_menu.addAction(f"Restore {branding.NAME}", self.restore)
        self.tray_menu.addAction(f"Quit {branding.NAME}", win.close)
        self.tray.setContextMenu(self.tray_menu)
        self.tray.messageClicked.connect(self.restore)
        self.tray.activated.connect(self.tray_activated)
        if not QSystemTrayIcon.isSystemTrayAvailable():
            self.to_tray.setDisabled(True)
            self.to_tray.setToolTip("System tray unavailable in this desktop session")

        self.layout = QVBoxLayout(self.page)
        self.layout.setContentsMargins(18, 10, 18, 8)
        self.layout.setSpacing(10)
        self.heading = QWidget()
        header = QHBoxLayout(self.heading)
        header.setContentsMargins(2,4,2,4)
        self.state_label = label("OFFLINE", 12, C.TEXT_MED, True)
        header.addWidget(self.state_label)
        header.addStretch()
        self.session_info = label("",12,C.TEXT_MED)
        self.session_info.setTextFormat(Qt.TextFormat.PlainText)
        self.session_info.setMinimumWidth(0)
        from PyQt6.QtWidgets import QSizePolicy
        self.session_info.setSizePolicy(QSizePolicy.Policy.Ignored,QSizePolicy.Policy.Preferred)
        self.session_info.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        header.addWidget(self.session_info,2)
        self.strip = QWidget()
        strip = QHBoxLayout(self.strip)
        strip.setContentsMargins(0, 0, 0, 0)
        strip.setSpacing(10)
        self.values = {}
        self.bars = {}
        for title in ("Processor", "Memory", "Network", "Agent tasks"):
            tile = QFrame()
            tile.setObjectName("MetricTile")
            grid = QVBoxLayout(tile)
            grid.setContentsMargins(12, 7, 12, 7)
            grid.setSpacing(4)
            top = QHBoxLayout()
            top.addWidget(label(title, 12, C.TEXT_MED))
            top.addStretch()
            value = label("—", 15, bold=True)
            top.addWidget(value)
            grid.addLayout(top)
            self.values[title] = value
            if title in ("Processor", "Memory"):
                meter = QProgressBar()
                meter.setRange(0, 100)
                meter.setFixedHeight(3)
                meter.setTextVisible(False)
                grid.addWidget(meter)
                self.bars[title] = meter
            strip.addWidget(tile, 1)
        self.body = QHBoxLayout()
        self.body.setSpacing(20)
        self.layout.addLayout(self.body,1)
        self.stage = QWidget()
        self.primary = QVBoxLayout(self.stage)
        self.primary.setContentsMargins(0,0,0,0)
        self.primary.addWidget(self.heading)
        from gui.voice_status import VoiceStatusStrip
        self.voice = VoiceStatusStrip()
        self.primary.addWidget(self.voice)
        self.body.addWidget(self.stage, 6)
        self.reactor = NexusReactor()
        win._hud_cam_stack.addWidget(self.reactor)
        self.primary.addWidget(win._center_split, 1)
        win._hud_cam_stack.setCurrentWidget(self.reactor)
        self.primary.addWidget(self.strip)
        self.side = QTabWidget()
        self.side.setDocumentMode(False)
        self.side.tabBar().setDrawBase(False)
        self.side.setFont(px_font(13))
        self.transcript = Transcript(self)
        self.chat = self.transcript.text
        self.side.addTab(self.transcript,"Conversation")
        self.activity = self.feed("Activity","No recent activity.")
        self.tasks = self.feed("Agents","Task engine offline.")
        self.sidebar = QFrame()
        self.sidebar.setObjectName("Glass")
        right = QVBoxLayout(self.sidebar)
        right.setContentsMargins(8,7,8,6)
        right.addWidget(self.side,1)
        self.last_activity = label("",12,C.TEXT_MED)
        self.last_activity.hide()
        self.last_activity.setTextFormat(Qt.TextFormat.PlainText)
        self.last_activity.setWordWrap(True)
        self.last_activity.setMaximumHeight(36)
        self.last_activity.setMinimumWidth(0)
        self.last_activity.setContentsMargins(12,0,12,0)
        right.addWidget(self.last_activity)
        self.body.addWidget(self.sidebar,4)
        self.controls = QFrame()
        controls = QHBoxLayout(self.controls)
        controls.setContentsMargins(0, 0, 0, 0)
        self.mic = button("Mic", win._toggle_mute, "Mute or unmute microphone (F4)")
        self.cam = button("Camera", self.toggle_camera, "Start or stop local camera preview")
        self.sensor = label("", 12, C.TEXT_MED)
        controls.addWidget(self.mic)
        controls.addWidget(self.cam)
        controls.addWidget(self.sensor)
        self.stop_actions = button("Stop actions", self.toggle_actions, "Stop new actions and cancel cooperative workflows (Ctrl+Alt+Pause in NEXUS)")
        from PyQt6.QtGui import QShortcut, QKeySequence
        self.emergency = QShortcut(QKeySequence("Ctrl+Alt+Pause"), win)
        self.emergency.activated.connect(self.emergency_stop)
        from core.hotkey import PushToTalk
        win._emergency_sig.connect(self.emergency_stop)
        self.stop_hook = PushToTalk(lambda held: win._emergency_sig.emit() if held else None,
                                    chord=("ctrl", "alt", "pause"))
        scope = self.stop_hook.start()
        self.stop_actions.setToolTip(f"Emergency stop: Ctrl+Alt+Pause ({scope})")
        QApplication.instance().aboutToQuit.connect(self.stop_hook.stop)
        controls.addStretch()
        self.sharing = {}
        for kind in ("screen", "camera", "files"):
            toggle = QPushButton(f"Share {kind}")
            toggle.setCheckable(True)
            toggle.setToolTip(f"Allow assistant tools to capture and analyze your {kind} during this session")
            if kind == "files":
                toggle.setToolTip("Allow selected files, recent conversation, tasks and memory excerpts to reach the active AI provider during this session")
            def sharing_changed(enabled, k=kind, btn=toggle):
                if enabled and k == "camera":
                    from core.paths import is_compiled
                    from memory.config_manager import load_api_keys
                    if is_compiled() and not load_api_keys().get("camera_allowed"):
                        btn.setChecked(False)
                        self.win._log_sig.emit("SYS: Enable camera access under Settings → Devices and privacy.")
                        return
                desktop_session.grant(k, enabled)
                self.reflow()
                self.win._log_sig.emit(f"SYS: {k.title()} sharing " + ("enabled" if enabled else "disabled"))
            toggle.toggled.connect(sharing_changed)
            toggle.setAccessibleName(f"Share {kind} with the assistant")
            controls.addWidget(toggle)
            self.sharing[kind] = toggle
        controls.addStretch()
        controls.addWidget(self.stop_actions)
        self.layout.addWidget(self.controls)
        self.command = QLineEdit()
        self.command.setFont(px_font(15))
        self.command.returnPressed.connect(self.send)
        self.send_button = button("Send  ↗", self.send, "Send command")
        self.composer = QFrame()
        self.composer.setObjectName("Composer")
        cmd = QHBoxLayout(self.composer)
        cmd.setContentsMargins(6,5,8,5)
        self.attach = icon_button(button("",win._drop_zone._browse,"Attach a file or project folder"),"attach")
        self.attachment = button("", self.detach, "Remove attachment")
        self.attachment.setMaximumWidth(150)
        self.attachment.hide()
        win._drop_zone.file_selected.connect(self.attached)
        self.stop = icon_button(button("",win._do_interrupt,"Stop speaking (Esc)"),"stop")
        self.send_button.setObjectName("Send")
        icon_button(self.send_button,"send",18,C.BG)
        cmd.addWidget(self.attach)
        cmd.addWidget(self.attachment)
        cmd.addWidget(self.command,1)
        cmd.addWidget(self.stop)
        cmd.addWidget(self.send_button)
        bottom = QHBoxLayout()
        bottom.addWidget(self.composer,1)
        self.grip = QSizeGrip(win)
        bottom.addWidget(self.grip,0,Qt.AlignmentFlag.AlignBottom)
        self.layout.addLayout(bottom)
        self.mic.setIcon(glyph("mic"))
        self.cam.setIcon(glyph("camera"))
        self.stop_actions.setObjectName("Safety")
        self.reflow()
        self.command_state()
        self.style()
        self.display_state()
        self.timer = QTimer(win)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(1600)
        QTimer.singleShot(0, self.refresh)

    def feed(self, title, empty):
        view = QTextEdit()
        view.setReadOnly(True)
        view.setPlaceholderText(empty)
        view.document().setMaximumBlockCount(300)
        view.setFont(px_font(14))
        self.side.addTab(view, title)
        return view

    def attached(self,path):
        self.attachment.setText(Path(path).name[:15]+"  ×")
        self.attachment.setToolTip(f"Remove {path}")
        self.attachment.show()

    def detach(self):
        self.win._drop_zone.clear_file()
        self.win._current_file = None
        self.win._file_hint.setText("No file loaded")
        self.attachment.hide()

    def style(self):
        from gui.style import blend
        surface = blend(C.PANEL2,min(1.,LOOK.glass*.88),C.BG).name()
        style = f"""
        QWidget#NexusHome, QStackedWidget, QScrollArea, QScrollArea > QWidget > QWidget {{background:{C.BG};}}
        QFrame#NexusTitle {{background:{C.DEEP};border-bottom:1px solid {C.BORDER};}}
        QFrame#Rail {{background:{C.DEEP};border-right:1px solid {C.BORDER};}}
        QWidget {{color:{C.WHITE}}}
        QPushButton,QComboBox {{color:{C.TEXT_MED}; background:{C.PANEL};border:1px solid {C.BORDER};border-radius:8px;padding:7px 10px;}}
        #Rail QPushButton, #NexusTitle QPushButton, #Composer QPushButton {{background:transparent;border:none;padding:5px;}}
        #NexusTitle QPushButton {{min-width:22px;}}
        #Rail QPushButton:checked, QPushButton:checked {{color:{C.PRI};background:{C.PRI_GHO};border:1px solid {C.BORDER_B};}}
        QPushButton:hover, #Rail QPushButton:hover, #NexusTitle QPushButton:hover, #Composer QPushButton:hover {{background:{C.PANEL2};color:{C.PRI};}}
        QPushButton:focus, #Rail QPushButton:focus {{border:1px solid {C.PRI_DIM};}}
        QPushButton:disabled {{color:{C.TEXT_DIM};}}
        #Composer QPushButton#Send {{background:{C.PRI};border-radius:11px;}}
        #Composer QPushButton#Send:disabled {{background:{C.BORDER_B};}}
        QPushButton#Safety {{color:{C.RED};}}
        QLineEdit,QTextEdit,QTreeWidget {{background:{C.PANEL};color:{C.WHITE};border:1px solid {C.BORDER};border-radius:9px;padding:8px;}}
        QLineEdit:focus {{border-color:{C.PRI_DIM};}}
        #Composer QLineEdit, #Glass QTextEdit, #Glass QTreeWidget {{border:none;background:transparent;}}
        QFrame#Glass,QFrame#Composer {{background:qlineargradient(x1:0,y1:0,x2:.8,y2:1,stop:0 {surface},stop:1 {C.PANEL});border:1px solid {C.BORDER};border-radius:16px;}}
        QFrame#Composer {{border-color:{C.BORDER_B};}}
        QTabBar::tab {{color:{C.TEXT_MED};background:transparent;padding:10px 12px;}}
        QTabBar::tab:selected {{color:{C.PRI};border-bottom:2px solid {C.PRI};}}
        QFrame#MetricTile {{border:none;border-left:1px solid {C.BORDER};}}
        QProgressBar {{background:{C.BORDER};border:none;}} QProgressBar::chunk {{background:{C.PRI};}}
        QTabWidget::pane {{border:0;}}
        QHeaderView::section {{background:{C.PANEL2};padding:9px;border:none;color:{C.TEXT_MED};}}
        QTreeWidget::item {{padding:5px;}}
        QScrollBar:vertical {{width:7px;background:transparent;}}
        QScrollBar::handle:vertical {{background:{C.BORDER_B};border-radius:3px;min-height:15px;}}
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
        """
        style += f"""
        #Glass QStackedWidget, #Glass QTabWidget, #Glass QTabBar {{background:transparent;border:none;}}
        QCheckBox::indicator {{width:16px;height:16px;background:{C.PANEL2};border:1px solid {C.BORDER_B};border-radius:5px;}}
        QCheckBox::indicator:checked {{background:{C.PRI};border:3px solid {C.BORDER_B};width:12px;height:12px;}}
        QCheckBox::indicator:disabled {{background:{C.BORDER};border:1px solid {C.TEXT_DIM};}}
        QComboBox QAbstractItemView {{background:{C.PANEL};selection-background-color:{C.BORDER_B};}}
        QFrame#Sensors QPushButton {{border:none;background:transparent;padding:7px;color:{C.TEXT_MED};}}
        QFrame#Sensors QPushButton:checked {{color:{C.PRI};background:{C.PRI_GHO};}}
        QFrame#Sensors QPushButton:hover {{color:{C.PRI};background:{C.PANEL2};}}
        QFrame#Sensors QPushButton#Safety {{color:{C.RED};}}
        """
        self.controls.setObjectName("Sensors")
        self.bar.setStyleSheet(style)
        self.experience.rail.setStyleSheet(style)
        self.pages.setStyleSheet(style)
        self.pages.setFont(px_font(13))
        self.experience.refresh_icons()
        if hasattr(self.experience,"motion"):
            from PyQt6.QtCore import QSignalBlocker
            with QSignalBlocker(self.experience.motion):
                self.experience.motion.setCurrentIndex({1.:0,.4:1,0.:2}[LOOK.motion])
        self.transcript.colors.rehighlight()
        self.reactor.updateGeometry()
        self.reactor.schedule()
        self.reactor.update()

    def open_productivity(self):
        self.experience.go("tasks")

    def about(self):
        QMessageBox.about(self.win, f"About {branding.NAME}", branding.ABOUT)

    def open_dialog(self, fn):
        if self.compact:
            self.toggle_compact()
        fn()

    def switch_page(self):
        if self.compact:
            self.toggle_compact()
        if self.win._confirm_overlay and self.win._confirm_overlay.isVisible():
            return
        self.win._close_popups()
        self.win._close_setup()
        self.win._close_controls()
        home = self.pages.currentWidget() is self.workspace
        stack = self.win._hud_cam_stack
        if home:
            self.primary.insertWidget(1, self.win._center_split, 1)
            self.pages.setCurrentWidget(self.page)
            self.experience.route="home"
            self.title.setText("Command Center")
            self.experience.refresh_icons()
        else:
            self.legacy_body.insertWidget(1, self.win._center_split, 5)
            self.pages.setCurrentWidget(self.workspace)
            self.experience.route="workspace"
            self.title.setText("Extended workspace")
            self.experience.refresh_icons()
        if stack.currentIndex() in (0, 3):
            stack.setCurrentWidget(self.reactor if home else self.win.hud)
        self.reflow()
        self.view.setToolTip("Open extended workspace" if home else "Return to command center")
        self.fade()

    def fade(self):
        if not LOOK.motion or self.pages.graphicsEffect() is not None:
            return
        effect = QGraphicsOpacityEffect(self.pages)
        self.pages.setGraphicsEffect(effect)
        anim = QPropertyAnimation(effect, b"opacity", effect)
        anim.setDuration(150)
        anim.setStartValue(.55)
        anim.setEndValue(1.)
        anim.finished.connect(lambda: self.pages.setGraphicsEffect(None))
        anim.start()

    def toggle_compact(self):
        w = self.win
        if not self.compact:
            if w._confirm_overlay and w._confirm_overlay.isVisible():
                return
            self.experience.go("home")
            self.normal_geometry = w.saveGeometry()
        self.compact = not self.compact
        w.showNormal()
        w.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, self.compact)
        self.experience.rail.setVisible(not self.compact)
        for widget in (self.sidebar, self.strip, self.session_info, self.settings, self.view, self.full):
            widget.setVisible(not self.compact)
        w.setMinimumSize(370 if self.compact else 540, 310 if self.compact else 440)
        if self.compact:
            w.resize(460, 370)
        elif self.normal_geometry:
            w.restoreGeometry(self.normal_geometry)
        w.show()
        self.reflow()

    def maximize(self):
        if self.compact:
            self.toggle_compact()
        self.win.showNormal() if self.win.isMaximized() else self.win.showMaximized()

    def hide_to_tray(self):
        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray.show()
            self.win.hide()

    def restore(self):
        self.win.show()
        if self.win.isMinimized():
            self.win.showNormal()
        self.win.raise_()
        self.win.activateWindow()
        self.tray.hide()

    def tray_activated(self, reason):
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.restore()

    def reflow(self):
        from PyQt6.QtWidgets import QBoxLayout
        width,height = self.win.width(),self.win.height()
        narrow = width < 980
        chat = self.experience.route=="chat"
        self.stage.setVisible(not chat)
        self.sidebar.setVisible(not self.compact and (chat or (width>=860 and height>=500)))
        self.title.setVisible(not self.compact and width>=790)
        self.wordmark.setVisible(width>=560 and not self.compact)
        self.demo.setVisible(not self.compact and width>=640)
        self.view.setVisible(not self.compact and width>=710)
        self.full.setVisible(not self.compact and width>=590)
        self.sensor.setVisible(not self.compact and width>=1030)
        self.strip.setVisible(not self.compact and height>=590 and (width>=1050 or 700<=width<860))
        self.heading.setVisible(not self.compact or height>340)
        self.grip.setVisible(not self.compact)
        self.experience.rail.layout().setSpacing(1 if height<530 else 6)
        for btn in self.experience.nav.values():
            btn.setFixedHeight(min(42,max(28,(height-100)//len(self.experience.nav))))
        self.controls.layout().setDirection(QBoxLayout.Direction.LeftToRight)
        self.controls.layout().setSpacing(4 if narrow else 9)
        for key,btn in self.sharing.items():
            btn.setVisible(not self.compact)
            btn.setText((key.title() if width<900 else "Share "+key) + (" •" if btn.isChecked() else ""))
            btn.setStyleSheet("padding:5px 3px;" if width<900 else "")
        for btn in (self.mic,self.cam):
            btn.setIconSize(QSize(16,16))
            btn.setMaximumWidth(38 if not self.compact and width<780 else 180)
            btn.setVisible(True)
        self.layout.setContentsMargins(10 if narrow else 24,10 if narrow else 18,10 if narrow else 24,12)
        self.update_privacy()

    def update_privacy(self):
        width = self.win.width()
        shared = [key for key,btn in self.sharing.items() if btn.isChecked()]
        if not self.win._cam_stop.is_set() and "camera" not in shared:
            shared.append("preview")
        if sensors.active().get("microphone"):
            shared.append("mic")
        self.privacy.setVisible(bool(shared))
        self.privacy.setToolTip("Active: " + ", ".join(shared))
        self.privacy.setText("●  "+(", ".join(shared) if width>890 else "Active"))
        self.mic.setToolTip(self.mic.text()+" (F4)")
        self.cam.setToolTip(self.cam.text())

    def toggle_camera(self):
        if self.win._cam_stop.is_set():
            self.win.start_camera_stream()
        else:
            self.win.stop_camera_stream()

    def emergency_stop(self):
        if not desktop_session.stopped():
            self.toggle_actions()

    def toggle_actions(self):
        if desktop_session.stopped():
            desktop_session.resume()
            self.stop_actions.setText("Stop actions")
        else:
            desktop_session.stop()
            if self.win.vision_page is not None:
                self.win.vision_page.close()
                if self.experience.route=="vision":
                    self.experience.go("home")
            from core import confirm
            confirm.resolve(False)
            for toggle in self.sharing.values():
                toggle.setChecked(False)
            sensors.stop_all()
            self.win.stop_camera_stream()
            self.stop_actions.setText("Resume actions")
        for toggle in self.sharing.values():
            toggle.setEnabled(not desktop_session.stopped())

    def refresh(self):
        if not self.win.isVisible() or self.win.isMinimized():
            return
        w = self.win
        from gui.metrics import _metrics
        snap = _metrics.snapshot()
        self.experience.sample(snap)
        for title, key in (("Processor", "cpu"), ("Memory", "mem")):
            self.values[title].setText(f"{snap[key]:.0f}%" if snap[key]>=0 else "N/A")
            self.bars[title].setValue(max(0,round(snap[key])))
        self.values["Network"].setText(f"{snap['net']:.2f} MB/s" if snap["net"]>=0 else "N/A")
        self.mic.setText("Unmute mic" if w._muted else "Mute mic")
        self.cam.setText("Start camera" if w._cam_stop.is_set() else "Stop camera")
        active = sensors.active().get("camera", [])
        self.update_privacy()
        self.sensor.setText("Camera active" if active or not w._cam_stop.is_set() else "Camera off")
        eng = desktop.engine()
        jobs, running = eng.store.dashboard() if eng else ([], [])
        profiles = eng.agents() if eng else {}
        self.values["Agent tasks"].setText((str(len(running)) + " running") if eng else "Offline")
        self.voice.set_agents(len(running))
        if bool(running) != getattr(self, "_running_jobs", False):
            self._running_jobs = bool(running)
            self.display_state()
        if running:
            self.session_info.setText(f"{jobs[0].get('agent', 'Agent')}   /   {jobs[0].get('title', 'Running task')}")
        else:
            self.session_info.setText("Agents   /   " + (f"{len(profiles)} available" if profiles else "Engine offline"))
        lines = ["AGENT STATUS", *(f"{name}   ·   " + ("running" if name in running else "idle") for name in profiles)]
        if not eng:
            lines.append("Task engine offline")
        lines += ["", "CURRENT TASKS", *(f"{t.get('title', '')}   ·   {t.get('status', '')}" for t in jobs)]
        for job in jobs:
            drive = job.get("drive")
            if drive and job["status"] == "running":
                line = ", ".join(drive["active"]) or drive["last"]
                lines.append(f'Hyperdrive   {job["agent"]}   {drive["stage"]}   {line}')
        if not jobs:
            lines.append("No current tasks")
        text = "\n".join(lines)
        if text != self.tasks.toPlainText():
            self.tasks.setPlainText(text)
        self.command_state()

    def record(self, text):
        kind, speaker, words = self.win._log._split(text)
        self.experience.record(kind,speaker,words)
        if kind in ("you","ai"):
            self.transcript.add(speaker,words)
            return
        view = self.activity
        cursor = view.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        if not view.document().isEmpty():
            cursor.insertBlock()
        cursor.insertText(f"{datetime.now():%H:%M}   {speaker}\n{words}\n")
        view.setTextCursor(cursor)
        if view is self.activity:
            summary = words
            if words.startswith("status="):
                from core.outcome import fields
                header = fields(words)
                if header.get("action") and header.get("status"):
                    summary = header["action"].replace("_", " ").capitalize() + " · " + header["status"]
            self.last_activity.setText(summary[:130])
            self.last_activity.show()
        if kind == "err":
            self.set_state("ERROR")

    def command_state(self):
        ready = self.online and callable(self.win.on_text_command)
        self.win._input.setEnabled(ready)
        self.win._workspace_send.setEnabled(ready)
        self.win._workspace_send.setToolTip("Send command" if ready else "Connect an AI provider first")
        self.command.setEnabled(ready)
        self.send_button.setEnabled(ready)
        self.transcript.update_ready(ready)
        interrupt = ready and callable(self.win.on_interrupt)
        self.stop.setEnabled(interrupt)
        self.stop.setToolTip("Stop speaking (Esc)" if interrupt else "Interrupt requires an active provider session")
        self.win._interrupt_btn.setEnabled(ready)
        self.win._interrupt_btn.setToolTip("Interrupt speech" if ready else "Connect an AI provider first")
        hint = "Ask NEXUS a question…" if ready else "Connect an AI provider in Settings to send commands"
        self.command.setPlaceholderText(hint)
        self.send_button.setToolTip("Send command" if ready else hint)
        self.command.setToolTip(hint)

    def send(self):
        if self.command.isEnabled() and self.command.text().strip():
            self.win._input.setText(self.command.text())
            self.command.clear()
            self.win._send()

    def set_online(self, value):
        self.online = value
        self.base_state = "Idle" if value else "Offline"
        self.tool_count = 0
        self.command_state()
        self.display_state()

    def tool(self, entering):
        self.tool_count = max(0, self.tool_count + (1 if entering else -1))
        self.transcript.update_ready(self.command.isEnabled())
        self.display_state()

    def voice_state(self, snap):
        from core.voice import VoiceState
        self.voice.set_state(snap)
        if snap.get("connected"):
            self.base_state = VoiceState.label(snap).title()
            self.display_state()

    def voice_levels(self, in_level, out_level):
        self.voice.set_levels(in_level, out_level)
        self.reactor.set_levels(in_level, out_level)

    def set_state(self, state):
        self.base_state = {"SLEEPING":"Idle", "MUTED":"Idle"}.get(state, state.title())
        self.display_state()

    def display_state(self):
        state = self.base_state
        if state != "Error" and not self.online:
            state = "Offline"
        elif state != "Error" and not self.voice.state.get("connected") and (self.tool_count or (
                state in ("Idle", "Listening") and getattr(self, "_running_jobs", False))):
            state = "Executing"
        hud = self.win.hud
        label_text = branding.hud_label(self.online, state)
        if hud.connection_label != label_text:
            hud.connection_label = label_text
            hud.setAccessibleDescription(label_text)
            hud.update()
        self.reactor.set_state(state)
        if self.experience.route=="chat":
            self.title.setText("Conversations   /   " + state)
        if state=="Offline":
            self.transcript.receive("")
        self.reactor.setAccessibleDescription(f"Assistant state: {state}")
        self.state_label.setText("●   " + state.upper())
        accent = C.RED if state == "Error" else C.TEXT_MED if state == "Offline" else C.PRI
        self.state_label.setStyleSheet(f"color:{accent}; background:{C.PANEL2}; border:1px solid {C.BORDER}; border-radius:9px; padding:3px 9px;")
