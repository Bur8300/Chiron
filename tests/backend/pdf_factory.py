"""Small PDF files for the tests of the source processing (WBS-4.3).

The pages use the standard Helvetica font, so no font file is needed. A `/Differences`
encoding maps some byte codes to the glyph names of the Turkish letters that WinAnsi does
not have (ğ, Ğ, ş, Ş, ı, İ). pypdf reads the glyph names, so the text that it extracts has
the real Turkish letters. The texts are written for the tests. They have no copyright.
"""

from io import BytesIO

from pypdf import PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

_TURKISH = {"ğ": 128, "Ğ": 129, "ş": 130, "Ş": 131, "ı": 132, "İ": 133}
_GLYPHS = ["/gbreve", "/Gbreve", "/scedilla", "/Scedilla", "/dotlessi", "/Idotaccent"]


def _encode(line: str) -> bytes:
    out = bytearray()
    for char in line:
        code = _TURKISH.get(char)
        if code is not None:
            out.append(code)
        elif char in "()\\":
            out += b"\\" + char.encode()
        else:
            out += char.encode("cp1252")
    return bytes(out)


def _font(writer: PdfWriter):
    differences = ArrayObject([NumberObject(128), *(NameObject(g) for g in _GLYPHS)])
    encoding = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Encoding"),
            NameObject("/BaseEncoding"): NameObject("/WinAnsiEncoding"),
            NameObject("/Differences"): differences,
        }
    )
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/Encoding"): encoding,
        }
    )
    return writer._add_object(font)


def make_pdf(
    pages: list[str],
    *,
    outline: list[tuple[str, int, int]] | None = None,
    user_password: str | None = None,
    owner_password: str | None = None,
) -> bytes:
    """A PDF with one page for each text. A line end in a text starts a new line.

    - `outline`: entries (title, level, page from 1). Level 1 is a unit, level 2 a section.
    - `user_password`: the file needs this password to open.
    - `owner_password`: only an owner password (copy protection). The file opens normally.
    """
    writer = PdfWriter()
    font = _font(writer)
    for text in pages:
        page = writer.add_blank_page(width=595, height=842)
        page[NameObject("/Resources")] = DictionaryObject(
            {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
        )
        commands = [b"BT /F1 10 Tf 14 TL 40 800 Td"]
        for line in text.split("\n"):
            commands.append(b"(" + _encode(line) + b") Tj T*")
        commands.append(b"ET")
        stream = DecodedStreamObject()
        stream.set_data(b"\n".join(commands))
        page[NameObject("/Contents")] = writer._add_object(stream)
    parents: dict[int, object] = {}
    for title, level, page_number in outline or []:
        parent = parents.get(level - 1)
        parents[level] = writer.add_outline_item(
            title=title, page_number=page_number - 1, parent=parent
        )
    if user_password is not None or owner_password is not None:
        writer.encrypt(
            user_password=user_password or "",
            owner_password=owner_password,
            algorithm="AES-256",
        )
    out = BytesIO()
    writer.write(out)
    return out.getvalue()
