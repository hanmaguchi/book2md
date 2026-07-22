"""Cleanup pass applied to marker's raw Markdown output before it's saved as full.md."""

import re

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$", re.MULTILINE)
_DEHYPHENATE_RE = re.compile(r"(\w)-\n(\w)")
_BLANK_LINES_RE = re.compile(r"\n{3,}")


def dehyphenate(text: str) -> str:
    """Join words split across a line break with a trailing hyphen (justified-text PDF artifact)."""
    return _DEHYPHENATE_RE.sub(r"\1\2", text)


def collapse_blank_lines(text: str) -> str:
    return _BLANK_LINES_RE.sub("\n\n", text)


def clean_markdown(text: str) -> str:
    return collapse_blank_lines(dehyphenate(text)).strip() + "\n"


def extract_heading_outline(text: str) -> list[tuple[int, str]]:
    """Return [(level, title), ...] for a quick terminal spot-check of detected structure."""
    return [(len(hashes), title.strip()) for hashes, title in _HEADING_RE.findall(text)]
