"""Offline task-engine load and synthetic 20 ms speaker deadlines. No microphone."""
import json
import statistics
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

from core import outcome
from core.voice.playback import PlaybackEngine
from core.tasks import desktop
from core.tasks.engine import TaskEngine


class Reads:
    has_web = True

    def declarations(self):
        return []

    def execute(self, name, args):
        time.sleep(.12)
        return outcome.done(name, verified=True, evidence=args["path"])


def ask(system, turns, declarations):
    if turns[-1]["role"] == "tool":
        return {"text": "Completed comparison of input files."}
    return {"calls": [dict(id=str(i), name="read_input", args={"path": str(i)}) for i in range(4)]}


def run(cpu=False):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        eng = TaskEngine(root/"tasks", root/"reports", [desktop.agents_dir()], ask_fn=ask,
                         tools_factory=lambda *_: Reads(), autostart=False,
                         context_fn=lambda: {"assistant_name":"NEXUS"})
        ids = [eng.start("Compare four attachments", agent="general")["id"] for _ in range(2)]
        audio = PlaybackEngine()
        pcm = b"\x00\x20"*480
        block = bytearray(960)
        durations, late = [], []
        stop = threading.Event()

        def callback():
            due = time.perf_counter()
            while not stop.is_set():
                start = time.perf_counter()
                late.append(max(0, 1000*(start-due)))
                audio.enqueue(1, pcm)
                audio._callback(block, 480, None, None)
                durations.append((time.perf_counter()-start)*1000)
                due += .020
                stop.wait(max(0, due-time.perf_counter()))

        def busy(*_):
            until = time.perf_counter()+1.2
            while time.perf_counter() < until:
                sum(i*i for i in range(800))
            return {"text":"Completed fixture."}

        if cpu:
            eng._ask = busy
        thread = threading.Thread(target=callback, daemon=True)
        thread.start()
        try:
            with patch.object(eng, "_export", return_value={}):
                start = time.perf_counter()
                eng._dispatch()
                for tid in ids:
                    eng._workers[tid].join(8)
                    assert eng.get(tid)["status"] == "done", eng.get(tid)["error"]
                elapsed = time.perf_counter()-start
        finally:
            stop.set()
            thread.join(2)
            eng.shutdown(2)
        assert audio.delivered_seconds(1) > 0 and any(block)
        return [round(x, 2) for x in (elapsed*1000, max(durations), sorted(late)[int(.95*len(late))],
                                      max(late), sum(x>20 for x in late))]


def windows_output():
    """Opt-in silent output test with real callbacks, no input device."""
    import sounddevice as sd

    events = []

    def factory(**kwargs):
        original = kwargs["callback"]

        def timed(data, frames, timing, status):
            start = time.perf_counter()
            original(data, frames, timing, status)
            events.append((start, time.perf_counter()-start, status.output_underflow))

        return sd.RawOutputStream(**dict(kwargs, callback=timed))

    for enabled in (False, True):
        audio = PlaybackEngine(stream_factory=factory)
        audio.enqueue(1, bytes(24000*2*6))
        audio.start()
        try:
            time.sleep(.35)
            events.clear()
            from core.features import enabled as configured
            with patch("core.features.enabled", side_effect=lambda name: enabled if name == "hyperdrive" else configured(name)):
                run(True)
                run(True)
            rows = events.copy()
            if not audio.alive or len(rows)<2:
                raise RuntimeError("No active output callbacks")
            print(json.dumps(dict(hyperdrive=enabled, callbacks=len(rows),
                                  latency_s=audio.latency, underflows=sum(r[2] for r in rows),
                                  max_callback_ms=round(max(r[1] for r in rows)*1000, 3),
                                  max_gap_ms=round(max(b[0]-a[0] for a,b in zip(rows, rows[1:]))*1000, 2))))
        finally:
            audio.close()


if __name__ == "__main__":
    import sys
    if "--windows-output" in sys.argv:
        windows_output()
        raise SystemExit
    for cpu in (False, True):
        samples = [run(cpu) for _ in range(3)]
        print(json.dumps(dict(cpu=cpu, samples=samples, medians=list(map(statistics.median, zip(*samples))))))
