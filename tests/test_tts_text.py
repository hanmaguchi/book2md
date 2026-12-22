from book2md.tts_text import (
    Chapter,
    chapters_from_sections,
    dropped_table_rows,
    merge_short_chapters,
    slugify,
    split_chapters,
    split_chapters_by_toc,
    strip_markdown_to_text,
)


def _book_with_toc(toc_lines: str, body: str) -> str:
    return f"cover page\n\n{toc_lines}\n\n{body}"


def test_slugify_basic():
    assert slugify("Chapter One: A New Hope!") == "chapter-one-a-new-hope"


def test_slugify_korean():
    assert slugify("1장 시작") == "1장-시작"


def test_slugify_empty_falls_back():
    assert slugify("!!!", fallback="chapter") == "chapter"


def test_split_chapters_by_level():
    md = "# Book Title\n\nintro text\n\n## Chapter One\n\nbody one\n\n## Chapter Two\n\nbody two\n"
    chapters = split_chapters(md, level=2)
    titles = [t for t, _ in chapters]
    assert titles == ["intro", "Chapter One", "Chapter Two"]


def test_split_chapters_no_matching_level_falls_back_to_full():
    md = "## Chapter One\n\nbody\n"
    assert split_chapters(md, level=1) == [("full", md)]


def test_split_chapters_keeps_front_matter_as_intro():
    md = "some preface\n\n## Chapter One\n\nbody\n"
    chapters = split_chapters(md, level=2)
    assert chapters[0][0] == "intro"
    assert chapters[1][0] == "Chapter One"


TOC_5 = "\n\n".join(
    [
        "**[Introduction](#page-1-0)**",
        "## **[1. One](#page-2-0)**",
        "# **[2. Two](#page-3-0)**",
        "### **[3. Three](#page-4-0)**",
        "**[Endnotes](#page-5-0)**",
    ]
)
BODY_5 = "\n\n".join(
    [
        '<span id="page-1-0"></span>',
        "# INTRODUCTION",
        "intro body",
        '<span id="page-2-0"></span>',
        "## One",
        "body one",
        '<span id="page-3-0"></span>',
        "# Two",
        "body two",
        '<span id="page-4-0"></span>',
        "### Three",
        "body three",
        '<span id="page-5-0"></span>',
        "## Endnotes",
        "notes",
    ]
)


def test_split_by_toc_uses_toc_titles_not_heading_levels():
    sections = split_chapters_by_toc(_book_with_toc(TOC_5, BODY_5))
    assert [t for t, _ in sections] == ["Introduction", "1. One", "2. Two", "3. Three", "Endnotes"]
    assert "body two" in dict(sections)["2. Two"]
    assert "body two" not in dict(sections)["1. One"]


def test_split_by_toc_drops_front_matter():
    sections = split_chapters_by_toc(_book_with_toc(TOC_5, BODY_5))
    assert "cover page" not in "".join(body for _, body in sections)


def test_split_by_toc_returns_none_without_toc():
    assert split_chapters_by_toc("# Chapter One\n\nbody\n") is None


def test_split_by_toc_ignores_scattered_endnote_links():
    md = "# Ch\n\nbody\n\n" + "\n\nfiller\n\n".join(
        f'[{i} Some citation.](#page-{i}-0)\n\n<span id="page-{i}-0"></span>' for i in range(1, 8)
    )
    assert split_chapters_by_toc(md) is None


def test_split_by_toc_joins_wrapped_title():
    toc = TOC_5.replace("**[2. Two](#page-3-0)**", "**[2. A Very Long](#page-3-0) Wrapped Title**")
    sections = split_chapters_by_toc(_book_with_toc(toc, BODY_5))
    assert [t for t, _ in sections][2] == "2. A Very Long Wrapped Title"


def test_split_by_toc_trims_dangling_chapter_number():
    body = BODY_5.replace('<span id="page-3-0"></span>', '# 2.\n\n<span id="page-3-0"></span>')
    sections = dict(split_chapters_by_toc(_book_with_toc(TOC_5, body)))
    assert not sections["1. One"].endswith("2.")
    assert sections["1. One"].endswith("body one")


def test_split_by_toc_trims_dangling_bold_chapter_number():
    body = BODY_5.replace('<span id="page-3-0"></span>', '**2.**\n\n<span id="page-3-0"></span>')
    sections = dict(split_chapters_by_toc(_book_with_toc(TOC_5, body)))
    assert sections["1. One"].endswith("body one")


def test_split_by_toc_keeps_a_trailing_year():
    body = BODY_5.replace('<span id="page-3-0"></span>', '1945.\n\n<span id="page-3-0"></span>')
    sections = dict(split_chapters_by_toc(_book_with_toc(TOC_5, body)))
    assert sections["1. One"].endswith("1945.")


def test_split_chapters_strips_emphasis_from_titles():
    md = "# **An A-Mazing Way**\n\na\n\n# *A Discussion* Later\n\nb\n"
    assert [t for t, _ in split_chapters(md, level=1)] == [
        "An A-Mazing Way",
        "A Discussion Later",
    ]


def test_split_by_toc_reports_entries_whose_anchor_is_missing():
    body = BODY_5.replace('<span id="page-3-0"></span>\n\n', "")
    unresolved: list[str] = []
    sections = split_chapters_by_toc(_book_with_toc(TOC_5, body), unresolved)
    assert unresolved == ["2. Two"]
    assert [t for t, _ in sections] == ["Introduction", "1. One", "3. Three", "Endnotes"]
    # the orphaned text is still there, absorbed by the chapter before it
    assert "body two" in dict(sections)["1. One"]


def test_dropped_table_rows_counts_what_the_tts_pass_deletes():
    sections = [("Ch", "text\n\n| a | b |\n| 1 | 2 |\n\nmore")]
    assert dropped_table_rows(sections) == (2, len("| a | b |") + len("| 1 | 2 |"))


def test_dropped_table_rows_is_zero_without_tables():
    assert dropped_table_rows([("Ch", "just prose")]) == (0, 0)


def test_chapters_drop_the_printed_title_block():
    sections = split_chapters_by_toc(_book_with_toc(TOC_5, BODY_5))
    chapters = chapters_from_sections(sections)
    assert all(c.title_stripped for c in chapters)
    assert chapters[1].title == "1. One"
    assert chapters[1].text == "body one"


def test_chapters_drop_a_title_split_across_lines():
    body = BODY_5.replace("### Three", "# 3.\n\n# Thr\n\n# ee")
    chapters = chapters_from_sections(split_chapters_by_toc(_book_with_toc(TOC_5, body)))
    assert chapters[3].text == "body three"


def test_chapters_keep_body_when_title_never_printed():
    body = BODY_5.replace("## One\n\n", "")
    chapters = chapters_from_sections(split_chapters_by_toc(_book_with_toc(TOC_5, body)))
    assert chapters[1].title_stripped is False
    assert chapters[1].text == "body one"


def test_strip_markdown_keeps_escaped_currency_and_the_text_between_it():
    md = r"He paid \$5 for it and sold it for \$9 later."
    assert strip_markdown_to_text(md) == "He paid $5 for it and sold it for $9 later."


def test_strip_markdown_unescapes_other_markdown_escapes():
    assert strip_markdown_to_text(r"a \(January 2020\) note") == "a (January 2020) note"


def test_strip_markdown_still_removes_real_inline_math():
    assert strip_markdown_to_text("Formula $E=mc^2$ here.") == "Formula  here."


def test_strip_markdown_removes_horizontal_rules():
    assert strip_markdown_to_text("epigraph\n\n---\n\nbody") == "epigraph\n\nbody"


def test_strip_markdown_removes_html_page_anchors():
    text = strip_markdown_to_text('<span id="page-51-0"></span>\n\nreal body\n')
    assert text == "real body"


def test_strip_markdown_removes_footnotes():
    md = "See the note.[^1]\n\n[^1]: This is a footnote."
    text = strip_markdown_to_text(md)
    assert "footnote" not in text
    assert "[^1]" not in text
    assert "See the note." in text


def test_strip_markdown_removes_math():
    md = "The formula $E=mc^2$ is famous.\n\n$$\\int_0^1 x dx$$\n"
    text = strip_markdown_to_text(md)
    assert "$" not in text
    assert "The formula" in text and "is famous" in text


def test_strip_markdown_removes_images_and_unwraps_links():
    md = "![alt text](img.png)\n\nSee [the site](https://example.com) for more."
    text = strip_markdown_to_text(md)
    assert "![" not in text
    assert "(https://example.com)" not in text
    assert "See the site for more." in text


def test_strip_markdown_removes_table_rows():
    md = "text before\n\n| a | b |\n|---|---|\n| 1 | 2 |\n\ntext after"
    text = strip_markdown_to_text(md)
    assert "|" not in text
    assert "text before" in text and "text after" in text


def test_strip_markdown_unwraps_emphasis_and_code():
    md = "This is **bold**, *italic*, and `code`."
    text = strip_markdown_to_text(md)
    assert text == "This is bold, italic, and code."


def test_strip_markdown_removes_heading_marks_and_list_markers():
    md = "## A Heading\n\n- item one\n- item two\n\n1. first\n2. second\n"
    text = strip_markdown_to_text(md)
    assert "#" not in text
    assert "A Heading" in text
    assert "item one" in text and "first" in text
    assert "- item" not in text


def test_chapters_dedupe_slugs():
    md = "## Repeat\n\na\n\n## Repeat\n\nb\n"
    chapters = chapters_from_sections(split_chapters(md, level=2))
    assert [c.slug for c in chapters] == ["repeat", "repeat-2"]


def _chapter(slug: str, word_count: int) -> Chapter:
    return Chapter(slug=slug, title=slug, text=" ".join(["word"] * word_count))


def test_merge_short_chapters_folds_noise_forward():
    chapters = [_chapter("toc-1", 2), _chapter("toc-2", 3), _chapter("real-chapter", 500)]
    merged = merge_short_chapters(chapters, min_words=100)
    assert len(merged) == 1
    assert merged[0].slug == "real-chapter"
    assert merged[0].text.split().count("word") == 505


def test_merge_short_chapters_keeps_chapters_above_threshold_separate():
    chapters = [_chapter("a", 200), _chapter("b", 300)]
    merged = merge_short_chapters(chapters, min_words=100)
    assert [c.slug for c in merged] == ["a", "b"]


def test_merge_short_chapters_trailing_short_chapter_merges_backward():
    chapters = [_chapter("real-chapter", 500), _chapter("trailing-noise", 5)]
    merged = merge_short_chapters(chapters, min_words=100)
    assert len(merged) == 1
    assert merged[0].slug == "real-chapter"


def test_merge_short_chapters_all_short_keeps_last_as_only_chapter():
    chapters = [_chapter("a", 2), _chapter("b", 3)]
    merged = merge_short_chapters(chapters, min_words=100)
    assert len(merged) == 1
    assert merged[0].slug == "b"


def test_split_by_toc_survives_endnotes_citing_the_last_toc_anchor():
    """Endnotes cite the same anchors, so the TOC's end can't be found by looking one up again."""
    body = f"{BODY_5}\n\n[12 A citation.](#page-5-0)"
    sections = split_chapters_by_toc(_book_with_toc(TOC_5, body))
    assert sections is not None, "a citation below the body must not void the TOC split"
    assert [t for t, _ in sections] == ["Introduction", "1. One", "2. Two", "3. Three", "Endnotes"]


def test_merge_keeps_an_unstripped_title_visible():
    chapters = [
        Chapter(slug="a", title="A", text="x", title_stripped=False),
        Chapter(slug="b", title="B", text=" ".join(["word"] * 200)),
    ]
    assert merge_short_chapters(chapters, min_words=100)[0].title_stripped is False


def test_merge_keeps_clean_chapters_clean():
    chapters = [
        Chapter(slug="a", title="A", text="x"),
        Chapter(slug="b", title="B", text=" ".join(["word"] * 200)),
    ]
    assert merge_short_chapters(chapters, min_words=100)[0].title_stripped is True


def test_invented_front_matter_title_is_not_reported_as_unstripped():
    """`intro` is this module's own label, not a printed title, so there is nothing to strip."""
    chapters = chapters_from_sections(split_chapters("cover text\n\n# One\n\nbody\n", level=1))
    assert [c.title for c in chapters] == ["intro", "One"]
    assert all(c.title_stripped for c in chapters)


def test_dropped_table_rows_ignores_the_header_rule():
    """`|---|---|` is markup with no text in it, so losing it costs the reader nothing."""
    sections = [("Ch", "text\n\n| Year | Debt |\n|---|------|\n| 1945 | x |\n\nmore")]
    rows, chars = dropped_table_rows(sections)
    assert rows == 2
    assert chars == len("| Year | Debt |") + len("| 1945 | x |")


def test_strip_markdown_keeps_the_break_before_a_list():
    """`\\s` after the marker ate the blank line too, running the lead-in into the first item."""
    text = strip_markdown_to_text("Remember a few things.\n\n- alpha\n- beta\n")
    assert text == "Remember a few things.\n\nalpha\nbeta"


def test_strip_markdown_does_not_glue_paragraphs_across_a_bare_number():
    text = strip_markdown_to_text("Paragraph one.\n\n1.\n\nParagraph two.")
    assert "one.\n\n" in text
    assert "one.\nParagraph" not in text


def test_strip_markdown_keeps_a_year_that_stands_alone():
    assert "1929." in strip_markdown_to_text("Before.\n\n1929.\n\nThe crash came.")
