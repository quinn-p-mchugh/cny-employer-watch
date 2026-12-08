"""Sanity checks that stop a badly parsed edition from being published.

DOL edits the report by hand. If a layout change breaks the parser, the
result is usually far fewer entries than normal, or many entries with no
company name. Editions that fail these checks are still archived and saved
as JSON, but they are left out of reports, the site, and the newsletter,
and the workflow opens an issue.
"""

from __future__ import annotations

from cew.models import Edition, Section

MIN_ENTRIES = 30
"""Real editions have had about 100 entries. Far fewer means the parser broke."""

MAX_LOW_CONFIDENCE_SHARE = 0.10
"""At most this share of entries may lack a company name."""

REQUIRED_SECTIONS = (Section.EXPANSIONS, Section.LAYOFFS)
"""Sections every edition has had."""


def edition_problems(edition: Edition) -> list[str]:
    """List reasons an edition looks wrongly parsed.

    Args:
        edition: A parsed edition.

    Returns:
        Problems in plain words; empty if the edition looks fine.
    """
    problems: list[str] = []
    total = len(edition.entries)
    if total < MIN_ENTRIES:
        problems.append(f"Only {total} entries found (expected at least {MIN_ENTRIES}).")
    problems += [
        f"No entries in section {section.title!r}." for section in REQUIRED_SECTIONS if not edition.in_section(section)
    ]
    low = sum(1 for e in edition.entries if e.low_confidence)
    if total and low / total > MAX_LOW_CONFIDENCE_SHARE:
        problems.append(f"{low} of {total} entries have no company name.")
    return problems
