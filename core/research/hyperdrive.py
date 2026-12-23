"""Bounded background research and paired Office exports for local owner commands."""
from __future__ import annotations

import re
import time
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from contextvars import ContextVar
from itertools import zip_longest
from uuid import uuid4

from core import command_scope, desktop_session, outcome, saving
from core.research import brief, brief_files
from core.tasks.hyperdrive import NETWORK, OFFICE

MODELS = ThreadPoolExecutor(1, "brief-model")
KINDS = ("pptx", "docx")
OPEN = ContextVar("generated_deck", default=None)
BUDGET = {"Planning": 5, "Research": 40, "Outline": 25, "Generation": 20,
          "Verification": 10, "Opening": 5}


def request(text):
    m = re.fullmatch(
        r"research (?:the )?(?:latest (?:developments in |news (?:on|about) )?)?([\w -]{2,55}),? "
        r"(?:create|make|prepare) (?:a )?(?:professional )?(four|five|six|seven|eight|[4-8])[- ]slide "
        r"(?:powerpoint|pptx)(?: presentation)?(?: with (?:verified )?sources)?,? "
        r"(?:and )?(?:generate|create|write) (?:a )?word document (?:containing|with|of) "
        r"(?:detailed )?(?:presentation |speaker )?notes,? (?:organize|put|save) (?:both files|them) "
        r"in a new folder on (?:my |the )?desktop,? and open the (?:completed )?presentation[.!]?"
        r"(?: continue working in the background(?: while remaining available for conversation)?[.!]?)?",
        " ".join(text.split()), re.I)
    if m:
        n = m[2].lower()
        return m[1].strip(), int(n) if n.isdigit() else 4 + "four five six seven eight".split().index(n)


def launch():
    """Called only by open_app inside the serialized desktop permission dispatcher."""
    import pythoncom
    import win32gui
    from win32com.client import Dispatch
    mission, check = OPEN.get()
    path = mission.paths["pptx"]
    pythoncom.CoInitialize()
    try:
        app = Dispatch("PowerPoint.Application")
        check()
        if path.is_symlink() or path.read_bytes() != mission.data["pptx"]:
            return outcome.failed("open_app", "Presentation changed after verification")
        deck = app.Presentations.Open(str(path), ReadOnly=True, Untitled=False, WithWindow=True)
        from pathlib import Path
        deadline = time.monotonic()+6
        import win32process
        import psutil
        def matching(hwnd, found):
            if (win32gui.GetClassName(hwnd) == "PPTFrameClass"
                    and win32gui.IsWindowVisible(hwnd) and not win32gui.IsIconic(hwnd)
                    and path.stem in win32gui.GetWindowText(hwnd)
                    and psutil.Process(win32process.GetWindowThreadProcessId(hwnd)[1]).name().lower() == "powerpnt.exe"):
                found.append(hwnd)

        while time.monotonic() < deadline:
            visible = []
            win32gui.EnumWindows(matching, visible)
            check()
            if (Path(deck.FullName).samefile(path) and deck.Slides.Count == mission.count
                    and deck.Windows.Count and visible):
                mission.opened = True
                return outcome.done("open_app", verified=True, app="PowerPoint",
                                    hwnd=visible[0], evidence="Visible verified presentation")
            time.sleep(.1)
        return outcome.unverified("open_app", "Could not verify the presentation window")
    finally:
        pythoncom.CoUninitialize()


class Briefing:
    def __init__(self, cmd, player, spec):
        self.cmd, self.player = cmd, player
        self.objective, self.origin = cmd.text, "operator"
        self.topic, self.count = spec
        self.start = time.monotonic()
        self.stage = "Planning"
        self.mark = self.start
        self.findings = self.articles = ()
        self.data, self.paths, self.times = {}, {}, {}
        self.folder = None
        self.opened = False
        self.calls = 0
        self.completed = 0
        self.last = ""
        self.verified = "Pending"
        self.fallback = False

    def run(self, engine, tid, flags):
        import psutil
        process = psutil.Process()
        process.cpu_percent()
        clock = time.monotonic

        def check():
            if flags["halt"] or engine._stop.is_set() or not self.cmd.valid():
                raise InterruptedError("Mission paused, stopped or authorization expired")
            if clock()-self.start >= 120:
                raise TimeoutError("Briefing deadline reached")

        def report(active=()):
            check()
            active = list(active) + ["Template "+k for k, f in templates.items() if f.running()]
            engine.store.update(tid, performance=dict(
                stage=self.stage, elapsed=round(clock()-self.start, 3), active=list(active),
                completed=self.completed, ai=self.calls, sources=len(self.articles),
                last=self.last, times=self.times.copy(), verification=self.verified,
                cpu=round(process.cpu_percent()/max(1, psutil.cpu_count() or 1), 2),
                ram=round(process.memory_info().rss/1048576, 1), fallback=self.fallback))

        def stage(name):
            elapsed = round(clock()-self.mark, 3)
            self.times[self.stage] = round(self.times.get(self.stage, 0)+elapsed, 3)
            self.stage, self.mark = name, clock()
            engine._event(tid, "stage", name)
            report()

        def group(pool, jobs, deadline, optional=False):
            check()
            pending = {}
            result = {}
            for label, job in jobs.items():
                pending[pool.submit(job)] = (label, clock())
            try:
                while pending:
                    report(label for label, _ in pending.values())
                    remaining = deadline-clock()
                    if remaining <= 0:
                        if optional:
                            break
                        raise TimeoutError(self.stage + " exceeded its time budget")
                    done, _ = wait(pending, timeout=min(.5, remaining), return_when=FIRST_COMPLETED)
                    for future in done:
                        name, started = pending.pop(future)
                        self.last = f"{name} {clock()-started:.2f}s"
                        try:
                            result[name] = future.result()
                            self.completed += 1
                        except Exception as exc:
                            if not optional:
                                raise
                            engine._event(tid, "retry", f"{name} unavailable ({type(exc).__name__})")
                return result
            finally:
                for future in pending:
                    future.cancel()

        templates = {}
        if not self.articles:
            stage("Research")
            templates = {kind: OFFICE.submit(brief_files.template, kind) for kind in KINDS}
            jobs = {"Search": lambda: brief.search(self.topic)}
            if self.topic.lower() not in ("artificial intelligence", "ai"):
                jobs["Publications"] = lambda: brief.search(self.topic+" site:nature.com")
            if self.topic.lower() in ("artificial intelligence", "ai"):
                jobs.update({f"Index {i}": lambda u=u: brief.discover(u)
                             for i, u in enumerate(brief.DESKS, 1)})
            found = group(NETWORK, jobs, self.mark+10, True)
            groups = [found[k] for k in sorted(found)]
            urls = list(dict.fromkeys(u for row in zip_longest(*groups) for u in row if u))[:12]
            urls = [u for u in urls if not any(x in u for x in ("/subjects/", "/topic/", "?error="))]
            pages = group(NETWORK, {f"Article {i}": lambda u=u: brief.read(u)
                                    for i, u in enumerate(urls, 1)}, self.mark+BUDGET["Research"], True)
            ranked = [pages[k] for k in sorted(pages, key=lambda k: int(k.split()[1]))]
            self.articles = brief.select(ranked, self.count-2, self.topic)
        if not self.findings:
            stage("Outline")

            def outline():
                from core import gemini
                def count():
                    check()
                    if clock()-self.mark > BUDGET["Outline"]+10:
                        raise TimeoutError("Model budget spent")
                    self.calls += 1
                token = gemini.attempt_meter.set(count)
                try:
                    return brief.compose(self.articles)
                finally:
                    gemini.attempt_meter.reset(token)

            result = group(MODELS, {"Outline": outline}, self.mark+BUDGET["Outline"], True)
            if not result:
                self.fallback = True
                engine._event(tid, "recovery", "Retrying incomplete speaker notes once")
                result = group(MODELS, {"Outline": outline}, self.mark+BUDGET["Outline"]+10, True)
            if not result:
                raise ValueError("Could not obtain detailed grounded notes within the model budget")
            self.findings = result["Outline"]
        if not self.data:
            stage("Generation")
            self.data = group(OFFICE, {k: lambda k=k: brief_files.render(k, self.topic, self.findings)
                                       for k in KINDS}, self.mark+BUDGET["Generation"])
        stage("Verification")
        if not self.folder:
            root = saving.known_folder("desktop").resolve(strict=True)
            folder = root / ("Research briefing " + uuid4().hex[:10])
            check()
            folder.mkdir()
            self.folder = folder
        if self.folder.resolve() != self.folder:
            raise ValueError("Output directory changed")
        for kind in KINDS:
            check()
            if kind not in self.paths:
                path = self.folder / ((self.folder.name if kind == "pptx" else "Speaker notes")+"."+kind)
                with path.open("xb") as f:
                    f.write(self.data[kind])
                self.paths[kind] = path
        engine.store.update(tid, exports={k:str(p) for k, p in self.paths.items()})
        group(OFFICE, {"Check "+k: lambda k=k: brief_files.verify(
            self.paths[k], self.data[k], self.topic, self.findings) for k in KINDS},
            self.mark+BUDGET["Verification"])
        self.verified = "Files and citations checked"
        stage("Opening")
        report(["PowerPoint"])
        with command_scope.bind(self.cmd), desktop_session.foreground(check):
            token = OPEN.set((self, check))
            try:
                reply = self.player.run_tool("open_app", {"app_name": "PowerPoint"})
            finally:
                OPEN.reset(token)
        check()
        if not self.opened or not outcome.verified(reply):
            raise ValueError("Files verified but PowerPoint opening unconfirmed. " +
                             str(outcome.fields(reply).get("reason", ""))[:160])
        if any(p.is_symlink() or p.read_bytes() != self.data[k] for k, p in self.paths.items()):
            raise ValueError("Saved files changed while opening PowerPoint")
        self.last = f"PowerPoint {clock()-self.mark:.2f}s"
        self.completed += 1
        self.verified = "Files, citations and visible window verified"
        stage("Complete")
        engine._finish(tid, "done", report=str(self.paths["pptx"]),
                       exports={"docx":str(self.paths["docx"]), "pptx":str(self.paths["pptx"])},
                       result=f"Opened {self.count} slides and saved Word notes in {self.folder}. "
                              f"Checked {len(self.findings)} dated source excerpts.")
