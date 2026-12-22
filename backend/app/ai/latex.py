"""The summary JSON, the LaTeX template and the PDF compile (WBS-5.3, summary-quiz.md 3).

The model never writes LaTeX (NFR-07, NFR-21). It writes the JSON of section 3.1:

    summary = parse_summary(answer.text, passages)   # InvalidSummary: invalid_ai_output
    latex = render_summary(summary, passages, course=..., sources=..., day=...)
    pdf = await compile_pdf(latex, timeout=20)        # CompileFailed / CompileTimeout

`python -m app.ai.latex` compiles a sample summary with network access. It fills the package
cache of Tectonic, so the jobs can compile with `--only-cached` (section 3.2). The Docker image
and CI run it once.
"""

import asyncio
import contextlib
import html
import json
import re
import shutil
import tempfile
import uuid
from datetime import date
from pathlib import Path
from typing import Annotated

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from pydantic import BaseModel, Field, StringConstraints, ValidationError, model_validator

from app.ai.generation import PromptPassage

TEMPLATES = Path(__file__).parent / "templates"
COMPILE_TIMEOUT = 20.0  # seconds (section 3.2)
# `[P2]`, or a group of markers like `[P1, P3]` (section 3.1, step 2).
MARKER = re.compile(r"\[(P\d+(?:\s*,\s*P\d+)*)\]")
# A bracket with P and a number that is not a marker above, for example `[P1-P3]` or `[P 1]`.
_LOOSE_MARKER = re.compile(r"\[[^\[\]]*\b[Pp]\s*\d+[^\[\]]*\]")
# A control character or a blank line stops the compile, also inside a heading (section 3.1).
_CONTROL = re.compile(r"[\x00-\x1f\x7f]+")
# Section 3.1, step 2. A backslash first, so the other replacements keep their backslash.
_SPECIAL = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "%": r"\%",
    "&": r"\&",
    "#": r"\#",
    "_": r"\_",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
}
_SPECIAL_RE = re.compile("|".join(re.escape(c) for c in _SPECIAL))
_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class InvalidSummary(Exception):
    """The answer of the model is not a valid summary (`invalid_ai_output`)."""


class NoTopicMatch(InvalidSummary):
    """The model found no passage about the selected topics (section 3.3)."""


class CompileFailed(Exception):
    """Tectonic stopped with an error or wrote no PDF (`pdf_compile_failed`)."""


class CompileTimeout(Exception):
    """Tectonic did not finish in time (`timeout`)."""


class KeyTerm(BaseModel):
    term: Text
    definition: Text


# A cell can be empty, for example the first header of a comparison.
Cell = Annotated[str, StringConstraints(strip_whitespace=True, max_length=300)]


class Table(BaseModel):
    """A comparison (section 3.3). The limits keep the columns readable on a page."""

    headers: list[Cell] = Field(min_length=2, max_length=4)
    rows: list[list[Cell]] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def same_width(self) -> "Table":
        if any(len(row) != len(self.headers) for row in self.rows):
            raise ValueError("Each row of a table needs one cell for each header.")
        return self


class Section(BaseModel):
    heading: Text
    points: list[Text] = Field(min_length=1)
    key_terms: list[KeyTerm] = []
    table: Table | None = None
    mistakes: list[Text] = []


class SummaryContent(BaseModel):
    """The JSON of section 3.1."""

    title: Text
    overview: Text
    sections: list[Section] = Field(min_length=1)
    review_questions: list[Text] = []


def escape(text: str) -> str:
    """Plain text for LaTeX: every special character of section 3.1 is escaped. A control
    character, a line break or a tab becomes a space."""
    # No strip: the text between two markers keeps its spaces ("oluşur [P2]" -> "oluşur (...)").
    text = re.sub(r"\s+", " ", _CONTROL.sub(" ", text))
    return _SPECIAL_RE.sub(lambda match: _SPECIAL[match.group()], text)


def _file_name(name: str) -> str:
    """A long file name can break after "_" at the end of a line."""
    return escape(name).replace(r"\_", r"\_\allowbreak{}")


def _numbers(group: str) -> list[int]:
    return [int(number) for number in re.findall(r"\d+", group)]


def parse_summary(text: str, passages: dict[int, PromptPassage]) -> SummaryContent:
    """Check the answer of the model. `passages` maps the `[P#]` index to its passage."""
    fenced = _FENCE.match(text)
    data = None
    try:
        data = json.loads(fenced.group(1) if fenced else text)
        # The prompt escapes <, >, & and " of the source text (generation.passages_block). If the
        # model copies "&lt;", the PDF must show "<". The LaTeX escape comes later.
        if isinstance(data, dict | list):
            _map_strings(data, html.unescape)
        summary = SummaryContent.model_validate(data)
    except (ValueError, ValidationError) as error:
        if isinstance(data, dict) and data.get("no_match") is True:
            raise NoTopicMatch("No passage is about the selected topics.") from error
        raise InvalidSummary(f"The answer is not the summary JSON: {error}") from error
    loose = sorted(
        {
            found
            for value in _strings(summary)
            for found in _LOOSE_MARKER.findall(MARKER.sub("", value))
        }
    )
    if loose:
        raise InvalidSummary(f"The answer has a marker that is not [P#]: {', '.join(loose)}")
    unknown = sorted(
        {n for value in _strings(summary) for g in MARKER.findall(value) for n in _numbers(g)}
        - set(passages)
    )
    if unknown:
        markers = ", ".join(f"P{n}" for n in unknown)
        raise InvalidSummary(f"The answer cites passages that are not in the prompt: {markers}")
    return summary


def render_summary(
    summary: SummaryContent,
    passages: dict[int, PromptPassage] | None = None,
    *,
    course: str,
    sources: list[tuple[uuid.UUID, str]],
    day: date,
) -> str:
    """Fill the template. Every string is escaped and `[P#]` becomes the source location.

    `sources` are the ID and the file name of each source, in the order of the header.
    """
    passages = passages or {}
    # By ID and not by name: a student can have two files with the same name. One source needs
    # no number.
    several = len(sources) > 1
    numbers = {source_id: f"[{n}]" for n, (source_id, _) in enumerate(sources, 1) if several}

    def latex(value: str) -> str:
        parts = MARKER.split(value)  # Text, marker group, text, marker group, ...
        out = [
            escape(part) if i % 2 == 0 else _locations(passages, _numbers(part), numbers)
            for i, part in enumerate(parts)
        ]
        return "".join(out)

    data = summary.model_dump()
    _map_strings(data, latex)
    template = _environment().get_template("summary.tex.j2")
    return template.render(
        **data,
        course=escape(course),
        file_names=", ".join(
            f"{numbers.get(source_id, '')} {_file_name(name)}".strip()
            for source_id, name in sources
        ),
        day=day.strftime("%d.%m.%Y"),
    )


async def compile_pdf(latex: str, *, timeout: float, offline: bool = True) -> bytes:
    """Compile with `tectonic --untrusted` in a new temporary folder (section 3.2).

    `--untrusted` turns off shell-escape (`\\write18`). `--only-cached` turns off the network.
    The process is killed when the time is over or the job is cancelled.
    """
    with tempfile.TemporaryDirectory(prefix="chiron-summary-") as folder:
        tex = Path(folder) / "summary.tex"
        tex.write_text(latex, encoding="utf-8")
        args = ["--untrusted", "--chatter", "minimal", "--outdir", folder, str(tex)]
        if offline:
            args.insert(0, "--only-cached")
        try:
            process = await asyncio.create_subprocess_exec(
                # Windows starts only an `.exe` from a bare name. `which` also finds a `.cmd` file.
                shutil.which("tectonic") or "tectonic",
                *args,
                cwd=folder,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT,
            )
        except OSError as error:  # Tectonic is not installed.
            raise CompileFailed(str(error)) from error
        try:
            output, _ = await asyncio.wait_for(process.communicate(), timeout)
        except TimeoutError as error:
            raise CompileTimeout(f"Tectonic did not finish in {timeout:.0f} s.") from error
        finally:
            if process.returncode is None:  # Time-out or cancelled job.
                with contextlib.suppress(ProcessLookupError):
                    process.kill()
                await process.wait()
        pdf = tex.with_suffix(".pdf")
        if process.returncode != 0 or not pdf.exists():
            log_tail = output.decode("utf-8", "replace")[-2000:]
            raise CompileFailed(f"Tectonic exit code {process.returncode}: {log_tail}")
        return pdf.read_bytes()


def _locations(
    passages: dict[int, PromptPassage], cited: list[int], numbers: dict[uuid.UUID, str]
) -> str:
    """`(s.~3, 5)` for one source, `([1] s.~3; [2] slayt~4)` for two or more (section 3.2).

    The numbers of the sources are in the header of the PDF. A page that is cited two times is
    shown once. parse_summary rejects an unknown marker. Keep the PDF readable anyway.
    """
    found: dict[tuple[str, str], list[str]] = {}
    for passage in (passages[n] for n in cited if n in passages):
        label, place = _place(passage)
        source = numbers.get(passage.source_id, "")
        if not place and not source:
            source = _file_name(passage.file_name)  # Nothing else to show.
        places = found.setdefault((source, label), [])
        if place and place not in places:
            places.append(place)
    parts = [
        " ".join(part for part in (source, label + ", ".join(places)) if part)
        for (source, label), places in found.items()
    ]
    return f"({'; '.join(parts)})" if parts else ""


def _place(passage: PromptPassage) -> tuple[str, str]:
    if passage.page is not None:
        return "s.~", str(passage.page)
    if passage.slide is not None:
        return "slayt~", str(passage.slide)
    if passage.heading:  # A DOCX (rag.md 3.2). The heading comes from the file, so escape it.
        return "", f"“{escape(passage.heading)}”"
    return "", ""


def _strings(summary: SummaryContent) -> list[str]:
    found: list[str] = []
    _map_strings(summary.model_dump(), lambda value: found.append(value) or value)
    return found


def _map_strings(value, function):
    """Replace each string inside the dicts and lists of `value` with `function(string)`."""
    items = value.items() if isinstance(value, dict) else enumerate(value)
    for key, item in list(items):
        if isinstance(item, str):
            value[key] = function(item)
        elif isinstance(item, dict | list):
            _map_strings(item, function)


def _environment() -> Environment:
    # Other delimiters, because LaTeX uses { } and % itself.
    return Environment(
        loader=FileSystemLoader(TEMPLATES),
        block_start_string="((*",
        block_end_string="*))",
        variable_start_string="(((",
        variable_end_string=")))",
        comment_start_string="((#",
        comment_end_string="#))",
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=StrictUndefined,
        autoescape=False,  # The values are escaped LaTeX already.
    )


SAMPLE = SummaryContent(
    title="Örnek Özet — Çğıİöşü",
    overview="Tectonic paket önbelleği için örnek: \\ { } $ % & # _ ~ ^",
    sections=[
        Section(
            heading="Bölüm",
            points=["Madde"],
            key_terms=[KeyTerm(term="Kavram", definition="Tanım")],
            table=Table(headers=["", "Bir", "İki"], rows=[["Özellik", "Var", "Yok"]]),
            mistakes=["Hata"],
        )
    ],
    review_questions=["Soru?"],
)


def main() -> None:
    """Fill the Tectonic cache: compile the sample once with network access."""
    latex = render_summary(
        SAMPLE, course="Ders", sources=[(uuid.UUID(int=1), "kaynak.pdf")], day=date.today()
    )
    asyncio.run(compile_pdf(latex, timeout=600, offline=False))
    asyncio.run(compile_pdf(latex, timeout=60))  # Check that the cache is complete.
    print("Tectonic cache is ready.")


if __name__ == "__main__":
    main()
