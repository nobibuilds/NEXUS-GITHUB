"""Local, create-only Operator outputs with format-specific read-back."""
import csv
import io
import re
from pathlib import Path

from core import desktop_session, outcome, undo, saving
from actions.file_controller import _undo_create

NAME = "operator_output"


def folder():
    return saving.known_folder("documents") / "NEXUS Operator"


def render(suffix, body):
    buf = io.BytesIO()
    if suffix in (".txt", ".md"):
        return body.encode(), lambda p: p.read_text(encoding="utf-8") == body
    if suffix == ".docx":
        from docx import Document
        doc = Document()
        for line in body.split("\n"):
            doc.add_paragraph(line)
        doc.save(buf)
        verify = lambda p: "\n".join(x.text for x in Document(p).paragraphs) == body
    elif suffix == ".xlsx":
        from openpyxl import Workbook, load_workbook
        book = Workbook()
        rows = list(csv.reader(io.StringIO(body)))
        for i, row in enumerate(rows, 1):
            for j, value in enumerate(row, 1):
                cell = book.active.cell(i, j, value)
                cell.data_type = "s"  # never interpret a supplied formula
        book.save(buf)

        def verify(p):
            got = load_workbook(p, data_only=False)
            try:
                return all(got.active.cell(i, j).data_type != "f" and
                           (got.active.cell(i, j).value or "") == value
                           for i, row in enumerate(rows, 1) for j, value in enumerate(row, 1))
            finally:
                got.close()
    elif suffix == ".pptx":
        from pptx import Presentation
        slides = Presentation()
        parts = body.split("\n---\n")
        for part in parts:
            slide = slides.slides.add_slide(slides.slide_layouts[1])
            title, _, content = part.partition("\n")
            slide.shapes.title.text = title
            slide.placeholders[1].text = content
        slides.save(buf)

        def verify(p):
            deck = Presentation(p)
            return [s.shapes.title.text + ("\n" + s.placeholders[1].text if s.placeholders[1].text else "")
                    for s in deck.slides] == parts
    elif suffix == ".pdf":
        from reportlab.platypus import SimpleDocTemplate, Preformatted
        from reportlab.lib.styles import getSampleStyleSheet
        from pypdf import PdfReader
        style = getSampleStyleSheet()["Code"]
        SimpleDocTemplate(buf).build([Preformatted(body, style, maxLineLength=76)])

        def verify(p):
            text = "".join(page.extract_text() or "" for page in PdfReader(p).pages)
            return "".join(text.split()) == "".join(body.split())
    else:
        raise ValueError("Use txt, md, docx, pdf, xlsx or pptx")
    return buf.getvalue(), verify


def execute(parameters, player=None):
    path = None
    stage = "resolve"
    written = False
    try:
        raw = parameters["name"].strip()
        name, location = saving.split_location(raw)
        if not re.fullmatch(r"[\w -][\w .()-]{0,95}\.(?:txt|md|docx|pdf|xlsx|pptx)", name, re.I) or Path(name).is_reserved():
            raise ValueError("Choose a plain document name")
        body = parameters["content"].replace("\r\n", "\n").strip()
        if not 1 <= len(body) <= 32000:
            raise ValueError("Supply 1 to 32000 characters")
        path = saving.resolve(raw, folder, {".txt", ".md", ".docx", ".pdf", ".xlsx", ".pptx"})
        stage = "render"
        data, verify = render(Path(name).suffix.lower(), body)
        desktop_session.check()
        stage = "mkdir"
        path.parent.mkdir(parents=True, exist_ok=True)
        stage = "create_file"
        saving.create_new(path, data)
        written = True
        stage = "verify_file"
        undo.push_undo("Created " + name, _undo_create(path))
        if path.read_bytes() != data or not verify(path):
            raise saving.SaveError("mismatch", "Content read-back differed. Inspect the saved copy.")
        return outcome.done(NAME, verified=True, path=path, evidence="reopened and compared content")
    except Exception as exc:
        return saving.failure(NAME, stage, "filesystem", path or parameters.get("name"), exc, written)


TOOL = {"name": NAME, "handler": execute,
        "description": "Create a new file in Documents/NEXUS Operator and reopen to verify. txt, md, docx, pdf, xlsx (CSV rows), pptx (slides separated by newline --- newline). Never overwrite.",
        "parameters": {"type": "OBJECT", "required": ["name", "content"],
                       "properties": {k: {"type": "STRING"} for k in ("name", "content")}}}
