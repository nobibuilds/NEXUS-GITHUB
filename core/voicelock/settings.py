"""NEXUS Voice Lock preferences.

Persisted in config/api_keys.json under "voice_lock" through
memory/config_manager.py (get_voice_lock / save_voice_lock). Nothing biometric
lives here: the voice profile itself is in config/voicelock/ (see profile.py),
encrypted for this Windows account.

Changing anything that makes the lock weaker (turning Owner-Only Mode off,
lowering the verification level, switching anti-spoofing or background
speaker rejection off) is only possible from the desktop settings page after
local authentication (auth.py). No tool, plugin, remote API or spoken command
can write these values: config_manager.save_voice_lock() refuses a weakening
change unless it is given a fresh authentication ticket.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields

LEVELS = ("balanced", "strict", "maximum")
BACKENDS = ("auto", "onnx", "speechbrain")
FIRST_RUN = ("pending", "later", "done", "never")

LEVEL_TEXT = {
    "balanced": ("BALANCED — recommended for everyday use. Accepts you reliably in "
                 "normal rooms, with different microphones and moods. Rarely, a "
                 "voice very similar to yours could be accepted."),
    "strict": ("STRICT — needs a higher match before anything you say is acted on. "
               "Other voices are rejected more firmly; you may occasionally have to "
               "repeat yourself when you whisper, shout or are far from the mic."),
    "maximum": ("MAXIMUM — rejects every uncertain or ambiguous match, overlapping "
                "voices included. Strongest protection, and the most likely to "
                "ignore you in noise, with a new microphone or when you have a cold."),
}
TRADE_OFF = ("Every level trades two mistakes against each other: accepting "
             "someone who is not you (false acceptance) and ignoring you "
             "(false rejection). A stricter level makes the first rarer and the "
             "second more common.")


def _strength(level: str) -> int:
    return LEVELS.index(level) if level in LEVELS else 0


@dataclass
class VoiceLockSettings:
    # Only the enrolled owner's voice reaches NEXUS. Takes effect as soon as a
    # profile exists; before enrollment NEXUS behaves as it always did.
    owner_only: bool = True
    level: str = "balanced"
    # Replay / synthetic-speech checks (antispoof.py).
    anti_spoof: bool = True
    # Reject instructions in which more than one voice is heard.
    background_rejection: bool = True
    # Keep the raw enrollment recordings (encrypted) after the profile is built.
    retain_recordings: bool = False
    backend: str = "auto"
    # First-run enrollment guide: pending (show it), later (show next launch),
    # done (enrolled), never (the owner chose not to use Voice Lock).
    first_run: str = "pending"

    @classmethod
    def from_dict(cls, raw) -> "VoiceLockSettings":
        raw = raw if isinstance(raw, dict) else {}
        out = cls()
        for f in fields(cls):
            if f.name not in raw:
                continue
            value, default = raw[f.name], getattr(out, f.name)
            try:
                if isinstance(default, bool):
                    value = bool(value)
                else:
                    value = str(value).lower()
            except (TypeError, ValueError):
                continue
            setattr(out, f.name, value)
        if out.level not in LEVELS:
            out.level = "balanced"
        if out.backend not in BACKENDS:
            out.backend = "auto"
        if out.first_run not in FIRST_RUN:
            out.first_run = "pending"
        return out

    def to_dict(self) -> dict:
        return asdict(self)

    def weaker_than(self, other: "VoiceLockSettings") -> bool:
        """True when self protects less than `other` does."""
        return ((other.owner_only and not self.owner_only)
                or _strength(self.level) < _strength(other.level)
                or (other.anti_spoof and not self.anti_spoof)
                or (other.background_rejection and not self.background_rejection))
