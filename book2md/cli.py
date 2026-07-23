import argparse
import shutil
import sys
from pathlib import Path

from book2md.extract import MarkerExtractionError, MarkerNotFoundError, extract_pdf
from book2md.postprocess import clean_markdown, extract_heading_outline
from book2md.tts_text import (
    chapters_from_sections,
    merge_short_chapters,
    slugify,
    split_chapters,
    split_chapters_by_toc,
)


def _default_tts(lang: str | None) -> bool:
    return lang == "en"


def convert(
    pdf_path: Path,
    out_root: Path,
    lang: str | None,
    tts: bool | None,
    chapter_level: int,
    min_chapter_words: int,
    page_range: str | None = None,
    split: str = "toc",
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
    book_dir.mkdir(parents=True, exist_ok=True)
    full_md_path = book_dir / "full.md"
    full_md_path.write_text(full_md, encoding="utf-8")

    # marker writes extracted images next to the .md file; carry them alongside full.md.
    for img in raw_md_path.parent.glob("*"):
        if img.suffix.lower() in {".png", ".jpg", ".jpeg"}:
            shutil.copy2(img, book_dir / img.name)

    outline = extract_heading_outline(full_md)
    print(f"    detected {len(outline)} headings:")
    for level, title in outline[:40]:
        print(f"      {'  ' * (level - 1)}- (h{level}) {title}")
    if len(outline) > 40:
        print(f"      ... and {len(outline) - 40} more")

    if tts:
        print("[3/3] splitting into TTS chapters ...")
        sections = None if split == "heading" else split_chapters_by_toc(full_md)
        if sections is not None:
            print(
                f"    split on the book's linked table of contents ({len(sections)} entries; "
                "front matter before the first entry is excluded)"
            )
            chapters = chapters_from_sections(sections)
        else:
            if split == "toc":
                print("    no linked table of contents found - falling back to heading split")
            print(f"    split on heading level {chapter_level}")
            chapters = chapters_from_sections(split_chapters(full_md, chapter_level))
            raw_count = len(chapters)
            chapters = merge_short_chapters(chapters, min_chapter_words)
            if len(chapters) != raw_count:
                print(
                    f"    merged {raw_count - len(chapters)} short chapter(s) "
                    f"(< {min_chapter_words} words, likely TOC/cover noise) into their neighbor"
                )
        unstripped = [c.title for c in chapters if not c.title_stripped]
        if sections is not None and unstripped:
            print(
                f"    warning: couldn't locate the printed title in {len(unstripped)} chapter(s) "
                f"- it will be narrated twice: {', '.join(unstripped)}"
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

        audiobook_path = book_dir / "audiobook.md"
        audiobook_path.write_text(
            "\n\n".join(f"# {c.title}\n\n{c.text}" for c in chapters) + "\n", encoding="utf-8"
        )
        print(f"    wrote {audiobook_path} ({len(chapters)} chapters, one # heading each)")
    else:
        print("[3/3] skipped (--no-tts)")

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
                args.lang,
                args.tts,
                args.chapter_level,
                args.min_chapter_words,
                args.pages,
                args.split,
            )
        except (MarkerNotFoundError, MarkerExtractionError) as e:
            print(f"error: {e}", file=sys.stderr)
            raise SystemExit(1) from e


if __name__ == "__main__":
    main()
