import argparse
import shutil
import sys
from pathlib import Path

from book2md.extract import MarkerExtractionError, MarkerNotFoundError, extract_pdf
from book2md.postprocess import clean_markdown, extract_heading_outline
from book2md.tts_text import markdown_to_tts_chapters, merge_short_chapters, slugify


def _default_tts(lang: str | None) -> bool:
    return lang == "en"


def convert(
    pdf_path: Path,
    out_root: Path,
    lang: str | None,
    tts: bool | None,
    chapter_level: int,
    min_chapter_words: int,
) -> None:
    if not pdf_path.exists():
        print(f"error: no such file: {pdf_path}", file=sys.stderr)
        raise SystemExit(1)

    if tts is None:
        tts = _default_tts(lang)

    book_slug = slugify(pdf_path.stem, fallback="book")
    book_dir = out_root / book_slug
    marker_out_dir = book_dir / "_marker"

    print(f"[1/3] extracting with marker-pdf (lang={lang or 'auto'}) ...")
    raw_md_path = extract_pdf(pdf_path, marker_out_dir, lang)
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
        print(f"[3/3] splitting into TTS chapters (heading level {chapter_level}) ...")
        chapters = markdown_to_tts_chapters(full_md, chapter_level)
        raw_count = len(chapters)
        chapters = merge_short_chapters(chapters, min_chapter_words)
        if len(chapters) != raw_count:
            print(
                f"    merged {raw_count - len(chapters)} short chapter(s) "
                f"(< {min_chapter_words} words, likely TOC/cover noise) into their neighbor"
            )
        tts_dir = book_dir / "tts"
        tts_dir.mkdir(parents=True, exist_ok=True)
        for i, chapter in enumerate(chapters, start=1):
            out_path = tts_dir / f"{i:02d}_{chapter.slug}.txt"
            out_path.write_text(chapter.text, encoding="utf-8")
        print(f"    wrote {len(chapters)} chapter file(s) to {tts_dir}")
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
        "--chapter-level", type=int, default=1, help="Heading level treated as a chapter boundary"
    )
    p_convert.add_argument(
        "--min-chapter-words",
        type=int,
        default=100,
        help="Chapters shorter than this are merged into the next one (filters TOC/cover noise)",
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
            )
        except (MarkerNotFoundError, MarkerExtractionError) as e:
            print(f"error: {e}", file=sys.stderr)
            raise SystemExit(1) from e


if __name__ == "__main__":
    main()
