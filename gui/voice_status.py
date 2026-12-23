"""Current voice turn and independent background activity."""
from __future__ import annotations

from core.voice import VoiceState

from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QFont, QPainter, QPen
from PyQt6.QtWidgets import QSizePolicy, QWidget

from gui.style import px_font
from gui.theme import C, qcol


class VoiceStatusStrip(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.state: dict = {}
        self.in_level = 0.0
        self.out_level = 0.0
        self.transcript = ""
        self.transcript_final = True
        self.agents = 0
        self.setMinimumHeight(46)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setAccessibleName("Voice status")
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)
        self._timer.start(120)

    # ── slots (Qt thread) ───────────────────────────────────────────────────
    def set_state(self, snap) -> None:
        snap = dict(snap or {})
        self.state = snap
        self.setAccessibleDescription(self.describe())
        self.update()

    def set_levels(self, in_level: float, out_level: float) -> None:
        self.in_level = max(0.0, min(1.0, float(in_level)))
        self.out_level = max(0.0, min(1.0, float(out_level)))
        self.update()

    def set_transcript(self, text: str, final: bool) -> None:
        self.transcript = str(text or "")[-140:]
        self.transcript_final = bool(final)
        self.update()

    def set_agents(self, count: int) -> None:
        if count != self.agents:
            self.agents = int(count)
            self.update()

    def _tick(self) -> None:
        if not self.isVisible():
            return
        # Meters fall back to rest if the worker goes quiet.
        self.in_level *= 0.85
        self.out_level *= 0.85
        self.update()

    # ── model ───────────────────────────────────────────────────────────────
    def pills(self) -> list[tuple[str, bool, str]]:
        s = self.state
        phase = VoiceState.label(s)
        return [
            (phase, True, C.GREEN if phase == "LISTENING" else C.PRI),
            ("MIC OFF", bool(s.get("mic_muted")), C.MUTED_C),
            (f"TOOLS {s['tools']}" if s.get("tools") else "TOOLS", bool(s.get("tools")), C.ACC),
            (f"AGENTS {self.agents}" if self.agents else "AGENTS", bool(self.agents), C.ACC),
        ]

    def describe(self) -> str:
        on = [name for name, active, _ in self.pills() if active]
        link = self.state.get("provider") or "offline"
        return ", ".join(on) + f" ({link})"

    # ── painting ────────────────────────────────────────────────────────────
    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        font = px_font(10.5, QFont.Weight.DemiBold)
        p.setFont(font)
        fm = p.fontMetrics()
        x = 4.0
        row_h = 18.0
        y = 3.0
        for name, active, colour in self.pills():
            text_w = fm.horizontalAdvance(name)
            meter = name in ("LISTENING", "SPEAKING")
            pill_w = text_w + 16 + (34 if meter else 0)
            if x + pill_w > w - 4:
                break
            rect = QRectF(x, y, pill_w, row_h)
            p.setPen(QPen(qcol(colour, 230 if active else 70), 1.0))
            p.setBrush(qcol(colour, 46 if active else 8))
            p.drawRoundedRect(rect, 8, 8)
            p.setPen(qcol(colour if active else C.TEXT_DIM, 255 if active else 150))
            p.drawText(QRectF(x + 8, y, text_w + 2, row_h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, name)
            if meter:
                level = self.in_level if name == "LISTENING" else self.out_level
                mx = x + 12 + text_w
                for i in range(6):
                    lit = active and level > (i + 0.5) / 6.5
                    bar_h = 4 + i * 1.6
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(qcol(colour, 235 if lit else 45))
                    p.drawRoundedRect(QRectF(mx + i * 5, y + row_h - 4 - bar_h, 3, bar_h), 1, 1)
            x += pill_w + 6
        # second row: link + live transcript
        y2 = y + row_h + 5
        link = self.state.get("provider") if self.state.get("connected") else None
        status = (link or "offline").upper()
        p.setPen(qcol(C.TEXT_DIM, 210))
        p.setFont(px_font(10))
        p.drawText(QRectF(6, y2, w * 0.45, row_h),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, status)
        if self.transcript:
            p.setPen(qcol(C.TEXT if not self.transcript_final else C.TEXT_MED, 235))
            italic = px_font(11)
            italic.setItalic(not self.transcript_final)
            p.setFont(italic)
            shown = p.fontMetrics().elidedText("“" + self.transcript + "”",
                                               Qt.TextElideMode.ElideLeft, int(w * 0.53))
            p.drawText(QRectF(w * 0.46, y2, w * 0.53, row_h),
                       Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, shown)
        p.end()
