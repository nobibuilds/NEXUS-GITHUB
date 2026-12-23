"""NEXUS Voice Lock — settings page, enrollment wizard, local authentication.

Everything here runs on the Qt thread except recording and model work, which
run on plain Python threads and report back through pyqtSignals (AGENTS.md:
no Qt from worker threads). The page talks to core.voicelock.runtime
directly; it never sees or shows a voiceprint, only scores.

    VoiceLockDialog     the settings section (Setup drawer > VOICE LOCK)
    EnrollmentWizard    first enrollment, re-enrollment, profile improvement
    AuthDialog          Windows Hello or recovery PIN -> short-lived ticket
    maybe_first_run()   the first-launch guide
"""
from __future__ import annotations

from core import local_time
import sys
import threading
import time

import numpy as np
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
    QProgressBar, QPushButton, QRadioButton, QScrollArea, QStackedWidget,
    QVBoxLayout, QWidget,
)

from core.voicelock import auth, quality
from core.voicelock import runtime as vl_runtime
from core.voicelock.settings import LEVEL_TEXT, LEVELS, TRADE_OFF
from gui.style import px_font

RATE = 16000

# Varied enrollment script: English, Urdu, mixed; commands and conversation;
# different speeds and tones. (shown text, how to say it)
PROMPTS = [
    ("Hey Nexus, good morning. Please tell me what's on my schedule today and "
     "whether it's going to rain this evening.", "Normal voice, as you usually talk to NEXUS."),
    ("Open Chrome, search for the latest cricket scores, and then play some "
     "relaxing music on YouTube.", "A normal command."),
    ("السلام علیکم نیکسس، آج موسم کیسا ہے؟ مجھے کل کے کام یاد دلا دینا۔\n"
     "(Assalam-o-alaikum Nexus, aaj mausam kaisa hai? Mujhe kal ke kaam yaad dila dena.)",
     "Urdu, naturally."),
    ("Nexus, mera email check karo aur jo important messages hain unka short "
     "summary bata do, please.", "Mixed Urdu and English."),
    ("Quickly — set a timer for ten minutes, lower the volume and close all the "
     "extra tabs in my browser.", "Say it FAST."),
    ("Nexus, what time is my meeting with Ali tomorrow, and did he send the "
     "documents yet?", "Say it QUIETLY, as you would late at night."),
    ("Let me tell you about my day. I started early, had a long meeting, and now "
     "I just want to relax and learn something new.", "Conversational, relaxed."),
    ("مجھے پاکستان کی تاریخ کے بارے میں کچھ دلچسپ باتیں بتاؤ، خاص طور پر لاہور کے بارے میں۔\n"
     "(Mujhe Pakistan ki tareekh ke baare mein kuch dilchasp baatein batao, khaas taur par "
     "Lahore ke baare mein.)", "Urdu, storytelling tone."),
    ("Yes! That's exactly what I wanted. Great job, Nexus — now save that file "
     "to my desktop.", "EXCITED or happy."),
    ("Hey Nexus, screen pe kya chal raha hai? Isko analyse karo and give me "
     "three suggestions.", "Mixed language command."),
    ("One, two, three, four, five. The quick brown fox jumps over the lazy dog, "
     "and the sun is shining today.", "Slow and clear."),
    ("Ek, do, teen, chaar, paanch. Nexus, volume thora kam karo aur music band "
     "kar do. Shukriya!", "Roman Urdu, normal speed, a little further from the mic."),
]
IMPROVE_PROMPTS = [PROMPTS[i] for i in (0, 3, 5, 9)]
MIN_RECORDINGS = 8
MIN_SPEECH_S = 45.0
TARGET_SPEECH_S = 60.0
MAX_TAKE_S = 15.0


def _ts(t: float) -> str:
    return local_time.from_epoch(t, "%d %b %Y") if t else "—"


# ── recording ────────────────────────────────────────────────────────────────

class Recorder:
    """Records 16 kHz mono from the chosen microphone on PortAudio's thread.
    While it runs, the live conversation ignores the microphone."""

    def __init__(self, reason: str = "enrollment") -> None:
        self.reason = reason
        self._chunks: list[np.ndarray] = []
        self._stream = None
        self.level = 0.0
        self.error = ""
        self.started = 0.0

    def start(self) -> bool:
        import sounddevice as sd
        from core import audio_devices
        from memory.config_manager import get_input_device
        self._chunks = []
        self.error = ""
        vl_runtime.get().set_capture_busy(self.reason)

        def cb(indata, frames, time_info, status):
            x = np.asarray(indata, dtype=np.float32).reshape(-1).copy()
            self._chunks.append(x)
            self.level = float(np.sqrt(np.mean(x * x))) if x.size else 0.0

        dev = None
        try:
            dev = audio_devices.resolve(get_input_device(), "input")
        except Exception:
            dev = None
        for attempt in (dev, None):
            try:
                self._stream = sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                              blocksize=320, device=attempt, callback=cb)
                self._stream.start()
                self.started = time.monotonic()
                return True
            except Exception as exc:
                self.error = str(exc)
                self._stream = None
                if attempt is None:
                    break
        vl_runtime.get().set_capture_busy("")
        return False

    def stop(self) -> np.ndarray:
        s, self._stream = self._stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass
        vl_runtime.get().set_capture_busy("")
        out = np.concatenate(self._chunks) if self._chunks else np.zeros(0, np.float32)
        self._chunks = []
        return out

    @property
    def seconds(self) -> float:
        return (time.monotonic() - self.started) if self._stream is not None else 0.0

    @property
    def active(self) -> bool:
        return self._stream is not None


# ── authentication ───────────────────────────────────────────────────────────

class AuthDialog(QDialog):
    """Windows Hello or the recovery PIN. `ticket` is set on success."""
    _hello_sig = pyqtSignal(bool, str)

    def __init__(self, parent, why: str) -> None:
        super().__init__(parent)
        self.ticket: str | None = None
        self.setWindowTitle("NEXUS Voice Lock — confirm it is you")
        self.setMinimumWidth(440)
        lay = QVBoxLayout(self)
        msg = QLabel(f"{why}\n\nThis cannot be done by voice. Confirm with Windows Hello "
                     "or your Voice Lock recovery PIN.")
        msg.setWordWrap(True)
        lay.addWidget(msg)
        self.hello = QPushButton("Use Windows Hello")
        self.hello.setVisible(sys.platform == "win32")
        self.hello.clicked.connect(self._try_hello)
        lay.addWidget(self.hello)
        row = QHBoxLayout()
        self.pin = QLineEdit()
        self.pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.pin.setPlaceholderText("Recovery PIN")
        self.pin.returnPressed.connect(self._try_pin)
        ok = QPushButton("Unlock with PIN")
        ok.clicked.connect(self._try_pin)
        row.addWidget(self.pin, 1)
        row.addWidget(ok)
        lay.addLayout(row)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        lay.addWidget(self.status)
        cancel = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        cancel.rejected.connect(self.reject)
        lay.addWidget(cancel)
        self._hello_sig.connect(self._hello_done)
        if not auth.has_pin():
            self.pin.setEnabled(False)
            self.pin.setPlaceholderText("No recovery PIN set")

    def _try_pin(self) -> None:
        ok, msg = auth.check_pin(self.pin.text())
        self.pin.clear()
        if ok:
            self.ticket = auth.issue()
            self.accept()
        else:
            self.status.setText(msg)

    def _try_hello(self) -> None:
        self.hello.setEnabled(False)
        self.status.setText("Waiting for Windows Hello…")

        def run():
            ok, msg = auth.windows_hello()
            try:
                self._hello_sig.emit(ok, msg)
            except RuntimeError:
                pass
        threading.Thread(target=run, daemon=True, name="voicelock-hello").start()

    def _hello_done(self, ok: bool, msg: str) -> None:
        self.hello.setEnabled(True)
        if ok:
            self.ticket = auth.issue()
            self.accept()
        else:
            self.status.setText(msg)


def authenticate(parent, why: str) -> str | None:
    d = AuthDialog(parent, why)
    d.exec()
    t = d.ticket
    d.deleteLater()
    return t


# ── enrollment wizard ────────────────────────────────────────────────────────

class EnrollmentWizard(QDialog):
    _checked_sig = pyqtSignal(int, object, str, bool)     # index, audio, message, ok
    _built_sig = pyqtSignal(object, str)                  # profile or None, message
    _test_sig = pyqtSignal(object)

    def __init__(self, parent, mode: str = "enroll", ticket: str | None = None) -> None:
        super().__init__(parent)
        self.mode = mode                     # enroll | improve
        self.ticket = ticket
        self.vl = vl_runtime.get()
        self.prompts = IMPROVE_PROMPTS if mode == "improve" else PROMPTS
        self.takes: dict[int, np.ndarray] = {}
        self.idx = 0
        self.rec = Recorder("enrollment")
        self.profile = None
        self.setWindowTitle("NEXUS Voice Lock — " + ("improve your voice profile" if mode == "improve"
                                                      else "voice enrollment"))
        self.setMinimumSize(620, 460)
        root = QVBoxLayout(self)
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self._build_intro()
        self._build_pin()
        self._build_record()
        self._build_finish()
        self._checked_sig.connect(self._on_checked)
        self._built_sig.connect(self._on_built)
        self._test_sig.connect(self._on_test)
        self._timer = QTimer(self)
        self._timer.setInterval(60)
        self._timer.timeout.connect(self._tick)

    # pages
    def _build_intro(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        if self.mode == "improve":
            text = ("Record a few more sentences to make your profile more robust — for "
                    "example with another microphone, in a noisier room or at a different "
                    "distance. Only these new recordings are added; your profile is never "
                    "updated automatically from everyday speech.")
        else:
            text = ("NEXUS Voice Lock learns what YOUR voice sounds like, so NEXUS responds only "
                    "to you. You will read 12 short sentences (about 1–2 minutes of speech) in "
                    "English, Urdu and both mixed, at different speeds and tones.\n\n"
                    "• Sit where you normally use NEXUS, with your usual microphone.\n"
                    "• Only you should speak; turn off music and TV.\n"
                    "• Everything is processed on this computer. Your profile is a set of "
                    "numbers (not audio), encrypted for your Windows account, never uploaded "
                    "and never included in any ZIP.\n"
                    "• The recordings are deleted as soon as the profile is built unless you "
                    "tick the box below.")
        lbl = QLabel(text)
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        self.retain = QCheckBox("Keep my enrollment recordings (encrypted) after the profile is made")
        self.retain.setVisible(self.mode != "improve")
        lay.addWidget(self.retain)
        lay.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        go = QPushButton("Start")
        go.clicked.connect(self._after_intro)
        row.addWidget(cancel)
        row.addWidget(go)
        lay.addLayout(row)
        self.stack.addWidget(w)

    def _build_pin(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lbl = QLabel("Choose a Voice Lock recovery PIN (6+ characters). It is needed to "
                     "re-enroll, delete your profile, or switch Owner-Only Mode off, and it "
                     "gets you back in if NEXUS ever stops recognising your voice. Windows "
                     "Hello can be used instead where it is set up.")
        lbl.setWordWrap(True)
        lay.addWidget(lbl)
        form = QFormLayout()
        self.pin1 = QLineEdit()
        self.pin2 = QLineEdit()
        for e in (self.pin1, self.pin2):
            e.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Recovery PIN", self.pin1)
        form.addRow("Repeat PIN", self.pin2)
        lay.addLayout(form)
        self.pin_msg = QLabel("")
        lay.addWidget(self.pin_msg)
        lay.addStretch(1)
        row = QHBoxLayout()
        row.addStretch(1)
        ok = QPushButton("Save PIN and continue")
        ok.clicked.connect(self._save_pin)
        row.addWidget(ok)
        lay.addLayout(row)
        self.stack.addWidget(w)

    def _build_record(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.step = QLabel("")
        self.step.setFont(px_font(12))
        lay.addWidget(self.step)
        self.sentence = QLabel("")
        self.sentence.setWordWrap(True)
        self.sentence.setFont(px_font(17))
        self.sentence.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(self.sentence, 1)
        self.how = QLabel("")
        self.how.setWordWrap(True)
        lay.addWidget(self.how)
        self.meter = QProgressBar()
        self.meter.setRange(0, 100)
        self.meter.setTextVisible(False)
        self.meter.setFixedHeight(10)
        lay.addWidget(self.meter)
        self.feedback = QLabel("Press Record, read the sentence, then press Stop.")
        self.feedback.setWordWrap(True)
        lay.addWidget(self.feedback)
        self.total = QProgressBar()
        self.total.setRange(0, int(TARGET_SPEECH_S))
        self.total.setFormat("%v s of speech recorded")
        lay.addWidget(self.total)
        row = QHBoxLayout()
        self.back = QPushButton("◀ Previous")
        self.back.clicked.connect(lambda: self._goto(self.idx - 1))
        self.record = QPushButton("● Record")
        self.record.clicked.connect(self._toggle_record)
        self.next = QPushButton("Next ▶")
        self.next.clicked.connect(lambda: self._goto(self.idx + 1))
        self.build = QPushButton("Build my voice profile")
        self.build.clicked.connect(self._build_profile)
        row.addWidget(self.back)
        row.addStretch(1)
        row.addWidget(self.record)
        row.addWidget(self.next)
        row.addWidget(self.build)
        lay.addLayout(row)
        self.stack.addWidget(w)

    def _build_finish(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.result = QLabel("Building your profile…")
        self.result.setWordWrap(True)
        lay.addWidget(self.result, 1)
        self.test_lbl = QLabel("")
        self.test_lbl.setWordWrap(True)
        lay.addWidget(self.test_lbl)
        row = QHBoxLayout()
        self.test_btn = QPushButton("● Test: say any sentence")
        self.test_btn.clicked.connect(self._test)
        self.test_btn.setEnabled(False)
        self.done_btn = QPushButton("Finish")
        self.done_btn.clicked.connect(self.accept)
        self.done_btn.setEnabled(False)
        row.addWidget(self.test_btn)
        row.addStretch(1)
        row.addWidget(self.done_btn)
        lay.addLayout(row)
        self.stack.addWidget(w)

    # flow
    def _after_intro(self) -> None:
        if self.mode == "enroll" and not auth.has_pin():
            self.stack.setCurrentIndex(1)
        else:
            self._start_recording_page()

    def _save_pin(self) -> None:
        a, b = self.pin1.text(), self.pin2.text()
        if a != b:
            self.pin_msg.setText("The two PINs differ.")
            return
        ok, msg = auth.set_pin(a, self.ticket)
        self.pin_msg.setText(msg)
        if ok:
            self.pin1.clear()
            self.pin2.clear()
            self._start_recording_page()

    def _start_recording_page(self) -> None:
        self.stack.setCurrentIndex(2)
        self._goto(0)
        # The model is needed for the per-recording checks; load it now.
        threading.Thread(target=self.vl.load_model_now, daemon=True,
                         name="voicelock-model-wizard").start()

    def _goto(self, i: int) -> None:
        if self.rec.active:
            return
        self.idx = max(0, min(len(self.prompts) - 1, i))
        text, how = self.prompts[self.idx]
        self.step.setText(f"Sentence {self.idx + 1} of {len(self.prompts)}"
                          + ("   ✓ recorded" if self.idx in self.takes else ""))
        self.sentence.setText(text)
        self.how.setText("How: " + how)
        self.back.setEnabled(self.idx > 0)
        self.next.setEnabled(self.idx < len(self.prompts) - 1)
        self._update_totals()

    def _speech_total(self) -> float:
        return float(sum(quality.analyse(a).speech_s for a in self.takes.values()))

    def _update_totals(self) -> None:
        total = self._speech_total()
        self.total.setValue(int(min(total, TARGET_SPEECH_S)))
        need_n = MIN_RECORDINGS if self.mode == "enroll" else 2
        need_s = MIN_SPEECH_S if self.mode == "enroll" else 10.0
        self.build.setEnabled(len(self.takes) >= need_n and total >= need_s and not self.rec.active)

    def _toggle_record(self) -> None:
        if self.rec.active:
            self._stop_record()
            return
        if not self.rec.start():
            self.feedback.setText(f"The microphone could not be opened: {self.rec.error}")
            return
        self.record.setText("■ Stop")
        self.feedback.setText("Recording… read the sentence now.")
        for b in (self.back, self.next, self.build):
            b.setEnabled(False)
        self._timer.start()

    def _tick(self) -> None:
        self.meter.setValue(int(min(100, self.rec.level * 400)))
        if self.rec.active and self.rec.seconds >= MAX_TAKE_S:
            self._stop_record()

    def _stop_record(self) -> None:
        self._timer.stop()
        audio = self.rec.stop()
        self.meter.setValue(0)
        self.record.setText("● Record again")
        self.record.setEnabled(False)
        self.feedback.setText("Checking the recording…")
        idx = self.idx
        others = [a for k, a in self.takes.items() if k != idx]
        threading.Thread(target=self._check_take, args=(idx, audio, others),
                         daemon=True, name="voicelock-check").start()

    def _check_take(self, idx: int, audio: np.ndarray, others: list) -> None:
        q = quality.analyse(audio)
        msg, ok = q.summary(), q.ok
        if ok and self.vl.load_model_now():
            emb = self.vl.embedder
            speech = quality.speech_only(audio)
            try:
                worst, embs = quality.consistency(speech, emb.embed)
                if worst is not None and worst < quality.SINGLE_SPEAKER_MIN:
                    ok, msg = False, ("More than one voice (or loud background speech) was "
                                      "heard. Please record it again with only you speaking.")
                elif len(others) >= 3:
                    mine = emb.embed(speech)
                    ref = np.stack([emb.embed(quality.speech_only(o)) for o in others[-4:]]).mean(0)
                    ref /= max(float(np.linalg.norm(ref)), 1e-9)
                    if float(mine @ ref) < 0.30:
                        ok, msg = False, ("This recording does not sound like your earlier ones "
                                          "(different person, or very noisy). Please try again.")
            except Exception as exc:
                ok, msg = False, f"The recording could not be analysed ({exc})."
        elif ok:
            msg += "  (The speaker model is not ready; only basic checks were done.)"
        try:
            self._checked_sig.emit(idx, audio if ok else None, msg, ok)
        except RuntimeError:
            pass

    def _on_checked(self, idx: int, audio, msg: str, ok: bool) -> None:
        self.record.setEnabled(True)
        if ok:
            self.takes[idx] = audio
            self.feedback.setText("✓ " + msg)
            if idx == self.idx and idx < len(self.prompts) - 1:
                QTimer.singleShot(700, lambda: self._goto(idx + 1))
        else:
            self.feedback.setText("✗ " + msg)
        self.record.setText("● Record")
        self._goto(self.idx)

    def _build_profile(self) -> None:
        self.stack.setCurrentIndex(3)
        self.result.setText("Building your voice profile and calibrating the thresholds…")
        recs = [self.takes[k] for k in sorted(self.takes)]
        self._retain = self.retain.isChecked() if self.mode == "enroll" else False
        threading.Thread(target=self._build_worker, args=(recs, self._retain), daemon=True,
                         name="voicelock-build").start()

    def _build_worker(self, recs: list, retain: bool) -> None:
        from core.voicelock import profile as P
        prof, msg = None, ""
        try:
            if not self.vl.load_model_now():
                raise RuntimeError(self.vl.model_error or "speaker model unavailable")
            emb = self.vl.embedder
            cohort = P.load_cohort(getattr(emb, "model_key", ""))
            base = self.vl.profile if self.mode == "improve" else None
            prof = P.build(recs, emb, cohort, base=base)
            self.vl.save_profile(prof, ticket=self.ticket, recordings=recs, retain=retain)
        except Exception as exc:
            prof, msg = None, str(exc)
        finally:
            recs.clear()
            self.takes.clear()          # raw audio is dropped from memory here
        try:
            self._built_sig.emit(prof, msg)
        except RuntimeError:
            pass

    def _on_built(self, prof, msg: str) -> None:
        if prof is None:
            self.result.setText(f"The profile could not be built: {msg}\n\nNothing was saved.")
            self.done_btn.setEnabled(True)
            return
        st = prof.public_status()
        exp = (prof.stats or {}).get("expected_owner_rejection", {})
        lines = [
            "✓ Your voice profile is saved and Owner-Only Mode is ON.",
            "",
            f"Speech used: {st['enroll_seconds']:.0f} s from {st['recordings']} recordings "
            f"({st['voiceprints']} voiceprints).",
            "Thresholds (calibrated on your recordings and 200 other voices): " +
            ", ".join(f"{k} {v:.2f}" for k, v in st["thresholds"].items()),
        ]
        if exp:
            lines.append("Short-phrase owner rejection measured on your own recordings: " +
                         ", ".join(f"{k} {v * 100:.0f}%" for k, v in exp.items()) +
                         " (NEXUS listens longer when unsure, so real use is lower).")
        if st.get("warning"):
            lines.append("")
            lines.append("⚠ " + st["warning"])
        lines.append("")
        lines.append("The recordings have been deleted." if not getattr(self, "_retain", False)
                     else "Your recordings were kept, encrypted, as you asked.")
        self.result.setText("\n".join(lines))
        self.test_btn.setEnabled(True)
        self.done_btn.setEnabled(True)

    def _test(self) -> None:
        self.test_btn.setEnabled(False)
        self.test_lbl.setText("Listening for 4 seconds…")
        rec = Recorder("test")
        if not rec.start():
            self.test_lbl.setText(f"Microphone error: {rec.error}")
            self.test_btn.setEnabled(True)
            return

        def run():
            time.sleep(4.0)
            audio = rec.stop()
            v = self.vl.verify_now(audio, kind="test")
            try:
                self._test_sig.emit(v)
            except RuntimeError:
                pass
        threading.Thread(target=run, daemon=True, name="voicelock-test").start()

    def _on_test(self, v) -> None:
        self.test_btn.setEnabled(True)
        if v is None:
            self.test_lbl.setText("Verification is not available right now.")
            return
        mark = "✓ Recognised as you" if v.accepted else "✗ Not recognised"
        self.test_lbl.setText(f"{mark} — match {v.score:.2f} (needs {v.threshold:.2f}). {v.reason}")

    def reject(self) -> None:
        if self.rec.active:
            self.rec.stop()
        self.takes.clear()
        super().reject()

    def closeEvent(self, e) -> None:
        if self.rec.active:
            self.rec.stop()
        super().closeEvent(e)


# ── settings page ────────────────────────────────────────────────────────────

class VoiceLockDialog(QDialog):
    _event_sig = pyqtSignal(dict)
    _test_sig = pyqtSignal(object, str)
    _devices_sig = pyqtSignal(list)

    def __init__(self, win) -> None:
        super().__init__(win)
        self.win = win
        self.vl = vl_runtime.get()
        self.setWindowTitle("NEXUS Voice Lock")
        self.setMinimumSize(640, 640)
        outer = QVBoxLayout(self)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        body = QWidget()
        root = QVBoxLayout(body)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)

        # status
        self.banner = QLabel("")
        self.banner.setWordWrap(True)
        self.banner.setFont(px_font(13))
        root.addWidget(self.banner)

        # owner-only + profile
        box = QGroupBox("Owner-Only Mode and voice profile")
        f = QFormLayout(box)
        self.owner_only = QCheckBox("Respond only to my enrolled voice (Owner-Only Mode)")
        self.owner_only.toggled.connect(self._owner_only_toggled)
        f.addRow(self.owner_only)
        self.profile_lbl = QLabel("")
        self.profile_lbl.setWordWrap(True)
        f.addRow("Voice profile", self.profile_lbl)
        row = QHBoxLayout()
        self.enroll_btn = QPushButton("Enroll my voice")
        self.enroll_btn.clicked.connect(self._enroll)
        self.improve_btn = QPushButton("Improve profile")
        self.improve_btn.clicked.connect(self._improve)
        self.delete_btn = QPushButton("Delete profile")
        self.delete_btn.clicked.connect(self._delete)
        for b in (self.enroll_btn, self.improve_btn, self.delete_btn):
            row.addWidget(b)
        f.addRow(row)
        root.addWidget(box)

        # level
        lvl = QGroupBox("Verification level")
        lv = QVBoxLayout(lvl)
        self.level_group = QButtonGroup(self)
        self.level_buttons = {}
        for key in LEVELS:
            rb = QRadioButton(LEVEL_TEXT[key])
            rb.setStyleSheet("QRadioButton { padding: 2px; }")
            self.level_group.addButton(rb)
            self.level_buttons[key] = rb
            lv.addWidget(rb)
            rb.toggled.connect(lambda on, k=key: on and self._level_chosen(k))
        trade = QLabel(TRADE_OFF)
        trade.setWordWrap(True)
        lv.addWidget(trade)
        root.addWidget(lvl)

        # protections
        prot = QGroupBox("Protection")
        pf = QFormLayout(prot)
        self.antispoof = QCheckBox("Anti-spoofing (reject replayed recordings and suspicious audio)")
        self.antispoof.toggled.connect(lambda on: self._toggle("anti_spoof", on))
        self.background = QCheckBox("Background speaker rejection (ignore instructions with two voices)")
        self.background.toggled.connect(lambda on: self._toggle("background_rejection", on))
        pf.addRow(self.antispoof)
        pf.addRow(self.background)
        self.spoof_lbl = QLabel("")
        self.spoof_lbl.setWordWrap(True)
        pf.addRow("Anti-spoofing status", self.spoof_lbl)
        root.addWidget(prot)

        # microphone + live score + testing
        test = QGroupBox("Microphone, live match score and testing")
        tf = QFormLayout(test)
        self.mic = QComboBox()
        self.mic.setEnabled(False)
        self.mic.activated.connect(self._mic_chosen)
        tf.addRow("Microphone", self.mic)
        self.live = QProgressBar()
        self.live.setRange(0, 100)
        self.live.setFormat("no speech checked yet")
        tf.addRow("Live match score", self.live)
        self.live_lbl = QLabel("")
        self.live_lbl.setWordWrap(True)
        tf.addRow(self.live_lbl)
        row2 = QHBoxLayout()
        self.test_me = QPushButton("● Test my voice (4 s)")
        self.test_me.clicked.connect(lambda: self._run_test("owner"))
        self.test_other = QPushButton("● Test someone else (4 s)")
        self.test_other.clicked.connect(lambda: self._run_test("other"))
        row2.addWidget(self.test_me)
        row2.addWidget(self.test_other)
        tf.addRow(row2)
        self.test_lbl = QLabel("")
        self.test_lbl.setWordWrap(True)
        tf.addRow(self.test_lbl)
        root.addWidget(test)

        # recovery
        rec = QGroupBox("Recovery")
        rf = QVBoxLayout(rec)
        lbl = QLabel("If NEXUS stops recognising you (a cold, a new microphone), authenticate "
                     "here to pause the lock for 30 minutes, then use Improve profile. "
                     "Typed commands always work.")
        lbl.setWordWrap(True)
        rf.addWidget(lbl)
        row3 = QHBoxLayout()
        self.pause_btn = QPushButton("Pause Voice Lock for 30 min")
        self.pause_btn.clicked.connect(self._pause)
        self.resume_btn = QPushButton("Resume now")
        self.resume_btn.clicked.connect(self._resume)
        self.pin_btn = QPushButton("Change recovery PIN")
        self.pin_btn.clicked.connect(self._change_pin)
        for b in (self.pause_btn, self.resume_btn, self.pin_btn):
            row3.addWidget(b)
        rf.addLayout(row3)
        root.addWidget(rec)

        # diagnostics
        diag = QGroupBox("Voice recognition diagnostics")
        dv = QVBoxLayout(diag)
        self.diag = QPlainTextEdit()
        self.diag.setReadOnly(True)
        self.diag.setMinimumHeight(150)
        self.diag.setFont(px_font(11))
        dv.addWidget(self.diag)
        root.addWidget(diag)

        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        close.accepted.connect(self.accept)
        outer.addWidget(close)

        self._syncing = False
        self._event_sig.connect(self._on_event)
        self._test_sig.connect(self._on_test)
        self._devices_sig.connect(self._fill_mics)
        self._listener = lambda msg: self._safe_emit(msg)
        self.vl.subscribe(self._listener)
        self._refresh()
        self._timer = QTimer(self)
        self._timer.setInterval(1500)
        self._timer.timeout.connect(self._refresh_diag)
        self._timer.start()
        threading.Thread(target=self._load_mics, daemon=True, name="voicelock-mics").start()

    # plumbing
    def _safe_emit(self, msg: dict) -> None:
        try:
            self._event_sig.emit(msg)
        except RuntimeError:
            pass

    def done(self, r) -> None:
        self.vl.unsubscribe(self._listener)
        self._timer.stop()
        super().done(r)

    def _ticket(self, why: str) -> str | None:
        return authenticate(self, why)

    # refresh
    def _refresh(self) -> None:
        st = self.vl.status()
        s = st["settings"]
        mode = st["mode"]
        text = {
            "unenrolled": "○ Voice Lock is not set up. NEXUS responds to anyone it hears. "
                          "Press “Enroll my voice” to make it yours.",
            "off": "◐ Owner-Only Mode is OFF. NEXUS responds to any voice.",
            "paused": f"◐ Voice Lock is paused for another {st['paused_s'] // 60 + 1} min (recovery).",
            "loading": "◌ Loading the speaker model… voice commands wait until it is ready.",
            "error": "✗ Voice verification is unavailable, so voice commands are DISABLED "
                     "(nobody can control NEXUS by voice). " + (st["profile_error"] or st["model_error"]),
            "active": "● Voice Lock is ACTIVE — NEXUS responds only to your verified voice.",
        }[mode]
        self.banner.setText(text)
        self._syncing = True
        try:
            self.owner_only.setChecked(bool(s["owner_only"]))
            self.owner_only.setEnabled(bool(st["enrolled"]))
            self.level_buttons.get(s["level"], self.level_buttons["balanced"]).setChecked(True)
            self.antispoof.setChecked(bool(s["anti_spoof"]))
            self.background.setChecked(bool(s["background_rejection"]))
        finally:
            self._syncing = False
        p = st["profile"]
        if p:
            self.profile_lbl.setText(
                f"Enrolled {_ts(p['created'])}; updated {_ts(p['updated'])}. "
                f"{p['enroll_seconds']:.0f} s of speech, {p['recordings']} recordings, "
                f"{p['improvements']} improvement(s). Model: {p['model']}."
                + (f"\n⚠ {p['warning']}" if p.get("warning") else ""))
            self.enroll_btn.setText("Re-enroll voice")
        else:
            self.profile_lbl.setText("No voice profile." + (f"  {st['profile_error']}" if st["profile_error"] else ""))
            self.enroll_btn.setText("Enroll my voice")
        self.improve_btn.setEnabled(bool(p))
        self.delete_btn.setEnabled(bool(p) or bool(st["enrolled"]))
        self.test_me.setEnabled(bool(p))
        self.test_other.setEnabled(bool(p))
        self.resume_btn.setEnabled(mode == "paused")
        self.pause_btn.setEnabled(mode in ("active", "error", "loading"))
        self.pin_btn.setEnabled(bool(st["has_pin"]))
        a = st["antispoof"]
        self.spoof_lbl.setText(
            ("On" if s["anti_spoof"] else "Off") + " — replay fingerprinting and channel check active; "
            f"ML spoof detector: {a.get('ml_detector')}. Confirmations are off, so an accepted "
            "voice can delete files or shut down the computer without a second question.")
        self._refresh_diag(st)

    def _refresh_diag(self, st: dict | None = None) -> None:
        st = st or self.vl.status()
        m = st["metrics"]
        c = m["counts"]
        lines = [
            f"Mode: {st['mode']}    Model: {st['model'] or '—'} on {st['device'] or '—'}"
            f" (loaded in {st['model_load_ms']:.0f} ms)    state: {st['model_state']}",
        ]
        if st.get("model_error"):
            lines.append(f"Model error: {st['model_error']}")
        p = st["profile"] or {}
        if p:
            lines.append(f"Thresholds: {p.get('thresholds')}    owner mean {p.get('genuine_mean')}"
                         f"  owner p05 {p.get('genuine_p05')}  impostor p99.9 {p.get('impostor_p999')}")
        lines.append(f"Live decisions: accepted {c.get('accepted', 0)}, rejected {c.get('rejected', 0)}, "
                     f"two voices {c.get('multi_voice_rejected', 0)}, suspected recordings "
                     f"{c.get('spoof_rejected', 0)}, takeovers {c.get('takeover', 0)}, "
                     f"wake accepted {c.get('wake_accepted', 0)} / rejected {c.get('wake_rejected', 0)}")
        lines.append("(These count real use, not accuracy: NEXUS cannot know who was really talking.)")
        for key, label in (("verify_ms", "Verification compute time"),
                           ("decision_ms", "Speech onset → verdict"),
                           ):
            d = m[key]
            if d.get("n"):
                lines.append(f"{label}: median {d['median']} ms, p90 {d['p90']} ms, max {d['max']} ms (n={d['n']})")
        proc = st.get("process")
        if proc:
            lines.append(f"NEXUS process memory: {proc['rss_mb']} MB, threads {proc['threads']}")
        for r in reversed(m.get("recent", [])[-6:]):
            lines.append(f"  {time.strftime('%H:%M:%S', time.localtime(r['t']))} {r['kind']:<8} "
                         f"{'ACCEPT' if r['accepted'] else ('wait' if not r['decided'] else 'REJECT')} "
                         f"score {r['score']:.2f}/{r['threshold']:.2f} {r['speech_s']:.1f}s "
                         f"{r['ms']:.0f}ms {r['reason']}")
        self.diag.setPlainText("\n".join(lines))

    def _on_event(self, msg: dict) -> None:
        if msg.get("type") == "verdict":
            v = msg["verdict"]
            thr = max(v.get("threshold", 0.0), 1e-3)
            pct = int(max(0.0, min(1.0, v["score"] / (thr * 1.6))) * 100)
            self.live.setValue(pct)
            self.live.setFormat(f"{v['score']:.2f} (threshold {thr:.2f}) — "
                                + ("owner" if v["accepted"] else "not accepted"))
            self.live_lbl.setText(f"Last: {v['kind']}, {v['speech_s']:.1f} s of speech, {v['reason']}")
        else:
            self._refresh()

    # actions
    def _owner_only_toggled(self, on: bool) -> None:
        if self._syncing:
            return
        self._apply({"owner_only": on}, "Switching Owner-Only Mode off lets anyone control NEXUS by voice.")

    def _level_chosen(self, key: str) -> None:
        if self._syncing:
            return
        self._apply({"level": key}, "Lowering the verification level makes it easier for "
                                    "another voice to be accepted.")

    def _toggle(self, name: str, on: bool) -> None:
        if self._syncing:
            return
        self._apply({name: on}, "Switching this protection off weakens Voice Lock.")

    def _apply(self, values: dict, why: str) -> None:
        try:
            self.vl.update_settings(values)
        except PermissionError:
            ticket = self._ticket(why)
            if ticket:
                try:
                    self.vl.update_settings(values, ticket=ticket)
                except Exception as exc:
                    QMessageBox.warning(self, "Voice Lock", str(exc))
        except Exception as exc:
            QMessageBox.warning(self, "Voice Lock", f"Not saved: {exc}")
        self._refresh()

    def _enroll(self) -> None:
        ticket = None
        if self.vl.enrolled or self.vl.profile is not None:
            ticket = self._ticket("Re-enrolling replaces your voice profile.")
            if not ticket:
                return
        wiz = EnrollmentWizard(self, "enroll", ticket)
        wiz.exec()
        wiz.deleteLater()
        self._refresh()

    def _improve(self) -> None:
        ticket = self._ticket("Improving the profile adds new recordings to it.")
        if not ticket:
            return
        wiz = EnrollmentWizard(self, "improve", ticket)
        wiz.exec()
        wiz.deleteLater()
        self._refresh()

    def _delete(self) -> None:
        if QMessageBox.question(self, "Delete voice profile",
                                "Delete your voice profile and every Voice Lock recording? "
                                "NEXUS will respond to anyone until you enroll again.") \
                != QMessageBox.StandardButton.Yes:
            return
        ticket = self._ticket("Deleting the profile switches Voice Lock off.")
        if not ticket:
            return
        try:
            self.vl.delete_profile(ticket)
        except Exception as exc:
            QMessageBox.warning(self, "Voice Lock", str(exc))
        self._refresh()

    def _pause(self) -> None:
        ticket = self._ticket("Pausing lets any voice control NEXUS for 30 minutes.")
        if ticket:
            self.vl.pause(30, ticket)
        self._refresh()

    def _resume(self) -> None:
        self.vl.resume()
        self._refresh()

    def _change_pin(self) -> None:
        ticket = self._ticket("Changing the recovery PIN.")
        if not ticket:
            return
        d = QDialog(self)
        d.setWindowTitle("New recovery PIN")
        lay = QFormLayout(d)
        a, b = QLineEdit(), QLineEdit()
        for e in (a, b):
            e.setEchoMode(QLineEdit.EchoMode.Password)
        lay.addRow("New PIN", a)
        lay.addRow("Repeat", b)
        msg = QLabel("")
        lay.addRow(msg)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        lay.addRow(bb)

        def save():
            if a.text() != b.text():
                msg.setText("The two PINs differ.")
                return
            ok, text = auth.set_pin(a.text(), ticket)
            msg.setText(text)
            if ok:
                d.accept()
        bb.accepted.connect(save)
        bb.rejected.connect(d.reject)
        d.exec()
        d.deleteLater()

    def _run_test(self, who: str) -> None:
        for b in (self.test_me, self.test_other):
            b.setEnabled(False)
        self.test_lbl.setText("Listening for 4 seconds — " + ("speak normally." if who == "owner"
                                                            else "let the other person speak."))
        rec = Recorder("test")
        if not rec.start():
            self.test_lbl.setText(f"Microphone error: {rec.error}")
            self._refresh()
            return

        def run():
            time.sleep(4.0)
            audio = rec.stop()
            v = self.vl.verify_now(audio, kind="test") if self.vl.load_model_now() else None
            try:
                self._test_sig.emit(v, who)
            except RuntimeError:
                pass
        threading.Thread(target=run, daemon=True, name="voicelock-test").start()

    def _on_test(self, v, who: str) -> None:
        self._refresh()
        if v is None:
            self.test_lbl.setText("Verification is not available right now.")
            return
        expect = (who == "owner")
        good = v.accepted == expect
        verdict = "recognised as you" if v.accepted else "NOT recognised as you"
        self.test_lbl.setText(f"{'✓' if good else '✗'} {verdict} — match {v.score:.2f}, "
                              f"threshold {v.threshold:.2f}, {v.speech_s:.1f} s speech, "
                              f"{v.ms:.0f} ms. {v.reason}")

    # microphone selection (same setting as AUDIO DEVICES / Voice settings)
    def _load_mics(self) -> None:
        try:
            from core.audio_devices import list_devices
            names = list_devices("input")
        except Exception:
            names = []
        try:
            self._devices_sig.emit(list(names))
        except RuntimeError:
            pass

    def _fill_mics(self, names: list) -> None:
        from core.audio_devices import DEFAULT_LABEL
        from memory.config_manager import get_input_device
        saved = get_input_device()
        self.mic.clear()
        self.mic.addItem(DEFAULT_LABEL, "")
        for n in names:
            if n and n != DEFAULT_LABEL:
                self.mic.addItem(n, n)
        i = self.mic.findData(saved or "")
        if i < 0 and saved:
            self.mic.addItem(f"{saved} (not connected)", saved)
            i = self.mic.count() - 1
        self.mic.setCurrentIndex(max(0, i))
        self.mic.setEnabled(True)

    def _mic_chosen(self, _i: int) -> None:
        from memory.config_manager import get_input_device, save_input_device
        name = self.mic.currentData() or ""
        if name == (get_input_device() or ""):
            return
        save_input_device(name)
        cb = getattr(self.win, "on_audio_device_change", None)
        if callable(cb):
            cb()
        self.test_lbl.setText("Microphone changed. If NEXUS rejects you with it, use "
                              "Improve profile and record a few sentences with this microphone.")


def open_page(win) -> None:
    d = VoiceLockDialog(win)
    d.exec()
    d.deleteLater()


def maybe_first_run(win) -> bool:
    """First launch after the update: guide the owner through enrollment.
    Returns True when the guide was shown."""
    vl = vl_runtime.get()
    try:
        if vl.mode() != "unenrolled" or vl.settings.first_run not in ("pending", "later"):
            return False
    except Exception:
        return False
    box = QMessageBox(win)
    box.setWindowTitle("NEXUS Voice Lock")
    box.setText("Make NEXUS respond only to your voice?")
    box.setInformativeText(
        "Voice Lock learns your voice from about 1–2 minutes of speech (English, Urdu and "
        "mixed). After that, NEXUS ignores everyone else — they cannot wake it, interrupt it "
        "or control your computer by voice. Everything stays on this PC.")
    start = box.addButton("Set up now", QMessageBox.ButtonRole.AcceptRole)
    later = box.addButton("Remind me next time", QMessageBox.ButtonRole.RejectRole)
    never = box.addButton("Don't use Voice Lock", QMessageBox.ButtonRole.DestructiveRole)
    box.setDefaultButton(start)
    box.exec()
    clicked = box.clickedButton()
    if clicked is start:
        wiz = EnrollmentWizard(win, "enroll")
        wiz.exec()
        wiz.deleteLater()
        if vl.mode() == "unenrolled":
            vl.set_first_run("later")
    elif clicked is never:
        vl.set_first_run("never")
    else:
        vl.set_first_run("later")
    _ = later
    return True
