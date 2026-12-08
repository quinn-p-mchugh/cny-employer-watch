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
    """A section of the DOL report. Values are stable JSON identifiers.

    Attributes:
        EXPANSIONS: Expansions, openings, and recalls.
        LAYOFFS: Layoffs and closings.
        LABOR_DISPUTES: Labor disputes and union activity.
    """

    EXPANSIONS = "expansions"
    LAYOFFS = "layoffs"
    LABOR_DISPUTES = "labor_disputes"

    @property
    def title(self) -> str:  # type: ignore[override]  # replaces str.title(), which sections never use
        """Human-readable section title used in reports."""
        return SECTION_TITLES[self]


SECTION_TITLES: dict[Section, str] = {
    Section.EXPANSIONS: "Expansions, Openings, Recalls",
    Section.LAYOFFS: "Layoffs, Closings",
    Section.LABOR_DISPUTES: "Labor Disputes / Union Activity",
}


@dataclass
class Fact:
    """One number in an entry, with what it counts.

    Attributes:
        kind: What the number is. Jobs figures are "jobs_new",
            "jobs_lost", "jobs_retained", "jobs_existing", or "jobs" (kind
            unclear). Others: "money", "wage", "area_sqft", "acres",
            "power_mw", "percent", the noun groups in `config/facts.toml`
            (such as "rooms" or "locations"), or "other" when nothing matched.
        value: The number; dollar amounts in dollars ("$13 million" is
            13000000).
        value_max: Upper end of a range ("80 to 100"), or None.
        qualifier: Words before the number, such as "at least" or "about".
        unit: Counted noun (lemma), "USD", or the quantity kind.
        verb: Governing verb (lemma), for counts.
        phrase: The words as printed, for example "40 new jobs".
        sentence: The sentence the number is in.
    """

    kind: str
    value: float | None
    value_max: float | None = None
    qualifier: str = ""
    unit: str = ""
    verb: str = ""
    phrase: str = ""
    sentence: str = ""

    @property
    def is_jobs(self) -> bool:
        """Whether this is a jobs figure of any kind."""
        return self.kind.startswith("jobs")


@dataclass
class Entry:
    """One company paragraph from the report.

    Attributes:
        key: Stable identifier used to match the entry across editions,
            derived from the company name (for example "TRADER JOE").
        company: Company name to show: as printed (for example "TRADER JOE'S"),
            unless `config/names.toml` corrects it.
        section: Report section the entry appears in.
        text: Full paragraph text, normalized.
        county: County named in the entry, or "" when none is stated.
        town: Town, village, or city named with the county, or "".
        addresses: Street addresses in the entry, as printed.
        category: Industry, from `config/categories.toml`.
        expected_date: ISO end of the first promised date ("spring 2027"
            is "2027-06-20"), or "".
        expected_when: That date as printed, for example "spring 2027".
        event_date: ISO date of the first month-and-year date in the entry,
            past or future ("laid off on May 8, 2025"), or "".
        event_when: That date as printed.
        facts: Every number in the entry, classified.
        stage: What is happening, as a stage id from `config/events.toml`
            ("proposed", "opened", "closing", and so on), or "".
        reason: The reason the entry gives ("due to recent tariffs"), or "".
        reason_theme: The reason's broad theme ("Tariffs and trade"), or "".
        workers_affected: Workers affected by a layoff or closing, when the
            entry states a number. Only set for layoff entries.
        job_mentions: Phrases of the entry's jobs facts.
        money_mentions: Phrases of its dollar-amount facts.
        wage_mentions: Phrases of its pay-rate facts.
        warn_notice: Whether the entry mentions a WARN notice.
        union: Union named in the entry, or "".
        stale_flags: Sentences that promise a date already past.
        low_confidence: True when no company name could be found.
        name_as_printed: Company name exactly as the report prints it. The
            key comes from this, so corrections never change keys.
    """

    key: str
    company: str
    section: Section
    text: str
    county: str = ""
    town: str = ""
    addresses: list[str] = field(default_factory=list)
    category: str = ""
    expected_date: str = ""
    expected_when: str = ""
    event_date: str = ""
    event_when: str = ""
    facts: list[Fact] = field(default_factory=list)
    stage: str = ""
    reason: str = ""
    reason_theme: str = ""
    workers_affected: int | None = None
    job_mentions: list[str] = field(default_factory=list)
    money_mentions: list[str] = field(default_factory=list)
    wage_mentions: list[str] = field(default_factory=list)
    warn_notice: bool = False
    union: str = ""
    stale_flags: list[str] = field(default_factory=list)
    low_confidence: bool = False
    name_as_printed: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize to a JSON-ready dict.

        Returns:
            The entry as plain Python types.
        """
        d = asdict(self)
        d["section"] = self.section.value
        return d

    def facts_of(self, *kinds: str) -> list[Fact]:
        """Return the entry's facts of the given kinds, in reading order.

        Args:
            *kinds: Fact kinds.

        Returns:
            Matching facts.
        """
        return [f for f in self.facts if f.kind in kinds]

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Entry:
        """Rebuild an entry from `to_dict` output.

        Args:
            d: A dict produced by `to_dict`.

        Returns:
            The reconstructed entry.
        """
        facts = [Fact(**f) for f in d.get("facts", [])]
        return cls(**{**d, "section": Section(d["section"]), "facts": facts})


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
