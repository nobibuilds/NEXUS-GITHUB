"""A bounded public document download through the shared research reader."""
import uuid
from core import desktop_session, outcome, undo
from core.tasks.web import fetch_document
from actions.file_controller import _undo_create
from actions.operator_output import folder

NAME = "operator_download"


def execute(parameters, player=None):
    try:
        url = parameters["url"].strip()
        doc = fetch_document(url, download=True)
        desktop_session.check()
        root = folder()
        if root.is_symlink() or getattr(root, "is_junction", lambda: False)():
            raise ValueError("Invalid destination")
        root.mkdir(parents=True, exist_ok=True)
        dest = root / ("download-" + uuid.uuid4().hex[:12] + doc["suffix"])
        with dest.open("xb") as f:
            f.write(doc["bytes"])
        undo.push_undo("Downloaded " + dest.name, _undo_create(dest))
        try:
            if dest.read_bytes() != doc["bytes"]:
                raise ValueError("Content mismatch")
            if dest.suffix == ".pdf":
                from pypdf import PdfReader
                if not len(PdfReader(dest).pages):
                    raise ValueError("No pages")
            else:
                dest.read_text(encoding="utf-8-sig")
        except Exception:
            return outcome.unverified(NAME, "Saved file failed read-back. Inspect or undo.", path=dest)
        return outcome.done(NAME, verified=True, path=dest, evidence="reopened and compared bytes")
    except Exception as exc:
        return outcome.failed(NAME, "Download unavailable: " + type(exc).__name__)


TOOL = {"name": NAME, "handler": execute,
        "description": "Save a requested public PDF or plain text file in Documents/NEXUS Operator. No sign-in, no overwrite.",
        "parameters": {"type": "OBJECT", "required": ["url"], "properties": {"url": {"type":"STRING"}}}}
