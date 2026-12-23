"""Constrained objective compiler. The planner never receives desktop or file contents."""
import re
from pathlib import Path

from core import gemini
from core.permissions import risky_url

# A plan names capabilities. Model responses cannot choose a Python callable or a shell.
OPS = {
    "calculate": ("desktop_context","calculate","label"),
    "digit": ("desktop_context","digit","label"),
    "portal_login": ("browser_control","login",""),
    "portal": ("browser_control","go_to",""),
    "settings": ("browser_control","go_to",""),
    "notepad": ("notepad_document", "", ""),
    "open": ("open_app", "", "app_name"),
    "focus": ("window_control", "focus", "app"),
    "maximize": ("window_control", "maximize", "app"),
    "minimize": ("window_control", "minimize", "app"),
    "restore": ("window_control", "restore", "app"),
    "windows": ("window_control", "list", ""),
    "active": ("desktop_context", "active", ""),
    "read": ("desktop_context", "read", ""),
    "invoke": ("desktop_context", "invoke", "label"),
    "field": ("desktop_context", "set_value", "label"),
    "visit": ("browser_control", "go_to", "url"),
    "search": ("browser_control", "search", "query"),
    "download": ("operator_download", "", "url"),
    "page": ("browser_control", "get_text", ""),
    "folder": ("file_controller", "create_folder", "path"),
    "rename": ("file_controller", "rename", "path"),
    "move": ("file_controller", "move", "path"),
    "editor": ("project_workspace", "open", "project"),
    "find": ("file_controller", "find_open", "name"),
    "map": ("project_workspace", "architecture", "project"),
    "repair": ("project_workspace","repair_visible","project"),
    "inspect": ("project_workspace", "inspect", "project"),
    "test": ("project_workspace", "test", "project"),
    "document": ("operator_output", "", "name"),
    "point": ("desktop_context", "point", ""),
    "point_click": ("desktop_context", "point_click", ""),
    "highlight": ("desktop_context","highlight","label"),
    "ocr": ("desktop_context","ocr",""),
    "table": ("desktop_context","table",""),
    "research_error": ("desktop_context","research_error",""),
    "previous": ("desktop_context","previous",""),
    "metrics": ("operator_probe", "", ""),
}
NO_TARGET = {k for k, (_, _, arg) in OPS.items() if not arg}
REMOTE_APPS = {"notepad", "calculator", "paint", "photos", "clock", "settings", "spotify"}
SAFE_REPLAY = {"open", "focus", "maximize", "minimize", "restore", "metrics", "windows", "active"}
SENSITIVE = re.compile(r"(?i)\b(password|passcode|otp|secret|token|pin|api.key|credit.card|cvv|private.key)\b")


def step(op, target="", value=""):
    return {"op": op, "target": target, "value": value}


def local(text):
    from core.command_scope import note_request
    from core.arithmetic import parse
    from core.site_shortcuts import portal_request
    if portal_request(text):
        from core.site_shortcuts import wants_login
        return [step("portal_login" if wants_login(text) else "portal")]
    if re.fullmatch(r"(?i)(?:navigate to|go to|visit|open) about:blank(?: without (?:an? )?(?:unnecessary )?confirmation)?[.]?",text.strip()):
        return [step("visit","about:blank")]
    if parse(text):
        return [step("calculate",text.strip())]
    if re.fullmatch(r"(?i)(?:please )?(?:open|show|go to|navigate to) (?:the )?(?:google )?chrome(?:'s)? settings(?: page)?[.!]?",text.strip()):
        return [step("settings")]
    if m := re.fullmatch(r"(?i)(?:please )?(?:highlight|show me|locate) (?:the )?(?:(?:windows )?calculator(?:'s)? )?(?:number |digit )?([0-9])(?: button| key)?(?: (?:on|in) (?:the )?(?:windows )?calculator)?(?: without clicking(?: it)?)?[.!]?",text.strip()):
        return [step("digit",m[1])]
    if note_request(text):
        return [step("notepad", value=text.strip())]
    intent = text.strip().rstrip("?.!").casefold()
    if m := re.fullmatch(r"(?i)(?:fix|repair) (?:the )?visible error in ([\w-]+\.py) under (.+?) and run tests",text.strip()):
        return [step("repair",m[2],m[1])]
    if intent in {"research this error","research this error and find a solution"}:
        return [step("research_error")]
    if intent in {"what is this","explain this","what does this button do","explain this line of code","point and ask"}:
        return [step("point")]
    if intent in {"click this","click this button"}:
        return [step("point_click")]
    if intent in {"the previous error","previous observation","that window"}:
        return [step("previous")]
    if intent in {"create notes from my screen","create notes from what is on my screen"}:
        return [step("read"),step("document","Screen notes.txt","{{result}}")]
    if re.fullmatch(r"(?:extract|export) (?:a |the |this )?(?:visible )?(?:test )?table (?:to excel|and create a (?:verified )?excel spreadsheet)",intent):
        return [step("table"),step("document","Visible table.xlsx","{{result}}")]
    if intent in {"read visible table","read table","ocr","scan visible text"}:
        return [step("table" if "table" in intent else "ocr")]
    if m := re.fullmatch(r"(?i)(?:highlight|where (?:do|should) i click) (.+?)[?.!]?", text.strip()):
        return [step("highlight",m[1])]
    if m := re.fullmatch(r"(?i)(?:export|extract) (?:the |this )?(?:visible )?table (?:as|to) (.+\.xlsx)", text.strip()):
        return [step("table"),step("document",m[1],"{{result}}")]
    rows = []
    previous = ""
    if group := re.fullmatch(r"(?i)open ([^,;]+), ([^,;]+) and ([^,;]+),? then minimize ([^,;.]+)\.?",text.strip()):
        return [step("open",app.strip()) for app in group.groups()[:3]]+[step("minimize",group[4])]
    # Treat everything after a document delimiter as data, including action-like prose.
    doc = re.search(r"(?i)\b(?:create|write|save)\s+[^;\n]+?\.(?:docx|txt|md|xlsx|pptx|pdf)(?:\s+(?:in|on)\s+(?:my |the )?(?:desktop|documents|downloads))?\s*(?::|with text |containing )", text)
    body = text[doc.end():] if doc else ""
    if doc:
        text = text[:doc.end()] + "BODY"
    for part in re.split(r"\s*(?:;|\n|,?\s+(?:and\s+)?then\s+|\s+and\s+(?=(?:open|launch|maximize|minimize|restore|focus|list|check|read|show|visit)\b))\s*", text, flags=re.I):
        s = part.strip().rstrip(".")
        if re.fullmatch(r"(?:show |check |get )?(?:system (?:status|usage)|metrics|cpu(?: and ram)?|memory usage)", s, re.I):
            item = step("metrics")
        elif re.fullmatch(r"(?:list|show) (?:open )?(?:windows|apps)", s, re.I):
            item = step("windows")
        elif s.lower() in ("active window", "current app", "read screen", "read the screen", "read page"):
            item = step("page" if "page" in s.lower() else "read" if "read" in s.lower() else "active")
        elif m := re.fullmatch(r"(?:create|write|save)\s+(.+\.(?:docx|txt|md|xlsx|pptx|pdf)(?:\s+(?:in|on)\s+(?:my |the )?(?:desktop|documents|downloads))?)\s*(?::|with text |containing )\s*(.+)", part.strip(), re.I):
            item = step("document", m[1], body.strip() if doc else m[2])
        elif m := re.fullmatch(r"(?:create |make )?folder (.+)", s, re.I):
            item = step("folder", m[1])
        elif m := re.fullmatch(r"(rename|move) (.+?) to (.+)", s, re.I):
            item = step(m[1].lower(), m[2], m[3])
        elif m := re.fullmatch(r'(?:type|enter|write)\s+(.+?)\s+(?:into|in)\s+(.+?)(?:\s+field)?', s, re.I):
            item = step("field", m[2], m[1].strip('"'))
        elif m := re.fullmatch(r"(?:click|invoke) (.+?) (?:expect|expecting) (.+)", s, re.I):
            item = step("invoke", *m.groups())
        elif m := re.fullmatch(r"(open|launch|start|visit|download|editor|focus|maximize|minimize|restore|search(?: for)?|find|map|inspect|test) (.+)", s, re.I):
            op, target = m[1].lower(), m[2].strip()
            if target.lower() in ("it", "that window"):
                target = previous
            if op in ("launch", "start", "open"):
                op = "visit" if target=="about:blank" or target.startswith(("https://", "http://")) else "open"
            if op.startswith("search"):
                op = "search"
            item = step(op, target)
        else:
            return None
        if item["op"] in SAFE_REPLAY and item["target"]:
            previous = item["target"]
        rows.append(item)
    return rows


def validate(rows, objective, remote=False):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 8:
        raise ValueError("Use one to eight supported steps. Try 'open Notepad then maximize it'.")
    plan = []
    for raw in rows:
        if not isinstance(raw, dict) or set(raw) - {"op", "target", "value"}:
            raise ValueError("Invalid step fields")
        op, target, value = [raw.get(k, "") for k in ("op", "target", "value")]
        if not all(isinstance(x, str) for x in (op, target, value)) or op not in OPS:
            raise ValueError("Unsupported operation")
        target = target.strip()
        if bool(target) != (op not in NO_TARGET) or len(target) > 300 or any(c in target for c in "\n\r\x00"):
            raise ValueError("Missing or invalid target for " + op)
        if bool(value) != (op in ("notepad", "document", "invoke", "field", "rename", "move","repair")) or len(value) > 32000:
            raise ValueError("Specify content or the expected result for " + op)
        if op in {"portal", "portal_login"} and rows != local(objective):
            raise ValueError("Use an explicit LMS navigation command")
        if op in {"calculate","digit","settings","point_click","table","point","ocr","previous","highlight","repair","research_error"} and step(op,target,value) not in (local(objective) or []):
            raise ValueError("Use an explicit visual command")
        if op == "notepad":
            from core.command_scope import note_request
            if value != objective.strip() or not note_request(value):
                raise ValueError("Use the literal Notepad command")
        if target and target.casefold() not in objective.casefold() and not (
                op=="document" and target in {"Screen notes.txt","Visible table.xlsx"} and value=="{{result}}" and local(objective)==rows):
            raise ValueError("Use a target named explicitly in the objective")
        if remote and not (op == "metrics" or op in SAFE_REPLAY and target.casefold() in REMOTE_APPS):
            raise ValueError("Phone Operator supports metrics and named routine apps only")
        if op in SAFE_REPLAY and target and (not re.fullmatch(r"[\w .()+-]{1,70}", target)
                or re.search(r"(?i)\b(cmd|powershell|pwsh|terminal|regedit|python|wscript|nexus|jarvis)\b", target)):
            raise ValueError("Choose a normal installed app name")
        if op in ("visit", "download") and not (op=="visit" and target=="about:blank") and (risky_url(target) or not target.startswith(("https://", "http://"))):
            raise ValueError("Use a public HTTP(S) address without credentials")
        if op in ("folder", "move", "rename", "editor", "map", "inspect", "test","repair") and not Path(target).is_absolute():
            raise ValueError("Specify the absolute authorized project folder")
        if op in ("move", "rename") and (value not in objective or (op == "move" and not Path(value).is_absolute())):
            raise ValueError("Specify the exact destination")
        if op == "field" and value not in objective:
            raise ValueError("Specify the exact field value")
        plan.append(step(op, target, value))
    return plan


def compile_plan(objective, remote=False, context=""):
    if SENSITIVE.search(objective):
        raise ValueError("Keep credentials and protected fields out of missions")
    rows = local(objective) if not context else None
    if rows is None and not remote:
        result = gemini.as_json(
            "Return JSON {steps:[{op,target,value}]}. Cover the entire objective or return empty steps. "
            "Use only these actions and their target fields: " + str({k:v[2] for k,v in OPS.items()}) +
            ". Use literal targets from the request. No target means empty string. value is empty except "
            "document (compose requested content), invoke (new visible text required), field (literal text), rename (new filename), move (absolute destination). "
            "Never infer credentials, approvals, shell commands or a different destination. "
            "map/inspect/test take absolute project directories. Do not repeat completed work. "
            "Execution state: " + context + "\nOwner objective: " + objective,
            tier=gemini.SMART, timeout_ms=15000)
        rows = result.get("steps") if isinstance(result, dict) else None
    return validate(rows, objective, remote)


def tool_call(item):
    name, action, key = OPS[item["op"]]
    args = {"action": action} if action else {}
    if item["op"] in {"portal", "portal_login"}:
        from core.site_shortcuts import portal_url
        args.update(browser="chrome", site="LMS", url=portal_url())
    if item["op"]=="settings":
        args.update(browser="chrome",url="chrome://settings/")
    if key:
        args[key] = item["target"]
    if item["value"]:
        args[{"repair":"entry","notepad":"objective", "document": "content", "invoke": "expected_text", "field": "value", "rename": "new_name", "move": "destination"}[item["op"]]] = item["value"]
    return name, args
