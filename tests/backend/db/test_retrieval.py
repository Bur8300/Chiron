"""Tests of the retrieval for a normal question (WBS-4.4, RAG design docs/design/rag.md, 7.1).

1. Embed the question. 2. Search only the `ready` sources that the student selected.
3. Take the top k passages. 4. Keep the passages with a reranker score at or above the
threshold. An empty list means "no passage fits" (FR-19).

k and the threshold are open points of rag.md section 12. The retriever reads them from
`RAG_TOP_K` and `RAG_RERANK_THRESHOLD`. It has no built-in values, so it gives no answer
until the team sets them. These tests give their own values.

The embedding and the reranker are fakes. The vector search runs on the real database.
"""

import asyncio
import random
import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

import pytest
from sqlalchemy import event

from app.ai.gateway import AiUnavailable
from app.ai.rag.answer import RetrievedPassage
from app.ai.rag.retrieval import RetrievalSettings, Retriever, SettingsMissing
from app.db.models import EMBEDDING_DIMENSIONS
from app.db.session import session_factory

SUBJECT = "00000000-0000-0000-0000-000000000001"
CLASS = "00000000-0000-0000-0000-000000000002"
COURSE = "00000000-0000-0000-0000-000000000003"
STUDENT = uuid.UUID("00000000-0000-0000-0000-000000000010")
OTHER_STUDENT = uuid.UUID("00000000-0000-0000-0000-000000000011")
PDF = uuid.UUID("00000000-0000-0000-0000-0000000000a1")
DOCX = uuid.UUID("00000000-0000-0000-0000-0000000000a2")
NOT_SELECTED = uuid.UUID("00000000-0000-0000-0000-0000000000a3")
PROCESSING = uuid.UUID("00000000-0000-0000-0000-0000000000a4")
OTHERS = uuid.UUID("00000000-0000-0000-0000-0000000000a5")
QUESTION = "Tenasüp sanatı nedir?"


def unit(axis: int, weight: float = 1.0, rest: int | None = None) -> list[float]:
    """A vector near the axis `axis`. With `rest`, some weight goes to the axis `rest`."""
    vector = [0.0] * EMBEDDING_DIMENSIONS
    vector[axis] = weight
    if rest is not None:
        vector[rest] = 1.0 - weight
    return vector


def literal(vector: list[float]) -> str:
    return "[" + ",".join(str(v) for v in vector) + "]"


@pytest.fixture
def db(app_database, sql):
    sql(
        f"INSERT INTO subjects (id, name) VALUES ('{SUBJECT}', 'Türk Dili ve Edebiyatı')",
        "INSERT INTO classes (id, portal_class_id, name, grade_level, section) "
        f"VALUES ('{CLASS}', '9-A', '9-A', 9, 'A')",
        "INSERT INTO courses (id, portal_course_id, name, subject_id, grade_level) "
        f"VALUES ('{COURSE}', 'TDE9', 'Türk Dili ve Edebiyatı 9', '{SUBJECT}', 9)",
        "INSERT INTO users (id, portal_id, role, first_name, last_name, class_id) VALUES "
        f"('{STUDENT}', 'OGR-1001', 'student', 'Elif', 'Aksoy', '{CLASS}'), "
        f"('{OTHER_STUDENT}', 'OGR-1002', 'student', 'Can', 'Yılmaz', '{CLASS}')",
    )
    for source, student, file_name, status in [
        (PDF, STUDENT, "tde-9.pdf", "ready"),
        (DOCX, STUDENT, "notlar.docx", "ready"),
        (NOT_SELECTED, STUDENT, "secilmedi.pdf", "ready"),
        (PROCESSING, STUDENT, "isleniyor.pdf", "processing"),
        (OTHERS, OTHER_STUDENT, "baskasi.pdf", "ready"),
    ]:
        file_format = file_name.rsplit(".", 1)[1]
        sql(
            "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
            f"storage_key, status) VALUES ('{source}', '{student}', '{COURSE}', '{file_name}', "
            f"'{file_format}', 1000, 'key-{source}', '{status}')"
        )
    return sql


def add_passage(sql, source: uuid.UUID, position: int, text: str, embedding, **location):
    passage_id = uuid.uuid4()
    columns = ", ".join(["id", "source_id", "position", "text", "embedding", *location])
    values = [f"'{passage_id}'", f"'{source}'", str(position), f"'{text}'"]
    values.append("NULL" if embedding is None else f"'{literal(embedding)}'")
    values += [f"'{v}'" if isinstance(v, str) else str(v) for v in location.values()]
    sql(f"INSERT INTO passages ({columns}) VALUES ({', '.join(values)})")
    return passage_id


class FakeEmbedder:
    def __init__(self, vector: list[float]) -> None:
        self.vector = vector
        self.calls: list[list[str]] = []

    async def __call__(self, texts, deadline):
        self.calls.append(texts)
        return [self.vector for _ in texts]


class FakeReranker:
    """Gives each passage text the score in `scores`. Records the texts it saw."""

    def __init__(self, scores: dict[str, float]) -> None:
        self.scores = scores
        self.calls: list[tuple[str, list[str]]] = []

    async def __call__(self, query, documents, deadline):
        self.calls.append((query, documents))
        return [self.scores.get(text, 0.0) for text in documents]


def find(retriever: Retriever, source_ids=(PDF,), student=STUDENT) -> list[RetrievedPassage]:
    return asyncio.run(retriever.find(student, list(source_ids), QUESTION))


def retriever(embedder, reranker, top_k: int = 3, threshold: float = 0.5) -> Retriever:
    settings = RetrievalSettings(top_k=top_k, rerank_threshold=threshold)
    return Retriever(embed=embedder, rerank=reranker, settings=settings)


def test_question_is_embedded_once_with_the_instruction_of_the_model(db):
    """Without it, the search misses passages that answer the question (rag.md section 6)."""
    embedder = FakeEmbedder(unit(0))

    find(retriever(embedder, FakeReranker({})))

    assert embedder.calls == [
        [
            "Instruct: Given a web search query, retrieve relevant passages that answer the query\n"
            f"Query:{QUESTION}"
        ]
    ]


def test_embedding_and_reranker_share_the_20_seconds_of_nfr_09(db):
    """NFR-09: at least 90% of the cited answers start within 20 seconds (#158)."""
    add_passage(db, PDF, 1, "yakın", unit(0), page=1)
    deadlines = []

    async def embed(texts, deadline):
        deadlines.append(deadline)
        return [unit(0) for _ in texts]

    async def rerank(query, documents, deadline):
        deadlines.append(deadline)
        return [1.0 for _ in documents]

    before = datetime.now(UTC)
    find(retriever(embed, rerank))
    after = datetime.now(UTC)

    [embed_deadline, rerank_deadline] = deadlines
    assert embed_deadline == rerank_deadline
    assert before + timedelta(seconds=20) <= embed_deadline <= after + timedelta(seconds=20)


def test_top_k_passages_by_vector_distance_go_to_the_reranker(db):
    add_passage(db, PDF, 1, "uzak", unit(1), page=1)
    add_passage(db, PDF, 2, "en yakın", unit(0), page=2)
    add_passage(db, PDF, 3, "yakın", unit(0, 0.8, rest=1), page=3)
    reranker = FakeReranker({})

    find(retriever(FakeEmbedder(unit(0)), reranker, top_k=2))

    [(query, documents)] = reranker.calls
    assert query == QUESTION
    assert documents == ["en yakın", "yakın"]


def test_only_passages_at_or_above_the_threshold_fit(db):
    add_passage(db, PDF, 1, "iyi", unit(0), page=1)
    add_passage(db, PDF, 2, "sınırda", unit(0), page=2)
    add_passage(db, PDF, 3, "kötü", unit(0), page=3)
    reranker = FakeReranker({"iyi": 0.9, "sınırda": 0.5, "kötü": 0.49})

    found = find(retriever(FakeEmbedder(unit(0)), reranker, threshold=0.5))

    assert sorted(p.text for p in found) == ["iyi", "sınırda"]


def test_passages_are_ordered_by_the_reranker_score(db):
    """Passage 1 of the prompt is the best one (rag.md 8.1, step 1)."""
    add_passage(db, PDF, 1, "orta", unit(0), page=1)
    add_passage(db, PDF, 2, "en iyi", unit(0, 0.9, rest=1), page=2)
    reranker = FakeReranker({"orta": 0.6, "en iyi": 0.95})

    found = find(retriever(FakeEmbedder(unit(0)), reranker))

    assert [p.text for p in found] == ["en iyi", "orta"]


def test_no_passage_fits_gives_an_empty_list(db):
    add_passage(db, PDF, 1, "konu dışı", unit(0), page=1)

    assert find(retriever(FakeEmbedder(unit(0)), FakeReranker({"konu dışı": 0.1}))) == []


def test_search_uses_only_the_selected_ready_sources_of_the_student(db):
    """FR-16, FR-17. A source of another student is never searched (NFR-03)."""
    for source in (PDF, NOT_SELECTED, PROCESSING, OTHERS):
        add_passage(db, source, 1, f"kaynak {source}", unit(0), page=1)
    reranker = FakeReranker({f"kaynak {s}": 1.0 for s in (PDF, NOT_SELECTED, PROCESSING, OTHERS)})

    found = find(retriever(FakeEmbedder(unit(0)), reranker), source_ids=(PDF, PROCESSING, OTHERS))

    assert [p.source_id for p in found] == [PDF]


def test_search_finds_a_shared_source_only_for_its_students(db):
    """FR-42. The class share reaches only the assigned students of the teacher (FR-07)."""
    teacher, shared = uuid.uuid4(), uuid.uuid4()
    db(
        "INSERT INTO users (id, portal_id, role, first_name, last_name, subject_id) "
        f"VALUES ('{teacher}', 'OGT-2001', 'teacher', 'Murat', 'Ercan', '{SUBJECT}')",
        "INSERT INTO student_teachers (student_id, course_id, teacher_id) "
        f"VALUES ('{STUDENT}', '{COURSE}', '{teacher}')",
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status) VALUES ('{shared}', '{teacher}', '{COURSE}', 'ders.pdf', 'pdf', "
        "1000, 'key-shared', 'ready')",
        "INSERT INTO source_shares (source_id, course_id, shared_by, class_id) "
        f"VALUES ('{shared}', '{COURSE}', '{teacher}', '{CLASS}')",
    )
    add_passage(db, shared, 1, "öğretmen notu", unit(0), page=1)
    search = retriever(FakeEmbedder(unit(0)), FakeReranker({"öğretmen notu": 1.0}))

    async def both() -> tuple[list, list]:  # In one event loop: the engine belongs to it.
        return (
            await search.find(STUDENT, [shared], QUESTION),
            await search.find(OTHER_STUDENT, [shared], QUESTION),
        )

    found, not_assigned = asyncio.run(both())
    assert [p.source_id for p in found] == [shared]
    assert not_assigned == []


def test_passages_without_an_embedding_are_not_searched(db):
    add_passage(db, PDF, 1, "vektörsüz", None, page=1)
    reranker = FakeReranker({"vektörsüz": 1.0})

    assert find(retriever(FakeEmbedder(unit(0)), reranker)) == []


def test_search_finds_the_passages_of_a_student_in_a_large_shared_index(db, app_database):
    """All students share one HNSW index (rag.md 7.1). A filter must not lose the k passages.

    Without the iterative index scan of pgvector 0.8, the index gives the nearest passages of
    all students first (`hnsw.ef_search`, 40 by default), and the filter removes them. Then
    the student gets no passage.
    """
    # On a small table the planner reads the passages of the source and sorts them. Make it
    # use the HNSW index, as it can on a full table.
    database = urlsplit(app_database).path.lstrip("/")
    for setting in ("enable_seqscan", "enable_bitmapscan", "enable_sort"):
        db(f'ALTER DATABASE "{database}" SET {setting} = off')
    # Different vectors, as real embeddings are. Many equal vectors make a bad HNSW graph.
    rng = random.Random(0)

    def noisy(vector: list[float]) -> list[float]:
        return [v + rng.gauss(0, 0.02) for v in vector]

    other_rows = ", ".join(
        f"('{uuid.uuid4()}', '{OTHERS}', {n}, 'başkası {n}', '{literal(noisy(unit(0)))}', 1)"
        for n in range(1, 401)
    )
    db(f"INSERT INTO passages (id, source_id, position, text, embedding, page) VALUES {other_rows}")
    add_passage(db, PDF, 1, "benim", noisy(unit(0, 0.5, rest=1)), page=1)

    found = find(retriever(FakeEmbedder(unit(0)), FakeReranker({"benim": 1.0}), top_k=1))

    assert [p.text for p in found] == ["benim"]


def test_search_reads_100_candidates_from_the_index(db):
    """With the default of 40, the index lost the right passage of a real book (rag.md 7.1)."""
    statements: list[str] = []
    engine = session_factory().kw["bind"].sync_engine
    event.listen(engine, "before_cursor_execute", lambda *args: statements.append(args[2]))

    find(retriever(FakeEmbedder(unit(0)), FakeReranker({})))

    search = next(i for i, s in enumerate(statements) if "FROM passages" in s)
    assert "SET LOCAL hnsw.ef_search = 100" in statements[:search]


def test_passage_has_its_source_and_location(db):
    pdf_passage = add_passage(db, PDF, 1, "pdf", unit(0), page=31)
    docx_passage = add_passage(db, DOCX, 1, "docx", unit(0), heading="Giriş")
    reranker = FakeReranker({"pdf": 0.9, "docx": 0.8})

    found = find(retriever(FakeEmbedder(unit(0)), reranker), source_ids=(PDF, DOCX))

    assert found == [
        RetrievedPassage(
            passage_id=pdf_passage,
            source_id=PDF,
            source_file_name="tde-9.pdf",
            text="pdf",
            page=31,
        ),
        RetrievedPassage(
            passage_id=docx_passage,
            source_id=DOCX,
            source_file_name="notlar.docx",
            text="docx",
            heading="Giriş",
        ),
    ]


def test_no_passage_in_the_sources_sends_no_rerank_request(db):
    reranker = FakeReranker({})

    assert find(retriever(FakeEmbedder(unit(0)), reranker)) == []
    assert reranker.calls == []


# ---------------------------------------------------------------- settings (rag.md section 12)


def test_settings_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("RAG_TOP_K", "8")
    monkeypatch.setenv("RAG_RERANK_THRESHOLD", "0.35")

    assert RetrievalSettings.from_env() == RetrievalSettings(top_k=8, rerank_threshold=0.35)


@pytest.mark.parametrize(
    "env",
    [
        {},
        {"RAG_TOP_K": "8"},
        {"RAG_RERANK_THRESHOLD": "0.35"},
        {"RAG_TOP_K": "0", "RAG_RERANK_THRESHOLD": "0.35"},
        {"RAG_TOP_K": "sekiz", "RAG_RERANK_THRESHOLD": "0.35"},
        {"RAG_TOP_K": "8", "RAG_RERANK_THRESHOLD": "yüksek"},
    ],
    ids=["none", "no threshold", "no k", "k zero", "k not a number", "threshold not a number"],
)
def test_missing_or_invalid_settings_are_refused(monkeypatch, env):
    """k and the threshold have no built-in values. The team decides them (rag.md 12)."""
    monkeypatch.delenv("RAG_TOP_K", raising=False)
    monkeypatch.delenv("RAG_RERANK_THRESHOLD", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)

    with pytest.raises(SettingsMissing):
        RetrievalSettings.from_env()


def test_retriever_without_settings_gives_ai_unavailable_and_no_request(monkeypatch):
    monkeypatch.delenv("RAG_TOP_K", raising=False)
    monkeypatch.delenv("RAG_RERANK_THRESHOLD", raising=False)
    embedder = FakeEmbedder(unit(0))
    without_settings = Retriever(embed=embedder, rerank=FakeReranker({}))

    with pytest.raises(AiUnavailable):
        find(without_settings)
    assert embedder.calls == []


def test_embedding_failure_gives_ai_unavailable(db):
    async def failing_embed(texts, deadline):
        raise RuntimeError("EVREN is down")

    with pytest.raises(AiUnavailable):
        find(retriever(failing_embed, FakeReranker({})))


def test_a_normal_question_also_searches_the_short_passages(db):
    """rag.md 7.3: a footnote or a reference can answer "Bu bilginin kaynağı ne?".

    Only a question about a specific part (rag.md 7.2) skips the short passages.
    """
    add_passage(db, PDF, 1, "Kaynak: MEB, 2026.", unit(0), page=1, is_short=True)
    add_passage(db, PDF, 2, "uzun bir paragraf", unit(0, 0.8, rest=1), page=2)
    reranker = FakeReranker({"Kaynak: MEB, 2026.": 0.9, "uzun bir paragraf": 0.6})

    found = find(retriever(FakeEmbedder(unit(0)), reranker))

    assert [p.text for p in found] == ["Kaynak: MEB, 2026.", "uzun bir paragraf"]
