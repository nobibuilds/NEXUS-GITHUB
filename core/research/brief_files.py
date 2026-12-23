"""Immutable template bytes, private Office objects per export, structural readback."""
from functools import lru_cache
from io import BytesIO
from zipfile import ZipFile


@lru_cache(maxsize=2)
def template(kind):
    buf = BytesIO()
    if kind == "pptx":
        from pptx import Presentation
        from pptx.util import Inches
        office = Presentation()
        office.slide_width = Inches(13.333)
        office.slide_height = Inches(7.5)
    else:
        from docx import Document
        from docx.shared import Inches, Pt, RGBColor
        from docx.oxml.ns import qn
        office = Document()
        sec = office.sections[0]
        sec.left_margin = sec.right_margin = sec.top_margin = sec.bottom_margin = Inches(1)
        for name, size in (("Normal", 12), ("Title", 19), ("Heading 1", 15)):
            style = office.styles[name]
            style.font.name = "Times New Roman"
            style.font.size = Pt(size)
            style.font.color.rgb = RGBColor(0, 0, 0)
            style.paragraph_format.line_spacing = 1.1
            style.paragraph_format.space_after = Pt(6)
            for attr in ("asciiTheme", "hAnsiTheme"):
                style.element.rPr.rFonts.attrib.pop(qn("w:" + attr), None)
            for border in style.element.xpath("./w:pPr/w:pBdr/w:bottom"):
                border.set(qn("w:val"), "nil")
    office.core_properties.author = "NEXUS"
    office.save(buf)
    return buf.getvalue()


def heading(topic):
    return "Recent developments in " + ("AI" if topic.lower() == "ai" else topic)


def reference(f):
    return f"{f.source.publisher}, {f.source.date}"


def slides(topic, findings):
    from pptx import Presentation
    from pptx.util import Inches, Pt
    from pptx.dml.color import RGBColor
    from pptx.enum.text import MSO_ANCHOR
    deck = Presentation(BytesIO(template("pptx")))
    ink, accent, white = "102942", "006963", "FFFFFF"

    def page(color=white):
        s = deck.slides.add_slide(deck.slide_layouts[6])
        fill = s.background.fill
        fill.solid()
        fill.fore_color.rgb = RGBColor.from_string(color)
        return s

    def line(text, y, h, size, color=ink, bold=False, url=None):
        box = slide.shapes.add_textbox(Inches(.92), Inches(y), Inches(11.48), Inches(h))
        frame = box.text_frame
        frame.word_wrap = True
        frame.auto_size = None
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = frame.paragraphs[0]
        run = p.add_run()
        run.text = text
        if url:
            run.hyperlink.address = url
        run.font.name = "Arial"
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = RGBColor.from_string(color)

    slide = page(ink)
    line(heading(topic), 1.25, 3, 46, white, True)
    dates = sorted(a.source.date for a in findings)
    line(f"{len(findings)} reports published {dates[0]} to {dates[-1]}", 4.55, .8, 22, "8DE5D5")
    for f in findings:
        slide = page()
        line(reference(f), .42, .58, 17, accent, True, f.source.url)
        line(f.headline, 1.09, 1.88, 32, ink, True)
        line("“" + f.evidence + "”", 3.05, 1.84, 23)
        line(f.question, 5.25, 1.65, 21, accent)
        slide.notes_slide.notes_text_frame.text = f.notes + "\n" + f.source.url
    slide = page()
    line("Original reports", .25, .9, 34, ink, True)
    for i, f in enumerate(findings):
        title = f.source.title
        if len(title) > 83:
            title = title[:79].rsplit(" ", 1)[0] + "…"
        line(reference(f) + "   " + title, 1.25 + i*6/len(findings), 6/len(findings),
             18 if len(findings) <= 5 else 16, accent, url=f.source.url)
    return deck


def notes(topic, findings):
    from docx import Document
    doc = Document(BytesIO(template("docx")))
    doc.add_heading(heading(topic), 0)
    doc.add_heading("Slide 1. Opening remarks", 1)
    doc.add_paragraph(f"Today we’ll look at {len(findings)} recent reports. For each example, "
                      "consider what the authors actually observed and how we might test it. "
                      "The slides quote the original reports. The commentary offers discussion points.")
    for i, f in enumerate(findings, 2):
        section = doc.add_heading(f"Slide {i}. {f.headline}", 1)
        if i == len(findings)+1:
            # Keep the closing discussion with the final article.
            section.paragraph_format.keep_with_next = True
        excerpt = doc.add_paragraph(f"{f.source.publisher} writes, “{f.evidence}”")
        excerpt.paragraph_format.keep_together = True
        excerpt.paragraph_format.keep_with_next = True
        speech = doc.add_paragraph(f.notes)
        speech.paragraph_format.keep_together = True
        speech.paragraph_format.keep_with_next = True
        p = doc.add_paragraph()
        p.add_run(f.question).italic = True
        p.paragraph_format.keep_with_next = True
        source = doc.add_paragraph(f"{reference(f)}. {f.source.title}\n{f.source.url}")
        source.paragraph_format.keep_together = True
        if i == len(findings)+1:
            source.paragraph_format.keep_with_next = True
    doc.add_heading(f"Slide {len(findings)+2}. Original reports", 1)
    doc.add_paragraph("Return to the linked reports on the last slide. Ask which finding would change "
                      "a decision today and which still needs independent evidence. Compare the dates, "
                      "the evaluation methods and the limitations each publisher describes.")
    return doc


def render(kind, topic, findings):
    buf = BytesIO()
    (slides if kind == "pptx" else notes)(topic, findings).save(buf)
    return buf.getvalue()


def verify(path, data, topic, findings):
    from core.research.brief import quoted
    if path.is_symlink() or path.read_bytes() != data:
        raise ValueError("Artifact changed on disk")
    with ZipFile(BytesIO(data)) as z:
        if z.testzip():
            raise ValueError("Corrupt Office archive")
    if path.suffix == ".pptx":
        from pptx import Presentation
        deck = Presentation(BytesIO(data))
        def links(slide):
            return [r.hyperlink.address for s in slide.shapes for p in s.text_frame.paragraphs
                    for r in p.runs if r.hyperlink.address]
        if (len(deck.slides) != len(findings)+2 or deck.slides[0].shapes[0].text != heading(topic)
                or links(deck.slides[-1]) != [f.source.url for f in findings]):
            raise ValueError("Incomplete deck or source list")
        for i, f in enumerate(findings, 1):
            s = deck.slides[i]
            if (links(s) != [f.source.url] or not quoted(f.source, f.evidence)
                    or [b.text for b in s.shapes] != [reference(f), f.headline, "“"+f.evidence+"”", f.question]
                    or s.notes_slide.notes_text_frame.text != f.notes + "\n" + f.source.url):
                raise ValueError("Slide evidence mismatch")
    else:
        from docx import Document
        doc = Document(BytesIO(data))
        paragraphs = [p.text for p in doc.paragraphs]
        if (sum(p.style.name == "Heading 1" for p in doc.paragraphs) != len(findings)+2
                or paragraphs[0] != heading(topic) or any(f.notes not in paragraphs or f"{f.source.publisher} writes, “{f.evidence}”" not in paragraphs or
                    f"{reference(f)}. {f.source.title}\n{f.source.url}" not in paragraphs
                    for f in findings)):
            raise ValueError("Incomplete speaker notes")
