import argparse
import shutil
import sys
from pathlib import Path

from book2md.extract import MarkerExtractionError, MarkerNotFoundError, extract_pdf
from book2md.postprocess import clean_markdown, extract_heading_outline
from book2md.repair import has_text_layer, repair
from book2md.tts_text import (
    Chapter,
    chapters_from_sections,
    dropped_table_rows,
    merge_short_chapters,
    slugify,
    split_chapters,
    split_chapters_by_toc,
)

_MAX_LISTED = 40
_IMAGE_SUFFIXES = frozenset({".png", ".jpg", ".jpeg"})


def _warn(message: str) -> None:
    """Warnings belong on stderr, so `book2md convert ... > log` still shows them.

    stdout is flushed first: the two streams buffer differently, and a warning that lands out of
    order reads as if it belonged to the wrong step.
    """
    sys.stdout.flush()
    print(message, file=sys.stderr)


def _carry_images(src_dir: Path, book_dir: Path) -> int:
    """Copy marker's extracted images next to full.md, replacing the previous run's.

    A re-run can produce a different set - different pages, a different split - and an image left
    behind from the last run is referenced by nothing yet sits among the real ones. Returns how
    many such orphans were removed.
    """
    fresh = {p.name for p in src_dir.iterdir() if p.suffix.lower() in _IMAGE_SUFFIXES}
    orphans = [
        p for p in book_dir.iterdir() if p.suffix.lower() in _IMAGE_SUFFIXES and p.name not in fresh
    ]
    for orphan in orphans:
        orphan.unlink()
    for name in fresh:
        shutil.copy2(src_dir / name, book_dir / name)
    return len(orphans)


def _default_tts(lang: str | None) -> bool:
    return lang == "en"


def _print_outline(full_md: str) -> None:
    """marker's heading levels, for choosing --chapter-level.

    The levels are font-size guesses and mostly wrong about chapters (see README), so each split
    branch decides for itself whether they are worth 40-odd lines: the heading split needs them to
    pick a level, the TOC split would only have them bury the warnings that matter.
    """
    outline = extract_heading_outline(full_md)
    print(f"    detected {len(outline)} heading(s):")
    for level, title in outline[:_MAX_LISTED]:
        print(f"      {'  ' * (level - 1)}- (h{level}) {title}")
    if len(outline) > _MAX_LISTED:
        print(f"      ... and {len(outline) - _MAX_LISTED} more")


def _print_chapters(chapters: list[Chapter]) -> None:
    """The split that was actually used, with word counts.

    The counts are the quickest check that the split is right: a chapter at twice its neighbours'
    length is usually two chapters whose boundary went missing.
    """
    for i, chapter in enumerate(chapters[:_MAX_LISTED], start=1):
        print(f"      {i:02d} {chapter.title[:58]:<58} {len(chapter.text.split()):>6,}w")
    if len(chapters) > _MAX_LISTED:
        print(f"      ... and {len(chapters) - _MAX_LISTED} more")


def convert(
    pdf_path: Path,
    out_root: Path,
    lang: str | None,
    tts: bool | None,
    chapter_level: int,
    min_chapter_words: int,
    page_range: str | None = None,
    split: str = "toc",
    repair_dropped_text: bool = True,
    verbose: bool = False,
) -> None:
    if not pdf_path.exists():
        print(f"error: no such file: {pdf_path}", file=sys.stderr)
        raise SystemExit(1)

    if tts is None:
        tts = _default_tts(lang)

    book_slug = slugify(pdf_path.stem, fallback="book")
    book_dir = out_root / book_slug
    # A page-range run writes into its own subfolder so it can't clobber a previous full-book
    # conversion (e.g. re-checking one chapter shouldn't wipe out full.md/tts from a full run).
    if page_range:
        book_dir = book_dir / f"pages_{slugify(page_range, fallback='range')}"
    marker_out_dir = book_dir / "_marker"

    print(
        f"[1/3] extracting with marker-pdf (lang={lang or 'auto'}, pages={page_range or 'all'}) ..."
    )
    raw_md_path = extract_pdf(pdf_path, marker_out_dir, lang, page_range)
    raw_md = raw_md_path.read_text(encoding="utf-8")

    print("[2/3] cleaning markdown ...")
    full_md = clean_markdown(raw_md)

    if repair_dropped_text:
        if page_range:
            # The comparison is whole-PDF against whole-Markdown; with only some pages converted
            # every other page would read as dropped text.
            print(f"    skipping the dropped-text check (only pages {page_range} were converted)")
        elif not has_text_layer(pdf_path):
            print("    scanned PDF (no text layer) - can't check marker's output against it")
        else:
            full_md, recovered, unplaced = repair(pdf_path, full_md)
            if recovered:
                print(
                    f"    recovered {len(recovered)} line(s) marker dropped, "
                    f"from the PDF's own text layer:"
                )
                for line in recovered:
                    print(f"      + {line[:88]}")
            if unplaced:
                _warn(
                    f"    warning: {len(unplaced)} dropped line(s) couldn't be placed "
                    f"unambiguously and were left out - add them to full.md by hand:\n"
                    + "\n".join(f"      ? {line[:88]}" for line in unplaced)
                )
            if not recovered and not unplaced:
                print("    checked against the PDF's text layer - nothing dropped")

    book_dir.mkdir(parents=True, exist_ok=True)
    full_md_path = book_dir / "full.md"
    full_md_path.write_text(full_md, encoding="utf-8")

    orphaned = _carry_images(raw_md_path.parent, book_dir)
    if orphaned:
        print(f"    removed {orphaned} image(s) from a previous run")

    if tts:
        print("[3/3] splitting into TTS chapters ...")
        unresolved: list[str] = []
        toc_sections = None if split == "heading" else split_chapters_by_toc(full_md, unresolved)
        if toc_sections is not None:
            sections = toc_sections
            print(
                f"    split on the book's linked table of contents ({len(sections)} entries; "
                "front matter before the first entry is excluded)"
            )
            if verbose:
                _print_outline(full_md)
            if unresolved:
                _warn(
                    f"    warning: {len(unresolved)} table-of-contents entr(y/ies) point at an "
                    f"anchor missing from the body, so they get no chapter of their own and "
                    f"their text falls into the chapter before: {', '.join(unresolved)}"
                )
            chapters = chapters_from_sections(sections)
        else:
            if split == "toc":
                print("    no linked table of contents found - falling back to heading split")
            _print_outline(full_md)
            print(f"    split on heading level {chapter_level}")
            sections = split_chapters(full_md, chapter_level)
            chapters = chapters_from_sections(sections)
            raw_count = len(chapters)
            chapters = merge_short_chapters(chapters, min_chapter_words)
            if len(chapters) != raw_count:
                print(
                    f"    merged {raw_count - len(chapters)} short chapter(s) "
                    f"(< {min_chapter_words} words, likely TOC/cover noise) into their neighbor"
                )
        unstripped = [c.title for c in chapters if not c.title_stripped]
        if unstripped:
            _warn(
                f"    warning: couldn't locate the printed title in {len(unstripped)} chapter(s) "
                f"- it will be narrated twice: {', '.join(unstripped)}"
            )

        table_rows, table_chars = dropped_table_rows(sections)
        if table_rows:
            print(
                f"    dropped {table_rows} table row(s), {table_chars:,} characters - tables are "
                "not narratable, but check full.md if the book carries content in them"
            )

        tts_dir = book_dir / "tts"
        tts_dir.mkdir(parents=True, exist_ok=True)
        # Chapter files are numbered and named after the split, so a re-run with different
        # settings writes a different set - leftovers from the previous run would be narrated too.
        stale = [p for p in tts_dir.glob("*.txt")]
        for p in stale:
            p.unlink()
        if stale:
            print(f"    removed {len(stale)} chapter file(s) from a previous run")
        for i, chapter in enumerate(chapters, start=1):
            out_path = tts_dir / f"{i:02d}_{chapter.slug}.txt"
            out_path.write_text(f"{chapter.title}\n\n{chapter.text}\n", encoding="utf-8")
        print(f"    wrote {len(chapters)} chapter file(s) to {tts_dir}")
        _print_chapters(chapters)

        audiobook_path = book_dir / "audiobook.md"
        audiobook_path.write_text(
            "\n\n".join(f"# {c.title}\n\n{c.text}" for c in chapters) + "\n", encoding="utf-8"
        )
        print(f"    wrote {audiobook_path} ({len(chapters)} chapters, one # heading each)")
    else:
        print("[3/3] skipped (--no-tts)")
        _print_outline(full_md)

    print(f"done: {book_dir}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="book2md", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_convert = sub.add_parser("convert", help="Convert a PDF into Markdown (+ optional TTS text)")
    p_convert.add_argument("pdf", type=Path, help="Path to the input PDF")
    p_convert.add_argument("--lang", choices=["en", "ko"], default=None, help="OCR language hint")
    p_convert.add_argument("--tts", dest="tts", action="store_true", default=None)
    p_convert.add_argument("--no-tts", dest="tts", action="store_false")
    p_convert.add_argument("--out", type=Path, default=Path("data/output"), help="Output root dir")
    p_convert.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Also print marker's heading outline, which the TOC split otherwise hides as noise",
    )
    p_convert.add_argument(
        "--no-repair",
        dest="repair",
        action="store_false",
        default=True,
        help=(
            "Keep marker's output as-is, dropped text included. Recovery from the PDF's text "
            "layer is otherwise on"
        ),
    )
    p_convert.add_argument(
        "--split",
        choices=["toc", "heading"],
        default="toc",
        help=(
            "How to find chapter boundaries: 'toc' uses the book's linked table of contents "
            "and falls back to headings if there isn't one; 'heading' forces the heading split"
        ),
    )
    p_convert.add_argument(
        "--chapter-level",
        type=int,
        default=1,
        help="Heading level treated as a chapter boundary (heading split only)",
    )
    p_convert.add_argument(
        "--min-chapter-words",
        type=int,
        default=100,
        help="Chapters shorter than this are merged into the next one (filters TOC/cover noise)",
    )
    p_convert.add_argument(
        "--pages",
        type=str,
        default=None,
        help=(
            "Convert only these pages, 0-indexed (marker's own syntax): a single page '12', "
            "a range '5-10', or a comma-separated mix '0,5-10,20'. Output goes to a "
            "pages_<range>/ subfolder so it won't overwrite a full-book conversion."
        ),
    )

    args = parser.parse_args()

    if args.command == "convert":
        try:
            convert(
                args.pdf,
                args.out,
                lang=args.lang,
                tts=args.tts,
                chapter_level=args.chapter_level,
                min_chapter_words=args.min_chapter_words,
                page_range=args.pages,
                split=args.split,
                repair_dropped_text=args.repair,
                verbose=args.verbose,
            )
        except (MarkerNotFoundError, MarkerExtractionError) as e:
            print(f"error: {e}", file=sys.stderr)
            raise SystemExit(1) from e


if __name__ == "__main__":
    main()
