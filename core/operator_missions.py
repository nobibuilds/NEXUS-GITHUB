"""Bounded Operator missions, dispatched by the normal TaskEngine worker pool."""
import threading
import time
from pathlib import Path

from core import command_scope, confirm, desktop_session as session, execution, features, inputlock, outcome
from core.operator_plan import compile_plan, step, tool_call, SENSITIVE, SAFE_REPLAY
from core.tasks import desktop

ACTIVE = {"queued", "running", "paused", "scheduled", "waiting_quota"}
CONTROL = {"pause", "resume", "cancel", "status", "redirect", "replan", "stop"}
READ_ONLY = {"research_error","ocr","table","point","previous","read", "active", "metrics", "windows", "page", "map", "inspect"}


def submit(text, player=None, remote_guard=None, engine=None):
    if not features.enabled("operator_missions"):
        raise ValueError("Operator disabled")
    session.check()
    text = str(text or "").strip()
    if not 1 <= len(text) <= 2000 or SENSITIVE.search(text) or inputlock.held():
        raise ValueError("Unlock the desktop and give a short objective without secrets")
    player = player or desktop.operator_player()
    if not callable(getattr(player, "run_tool", None)):
        raise ValueError("Desktop action registry is not ready")
    eng = engine or desktop.ensure()
    requested = text
    owner = command_scope.current()
    if (remote_guard is None and owner and owner.text == text and owner.valid()
            and text.lower().startswith("research ") and features.enabled("hyperdrive")):
        from core.research.hyperdrive import request, Briefing
        spec = request(text)
        if spec:
            with eng._lock:
                mission = Briefing(owner, player, spec)
                task = eng.start(text, agent="researcher", minutes=2, deliver="panel",
                                 extra={"operator_report": True, "hyperdrive": True,
                                        "required_exports": ["pptx", "docx"]})
                eng._operators[task["id"]] = mission
                eng._last_local_tid = task["id"]
                return task
    if not remote_guard and (window := command_scope.window_request(text)):
        cmd = command_scope.current()
        if cmd and cmd.valid() and cmd.text==text:
            if window.endswith(" it"):
                last = getattr(eng,"_last_local_operator",None)
                if (not last or last.guard or last.epoch.is_set() or time.monotonic()>last.deadline
                        or not last.completed or (eng.get(getattr(last,"tid","")) or {}).get("status")!="done"):
                    raise ValueError("No recent verified application")
                prior = last.completed[-1]
                target = {"digit":"calculator","calculate":"calculator","notepad":"notepad"}.get(prior["op"])
                if prior["op"] in {"open","focus","maximize","minimize","restore"}:
                    target = prior["target"]
                if not target or not command_scope.window_request("open "+target):
                    raise ValueError("No unambiguous routine application")
                window = window.split()[0]+" "+target
            text = window
    if not remote_guard and text.casefold().startswith("run routine "):
        from core.operator_recorder import lookup
        from core.operator_plan import local,validate
        cmd = command_scope.current()
        if not cmd or not cmd.valid() or cmd.text!=text:
            raise ValueError("Routine needs a current local request")
        routine = lookup(text[12:].strip())
        if not routine:
            raise ValueError("Unknown routine")
        validate(local(routine),routine,remote=True)
        text = routine
    from core.arithmetic import parse
    if not remote_guard and not parse(text) and text.casefold().startswith(("research ", "research: ")) and not text.lower().startswith("research this error"):
        report = eng.start(text, agent="researcher", deliver="panel", extra={"operator_report": True})
        if command_scope.current():
            eng._last_local_tid = report["id"]
        return report
    mission = Mission(text, player, remote_guard)
    mission.original = requested
    with eng._lock:
        for existing in eng._operators.values():
            if existing.objective == text and existing.origin == mission.origin:
                raise ValueError("This mission is already active")
        task = eng.start_operator(mission)
        if mission.command:
            eng._last_local_operator = mission
            eng._last_local_tid = task["id"]
        return task


def follow(action, engine=None):
    """Continue one live local objective. Replay only failed, non-mutating observations."""
    eng = engine or desktop.ensure()
    cmd = command_scope.current()
    if not cmd or not cmd.valid() or command_scope.followup(cmd.text)!=action:
        return outcome.failed("operator","No current owner follow-up")
    if action=="stop":
        return control(action,engine=eng)
    if action=="cancel_research":
        active = [r for r in eng.store.all() if r.get("origin")=="desk" and r.get("agent")=="researcher"
                  and r["status"] in ACTIVE and r.get("via")!="nexus-remote"]
        if len(active)!=1:
            return outcome.blocked("operator","No unique active local research task")
        tid = active[0]["id"]
        if not eng.cancel(tid) or eng.get(tid)["status"]!="cancelled":
            return outcome.unverified("operator","Research cancellation was not verified")
        if "continue the other task" in cmd.text.casefold():
            other = [r for r in eng.store.all() if r["id"]!=tid and r.get("via")=="operator" and r["status"] in ACTIVE]
            if len(other)==1 and other[0]["status"]=="paused":
                if not eng.resume(other[0]["id"]) or eng.get(other[0]["id"])["status"] not in {"running","queued","done"}:
                    return outcome.partial("operator","Research cancelled, resume unverified",mission=tid)
            elif len(other)!=1:
                return outcome.partial("operator","Research cancelled, no unique other desktop mission",mission=tid)
            eng._last_local_tid=other[0]["id"]
            selected=eng._operators.get(other[0]["id"])
            if selected and selected.command and not selected.guard:
                eng._last_local_operator=selected
        return outcome.done("operator",verified=True,mission=tid,mission_status="cancelled",evidence="Research cancellation read back")
    with eng._lock:
        latest = eng.get(getattr(eng,"_last_local_tid",""))
        if latest and latest.get("operator_report") and action in {"pause","resume","cancel","status"}:
            return control(action,latest["id"],engine=eng)
        last = getattr(eng,"_last_local_operator",None)
        if not last and action=="resume" and features.enabled("mission_recovery"):
            # Only allow a fresh local request to repeat remaining read-only probes.
            from core.operator_plan import local
            prior = next((r for r in eng.list(60) if r.get("operator") and r.get("via")=="operator"),None)
            if prior and prior.get("interrupted") and not prior.get("notes_in"):
                rows = local(prior["task"]) or []
                done = [a["action"] for a in prior.get("op_state",{}).get("attempts",[]) if a.get("verified")]
                if (len(done)<len(rows)<=8 and done==[s["op"] for s in rows[:len(done)]]
                        and all(s["op"] in {"metrics","windows"} for s in rows)):
                    text = "; ".join("metrics" if s["op"]=="metrics" else "list windows" for s in rows[len(done):])
                    new = submit(text,engine=eng)
                    eng.store.update(new["id"],continued_from=prior["id"])
                    return outcome.started("operator",mission=new["id"],checkpoint=prior["id"])
        if not last or last.guard or last.epoch.is_set() or time.monotonic()>last.deadline:
            return outcome.blocked("operator","No local mission context")
        tid = next((k for k,m in eng._operators.items() if m is last),getattr(last,"tid",None))
        if not tid:
            return outcome.blocked("operator","No local mission record")
        row = eng.get(tid)
        if action in {"resume","replan"} and row["status"]=="failed":
            if (not last.command or not last.command.valid() or last.completed or not last.pending or
                    last.pending[0]["op"] not in {"active","windows","read","ocr","table","highlight","point","metrics"}
                    or len(last.pending)!=1 or not last.command.take("followup")):
                return outcome.blocked("operator","No safe repeat at the last checkpoint",mission=tid)
            with command_scope.bind(last.command):
                task = submit(last.objective,last.player,engine=eng)
            return outcome.started("operator",mission=task["id"])
        if action=="resume" and row["status"] in {"running","queued","done"}:
            action="status"
    return control(action,tid=tid,engine=eng)


def control(action, tid="", note="", engine=None):
    eng = engine or desktop.ensure()
    if action == "stop":
        session.stop()
        for task in eng.store.all():
            if (task.get("operator") or task.get("operator_report")) and task["status"] in ACTIVE:
                eng.cancel(task["id"])
        return outcome.done("operator", verified=session.stopped(), emergency_stop=True)
    pool = [eng.get(tid)] if tid else eng.store.all()
    rows = [r for r in pool if r and (r.get("operator") or r.get("operator_report"))]
    live = [r for r in rows if r["status"] in ACTIVE]
    if not tid and len(live) > 1:
        return outcome.ask("operator", "Which mission?", ids=" ".join(r["id"] for r in live))
    task = max(live or rows, key=lambda r:r["created"], default=None)
    if task is None:
        return outcome.failed("operator", "No matching mission")
    tid = task["id"]
    if action in ("redirect", "replan"):
        note = "Use another approach" if action == "replan" else note.strip()
        with eng._lock:
            mission = eng._operators.get(tid)
            if mission and action == "redirect":
                mission.redirect_command = command_scope.current()
            if not note or SENSITIVE.search(note) or not eng.steer(tid, note[:500]):
                return outcome.failed("operator", "Cannot redirect this mission")
    elif action in ("pause", "resume", "cancel"):
        if not getattr(eng, action)(tid):
            return outcome.failed("operator", "Mission is not in a suitable state")
    elif action != "status":
        return outcome.failed("operator", "Unknown mission control")
    row = eng.get(tid)
    expected = {"pause":{"paused"},"resume":{"queued","running","done"},"cancel":{"cancelled"}}
    if action in expected and row["status"] not in expected[action]:
        return outcome.unverified("operator","Mission state changed before verification",mission=tid)
    state = row.get("op_state", {})
    return outcome.done("operator", verified=True, mission=tid, mission_status=row["status"],
                        active=state.get("tool", ""), completed=state.get("completed", 0),
                        remaining=len(state["upcoming"]) if "upcoming" in state else "unknown",
                        phase=state.get("phase") or (row.get("research") or {}).get("phase",row["status"]),
                        observed="task record") + "\n" + outcome.untrusted(
                            "mission", row["error"] or row["result"] or row["title"])


class Mission:
    def __init__(self, objective, player, guard=None):
        self.original = objective
        self.objective, self.player, self.guard = objective, player, guard
        self.command = None if guard else command_scope.current()
        self.redirect_command = None
        self.origin = "nexus-remote" if guard else "operator"
        self.pending = []
        self.history = []
        self.completed = []
        self.notes = 0
        self.repairs = 0
        self.epoch = session._epoch
        self.deadline = time.monotonic() + 180
        self.active = ""
        self.last_app = ""
        self.expected_app = ""
        self.seen = set()
        self.receipts = []
        self.inflight = False
        self.observation = ""
        self._probe = None

    def check(self):
        if self.flags["halt"] or self.flags["finish"] or self.engine._stop.is_set():
            raise RuntimeError("Mission interrupted")
        if inputlock.held() or session.stopped() or self.epoch.is_set():
            raise RuntimeError("Operator stopped or desktop locked")
        if time.monotonic() >= self.deadline:
            raise TimeoutError("Mission deadline reached")
        if self.guard and self.pending and not self.guard(self.pending[0]["op"]):
            raise PermissionError("Remote session ended or permission revoked")

    def publish(self, phase):
        state = {"phase": phase,"original":self.original,
                 "plan":[s["op"] for s in self.completed+self.pending], "tool": self.active, "application": self.last_app,
                 "completed": len(self.completed), "attempts": self.history[:],
                 "upcoming": [x["op"] + " " + x["target"] for x in self.pending],
                 "repairs": self.repairs, "origin": self.origin, "objective": self.objective}
        used = {"seconds":round(180-max(0,self.deadline-time.monotonic()),1),"rounds":len(self.history)}
        self.engine.store.update(self.tid,op_state=state,used=used)
        meter = self.flags.get("meter")
        if meter:
            active = [self.active] if self.active else []
            if self._probe and self._probe.running():
                active.append("operator_probe")
            meter(phase, active)

    def authorize(self, title, detail, approved):
        if self.guard:
            return outcome.failed(self.active, "Remote mission cannot approve desktop input")
        if not confirm._confirmations_on():
            self.check()
            self.publish("Executing")
            return approved()
        granted, declined = threading.Event(), threading.Event()
        key = "operator-" + self.tid
        self.publish("Waiting for desktop approval")
        reply = confirm.request(key, title, detail, lambda: "", on_cancel=declined.set,
                                require_screen=True, decision_event=granted)
        if not reply.startswith("[CONFIRMATION_PENDING]"):
            return outcome.failed(self.active, reply)
        try:
            end = min(self.deadline, time.monotonic()+confirm.TIMEOUT_SECONDS)
            while not granted.wait(.1):
                self.check()
                if declined.is_set() or time.monotonic() >= end:
                    return outcome.failed(self.active, "Approval declined or expired")
            self.check()
            self.publish("Executing approved action")
            return approved()
        finally:
            confirm.withdraw(key)

    def _sample(self):
        # Only the independent system sample may overlap a read of the
        # foreground application. Never hand the pool a focus/input action.
        self.check()
        name = "operator_probe"
        ticket = execution.begin(name, {})
        if isinstance(ticket, execution.Duplicate):
            return outcome.unverified(name, "Duplicate sample suppressed")
        reply = outcome.failed(name, "Sample interrupted")
        try:
            with command_scope.bind(self.command):
                self.check()
                reply = self.player.run_tool(name, {})
            return reply
        finally:
            execution.finish(ticket, reply)

    def invoke(self, item):
        name, args = tool_call(item)
        if item["op"] == "document" and "{{result}}" in args["content"]:
            if not self.observation:
                raise ValueError("No prior verified observation")
            args["content"] = args["content"].replace("{{result}}", self.observation)
        if item["op"] in {"move", "folder", "rename", "test"}:
            session.capture("files")
        if not features.enabled("operator_missions"):
            raise RuntimeError("Operator disabled")
        self.active = name
        if (self.flags.get("meter") and not self.guard and self.command and self.command.valid()
                and len(self.pending) > 1 and self.pending[1]["op"] == "metrics"
                and item["op"] in {"windows", "active", "read", "ocr", "table", "map", "inspect", "page"}):
            from core.tasks.hyperdrive import NETWORK
            self._probe = NETWORK.submit(self._sample)
        self.publish("Observing" if item["op"] in READ_ONLY else "Executing")
        self.check()
        if item["op"] == "metrics" and self._probe is not None:
            job, self._probe = self._probe, None
            return job.result(timeout=3)
        # A measured loss of focus invalidates an earlier successful focus receipt.
        ledger_args = args
        if (item["op"] in {"restore","minimize","maximize","focus"} and self.command
                and self.command.valid() and not self.guard):
            # New authenticated objectives can reverse a previous window state within 2.5s.
            ledger_args = dict(args, _window_mission=self.tid)
        if item["op"]=="focus" and self.repairs and self.history and self.history[-1].get("focus_lost"):
            ledger_args = dict(args, _restore_for=self.tid)
        ticket = execution.begin(name, ledger_args)
        if isinstance(ticket, execution.Duplicate):
            return outcome.unverified(name, "Duplicate suppressed. Inspect before retrying.")
        reply = outcome.failed(name, "Execution interrupted")
        try:
            from core.omnivision import engine
            smart = engine.mode=="Smart" and not self.guard and item["op"] in {"open","focus","restore","maximize","notepad"}
            with command_scope.bind(self.command):
                reply = self.player.run_tool(name, args)
                if smart:
                    try:
                        scene = engine.observe()
                        self.last_app = scene.target[0]
                        if scene.issue:
                            self.engine._event(self.tid,"observation","Visual state • "+scene.issue)
                    except Exception:
                        self.check()  # No sharing grant or unavailable tree. Native checks still apply.
            return reply
        finally:
            execution.finish(ticket, reply)

    def recover(self, item, info):
        if self.repairs >= 2 or info.get("status") not in {"failed", "unverified"}:
            return False
        op = item["op"]
        if info.get("category") in {"arguments","missing_app","permission", "invalid_path", "interrupted", "storage", "dialog", "mismatch"}:
            return False
        if info.get("focus_lost") == "true" and self.expected_app:
            if self.repairs or op=="focus":
                return False
            self.seen.discard(("focus",self.expected_app.casefold()))
            self.pending.insert(0, step("focus", self.expected_app))
        elif op=="read" and info.get("category")=="capture" and features.enabled("mission_recovery"):
            self.pending[0]=step("ocr")
        elif op in READ_ONLY and "sharing" not in info.get("reason", "").lower():
            session.wait(.4)
        elif op == "open":
            # A slow launch may already have created a process. Never launch twice.
            session.wait(.6)
            self.pending[0] = step("focus", item["target"])
        elif op == "document" and info.get("conflict") == "true":
            from core.saving import split_location
            if split_location(item["target"])[1]:
                return False  # Do not change a specifically located output
            old = Path(item["target"])
            new = old.stem + " (" + str(self.repairs + 2) + ")" + old.suffix
            for later in self.pending:
                if later["op"] in ("document", "find") and later["target"] == old.name:
                    later["target"] = new
        else:
            return False
        self.repairs += 1
        self.publish("Recovering")
        self.engine._event(self.tid, "recovery", "Next approach: " + self.pending[0]["op"])
        return True

    def run(self, engine, tid, flags):
        self.engine, self.tid, self.flags = engine, tid, flags
        if self.inflight:
            engine._finish(tid, "failed", error="Interrupted during an action. Inspect its outcome before retrying.")
            return
        session._current.operator = self
        try:
            self.loop()
        except Exception as exc:
            if not flags["halt"]:
                self.active = ""
                self.publish("Partial" if self.completed else "Stopped")
                engine._finish(tid, "failed", error=str(exc)[:240])
        finally:
            if not flags["halt"] or engine.get(tid)["status"]!="paused":
                self.observation = ""
            if self._probe is not None:
                self._probe.cancel()
                self._probe = None
            del session._current.operator

    def loop(self):
        while True:
            self.check()
            notes = self.engine.get(self.tid)["notes_in"]
            if len(notes) > self.notes:
                if self._probe is not None:
                    self._probe.cancel()
                    self._probe = None
                note = notes[-1]
                if self.guard or SENSITIVE.search(note):
                    raise ValueError("Start a new authorized mission to change this target")
                self.notes = len(notes)
                self.publish("Replanning")
                if note == "Use another approach":
                    self.pending = compile_plan(self.objective, context="Choose alternative remaining steps. Completed: "
                                                + str([(s["op"],s["target"]) for s in self.completed]))
                else:
                    self.observation = ""
                    self.expected_app = ""
                    self.command = self.redirect_command if getattr(self.redirect_command, "text", "") == note else None
                    self.redirect_command = None
                    self.objective = note
                    self.pending = compile_plan(note)
                self.check()
            elif not self.pending:
                if self.completed:
                    self.active = ""
                    self.publish("Verified")
                    self.check()
                    self.engine._finish(self.tid, "done", result="\n".join(self.receipts)[:20000])
                    return
                self.publish("Planning")
                self.pending = compile_plan(self.objective, bool(self.guard))
                self.publish("Planned")
                self.check()
                continue
            if len(self.history) >= 12:
                raise RuntimeError("Action budget exhausted")
            item = self.pending[0]
            key = (item["op"], item["target"].casefold())
            if key in self.seen and item["op"] not in READ_ONLY:
                raise RuntimeError("Repeated action prevented. Review the checkpoint.")
            if item["op"] not in ("metrics", "document") and not self.guard:
                from core import screenview
                self.last_app = screenview._foreground()[0]
            self.inflight = True
            started = time.monotonic()
            try:
                result = self.invoke(item)
            except Exception as exc:
                if self.flags["halt"]:
                    raise
                from core.saving import failure
                result = failure(self.active or item["op"], item["op"], self.last_app, item["target"], exc)
            self.publish("Verifying")
            info = outcome.fields(result)
            ok = outcome.verified(result)
            if not ok:
                info["category"] = outcome.failure_category(info)
            if self.guard and not self.guard(item["op"]):
                raise PermissionError("Remote permission expired during execution")
            if ok and item["op"] in READ_ONLY:
                self.observation = (result.partition("\n")[2] or info.get("evidence") or info.get("open") or "")[:16000]
                if item["op"] in {"table","read"}:
                    self.observation = outcome.unwrap(self.observation)
            if ok and item["op"] in ("open", "focus", "maximize", "restore"):
                self.last_app = info.get("app", item["target"])
                self.expected_app = item["target"]
            if ok and item["op"] in ("visit", "search", "editor", "find", "minimize"):
                self.expected_app = ""
            evidence = info.get("evidence") or info.get("observed") or info.get("source") or info.get("now")
            evidence = evidence or (result.partition("\n")[0][:240] if ok else info.get("reason") or info.get("question"))
            if ok and item["op"] == "notepad":
                self.last_app = "Notepad"
            if ok and item["op"] in {"portal", "portal_login"} and info.get("browser") == "chrome":
                self.last_app = "Chrome"
            target = info.get("path") or item["target"] or self.last_app or self.active
            row = {"tool": self.active, "action": item["op"], "target": target,
                   "focus_lost": info.get("focus_lost")=="true",
                   "recovery_attempts": self.repairs,
                   "method": info.get("strategy") or info.get("source") or self.active,
                   "app": info.get("app") or self.last_app,
                   "path": info.get("path", ""),
                   "failed_action": "" if ok else info.get("failed_action", item["op"]),
                   "category": "" if ok else info.get("category", info.get("status","unverified")),
                   "retryable": info.get("retryable") == "true",
                   "winerror": info.get("winerror"), "errno": info.get("errno"),
                   "strategy": info.get("strategy", ""),
                   "status": "done" if ok else (info.get("status") if info.get("status") in {"ask","started","failed","blocked","partial"} else "unverified"),
                   "verified": ok, "evidence": evidence or "No verification received",
                   "error": "" if ok else info.get("error") or info.get("reason") or "Postcondition not established",
                   "recovery": "" if ok else info.get("recovery") or "Inspect target and redirect or start again",
                   "ms": round((time.monotonic()-started)*1000)}
            self.history.append(row)
            if self.flags.get("meter"):
                self.flags["meter"]("Checking", [], self.active, row["ms"]/1000)
            if not ok and self._probe is not None:
                self._probe.cancel()
                self._probe = None
            self.engine._event(self.tid, "verified" if ok else "observation", f"{self.active} • {row['evidence']}")
            if ok:
                if item["op"]!="focus":
                    self.visual_target = None
                self.seen.add(key)
                self.completed.append(self.pending.pop(0))
                self.receipts.append(f"{item['op']} {target} · {row['evidence']}")
                if "\n" in result and item["op"] in READ_ONLY and not self.guard:
                    self.player.show_content("Operator • " + item["op"], result.partition("\n")[2][:8000])
            self.active = ""
            self.inflight = not ok and self.flags["halt"] and item["op"] not in READ_ONLY
            self.publish("Checkpoint" if ok else "Checking recovery")
            self.check()
            if not ok and not self.recover(item, info):
                raise RuntimeError(str(row["evidence"]) + ". " + row["recovery"])
