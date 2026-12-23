"""Local syntax repair in one explicitly approved project. No generated commands."""
from pathlib import Path
import os
import tempfile
import uuid
from core import desktop_session as session, outcome, undo


def correction(source):
    """Reproduce the diagnostic in memory and accept only an unambiguous correction."""
    try:
        compile(source, "<project>", "exec")
    except SyntaxError as error:
        if error.msg != "expected ':'" or not error.lineno:
            return
        lines = source.splitlines(keepends=True)
        line = lines[error.lineno-1]
        if "#" in line:
            return
        line_end = line[len(line.rstrip("\r\n")):]
        lines[error.lineno-1] = line.rstrip("\r\n")+":"+line_end
        result = "".join(lines)
        compile(result, "<project>", "exec")
        return result


def replace(path, old, data):
    session.check()
    if path.resolve()!=path or path.is_symlink() or path.read_bytes()!=old:
        raise ValueError("Source changed since inspection")
    with tempfile.NamedTemporaryFile(dir=path.parent,delete=False,suffix=".tmp") as tmp:
        tmp.write(data)
    if path.read_bytes()!=old:
        raise ValueError("Source changed before replacement")
    os.replace(tmp.name,path)
    if path.read_bytes()!=data:
        raise OSError("Source read-back mismatch")
    return "Verified source replacement"


def run(root, entry, tests):
    from actions import dev_agent
    from core.omnivision import engine
    session.capture("files")
    path = root / entry
    if (not root.is_absolute() or path.parent!=root or path.suffix!=".py" or path.name.startswith((".","test"))
            or path.resolve()!=path or not path.is_file() or path.stat().st_size>dev_agent._MAX_FILE_CHARS):
        return outcome.blocked("project_workspace","Specify an ordinary Python file at the approved project root")
    scene = engine.observe(fallback=True)
    screen = scene.text().casefold()
    if path.name.casefold() not in screen or "syntaxerror" not in screen:
        return outcome.blocked("project_workspace","Visible syntax error and named source do not match")
    before = path.read_bytes()
    fixed = correction(before.decode("utf8"))
    if not fixed:
        return outcome.unverified("project_workspace","No supported reproducible error. Inspect source with the coding agent.")
    after = fixed.encode("utf8")
    session.capture("files")
    backups = root / dev_agent._BACKUP_DIR
    if backups.resolve()!=backups:
        raise ValueError("Unsafe checkpoint directory")
    checkpoint = backups / uuid.uuid4().hex
    checkpoint.mkdir(parents=True,exist_ok=False)
    backup = checkpoint / entry
    backup.write_bytes(before)
    if backup.read_bytes()!=before:
        raise OSError("Checkpoint verification failed")
    session.capture("files")
    replace(path,before,after)
    undo.push_undo("Repair "+entry,lambda:replace(path,after,before))
    try:
        result = tests(root,".")
        if outcome.verified(result) and path.read_bytes()==after:
            return outcome.done("project_workspace",verified=True,checkpoint=backup,
                                evidence="Reproduced syntax error, reparsed corrected source and passed unittest discovery",
                                tests=outcome.fields(result)["tests"])
        replace(path,after,before)
        return outcome.failed("project_workspace","Tests did not verify the fix. Original restored.",checkpoint=backup)
    except Exception as exc:
        return outcome.partial("project_workspace",str(exc),checkpoint=backup)
