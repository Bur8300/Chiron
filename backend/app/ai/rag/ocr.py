"""OCR of the formula pages of a PDF with EVREN `dots-ocr` (WBS-4.3, #188, docs/design/ocr.md).

pypdf breaks the formulas of MEB books into symbol-font junk, for example
`mA mB 180+=+= c__ _ _ii i iW WWX`. The `source_processing` job sends only these pages, and the
pages that pypdf cannot read, to `dots-ocr`. A page without a usable OCR result keeps its pypdf
text, so OCR never fails a job.
"""

import re
import unicodedata

# Section 5.2: a page with at least this share of math symbols (Unicode `Sm`) goes to OCR.
# Measured on 21.12.2026: Tarih 11 has no page over 0.1%, Matematik 11 has 18% of its pages
# at 2% or more (section 3.3).
MATH_SHARE = 0.02

# Section 3.3: the symbol font of a formula gives runs such as `c____`, `%%%%`, `66@@` and
# `jjjj`. Table of contents dots, table lines (`----`, `====`) and numbers do not match.
_SYMBOL_FONT_RUN = re.compile(r"[^\W\d_]_{2,}|[%@`]{2,}|([^\W\d_])\1{3,}")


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
