"""Covers the orchestration in cli.py, which the pure-function tests never reach."""

import re
from pathlib import Path

import pytest
from book2md import cli
from book2md.cli import _carry_images, _warn


def _touch(directory: Path, *names: str) -> None:
    for name in names:
        (directory / name).write_bytes(b"x")


def test_carry_images_copies_this_runs_images(tmp_path):
    src, book = tmp_path / "src", tmp_path / "book"
    src.mkdir()
    book.mkdir()
    _touch(src, "_page_1_Figure_0.jpeg", "_page_2_Picture_0.png", "notes.md")

    assert _carry_images(src, book) == 0
    assert sorted(p.name for p in book.iterdir()) == [
        "_page_1_Figure_0.jpeg",
        "_page_2_Picture_0.png",
    ]


def test_carry_images_removes_the_previous_runs_leftovers(tmp_path):
    src, book = tmp_path / "src", tmp_path / "book"
    src.mkdir()
    book.mkdir()
    _touch(src, "_page_1_Figure_0.jpeg")
    _touch(book, "_page_1_Figure_0.jpeg", "_page_99_Figure_0.jpeg")

    assert _carry_images(src, book) == 1
    assert [p.name for p in book.iterdir()] == ["_page_1_Figure_0.jpeg"]


def test_carry_images_leaves_the_real_output_alone(tmp_path):
    """full.md, audiobook.md and tts/ live in the same folder as the images."""
    src, book = tmp_path / "src", tmp_path / "book"
    src.mkdir()
    (book / "tts").mkdir(parents=True)
    _touch(book, "full.md", "audiobook.md", "_page_1_Figure_0.jpeg")

    assert _carry_images(src, book) == 1
    assert sorted(p.name for p in book.iterdir()) == ["audiobook.md", "full.md", "tts"]


def test_warnings_go_to_stderr(capsys):
    """So they survive `book2md convert ... > log` instead of landing in the data."""
    print("progress line")
    _warn("    warning: something to look at")
    captured = capsys.readouterr()
    assert captured.out == "progress line\n"
    assert captured.err == "    warning: something to look at\n"


# --- convert(): the orchestration, with marker and the PDF reader stubbed out -------------------

_TOC_BOOK = "\n\n".join(
    [
        "cover page",
        "**[Introduction](#page-1-0)**",
        "**[1. One](#page-2-0)**",
        "**[2. Two](#page-3-0)**",
        "**[3. Three](#page-4-0)**",
        "**[Endnotes](#page-5-0)**",
        '<span id="page-1-0"></span>',
        "# INTRODUCTION",
        "the opening",
        '<span id="page-2-0"></span>',
        "# One",
        "first body",
        '<span id="page-3-0"></span>',
        "# Two",
        "second body",
        '<span id="page-4-0"></span>',
        "# Three",
        "third body",
        '<span id="page-5-0"></span>',
        "# Endnotes",
        "the notes",
    ]
)


def _heading_book(*titles: str) -> str:
    """A book with no linked TOC, so the split has to fall back to headings."""
    body = " ".join(["word"] * 200)
    return "\n\n".join(f"# {title}\n\n{body}" for title in titles)


@pytest.fixture
def convert(tmp_path, monkeypatch):
    """Run cli.convert() over `markdown` as if marker had produced it.

    extract_pdf shells out to marker and repair/has_text_layer read the PDF with pypdfium2;
    neither belongs in a test of the orchestration, so both are replaced here. Returns the book's
    output directory.
    """
    pdf = tmp_path / "A Book.pdf"
    pdf.write_bytes(b"%PDF-1.4\n")
    out_root = tmp_path / "out"

    def fake_extract(pdf_path, marker_out_dir, lang, page_range):
        md = marker_out_dir / pdf_path.stem / f"{pdf_path.stem}.md"
        md.parent.mkdir(parents=True, exist_ok=True)
        md.write_text(fake_extract.markdown, encoding="utf-8")
        return md

    monkeypatch.setattr(cli, "extract_pdf", fake_extract)
    monkeypatch.setattr(cli, "has_text_layer", lambda _: False)

    def run(markdown: str, **kwargs) -> Path:
        fake_extract.markdown = markdown
        kwargs.setdefault("lang", "en")
        kwargs.setdefault("tts", None)
        kwargs.setdefault("chapter_level", 1)
        kwargs.setdefault("min_chapter_words", 100)
        cli.convert(pdf, out_root, **kwargs)
        return out_root / "a-book"

    return run


def test_convert_splits_on_the_toc_and_names_files_after_it(convert, capsys):
    book = convert(_TOC_BOOK)
    assert [p.name for p in sorted((book / "tts").iterdir())] == [
        "01_introduction.txt",
        "02_1-one.txt",
        "03_2-two.txt",
        "04_3-three.txt",
        "05_endnotes.txt",
    ]
    assert "linked table of contents (5 entries" in capsys.readouterr().out


def test_convert_writes_one_heading_per_chapter_in_audiobook_md(convert):
    audiobook = (convert(_TOC_BOOK) / "audiobook.md").read_text()
    assert re.findall(r"^# (.+)$", audiobook, re.M) == [
        "Introduction",
        "1. One",
        "2. Two",
        "3. Three",
        "Endnotes",
    ]
    assert "cover page" not in audiobook, "front matter precedes the first TOC entry"


def test_convert_hides_the_heading_outline_on_the_toc_path(convert, capsys):
    convert(_TOC_BOOK)
    assert "detected" not in capsys.readouterr().out


def test_convert_shows_the_heading_outline_when_asked(convert, capsys):
    convert(_TOC_BOOK, verbose=True)
    assert "detected" in capsys.readouterr().out


def test_convert_falls_back_to_headings_and_says_so(convert, capsys):
    book = convert(_heading_book("One", "Two"))
    out = capsys.readouterr().out
    assert "no linked table of contents found" in out
    assert "detected" in out, "the outline is how you pick --chapter-level, so it must show here"
    assert [p.name for p in sorted((book / "tts").iterdir())] == ["01_one.txt", "02_two.txt"]


def test_convert_clears_chapters_a_rerun_no_longer_produces(convert, capsys):
    book = convert(_heading_book("One", "Two", "Three"))
    assert len(list((book / "tts").iterdir())) == 3

    convert(_heading_book("Alpha"))
    assert [p.name for p in (book / "tts").iterdir()] == ["01_alpha.txt"]
    assert "removed 3 chapter file(s) from a previous run" in capsys.readouterr().out


def test_convert_warns_on_stderr_not_stdout(convert, capsys):
    """A TOC entry whose anchor never appears gets no chapter of its own."""
    convert(_TOC_BOOK.replace('<span id="page-3-0"></span>\n\n', ""))
    captured = capsys.readouterr()
    assert "warning:" in captured.err
    assert "2. Two" in captured.err
    assert "warning:" not in captured.out


def test_convert_skips_tts_but_still_shows_the_structure(convert, capsys):
    book = convert(_TOC_BOOK, tts=False)
    assert not (book / "tts").exists()
    assert not (book / "audiobook.md").exists()
    out = capsys.readouterr().out
    assert "skipped (--no-tts)" in out
    assert "detected" in out, "with no split to report, the outline is the only structure shown"


def test_convert_defaults_tts_off_for_korean(convert):
    assert not (convert(_TOC_BOOK, lang="ko") / "tts").exists()


def test_convert_keeps_a_page_range_run_out_of_the_full_books_way(convert, capsys):
    book = convert(_TOC_BOOK)
    convert(_heading_book("Only This"), page_range="5-10")

    assert (book / "pages_5-10" / "audiobook.md").exists()
    assert (book / "audiobook.md").exists(), "a partial run must not clobber the full conversion"
    assert [p.name for p in sorted((book / "tts").iterdir())] == [
        "01_introduction.txt",
        "02_1-one.txt",
        "03_2-two.txt",
        "04_3-three.txt",
        "05_endnotes.txt",
    ]
    assert "skipping the dropped-text check" in capsys.readouterr().out


def test_convert_exits_when_the_pdf_is_missing(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        cli.convert(tmp_path / "nope.pdf", tmp_path / "out", "en", None, 1, 100)
    assert exc.value.code == 1
    assert "no such file" in capsys.readouterr().err


def test_convert_lists_what_repair_recovered(convert, monkeypatch, capsys):
    monkeypatch.setattr(cli, "has_text_layer", lambda _: True)
    monkeypatch.setattr(cli, "repair", lambda _, md: (md, ["a dropped sentence"], []))

    convert(_TOC_BOOK)
    out = capsys.readouterr().out
    assert "recovered 1 line(s) marker dropped" in out
    assert "+ a dropped sentence" in out


def test_convert_warns_about_text_it_could_not_place(convert, monkeypatch, capsys):
    monkeypatch.setattr(cli, "has_text_layer", lambda _: True)
    monkeypatch.setattr(cli, "repair", lambda _, md: (md, [], ["could not be placed"]))

    convert(_TOC_BOOK)
    captured = capsys.readouterr()
    assert "couldn't be placed" in captured.err
    assert "? could not be placed" in captured.err
    assert "warning:" not in captured.out


def test_convert_says_when_nothing_was_dropped(convert, monkeypatch, capsys):
    monkeypatch.setattr(cli, "has_text_layer", lambda _: True)
    monkeypatch.setattr(cli, "repair", lambda _, md: (md, [], []))

    convert(_TOC_BOOK)
    assert "nothing dropped" in capsys.readouterr().out


def test_convert_reports_a_scanned_pdf_instead_of_comparing(convert, capsys):
    """has_text_layer is False in the fixture: there is no text layer to check against."""
    convert(_TOC_BOOK)
    assert "scanned PDF (no text layer)" in capsys.readouterr().out


def test_convert_leaves_the_text_alone_when_repair_is_off(convert, monkeypatch, capsys):
    monkeypatch.setattr(cli, "has_text_layer", lambda _: True)
    monkeypatch.setattr(cli, "repair", lambda _, md: (md, ["should not run"], []))

    convert(_TOC_BOOK, repair_dropped_text=False)
    assert "recovered" not in capsys.readouterr().out
