"""Tests of the passage selection of the summary and quiz jobs (WBS-5.3, summary-quiz.md 2).

`app.ai.generation` loads the passages of the selected sources for the prompt. WBS-5.4 (quiz)
uses the same module.
"""

import asyncio
import uuid

from app.ai.generation import count_tokens, load_passages, passages_block
from app.db.session import session_factory
from generation_fakes import COURSE, STUDENT, seed

SOURCE_A = uuid.UUID("00000000-0000-0000-0000-0000000000a1")
SOURCE_B = uuid.UUID("00000000-0000-0000-0000-0000000000a2")
SOURCE_C = uuid.UUID("00000000-0000-0000-0000-0000000000a3")


def load(source_ids, **kwargs):
    async def go():
        try:
            async with session_factory()() as session:
                return await load_passages(session, source_ids, **kwargs)
        finally:
            await session_factory().kw["bind"].dispose()

    try:
        return asyncio.run(go())
    finally:
        session_factory.cache_clear()


def add_source(sql, source_id, name="kitap.pdf", file_format="pdf"):
    sql(
        "INSERT INTO sources (id, student_id, course_id, file_name, format, size_bytes, "
        f"storage_key, status) VALUES ('{source_id}', '{STUDENT}', '{COURSE}', '{name}', "
        f"'{file_format}', 1000, 'key-{source_id}', 'ready')"
    )


def add_docx_passages(sql, source_id, sections):
    """A DOCX has no pages (rag.md 3.2). Each passage has the nearest heading above it."""
    position = 0
    for heading, texts in sections:
        for text in texts:
            position += 1
            sql(
                "INSERT INTO passages (source_id, position, text, heading) "
                f"VALUES ('{source_id}', {position}, '{text}', '{heading}')"
            )


def add_passages(sql, source_id, texts, *, short=(), pages=None):
    for position, text in enumerate(texts, start=1):
        page = pages[position - 1] if pages else position
        is_short = "true" if position in short else "false"
        sql(
            "INSERT INTO passages (source_id, position, text, page, is_short) "
            f"VALUES ('{source_id}', {position}, '{text}', {page}, {is_short})"
        )


def test_all_passages_in_order_without_the_short_ones(app_database, sql):
    """Section 2, step 3: short passages are left out. The order is the order in the file."""
    seed(sql)

    passages = load([SOURCE_B, SOURCE_A])

    texts = [p.text for p in passages]
    assert texts[:4] == [
        "Atom, çekirdek ve çevresindeki elektronlardan oluşur.",
        "Proton sayısı elementin atom numarasını belirler.",
        "İzotop atomların proton sayısı aynı, nötron sayısı farklıdır.",
        "Elektronlar çekirdeğin çevresindeki katmanlarda bulunur.",
    ]
    assert len(texts) == 8
    assert [p.index for p in passages] == list(range(1, 9))
    assert {p.source_id for p in passages} == {SOURCE_A, SOURCE_B}


def test_short_passages_are_left_out(app_database, sql):
    seed(sql, {})
    add_source(sql, SOURCE_C)
    add_passages(sql, SOURCE_C, ["bir", "iki", "dipnot", "uc", "dort"], short=(3,))

    assert [p.text for p in load([SOURCE_C])] == ["bir", "iki", "uc", "dort"]


def test_a_source_with_few_normal_passages_keeps_its_short_ones(app_database, sql):
    """Section 2, step 3: fewer than 3 normal passages, for example a short presentation."""
    seed(sql, {})
    add_source(sql, SOURCE_C, "sunum.pdf")
    add_passages(sql, SOURCE_C, ["baslik", "bir", "not", "iki"], short=(1, 3))

    assert [p.text for p in load([SOURCE_C])] == ["baslik", "bir", "not", "iki"]


def test_a_large_selection_is_cut_to_whole_passages_from_all_parts(app_database, sql):
    """Section 2, step 4: over the budget, each source gets a share of its size, and the
    passages are whole and spread over the source."""
    seed(sql, {})
    add_source(sql, SOURCE_A, "buyuk.pdf")
    add_source(sql, SOURCE_C, "kucuk.pdf")
    big = [f"Büyük kaynağın {n}. paragrafı kimyasal tepkimeleri anlatır." for n in range(1, 61)]
    small = [f"Küçük kaynağın {n}. paragrafı atomu anlatır." for n in range(1, 21)]
    add_passages(sql, SOURCE_A, big)
    add_passages(sql, SOURCE_C, small)
    budget = sum(count_tokens(t) for t in big + small) // 4

    passages = load([SOURCE_A, SOURCE_C], budget=budget)

    assert sum(count_tokens(p.text) for p in passages) <= budget
    assert {p.text for p in passages} <= set(big + small)  # Whole passages only.
    from_big = [p for p in passages if p.source_id == SOURCE_A]
    from_small = [p for p in passages if p.source_id == SOURCE_C]
    assert len(from_big) > len(from_small) > 0
    positions = [big.index(p.text) + 1 for p in from_big]
    assert positions == sorted(positions)
    assert positions[0] <= 10 and positions[-1] >= 50  # Spread over the source.
    assert [p.index for p in passages] == list(range(1, len(passages) + 1))


def test_each_unit_of_the_table_of_contents_gets_passages(app_database, sql):
    """rag.md 7.2: the passages are grouped by the level 1 entries. Each unit keeps a share."""
    seed(sql, {})
    add_source(sql, SOURCE_C)
    sql(
        "INSERT INTO source_toc_entries (source_id, position, level, title, page) VALUES "
        f"('{SOURCE_C}', 1, 1, '1. Ünite: Atom', 1), ('{SOURCE_C}', 2, 2, 'Proton', 2), "
        f"('{SOURCE_C}', 3, 1, '2. Ünite: Bağlar', 21)"
    )
    unit_1 = [f"Birinci ünitenin {n}. paragrafı atomun yapısını anlatır." for n in range(1, 21)]
    unit_2 = [f"İkinci ünitenin {n}. paragrafı bağları anlatır." for n in range(1, 3)]
    add_passages(sql, SOURCE_C, unit_1 + unit_2, pages=list(range(1, 23)))
    budget = sum(count_tokens(t) for t in unit_1 + unit_2) // 3

    passages = load([SOURCE_C], budget=budget)

    assert any(p.text in unit_2 for p in passages)
    assert [p.unit for p in passages if p.text in unit_2][0] == "2. Ünite: Bağlar"
    assert all(p.unit == "1. Ünite: Atom" for p in passages if p.text in unit_1)


def test_the_block_marks_each_passage_and_keeps_it_inside_the_tags(app_database, sql):
    """Section 2, steps 2 and 5: `[P#]` with the file and the page, inside <source_passages>."""
    seed(sql)

    block = passages_block(load([SOURCE_A]))

    assert block.startswith("<source_passages>\n")
    assert block.endswith("\n</source_passages>")
    assert "[P1] (kaynak-1.pdf, s. 1)\nAtom, çekirdek ve çevresindeki elektronlardan oluşur." in (
        block
    )
    assert "[P4] (kaynak-1.pdf, s. 4)" in block


def test_docx_passages_are_grouped_by_heading(app_database, sql):
    """Section 2, step 3: a DOCX is grouped by `passages.heading`. Each heading keeps a share."""
    seed(sql, {})
    add_source(sql, SOURCE_C, "notlar.docx", "docx")
    first = [f"Atomun yapısı hakkında {n}. paragraf burada anlatılır." for n in range(1, 21)]
    second = [f"Kimyasal bağlar hakkında {n}. paragraf burada anlatılır." for n in range(1, 3)]
    add_docx_passages(sql, SOURCE_C, [("Atomun Yapısı", first), ("Kimyasal Bağlar", second)])
    budget = sum(count_tokens(t) for t in first + second) // 3

    passages = load([SOURCE_C], budget=budget)

    assert any(p.text in second for p in passages)
    assert all(p.unit == "Atomun Yapısı" for p in passages if p.text in first)
    assert all(p.unit == "Kimyasal Bağlar" for p in passages if p.text in second)


def test_a_docx_passage_is_located_by_its_heading(app_database, sql):
    """Section 3.1, step 2 and FR-18: the location of a DOCX passage is its heading."""
    seed(sql, {})
    add_source(sql, SOURCE_C, "notlar.docx", "docx")
    add_docx_passages(
        sql, SOURCE_C, [("Kimyasal Bağlar", ["İyonik bağ.", "Kovalent bağ.", "Metal bağ."])]
    )

    passages = load([SOURCE_C])
    block = passages_block(passages)

    assert passages[0].heading == "Kimyasal Bağlar"
    assert passages[0].location == "notlar.docx, “Kimyasal Bağlar”"
    assert "## Kimyasal Bağlar" in block
    assert "[P1] (notlar.docx, “Kimyasal Bağlar”)" in block


def test_many_small_groups_keep_passages_from_the_whole_file(app_database, sql):
    """Section 2, step 4: groups are left out at even places, not from the start. Here each of
    200 DOCX headings has one passage, and the budget is enough for about 40 of them."""
    seed(sql, {})
    add_source(sql, SOURCE_C, "notlar.docx", "docx")
    texts = [f"Bölüm {n:03d} hakkında kısa bir açıklama burada yazılıdır." for n in range(200)]
    add_docx_passages(sql, SOURCE_C, [(f"Başlık {n:03d}", [t]) for n, t in enumerate(texts)])
    budget = sum(count_tokens(t) for t in texts) // 5

    numbers = [texts.index(p.text) for p in load([SOURCE_C], budget=budget)]

    assert 30 <= len(numbers) <= 40
    assert numbers == sorted(numbers)
    assert numbers[0] < 10 and numbers[-1] >= 190  # The start and the end of the file.
    gaps = [b - a for a, b in zip(numbers, numbers[1:], strict=False)]
    assert max(gaps) <= 2 * min(gaps) + 2  # Evenly spread.


def test_each_large_source_keeps_passages(app_database, sql):
    """Section 2, step 4: with two large sources, both keep passages. The PDF lists both."""
    seed(sql, {})
    add_source(sql, SOURCE_B, "birinci.docx", "docx")
    add_source(sql, SOURCE_C, "ikinci.docx", "docx")
    first = [f"Birinci kaynağın {n}. başlığındaki açıklama metni." for n in range(100)]
    second = [f"İkinci kaynağın {n}. başlığındaki açıklama metni." for n in range(100)]
    add_docx_passages(sql, SOURCE_B, [(f"A{n}", [t]) for n, t in enumerate(first)])
    add_docx_passages(sql, SOURCE_C, [(f"B{n}", [t]) for n, t in enumerate(second)])
    budget = sum(count_tokens(t) for t in first + second) // 10

    passages = load([SOURCE_B, SOURCE_C], budget=budget)

    assert sum(count_tokens(p.text) for p in passages) <= budget
    assert any(p.text in first for p in passages)
    assert any(p.text in second for p in passages)


def test_ranked_passages_fill_the_budget_topic_by_topic(app_database, sql):
    """#184: the best passage of each topic first, then the second one. The result keeps the
    order of the file and stays in the budget."""
    seed(sql, {})
    add_source(sql, SOURCE_C)
    add_passages(sql, SOURCE_C, [f"kelime{n} " * 20 for n in range(6)])
    ids = [r["id"] for r in sql("SELECT id FROM passages ORDER BY position")]
    ranked = [[ids[5], ids[4]], [ids[0], ids[1]]]
    size = count_tokens(("kelime0 " * 20).strip())

    texts = [p.text.split()[0] for p in load([SOURCE_C], ranked=ranked, budget=int(size * 3.5))]

    assert texts == ["kelime0", "kelime4", "kelime5"]


def test_a_ranked_short_passage_is_left_out(app_database, sql):
    seed(sql, {})
    add_source(sql, SOURCE_C)
    add_passages(sql, SOURCE_C, ["bir", "iki", "dipnot", "uc"], short=(3,))
    ids = [r["id"] for r in sql("SELECT id FROM passages ORDER BY position")]

    assert [p.text for p in load([SOURCE_C], ranked=[[ids[2], ids[3]]])] == ["uc"]
    assert load([SOURCE_C], ranked=[[]]) == []
