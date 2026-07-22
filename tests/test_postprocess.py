from book2md.postprocess import (
    clean_markdown,
    collapse_blank_lines,
    dehyphenate,
    extract_heading_outline,
)


def test_dehyphenate_joins_split_word():
    assert dehyphenate("a hyphen-\nated word") == "a hyphenated word"


def test_dehyphenate_leaves_normal_hyphen_alone():
    assert dehyphenate("a well-known fact") == "a well-known fact"


def test_collapse_blank_lines():
    assert collapse_blank_lines("a\n\n\n\nb") == "a\n\nb"


def test_clean_markdown_strips_and_trails_newline():
    assert clean_markdown("  \n\ntext\n\n\n\n  ") == "text\n"


def test_extract_heading_outline():
    md = "# Title\n\ntext\n\n## Chapter One\n\nmore\n\n### Sub\n"
    assert extract_heading_outline(md) == [
        (1, "Title"),
        (2, "Chapter One"),
        (3, "Sub"),
    ]
