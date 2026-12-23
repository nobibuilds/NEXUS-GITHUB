"""Qt-thread-only Operator view. Workers publish task checkpoints through TaskStore."""
import threading
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit,
    QTreeWidget, QTreeWidgetItem, QPushButton, QProgressBar, QCheckBox, QComboBox)
from gui.theme import C
from gui.style import px_font
from core import desktop_session, undo, operator_recorder as recorder
from core.tasks import desktop
from core.operator_missions import control, ACTIVE
from core import command_scope


def map_rect(rect, bounds, ratio):
    x,y,w,h = rect
    if not (bounds.x() <= x < bounds.x()+bounds.width()*ratio and
            bounds.y() <= y < bounds.y()+bounds.height()*ratio):
        return
    return (bounds.x()+round((x-bounds.x())/ratio), bounds.y()+round((y-bounds.y())/ratio),
            max(1,round(w/ratio)),max(1,round(h/ratio)))


class Highlight(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint |
                         Qt.WindowType.WindowStaysOnTopHint | Qt.WindowType.WindowTransparentForInput |
                         Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.expiry = QTimer(self)
        self.expiry.setSingleShot(True)
        self.expiry.timeout.connect(self.hide)

    def paintEvent(self, event):
        from PyQt6.QtGui import QPainter, QPen, QColor
        p = QPainter(self)
        p.setPen(QPen(QColor(C.PRI), 3))
        p.drawRect(self.rect().adjusted(2, 2, -2, -2))
        if self.width()>30 and self.height()>15:
            p.drawLine(5,5,13,13)
            p.drawLine(13,5,13,13)
            p.drawLine(5,13,13,13)
        p.end()

    def mark(self, rect):
        guided = isinstance(rect,dict)
        ack = rect.get("displayed") if guided else None
        if guided:
            from core.screenview import _foreground
            if _foreground()[3]!=rect["hwnd"]:
                return
            rect = rect["rect"]
        x, y, w, h = rect
        from PyQt6.QtGui import QGuiApplication
        for screen in QGuiApplication.screens():
            bounds = screen.geometry()
            ratio = screen.devicePixelRatio()
            mapped = map_rect(rect,bounds,ratio)
            if mapped:
                px,py = mapped[:2]
                self.setGeometry(*mapped)
                self.show()
                import sys
                if sys.platform=="win32":
                    import ctypes
                    ctypes.windll.user32.SetWindowDisplayAffinity(int(self.winId()),0x11)
                self.expiry.start(3500 if guided else 850)
                if ack and self.isVisible() and self.geometry().contains(px,py):
                    if sys.platform=="win32":
                        import win32gui
                        actual = win32gui.GetWindowRect(int(self.winId()))
                        if any(abs(a-b)>2 for a,b in zip(actual,(x,y,x+w,y+h))):
                            return
                    ack.set()
                break


class OperatorPage(QWidget):
    notice = pyqtSignal(str, str)

    def __init__(self, center):
        super().__init__()
        self.center = center
        self.highlight = Highlight()
        self.last = None
        self.busy = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 20, 26, 20)
        layout.setSpacing(12)

        def label(text, size=13, color=C.TEXT_MED):
            widget = QLabel(text)
            widget.setTextFormat(Qt.TextFormat.PlainText)
            widget.setWordWrap(True)
            widget.setFont(px_font(size))
            widget.setStyleSheet(f"color:{color}")
            layout.addWidget(widget)
            return widget

        def row():
            line = QHBoxLayout()
            layout.addLayout(line)
            return line

        def button(line, title, fn):
            b = QPushButton(title)
            b.setFont(px_font(13))
            b.setMinimumHeight(34)
            b.clicked.connect(fn)
            line.addWidget(b)
            return b

        label("NEXUS  /  OPERATOR", 23, C.PRI)
        self.goal = QLineEdit()
        self.goal.setMaxLength(2000)
        self.goal.setPlaceholderText("Open Notepad then maximize it   •   or   create brief.docx: Project notes")
        self.goal.setMinimumHeight(38)
        line = row()
        line.addWidget(self.goal, 1)
        self.start = button(line, "Run mission", lambda: self.act("start"))
        self.goal.returnPressed.connect(lambda: self.act("start"))
        self.missions = QComboBox()
        queue = row()
        queue.addWidget(self.missions,1)
        button(queue,"Prioritize",lambda: self.act("prioritize"))
        button(queue,"Use verified steps",lambda: self.act("learn"))
        self.summary = label("No missions yet", 15, C.WHITE)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        layout.addWidget(self.progress)
        self.current = label("Ready")
        self.performance = label("")
        self.performance.hide()
        self.steps = QTreeWidget()
        self.steps.setHeaderLabels(["Step", "Target", "Outcome", "Evidence / next action"])
        self.steps.setColumnWidth(0, 125)
        self.steps.setColumnWidth(1, 155)
        self.steps.setColumnWidth(2, 105)
        self.steps.setMinimumHeight(145)
        self.steps.setRootIsDecorated(False)
        layout.addWidget(self.steps, 1)
        self.checkpoint = label("")
        line = row()
        self.controls = {}
        for k in ("pause", "resume", "redirect", "replan", "cancel"):
            self.controls[k] = button(line, k.title(), lambda _, a=k: self.act(a))
        self.stop = button(line, "Emergency stop", self.emergency)
        self.stop.setStyleSheet(f"color:{C.RED};border:1px solid {C.RED};padding:6px")
        self.enable = button(line, "Re-enable", self.center.toggle_actions)
        line = row()
        self.overlay = QCheckBox("Highlight controls")
        line.addWidget(self.overlay)
        self.record = button(line, "Record actions", self.recording)
        self.record.setCheckable(True)
        self.name = QLineEdit()
        self.name.setPlaceholderText("Routine name")
        line.addWidget(self.name)
        button(line, "Save", lambda: self.act("save"))
        button(line, "Load", lambda: self.act("load"))
        button(line, "Forget", lambda: self.act("forget"))
        self.note = label("Record captures verified routine app actions and metrics only. Edit steps above, separated by semicolons.")
        self.notice.connect(self.message)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)
        self.timer.start(650)

    def recording(self, checked):
        if checked:
            recorder.begin()
            self.record.setText("Stop recording")
            self.note.setText("Recording verified NEXUS app actions and metrics. No keystrokes or screen content.")
        else:
            self.record.setText("Record actions")
            self.goal.setText(recorder.end())
            self.note.setText("Review captured steps before saving.")

    def message(self, text, selected):
        self.busy = False
        self.note.setText(text)
        if selected:
            self.refresh()
            self.missions.setCurrentIndex(self.missions.findData(selected))

    def emergency(self):
        self.center.emergency_stop()
        self.act("stop")

    def act(self, action):
        if self.busy and action != "stop":
            return
        tid = self.missions.currentData() or ""
        goal, name = self.goal.text().strip(), self.name.text().strip()
        if action == "learn":
            try:
                self.goal.setText(recorder.from_checkpoint(desktop.engine().get(tid) if desktop.engine() else None))
                self.note.setText("Review and name these verified steps before saving.")
            except Exception as exc:
                self.note.setText(str(exc))
            return
        if action == "load":
            self.goal.setText(recorder.lookup(name))
            return
        self.busy = True

        def work():
            selected = ""
            try:
                if action == "start":
                    selected = command_scope.owner_submit(goal)["id"]
                    msg = "Queued " + selected
                elif action=="prioritize":
                    msg = "High queue priority" if desktop.ensure().prioritize(tid,"high") else "No active mission"
                elif action=="forget":
                    from memory.config_manager import forget_routine
                    forget_routine(name)
                    msg = "Forgot "+name if not recorder.lookup(name) else "Removal unverified"
                elif action == "save":
                    recorder.save(name, goal)
                    msg = "Saved and verified " + name
                else:
                    command = command_scope.issue(goal, "operator") if action == "redirect" else None
                    with command_scope.bind(command):
                        msg = control(action, tid, goal).splitlines()[0]
            except Exception as exc:
                msg = str(exc)
            self.notice.emit(msg, selected)

        threading.Thread(target=work, daemon=True, name="operator-control").start()

    def refresh(self):
        if not self.isVisible():
            return
        self.enable.setVisible(desktop_session.stopped())
        eng = desktop.engine()
        rows = eng.store.missions() if eng else []
        ids = [r["id"] for r in rows]
        if ids != [self.missions.itemData(i) for i in range(self.missions.count())]:
            current = self.missions.currentData()
            self.missions.clear()
            for r in rows:
                self.missions.addItem(r["id"] + "   " + r["title"], r["id"])
            if current in ids:
                self.missions.setCurrentIndex(ids.index(current))
        task = next((r for r in rows if r["id"] == self.missions.currentData()), {})
        status = task.get("status")
        for key, b in self.controls.items():
            b.setEnabled(status in ACTIVE and (key != "resume" or status == "paused")
                         and (key != "pause" or status != "paused"))
        self.checkpoint.setText("Undo available   /   " + (undo.peek() or "None"))
        perf = task.get("performance")
        drive = task.get("drive") if status == "running" else None
        self.performance.setVisible(bool(perf or drive))
        if drive and not perf:
            active = ", ".join(drive["active"]) or "—"
            self.performance.setText(
                f'HYPERDRIVE   {drive["stage"]}   {drive["completed"]} calls returned   '
                f'{drive["ai"]} agent turns   Active {active}   Last {drive["last"] or "—"}')
        if perf:
            active = ", ".join(perf["active"]) if status == "running" else ""
            self.performance.setText(
                f'HYPERDRIVE   {perf["elapsed"]:.1f}s   {perf["stage"]}   {perf["completed"]} operations   '
                f'{perf["ai"]} AI calls   {perf["sources"]} sources   CPU {perf["cpu"]}%   RAM {perf["ram"]} MB\n'
                f'{perf["verification"]}   Last tool {perf["last"] or "—"}   Active {active or "—"}')
        if not task or task == self.last:
            return
        self.last = task
        st = task.get("op_state", {})
        if task.get("operator_report"):
            events = task.get("events", [])
            st = {"phase":"Research", "tool":events[-1]["text"] if events else "",
                  "completed": int(status == "done"), "attempts": [
                   {"action":e["kind"], "status":"observed", "target":"researcher", "evidence":e["text"], "recovery":""}
                   for e in events[-25:]]}
        if perf:
            from core.research.hyperdrive import BUDGET
            phases = list(BUDGET)
            position = phases.index(perf["stage"]) if perf["stage"] in phases else len(phases)
            st.update(phase=perf["stage"], completed=position, upcoming=phases[position:])
        self.summary.setText(status.upper() + "    " + st.get("objective", task["title"]))
        n = st.get("completed", 0)
        pending = st.get("upcoming", [])
        self.progress.setValue(100 if status == "done" else min(99, int(100*n/max(1,n+len(pending)))))
        self.current.setText(task["error"] or "   •   ".join(filter(None, [
            st.get("phase") if status == "running" else status, st.get("application"), st.get("tool"),
            task.get("priority","normal")+" priority",f"{n} verified",
            f"{len(pending)} left" if pending else "",f"{st.get('repairs',0)} recoveries"])))
        self.steps.clear()
        for item in st.get("attempts", []):
            line = QTreeWidgetItem([item["action"], item["target"], item["status"], item["evidence"]])
            line.setToolTip(3, item["evidence"] + " " + item["recovery"])
            self.steps.addTopLevelItem(line)
        for p in pending:
            op, _, target = p.partition(" ")
            self.steps.addTopLevelItem(QTreeWidgetItem([op, target, "pending" if status in ACTIVE else "skipped"]))
