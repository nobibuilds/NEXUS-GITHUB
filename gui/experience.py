"""Session views, keyboard navigation and optional low-volume audio cues."""
import math
import struct
import tempfile
import time
import wave
from collections import deque
from pathlib import Path
from PyQt6.QtCore import Qt, QPointF, QTimer, QUrl
from PyQt6.QtGui import QColor, QPainter, QPen, QPolygonF, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QApplication, QCheckBox, QComboBox, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget, QTreeWidget, QTreeWidgetItem)
from gui.identity import icon_button, glyph
from gui.style import px_font
from gui.theme import C
from gui.look import LOOK
from memory.config_manager import load_api_keys, update_config


PAGES = {"home":"Command Center", "chat":"Conversations", "vision":"NEXUS Vision",
         "agents":"AI Agents", "tasks":"Tasks and Automations", "memory":"Personal Memory",
         "monitor":"System Monitor", "settings":"Settings", "logs":"Activity and Security Logs"}
from core.features import enabled
if enabled("operator_missions"):
    PAGES["operator"] = "NEXUS Operator"
if enabled("omnivision"):
    PAGES["omnivision"] = "NEXUS Omnivision"


class Sounds:
    tones = {"Startup": (392,587,784), "Wake word": (523,784), "Task completion": (659,988),
             "Notifications": (698,), "Errors": (392,294)}

    def __init__(self, win):
        self.win = win
        cfg = load_api_keys().get("desktop_sounds")
        self.enabled = cfg.copy() if isinstance(cfg,dict) else {}
        self.effects = {}
        self.last = {}
        self.directory = None
        self.available = False
        if QApplication.platformName() not in ("offscreen","minimal"):
            try:
                from PyQt6.QtMultimedia import QMediaDevices
                self.available = bool(QMediaDevices.audioOutputs())
            except (ImportError,RuntimeError):
                pass

    def change(self, key, value):
        self.enabled[key] = value
        try:
            update_config(desktop_sounds=self.enabled)
        except (OSError, RuntimeError, ValueError) as exc:
            self.win._log_sig.emit(f"ERR: Sound preference applies only this session. {exc}")
        if value:
            self.play(key)

    def play(self, key):
        if not self.available or not self.enabled.get(key, True):
            return
        now = time.monotonic()
        if now-self.last.get(key,-10)<4 or now-self.last.get("*",-10)<.6:
            return
        self.last[key] = self.last["*"] = now
        try:
            if key not in self.effects:
                from PyQt6.QtMultimedia import QSoundEffect
                if self.directory is None:
                    self.directory = tempfile.TemporaryDirectory(prefix="nexus-tones-")
                path = Path(self.directory.name) / (key + ".wav")
                samples = bytearray()
                for freq in self.tones[key]:
                    for i in range(3528):
                        s = math.sin(math.tau * freq * i / 44100) * math.sin(math.pi*i/3528)**2
                        samples.extend(struct.pack("<h",int(22000*s)))
                with wave.open(str(path),"wb") as f:
                    f.setparams((1,2,44100,0,"NONE",""))
                    f.writeframes(samples)
                effect = QSoundEffect(self.win)
                effect.setSource(QUrl.fromLocalFile(str(path)))
                effect.setVolume(.1)
                self.effects[key] = effect
            self.effects[key].play()
        except (OSError,ImportError,RuntimeError) as exc:
            print(f"[NEXUS] Audio cue unavailable: {exc}")
            self.available = False


class Trace(QWidget):
    def __init__(self):
        super().__init__()
        self.values = deque(maxlen=90)
        self.setMinimumHeight(30)

    def paintEvent(self,event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(QPen(QColor(C.BORDER),1))
        for y in range(4):
            p.drawLine(0,int((self.height()-2)*y/3),self.width(),int((self.height()-2)*y/3))
        pts = QPolygonF([QPointF((90-len(self.values)+i)*self.width()/89,
                        2+(1-v/100)*(self.height()-4)) for i,v in enumerate(self.values)])
        p.setPen(QPen(QColor(C.PRI),1.65))
        p.drawPolyline(pts)
        p.end()


class Experience:
    def __init__(self, center):
        self.c = center
        w = center.win
        self.route = "home"
        self.views = {}
        self.sounds = Sounds(w)
        self.minimize_tray = bool(load_api_keys().get("minimize_to_tray",False))
        self.rail = QFrame()
        self.rail.setObjectName("Rail")
        self.rail.setFixedWidth(68)
        layout = QVBoxLayout(self.rail)
        layout.setContentsMargins(0,16,0,12)
        layout.setSpacing(5)
        self.nav = {}
        for i,(key,title) in enumerate(PAGES.items(),1):
            if key=="settings":
                layout.addStretch()
            btn = icon_button(QPushButton(),key,21)
            btn.setCheckable(True)
            shortcut = "Ctrl+Shift+O" if key=="omnivision" else "Ctrl+0" if i == 10 else f"Ctrl+{i}"
            btn.setToolTip(f"{title}    {shortcut}")
            btn.setAccessibleName(title)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _, k=key: self.go(k))
            layout.addWidget(btn,0,Qt.AlignmentFlag.AlignHCenter)
            self.nav[key] = btn
            QShortcut(QKeySequence(shortcut),w).activated.connect(lambda k=key: self.go(k))
        QShortcut(QKeySequence("Ctrl+K"),w).activated.connect(self.activate)
        QShortcut(QKeySequence("Ctrl+F"),w).activated.connect(self.search)
        from core.hotkey import PushToTalk
        w._activate_sig.connect(self.activate)
        self.hotkey = PushToTalk(lambda held: w._activate_sig.emit() if held else None,
                                 chord=("ctrl","alt","f9"))
        self.scope = self.hotkey.start()
        if self.scope != "global":
            QShortcut(QKeySequence("Ctrl+Alt+F9"),w).activated.connect(self.activate)
        QApplication.instance().aboutToQuit.connect(self.hotkey.stop)
        self.events = deque(maxlen=400)
        self.traces = {}
        self.refresh_icons()
        QTimer.singleShot(350, lambda: self.sounds.play("Startup"))

    def refresh_icons(self):
        for key,btn in self.nav.items():
            btn.setChecked(key==self.route)
            btn.setIcon(glyph(key,C.PRI if btn.isChecked() else C.TEXT_MED))

    def demo_menu(self):
        """Navigation only. Never send a prompt, enable a device or grant access."""
        from PyQt6.QtWidgets import QMenu
        menu = QMenu(self.c.win)
        menu.setFont(px_font(14))
        menu.addSection("Live demo   /   Local controls")
        for title, key in (("Command Center", "home"), ("Open an image · detect people", "vision"),
                           ("Save and recall a note", "memory"), ("Schedule a reminder", "tasks"),
                           ("Inspect system readings", "monitor"), ("Inspect activity", "logs")):
            menu.addAction(title).triggered.connect(lambda _, k=key: self.go(k))
        menu.addAction("Toggle floating assistant").triggered.connect(self.c.toggle_compact)
        menu.addSection("Requires setup or permission")
        for title, key in (("Voice and provider settings", "settings"),
                           ("Talk or request a desktop action", "chat"),
                           ("Share a screen or camera frame", "vision"),
                           ("Run an agent task", "agents")):
            menu.addAction(title).triggered.connect(lambda _, k=key: self.go(k))
        def show():
            if not self.c.win._confirm_overlay or not self.c.win._confirm_overlay.isVisible():
                menu.popup(self.c.bar.mapToGlobal(self.c.bar.rect().bottomLeft()))
        QShortcut(QKeySequence("Ctrl+Shift+D"), self.c.win).activated.connect(show)
        return menu

    def activate(self):
        self.c.restore()
        self.go("home")
        if self.c.command.isEnabled():
            self.c.command.setFocus()

    def search(self):
        self.go("chat")
        self.c.transcript.search.setFocus()

    def go(self, key):
        c,w = self.c,self.c.win
        if w._confirm_overlay and w._confirm_overlay.isVisible():
            self.refresh_icons()
            return
        w._close_popups()
        if c.compact:
            c.toggle_compact()
        if c.pages.currentWidget() is c.workspace:
            c.switch_page()
        self.route = key
        if key in ("home","chat"):
            c.pages.setCurrentWidget(c.page)
            if key=="chat":
                c.side.setCurrentIndex(0)
        else:
            if key not in self.views:
                try:
                    self.create(key)
                except (OSError, RuntimeError, ValueError, ImportError) as exc:
                    w._log_sig.emit(f"ERR: Could not open {key}. {exc}")
                    self.go("home")
                    return
            page, scroll = self.views[key]
            c.pages.setCurrentWidget(scroll)
            page.show()
            if key=="memory" and not page.detail.document().isModified():
                page.safe(page.refresh)
            if key=="agents":
                page.safe(page.refresh)
            if key=="logs":
                self.filter_logs()
        c.title.setText(PAGES[key]+("   /   "+c.reactor.state if key=="chat" else ""))
        self.refresh_icons()
        c.reflow()
        c.fade()

    def create(self,key):
        from gui.agent_workspace import AgentsPage, MemoryPage
        from gui.productivity import ProductivityPage
        from gui.vision_page import VisionPage
        w = self.c.win
        if key=="vision":
            page = w.vision_page or VisionPage(w)
            w.vision_page = page
        elif key=="omnivision":
            from gui.omnivision_page import OmnivisionPage
            page = OmnivisionPage(self.c)
        elif key=="operator":
            from gui.operator_page import OperatorPage
            page = OperatorPage(self.c)
        elif key=="tasks":
            page = getattr(self.c,"planner_page",None) or ProductivityPage(w)
            self.c.planner_page = page
        elif key in ("agents","memory"):
            page = (AgentsPage if key=="agents" else MemoryPage)(w)
        else:
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(32,24,32,24)
            layout.setSpacing(14)
            heading = QLabel(PAGES[key])
            heading.setFont(px_font(24))
            layout.addWidget(heading)
            getattr(self,"build_"+key)(layout)
        if key in {"agents","memory","vision","tasks"}:
            page.rejected.connect(lambda: self.go("home") if self.route==key else None)
        page.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose,False)
        page.setWindowFlags(Qt.WindowType.Widget)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setWidget(page)
        self.views[key] = (page,scroll)
        self.c.pages.addWidget(scroll)

    def build_settings(self,layout):
        w = self.c.win
        grid = QGridLayout()
        layout.addLayout(grid)
        for i,(name,slot) in enumerate([("Engine and providers",w._open_providers),
                ("Audio devices",w._open_audio_devices),("Voice settings",w._open_voice_settings),
                ("Appearance",w._open_appearance),
                ("Assistant identity",w._open_customize),("Plugins",w._open_plugin_manager),
                ("About NEXUS",self.c.about)]):
            b = QPushButton(name)
            b.clicked.connect(lambda _,fn=slot:self.c.open_dialog(fn))
            grid.addWidget(b,i//2,i%2)
        from core.paths import is_compiled
        if is_compiled():
            from gui.windows_setup import Setup
            def devices():
                dialog = Setup(w, first=False)
                dialog.exec()
                dialog.deleteLater()
            b = QPushButton("Devices and privacy")
            b.clicked.connect(devices)
            grid.addWidget(b, 4, 0)
            startup = QCheckBox("Launch at Windows sign-in")
            startup.setChecked(w._check_autostart())
            def change_startup():
                w._toggle_autostart()
                startup.setChecked(w._check_autostart())
            startup.clicked.connect(change_startup)
            grid.addWidget(startup, 4, 1)
        layout.addWidget(QLabel("Appearance and window behavior"))
        row = QHBoxLayout()
        layout.addLayout(row)
        for title,hx in [("Polar cyan","#50eaff"),("Ion blue","#589bff"),("Ultraviolet","#ad88ff")]:
            b = QPushButton(title)
            b.clicked.connect(lambda _,value=hx:w._set_accent(value))
            row.addWidget(b)
        motion = QComboBox()
        motion.addItems(["Full motion","Calm motion","Reduced motion"])
        motion.setCurrentIndex({1.:0,.4:1,0.:2}[LOOK.motion])
        motion.currentIndexChanged.connect(lambda i:LOOK.set("motion",("full","calm","off")[i]))
        row.addWidget(motion)
        self.motion = motion
        tray = QCheckBox("Minimize to system tray")
        tray.setChecked(self.minimize_tray)
        tray.setEnabled(self.c.to_tray.isEnabled())
        tray.setToolTip(self.c.to_tray.toolTip())
        tray.toggled.connect(self.set_minimize)
        layout.addWidget(tray)
        layout.addWidget(QLabel("Sound cues"))
        cues = QGridLayout()
        layout.addLayout(cues)
        for i,key in enumerate(self.sounds.tones):
            b = QCheckBox(key)
            b.setChecked(self.sounds.enabled.get(key,True))
            b.setEnabled(self.sounds.available)
            b.setToolTip("Play this cue on activation" if b.isEnabled() else "No audio output detected at startup")
            b.toggled.connect(lambda value,k=key:self.sounds.change(k,value))
            cues.addWidget(b,i//3,i%3)
        help_text = QLabel(f"Ctrl+Alt+F9   Activate ({self.scope})     •     Ctrl+1–9   Navigate     •     Ctrl+K   Command\n"
                           "Ctrl+F   Search conversation     •     F4   Mute     •     F11   Fullscreen     •     Esc   Interrupt")
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        layout.addStretch()

    def set_minimize(self,value):
        self.minimize_tray = value
        try:
            update_config(minimize_to_tray=value)
        except (OSError, RuntimeError, ValueError) as exc:
            self.c.win._log_sig.emit(f"ERR: Tray preference applies only this session. {exc}")

    def build_monitor(self,layout):
        self.readout = QLabel()
        layout.addWidget(self.readout)
        for key,title in [("cpu","Processor"),("mem","Memory"),("gpu","Graphics")]:
            value = QLabel(title)
            line = Trace()
            layout.addWidget(value)
            layout.addWidget(line,1)
            self.traces[key] = (value,line,title)
        self.c.refresh()

    def sample(self,snap):
        if not self.traces:
            return
        for key,(label,line,title) in self.traces.items():
            v = snap[key]
            label.setText(title + (f"    {v:.1f}%" if v>=0 else "    Unavailable"))
            line.setVisible(v>=0)
            if v>=0:
                line.values.append(v)
                line.update()
        tmp = snap["tmp"]
        network = f"{snap['net']:.2f} MB/s" if snap["net"]>=0 else "Unavailable"
        self.readout.setText(f"Network   {network}      •      Temperature   " +
                             (f"{tmp:.0f} °C" if tmp>0 else "Unavailable"))

    def build_logs(self,layout):
        self.query = QLineEdit()
        self.query.setPlaceholderText("Filter this session’s events")
        self.query.setClearButtonEnabled(True)
        self.query.textChanged.connect(self.filter_logs)
        layout.addWidget(self.query)
        self.logs = QTreeWidget()
        self.logs.setHeaderLabels(["Time","Source","Event"])
        self.logs.setRootIsDecorated(False)
        self.logs.setWordWrap(True)
        self.logs.setColumnWidth(0,105)
        self.logs.setColumnWidth(1,126)
        layout.addWidget(self.logs)

    def filter_logs(self):
        query = self.query.text().casefold()
        self.logs.clear()
        for row in reversed(self.events):
            if query in " ".join(row).casefold():
                self.logs.addTopLevelItem(QTreeWidgetItem(list(row)))

    def record(self,kind,speaker,words):
        if kind in ("ai","you"):
            return
        if kind=="err":
            self.sounds.play("Errors")
        elif words.startswith("Awake — wake word"):
            self.sounds.play("Wake word")
        elif words.startswith("Background task finished"):
            self.sounds.play("Task completion")
        from core.privacy import redact
        self.events.append((time.strftime("%H:%M:%S"),redact(speaker),redact(words)))
        if self.route=="logs" and self.query.text().casefold() in " ".join(self.events[-1]).casefold():
            self.logs.insertTopLevelItem(0,QTreeWidgetItem(list(self.events[-1])))
            if self.logs.topLevelItemCount()>400:
                self.logs.takeTopLevelItem(400)
