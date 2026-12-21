"""OCR of the formula pages of a PDF with EVREN `dots-ocr` (WBS-4.3, #188, docs/design/ocr.md).

pypdf breaks the formulas of MEB books into symbol-font junk, for example
`mA mB 180+=+= c__ _ _ii i iW WWX`. The `source_processing` job sends only these pages, and the
pages that pypdf cannot read, to `dots-ocr`. A page without a usable OCR result keeps its pypdf
text, so OCR never fails a job.
"""

import html
import re
import unicodedata

from pylatexenc.latex2text import LatexNodes2Text

# Section 5.2: a page with at least this share of math symbols (Unicode `Sm`) goes to OCR.
# Measured on 21.12.2026: Tarih 11 has no page over 0.1%, Matematik 11 has 18% of its pages
# at 2% or more (section 3.3).
MATH_SHARE = 0.02

# Section 3.3: the symbol font of a formula gives runs such as `c____`, `%%%%`, `66@@` and
# `jjjj`. Table of contents dots, table lines (`----`, `====`) and numbers do not match.
_SYMBOL_FONT_RUN = re.compile(r"[^\W\d_]_{2,}|[%@`]{2,}|([^\W\d_])\1{3,}")


# Section 5.5: the `dots-ocr` answer has LaTeX between `$`, HTML tables and Markdown marks.
_TABLE = re.compile(r"<table\b.*?</table>", re.S | re.I)
_ROW = re.compile(r"<tr\b.*?</tr>", re.S | re.I)
_CELL = re.compile(r"<t[dh]\b[^>]*>(.*?)</t[dh]>", re.S | re.I)
# Only the tags of a `dots-ocr` answer: a bare `<` or `>` in a formula or a sentence stays.
_TAG = re.compile(
    r"</?(?:table|thead|tbody|tfoot|tr|td|th|caption|p|div|span|b|i|u|em|strong|sup|sub)\b[^<>]*>",
    re.I,
)
_LINE_BREAK = re.compile(r"<br\s*/?>", re.I)
_DISPLAY_MATH = re.compile(r"\$\$(.+?)\$\$", re.S)
_INLINE_MATH = re.compile(r"\$([^$\n]+?)\$")
# A `$...$` without one of these is not math, for example `cirolar ($), ... ($)`.
_MATH_SIGN = re.compile(r"[\\^_{}=<>]")
_HEADING = re.compile(r"^#{1,6}[ \t]+", re.M)
_LIST_ITEM = re.compile(r"^[ \t]*[*-][ \t]+", re.M)
_BOLD = re.compile(r"\*\*(.+?)\*\*")
# pylatexenc gives `90^∘` for `90^{\circ}` and drops the hat of `\widehat{A}`.
_DEGREE = re.compile(r"\^\s*\{?\s*\\circ\s*\}?")
_HAT = re.compile(r"\\(?:wide)?hat\s*\{\s*([^{}\s])\s*\}")
# pylatexenc writes `m ·a` and `x^2`: put the space back and use small digits.
_OPERATOR = re.compile(r"\s*([=<>·×÷≤≥≠±⊥∥→])\s*")
_POWER = re.compile(r"\^([0-9]+)")
_INDEX = re.compile(r"_([0-9]+)")
_SUPERSCRIPT = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")
_SUBSCRIPT = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_LATEX = LatexNodes2Text()


def _math(latex: str) -> str:
    """One formula as readable text. A formula that pylatexenc cannot read keeps its LaTeX."""
    prepared = _HAT.sub(lambda m: m.group(1) + "\u0302", _DEGREE.sub("°", latex))
    try:
        text = _LATEX.latex_to_text(prepared)
    except Exception:  # pylatexenc has no common error class; keep the text of the formula.
        return latex.strip()
    text = _OPERATOR.sub(r" \1 ", text)
    text = _POWER.sub(lambda m: m.group(1).translate(_SUPERSCRIPT), text)
    text = _INDEX.sub(lambda m: m.group(1).translate(_SUBSCRIPT), text)
    return unicodedata.normalize("NFC", text.strip())


def _inline(match: re.Match[str]) -> str:
    content = match.group(1)
    return _math(content) if _MATH_SIGN.search(content) else match.group(0)


def _table(match: re.Match[str]) -> str:
    rows = []
    for row in _ROW.findall(match.group(0)):
        cells = [_TAG.sub("", cell).strip() for cell in _CELL.findall(row)]
        rows.append(" | ".join(cells))
    return "\n".join(rows)


def to_plain_text(text: str) -> str:
    """The `dots-ocr` text as plain text for a passage (section 5.5): LaTeX as readable text,
    HTML tables as one line for each row, no Markdown marks. It does not clean the text."""
    text = _TABLE.sub(_table, text)
    text = html.unescape(_TAG.sub("", _LINE_BREAK.sub("\n", text)))
    text = _DISPLAY_MATH.sub(lambda m: _math(m.group(1)), text)
    text = _INLINE_MATH.sub(_inline, text)
    text = _HEADING.sub("", text)
    text = _LIST_ITEM.sub("", text)
    return _BOLD.sub(r"\1", text)


def _math_share(text: str) -> float:
    chars = [char for char in text if not char.isspace()]
    if not chars:
        return 0.0
    return sum(unicodedata.category(char) == "Sm" for char in chars) / len(chars)


def select_pages(pages: list[tuple[int, str]], skipped: list[int]) -> list[int]:
    """The page numbers (from 1, ascending) that go to OCR (section 5.2).

    `pages` is the cleaned pypdf text of each read page, `skipped` the pages that pypdf could
    not read. A page with no text or with only a glyph name (`/i.loclTRK`) does not go.
    """
    selected = set(skipped)
    for number, text in pages:
        if _math_share(text) >= MATH_SHARE or _SYMBOL_FONT_RUN.search(text):
            selected.add(number)
    return sorted(selected)


def merge_pages(pages: list[tuple[int, str]], ocr_text: dict[int, str]) -> list[tuple[int, str]]:
    """The pypdf pages with the OCR text where it exists, and the skipped pages that OCR read,
    in the order of the pages (section 5.1)."""
    merged = dict(pages)
    merged.update(ocr_text)
    return sorted(merged.items())
