"""Native task inspection and personal memory controls."""
from datetime import datetime

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QVBoxLayout,
)
from core.tasks import desktop
from core.tasks.engine import ACTIVE
from gui.style import px_font
from gui.theme import C
from memory import history, memory_manager as facts


class Workspace(QDialog):
    def __init__(self, parent, title):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("NEXUS  /  " + title)
        self.resize(860, 510)
        self.setFont(px_font(14))
        self.setStyleSheet(f"""
            QDialog {{background:{C.BG}}}
            QWidget {{color:{C.WHITE}}}
            QListWidget,QPlainTextEdit,QLineEdit,QComboBox,QPushButton,QAbstractItemView {{
                background:{C.PANEL};border:1px solid {C.BORDER};border-radius:5px;padding:8px}}
            QListWidget::item {{padding:7px}}
            QListWidget::item:selected,QPushButton:hover {{background:{C.PANEL2};color:{C.PRI}}}
            QPushButton:disabled {{color:{C.TEXT_DIM}}}
        """)
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(20, 20, 20, 20)
        self.heading = QLabel(title)
        self.heading.setFont(px_font(19))
        self.layout_box.addWidget(self.heading)
        self.top = QHBoxLayout()
        self.layout_box.addLayout(self.top)
        split = QSplitter()
        self.rows = QListWidget()
        self.detail = QPlainTextEdit()
        split.addWidget(self.rows)
        split.addWidget(self.detail)
        split.setSizes([340, 480])
        self.layout_box.addWidget(split, 1)
        self.bottom = QHBoxLayout()
        self.layout_box.addLayout(self.bottom)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.layout_box.addWidget(self.status)
        self.rows.currentRowChanged.connect(lambda _: self.safe(self.inspect))

    def safe(self, action):
        try:
            action()
        except Exception as error:
            self.status.setText(str(error))

    def button(self, title, action):
        button = QPushButton(title)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: self.safe(action))
        self.bottom.addWidget(button)
        return button


class AgentsPage(Workspace):
    def __init__(self, parent):
        super().__init__(parent, "AI Agents")
        self.engine = desktop.ensure()
        self.detail.setReadOnly(True)
        self.agent = QComboBox()
        self.agent.addItem("Automatic routing", "auto")
        for profile in self.engine.agents().values():
            self.agent.addItem(profile.title, profile.name)
            self.agent.setItemData(self.agent.count()-1, profile.description + "\n" +
                                   ", ".join(profile.tools), Qt.ItemDataRole.ToolTipRole)
        self.request = QLineEdit()
        self.request.setPlaceholderText("Describe a task to queue")
        self.top.addWidget(self.agent)
        self.top.addWidget(self.request, 1)
        self.files = []
        self.attach = self.button("Attach files", self.choose)
        self.button("Queue task", self.submit)
        self.bottom.addStretch()
        self.pause = self.button("Pause", self.toggle)
        self.cancel = self.button("Cancel task", lambda: self.change(self.engine.cancel))
        self.tasks = []
        self.timer = QTimer(self)
        self.timer.timeout.connect(lambda: self.safe(self.refresh))
        self.timer.setInterval(1200)
        self.safe(self.refresh)

    def showEvent(self,event):
        super().showEvent(event)
        self.timer.start()
        self.safe(self.refresh)

    def hideEvent(self,event):
        self.timer.stop()
        super().hideEvent(event)

    def choose(self):
        self.files = QFileDialog.getOpenFileNames(self, "Attach copies to task")[0]
        self.attach.setText(f"Attachments ({len(self.files)})")

    def submit(self):
        task = self.engine.start(self.request.text(), agent=self.agent.currentData(),
                                 files=self.files, deliver="panel")
        self.files = []
        self.attach.setText("Attach files")
        self.request.clear()
        self.refresh(task["id"])

    def selected(self):
        index = self.rows.currentRow()
        return self.tasks[index] if 0 <= index < len(self.tasks) else {}

    def change(self, action):
        task = self.selected()
        if task:
            action(task["id"])
            self.refresh()

    def toggle(self):
        self.change(self.engine.resume if self.selected().get("status") == "paused" else self.engine.pause)

    def refresh(self, focus=None):
        selected = focus or self.selected().get("id")
        tasks = self.engine.store.all()[::-1]
        if tasks == self.tasks and self.status.text() and not focus:
            return
        self.tasks = tasks
        self.rows.blockSignals(True)
        self.rows.clear()
        index = 0
        for i, task in enumerate(tasks):
            if task["id"] == selected:
                index = i
            self.rows.addItem(f"{task['status'].upper()}   /   {task['agent']}\n{task['title']}")
        self.rows.setCurrentRow(index)
        self.rows.blockSignals(False)
        self.inspect()
        self.status.setText("    ·    ".join(
            f"{label} {sum(t['status'] in states for t in tasks)}" for label, states in (
                ("Queued", ("queued", "scheduled", "waiting_quota")), ("Running", ("running",)),
                ("Paused", ("paused",)), ("Completed", ("done",)), ("Errors", ("failed",)))))

    def inspect(self):
        task = self.selected()
        self.pause.setEnabled(task.get("status") in ACTIVE)
        self.cancel.setEnabled(self.pause.isEnabled())
        self.cancel.setToolTip("Cancel the selected task" if self.cancel.isEnabled() else "Select an active task to cancel")
        self.pause.setToolTip("Pause or resume this task" if self.pause.isEnabled() else "Select an active task first")
        self.pause.setText("Resume" if task.get("status") == "paused" else "Pause")
        if not task:
            self.detail.setPlainText("Queue a task to see its progress and execution log.")
            return
        events = [datetime.fromtimestamp(e['t']).strftime('%H:%M:%S') +
                  f"  {e['kind']}  {e['text']}" for e in task['events']]
        used, budget = task["used"], task["budget"]
        text = "\n".join([task["id"] + "   /   " + task['task'],
                          "Depends on: " + (", ".join(task.get("depends_on", [])) or "none"), f"{used['rounds']}/{budget['rounds']} rounds   ·   "
                          f"{used['seconds']}s used   ·   {budget['minutes']} min budget",
                          task['error'], task['result'], task['report'], *events])
        if self.detail.toPlainText() != text:
            self.detail.setPlainText(text)


class MemoryPage(Workspace):
    def __init__(self, parent):
        super().__init__(parent, "Personal Memory")
        self.query = QLineEdit()
        self.query.setPlaceholderText("Search facts and conversations")
        self.top.addWidget(self.query, 1)
        self.opt = QCheckBox("Save desktop conversations and summaries locally")
        self.top.addWidget(self.opt)
        self.safe(lambda: self.opt.setChecked(history.enabled()))
        self.opt.toggled.connect(lambda value: self.safe(lambda: history.enable(value)))
        self.category = QComboBox()
        self.category.addItems(facts._empty_memory().keys())
        self.key = QLineEdit()
        self.key.setPlaceholderText("Record name")
        self.bottom.addWidget(self.category)
        self.bottom.addWidget(self.key)
        self.button("New", self.new)
        self.save = self.button("Save", self.commit)
        self.remove = self.button("Delete", self.delete)
        self.button("Export JSON", self.export)
        self.query.textChanged.connect(lambda: self.safe(self.refresh))
        self.safe(self.refresh)

    def refresh(self):
        q = self.query.text().strip().casefold()
        self.rows.clear()
        self.items = [r for r in facts.all_entries_for_ui()
                      if q in " ".join(r.values()).casefold()] + history.search(q)
        for r in self.items:
            if "id" in r:
                self.rows.addItem(f"{r['role']}  ·  {r['created']} UTC\n{r['body'][:45]}")
            else:
                self.rows.addItem(f"{r['category']}  /  {r['key']}")
        self.new()
        self.status.setText("Select a record to inspect it. Showing up to 500 matching conversation turns.")

    def new(self):
        self.rows.setCurrentRow(-1)
        self.inspect()

    def inspect(self):
        i = self.rows.currentRow()
        row = self.items[i] if i >= 0 else {}
        self.key.setText(row.get("key", ""))
        self.category.setCurrentText(row.get("category", "notes"))
        self.category.setEnabled(i < 0)
        self.key.setEnabled(i < 0)
        self.detail.setReadOnly("id" in row)
        self.detail.setPlainText(row.get("body", row.get("value", "")))
        self.detail.setPlaceholderText(f"Enter a fact or goal (up to {facts.MAX_VALUE_LENGTH} characters)")
        self.save.setEnabled("id" not in row)
        self.remove.setEnabled(i >= 0)
        self.remove.setToolTip("Delete selected record" if i>=0 else "Select a record to delete")
        self.save.setToolTip("Save a memory" if self.save.isEnabled() else "Conversation records are read-only")

    def commit(self):
        key = self.key.text().strip()
        category = self.category.currentText()
        if self.rows.currentRow() < 0 and key in facts.load_memory().get(category, {}):
            raise ValueError("Select the existing record to edit it.")
        facts.remember(key, self.detail.toPlainText().strip(), category)
        self.refresh()
        self.status.setText("Saved and verified.")

    def delete(self):
        row = self.items[self.rows.currentRow()]
        if "id" in row:
            history.delete(row["id"])
        else:
            facts.forget(row["key"], row["category"])
        self.refresh()

    def export(self):
        path = QFileDialog.getSaveFileName(self, "Export personal data", "nexus-export.json", "JSON (*.json)")[0]
        if path:
            engine = desktop.engine()
            from core.routines import desktop as routines
            scheduler = routines.engine()
            history.export(path, engine.store.all() if engine else [], scheduler.list() if scheduler else [])
            self.status.setText("Exported to " + path)
