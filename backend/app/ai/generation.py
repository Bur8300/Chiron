"""The passages of the selected sources for a summary or quiz prompt (summary-quiz.md 2).

WBS-5.3 (summary) and WBS-5.4 (quiz) use this module:

    passages = await load_passages(session, source_ids)
    prompt = passages_block(passages)  # "[P1] (kaynak.pdf, s. 3)\n..." inside <source_passages>

The model cites a passage with its short index `[P1]`. `PromptPassage.index` maps it back to
`passages.id`, so the job can reject a citation of an unknown passage (section 2, step 5).
"""

import re
import uuid
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime

import litellm
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.rag.embedding import embed_texts
from app.ai.rag.retrieval import HNSW_EF_SEARCH, QUERY_INSTRUCTION
from app.db.models import Passage, Source, SourceTocEntry
from app.db.session import session_factory

# Section 2, step 4 (proposal of WBS-5.1): the passage text of one prompt, in tokens.
PASSAGE_TOKEN_BUDGET = 12_000
# Section 2, step 3: a source with fewer normal passages keeps its short passages.
MIN_NORMAL_PASSAGES = 3
# Section 3.3: passages for each selected topic. On 86 pages of a real MEB book, 54 of the 72
# passages in the top 12 of 6 topics were from the pages of the topic. The model leaves out the
# others. More than 12, because a topic of 10 pages has about 30 passages.
TOPIC_PASSAGES = 20


@dataclass(frozen=True)
class PromptPassage:
    index: int  # The `[P#]` number in the prompt, from 1.
    id: uuid.UUID
    source_id: uuid.UUID
    file_name: str
    page: int | None
    slide: int | None
    heading: str | None  # The nearest heading above a DOCX passage (rag.md 3.2).
    # The group of the passage: the level 1 table of contents entry of a PDF (rag.md 7.2), or
    # the heading of a DOCX (summary-quiz.md 2, step 3). None for other sources.
    unit: str | None
    text: str

    @property
    def location(self) -> str:
        """For the prompt and the PDF, for example "Kimya notları.pdf, s. 3"."""
        if self.page is not None:
            return f"{self.file_name}, s. {self.page}"
        if self.slide is not None:
            return f"{self.file_name}, slayt {self.slide}"
        if self.heading:
            return f"{self.file_name}, “{self.heading}”"
        return self.file_name


def count_tokens(text: str) -> int:
    """The same count as the gateway when the provider gives no usage."""
    return litellm.token_counter(text=text) if text else 0


async def load_passages(
    session: AsyncSession,
    source_ids: list[uuid.UUID],
    *,
    budget: int = PASSAGE_TOKEN_BUDGET,
    ranked: list[list[uuid.UUID]] | None = None,
) -> list[PromptPassage]:
    """The passages of the sources in file order, cut to `budget` tokens of whole passages.

    With `ranked` (`rank_by_topics`), only the best passages of each topic (section 3.3).
    """
    sources = list(
        await session.scalars(
            select(Source).where(Source.id.in_(source_ids)).order_by(Source.created_at, Source.id)
        )
    )
    rows = await session.scalars(
        select(Passage)
        .where(Passage.source_id.in_(source_ids))
        .order_by(Passage.source_id, Passage.position)
    )
    by_source: dict[uuid.UUID, list[Passage]] = defaultdict(list)
    for row in rows:
        by_source[row.source_id].append(row)
    toc = await session.scalars(
        select(SourceTocEntry)
        .where(SourceTocEntry.source_id.in_(source_ids))
        .order_by(SourceTocEntry.source_id, SourceTocEntry.position)
    )
    units: dict[uuid.UUID, list[SourceTocEntry]] = defaultdict(list)
    for entry in toc:
        if entry.level == 1:
            units[entry.source_id].append(entry)

    # A group is one unit of a source, or the whole source. Each item: (passage, tokens, unit).
    groups: list[list[tuple[Passage, int, str | None]]] = []
    group_source: list[Source] = []
    for source in sources:
        passages = _without_short(by_source[source.id])
        if source.format == "docx":
            source_groups = _group_by_heading(passages)
        else:
            source_groups = _group_by_unit(passages, units[source.id])
        for group in source_groups:
            groups.append([(p, count_tokens(p.text), unit) for p, unit in group])
            group_source.append(source)

    if ranked is None:
        chosen = _fit(groups, [source.id for source in group_source], budget)
    else:
        chosen = _best(groups, ranked, budget)
    result = []
    for group, source in zip(chosen, group_source, strict=True):
        for passage, _, unit in group:
            result.append(
                PromptPassage(
                    index=len(result) + 1,
                    id=passage.id,
                    source_id=source.id,
                    file_name=source.file_name,
                    page=passage.page,
                    slide=passage.slide,
                    heading=passage.heading,
                    unit=unit,
                    text=passage.text,
                )
            )
    return result


async def rank_by_topics(
    source_ids: list[uuid.UUID], topics: list[str], deadline: datetime
) -> list[list[uuid.UUID]]:
    """For each topic name, the passages of the sources by vector distance, nearest first.

    The search text is only the name of the topic. With the name of the unit before it, fewer
    passages were from the pages of the topic (39 of 72 instead of 54).
    """
    # No database connection is open during the request to EVREN.
    vectors = await embed_texts([QUERY_INSTRUCTION + topic for topic in topics], deadline)
    ranked = []
    async with session_factory()() as session:
        # The same settings as the retrieval of a question (rag.md section 7.1).
        await session.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
        await session.execute(text(f"SET LOCAL hnsw.ef_search = {HNSW_EF_SEARCH}"))
        for vector in vectors:
            ids = await session.scalars(
                select(Passage.id)
                .where(Passage.source_id.in_(source_ids), Passage.embedding.is_not(None))
                .order_by(Passage.embedding.cosine_distance(vector))
                # More than necessary, because `_best` leaves out the short passages.
                .limit(3 * TOPIC_PASSAGES)
            )
            ranked.append(list(ids))
    return ranked


def passages_block(passages: list[PromptPassage]) -> str:
    """The data block of the prompt (section 2, step 2). A new unit gets a title line.

    The text of the source cannot close the block or look like a marker (rag.md sections 8.4
    and 9, NFR-07): the delimiter characters are escaped, and "[3]", "[P2]" and "[P1, P2]" in
    the source become "(P2)" and "(P1, P2)". "[3]" and "[0, 1]" stay. The stored passages do
    not change.
    """
    lines = ["<source_passages>"]
    unit = None
    for passage in passages:
        if passage.unit and passage.unit != unit:
            lines.append(f"## {escape_data(passage.unit)}")
        unit = passage.unit
        lines.append(
            f"[P{passage.index}] ({escape_data(passage.location)})\n{escape_data(passage.text)}"
        )
    lines.append("</source_passages>")
    return "\n".join(lines)


# A bracket with P and a number in the text of a source, for example "[P2]" or "[P1, P2]". It
# looks like a marker of the summary. "[3]" and an interval like "[0, 1]" are content: the
# summary markers always have P (rag.md section 8.4 is about the question prompt and "[3]").
_BRACKET_NUMBERS = re.compile(r"\[([^\[\]]*\b[Pp]\s*\d+[^\[\]]*)\]")


def escape_data(text: str) -> str:
    """The same rules as the question prompt (rag.md section 9)."""
    text = _BRACKET_NUMBERS.sub(r"(\1)", text)
    return (
        text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


def _without_short(passages: list[Passage]) -> list[Passage]:
    normal = [p for p in passages if not p.is_short]
    return passages if len(normal) < MIN_NORMAL_PASSAGES else normal


def _group_by_unit(
    passages: list[Passage], units: list[SourceTocEntry]
) -> list[list[tuple[Passage, str | None]]]:
    """rag.md 7.2: one group for each level 1 entry, by its page range (rag.md 4, step 5).

    Passages before the first unit (for example the cover and the contents) are a group of
    their own. A source with no level 1 entry is one group.
    """
    if not units:
        return [[(p, None) for p in passages]] if passages else []
    groups: list[list[tuple[Passage, str | None]]] = [[] for _ in range(len(units) + 1)]
    for passage in passages:
        index = 0
        for number, unit in enumerate(units, start=1):
            if passage.page is not None and passage.page >= unit.page:
                index = number
        title = units[index - 1].title if index else None
        groups[index].append((passage, title))
    return [group for group in groups if group]


def _group_by_heading(passages: list[Passage]) -> list[list[tuple[Passage, str | None]]]:
    """Section 2, step 3: a DOCX has no table of contents rows, so its passages are grouped by
    `passages.heading`. A group is a run of passages with the same heading, in file order."""
    groups: list[list[tuple[Passage, str | None]]] = []
    for passage in passages:
        if not groups or groups[-1][0][1] != passage.heading:
            groups.append([])
        groups[-1].append((passage, passage.heading))
    return groups


def _fit(groups, sources: list, budget: int):
    """Section 2, step 4: all passages if they fit. Otherwise each group gets a share of the
    budget by its size, and takes whole passages at evenly spaced places.

    `sources[i]` is the source of `groups[i]`. If one passage of each group is still too much,
    whole groups are left out at evenly spaced places. Each source keeps at least one group,
    so the PDF does not list a source that gave no passage. If one passage of each source is
    already more than the budget, the result goes over the budget by these passages.
    """
    total = sum(tokens for group in groups for _, tokens, _ in group)
    if total <= budget:
        return groups
    chosen = [_spread(group, budget * sum(t for _, t, _ in group) / total) for group in groups]

    def size(indices) -> int:
        return sum(t for i in indices for _, t, _ in chosen[i])

    # First take passages away from the largest groups, from the end of each group.
    while size(range(len(chosen))) > budget and any(len(group) > 1 for group in chosen):
        max(chosen, key=len).pop()
    if size(range(len(chosen))) <= budget:
        return chosen
    # Then keep k groups at evenly spaced places, with at least one group of each source.
    count = len(chosen)
    for k in range(count, 0, -1):
        keep = {int((j + 0.5) * count / k) for j in range(k)}
        for source in dict.fromkeys(sources):
            own = [i for i in range(count) if sources[i] == source]
            if not keep & set(own):
                keep.add(own[len(own) // 2])
        if size(keep) <= budget:
            break
    return [group if i in keep else [] for i, group in enumerate(chosen)]


def _best(groups, ranked: list[list[uuid.UUID]], budget: int):
    """At most TOPIC_PASSAGES of each topic: the best one of each topic first, then the second
    ones, until the budget is full. The groups keep their order."""
    tokens = {passage.id: count for group in groups for passage, count, _ in group}
    topics = [[i for i in ids if i in tokens][:TOPIC_PASSAGES] for ids in ranked]
    keep: set[uuid.UUID] = set()
    used = 0
    for place in range(max(map(len, topics), default=0)):
        for ids in topics:
            if place >= len(ids) or ids[place] in keep:
                continue
            if keep and used + tokens[ids[place]] > budget:
                continue  # A shorter passage can still fit.
            keep.add(ids[place])
            used += tokens[ids[place]]
    return [[item for item in group if item[0].id in keep] for group in groups]


def _spread(group, share: float):
    """At most `share` tokens of whole passages, evenly spaced over the group, in order."""
    count = len(group)
    for k in range(count, 0, -1):
        picked = [group[int((i + 0.5) * count / k)] for i in range(k)]
        if sum(t for _, t, _ in picked) <= share or k == 1:
            return picked
    return []
