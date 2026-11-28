"""Turn PDF word positions into paragraphs in reading order.

The report is a two-column Word document. Reading words by position (left
column, then right column, page by page) gives clean text. Entries that
spill over a column break continue at the top of the next column; joining
them is the job of `cew.entries`, not this module.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import pdfplumber

Word = dict[str, Any]
"""A word as returned by `pdfplumber.Page.extract_words`."""

COLUMN_SPLIT_X = 306.0
"""Points from the left edge; the page is 612 wide, columns start at ~72 and ~324."""

LINE_TOLERANCE = 4.0
"""Words whose tops differ by less than this (points) share a line."""

PARAGRAPH_GAP = 20.0
"""A line-to-line distance (points) above this starts a new paragraph."""

PAGE_NUMBER_X_RANGE = (290.0, 315.0)
"""Horizontal band of the centered page number."""

PAGE_NUMBER_MIN_TOP = 650.0
"""Page numbers sit below this point; body text above it can contain small numbers."""

TITLE_BLOCK_MIN_TOP = 120.0
"""The first section heading on page 1 sits below the title block."""

FIRST_HEADING_PREFIX = "EXPANSIONS,"


@dataclass(frozen=True)
class Line:
    """A line of text within one column.

    Attributes:
        top: Distance from the top of the page, in points.
        text: Words joined left to right with single spaces.
    """

    top: float
    text: str


def is_page_number(word: Word, page_no: int) -> bool:
    """Check whether a word is the page's centered page number.

    Args:
        word: A pdfplumber word.
        page_no: 1-based page number.

    Returns:
        True for the page-number word.
    """
    lo, hi = PAGE_NUMBER_X_RANGE
    return word["text"] == str(page_no) and lo < word["x0"] < hi and word["top"] > PAGE_NUMBER_MIN_TOP


def drop_title_block(words: list[Word]) -> list[Word]:
    """Remove page 1's title block, which contains stray text boxes.

    Everything above the first section heading is dropped. If no heading
    is found, the words are returned unchanged.

    Args:
        words: Words on page 1.

    Returns:
        Words at or below the first section heading.
    """
    tops = [w["top"] for w in words if w["text"].startswith(FIRST_HEADING_PREFIX) and w["top"] > TITLE_BLOCK_MIN_TOP]
    if not tops:
        return words
    cutoff = min(tops) - 2
    return [w for w in words if w["top"] >= cutoff]


def split_columns(words: list[Word]) -> tuple[list[Word], list[Word]]:
    """Split a page's words into left and right columns.

    Args:
        words: Words on one page.

    Returns:
        A (left, right) pair of word lists.
    """
    left = [w for w in words if w["x0"] < COLUMN_SPLIT_X]
    right = [w for w in words if w["x0"] >= COLUMN_SPLIT_X]
    return left, right


def group_lines(words: list[Word]) -> list[Line]:
    """Group a column's words into lines, top to bottom.

    Args:
        words: Words from a single column.

    Returns:
        Lines sorted top to bottom, each with words in left-to-right order.
    """
    rows: list[list[Word]] = []
    for w in sorted(words, key=lambda w: (round(w["top"]), w["x0"])):
        if rows and abs(rows[-1][0]["top"] - w["top"]) < LINE_TOLERANCE:
            rows[-1].append(w)
        else:
            rows.append([w])
    return [
        Line(top=row[0]["top"], text=" ".join(w["text"] for w in sorted(row, key=lambda w: w["x0"]))) for row in rows
    ]


def join_lines(lines: list[str]) -> str:
    """Join wrapped lines into one string.

    A line ending in a hyphen joins the next line without a space and keeps
    the hyphen, since Word breaks real hyphenated words at line ends
    ("HART-" + "LYMAN" -> "HART-LYMAN").

    Args:
        lines: Line texts in order.

    Returns:
        The joined, whitespace-normalized text.

    Examples:
        >>> join_lines(["drive-", "thru coffee", "shop"])
        'drive-thru coffee shop'
    """
    out = ""
    for raw in lines:
        line = raw.strip()
        if not out:
            out = line
        elif out.endswith("-") and line[:1].isalnum():
            out += line
        else:
            out += " " + line
    return re.sub(r"\s+", " ", out).strip()


def group_paragraphs(lines: list[Line]) -> list[str]:
    """Group a column's lines into paragraphs by vertical gaps.

    Args:
        lines: Lines from one column, top to bottom.

    Returns:
        Paragraph texts in order.
    """
    paragraphs: list[str] = []
    current: list[str] = []
    prev_top: float | None = None
    for line in lines:
        if current and prev_top is not None and line.top - prev_top > PARAGRAPH_GAP:
            paragraphs.append(join_lines(current))
            current = []
        current.append(line.text)
        prev_top = line.top
    if current:
        paragraphs.append(join_lines(current))
    return paragraphs


def page_paragraphs(page: pdfplumber.page.Page, page_no: int) -> list[str]:
    """Read one page's paragraphs in reading order.

    Args:
        page: A pdfplumber page.
        page_no: 1-based page number.

    Returns:
        Paragraphs from the left column, then the right column.
    """
    words = [w for w in page.extract_words() if not is_page_number(w, page_no)]
    if page_no == 1:
        words = drop_title_block(words)
    left, right = split_columns(words)
    return group_paragraphs(group_lines(left)) + group_paragraphs(group_lines(right))


def read_paragraphs(pdf: pdfplumber.PDF) -> list[str]:
    """Read every page's paragraphs in reading order.

    Args:
        pdf: An open pdfplumber document.

    Returns:
        All paragraphs in the document, in reading order.
    """
    out: list[str] = []
    for page_no, page in enumerate(pdf.pages, start=1):
        out.extend(page_paragraphs(page, page_no))
    return out
