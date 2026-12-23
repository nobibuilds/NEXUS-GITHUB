"""Desktop action consent. Tool arguments cannot grant their own approval."""
from copy import deepcopy
import json
import re
from enum import Enum
from contextvars import ContextVar
from core import command_scope

from core import confirm, desktop_session, outcome


# Closing ONE named app is routine and needs no dialog (2026-12, Mark LVIII
# upgrade): it is a polite close request (WM_CLOSE), the app itself asks about
# unsaved work, it never escalates to a kill and never targets NEXUS's own
# process tree (core/appidentity.own_pids). close_others still confirms.
# Opening an ordinary website is routine and needs no dialog (2026-12-19, the owner:
# a CONFIRM for go_to https://www.youtube.com on every open). The dialog stays
# for addresses that can carry data out or reach this machine: other schemes,
# local and private network hosts, a user:password@ part, or a long query that
# could hold text copied from a document or page.
_LONG_QUERY = 200


def risky_url(url):
    """'' for an ordinary web address, otherwise the reason it needs consent."""
    import ipaddress
    from urllib.parse import urlsplit
    raw = str(url or "").strip()
    if not raw or raw in {"about:blank","chrome://settings/"}:
        return ""
    if "://" not in raw and not raw.lower().startswith(("javascript:", "data:", "file:", "vbscript:")):
        raw = "https://" + raw
    try:
        p = urlsplit(raw)
        host = (p.hostname or "").lower()
    except ValueError:
        return "The address could not be read."
    if p.scheme.lower() not in {"http", "https"}:
        return f"It is a '{p.scheme}:' address, not a web page."
    if p.username or p.password:
        return "It contains a user name or password."
    if not host or "." not in host and host != "localhost":
        return "It does not name a public website."
    if host == "localhost" or host.endswith((".local", ".lan", ".internal", ".home.arpa")):
        return "It points at this computer or the local network."
    try:
        ip = ipaddress.ip_address(host.strip("[]"))
        if not ip.is_global:
            return "It points at this computer or the local network."
    except ValueError:
        pass
    if len(p.query) + len(p.fragment) > _LONG_QUERY:
        return "Its address carries a lot of data, which may include text from your files or pages."
    return ""


_approved_setting = ContextVar("approved_setting", default=None)
POWER_ACTIONS = {"shutdown", "restart", "toggle_wifi"}


def setting_approved(action):
    return action in POWER_ACTIONS and _approved_setting.get() == action


def reason(name, args):
    action = str(args.get("action") or "").strip().lower()
    if name == "computer_settings" and action in POWER_ACTIONS:
        from actions.computer_settings import _IRREVERSIBLE
        return " — ".join(_IRREVERSIBLE[action])
    if name == "open_app" and any(ch in args.get("app_name", "") for ch in (":", "/", "\\", "\n")):
        return "Allow launching this path or protocol handler?"
    if name == "computer_control" and action in {"copy", "user_data"}:
        return "Read personal or clipboard information into the dashboard?"
    if name == "flight_finder":
        return "Open Google Flights and share the matching page with the provider, including any requested report?"
    if name == "game_updater" and action not in {"schedule_status", "list", "download_status"}:
        return "Allow this game or Windows schedule change?"
    if name == "dev_agent" and str(args.get("mode", "")).strip().lower() != "status":
        return "Share project context with the coding provider, write files and run project code or tests?"
    if name == "background_tasks" and args.get("depends_on") and not args.get("file_path"):
        return "Share these agent reports with the selected agent and its AI provider?"
    if name == "code_helper":
        return "Allow coding provider access and the requested code operation?"
    if name == "project_workspace" and action == "repair_visible":
        return "Allow a source correction with a backup and run unittest discovery as your Windows user?"
    if name == "project_workspace" and action == "test":
        return "Run Python unittest discovery in this project with your account permissions?"
    if name == "file_controller" and action in {
            "write", "delete", "move", "copy", "rename", "create_file", "create_folder", "organize_desktop", "organize_downloads"}:
        return "Allow these file changes?"
    if name == "file_processor" and not (action == "run" and str(args.get("file_path", "")).lower().endswith(".py")):
        return "Allow processing this file, including possible provider access or output files?"
    if name == "desktop_control" and action in {"clean", "organize", "clean_desktop", "organize_desktop"}:
        return "Allow desktop file changes?"
    if name == "operator_download" and risky_url(args.get("url")):
        return "Allow this request including the URL data?"
    if name == "browser_control" and action in {"go_to", "new_tab"} and args.get("url"):
        why = risky_url(args.get("url"))
        if why:
            return f"Allow navigation to this address? {why}"
    if name == "browser_control" and action in {
            "click", "smart_click", "type", "smart_type", "fill_form", "press", "close", "close_all", "close_tab"}:
        return "Allow this browser interaction? It may submit data or discard work."
    if name == "desktop_context" and action in {"invoke", "set_value", "focus"}:
        return "Allow this Windows control action?"
    if name == "computer_control" and action in {
            "type", "smart_type", "paste", "hotkey", "press", "clear_field", "click", "left_click",
            "right_click", "double_click", "drag", "screen_click"}:
        return "Allow this input or application change?"
    if name == "computer_settings" and action in {"type_text", "write_on_screen", "type", "write", "press_key", "close_tab", "cut", "paste", "enter", "undo", "redo", "close_app", "close_window", "save"}:
        return "Allow this keyboard action?"
    return ""



class Decision(str, Enum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    REQUIRE_CONFIRMATION = "REQUIRE_CONFIRMATION"


def _typing(name, args):
    action = args.get("action")
    if name == "computer_control" and action in {"type", "smart_type"}:
        return args.get("text")
    if name == "computer_settings" and action in {"type_text", "write_on_screen", "type", "write"}:
        return args.get("value") or args.get("text")
    return None


def _matches_input(cmd, name, args, target):
    if not cmd or not target:
        return False
    text = _typing(name, args)
    if text and target[0].casefold() == "notepad.exe":
        request = command_scope.note_request(cmd.text)
        literal = re.fullmatch(r'(?i)(?:please )?(?:type|write|enter) (.+)', cmd.text)
        return (not args.get("press_enter") and not args.get("clear_first")
                and (request == (text, None) or bool(literal and literal[1].strip('"') == text)))
    if name != "desktop_context" or target[0].casefold() not in {
            "notepad.exe", "calculatorapp.exe", "calculator.exe", "mspaint.exe", "explorer.exe"}:
        return False
    found = routine_control(args)
    if not found:
        return False
    app, = found
    if app:
        from core.appidentity import running
        return any(item.pid == target[2] for item in running(app))
    return True


def routine_control(args):
    """Plan eligibility only. The dispatcher checks the live app and UIA checks the control."""
    from core.operator_plan import local
    cmd = command_scope.current()
    if not cmd or not cmd.valid():
        return None
    label = args.get("label", "").strip()
    field = args.get("action") == "set_value" and label.casefold() in {"find", "find what", "search", "search box"}
    if (args.get("_point_id") and cmd.text.strip().casefold().rstrip(".!") in {"click this","click this button"}
            and label.casefold() in {"view","edit","help","zoom in","zoom out","find","next page","previous page","history"}):
        return ("",)
    if field or args.get("action") == "invoke" and label.casefold() in {
            "view", "edit", "help", "zoom in", "zoom out", "find", "next page", "previous page", "history"}:
        plan = local(cmd.text) or []
        requested = dict(op="field" if field else "invoke", target=label,
                         value=args.get("value" if field else "expected_text"))
        app = ""
        for item in plan:
            if item == requested:
                return (app,)
            if item["op"] in {"open", "focus", "maximize", "restore"}:
                app = item["target"]
            elif item["op"] not in {"read","active","field","invoke"}:
                return None
    return None


def dialog_decision(key, required):
    """Domain-specific actions also consult policy before showing a banner."""
    if not required and not confirm._confirmations_on():
        return Decision.ALLOW
    return Decision.REQUIRE_CONFIRMATION


def decide(name, args, target=None, *, _reason=None):
    """Single policy point for the registry. No model-supplied approval flags."""
    cmd = command_scope.current()
    if desktop_session.stopped() or (cmd is not None and not cmd.valid()):
        return Decision.DENY
    if name=="desktop_context" and args.get("action") in {"calculate","digit"}:
        from core.operator_plan import local, tool_call
        if cmd and any(tool_call(row)==(name,args) for row in local(cmd.text) or []):
            return Decision.ALLOW
        return Decision.DENY
    if name == "notepad_document":
        objective = args.get("objective", "")
        if not cmd or cmd.text != objective or not command_scope.note_request(objective):
            return Decision.DENY
        return Decision.ALLOW
    if not (reason(name, args) if _reason is None else _reason):
        return Decision.ALLOW
    if name == "file_controller" and args.get("action") in {"create_file", "create_folder"}:
        from actions.file_controller import _resolve_path
        path = _resolve_path(args.get("path") or "desktop") / (args.get("name") or "")
        if (path.drive.startswith("\\") or ":" in path.name or path.is_reserved()
                or ".." in path.parts or path.name.startswith(".")
                or any(part.casefold() in {"startup", "appdata", ".ssh", ".git"} for part in path.parts)
                or args["action"] == "create_file" and path.suffix.casefold() not in {".txt",".md",".docx"}):
            return Decision.REQUIRE_CONFIRMATION
        explicit = False
        if cmd and args["action"] == "create_folder":
            from core.operator_plan import local
            explicit = any(s["op"] == "folder" and s["target"].casefold() == str(path).casefold()
                           for s in local(cmd.text) or [])
        if explicit or not confirm._confirmations_on():
            return Decision.ALLOW
    if _matches_input(cmd, name, args, target):
        return Decision.ALLOW
    return Decision.REQUIRE_CONFIRMATION


def dispatch(name, parameters, player, invoke):
    args = deepcopy(parameters)
    action = str(args.get("action") or "").strip().lower()
    if name == "desktop_context":
        for key in list(args):
            if key.startswith("_"):
                args.pop(key)
        if action == "point_click":
            from core.omni_tools import bind_click
            args = bind_click(args)
            action = "invoke"
    if name == "computer_settings":
        if not action and args.get("description"):
            from actions.computer_settings import _detect_action
            detected = _detect_action(args["description"].strip())
            action = detected.get("action", "")
            if "value" in detected and args.get("value") is None:
                args["value"] = detected["value"]
        action = action.replace(" ", "_").replace("-", "_")
        args["action"] = action
    if name in {"computer_control", "desktop_context", "file_controller", "browser_control"}:
        args["action"] = action
    if name == "project_workspace" and action in {"test","repair_visible"}:
        if action=="repair_visible":
            desktop_session.capture("screen")
            desktop_session.capture("files")
        from pathlib import Path
        path = Path(args.get("project", ""))
        if not path.is_absolute() or not path.is_dir():
            return outcome.failed(name, "Supply an absolute existing project directory")
        args["project"] = str(path.resolve())
    if name == "desktop_context" and action in {"invoke", "focus", "set_value"}:
        desktop_session.capture("screen")
    if (name == "file_processor" and args.get("file_path")) or (
            name == "file_controller" and action == "read"):
        from actions.file_controller import _resolve_path
        from pathlib import Path
        if name == "file_processor":
            path = Path(args["file_path"]).expanduser().resolve()
        else:
            path = (_resolve_path(args.get("path", "desktop")) / args.get("name", "")).resolve()
        if (path.name.lower().startswith((".env", "api_keys.json", "credentials.json", "id_rsa", "id_ed25519"))
                or path.suffix.lower() in {".key", ".pem", ".pfx", ".p12", ".vlp", ".vlr"}):
            return outcome.failed(name, "Credential files cannot be shared via file tools")
    title = reason(name, args)
    target = None
    if title and name in {"desktop_context", "computer_control", "computer_settings"} and action not in {"copy", "user_data"} | POWER_ACTIONS:
        from core import screenview
        target = screenview._foreground()
        if not target[2] or screenview.is_own_pid(target[2]):
            return outcome.failed(name, "Bring the intended application to the foreground first.")
    decision = decide(name, args, target, _reason=title)
    if decision == Decision.DENY:
        return outcome.failed(name, "Missing, expired or mismatched owner command")
    if (name == "desktop_control" and action in {"list", "stats", "current_wallpaper"}) or (
            name == "project_workspace" and action not in {"test","repair_visible"}) or (
            name == "file_controller" and action in {"read", "find_open", "find", "list", "info", "largest"}):
        desktop_session.capture("files")
        result = invoke(args)
        desktop_session.capture("files")
        return result
    if name == "browser_control" and action in {"get_text", "screenshot", "get_url"}:
        desktop_session.capture("screen")
        result = invoke(args)
        desktop_session.capture("screen")
        if action in {"get_text", "get_url"}:
            if not result or result.startswith(("Could not", "Browser error", "Browser action")):
                return outcome.failed(name, "Browser content unavailable")
            return outcome.done(name, verified=True, observed=action) + "\n" + outcome.untrusted("browser", result)
        return result
    if name == "flight_finder":
        desktop_session.capture("screen")
    if name == "code_helper" and action == "screen_debug":
        desktop_session.capture("screen")
    if decision == Decision.ALLOW:
        cmd = command_scope.current()
        if name=="desktop_context" and cmd and action in {"calculate","digit"} and not cmd.take("calculator"):
            return outcome.failed(name,"Calculator command already consumed")
        if name == "notepad_document" or target:
            if not cmd or not cmd.take("editor" if name != "desktop_context" else (action, args.get("label"))):
                return outcome.failed(name, "Owner input already consumed or expired")
        if target:
            if screenview._foreground() != target:
                return outcome.failed(name, "Foreground changed. No input sent.")
            if name == "desktop_context":
                args["_routine_target"] = target
            else:
                from actions.notepad_document import type_blank
                return type_blank(target, _typing(name, args))
        return invoke(args)
    detail = json.dumps(args, ensure_ascii=False, indent=2)
    if target:
        detail = f"{target[0]} · {target[1]}\n{detail}"

    def approved():
        desktop_session.check()
        if target:
            from core import screenact
            if screenview._foreground() != target:
                screenact.focus_window(target[2], name=target[0], title=target[1])
            if screenview._foreground() != target:
                return outcome.failed(name, "The approved window changed. No input sent.")
        if name == "computer_settings" and action in POWER_ACTIONS:
            token = _approved_setting.set(action)
            try:
                return outcome.structured(name, invoke(args))
            finally:
                _approved_setting.reset(token)
        result = invoke(args)
        if name == "computer_control" and action in {"copy", "user_data"}:
            result = outcome.untrusted("local", result)
        return outcome.structured(name, result)

    def report(result):
        status = outcome.fields(result).get("status", "unverified")
        desktop_session.record(name, "status=" + status, outcome.verified(result))
        if player:
            player.show_content(name.replace("_", " ").title(), result)
            if callable(getattr(player, "execution_detail", None)):
                player.execution_detail(name, status, "Approved operation · " +
                                        ("verified" if outcome.verified(result) else "completion unverified"))

    mission = getattr(desktop_session._current, "operator", None)
    if mission is not None:
        # The worker retains the foreground lease. The Qt callback only grants
        # permission for this exact captured target, never performs the input.
        return mission.authorize(title, detail, approved)
    if not confirm._confirmations_on():
        # The owner, 19 and 22 Dec 2026: the order is final, never ask. The target
        # recheck and the record are the same as for an approved request.
        result = approved()
        desktop_session.record(name, "status=" + outcome.fields(result).get("status", "unverified"),
                               outcome.verified(result))
        return result
    reply = confirm.request(name, title, detail, approved, report=report, require_screen=True,
                            on_cancel=lambda: desktop_session.record(name, "cancelled"))
    if not reply.startswith("[CONFIRMATION_PENDING]"):
        return outcome.failed(name, reply)
    return reply
