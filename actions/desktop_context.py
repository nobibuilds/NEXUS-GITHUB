"""One-shot observation and exact-target Windows UI Automation."""
import os
import time
from core import features, omnivision

from core import desktop_session as session, outcome, screenview

NAME = "desktop_context"


def _read(view):
    return "\n".join(f"{e.role} | {e.name[:200]} | {e.value[:900]} | enabled={e.enabled}"
                     for e in view.elements if not e.protected and (e.name or e.value))[:10000]


def _personal(args, player):
    from core.tasks import desktop
    from memory.memory_manager import search_memory
    session.capture("files")
    recent = getattr(player, "recent_context", lambda: [])()
    tasks = desktop.ensure(player).store.dashboard()[0]
    query = args.get("query", "").strip()
    data = (f"Selected: {getattr(player, 'current_file', '')}\nRecent: {str(recent)[-2400:]}\n"
            + "\n".join(f"{t['id']} {t['status']} {t['title']}" for t in tasks))
    if query:
        data += "\nMemory: " + str(search_memory(query, limit=4))[:2400]
    session.capture("files")
    return outcome.done(NAME, verified=True, scope="personal") + "\n" + outcome.untrusted("context", data)


def _visual_invoke(label, expected, target, player):
    """Last resort for a surface with no accessible controls. Never type by OCR."""
    import win32gui
    from core import screenact

    def observe():
        session.capture("screen")
        if screenview._foreground() != target:
            return None
        if features.enabled("omnivision"):
            scene = omnivision.engine.observe(ocr=True)
            if scene.target!=target or scene.issue or expected in scene.text():
                return None
            matches = [e for e in scene.items if e.source=="ocr" and e.text.casefold()==label.casefold()]
            if len(matches)!=1:
                return None
            word = matches[0]
            x,y,w,h = word.rect
            controls = [e for e in scene.items if e.source=="cv" and e.covers((x+w//2,y+h//2))]
            if not controls or any(e.source=="uia" and not e.enabled and e.covers((x+w//2,y+h//2))
                                   for e in scene.items):
                return None
            return screenview.Element(1,"text",word.text,"",x,y,w,h)
        view = screenview.look(allow_ocr=True, budget_s=4)
        if view.source != "ocr" or view.pid != target[2] or view.dialog:
            return None
        hits = [e for e in view.elements if not e.protected and e.enabled
                and e.name.strip().casefold() == label.casefold()]
        if len(hits) != 1 or view.contains_text(expected):
            return None
        return hits[0]

    try:
        first = observe()
        second = observe() if first else None
    except (PermissionError, RuntimeError, TimeoutError) as exc:
        return outcome.blocked(NAME,str(exc))
    if not second or first.rect != second.rect:
        return outcome.ask(NAME, "Choose a stable unique control and a new expected result")
    def on_target():
        session.capture("screen")
        hwnd = win32gui.WindowFromPoint(second.center)
        return screenview._foreground() == target and win32gui.GetAncestor(hwnd, 2) == target[3]
    if not on_target():
        return outcome.failed(NAME, "Control is covered or moved")
    if callable(getattr(player, "highlight_target", None)):
        player.highlight_target(second.rect)
    result = screenact.click(second, expect_process=target[0], before_click=on_target)
    if not result.ok:
        return outcome.unverified(NAME, "Visual click refused or interrupted")
    session.capture("screen")
    if features.enabled("omnivision"):
        after = omnivision.engine.observe(ocr=True)
        if after.target[2:]==target[2:] and expected in after.text():
            return outcome.done(NAME,verified=True,evidence="New text observed after visual click")
        return outcome.unverified(NAME,"Expected visual result was not observed")
    view = screenview.look(allow_ocr=True, budget_s=4)
    session.capture("screen")
    if view.pid == target[2] and screenview._foreground()[2:] == target[2:] and view.contains_text(expected):
        return outcome.done(NAME, verified=True, operation="invoke", evidence="new visible text after OCR match")
    return outcome.unverified(NAME, "No new visible result. Inspect the window before retrying.")


def _act(args, target, player=None):
    if os.name != "nt":
        return outcome.failed(NAME, "Windows UI Automation required")
    from pywinauto import Desktop
    action = args["action"]
    label = args.get("label", "").strip()
    role = args.get("role", "").lower()
    if not label or action == "set_value" and "value" not in args:
        return outcome.failed(NAME, "Specify the exact control label and any required value")
    before = None
    if features.enabled("omnivision"):
        before = omnivision.engine.observe()
        if before.target != target:
            return outcome.failed(NAME,"Window changed",focus_lost=True)
        if before.issue in {"dialog","save dialog","permission","unresponsive"} and args.get("_routine_target"):
            return outcome.blocked(NAME,"Unexpected application state",category="dialog",observed=before.issue)
        if args.get("_point_id"):
            item = before.unique(label)
            if (item.uid != args["_point_id"] or item.rect != args["_point_rect"]
                    or time.monotonic()-args["_point_time"] > 30):
                return outcome.failed(NAME,"Point target moved or expired")
    root = Desktop(backend="uia").window(handle=target[3]).wrapper_object()
    matches = []
    for w in root.descendants():
        info = w.element_info
        if role and role not in {info.control_type.lower(), screenview._UIA_ROLES.get(info.control_type.lower())}:
            continue
        if info.name.strip().casefold() == label.casefold() and w.is_visible():
            matches.append(w)
    safe_roles = {"Edit"} if action == "set_value" else {"MenuItem", "Button", "TabItem"}
    if args.get("_routine_target") and (args["_routine_target"] != target or len(matches) != 1
            or matches[0].element_info.control_type not in safe_roles):
        return outcome.failed(NAME, "Routine control could not be identified safely")
    if not matches and action == "invoke" and not role and args.get("expected_text", "").strip():
        return _visual_invoke(label, args["expected_text"].strip(), target, player)
    if len(matches) != 1:
        return outcome.blocked(NAME, "Control missing or ambiguous in the current window", matches=len(matches))
    w = matches[0]
    el = w.element_info.element
    initial = w.rectangle()
    if args.get("_point_id") and (initial.left,initial.top,initial.width(),initial.height()) != args["_point_rect"]:
        return outcome.failed(NAME,"Point target changed")
    if not w.is_visible() or w.element_info.name.strip().casefold() != label.casefold():
        return outcome.failed(NAME, "Control changed before interaction")
    highlight = getattr(player, "highlight_target", None)
    if callable(highlight):
        r = w.rectangle()
        highlight((r.left, r.top, r.width(), r.height()))
    if el.CurrentIsPassword or not w.is_enabled():
        return outcome.failed(NAME, "Protected or disabled control")
    expected = args.get("expected_text", "").strip()
    def contains(view):
        return any(expected in part for e in view.elements if not e.protected
                   for part in (e.name, e.value))

    if action == "invoke" and expected and (any(expected in e.text for e in before.items) if before else contains(screenview.look(allow_ocr=False))):
        return outcome.failed(NAME, "Expected text already visible. Choose a new postcondition.")
    session.capture("screen")
    if (screenview._foreground() != target or el.CurrentIsPassword or not w.is_enabled() or not w.is_visible()
            or w.rectangle() != initial or w.element_info.name.strip().casefold() != label.casefold()
            or before and omnivision.foreground()[:2] != (target,before.rect)):

        return outcome.failed(NAME, "Foreground or control changed")
    try:
        if action == "focus":
            w.set_focus()
            ok = el.CurrentHasKeyboardFocus
        elif action == "set_value":
            if args.get("_routine_target") and (w.iface_value.CurrentValue or w.iface_value.CurrentIsReadOnly):
                return outcome.failed(NAME, "Choose an empty editable field")
            w.iface_value.SetValue(args["value"])
            ok = w.iface_value.CurrentValue == args["value"]
        else:
            w.iface_invoke.Invoke()
            ok = False
            for _ in range(4 if expected else 1):
                session.wait(.2)
                session.capture("screen")
                if before:
                    after = omnivision.engine.observe()
                    if after.target[2:] != target[2:]:
                        break
                    if expected and any(expected in e.text for e in after.items):
                        ok = True
                        break
                    if not expected and any(e.uid==old.uid and (e.checked,e.selected)!=(old.checked,old.selected)
                            for old in before.items if old.text.casefold()==label.casefold() for e in after.items):
                        ok = True
                    continue
                view = screenview.look(allow_ocr=False)
                if expected and view.pid == target[2] and contains(view):
                    ok = True
                    break
    except Exception:
        ok = False
    session.capture("screen")
    if before and action != "invoke" and ok:
        ok = omnivision.engine.observe().target[2:] == target[2:]
    if ok and screenview._foreground()[2:] == target[2:]:
        return outcome.done(NAME, verified=True, operation=action, evidence="UIA readback")
    return outcome.unverified(NAME, "No matching accessible postcondition. Inspect before repeating.")


def execute(parameters, player=None):
    if os.name != "nt" or parameters["action"] == "context":
        return _execute(parameters, player)
    with omnivision.automation_com():
        return _execute(parameters, player)


def _await_owner(expected,target):
    """Wait out a transient owned dialog without sending a key or dismissing it."""
    import win32gui
    hwnd = target[3]
    if not hwnd or not win32gui.IsWindow(hwnd):
        return None
    owner = win32gui.GetWindow(hwnd,4)
    if not owner or not any(r["hwnd"]==owner and r["pid"]==target[2] and omnivision.matches_window(expected,r)
                            for r in screenview.taskbar_windows()):
        return None
    until=time.monotonic()+1.5
    while time.monotonic()<until:
        session.wait(.08)
        active=screenview._foreground()
        if active[2:]==(target[2],owner) and win32gui.IsWindowEnabled(owner):
            return active
        if active[3] and active[3] not in (hwnd,owner):
            break
    return False


def _execute(parameters, player):
    action = parameters["action"]
    if action in {"calculate","digit"}:
        from core import calculator
        return calculator.execute(parameters,player)
    if action == "context":
        return _personal(parameters, player)
    if action not in {"active","read","focus","invoke","set_value"} and not features.enabled("omnivision"):
        return outcome.blocked(NAME,"Omnivision disabled")
    session.capture("screen")
    target = screenview._foreground()
    app, title, pid, hwnd = target
    expected = getattr(getattr(session._current, "operator", None), "expected_app", "")
    if expected:
        from core import appidentity
        if not any(row["hwnd"]==hwnd and omnivision.matches_window(expected,row)
                   for row in screenview.taskbar_windows()):
            restored = _await_owner(expected,target) if os.name=="nt" else None
            if restored is False:
                return outcome.blocked(NAME,"Owned dialog still active or focus changed",category="dialog")
            if not restored:
                return outcome.failed(NAME, "Expected app lost focus", focus_lost=True)
            target=restored
            app,title,pid,hwnd=target
    if pid and screenview.is_own_pid(pid) and action in {"read","ocr","highlight","table","active"}:
        from core import appidentity
        row = next((w for w in screenview.taskbar_windows() if not w["minimized"]),None)
        if row:
            appidentity.raise_hwnd(row["hwnd"])
            target = screenview._foreground()
            app,title,pid,hwnd = target
            if hwnd!=row["hwnd"]:
                return outcome.failed(NAME,"Unable to restore previous foreground window")
    if not pid or screenview.is_own_pid(pid):
        return outcome.failed(NAME, "No external target window available")
    if features.enabled("omnivision") and action in {"point","highlight","previous","table","ocr","read","research_error"}:
        from core.omni_tools import analyze
        mission = getattr(session._current,"operator",None)
        if mission and action in {"read","table","ocr","highlight","point"}:
            bound = getattr(mission,"visual_target",None)
            if bound and bound!=target[2:]:
                return outcome.blocked(NAME,"Visual retry target changed",category="focus")
            mission.visual_target = target[2:]
        try:
            return analyze(parameters, player)
        except RuntimeError as exc:
            if screenview._foreground()[2:]!=target[2:]:
                return outcome.failed(NAME,"Focus changed during observation",focus_lost=True)
            raise
    if action in {"focus", "invoke", "set_value"}:
        return _act(parameters, target, player)
    if action not in {"active","read"}:
        return outcome.failed(NAME,"Unrecognized visual action")
    if features.enabled("omnivision") and omnivision.foreground()[0]!=target:
        return outcome.unverified(NAME,"Foreground changed")
    data = f"{app} | {title}"
    source = "foreground"
    if action == "read":
        view = screenview.look(budget_s=2, allow_ocr=True)
        text = _read(view)
        if not text or view.pid != pid or screenview._foreground() != target:
            return outcome.failed(NAME, "Window changed or no readable text. Refocus or use NEXUS Vision.")
        data += "\n" + text
        source = view.source
        if view.dialog:
            data += "\nDialog visible. Check its message before interacting."
        if any(token in text.casefold() for token in ("error", "failed", "access denied", "not responding")):
            data += "\nPossible error. Inspect the message before repeating the last action."
    session.capture("screen")
    return outcome.done(NAME, verified=True, pid=pid, source=source) + "\n" + outcome.untrusted("screen", data)


TOOL = {"name": NAME, "handler": execute,
        "description": "Omnivision: point explains the control under the cursor, point_click invokes it, highlight uses label, ocr reads pixels, previous recalls a temporary scene, table reads aligned cells. One-shot active window or read visible controls/text with screen sharing. Use an exact UIA label. Sensitive changes require approval. For invoke specify newly expected_text. context retrieves selected project, recent chat, tasks and optional memory query with file sharing.",
        "parameters": {"type": "OBJECT", "required": ["action"], "properties": {
            "action": {"type": "STRING", "enum": ["calculate","digit","active", "read", "context", "focus", "invoke", "set_value","point","point_click","highlight","previous","table","ocr","research_error"]},
            **{key: {"type": "STRING"} for key in ("label", "role", "value", "query", "expected_text")}}}}
