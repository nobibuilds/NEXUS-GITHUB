"""Local-only transcript rendering and bounded tool history."""
from core import local_time
from collections import deque
from datetime import datetime
import re

from PyQt6.QtCore import QTimer, Qt
from PyQt6.QtGui import QColor, QSyntaxHighlighter, QTextCursor, QTextDocument, QTextDocumentFragment, QTextFormat
from PyQt6.QtWidgets import (QApplication, QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QTextBrowser, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from gui.identity import icon_button
from gui.style import px_font
from gui.theme import C


class LocalText(QTextBrowser):
    def loadResource(self, kind, url):
        # Even local file URLs in model output may refer to private content.
        return None


class CodeColors(QSyntaxHighlighter):
    tokens = re.compile(r"""(#.*|//.*)|("[^\n"]*"|'[^\n']*')|\b(class|from|import|def|async|await|in|is|for|if|else|elif|try|except|raise|function|const|let|var|new|return|public|void|while|true|false|None|True|False)\b|(\b\d+\.?\d*\b)""")

    def highlightBlock(self, text):
        block = self.currentBlock().blockFormat()
        if not block.hasProperty(QTextFormat.Property.BlockCodeLanguage):
            return
        for m in self.tokens.finditer(text):
            self.setFormat(m.start(), len(m[0]), QColor((C.TEXT_DIM,C.GREEN,C.PRI,C.AMB)[m.lastindex-1]))


class Transcript(QWidget):
    def __init__(self, center):
        super().__init__()
        self.center = center
        self.turns = deque(maxlen=160)
        self.partial = ""
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(10,6,10,8)
        self.text = LocalText()
        self.text.setOpenLinks(False)
        self.text.setOpenExternalLinks(False)
        self.text.setFont(px_font(15))
        self.text.document().setDocumentMargin(7)
        self.colors = CodeColors(self.text.document())
        self.text.setPlaceholderText("Messages will appear here.")
        self.welcome = QWidget()
        col = QVBoxLayout(self.welcome)
        col.setAlignment(Qt.AlignmentFlag.AlignCenter)
        from gui.identity import glyph
        mark = QLabel()
        mark.setPixmap(glyph("chat",C.PRI).pixmap(32,32))
        col.addWidget(mark)
        col.addSpacing(8)
        title = QLabel("Start a conversation")
        title.setFont(px_font(18))
        col.addWidget(title)
        self.hint = QLabel()
        self.hint.setWordWrap(True)
        self.hint.setFont(px_font(13))
        self.hint.setStyleSheet(f"color:{C.TEXT_MED}")
        col.addWidget(self.hint)
        self.connect = QPushButton("Configure provider  →")
        self.connect.clicked.connect(lambda: center.open_dialog(center.win._open_providers))
        col.addSpacing(10)
        col.addWidget(self.connect, 0, Qt.AlignmentFlag.AlignLeft)
        self.layout_box.addWidget(self.welcome,1)
        self.layout_box.addWidget(self.text,1)
        self.stream = LocalText()
        self.stream.setOpenLinks(False)
        self.stream.setFont(px_font(14))
        self.stream.setMaximumHeight(115)
        self.stream.hide()
        self.layout_box.addWidget(self.stream)
        self.tools = QTreeWidget()
        self.tools.setHeaderHidden(True)
        self.tools.setMaximumHeight(112)
        self.tools.setFont(px_font(12))
        self.tools.setWordWrap(True)
        self.tools.hide()
        self.layout_box.addWidget(self.tools)
        self.actions = QWidget()
        row = QHBoxLayout(self.actions)
        row.setContentsMargins(0,0,0,0)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search conversation")
        self.search.setClearButtonEnabled(True)
        row.addWidget(self.search,1)
        self.copy = icon_button(QPushButton(), "copy", 16)
        self.copy.setToolTip("Copy selection or last visible message")
        self.copy.setAccessibleName(self.copy.toolTip())
        self.copy.clicked.connect(self.copy_text)
        row.addWidget(self.copy)
        self.retry = QPushButton("Regenerate")
        self.retry.setToolTip("Load the last request for review before resending")
        self.retry.clicked.connect(self.regenerate)
        row.addWidget(self.retry)
        self.layout_box.addWidget(self.actions)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.render)
        self.search.textChanged.connect(lambda: self.timer.start(110))
        self.flush = QTimer(self)
        self.flush.setSingleShot(True)
        self.flush.timeout.connect(self.render_stream)
        self.render()

    def copy_text(self):
        if self.text.textCursor().hasSelection():
            self.text.copy()
        elif self.visible_turns:
            QApplication.clipboard().setText(self.visible_turns[-1][2])

    def regenerate(self):
        for who, _, text in reversed(self.turns):
            if who == "YOU":
                if self.center.command.isEnabled():
                    self.center.win._input.setText(text)
                    self.center.win._send()
                break

    def update_ready(self, ready):
        self.connect.setVisible(not ready)
        self.hint.setText("Type a command below or speak to NEXUS." if ready else
                          "Connect an AI provider to use voice and text commands.")
        self.retry.setEnabled(ready and not self.partial and not self.center.tool_count and
                              any(t[0]=="YOU" for t in self.turns))
        self.retry.setToolTip("Review the previous request, then send for a new response" if self.retry.isEnabled()
                              else "Requires a connected provider and a previous request")

    def add(self, who, text):
        self.turns.append((who, local_time.display(), text))
        self.timer.stop()
        self.render()

    def render(self):
        query = self.search.text().casefold().strip()
        old = getattr(self,"visible_turns",[])
        self.visible_turns = [t for t in self.turns if query in t[2].casefold()]
        incremental = self.visible_turns[:len(old)] == old
        scroll = self.text.verticalScrollBar()
        follow = not incremental or scroll.maximum()-scroll.value()<18
        empty = not self.turns and not self.partial
        self.welcome.setVisible(empty)
        self.text.setVisible(not empty)
        self.actions.setVisible(bool(self.turns))
        self.copy.setEnabled(bool(self.visible_turns))
        self.text.setPlaceholderText("No matching messages" if query else "")
        self.update_ready(self.center.online and callable(self.center.win.on_text_command))
        if not incremental:
            self.text.clear()
        cursor = QTextCursor(self.text.document())
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.beginEditBlock()
        for who, stamp, body in self.visible_turns[len(old) if incremental else 0:]:
            fmt = cursor.charFormat()
            fmt.setFont(px_font(11,mono=True))
            fmt.setForeground(QColor(C.TEXT_MED if who=="YOU" else C.PRI))
            cursor.insertText(f"{who}    {stamp}", fmt)
            cursor.insertBlock()
            doc = QTextDocument()
            doc.setDefaultFont(px_font(15))
            if who == "YOU":
                doc.setPlainText(body)
            else:
                doc.setMarkdown(body, QTextDocument.MarkdownFeature.MarkdownDialectGitHub |
                                QTextDocument.MarkdownFeature.MarkdownNoHTML)
            cursor.insertFragment(QTextDocumentFragment(doc))
            cursor.insertBlock()
            cursor.setBlockFormat(QTextCursor(self.text.document()).blockFormat())
            cursor.insertBlock()
        cursor.endEditBlock()
        if follow:
            scroll.setValue(scroll.maximum())

    def receive(self, text):
        first = not self.partial
        self.partial = text
        if first or not text:
            self.flush.stop()
            self.render_stream()
        elif not self.flush.isActive():
            self.flush.start(55)

    def render_stream(self):
        self.update_ready(self.center.online and callable(self.center.win.on_text_command))
        self.stream.setVisible(bool(self.partial))
        self.welcome.setVisible(not self.turns and not self.partial)
        self.stream.setPlainText(self.partial[-4000:])
        self.stream.moveCursor(QTextCursor.MoveOperation.End)

    def execution(self, name, status, detail):
        self.tools.show()
        self.update_ready(self.center.online and callable(self.center.win.on_text_command))
        match = next((self.tools.topLevelItem(i) for i in range(self.tools.topLevelItemCount())
                      if self.tools.topLevelItem(i).data(0,Qt.ItemDataRole.UserRole)==name),None)
        if status == "executing" or match is None:
            match = QTreeWidgetItem()
            self.tools.insertTopLevelItem(0,match)
            match.setData(0,Qt.ItemDataRole.UserRole,name)
            if self.tools.topLevelItemCount()>20:
                self.tools.takeTopLevelItem(20)
        match.setText(0,f"{name.replace('_',' ').title()}   ·   {status}")
        if status not in {"executing","ask"}:
            match.setData(0,Qt.ItemDataRole.UserRole,None)
        QTreeWidgetItem(match, [f"{datetime.now():%H:%M:%S}   {detail[:350]}"])
        self.tools.scrollToItem(match)
