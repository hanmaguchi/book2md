"""Repair is checked against synthetic page lines; the pypdfium2 read is stubbed out."""

import pytest
from book2md import repair as repair_mod
from book2md.repair import _comparable, find_missing, repair


@pytest.fixture
def pages(monkeypatch):
    """Let a test declare the PDF's text layer as [[line, ...], ...] per page."""

    def set_pages(value):
        monkeypatch.setattr(repair_mod, "_page_lines", lambda _: value)

    return set_pages


A = "Reputation is invaluable and worth protecting."
B = "Being loved by those who you want to love you is invaluable."


def test_recovers_a_dropped_page_final_line(pages):
    pages([[A, B]])
    fixed, recovered, unplaced = repair("x.pdf", f"intro para\n\n{A}\n\nnext chapter starts")
    assert recovered == [B]
    assert unplaced == []
    assert fixed.split("\n\n") == ["intro para", A, B, "next chapter starts"]


def test_finds_nothing_when_markdown_is_complete(pages):
    pages([[A, B]])
    md = f"{A}\n\n{B}"
    assert find_missing("x.pdf", md) == []
    assert repair("x.pdf", md) == (md, [], [])


def test_ignores_reflowed_lines_and_escapes(pages):
    """marker rewraps prose and escapes punctuation; that is not missing text."""
    pages([["He paid $20 for it", "and never looked back at the decision."]])
    md = r"He paid \$20 for it and never looked back at the decision."
    assert find_missing("x.pdf", md) == []


def test_ignores_short_lines(pages):
    pages([[A, "42"]])
    assert find_missing("x.pdf", A) == []


def test_leaves_text_unplaced_when_the_anchor_is_ambiguous(pages):
    pages([[A, B]])
    # `A` occurs twice, so there is no single position the dropped line belongs to
    fixed, recovered, unplaced = repair("x.pdf", f"{A}\n\nmiddle\n\n{A}")
    assert recovered == []
    assert unplaced == [B]
    assert B not in fixed


def test_groups_consecutive_dropped_lines(pages):
    second = "It is one of those things as obvious as it is overlooked."
    pages([[A, B, second]])
    _, recovered, unplaced = repair("x.pdf", A)
    assert recovered == [B, second]
    assert unplaced == []


def test_reinserted_currency_is_escaped_like_marker_would(pages):
    """An unescaped `$` pair would later read as inline math and delete the text between."""
    dropped = "I had a day job in midtown Manhattan paying $20 a year, not $30."
    pages([[A, dropped]])
    fixed, recovered, _ = repair("x.pdf", A)
    assert recovered == [dropped]
    assert r"\$20" in fixed and r"\$30" in fixed
    assert "$20" in fixed.replace(r"\$20", "$20")


def test_anchor_links_do_not_count_as_differing_text():
    """marker splits a line across an anchor link; the prose is unchanged."""
    pdf_line = "47 G. Livingston, about one-in five U.S. parents, Pew Research Center"
    md_line = "[47 G. Livingston, about one-in](#page-143-0)five U.S. parents, Pew Research Center"
    assert _comparable(pdf_line) == _comparable(md_line)
