"""Open a project's entry file in VS Code and return the source for explanation."""
import ast
import re
import sys
import tempfile
import time
import os
from pathlib import Path
from core.paths import require_python
import shutil
import subprocess

from core import desktop_session, outcome


NAME = "project_workspace"


def _tests(root, start):
    directory = (root / start).resolve()
    if not directory.is_relative_to(root) or not directory.is_dir():
        return outcome.failed(NAME, "Select a test directory inside the project")
    command = [require_python(), "-m", "unittest", "discover", "-s", str(directory)]
    with tempfile.TemporaryFile() as log:
        process = subprocess.Popen(command, cwd=root, stdin=subprocess.DEVNULL, stdout=log,
                                   stderr=subprocess.STDOUT, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            deadline = time.monotonic() + 90
            while process.poll() is None:
                if time.monotonic() >= deadline:
                    return outcome.unverified(NAME, "Test timeout. Check for partial effects.")
                desktop_session.wait(.1)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        log.seek(max(0, log.tell() - 6000))
        output = log.read().decode("utf-8", "replace").replace("\r\n", "\n")
    count = re.search(r"Ran ([1-9][0-9]*) tests? in ", output)
    header = (outcome.done(NAME, verified=True, tests=count[1], exit_code=0)
              if process.returncode == 0 and count and re.search(r"(?m)^OK(?: |$)", output)
              else outcome.failed(NAME, "Tests failed or no tests confirmed", exit_code=process.returncode))
    return header + "\n" + outcome.untrusted("test-log", output)


def _architecture(root):
    rows = []
    for base, folders, files in os.walk(root):
        desktop_session.check()
        folders[:] = sorted(d for d in folders if not d.startswith(".") and d not in
                            {"venv", "__pycache__", "node_modules", "build", "dist"}
                            and (Path(base) / d).resolve().parent == Path(base))
        sources = sorted(f for f in files if Path(f).suffix.lower() in
                         {".py", ".js", ".ts", ".rs", ".go", ".java", ".cpp", ".cs", ".jsx", ".tsx"})
        rows.append(f"{Path(base).relative_to(root)} ({len(sources)}): " + ", ".join(sources[:16]))
        if len(rows) >= 80:
            break
    return outcome.done(NAME, verified=True, sampled_dirs=len(rows)) + "\n" + outcome.untrusted(
        "project-map", "\n".join(rows)[:8000])


def project_workspace(parameters, player=None):
    action = parameters.get("action", "open")
    selected = getattr(player, "current_file", None)
    default = selected if isinstance(selected, (str, Path)) and selected and Path(selected).is_dir() else Path(__file__).resolve().parents[1]
    root = Path(parameters.get("project") or default).expanduser().resolve()
    project = parameters.get("project", "")
    if project and not root.is_dir() and Path(project).name == project:
        candidates = [base / project for base in (Path.cwd().parent, Path.home() / "Projects",
                      Path.home() / "Documents", Path.home() / "source" / "repos")]
        matches = {p.resolve() for p in candidates if p.is_dir()}
        if len(matches) != 1:
            return outcome.failed("project_workspace", "provide the project folder path to identify it uniquely")
        root = matches.pop()
    if not root.is_dir():
        return outcome.failed(NAME, "Missing project directory")
    if action == "repair_visible":
        from core.visual_repair import run
        return run(root,parameters.get("entry","main.py"),_tests)
    if action == "architecture":
        return _architecture(root)
    if action == "test":
        if not project or not Path(project).is_absolute():
            return outcome.failed(NAME, "Specify the exact project folder for test approval")
        return _tests(root, parameters.get("entry") or ".")
    requested = parameters.get("entry") or "main.py"
    path = (root / requested).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        return outcome.failed("project_workspace", "entry file missing or outside the project")
    if path.suffix.lower() not in {".py", ".js", ".ts", ".tsx", ".jsx", ".cs", ".cpp", ".rs", ".go", ".java"}:
        return outcome.failed("project_workspace", "choose a source code file")
    with path.open(encoding="utf-8-sig") as stream:
        source = stream.read(16001)
    diagnostics = ""
    if path.suffix.lower() == ".py" and len(source) <= 16000:
        try:
            tree = ast.parse(source)
            names = [n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
            diagnostics = "Python syntax parsed. Top-level definitions: " + ", ".join(names[:50])
        except SyntaxError as exc:
            diagnostics = f"Syntax error on line {exc.lineno}: {exc.msg}"
    excerpt = outcome.untrusted("project source", f"{path}\n{diagnostics}\n{source[:16000]}")
    if action == "inspect":
        return outcome.done(NAME, verified=True, truncated=len(source)>16000) + "\n" + excerpt
    if player:
        player.write_log(f"SYS: Read {path.name}. Locating Visual Studio Code.")
    desktop_session.check()
    if os.name == "nt":
        candidates = [Path(base) / suffix for base, suffix in (
            (os.environ.get("LOCALAPPDATA"), "Programs/Microsoft VS Code/Code.exe"),
            (os.environ.get("ProgramFiles"), "Microsoft VS Code/Code.exe")) if base]
        editor = next((str(item) for item in candidates if item.is_file()), None)
    else:
        editor = shutil.which("code")
    visible = False
    if editor:
        desktop_session.check()
        subprocess.Popen([editor, "--reuse-window", str(root), str(path)])
        if os.name == "nt":
            from core import appidentity
            for _ in range(8):
                desktop_session.check()
                visible = any(path.name.casefold() in title.casefold() and root.name.casefold() in title.casefold()
                              for match in appidentity.running("Code") if match.name.lower() in {"code", "code.exe"}
                              for title in match.titles)
                if visible:
                    break
                desktop_session.wait(.25)
    msg = "Editor launch requested; visible file unconfirmed." if editor else "VS Code unavailable."
    if visible:
        msg = "VS Code window title shows the requested project and filename."
    header = outcome.done(NAME, verified=True, evidence=msg) if visible else outcome.unverified(NAME, msg)
    return header + "\n" + excerpt


TOOL = {"name": "project_workspace", "description": "Open in VS Code, inspect source and Python diagnostics, map architecture, or run approved unittest discovery (entry is test directory). repair_visible checks an explicitly approved visible Python syntax error in a named project, checkpoints, repairs a missing colon and runs tests. Defaults to selected folder or NEXUS and main.py.",
        "parameters": {"type": "OBJECT", "properties": {"action": {"type":"STRING", "enum":["open","inspect","architecture","test","repair_visible"]}, "project": {"type": "STRING"}, "entry": {"type": "STRING"}}},
        "handler": project_workspace}
