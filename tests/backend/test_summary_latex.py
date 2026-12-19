"""Tests of the summary JSON, the LaTeX template and the compile (WBS-5.3, summary-quiz.md 3).

The model never writes LaTeX. It writes JSON, and Python escapes every string before it fills
the template (section 3.1). These tests need no database.
"""

import asyncio
import json
import os
import re
import shutil
import uuid
from datetime import date
from pathlib import Path

import pytest

from app.ai.generation import PromptPassage
from app.ai.latex import (
    CompileFailed,
    InvalidSummary,
    compile_pdf,
    escape,
    parse_summary,
    render_summary,
)

SUMMARY = {
    "title": "Kimyasal Bağlar — Ders Özeti",
    "overview": "Bu özet seçilen kaynaklardaki temel kavramları toplar.",
    "sections": [
        {
            "heading": "İyonik ve Kovalent Bağlar",
            "points": ["İyonik bağ elektron alışverişiyle oluşur [P2]."],
            "key_terms": [{"term": "İyonik bağ", "definition": "Zıt yüklü iyonlar arasında."}],
        }
    ],
    "review_questions": ["İyonik ve kovalent bağ arasındaki temel fark nedir?"],
}


def passage(
    index: int, page: int | None = None, slide: int | None = None, heading: str | None = None
) -> PromptPassage:
    return PromptPassage(
        index=index,
        id=uuid.uuid4(),
        source_id=uuid.uuid4(),
        file_name="Kimya notları_1.pdf",
        page=page,
        slide=slide,
        heading=heading,
        unit=None,
        text="x",
    )


PASSAGES = {1: passage(1, page=1), 2: passage(2, page=3)}


def render(content: dict, passages=PASSAGES) -> str:
    summary = parse_summary(json.dumps(content, ensure_ascii=False), passages)
    return render_summary(
        summary,
        passages,
        course="Kimya 10",
        file_names=["Kimya notları_1.pdf", "100% özet.pdf"],
        day=date(2026, 12, 18),
    )


@pytest.mark.parametrize(
    ("text", "latex"),
    [
        ("\\", r"\textbackslash{}"),
        ("{x}", r"\{x\}"),
        ("$5 %3 &a #1 _b", r"\$5 \%3 \&a \#1 \_b"),
        ("~^", r"\textasciitilde{}\textasciicircum{}"),
        ("Çğıİöşü", "Çğıİöşü"),
    ],
)
def test_escape_makes_every_special_character_plain_text(text, latex):
    """Section 3.1, step 2."""
    assert escape(text) == latex


def test_a_valid_summary_is_parsed():
    summary = parse_summary(json.dumps(SUMMARY), PASSAGES)

    assert summary.title == SUMMARY["title"]
    assert summary.sections[0].key_terms[0].term == "İyonik bağ"


def test_a_summary_in_a_markdown_fence_is_parsed():
    """The prompt forbids fences (section 5, rule 4). Some models still write them."""
    text = "```json\n" + json.dumps(SUMMARY) + "\n```"

    assert parse_summary(text, PASSAGES).title == SUMMARY["title"]


@pytest.mark.parametrize(
    "text",
    [
        "Bu bir özet değil.",
        json.dumps({"title": "x"}),
        json.dumps(dict(SUMMARY, sections=[])),
        json.dumps(dict(SUMMARY, sections=[dict(SUMMARY["sections"][0], points=[])])),
        json.dumps(dict(SUMMARY, title="  ")),
    ],
    ids=["not-json", "no-sections", "empty-sections", "empty-points", "blank-title"],
)
def test_an_invalid_summary_is_rejected(text):
    with pytest.raises(InvalidSummary):
        parse_summary(text, PASSAGES)


def test_a_marker_of_an_unknown_passage_is_rejected():
    """Section 2, step 5: the job rejects a citation of a passage that is not in the prompt."""
    content = dict(SUMMARY, overview="Uydurma bilgi [P9].")

    with pytest.raises(InvalidSummary, match="P9"):
        parse_summary(json.dumps(content), PASSAGES)


def test_the_markers_become_source_locations():
    """Section 3.1, step 2: `[P2]` becomes the file name and the page."""
    latex = render(SUMMARY)

    assert r"(Kimya notları\_1.pdf, s.~3)" in latex
    assert "[P2]" not in latex


def test_a_slide_marker_shows_the_slide():
    latex = render(dict(SUMMARY, overview="Sunum [P1]."), {**PASSAGES, 1: passage(1, slide=4)})

    assert r"(Kimya notları\_1.pdf, slayt~4)" in latex


def test_a_docx_marker_shows_the_escaped_heading():
    """FR-18: the location of a DOCX passage is its heading. The heading comes from the file,
    so it is escaped like the model output (NFR-07)."""
    docx = passage(1, heading=r"Bağlar & \input{x}")
    latex = render(dict(SUMMARY, overview="Not [P1]."), {**PASSAGES, 1: docx})

    assert r"(Kimya notları\_1.pdf, “Bağlar \& \textbackslash{}input\{x\}”)" in latex


def test_the_template_escapes_the_model_output():
    """NFR-07: a LaTeX command from a source stays text in the PDF."""
    content = dict(SUMMARY, overview=r"\write18{rm -rf /} \input{/etc/passwd} 100%")

    latex = render(content)

    assert r"\write18" not in latex and r"\input{/etc" not in latex
    assert r"\textbackslash{}write18\{rm -rf /\}" in latex
    assert r"100\%" in latex
    assert r"100\% özet.pdf" in latex  # The file names too.


def test_the_template_has_the_parts_of_section_3_2():
    latex = render(SUMMARY)

    for part in ("Kimya 10", "18.12.2026", "Kimyasal Bağlar — Ders Özeti", "İyonik bağ"):
        assert part in latex
    assert "a4paper" in latex and "margin=18mm" in latex and "11pt" in latex


def need_tectonic() -> None:
    if shutil.which("tectonic"):
        return
    if os.environ.get("CI"):
        pytest.fail("tectonic is not installed. CI must compile the summary PDF (NFR-21).")
    pytest.skip("tectonic is not installed.")


def test_the_rendered_summary_compiles_to_a_pdf():
    """NFR-21, NFR-11: Turkish letters and escaped characters compile offline."""
    need_tectonic()
    content = dict(SUMMARY, overview=r"Çğıİöşü \ { } $ % & # _ ~ ^ [P1]")

    pdf = asyncio.run(compile_pdf(render(content), timeout=60))

    assert pdf.startswith(b"%PDF")


def test_a_broken_document_does_not_compile():
    need_tectonic()

    with pytest.raises(CompileFailed):
        asyncio.run(compile_pdf(r"\documentclass{article}\begin{document}\undefined", timeout=60))


# ---------------------------------------------------------------- warm-up file (section 3.2)

TEMPLATES = Path(__file__).resolve().parents[2] / "backend" / "app" / "ai" / "templates"
# The lines of the preamble that make Tectonic load a file: the class with its options (11pt
# loads size11.clo), the packages with their options, and the font with its bold and italic files.
PREAMBLE = re.compile(
    r"\\documentclass(?:\[[^\]]*\])?\{[^}]*\}"
    r"|\\usepackage(?:\[[^\]]*\])?\{[^}]*\}"
    r"|\\setmainfont\{[^}]*\}(?:\[[^\]]*\])?"
)


def preamble(text: str) -> set[str]:
    return set(PREAMBLE.findall(" ".join(text.split())))


def test_the_warm_up_file_loads_everything_that_the_template_loads():
    """The worker compiles with --only-cached. The Docker build fills the cache only with the
    files of warmup.tex (#166), so warmup.tex needs the class, each package and the font of the
    template. Otherwise the summary job fails in the image."""
    template = (TEMPLATES / "summary.tex.j2").read_text(encoding="utf-8")
    warm_up = (TEMPLATES / "warmup.tex").read_text(encoding="utf-8")

    assert preamble(template)  # The pattern finds the lines.
    assert preamble(template) <= preamble(warm_up)
    # The bold and italic files of the font are loaded only when the text uses them.
    for command in (
        r"\textbf",
        r"\textit",
        r"\section",
        r"\begin{itemize}",
        r"\begin{enumerate}",
        r"\begin{description}",
    ):
        assert command in warm_up
