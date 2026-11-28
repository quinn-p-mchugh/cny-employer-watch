"""Shared fixtures."""

from pathlib import Path

import pytest

from cew.models import Edition, Entry, Section
from cew.parse import parse_pdf

ROOT = Path(__file__).resolve().parents[1]
NOV_2026_PDF = ROOT / "archive" / "2026-11-23.pdf"


@pytest.fixture(scope="session")
def nov2026() -> Edition:
    """The November 2026 edition, parsed once per test run."""
    return parse_pdf(NOV_2026_PDF)


def make_entry(key: str, text: str, section: Section = Section.EXPANSIONS, **kw) -> Entry:
    """Build a small entry for unit tests."""
    return Entry(key=key, company=kw.pop("company", key), section=section, text=text, **kw)


def make_edition(edition_id: str, entries: list[Entry]) -> Edition:
    """Build a small edition for unit tests."""
    return Edition(
        edition_id=edition_id,
        edition_date=edition_id,
        edition_month="Test 2026",
        pages=1,
        entries=entries,
    )
