r"""Recover text that marker's layout pass dropped, using the PDF's own text layer.

marker (`--mode fast`) silently drops the last text block of some pages: verified on a 242-page
text-layer PDF, 7 lines vanished and all 7 were the final line of their page. `--mode balanced` is
worse on the same pages - it logs "Layout inference failed ... leaving page empty" and drops the
whole page - so `fast` plus this repair is the working combination on this machine.

The PDF's text layer still has every line, so the dropped text is recoverable, and the position is
too: a dropped line's predecessor on the same PDF page pins where it belongs. Text is only
reinserted when that predecessor occurs exactly once in the Markdown, so a repair never guesses.

Scanned PDFs have no text layer to compare against; there the check finds nothing and says so.
"""

import re
import unicodedata
from pathlib import Path

import pypdfium2 as pdfium

# Below this many comparable characters a line is page furniture (folios, running heads) or a
# fragment split across a page break, and matching it would be noise rather than signal. Calibrated
# on Latin text; a Korean or Han line carries more per character, so the same floor is stricter
# there and may let a short dropped line through. Revisit against a real Korean book.
_MIN_CHARS = 25
# `\W` is Unicode-aware, so letters of any script survive; an `a-z0-9` allowlist would reduce a
# Korean or Han line to nothing, putting it under _MIN_CHARS and taking it out of the comparison
# entirely - the whole check would then pass silently over a book it cannot read. `_` is stripped
# alongside, since `\w` keeps it and Markdown uses it for emphasis.
_COMPARABLE_RE = re.compile(r"[\W_]+")
_QUOTES = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "￾": "", "﻿": ""})
# Markup that carries text the PDF has no counterpart for: an anchor target inside a line
# (`[... one-in](#page-143-0)five ...`) would otherwise read as a difference in the prose itself.
_MARKUP_RE = re.compile(r"!\[[^\]]*\]\([^)]*\)|</?[a-zA-Z][^>\n]*>")
_LINK_RE = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def _comparable(text: str) -> str:
    """Reduce text to what survives both extractors: letters and digits of any script, lowercased.

    marker rewraps lines, joins hyphenated words, escapes punctuation, and wraps spans in links;
    the PDF text layer does none of that. Dropping all of it makes the two directly comparable.
    """
    text = text.translate(_QUOTES)
    text = _MARKUP_RE.sub("", text)
    text = _LINK_RE.sub(r"\1", text)
    text = re.sub(r"\\(.)", r"\1", text)
    # NFKC folds the compatibility forms the two extractors can disagree on: an endnote marker is
    # a superscript digit in one and a plain one in the other, and an accent may be composed or
    # combining. Without it those read as differences in the prose.
    text = unicodedata.normalize("NFKC", text)
    return _COMPARABLE_RE.sub("", text.lower())


def _page_lines(pdf_path: Path) -> list[list[str]]:
    pdf = pdfium.PdfDocument(str(pdf_path))
    pages = (page.get_textpage().get_text_range() for page in pdf)
    return [[line.strip() for line in text.split("\r\n") if line.strip()] for text in pages]


def _as_markdown(line: str) -> str:
    """Escape the line the way marker would have, so downstream rules see consistent input.

    `$` matters: the TTS pass treats an unescaped `$...$` pair as inline math and deletes what is
    between them, so an unescaped currency figure here would eat text later.
    """
    return line.replace("\\", "\\\\").replace("$", r"\$")


def find_missing(pdf_path: Path, md_text: str) -> list[tuple[int, str, list[str]]]:
    """Return [(page, predecessor_line, dropped_lines), ...] for text absent from `md_text`.

    Consecutive dropped lines are grouped so they can be reinserted as one block in page order.
    """
    comparable_md = _comparable(md_text)
    groups: list[tuple[int, str, list[str]]] = []

    for page_no, lines in enumerate(_page_lines(pdf_path)):
        dropped = {
            i
            for i, line in enumerate(lines)
            if len(_comparable(line)) >= _MIN_CHARS and _comparable(line) not in comparable_md
        }
        for i in sorted(dropped):
            if i - 1 in dropped:
                groups[-1][2].append(lines[i])
            elif i > 0:
                groups.append((page_no, lines[i - 1], [lines[i]]))
            else:
                # Nothing on this page precedes it, so there is no anchor to place it after.
                groups.append((page_no, "", [lines[i]]))

    return groups


def repair(pdf_path: Path, md_text: str) -> tuple[str, list[str], list[str]]:
    """Reinsert text `md_text` is missing relative to `pdf_path`.

    Returns (markdown, recovered, unplaced). `unplaced` holds text that was found missing but whose
    position could not be pinned down - it is reported rather than dropped in somewhere plausible.
    """
    paragraphs = re.split(r"\n\s*\n", md_text)
    recovered: list[str] = []
    unplaced: list[str] = []

    for _, predecessor, dropped in find_missing(pdf_path, md_text):
        key = _comparable(predecessor)
        hits = [i for i, p in enumerate(paragraphs) if key and key in _comparable(p)]
        if len(hits) != 1:
            unplaced.extend(dropped)
            continue
        block = "\n".join(_as_markdown(line) for line in dropped)
        paragraphs.insert(hits[0] + 1, block)
        recovered.extend(dropped)

    return "\n\n".join(paragraphs), recovered, unplaced


def has_text_layer(pdf_path: Path) -> bool:
    """False for a scanned PDF, where there is no extractable text to compare against."""
    return sum(len(_comparable(line)) for lines in _page_lines(pdf_path) for line in lines) > 500
