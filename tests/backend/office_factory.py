"""Small DOCX and PPTX files for the tests (FR-14, rag.md sections 3.2 and 3.3)."""

import zipfile
from io import BytesIO

from docx import Document
from pptx import Presentation
from pptx.util import Inches


def make_docx(blocks: list[tuple[str, str | list[list[str]]]], title: str = "") -> bytes:
    """`blocks` in order: ("h1"/"h2", text) a heading, ("p", text) a paragraph,
    ("table", rows) a table, ("outline", text) a paragraph with outline level 1."""
    document = Document()
    document.core_properties.title = title
    for kind, value in blocks:
        if kind in ("h1", "h2"):
            document.add_heading(value, level=int(kind[1]))
        elif kind == "table":
            table = document.add_table(rows=len(value), cols=len(value[0]))
            for r, row in enumerate(value):
                for c, cell in enumerate(row):
                    table.cell(r, c).text = cell
        elif kind == "outline":
            paragraph = document.add_paragraph(value)
            properties = paragraph._p.get_or_add_pPr()
            outline = properties.makeelement(
                "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}outlineLvl",
                {"{http://schemas.openxmlformats.org/wordprocessingml/2006/main}val": "0"},
            )
            properties.append(outline)
        else:
            document.add_paragraph(value)
    out = BytesIO()
    document.save(out)
    return out.getvalue()


def make_pptx(slides: list[dict]) -> bytes:
    """Each slide: {"title": str, "boxes": [(top_inches, left_inches, text)], "table": rows,
    "group": [(top_inches, left_inches, text)] in one group shape}.
    The boxes are added in the given order, so a test can add them out of reading order."""
    presentation = Presentation()
    for spec in slides:
        slide = presentation.slides.add_slide(presentation.slide_layouts[5])  # Title only
        if spec.get("title"):
            slide.shapes.title.text = spec["title"]
        for top, left, text in spec.get("boxes", []):
            box = slide.shapes.add_textbox(Inches(left), Inches(top), Inches(3), Inches(1))
            box.text_frame.text = text
        if group := spec.get("group"):
            shapes = slide.shapes.add_group_shape()
            for top, left, text in group:
                box = shapes.shapes.add_textbox(Inches(left), Inches(top), Inches(3), Inches(1))
                box.text_frame.text = text
        if rows := spec.get("table"):
            shape = slide.shapes.add_table(
                len(rows), len(rows[0]), Inches(1), Inches(5), Inches(6), Inches(1)
            )
            for r, row in enumerate(rows):
                for c, cell in enumerate(row):
                    shape.table.cell(r, c).text = cell
    out = BytesIO()
    presentation.save(out)
    return out.getvalue()


def make_zip(names: list[str]) -> bytes:
    """A ZIP file with these empty members, for example a ZIP that is not a DOCX."""
    out = BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name in names:
            archive.writestr(name, "")
    return out.getvalue()


def with_main_type(data: bytes, old: bytes, new: bytes) -> bytes:
    """The same file with another main content type, for example a macro-enabled .docm."""
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            part = source.read(info.filename)
            if info.filename == "[Content_Types].xml":
                part = part.replace(old, new)
            target.writestr(info, part)
    return out.getvalue()


def without_style_name(data: bytes) -> bytes:
    """The same DOCX, and its first paragraph has a style without a name."""
    document = Document(BytesIO(data))
    style = document.styles.add_style("Ozel", 1)
    style.element.remove(style.element.name)
    document.paragraphs[0].style = style
    out = BytesIO()
    document.save(out)
    return out.getvalue()


def with_padding(data: bytes, unpacked_bytes: int) -> bytes:
    """The same file with one more member of zero bytes: small packed, large unpacked."""
    out = BytesIO()
    with zipfile.ZipFile(BytesIO(data)) as source, zipfile.ZipFile(out, "w") as target:
        for info in source.infolist():
            target.writestr(info, source.read(info.filename))
        target.writestr("word/media/padding.bin", bytes(unpacked_bytes), zipfile.ZIP_DEFLATED)
    return out.getvalue()


def unpacked_size(data: bytes) -> int:
    with zipfile.ZipFile(BytesIO(data)) as archive:
        return sum(info.file_size for info in archive.infolist())
