r"""Markdown -> plain narration text, chunked by chapter, for pasting into rainvoice's Narrate tab.

Currency and math both use `$`, but marker escapes literal currency as `\$`, so the two are
distinguishable: only unescaped `$...$` is treated as math, and escapes are unwound at the end.
"""

import re
from dataclasses import dataclass, replace

from book2md.postprocess import collapse_blank_lines, dehyphenate

_FOOTNOTE_DEF_RE = re.compile(r"^\[\^[^\]]+\]:.*$", re.MULTILINE)
_FOOTNOTE_REF_RE = re.compile(r"\[\^[^\]]+\]")
_MATH_BLOCK_RE = re.compile(r"\$\$.*?\$\$", re.DOTALL)
# marker escapes literal currency as `\$`, which is exactly what tells it apart from a math
# delimiter -- so only an unescaped pair opens and closes inline math.
_MATH_INLINE_RE = re.compile(r"(?<!\\)\$[^$\n]*(?<!\\)\$")
# `\\{1,2}` because marker double-escapes currency inside link text (`\\$14 Million`).
_MD_ESCAPE_RE = re.compile(r"\\{1,2}([\\`*_{}\[\]()#+\-.!$&<>~|])")
_IMAGE_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)")
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]*\)")
_TABLE_ROW_RE = re.compile(r"^\s*\|.*\|\s*$", re.MULTILINE)
# A row of nothing but pipes, dashes and alignment colons: the header rule, which carries no text.
# Stripped like any other row, but it must not be counted as content the reader lost.
_TABLE_RULE_RE = re.compile(r"^\s*\|[\s:|-]*\|\s*$")
_HEADING_MARK_RE = re.compile(r"^#{1,6}\s+", re.MULTILINE)
_BOLD_RE = re.compile(r"\*\*([^*]+)\*\*|__([^_]+)__")
_ITALIC_RE = re.compile(r"\*([^*]+)\*|_([^_]+)_")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_CODE_FENCE_RE = re.compile(r"^```.*$", re.MULTILINE)
_BLOCKQUOTE_RE = re.compile(r"^>\s?", re.MULTILINE)
# `[ \t]`, not `\s`, on both sides: `\s` matches newlines, so the marker swallowed the blank line
# around it. A number alone on a line took the paragraph break after it (gluing two paragraphs into
# one), and a list took the break before it (gluing its lead-in sentence to the first item). Both
# read as a missing pause in narration.
_LIST_MARKER_RE = re.compile(r"^[ \t]*(?:[-*+]|\d+\.)[ \t]+", re.MULTILINE)
# marker emits page anchors as raw HTML (`<span id="page-51-0"></span>`); TTS must not read them.
_HTML_TAG_RE = re.compile(r"</?[a-zA-Z][^>\n]*>")
_HRULE_RE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$", re.MULTILINE)
_NORM_RE = re.compile(r"[^a-z0-9가-힣]+")
_LEADING_NUMBER_RE = re.compile(r"^\s*\d+\s*[.:)]\s*")
_SLUG_RE = re.compile(r"[^a-z0-9가-힣]+")
_TOC_ENTRY_RE = re.compile(r"^\s*(?:#{1,6}\s+)?\**\s*\[([^\]]+)\]\(#(page-\d+-\d+)\)([^\[\]]*)$")
_HEADING_ONLY_RE = re.compile(r"^\s*#{1,6}\s+\S")
# A chapter number alone on a line, however marker decorated it: "# 4.", "**6.**", "17."
_BARE_NUMBER_RE = re.compile(r"^\s*(?:#{1,6}\s*)?[*_]{0,2}\d{1,3}\s*[.:)]?[*_]{0,2}\s*$")


# Titles `split_chapters` invents for text that has no heading of its own. Nothing printed them,
# so there is no title block to remove and nothing to report when one isn't found. Defined here
# rather than written out at both ends: the producer below and the consumer in
# `chapters_from_sections` would otherwise agree only by spelling.
_INTRO_TITLE = "intro"
_FULL_TITLE = "full"
_SYNTHETIC_TITLES = frozenset({_INTRO_TITLE, _FULL_TITLE})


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
    text = _HTML_TAG_RE.sub("", text)
    text = _LINK_RE.sub(r"\1", text)
    text = _TABLE_ROW_RE.sub("", text)
    text = _CODE_FENCE_RE.sub("", text)
    text = _HEADING_MARK_RE.sub("", text)
    text = _BOLD_RE.sub(lambda m: m.group(1) or m.group(2), text)
    text = _ITALIC_RE.sub(lambda m: m.group(1) or m.group(2), text)
    text = _INLINE_CODE_RE.sub(r"\1", text)
    text = _BLOCKQUOTE_RE.sub("", text)
    text = _LIST_MARKER_RE.sub("", text)
    text = _HRULE_RE.sub("", text)
    # Last, so escapes still shield literal `$`/`*`/`_` from the rules above.
    text = _MD_ESCAPE_RE.sub(r"\1", text)
    text = collapse_blank_lines(dehyphenate(text))
    return text.strip()


@dataclass
class Chapter:
    slug: str
    title: str
    text: str
    # False when the chapter's own rendering of its title couldn't be located and removed, so
    # `text` still opens with some version of it (see _strip_title_block).
    title_stripped: bool = True


def _clean_title(text: str) -> str:
    """Titles are written into the TTS text and narrated, so markdown emphasis has to go.

    Emphasis around a title is routinely unbalanced in marker's output (a TOC entry wrapping onto
    a second line leaves a stray `**`), so drop the marks outright rather than unwrap pairs.
    """
    return re.sub(r"\s+", " ", text.replace("*", "").replace("`", "").replace("#", "")).strip()


def split_chapters(md_text: str, level: int = 1) -> list[tuple[str, str]]:
    """Split on headings of exactly `level`. Returns [(title, body_md), ...].

    Content before the first such heading (front matter) is kept as a leading
    chapter titled "intro" if non-empty.
    """
    marker = "#" * level
    heading_re = re.compile(rf"^{marker}\s+(.*)$", re.MULTILINE)
    matches = list(heading_re.finditer(md_text))
    if not matches:
        return [(_FULL_TITLE, md_text)]

    chapters: list[tuple[str, str]] = []
    intro = md_text[: matches[0].start()].strip()
    if intro:
        chapters.append((_INTRO_TITLE, intro))

    for i, m in enumerate(matches):
        title = _clean_title(m.group(1))
        start = m.start()
        end = matches[i + 1].start() if i + 1 < len(matches) else len(md_text)
        chapters.append((title, md_text[start:end]))

    return chapters


def _find_toc(
    lines: list[str], max_gap: int = 3, min_entries: int = 5
) -> tuple[list[tuple[str, str]], int]:
    """First tight cluster of standalone `[title](#page-N-M)` lines — the table of contents.

    Endnote citations have the same shape, so a lone match means nothing; only a run of them
    spaced no more than `max_gap` lines apart is a TOC. The first such run wins, since the TOC
    precedes the body.

    Returns (entries, line index just past the cluster). The caller needs that index to search
    for anchors below the TOC, and only the cluster itself knows where it ended: endnotes cite
    the same anchors further down, so looking the last one up again finds the wrong line.
    """
    cluster: list[tuple[int, str, str]] = []
    for i, line in enumerate(lines):
        m = _TOC_ENTRY_RE.match(line)
        if not m:
            continue
        if cluster and i - cluster[-1][0] > max_gap:
            if len(cluster) >= min_entries:
                break
            cluster = []
        cluster.append((i, _clean_title(f"{m.group(1)} {m.group(3)}"), m.group(2)))
    if len(cluster) < min_entries:
        return [], 0
    return [(title, anchor) for _, title, anchor in cluster], cluster[-1][0] + 1


def dropped_table_rows(sections: list[tuple[str, str]]) -> tuple[int, int]:
    """(rows, characters) that the TTS pass deletes as table markup.

    Reading a table aloud is meaningless, so dropping it is right - but in a technical book it can
    be several percent of the text, which the caller should be able to say out loud.
    """
    rows = [
        stripped
        for _, body in sections
        for row in _TABLE_ROW_RE.findall(body)
        if (stripped := row.strip()) and not _TABLE_RULE_RE.match(stripped)
    ]
    return len(rows), sum(len(row) for row in rows)


def split_chapters_by_toc(
    md_text: str, unresolved: list[str] | None = None
) -> list[tuple[str, str]] | None:
    """Split on the book's own linked table of contents. Returns None if there isn't one.

    marker's heading levels come from font-size layout guesses and are not consistent within a
    book (real chapters land on h1/h2/h3 interchangeably, and in-chapter subheadings land on h1),
    so splitting by level produces both false chapters and split-in-half titles. When the PDF has
    a linked TOC, its `[title](#page-N-0)` entries resolve to `<span id="page-N-0">` anchors in
    the body and give an exact, book-authored chapter map instead.

    Titles whose anchor is missing from the body are appended to `unresolved` if given. Such a
    chapter loses its own boundary and its text is absorbed by the chapter before it, so the
    caller should say so rather than let a chapter quietly disappear.
    """
    lines = md_text.split("\n")
    toc, toc_end = _find_toc(lines)
    if not toc:
        return None

    # Search for anchors only after the TOC so a TOC entry can't match its own line.
    body_offset = sum(len(line) + 1 for line in lines[:toc_end])
    body = md_text[body_offset:]

    starts: list[tuple[int, str]] = []
    for title, anchor in toc:
        m = re.search(rf'<span id="{re.escape(anchor)}"\s*>', body)
        if m:
            starts.append((m.start(), title))
        elif unresolved is not None:
            unresolved.append(title)
    if not starts:
        return None
    starts.sort()

    sections: list[tuple[str, str]] = []
    for i, (pos, title) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(body)
        sections.append((title, _trim_dangling_heading(body[pos:end])))
    return sections


def _trim_dangling_heading(section: str) -> str:
    """Drop the next chapter's opening lines that sit before its own anchor.

    A chapter's printed number precedes the page anchor, so it lands at the end of the chapter
    before it. marker renders it either as a heading ("# 4.") or as a plain bold paragraph
    ("**6.**") depending on the page's layout, so both have to go - the number is already part of
    the title we write from the table of contents.
    """
    lines = section.rstrip().split("\n")
    while lines and (
        not lines[-1].strip()
        or _HEADING_ONLY_RE.match(lines[-1])
        or _BARE_NUMBER_RE.match(lines[-1])
    ):
        lines.pop()
    return "\n".join(lines).strip()


def _norm(text: str) -> str:
    return _NORM_RE.sub("", text.lower())


def _strip_title_block(section: str, title: str, max_lines: int = 6) -> tuple[str, bool]:
    """Remove the chapter's own rendering of its title from the top of `section`.

    marker spreads a title over however many lines and heading levels the PDF's layout suggests
    ("# 19." + "# All" + "# Together" + "# Now", or four bold lines with no heading at all), so
    there is no one line to drop. What we do have is the expected title, so consume leading lines
    until what they spell out matches it. Callers write the known-good title back on top; without
    this the title would be narrated twice, in marker's mangled form.

    Returns (section, stripped). On no match the section is returned untouched — a title read
    twice is a better failure than body text silently eaten.
    """
    lines = section.split("\n")
    targets = {_norm(title), _norm(_LEADING_NUMBER_RE.sub("", title))}
    acc = ""
    seen = 0
    for i, line in enumerate(lines):
        stripped = _HTML_TAG_RE.sub("", line).strip()
        if not stripped or _HRULE_RE.match(stripped):
            continue
        seen += 1
        if seen > max_lines:
            break
        acc += _norm(stripped)
        if acc in targets:
            return "\n".join(lines[i + 1 :]).strip(), True
        if not any(t.startswith(acc) for t in targets):
            break
    return section.strip(), False


def chapters_from_sections(sections: list[tuple[str, str]]) -> list[Chapter]:
    chapters = []
    seen_slugs: dict[str, int] = {}
    for title, body_md in sections:
        if title in _SYNTHETIC_TITLES:
            stripped = True
        else:
            body_md, stripped = _strip_title_block(body_md, title)
        text = strip_markdown_to_text(body_md)
        if not text:
            continue
        slug = slugify(title)
        seen_slugs[slug] = seen_slugs.get(slug, 0) + 1
        if seen_slugs[slug] > 1:
            slug = f"{slug}-{seen_slugs[slug]}"
        chapters.append(Chapter(slug=slug, title=title, text=text, title_stripped=stripped))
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
            # `replace` rather than a fresh Chapter, so a merge can never silently reset a field.
            # The merged text holds both bodies, so it is only title-clean if both were.
            ch = replace(
                ch,
                text=f"{pending.text}\n\n{ch.text}".strip(),
                title_stripped=ch.title_stripped and pending.title_stripped,
            )
            pending = None
        if len(ch.text.split()) < min_words:
            pending = ch
        else:
            merged.append(ch)

    if pending is not None:
        if merged:
            last = merged[-1]
            merged[-1] = replace(
                last,
                text=f"{last.text}\n\n{pending.text}".strip(),
                title_stripped=last.title_stripped and pending.title_stripped,
            )
        else:
            merged.append(pending)

    return merged
