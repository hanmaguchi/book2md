"""Markdown -> plain narration text, chunked by chapter, for pasting into rainvoice's Narrate tab.

Known limitation: inline `$...$` math stripping can misfire on currency (e.g. "$5"). Books in the
target domain (fiction/non-fiction, not math texts) rarely mix the two; revisit if that changes.
"""

import re
from dataclasses import dataclass

from book2md.postprocess import collapse_blank_lines, dehyphenate

_FOOTNOTE_DEF_RE = re.compile(r"^\[\^[^\]]+\]:.*$", re.MULTILINE)
_FOOTNOTE_REF_RE = re.compile(r"\[\^[^\]]+\]")
_MATH_BLOCK_RE = re.compile(r"\$\$.*?\$\$", re.DOTALL)
_MATH_INLINE_RE = re.compile(r"\$[^$\n]+\$")
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$", re.MULTILINE)
_HEADING_MARK_RE = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*|__([^_]+)__")
_ITALIC_RE = re.compile(r"\*([^*]+)\*|_([^_]+)_")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_CODE_FENCE_RE = re.compile(r"^```.*$", re.MULTILINE)
_BLOCKQUOTE_RE = re.compile(r"^>\s?", re.MULTILINE)
_LIST_MARKER_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+", re.MULTILINE)
_SLUG_RE = re.compile(r"[^a-z0-9가-힣]+")


def slugify(text: str, fallback: str = "chapter") -> str:
    slug = _SLUG_RE.sub("-", text.strip().lower()).strip("-")
    return slug or fallback


def strip_markdown_to_text(body_md: str) -> str:
    text = body_md
    text = _FOOTNOTE_DEF_RE.sub("", text)
    text = _FOOTNOTE_REF_RE.sub("", text)
    text = _MATH_BLOCK_RE.sub("", text)
    text = _MATH_INLINE_RE.sub("", text)
    text = _IMAGE_RE.sub("", text)
    text = _LINK_RE.sub(r"\1", text)
    text = _TABLE_ROW_RE.sub("", text)
    text = _CODE_FENCE_RE.sub("", text)
    text = _HEADING_MARK_RE.sub("", text)
    text = _BOLD_RE.sub(lambda m: m.group(1) or m.group(2), text)
    text = _ITALIC_RE.sub(lambda m: m.group(1) or m.group(2), text)
    text = _INLINE_CODE_RE.sub(r"\1", text)
    text = _BLOCKQUOTE_RE.sub("", text)
    text = _LIST_MARKER_RE.sub("", text)
    text = collapse_blank_lines(dehyphenate(text))
    return text.strip()


@dataclass
class Chapter:
    slug: str
    title: str
    text: str


def split_chapters(md_text: str, level: int = 1) -> list[tuple[str, str]]:
    """Split on headings of exactly `level`. Returns [(title, body_md), ...].

    Content before the first such heading (front matter) is kept as a leading
    chapter titled "intro" if non-empty.
    """
    marker = "#" * level
    heading_re = re.compile(rf"^{marker}\s+(.*)$", re.MULTILINE)
    matches = list(heading_re.finditer(md_text))
    if not matches:
        return [("full", md_text)]

    chapters: list[tuple[str, str]] = []
    intro = md_text[: matches[0].start()].strip()
    if intro:
        chapters.append(("intro", intro))

    for i, m in enumerate(matches):
        title = m.group(1).strip()
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(md_text)
        chapters.append((title, md_text[start:end]))

    return chapters


def markdown_to_tts_chapters(md_text: str, chapter_level: int = 1) -> list[Chapter]:
    chapters = []
    seen_slugs: dict[str, int] = {}
    for title, body_md in split_chapters(md_text, chapter_level):
        text = strip_markdown_to_text(body_md)
        if not text:
            continue
        slug = slugify(title)
        seen_slugs[slug] = seen_slugs.get(slug, 0) + 1
        if seen_slugs[slug] > 1:
            slug = f"{slug}-{seen_slugs[slug]}"
        chapters.append(Chapter(slug=slug, title=title, text=text))
    return chapters


def merge_short_chapters(chapters: list[Chapter], min_words: int = 100) -> list[Chapter]:
    """Fold chapters shorter than `min_words` into the chapter that follows them.

    Layout-based heading detection (marker's `--mode fast`) tends to misfire on real books: a
    table-of-contents entry, a duplicated cover page, or a chapter title split across several
    heading lines each become their own "chapter" with little or no body text. Real chapter
    bodies and this kind of noise land in very different word-count ranges in practice (checked
    against a real 242-page book: noise chunks were 1-80 words, real chapters 250-4700+), so a
    single word-count floor is enough to fold the noise into its neighbor without needing to
    special-case TOC/cover-page patterns.
    """
    if not chapters:
        return chapters

    merged: list[Chapter] = []
    pending: Chapter | None = None
    for ch in chapters:
        if pending is not None:
            ch = Chapter(slug=ch.slug, title=ch.title, text=f"{pending.text}\n\n{ch.text}".strip())
            pending = None
        if len(ch.text.split()) < min_words:
            pending = ch
        else:
            merged.append(ch)

    if pending is not None:
        if merged:
            last = merged[-1]
            merged[-1] = Chapter(
                slug=last.slug, title=last.title, text=f"{last.text}\n\n{pending.text}".strip()
            )
        else:
            merged.append(pending)

    return merged
