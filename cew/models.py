"""Data types shared by every pipeline stage.

Each stage passes these typed objects to the next one. Only the
`to_dict`/`from_dict` methods know about the JSON layout in
`data/editions/*.json`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Section(str, Enum):
    """A section of the DOL report. Values are stable JSON identifiers."""

    EXPANSIONS = "expansions"
    LAYOFFS = "layoffs"
    LABOR_DISPUTES = "labor_disputes"

    @property
    def title(self) -> str:
        """Human-readable section title used in reports."""
        return SECTION_TITLES[self]


SECTION_TITLES: dict[Section, str] = {
    Section.EXPANSIONS: "Expansions, Openings, Recalls",
    Section.LAYOFFS: "Layoffs, Closings",
    Section.LABOR_DISPUTES: "Labor Disputes / Union Activity",
}


@dataclass
class Entry:
    """One company paragraph from the report.

    Attributes:
        key: Stable identifier used to match the entry across editions,
            derived from the company name (for example "TRADER JOE").
        company: Company name as printed (for example "TRADER JOE'S").
        section: Report section the entry appears in.
        text: Full paragraph text, normalized.
        county: County named in the entry, or "" when none is stated.
        workers_affected: Workers affected by a layoff or closing, when the
            entry states a number. Only set for layoff entries.
        job_mentions: Phrases that mention job or worker counts.
        money_mentions: Dollar amounts mentioned.
        wage_mentions: Pay rates mentioned.
        warn_notice: Whether the entry mentions a WARN notice.
        union: Union named in the entry, or "".
        stale_flags: Sentences that promise a date already past.
        low_confidence: True when no company name could be found.
    """

    key: str
    company: str
    section: Section
    text: str
    county: str = ""
    workers_affected: int | None = None
    job_mentions: list[str] = field(default_factory=list)
    money_mentions: list[str] = field(default_factory=list)
    wage_mentions: list[str] = field(default_factory=list)
    warn_notice: bool = False
    union: str = ""
    stale_flags: list[str] = field(default_factory=list)
    low_confidence: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-ready dict.

        Returns:
            The entry as plain Python types.
        """
        d = asdict(self)
        d["section"] = self.section.value
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Entry:
        """Rebuild an entry from `to_dict` output.

        Args:
            d: A dict produced by `to_dict`.

        Returns:
            The reconstructed entry.
        """
        return cls(**{**d, "section": Section(d["section"])})


@dataclass
class Edition:
    """One parsed edition of the report.

    Attributes:
        edition_id: Archive file stem, usually the update date
            (for example "2026-11-23"), with "-2" etc. for same-day reissues.
        edition_date: ISO date from the "Latest update on" line.
        edition_month: Edition label such as "November 2026".
        pages: Page count of the PDF.
        entries: Entries in reading order.
        labor_disputes_note: Free text under Labor Disputes, such as
            "None to report.".
        warnings: Parser warnings worth showing to a reader.
    """

    edition_id: str
    edition_date: str
    edition_month: str
    pages: int
    entries: list[Entry]
    labor_disputes_note: str = ""
    warnings: list[str] = field(default_factory=list)

    def in_section(self, section: Section) -> list[Entry]:
        """Return the entries in one section, in reading order.

        Args:
            section: The section to select.

        Returns:
            Matching entries.
        """
        return [e for e in self.entries if e.section is section]

    def by_key(self) -> dict[str, Entry]:
        """Index entries by key.

        Returns:
            A dict from entry key to entry.
        """
        return {e.key: e for e in self.entries}

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-ready dict.

        Returns:
            The edition as plain Python types.
        """
        d = asdict(self)
        d["entries"] = [e.to_dict() for e in self.entries]
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Edition:
        """Rebuild an edition from `to_dict` output.

        Args:
            d: A dict produced by `to_dict`.

        Returns:
            The reconstructed edition.
        """
        return cls(**{**d, "entries": [Entry.from_dict(e) for e in d["entries"]]})
