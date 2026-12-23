"""Retrieval for a normal question (WBS-4.4, RAG design docs/design/rag.md, section 7.1).

1. Embed the question.
2. Search only the passages of the selected `ready` sources of the student (FR-16, FR-17).
3. Take the top k passages by vector distance.
4. Keep the passages with a reranker score at or above the threshold, best first.
   An empty list means "no passage fits": no LLM request (FR-19).

k and the threshold are open points of rag.md section 12. They come from `RAG_TOP_K` and
`RAG_RERANK_THRESHOLD`, with no built-in values. Without them the retriever gives
`ai_unavailable` and an error log.

A question about a specific part of a source (table of contents, rag.md 7.2) is not built yet.
"""

import logging
import os
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, text

from app.ai.gateway import AiUnavailable
from app.ai.rag.answer import RetrievedPassage
from app.db.models import Passage, Source
from app.db.session import session_factory
from app.services.sources.access import usable_by

# NFR-09: the answer starts in 20 seconds (#158). The embedding and the reranker share this time.
QUESTION_SECONDS = 20.0

# The format that the Qwen3 embedding models expect for a question. The passages have no
# instruction. On a real book, the search found the right page in the top 8 for 20 of 20
# questions with it, and for 17 without it (rag.md section 6).
QUERY_INSTRUCTION = (
    "Instruct: Given a web search query, retrieve relevant passages that answer the query\nQuery:"
)

# Candidates that the HNSW index collects. With the pgvector default of 40, the index lost
# passages that an exact search finds (rag.md section 7.1).
HNSW_EF_SEARCH = 100

Embed = Callable[[list[str], datetime | None], Awaitable[list[list[float]]]]
Rerank = Callable[[str, list[str], datetime], Awaitable[list[float]]]

log = logging.getLogger(__name__)


class SettingsMissing(Exception):
    """`RAG_TOP_K` or `RAG_RERANK_THRESHOLD` is not set or not valid."""


@dataclass(frozen=True)
class RetrievalSettings:
    top_k: int
    rerank_threshold: float

    @classmethod
    def from_env(cls) -> "RetrievalSettings":
        try:
            top_k = int(os.environ["RAG_TOP_K"])
            threshold = float(os.environ["RAG_RERANK_THRESHOLD"])
        except (KeyError, ValueError) as error:
            raise SettingsMissing(
                "Set RAG_TOP_K and RAG_RERANK_THRESHOLD (rag.md section 12)."
            ) from error
        if top_k < 1:
            raise SettingsMissing("RAG_TOP_K must be 1 or more.")
        return cls(top_k=top_k, rerank_threshold=threshold)


class Retriever:
    def __init__(
        self, embed: Embed, rerank: Rerank, settings: RetrievalSettings | None = None
    ) -> None:
        self._embed = embed
        self._rerank = rerank
        self._settings = settings

    async def find(
        self, student_id: uuid.UUID, source_ids: list[uuid.UUID], question: str
    ) -> list[RetrievedPassage]:
        """The passages that fit the question, best first. Empty: no passage fits."""
        try:
            settings = self._settings or RetrievalSettings.from_env()
        except SettingsMissing as error:
            log.error("No retrieval: %s", error)
            raise AiUnavailable() from error
        deadline = datetime.now(UTC) + timedelta(seconds=QUESTION_SECONDS)
        try:
            [vector] = await self._embed([QUERY_INSTRUCTION + question], deadline)
        except AiUnavailable:
            raise
        except Exception as error:
            log.warning("Question embedding failed: %s", type(error).__name__)
            raise AiUnavailable() from error
        candidates = await self._nearest(student_id, source_ids, vector, settings.top_k)
        if not candidates:
            return []
        scores = await self._rerank(question, [p.text for p in candidates], deadline)
        ranked = sorted(zip(scores, candidates, strict=True), key=lambda pair: -pair[0])
        return [passage for score, passage in ranked if score >= settings.rerank_threshold]

    async def _nearest(
        self, student_id: uuid.UUID, source_ids: list[uuid.UUID], vector: list[float], k: int
    ) -> list[RetrievedPassage]:
        query = (
            select(Passage, Source.file_name)
            .join(Source, Passage.source_id == Source.id)
            .where(
                Source.id.in_(source_ids),
                usable_by(student_id),
                Source.status == "ready",
                Passage.embedding.is_not(None),
            )
            .order_by(Passage.embedding.cosine_distance(vector))
            .limit(k)
        )
        async with session_factory()() as session:
            # All students share one HNSW index (rag.md 7.1). Without the iterative scan of
            # pgvector 0.8, the index gives the nearest passages of all students, the filter
            # removes them, and fewer than k passages are left.
            await session.execute(text("SET LOCAL hnsw.iterative_scan = strict_order"))
            await session.execute(text(f"SET LOCAL hnsw.ef_search = {HNSW_EF_SEARCH}"))
            rows = (await session.execute(query)).all()
        return [
            RetrievedPassage(
                passage_id=passage.id,
                source_id=passage.source_id,
                source_file_name=file_name,
                text=passage.text,
                page=passage.page,
                slide=passage.slide,
                heading=passage.heading,
            )
            for passage, file_name in rows
        ]


async def _embed_question(texts: list[str], deadline: datetime | None) -> list[list[float]]:
    """The embedding client of WBS-4.3 (rag.md section 6: the same model as the passages)."""
    from app.ai.rag.embedding import embed_texts

    return await embed_texts(texts, deadline)


def default_retriever() -> Retriever:
    from app.ai.rag.rerank import rerank

    return Retriever(embed=_embed_question, rerank=rerank)
