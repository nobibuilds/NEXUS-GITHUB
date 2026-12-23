"""Native planner, progress reports and optional read-only account views."""
from datetime import datetime
from threading import Thread

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QPlainTextEdit, QPushButton,
    QSpinBox, QSplitter, QTabWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)
from core import productivity as planner
from core.routines import desktop
from core.tasks import desktop as tasks
from gui.command_center import label
from gui.style import px_font
from gui.theme import C


def button(title, fn, primary=False):
    widget = QPushButton(title)
    widget.setAutoDefault(False)
    widget.clicked.connect(fn)
    if primary:
        widget.setObjectName("primary")
    return widget


class Editor(QDialog):
    def __init__(self, parent, row):
        super().__init__(parent)
        self.row = row
        self.engine = parent.engine
        self.setWindowTitle("Edit item" if row else "New item")
        self.resize(480, 350)
        form = QFormLayout(self)
        self.category = QComboBox()
        self.category.addItems([c.title() for c in planner.CATEGORIES])
        self.category.setToolTip("Choose Research to queue the question with the Research Agent.")
        self.title = QLineEdit()
        self.details = QPlainTextEdit()
        self.progress = QSpinBox()
        self.progress.setRange(0, 100)
        self.progress.setSuffix("%")
        self.when = QLineEdit()
        self.when.setPlaceholderText("Tomorrow at 9, every Monday at 8 or YYYY-MM-DD HH:MM")
        if row:
            self.title.setText(row["text"] or row["name"])
            self.when.setPlaceholderText("Keep " + self.engine.describe(row))
            self.category.setEnabled(False)
            if row["kind"] == "planner":
                self.category.setCurrentText(row["options"]["category"].title())
                self.details.setPlainText(row["options"].get("details", ""))
                self.progress.setValue(row["options"].get("progress", 0))
            else:
                self.category.addItem("Routine")
                self.category.setCurrentText("Routine")
                self.title.setEnabled(not row["system"])
        form.addRow("Type", self.category)
        form.addRow("Title or question", self.title)
        form.addRow("Schedule", self.when)
        form.addRow("Details", self.details)
        form.addRow("Progress", self.progress)
        self.category.currentTextChanged.connect(self.configure)
        self.configure()
        self.error = label("", 13)
        self.error.setWordWrap(True)
        form.addRow(self.error)
        form.addRow(button("Save item", self.save, True))

    def configure(self):
        category = self.category.currentText().lower()
        self.progress.setEnabled(category in ("todo", "project", "assignment", "exam"))
        self.details.setEnabled(category != "routine")
        if not self.progress.isEnabled():
            self.progress.setValue(0)

    def save(self):
        title = self.title.text().strip()
        when = self.when.text().strip()
        try:
            if self.row and self.row["kind"] != "planner":
                fields = {}
                if not self.row["system"]:
                    if not title:
                        raise ValueError("Enter the routine text.")
                    fields.update(text=title, name=title[:80])
                if when:
                    fields["trigger"] = planner.schedule(when, datetime.now())
                self.engine.update(self.row["id"], **fields)
            else:
                values = {"title": title, "details": self.details.toPlainText()}
                if when:
                    values["when"] = when
                if self.row:
                    if self.progress.isEnabled() and self.progress.value() != self.row["options"]["progress"]:
                        values["progress"] = self.progress.value()
                    planner.change(self.engine, self.row["id"], "edit", **values)
                else:
                    planner.create(self.engine, self.category.currentText().lower(), **values,
                                   progress=self.progress.value())
            self.accept()
        except (ValueError, OSError, OverflowError) as exc:
            self.error.setText(str(exc))


class Accounts(QWidget):
    received = pyqtSignal(int, str, object, str)

    def __init__(self):
        super().__init__()
        self.credentials = {}
        self.generation = 0
        layout = QVBoxLayout(self)
        layout.addWidget(label("Read-only Google access", 18, bold=True))
        help_text = label("Select your Google Desktop OAuth client JSON and approve access in the browser. "
                          "Closing Productivity clears the session. Only event titles, times, senders and subjects are displayed.")
        help_text.setWordWrap(True)
        layout.addWidget(help_text)
        row = QHBoxLayout()
        layout.addLayout(row)
        self.buttons = {}
        for service in ("Calendar", "Gmail"):
            control = button("Connect " + service, lambda _, name=service: self.fetch(name))
            row.addWidget(control)
            self.buttons[service] = control
        row.addWidget(button("Disconnect all", self.disconnect_all))
        self.content = QPlainTextEdit()
        self.content.setReadOnly(True)
        layout.addWidget(self.content)
        self.received.connect(self.display)

    def disconnect_all(self):
        self.generation += 1
        self.credentials.clear()
        for name, btn in self.buttons.items():
            btn.setText("Connect " + name)
            btn.setEnabled(True)
        self.content.clear()

    def fetch(self, name):
        from core import organizer_accounts as accounts
        credentials = self.credentials.get(name)
        path = None
        if credentials is None:
            path = QFileDialog.getOpenFileName(self, "Select Google Desktop OAuth client", "", "JSON (*.json)")[0]
            if not path:
                return
        generation = self.generation
        self.buttons[name].setDisabled(True)
        self.content.setPlainText("Waiting for " + name + "…")
        def worker():
            try:
                auth = credentials or accounts.authorize(name, path)
                lines = accounts.read(name, auth)
                title = "Next seven days" if name == "Calendar" else "Latest unread inbox messages"
                result = title + "\n\n" + ("\n\n".join(lines) or "No items found.")
            except Exception as exc:
                auth = None
                result = f"{name} unavailable ({type(exc).__name__}). Check consent, client file, API access and connection."
            self.received.emit(generation, name, auth, result)
        Thread(target=worker, name="read-" + name, daemon=True).start()

    def display(self, generation, name, auth, result):
        if generation != self.generation:
            return
        self.credentials[name] = auth
        self.buttons[name].setEnabled(True)
        self.buttons[name].setText(("Refresh " if auth else "Connect ") + name)
        self.content.setPlainText(result)


class ProductivityPage(QDialog):
    def __init__(self, win):
        super().__init__(win)
        self.setWindowTitle("NEXUS Productivity")
        self.resize(1060, 660)
        self.setFont(px_font(14))
        self.setStyleSheet(f"""
            QWidget {{background:{C.BG}; color:{C.WHITE}}}
            QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QTableWidget {{
                background:{C.PANEL}; padding:8px; border:1px solid {C.BORDER}; border-radius:7px}}
            QPushButton, QTabBar::tab {{background:{C.PANEL2}; padding:8px 12px;
                border:1px solid {C.BORDER}; border-radius:6px}}
            QPushButton:hover, QTabBar::tab:selected {{color:{C.PRI};border-color:{C.PRI}}}
            QPushButton#primary {{background:{C.PRI};color:{C.BG};font-weight:bold}}
            QPushButton:disabled {{color:{C.TEXT_DIM}}}
            QHeaderView::section {{background:{C.PANEL};color:{C.TEXT_MED};padding:7px;border:none}}
            QTableWidget::item:selected {{background:{C.PRI_GHO};color:{C.PRI}}}
            QTabWidget::pane {{border:none}}
            QFrame#metric {{background:{C.PANEL};border:1px solid {C.BORDER};border-radius:9px}}
            QTableWidget::item {{padding:4px}}
        """)
        self.engine = desktop.engine()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 18, 22, 18)
        layout.setSpacing(12)
        top = QHBoxLayout()
        top.addWidget(label("Tasks and Automations", 23, bold=True))
        top.addStretch()
        self.date = label("", 14, C.TEXT_MED)
        top.addWidget(self.date)
        top.addWidget(button("New item", lambda: self.edit(None), True))
        layout.addLayout(top)
        self.quick = QLineEdit()
        self.quick.setPlaceholderText("Remind me to take a break in two hours")
        self.quick.returnPressed.connect(self.submit)
        entry = QHBoxLayout()
        entry.addWidget(self.quick, 1)
        entry.addWidget(button("Run", self.submit))
        layout.addLayout(entry)
        metrics = QHBoxLayout()
        self.stats = []
        for title in ("Open items", "Due today", "Overdue", "Agents running"):
            card = QFrame()
            card.setObjectName("metric")
            line = QHBoxLayout(card)
            value = label("0", 23, C.PRI, True)
            self.stats.append(value)
            line.addWidget(value)
            line.addWidget(label(title, 14, C.TEXT_MED), 1)
            metrics.addWidget(card)
        layout.addLayout(metrics)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        agenda = QWidget()
        self.tabs.addTab(agenda, "Agenda")
        body = QVBoxLayout(agenda)
        split = QSplitter()
        body.addWidget(split, 1)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Item", "Type", "Next / due", "Status"])
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        split.addWidget(self.table)
        info = QWidget()
        info_layout = QVBoxLayout(info)
        info_layout.setContentsMargins(10, 0, 0, 0)
        self.selection = label("Details", 17, C.PRI, True)
        self.selection.setTextFormat(Qt.TextFormat.PlainText)
        self.selection.setWordWrap(True)
        info_layout.addWidget(self.selection)
        self.detail = QPlainTextEdit()
        self.detail.setReadOnly(True)
        self.detail.setPlaceholderText("Select an item to inspect its schedule and activity.")
        info_layout.addWidget(self.detail)
        split.addWidget(info)
        split.setSizes([690, 300])
        controls = QHBoxLayout()
        body.addLayout(controls)
        self.buttons = {}
        for name in ("Edit", "Complete", "Pause", "Resume", "Cancel", "Delete"):
            self.buttons[name] = button(name, lambda _, op=name.lower(): self.act(op))
            controls.addWidget(self.buttons[name])
        self.reports = []
        for title in ("Today", "This week", "Agent activity"):
            pane = QPlainTextEdit()
            pane.setReadOnly(True)
            self.tabs.addTab(pane, title)
            self.reports.append(pane)
        self.accounts = Accounts()
        self.tabs.addTab(self.accounts, "Calendar and email")
        self.status = label("", 13, C.TEXT_MED)
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.rows = []
        self.table.itemSelectionChanged.connect(self.inspect)
        self.table.cellDoubleClicked.connect(lambda *_: self.act("edit"))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.refresh)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self.timer.start(3000)

    def hideEvent(self, event):
        self.timer.stop()
        self.accounts.disconnect_all()
        super().hideEvent(event)

    def submit(self):
        if not self.engine:
            return
        try:
            result = planner.command(self.engine, self.quick.text())
            self.status.setText(result.splitlines()[0][:180])
            self.quick.clear()
            self.refresh()
            self.tabs.setCurrentIndex(2 if result.startswith("This week") else 1 if result.startswith("Today") else 0)
        except (ValueError, OSError, OverflowError) as exc:
            self.status.setText(str(exc))

    def selected(self):
        i = self.table.currentRow()
        return self.rows[i] if 0 <= i < len(self.rows) else None

    def edit(self, row):
        if not self.engine:
            return
        if Editor(self, row).exec():
            self.status.setText("Saved.")
            self.refresh()

    def act(self, op):
        row = self.selected()
        if not row:
            return
        if op == "edit":
            self.edit(row)
            return
        try:
            if row["kind"] == "planner":
                planner.change(self.engine, row["id"], op)
            elif op == "delete":
                self.engine.remove(row["id"])
            else:
                self.engine.update(row["id"], enabled=op == "resume")
                if row.get("builtin") == "briefing":
                    desktop.mirror_brief_switch(op == "resume")
            self.status.clear()
            self.refresh()
        except (ValueError, OSError) as exc:
            self.status.setText(str(exc))

    def inspect(self):
        row = self.selected()
        for btn in self.buttons.values():
            btn.setEnabled(False)
            btn.setToolTip("Select a task or automation first")
        if not row:
            self.selection.setText("Details")
            self.detail.clear()
            return
        self.selection.setText(row["name"])
        local = row["kind"] == "planner"
        state = planner.state(row) if local else "active" if row["enabled"] else "paused"
        opts = row["options"]
        self.buttons["Edit"].setEnabled(True)
        self.buttons["Complete"].setEnabled(local and state in planner.OPEN and opts["category"] in planner.UNDATED)
        self.buttons["Pause"].setEnabled(state == "active")
        self.buttons["Resume"].setEnabled(state == "paused")
        self.buttons["Cancel"].setEnabled(local and state in planner.OPEN | {"paused"})
        self.buttons["Delete"].setEnabled(not row["system"])
        for name, btn in self.buttons.items():
            btn.setToolTip(name if btn.isEnabled() else f"{name} is unavailable for this {state} item")
        notes = row["text"] if row["text"] != row["name"] else ""
        self.detail.setPlainText("\n\n".join(filter(None, [
            self.engine.describe(row), notes, opts.get("details"), row["last_result"]])))

    def refresh(self):
        self.engine = desktop.engine()
        if not self.engine:
            self.status.setText("Scheduler unavailable.")
            return
        rows = sorted(self.engine.list(), key=lambda r: (not r["enabled"], r["next_ts"] or float("inf"), r["name"]))
        if rows != self.rows:
            selected = (self.selected() or {}).get("id")
            self.rows = rows
            self.table.blockSignals(True)
            self.table.setRowCount(len(rows))
            index = 0
            for i, row in enumerate(rows):
                if row["id"] == selected:
                    index = i
                local = row["kind"] == "planner"
                opts = row["options"]
                state = planner.state(row) if local else "active" if row["enabled"] else "paused"
                if opts.get("progress"):
                    state += f"  {opts['progress']}%"
                date = planner.stamp(row["next_ts"]) if row["next_ts"] else self.engine.describe(row)
                for col, text in enumerate((row["name"], opts.get("category", row["kind"]).title(), date, state)):
                    self.table.setItem(i, col, QTableWidgetItem(text))
            self.table.selectRow(index)
            self.table.blockSignals(False)
            self.inspect()
        engine = tasks.engine()
        jobs = engine.list(40) if engine else []
        active = [r for r in rows if r["kind"] == "planner" and planner.state(r) in planner.OPEN]
        overdue = sum(planner.state(r) == "overdue" for r in active)
        running = sum(j["status"] == "running" for j in jobs)
        now = datetime.now()
        self.date.setText(now.strftime("%A, %d %B"))
        due = sum(bool(r["next_ts"]) and datetime.fromtimestamp(r["next_ts"]).date() == now.date() for r in active)
        for widget, count in zip(self.stats, (len(active), due, overdue, running)):
            widget.setText(str(count))
        activity = "\n\n".join(f"{j['agent']}   ·   {j['status']}   ·   {j['title']}\n"
                               + (j["error"] or (j["events"] or [{}])[-1].get("text", "")) for j in jobs)
        for pane, text in zip(self.reports, (planner.summary(self.engine), planner.summary(self.engine, True),
                                              activity or "No agent activity yet.")):
            if pane.toPlainText() != text:
                pane.setPlainText(text)
