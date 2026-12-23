"""Wake, push-to-talk and audio devices."""
from __future__ import annotations

import threading

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QGroupBox,
    QLabel, QSpinBox, QVBoxLayout,
)

from gui.style import px_font


class VoiceSettingsDialog(QDialog):
    _devices_sig = pyqtSignal(list, list)

    def __init__(self, win) -> None:
        super().__init__(win)
        self.win = win
        self.setWindowTitle("NEXUS — Voice")
        self.setMinimumWidth(520)
        from memory.config_manager import (get_input_device, get_output_device,
                                           get_push_to_talk_enabled,
                                           get_voice_timeout, get_wake_word_enabled)
        self._mic_saved = get_input_device()
        self._spk_saved = get_output_device()
        self._wake_saved = bool(get_wake_word_enabled())
        self._ptt_saved = bool(get_push_to_talk_enabled())

        root = QVBoxLayout(self)
        conv = QGroupBox("Conversation")
        f = QFormLayout(conv)
        self.wake = QCheckBox("Wake-word activation (“Hey Nexus”)")
        self.wake.setChecked(self._wake_saved)
        self.ptt = QCheckBox("Push-to-talk (hold the hotkey to speak)")
        self.ptt.setChecked(self._ptt_saved)
        self.timeout = QSpinBox()
        self.timeout.setRange(15, 3600)
        self.timeout.setSuffix(" s")
        self.timeout.setValue(get_voice_timeout())
        self.timeout.setToolTip("With the wake word on, NEXUS goes back to sleep after this much silence.")
        f.addRow(self.wake)
        f.addRow(self.ptt)
        f.addRow("Inactivity timeout", self.timeout)
        root.addWidget(conv)


        dev = QGroupBox("Devices")
        d = QFormLayout(dev)
        self.mic = QComboBox()
        self.spk = QComboBox()
        for box, saved in ((self.mic, self._mic_saved), (self.spk, self._spk_saved)):
            box.addItem(saved or "System default", saved or "")
            box.setEnabled(False)
        d.addRow("Microphone", self.mic)
        d.addRow("Speaker", self.spk)
        root.addWidget(dev)

        status = QLabel("Listening pauses during replies and resumes after playback. Press Esc to stop speech.")
        status.setWordWrap(True)
        status.setFont(px_font(12))
        root.addWidget(status)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self._devices_sig.connect(self._fill_devices)
        threading.Thread(target=self._load_devices, daemon=True,
                         name="voice-settings-devices").start()

    # ── devices (worker thread -> signal) ───────────────────────────────────
    def _load_devices(self) -> None:
        try:
            from core.audio_devices import list_devices
            ins, outs = list_devices("input"), list_devices("output")
        except Exception:
            ins, outs = [], []
        try:
            self._devices_sig.emit(list(ins), list(outs))
        except RuntimeError:
            pass        # dialog closed before enumeration finished

    def _fill_devices(self, ins: list, outs: list) -> None:
        from core.audio_devices import DEFAULT_LABEL
        for box, names, saved in ((self.mic, ins, self._mic_saved),
                                  (self.spk, outs, self._spk_saved)):
            box.clear()
            box.addItem(DEFAULT_LABEL, "")
            for name in names:
                if name and name != DEFAULT_LABEL:
                    box.addItem(name, name)
            idx = box.findData(saved or "")
            if idx < 0 and saved:
                box.addItem(f"{saved} (not connected)", saved)
                idx = box.count() - 1
            box.setCurrentIndex(max(0, idx))
            box.setEnabled(True)

    # ── save ────────────────────────────────────────────────────────────────
    def _save(self) -> None:
        from memory.config_manager import (save_input_device, save_output_device,
                                           save_voice_timeout)
        values = {"conversation_timeout_s": self.timeout.value()}
        cb = getattr(self.win, "on_voice_settings_change", None)
        if callable(cb):
            cb(values)
        else:
            save_voice_timeout(self.timeout.value())
        devices_changed = False
        if self.mic.isEnabled():
            mic = self.mic.currentData() or ""
            spk = self.spk.currentData() or ""
            if mic != (self._mic_saved or ""):
                save_input_device(mic)
                devices_changed = True
            if spk != (self._spk_saved or ""):
                save_output_device(spk)
                devices_changed = True
        if devices_changed and callable(getattr(self.win, "on_audio_device_change", None)):
            self.win.on_audio_device_change()
        if self.wake.isChecked() != self._wake_saved and hasattr(self.win, "_toggle_wake_word"):
            self.win._toggle_wake_word()
        if self.ptt.isChecked() != self._ptt_saved and hasattr(self.win, "_toggle_ptt"):
            self.win._toggle_ptt()
        self.accept()
