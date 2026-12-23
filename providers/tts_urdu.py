"""
providers/tts_urdu.py — a voice that can read Urdu script, for the local pipeline.

WHY THE LOCAL PIPELINE NEEDS ITS OWN URDU VOICE
    Gemini Live speaks Urdu by itself. The local pipeline speaks through the
    voice chosen in the providers panel, and none of the usual ones read Urdu:

      * Piper publishes no Urdu voice (its catalogue has Arabic, Hindi-less
        English, Bengali ... but no `ur`).
      * Windows ships no Urdu SAPI voice on an ordinary install, and a system
        voice handed a script it does not cover returns success and silence.
      * ElevenLabs' fast models (flash/turbo v2.5, multilingual v2) do not list
        Urdu; Eleven v3 does.

    So when a reply is written in Urdu script (core/urdu.speaks_urdu_script),
    engine_pipeline hands it to this class instead, which tries, in order:

      1. ElevenLabs with the eleven_v3 model, when the pipeline's own voice is
         ElevenLabs (same key, same voice).
      2. Microsoft's neural Urdu voices (ur-PK-AsadNeural / ur-PK-UzmaNeural)
         through the `edge-tts` package. Free and no key, but ONLINE: the text
         is sent to Microsoft's speech service. It is the same service the Edge
         browser's Read Aloud uses; it is not an official API and may change.

    If all fail it raises with a sentence that says what to do. The text reply
    still appears on screen, so nothing is lost but the sound.

OUTPUT
    24 kHz mono signed 16-bit PCM, the speaker's format (providers/audio.py).
"""
from __future__ import annotations

import asyncio
from importlib.util import find_spec
from typing import AsyncIterator, Optional

from . import audio

ELEVEN_URDU_MODEL = "eleven_v3"


def _decode_mp3(data: bytes) -> bytes:
    from .tts_elevenlabs import _decode_mp3 as dec
    return dec(data)


class UrduVoice:
    def __init__(self, base_tts=None, cfg: Optional[dict] = None):
        from core import urdu
        self.cfg = dict(urdu.settings())
        if cfg:
            self.cfg.update(cfg)
        self.base = base_tts
        self.last_voice = ""
        self._eleven = None
        self.errors: list[str] = []

    # ── engines ──────────────────────────────────────────────────────────────
    def _eleven_tts(self):
        base = self.base
        if base is None or base.__class__.__name__ != "ElevenLabsTTS" or not getattr(base, "key", ""):
            return None
        if self._eleven is None:
            from .tts_elevenlabs import ElevenLabsTTS
            self._eleven = ElevenLabsTTS({
                "api_key": base.key, "voice_id": getattr(base, "voice_id", ""),
                "model": ELEVEN_URDU_MODEL,
                "stability": getattr(base, "stability", 0.5),
                "similarity": getattr(base, "similarity", 0.75)})
        return self._eleven

    async def _speak_eleven(self, text: str) -> AsyncIterator[bytes]:
        tts = self._eleven_tts()
        if tts is None:
            raise LookupError("ElevenLabs is not the configured voice")
        self.last_voice = f"elevenlabs/{ELEVEN_URDU_MODEL}"
        async for pcm in tts.speak(text):
            yield pcm

    async def _speak_edge(self, text: str) -> AsyncIterator[bytes]:
        if find_spec("edge_tts") is None:
            raise LookupError("the edge-tts package is not installed (run NEXUS_REPAIR.bat)")
        import edge_tts
        voice = str(self.cfg.get("edge_voice") or "ur-PK-AsadNeural")
        rate = str(self.cfg.get("edge_rate") or "+0%")
        comm = edge_tts.Communicate(text, voice, rate=rate)
        mp3 = bytearray()
        async for chunk in comm.stream():
            if chunk.get("type") == "audio" and chunk.get("data"):
                mp3 += chunk["data"]
        if not mp3:
            raise RuntimeError("the Urdu voice service returned no audio")
        pcm = await asyncio.to_thread(_decode_mp3, bytes(mp3))
        self.last_voice = f"edge/{voice}"
        for piece in audio.chunk(pcm):
            yield piece

    # ── the voice ────────────────────────────────────────────────────────────
    async def speak(self, text: str) -> AsyncIterator[bytes]:
        text = (text or "").strip()
        if not text:
            return
        engines = [e for e in (self.cfg.get("engines") or ["elevenlabs", "edge"])
                   if e in ("elevenlabs", "edge")]
        self.errors = []
        for name in engines:
            runner = self._speak_eleven if name == "elevenlabs" else self._speak_edge
            produced = False
            try:
                async for pcm in runner(text):
                    produced = True
                    yield pcm
                if produced:
                    return
                self.errors.append(f"{name}: no audio")
            except asyncio.CancelledError:
                raise
            except LookupError as e:          # engine not set up: try the next quietly
                self.errors.append(f"{name}: {e}")
            except Exception as e:
                if produced:                  # half a sentence was already spoken
                    raise
                self.errors.append(f"{name}: {type(e).__name__}: {e}")
        raise RuntimeError(
            "no Urdu voice is available (" + "; ".join(self.errors) + "). The Urdu voice needs an "
            "internet connection and the edge-tts package (NEXUS_REPAIR.bat installs it), or an "
            "ElevenLabs key as the pipeline voice.")

    async def warmup(self) -> None:
        return None
