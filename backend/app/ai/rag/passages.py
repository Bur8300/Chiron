"""Text cleaning, paragraphs and passages (rag.md sections 3.1 and 5, sources.md section 3).

The values come from measurements on MEB books (sources.md section 9):
- Tokens are counted as characters / 2.7, not with a tokenizer (decision of Metin, 14.12.2026).
- A passage has at most 512 tokens. A passage under 20 tokens is short (`is_short`).
- A passage without a letter is not stored (change to rag.md section 5, step 5).
"""

import re
import statistics
import unicodedata
from dataclasses import dataclass

CHARS_PER_TOKEN = 2.7
MAX_TOKENS = 512
SHORT_TOKENS = 20
# A page with fewer characters is not readable text (covers, full-page images).
MIN_PAGE_CHARS = 50
# A line that ends a sentence and is shorter than this part of the median line ends a paragraph.
SHORT_LINE_RATIO = 0.8

_SENTENCE_END = (".", "!", "?", "…", ":")
_SPLIT_WORD = re.compile(r"([a-zçğıöşü])-\n([a-zçğıöşü])")
# Control characters except the line end. PostgreSQL does not accept NUL in a text.
_CONTROL = re.compile(r"[\x00-\x09\x0b-\x1f\x7f]")
_SPACES = re.compile(r"[ \t]+")
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?…])\s+")


@dataclass(frozen=True)
class PassageDraft:
    """A passage and its location: the page of a PDF, the slide of a PPTX or the heading of a
    DOCX (contract `Location`)."""

    text: str
    page: int | None
    is_short: bool
    slide: int | None = None
    heading: str | None = None


def count_tokens(text: str) -> float:
    return len(text) / CHARS_PER_TOKEN


def clean_text(raw: str) -> str:
    text = unicodedata.normalize("NFC", raw).replace("İ̇", "İ").replace("­", "")
    text = _SPLIT_WORD.sub(r"\1\2", text)
    # A tab is a space here. Replace it before the control characters are removed.
    text = _CONTROL.sub("", text.replace("\t", " "))
    lines = (_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return "\n".join(lines).strip()


def split_paragraphs(page_text: str) -> list[str]:
    """Split the text of one page into paragraphs (rag.md section 5, step 1)."""
    lines = page_text.split("\n")
    lengths = [len(line) for line in lines if line]
    if not lengths:
        return []
    short = SHORT_LINE_RATIO * statistics.median(lengths)
    paragraphs: list[str] = []
    current: list[str] = []
    for line in lines:
        if line:
            current.append(line)
        if current and (not line or (line.endswith(_SENTENCE_END) and len(line) < short)):
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    return paragraphs


def _pieces(text: str, pattern: str | re.Pattern[str]) -> list[str]:
    """Join the parts of `text` (split at `pattern`) into pieces of at most MAX_TOKENS."""
    parts = re.split(pattern, text)
    pieces: list[str] = []
    for part in parts:
        if count_tokens(part) > MAX_TOKENS:
            # A sentence longer than the limit: split it at spaces.
            if pattern is _SENTENCE_SPLIT:
                pieces.extend(_pieces(part, " "))
            else:  # One word longer than the limit: cut it.
                size = int(MAX_TOKENS * CHARS_PER_TOKEN)
                pieces.extend(part[i : i + size] for i in range(0, len(part), size))
        elif pieces and count_tokens(f"{pieces[-1]} {part}") <= MAX_TOKENS:
            pieces[-1] = f"{pieces[-1]} {part}"
        else:
            pieces.append(part)
    return pieces


def make_passages(
    sections: list[tuple[int | str, str]], location: str = "page"
) -> list[PassageDraft]:
    """Passages of the cleaned sections, in the order of the file. A section is a page of a PDF,
    a slide of a PPTX or the text under one heading of a DOCX (`location` names which). A passage
    never crosses a section (rag.md section 5, step 3)."""
    passages = []
    for key, text in sections:
        where = {"page": None, location: key}
        for paragraph in split_paragraphs(text):
            for piece in _pieces(paragraph, _SENTENCE_SPLIT):
                if any(char.isalpha() for char in piece):
                    short = count_tokens(piece) < SHORT_TOKENS
                    passages.append(PassageDraft(text=piece, is_short=short, **where))
    return passages
