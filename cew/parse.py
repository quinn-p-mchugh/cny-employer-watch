"""Parse one edition PDF into an `Edition`."""

from __future__ import annotations

import calendar
import re
from datetime import date
from pathlib import Path

import pdfplumber

from cew.entries import enrich, split_entries
from cew.layout import Word, read_paragraphs
from cew.models import Edition

UPDATE_DATE_RE = re.compile(r"Latest update on:\s*(\d{1,2})/(\d{1,2})/(\d{4})")
"""The "Latest update on: MM/DD/YYYY" line on page 1."""

HEADER_MAX_TOP = 170.0
"""Page-1 words above this (points) belong to the title block."""

_MONTH_PREFIX = re.compile(r"(" + "|".join(m for m in calendar.month_name if m) + r")", re.IGNORECASE)


class NotTheReportError(ValueError):
    """Raised when a PDF is not the Expansions/Contractions report."""


class ScannedPdfError(NotTheReportError):
    """Raised when a PDF has no text to read, such as a photocopier scan."""


SCANNED_HINT = (
    "Page 1 has no text, so this looks like a scanned image. "
    "Add a text layer with OCR (`ocrmypdf --deskew --clean --tesseract-config config/ocr.cfg in.pdf out.pdf`) "
    "and archive the result. "
    'See CONTRIBUTING.md, "Scanned PDFs".'
)


def page_one_text(pdf: pdfplumber.PDF) -> str:
    """Return page 1's text, refusing PDFs that have none.

    Args:
        pdf: An open PDF.

    Returns:
        Text of page 1.

    Raises:
        ScannedPdfError: If page 1 has no text layer.
    """
    text = pdf.pages[0].extract_text() or ""
    if not text.strip():
        raise ScannedPdfError(SCANNED_HINT)
    return text


def parse_update_date(page_text: str) -> date:
    """Read the "Latest update on" date from page 1's text.

    Args:
        page_text: Text of page 1.

    Returns:
        The update date.

    Raises:
        NotTheReportError: If the line is missing.
    """
    match = UPDATE_DATE_RE.search(page_text)
    if not match:
        raise NotTheReportError("No 'Latest update on' date on page 1.")
    month, day, year = (int(g) for g in match.groups())
    return date(year, month, day)


def find_edition_month(header_words: list[Word], update: date) -> tuple[str, bool]:
    """Find the edition label, such as "November 2026", in the title block.

    The title block often has stray text boxes printed over the month
    ("NovemberMcMahon"), so this takes the first word that starts with a
    month name and pairs it with the update date's year.

    Args:
        header_words: Page-1 words in the title block.
        update: The edition's update date.

    Returns:
        The label, and False if no month was found and the update month
        was used instead.
    """
    for word in header_words:
        match = _MONTH_PREFIX.match(word["text"])
        if match:
            return f"{match.group(1).capitalize()} {update.year}", True
    return f"{calendar.month_name[update.month]} {update.year}", False


def read_update_date(path: Path) -> date:
    """Check that a PDF is the report and return its update date.

    Args:
        path: Path to a PDF.

    Returns:
        The "Latest update on" date.

    Raises:
        ScannedPdfError: If page 1 has no text.
        NotTheReportError: If page 1 lacks the update line or the
            section heading.
    """
    with pdfplumber.open(path) as pdf:
        text = page_one_text(pdf)
    if "EXPANSIONS" not in text.upper():
        raise NotTheReportError("Page 1 does not look like the Expansions/Contractions report.")
    return parse_update_date(text)


def parse_pdf(path: Path) -> Edition:
    """Parse one edition PDF.

    Args:
        path: Path to the PDF. Its file stem becomes the edition id.

    Returns:
        The parsed edition, with every entry's facts filled in.

    Raises:
        ScannedPdfError: If page 1 has no text.
        NotTheReportError: If the PDF has no "Latest update on" line.
    """
    path = Path(path)
    with pdfplumber.open(path) as pdf:
        first = pdf.pages[0]
        update = parse_update_date(page_one_text(pdf))
        header_words = [w for w in first.extract_words() if w["top"] < HEADER_MAX_TOP]
        month_label, month_found = find_edition_month(header_words, update)
        paragraphs = read_paragraphs(pdf)
        pages = len(pdf.pages)

    split = split_entries(paragraphs)
    for entry in split.entries:
        enrich(entry, update)
    warnings = list(split.warnings)
    if not month_found:
        warnings.insert(0, "Edition month not found in header; using the update month.")
    return Edition(
        edition_id=path.stem,
        edition_date=update.isoformat(),
        edition_month=month_label,
        pages=pages,
        entries=split.entries,
        labor_disputes_note=split.labor_disputes_note,
        warnings=warnings,
    )
