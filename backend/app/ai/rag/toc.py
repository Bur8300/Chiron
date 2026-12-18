"""Table of contents of a PDF with more than 50 pages (rag.md section 4).

1. The PDF outline (bookmarks), if it has at least 2 entries.
2. Otherwise a contents page ("İçindekiler" or "Contents") in the first 20 pages. A printed page
   number can differ from the PDF page index, so the offset is found from the pages where the
   titles are printed.

A problem never stops the processing: the source is ready without a table of contents.
"""

import logging
import re
from collections import Counter
from dataclasses import dataclass

from app.ai.rag.pdf import ParsedPdf

TOC_MIN_PAGES = 50
# Decision of Metin, 14.12.2026: search the contents page in the first 20 pages.
CONTENTS_SEARCH_PAGES = 20
MAX_OFFSET = 30
# A contents page can continue on the next pages.
MAX_CONTENTS_PAGES = 5

_KEYWORDS = ("içindekiler", "contents")
_LINE = re.compile(r"^(?P<title>.*?\S)[\s.…·_-]+(?P<page>\d{1,4})$")
# Dot leaders at the end of a title, also glyphs that pypdf cannot read (U+FFFD, private use).
_LEADER = re.compile(r"[^\w)\]?!]+$")
_NUMBERING = re.compile(r"^(?P<numbers>\d+(?:\.\d+)*)\.?\s+")

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class TocEntry:
    level: int  # 1 = unit, 2 = section, ...
    title: str
    page: int  # PDF page index from 1, not the printed number


def _normalize(text: str) -> str:
    # casefold makes "İ" into "i" + U+0307. Remove the dot, so "ÜNİTE" matches "Ünite".
    return " ".join(text.casefold().replace("̇", "").split())


def _outline(parsed: ParsedPdf) -> list[TocEntry]:
    reader = parsed.reader
    entries: list[TocEntry] = []

    def walk(items: list, level: int) -> None:
        for item in items:
            if isinstance(item, list):
                walk(item, level + 1)
                continue
            page = reader.get_destination_page_number(item)
            if page is not None and page >= 0:
                entries.append(TocEntry(level=level, title=str(item.title).strip(), page=page + 1))

    walk(reader.outline, 1)
    return entries


def _contents_lines(parsed: ParsedPdf) -> list[str]:
    texts = dict(parsed.pages)
    start = next(
        (
            number
            for number, text in parsed.pages
            if number <= CONTENTS_SEARCH_PAGES and any(k in _normalize(text) for k in _KEYWORDS)
        ),
        None,
    )
    if start is None:
        return []
    lines: list[str] = []
    for number in range(start, start + MAX_CONTENTS_PAGES):
        found = [line for line in texts.get(number, "").split("\n") if _LINE.match(line)]
        if not found and number > start:
            break
        lines.extend(found)
    return lines


def _printed_entries(lines: list[str]) -> list[tuple[int, str, int]]:
    entries = []
    for line in lines:
        match = _LINE.match(line)
        title = _LEADER.sub("", match["title"]).strip()
        if not any(char.isalpha() for char in title):
            continue
        numbering = _NUMBERING.match(title)
        level = numbering["numbers"].count(".") + 1 if numbering else 1
        entries.append((level, title, int(match["page"])))
    return entries


def _find_offset(parsed: ParsedPdf, entries: list[tuple[int, str, int]]) -> int:
    """The offset that most titles have: the title is printed on page `printed + offset`."""
    texts = {number: _normalize(text) for number, text in parsed.pages}
    offsets: Counter[int] = Counter()
    for _, title, printed in entries:
        name = _normalize(_NUMBERING.sub("", title))
        for offset in range(MAX_OFFSET + 1):
            if name and name in texts.get(printed + offset, ""):
                offsets[offset] += 1
                break
    return offsets.most_common(1)[0][0] if offsets else 0


def _contents(parsed: ParsedPdf) -> list[TocEntry]:
    printed = _printed_entries(_contents_lines(parsed))
    if not printed:
        return []
    offset = _find_offset(parsed, printed)
    return [
        TocEntry(level=level, title=title, page=page + offset)
        for level, title, page in printed
        if 1 <= page + offset <= parsed.page_count
    ]


def find_toc(parsed: ParsedPdf) -> list[TocEntry]:
    if parsed.page_count <= TOC_MIN_PAGES:
        return []
    try:
        entries = _outline(parsed)
        return entries if len(entries) >= 2 else _contents(parsed)
    except Exception:
        log.exception("The table of contents cannot be read. The source has none.")
        return []


def page_range(entries: list[TocEntry], index: int, last_page: int) -> tuple[int, int]:
    """First and last page of an entry (rag.md section 4, step 5)."""
    entry = entries[index]
    for later in entries[index + 1 :]:
        if later.level <= entry.level:
            return entry.page, max(entry.page, later.page - 1)
    return entry.page, last_page
