"""Windows first run and device inventory. No recording or cloud probes at setup."""
import threading
from core import branding

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFormLayout, QHBoxLayout,
                             QLabel, QLineEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget)
from gui.style import px_font
from gui.theme import C
from memory import config_manager as cfg, history


def inventory():
    report = {"input": [], "output": [], "details": []}
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        for kind in ("input", "output"):
            names = {d["name"] for d in devices if d[f"max_{kind}_channels"] > 0}
            report[kind] = sorted(names)
        report["details"].append(f"PortAudio   /   {len(report['input'])} input and {len(report['output'])} output names")
    except Exception as exc:
        report["details"].append(f"Audio unavailable ({type(exc).__name__})")
    try:
        import cv2
        from core.cameras import _directshow_names
        names = _directshow_names()
        count = "inventory unavailable" if names is None else f"{len(names)} camera devices"
        report["details"].append(f"OpenCV {cv2.__version__}   /   {count}")
    except Exception as exc:
        report["details"].append(f"Vision inventory unavailable ({type(exc).__name__})")
    try:
        from core.windows_wake import available
        ready = available()
        report["details"].append("English wake recognition   /   " + ("Available" if ready else "Unavailable"))
    except Exception as exc:
        report["details"].append(f"Wake recognition unavailable ({type(exc).__name__})")
    return report


def provider_settings(name, key, model):
    fields = {"os_system": "windows", "local_only": name != "Gemini Live"}
    if name in ("Gemini Live", "OpenAI") and not key:
        raise ValueError("Enter your API key or select offline setup.")
    if name == "Gemini Live":
        fields.update(gemini_api_key=key, providers={"mode": "gemini"})
    elif name in ("OpenAI", "Ollama"):
        if not model:
            raise ValueError("Enter a model available to your account or installed in Ollama.")
        from providers.llm_openai import PRESETS
        service = name.lower()
        llm = "openai_compat@" + service
        creds = {llm: dict(catalog=service, model=model, base_url=PRESETS[name],
                           api_key=key if name == "OpenAI" else "")}
        speech = ""
        if name == "OpenAI":
            speech = "whisper@openai"
            creds[speech] = dict(catalog="openai", backend="api", model="whisper-1",
                                 base_url=PRESETS[name], api_key=key)
        fields["providers"] = dict(mode="pipeline", creds=creds,
                                   pipeline=dict(llm=llm, stt=speech, tts="system_tts"))
    return fields


class Setup(QDialog):
    scanned = pyqtSignal(dict)

    def __init__(self, win, first=True):
        super().__init__(win)
        self.first = first
        self.win = win
        self.setWindowTitle(branding.NAME + ("   /   First run" if first else "   /   Devices and privacy"))
        self.setWindowModality(Qt.WindowModality.ApplicationModal)
        self.setMinimumWidth(490)
        self.setFont(px_font(14))
        self.setStyleSheet(f"""
            QDialog {{background:{C.BG}}}
            QLabel,QCheckBox {{color:{C.WHITE};background:transparent}}
            QPushButton,QComboBox,QLineEdit,QAbstractItemView {{
                color:{C.WHITE};background:{C.PANEL2};border:1px solid {C.BORDER_B};
                border-radius:7px;padding:8px}}
            QPushButton:hover,QLineEdit:focus,QComboBox:focus {{border-color:{C.PRI}}}
            #next {{background:{C.PRI};color:{C.BG};font-weight:600}}
            QCheckBox {{spacing:9px;padding:4px}}
        """)
        root = QVBoxLayout(self)
        root.setContentsMargins(26, 22, 26, 24)
        root.setSpacing(14)
        brand = QLabel(branding.WORDMARK)
        brand.setStyleSheet(f"color:{C.PRI}")
        root.addWidget(brand)
        self.heading = QLabel()
        self.heading.setFont(px_font(23))
        root.addWidget(self.heading)
        self.pages = QStackedWidget()
        root.addWidget(self.pages)
        provider = QWidget()
        form = QFormLayout(provider)
        self.provider = QComboBox()
        self.provider.addItems(["Gemini Live", "OpenAI", "Ollama", "Offline setup"])
        self.key = QLineEdit()
        self.key.setEchoMode(QLineEdit.EchoMode.Password)
        self.model = QLineEdit()
        self.explain = QLabel()
        self.explain.setWordWrap(True)
        form.addRow("Provider", self.provider)
        form.addRow("API key", self.key)
        form.addRow("Model", self.model)
        form.addRow(self.explain)
        self.pages.addWidget(provider)
        self.provider.currentTextChanged.connect(self.select)
        self.select(self.provider.currentText())

        devices = QWidget()
        device_form = QFormLayout(devices)
        self.devices = {}
        settings = cfg.load_api_keys()
        for kind, label in (("input", "Microphone"), ("output", "Speakers")):
            combo = QComboBox()
            combo.setMinimumContentsLength(24)
            combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.addItem("Windows default", "")
            current = settings.get(kind+"_device")
            if current:
                combo.addItem(current, current)
                combo.setCurrentIndex(1)
            device_form.addRow(label, combo)
            self.devices[kind] = combo
        self.results = QLabel("Checking installed devices…")
        self.results.setWordWrap(True)
        self.results.setStyleSheet(f"color:{C.TEXT_MED}")
        device_form.addRow(self.results)
        self.mic = QCheckBox("Enable voice input at launch")
        self.camera = QCheckBox("Allow on-demand camera access")
        self.keep = QCheckBox("Keep conversation history on this PC")
        self.mic.setChecked(not settings.get("start_muted", True))
        self.camera.setChecked(settings.get("camera_allowed", False) is True)
        try:
            self.keep.setChecked(history.enabled())
        except Exception:
            self.keep.setEnabled(False)
            self.keep.setToolTip("History database unavailable")
        for option in (self.mic, self.camera, self.keep):
            device_form.addRow(option)
        note = QLabel("Inventory only. No recording during setup. Screen, camera and file sharing require separate session grants.")
        note.setWordWrap(True)
        device_form.addRow(note)
        self.pages.addWidget(devices)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.setStyleSheet(f"color:{C.AMB}")
        root.addWidget(self.error)
        controls = QHBoxLayout()
        root.addLayout(controls)
        self.back = QPushButton("Back")
        self.back.clicked.connect(lambda: self.page(0))
        controls.addWidget(self.back)
        controls.addStretch()
        self.next = QPushButton()
        self.next.setObjectName("next")
        self.next.clicked.connect(self.advance)
        controls.addWidget(self.next)
        self.page(0 if first else 1)
        self.scanned.connect(self.display)
        threading.Thread(target=self.scan, name="setup-inventory", daemon=True).start()

    def scan(self):
        result = inventory()
        try:
            self.scanned.emit(result)
        except RuntimeError:
            return  # Application closed during inventory.

    def display(self, report):
        for kind, combo in self.devices.items():
            for name in report[kind]:
                if combo.findData(name) < 0:
                    combo.addItem(name, name)
        self.results.setText("\n".join(report["details"]))

    def select(self, name):
        self.key.clear()
        self.model.clear()
        self.key.setEnabled(name in ("Gemini Live", "OpenAI"))
        self.model.setEnabled(name in ("OpenAI", "Ollama"))
        self.model.setPlaceholderText("Automatic" if name == "Gemini Live" else "Model ID" if self.model.isEnabled() else "")
        self.explain.setText({
            "Gemini Live": "Cloud conversation and voice. When enabled, microphone audio goes to Google.",
            "OpenAI": "Cloud chat and Whisper transcription. Enabled voice input goes to OpenAI.",
            "Ollama": "Text chat with a model already installed in a local Ollama server. No local transcription model included.",
            "Offline setup": "Use the planner, notes and system tools. Configure an AI provider later in Settings."
        }[name])

    def page(self, index):
        self.pages.setCurrentIndex(index)
        self.heading.setText("Devices and privacy" if index else "Connect your assistant")
        self.back.setVisible(self.first and index == 1)
        self.next.setText("Save settings" if index else "Continue")
        self.error.clear()

    def advance(self):
        try:
            fields = {}
            if self.first:
                fields = provider_settings(self.provider.currentText(), self.key.text().strip(), self.model.text().strip())
                if self.pages.currentIndex() == 0:
                    self.page(1)
                    return
            fields.update({kind+"_device": box.currentData() for kind, box in self.devices.items()})
            fields.update(start_muted=not self.mic.isChecked(), camera_allowed=self.camera.isChecked())
            if self.keep.isEnabled():
                history.enable(self.keep.isChecked())
            cfg.update_config(**fields)
            self.key.clear()
            if not self.camera.isChecked():
                self.win.center.sharing["camera"].setChecked(False)
                self.win.stop_camera_stream()
            if self.first:
                self.win._set_muted(not self.mic.isChecked())
                self.win.setup_ready.set()
            elif self.win.on_audio_device_change:
                self.win.on_audio_device_change()
            self.accept()
        except Exception as exc:
            self.error.setText(str(exc) if isinstance(exc, ValueError) else f"Could not save settings ({type(exc).__name__}). Check profile access.")
