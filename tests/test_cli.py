"""Covers the orchestration in cli.py, which the pure-function tests never reach."""

from pathlib import Path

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
