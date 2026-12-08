"""Summary counts for one edition."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from cew.models import Edition, Section

NO_COUNTY = "Not stated"
"""County label for entries that name none."""


@dataclass(frozen=True)
class EditionStats:
    """Counts used in the report's tables and the RSS summary.

    Attributes:
        entries_by_section: Entry count per section.
        entries_by_county: Entry count per (section, county).
        layoff_workers_stated: Sum of workers affected across layoff entries
            that state a number. Not an official statistic.
        layoff_entries_with_number: Layoff entries that state a number.
        layoff_entries: All layoff entries.
        warn_notices: Layoff entries that mention a WARN notice.
        stale_entries: Entries with at least one overdue promise.
    """

    entries_by_section: dict[Section, int]
    entries_by_county: dict[tuple[Section, str], int]
    layoff_workers_stated: int
    layoff_entries_with_number: int
    layoff_entries: int
    warn_notices: int
    stale_entries: int

    def count(self, section: Section) -> int:
        """Return the entry count for a section.

        Args:
            section: The section.

        Returns:
            The count, 0 if the section is empty.
        """
        return self.entries_by_section.get(section, 0)


def edition_stats(edition: Edition) -> EditionStats:
    """Compute summary counts for an edition.

    Args:
        edition: A parsed edition.

    Returns:
        Its counts.
    """
    layoffs = edition.in_section(Section.LAYOFFS)
    with_number = [e for e in layoffs if e.workers_affected]
    return EditionStats(
        entries_by_section=dict(Counter(e.section for e in edition.entries)),
        entries_by_county=dict(Counter((e.section, e.county or NO_COUNTY) for e in edition.entries)),
        layoff_workers_stated=sum(e.workers_affected or 0 for e in with_number),
        layoff_entries_with_number=len(with_number),
        layoff_entries=len(layoffs),
        warn_notices=sum(1 for e in layoffs if e.warn_notice),
        stale_entries=sum(1 for e in edition.entries if e.stale_flags),
    )


def one_line_summary(
    edition: Edition, added: int | None = None, removed: int | None = None, updated: int | None = None
) -> str:
    """Describe an edition in one sentence, for the RSS feed.

    Args:
        edition: A parsed edition.
        added: New entries since the previous edition, if compared.
        removed: Removed entries, if compared.
        updated: Entries with a changed fact (`Comparison.updated`), if compared.

    Returns:
        A short summary sentence.
    """
    s = edition_stats(edition)
    text = (
        f"{s.count(Section.EXPANSIONS)} expansion and {s.count(Section.LAYOFFS)} layoff entries; "
        f"{s.layoff_workers_stated} workers affected as stated."
    )
    if added is not None:
        text += f" {added} new, {removed} removed, {updated} updated."
    return text
