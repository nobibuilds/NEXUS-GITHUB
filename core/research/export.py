"""core/research/export.py — a Markdown report as DOCX, PDF or PowerPoint.

    to_docx(markdown, path) -> Path      needs python-docx (in requirements)
    to_pdf(markdown, path)  -> Path      needs reportlab (optional; skipped when absent)
    export_all(md_path, formats) -> {"docx": path | error, "pdf": path | error}

Supports the Markdown the research runner writes: headings, paragraphs, bullet
and numbered lists, block quotes, rules, **bold**, *italic*, `code` and links.
Every file is read back after writing (DOCX reopened, PDF parsed when pypdf is
present) — a report that cannot be opened is reported as an error, not as a
download.
"""
from __future__ import annotations

import re
from pathlib import Path

_INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


def _blocks(md: str):
    """(kind, level, text) for each block of the Markdown."""
    para: list[str] = []

    def flush():
        if para:
            yield ("p", 0, " ".join(x.strip() for x in para))
            para.clear()

    for raw in str(md or "").replace("\r\n", "\n").split("\n"):
        line = raw.rstrip()
        m = re.match(r"^(#{1,4})\s+(.*)$", line)
        if m:
            yield from flush()
            yield ("h", len(m.group(1)), m.group(2).strip())
        elif re.match(r"^\s*([-*_])\1{2,}\s*$", line):
            yield from flush()
            yield ("hr", 0, "")
        elif re.match(r"^\s*[-*+]\s+", line):
            yield from flush()
            yield ("ul", 0, re.sub(r"^\s*[-*+]\s+", "", line))
        elif re.match(r"^\s*\d{1,3}[.)]\s+", line):
            yield from flush()
            yield ("ol", 0, re.sub(r"^\s*\d{1,3}[.)]\s+", "", line))
        elif line.startswith(">"):
            yield from flush()
            yield ("quote", 0, line.lstrip("> ").strip())
        elif not line.strip():
            yield from flush()
        else:
            para.append(line)
    yield from flush()


def _runs(text: str):
    """(text, bold, italic, code) pieces of one line."""
    for part in _INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            yield (part[2:-2], True, False, False)
        elif part.startswith("`") and part.endswith("`"):
            yield (part[1:-1], False, False, True)
        elif part.startswith("[") and "](" in part:
            label, url = part[1:-1].split("](", 1)
            yield (f"{label} ({url})", False, False, False)
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            yield (part[1:-1], False, True, False)
        else:
            yield (part, False, False, False)


def to_docx(markdown: str, path) -> Path:
    from docx import Document
    from docx.shared import Pt

    path = Path(path)
    doc = Document()
    for kind, level, text in _blocks(markdown):
        if kind == "h":
            doc.add_heading(text.strip("#* "), level=min(level, 4) if level > 1 else 0)
            continue
        if kind == "hr":
            doc.add_paragraph("―" * 30)
            continue
        style = {"ul": "List Bullet", "ol": "List Number", "quote": "Intense Quote"}.get(kind)
        try:
            para = doc.add_paragraph(style=style) if style else doc.add_paragraph()
        except KeyError:
            para = doc.add_paragraph()
        for piece, bold, italic, code in _runs(text):
            run = para.add_run(piece)
            run.bold, run.italic = bold, italic
            if code:
                run.font.name = "Consolas"
                run.font.size = Pt(9)
    path.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(path))
    recovered = Document(str(path))
    if [p.text for p in recovered.paragraphs] != [p.text for p in doc.paragraphs]:
        raise OSError("Word export content mismatch")
    return path


def _xml(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def to_pdf(markdown: str, path) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.lib.units import cm
    from reportlab.platypus import HRFlowable, ListFlowable, ListItem, Paragraph, SimpleDocTemplate, Spacer

    path = Path(path)
    styles = getSampleStyleSheet()
    story = []

    def rich(text):
        out = []
        for piece, bold, italic, code in _runs(text):
            p = _xml(piece)
            if code:
                p = f'<font face="Courier">{p}</font>'
            if bold:
                p = f"<b>{p}</b>"
            if italic:
                p = f"<i>{p}</i>"
            out.append(p)
        return "".join(out)

    pending: list = []
    pending_kind = None

    def close_list():
        nonlocal pending, pending_kind
        if pending:
            story.append(ListFlowable(pending, bulletType="bullet" if pending_kind == "ul" else "1"))
        pending, pending_kind = [], None

    for kind, level, text in _blocks(markdown):
        if kind in ("ul", "ol"):
            if pending_kind not in (None, kind):
                close_list()
            pending_kind = kind
            pending.append(ListItem(Paragraph(rich(text), styles["BodyText"])))
            continue
        close_list()
        if kind == "h":
            story.append(Paragraph(rich(text), styles[f"Heading{min(max(level, 1), 4)}"]))
        elif kind == "hr":
            story.append(HRFlowable(width="100%"))
        elif kind == "quote":
            story.append(Paragraph(f"<i>{rich(text)}</i>", styles["BodyText"]))
        else:
            story.append(Paragraph(rich(text), styles["BodyText"]))
        story.append(Spacer(1, 4))
    close_list()
    path.parent.mkdir(parents=True, exist_ok=True)
    SimpleDocTemplate(str(path), pagesize=A4, leftMargin=2 * cm, rightMargin=2 * cm,
                      topMargin=2 * cm, bottomMargin=2 * cm, title=path.stem).build(story)
    data = path.read_bytes()
    if not data.startswith(b"%PDF-") or len(data) < 500:
        raise OSError("PDF read-back failed")
    try:
        from pypdf import PdfReader
        if len(PdfReader(str(path)).pages) < 1:
            raise OSError("PDF has no pages")
    except ImportError:
        pass
    return path


def to_pptx(markdown, path):
    """Paginate verified report text without re-generating claims or source URLs."""
    from io import BytesIO
    from textwrap import wrap
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from core.saving import create_new
    path = Path(path)
    deck = Presentation()
    deck.slide_width,deck.slide_height = Inches(13.33),Inches(7.5)
    expected = []

    def page(title, lines):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        fill = slide.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string("091A28")
        fields = []
        for y,height,size,color,text in (
                (.43,.42,14,"54E2CD",f"NEXUS    /    RESEARCH                                      {len(deck.slides):02d}"),
                (1.05,1.1,26,"F3F9FF",title),
                (2.35,4.75,19,"D5E7F4","\n".join(lines))):
            frame = slide.shapes.add_textbox(Inches(.75),Inches(y),Inches(11.85),Inches(height)).text_frame
            frame.word_wrap = True
            frame.text = text
            for p in frame.paragraphs:
                p.font.size=Pt(size)
                p.font.color.rgb=RGBColor.from_string(color)
                p.space_after=Pt(4)
            fields.append(text)
        expected.append(fields)

    title, lines = "Findings", []
    for kind,_,value in _blocks(markdown):
        if kind=="hr":
            continue
        if kind=="h":
            if lines:
                page(title,lines)
            title,lines = value[:76], []
            if len(value)<=76:
                continue
            value=value[76:]
        for line in wrap(value,64,break_on_hyphens=False):
            if len(lines)==9:
                page(title,lines)
                lines=[]
            lines.append(line)
    if lines:
        page(title,lines)
    if not expected or len(expected)>160:
        raise ValueError("Empty or oversized research deck")
    buf=BytesIO()
    deck.save(buf)
    data=buf.getvalue()
    def verify(source):
        reopened=Presentation(source)
        if [[s.text for s in slide.shapes] for slide in reopened.slides]!=expected:
            raise OSError("Presentation content read-back mismatch")
    verify(BytesIO(data))
    if not path.exists() or path.read_bytes()!=data:
        create_new(path,data)
    verify(str(path))
    return path


def export_all(md_path, formats=("docx", "pdf")) -> dict:
    """Export a saved Markdown report beside itself. Never raises."""
    md_path = Path(md_path)
    try:
        text = md_path.read_text(encoding="utf-8")
    except OSError as e:
        return {f: f"error: {e}" for f in formats}
    def render(fmt):
        try:
            fn = {"docx": to_docx, "pdf": to_pdf,"pptx":to_pptx}[fmt]
            return str(fn(text, md_path.with_suffix("." + fmt)))
        except ImportError as e:
            return f"unavailable: {e.name or e} is not installed"
        except Exception as e:
            return f"error: {type(e).__name__}: {e}"

    from core.features import enabled
    formats = list(dict.fromkeys(formats))
    if len(formats) > 1 and enabled("hyperdrive"):
        from core.tasks.hyperdrive import OFFICE
        return dict(zip(formats, OFFICE.map(render, formats)))
    return {fmt: render(fmt) for fmt in formats}
