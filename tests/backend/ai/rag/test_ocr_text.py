"""Conversion of the `dots-ocr` text to plain text (#188, ocr.md section 5.5)."""

import pytest
from pylatexenc.latex2text import LatexNodes2Text

from app.ai.rag.ocr import to_plain_text


def test_inline_latex_becomes_readable():
    out = to_plain_text(r"* $m(\widehat{A}) = 90^{\circ}$")

    assert out == "m(Â) = 90°"


def test_fraction_becomes_a_slash():
    assert to_plain_text(r"$\frac{a}{b}$") == "a/b"


def test_display_math_is_converted():
    assert to_plain_text("$$v = \\frac{x}{t}$$") == "v = x/t"


def test_an_operator_keeps_a_space_on_both_sides():
    assert to_plain_text(r"$F = m \cdot a$ ve $a \times b \leq c$") == "F = m · a ve a × b ≤ c"


def test_digit_indexes_and_powers_become_small_digits():
    assert to_plain_text(r"$H_{2}O$ ve $x^{2} + y^3$") == "H₂O ve x² + y³"


def test_markdown_title_list_and_bold_marks_are_removed():
    text = "### Kare\n* **Köşegenler** eşittir.\n- İkinci"

    assert to_plain_text(text) == "Kare\nKöşegenler eşittir.\nİkinci"


def test_html_table_becomes_one_line_for_each_row():
    html = "<table><tr><td>Özellik</td><td>Var</td></tr><tr><td>Isı</td><td>Alır</td></tr></table>"

    assert to_plain_text(html).splitlines() == ["Özellik | Var", "Isı | Alır"]


def test_less_than_and_greater_than_are_not_read_as_html_tags():
    assert to_plain_text("$x<y$ ve $a>b$, 3 < 5 > 2") == "x < y ve a > b, 3 < 5 > 2"


@pytest.mark.parametrize(
    ("text", "expected"),
    [("$a<b$ ve $b>c$ ise", "a < b ve b > c ise"), ("$x<i$ ve $i>0$", "x < i ve i > 0")],
)
def test_a_variable_with_the_name_of_an_html_tag_is_not_a_tag(text, expected):
    assert to_plain_text(text) == expected


def test_html_line_breaks_and_entities_become_text():
    assert to_plain_text("Isı<br>alır &amp; verir") == "Isı\nalır & verir"


def test_money_dollar_signs_stay():
    text = "Toplam cirolar ($), Grafik 2'de ise ihracat cirolar ($) verilmiştir."

    assert to_plain_text(text) == text


def test_latex_that_cannot_be_converted_keeps_its_text_without_dollars(monkeypatch):
    def broken(self, latex):
        raise ValueError("cannot parse")

    monkeypatch.setattr(LatexNodes2Text, "latex_to_text", broken)

    assert to_plain_text(r"Hız: $v = \frac{x}{t}$") == r"Hız: v = \frac{x}{t}"


@pytest.mark.parametrize("text", ["Normal bir cümle.", "", "Kuvvet = kütle × ivme"])
def test_text_without_marks_does_not_change(text):
    assert to_plain_text(text) == text
