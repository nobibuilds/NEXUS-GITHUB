"""Live Windows benchmark. Uses configured providers and creates real Desktop files."""
import json
import statistics
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import patch

GOAL = "Research the latest developments in artificial intelligence, create a professional seven-slide PowerPoint presentation with verified sources, generate a Word document containing detailed presentation notes, organize both files in a new folder on my desktop and open the completed presentation. Continue working in the background while remaining available for conversation."


def main(repeats=5):
    from main import JarvisLive, TOOL_DECLARATIONS, discover_actions, discover_plugins
    from core import command_scope, execution, confirm, saving
    from core.tasks import desktop
    from core.tasks.engine import TaskEngine
    from core.voice.playback import PlaybackEngine
    from tools.test_operator import Player
    from win32com.client import Dispatch
    from pptx import Presentation
    from docx import Document

    live = object.__new__(JarvisLive)
    live.ui = Player()
    live._loop = live.session = None
    live._wake_enabled = False
    live.ui.run_tool = live._run_tool_for_plugin
    base = Path(__file__).resolve().parents[2]
    reserved = {t["name"] for t in TOOL_DECLARATIONS}
    live._action_registry = discover_actions(base/"actions", reserved, logger=lambda s: None)
    live._plugin_registry = discover_plugins(base/"plugins", reserved|live._action_registry.names(), logger=lambda s: None)
    times = []
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        execution.set_log_path(root/"audit.jsonl")
        eng = TaskEngine(root/"tasks", root/"reports", [desktop.agents_dir()])
        with patch.object(desktop, "ensure", return_value=eng), patch.object(
                confirm, "request", side_effect=AssertionError("unexpected prompt")) as prompts:
            for i in range(repeats):
                samples, ticks = [], []
                audio = PlaybackEngine(preroll_ms=0)
                stop = threading.Event()

                def probe():
                    while not stop.is_set():
                        t = time.perf_counter()
                        ticks.append(t)
                        audio.enqueue(1, b"\x00\x20"*480)
                        block = bytearray(960)
                        audio._callback(block, 480, None, None)
                        if any(block):
                            samples.append((time.perf_counter()-t)*1000)
                        stop.wait(max(.001, .02-(time.perf_counter()-t)))

                worker = threading.Thread(target=probe, daemon=True)
                worker.start()
                start = time.perf_counter()
                command_scope.typed(GOAL, live._on_text_command)
                tid = eng._last_local_tid
                task = eng.get(tid)
                assert task.get("hyperdrive")
                while task["status"] in ("queued", "running"):
                    t = time.perf_counter()
                    assert t-start < 125
                    time.sleep(.01)
                    task = eng.get(tid)
                duration = time.perf_counter()-start
                stop.set()
                worker.join(2)
                assert samples and len(samples) == len(ticks)
                print(json.dumps(dict(seconds=duration, status=task["status"], error=task["error"],
                                      perf=task.get("performance"), exports=task.get("exports"),
                                      prompts=prompts.call_count, callbacks=len(samples),
                                      gap_ms=1000*max((b-a for a,b in zip(ticks,ticks[1:])), default=0),
                                      max_ms=max(samples, default=0))), flush=True)
                if task["status"] != "done":
                    continue
                path = Path(task["exports"]["pptx"])
                notes = Path(task["exports"]["docx"])
                assert path.parent == notes.parent and path.parent.parent.samefile(saving.known_folder("desktop"))
                deck = Presentation(path)
                assert len(deck.slides) == 7
                body = "\n".join(p.text for p in Document(notes).paragraphs)
                for n in range(1, 6):
                    content, link = deck.slides[n].notes_slide.notes_text_frame.text.rsplit("\n", 1)
                    assert content in body and link in body and len(content) >= 145
                ppt = Dispatch("PowerPoint.Application")
                opened = next(d for d in ppt.Presentations if Path(d.FullName) == path)
                assert opened.Windows.Count and opened.Slides.Count == 7 and not prompts.called
                if i+1 < repeats and opened.Saved and opened.ReadOnly:
                    opened.Close()
                times.append(duration)
        eng.shutdown(3)
    if times:
        print("verified", len(times), "median", statistics.median(times), "worst", max(times))


if __name__ == "__main__":
    main()
