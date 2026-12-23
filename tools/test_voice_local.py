"""Real Windows SAPI synthesis and grammar. No microphone, playback or cloud request."""
import asyncio
import threading
import numpy as np
from providers.tts_system import SystemTTS
from core.windows_wake import _recognize
from core.wake_word import DEFAULT_THRESHOLD, WakeWordDetector


async def run():
    for text, positive in (("Open the window", False), ("Hey Nexus", True)):
        pieces = [chunk async for chunk in SystemTTS({}).speak(text)]
        wave = np.frombuffer(b"".join(pieces), dtype="<i2")
        assert len(wave)>2400 and np.max(np.abs(wave.astype(float)))>170
        pcm = np.interp(np.arange(0,len(wave),1.5),np.arange(len(wave)),wave).astype("<i2")
        pcm = np.pad(pcm,(1600,8000))
        score = _recognize(pcm.tobytes())
        print(f"SAPI {text!r}, {len(wave)} samples at 24 kHz, 16 kHz recognition {score:.5f}")
        assert (score >= DEFAULT_THRESHOLD) == positive
        if positive:
            event = threading.Event()
            calls = []
            def detected():
                calls.append(1)
                event.set()
            worker = WakeWordDetector(detected)
            assert worker.start()
            try:
                for offset in range(0,len(pcm),1280):
                    worker.feed(pcm[offset:offset+1280])
                assert event.wait(12)
            finally:
                worker.stop()
                worker._thread.join(10)
            assert not worker._thread.is_alive() and calls == [1]
            print("PASS Windows detector emitted one callback and stopped")


if __name__ == "__main__":
    asyncio.run(run())
