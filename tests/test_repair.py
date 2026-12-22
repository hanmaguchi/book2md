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


KO_A = "리처드 퍼스콘은 로널드 리드가 갖지 못한 모든 것을 가진 사람이었다."
KO_B = "그러다 모든 것이 무너졌다. 금화를 건너뛴 그 임원처럼 말이다."


def test_korean_lines_are_compared_not_blanked():
    """An a-z0-9 allowlist reduced Korean to nothing, putting every line under _MIN_CHARS."""
    assert len(_comparable(KO_A)) >= repair_mod._MIN_CHARS


def test_recovers_a_dropped_korean_line(pages):
    pages([[KO_A, KO_B]])
    fixed, recovered, unplaced = repair("x.pdf", f"앞 문단\n\n{KO_A}\n\n다음 장")
    assert recovered == [KO_B]
    assert unplaced == []
    assert fixed.split("\n\n") == ["앞 문단", KO_A, KO_B, "다음 장"]


def test_finds_nothing_when_the_korean_text_is_complete(pages):
    pages([[KO_A, KO_B]])
    assert find_missing("x.pdf", f"{KO_A}\n\n{KO_B}") == []


def test_han_characters_survive_normalisation():
    """Korean books quote Hanja; `[^a-z0-9가-힣]` would have dropped it as well."""
    assert _comparable("大韓民國 憲法 第一條") == "大韓民國憲法第一條"


def test_a_korean_text_layer_is_not_mistaken_for_a_scan(pages):
    """It used to read as a scan, so the check skipped the book and said it could not run."""
    pages([[KO_A, KO_B] * 10, [KO_A] * 10])
    assert repair_mod.has_text_layer("x.pdf") is True


def test_a_pdf_with_no_text_layer_still_reads_as_a_scan(pages):
    pages([[], ["3"], []])
    assert repair_mod.has_text_layer("x.pdf") is False


def test_superscript_endnote_markers_match_plain_ones(pages):
    """One extractor writes the marker as a superscript digit, the other as a plain one."""
    assert _comparable("adjusted for inflation.\u00b9\u2076") == _comparable(
        "adjusted for inflation.16"
    )


def test_a_composed_accent_matches_a_combining_one():
    assert _comparable("cafe\u0301 society") == _comparable("café society")
