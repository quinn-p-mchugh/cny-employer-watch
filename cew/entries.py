"""Turn paragraphs into report entries, then fill in each entry's facts."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from cew import extract
from cew.categories import categorize
from cew.dates import event_date, promised_date, stale_sentences
from cew.events import find_reason, reason_theme, stage_of
from cew.facts import extract_facts
from cew.layout import join_lines
from cew.models import Entry, Section

SECTION_HEADINGS = {
    "EXPANSIONS, OPENINGS, RECALLS": Section.EXPANSIONS,
    "LAYOFFS, CLOSINGS": Section.LAYOFFS,
    "LABOR DISPUTES/UNION ACTIVITY": Section.LABOR_DISPUTES,
}
"""Heading text (without the trailing colon) to section."""

BOILERPLATE_PREFIXES = ("This information is also available", "This report prepared by")
"""Paragraphs that start the report's closing contact block."""

SENTENCE_ENDINGS = (".", "!", "?", "”", '"', ")")
"""An entry that does not end with one of these continues in the next paragraph."""

FALLBACK_NAME_LENGTH = 40
"""Characters of text used as a name when no company name is found."""


@dataclass
class SplitResult:
    """Output of `split_entries`.

    Attributes:
        entries: Entries with key, company, section, and raw text set.
        labor_disputes_note: Text under Labor Disputes that names no company.
        warnings: Problems worth showing to a reader.
    """

    entries: list[Entry] = field(default_factory=list)
    labor_disputes_note: str = ""
    warnings: list[str] = field(default_factory=list)


def section_heading(paragraph: str) -> Section | None:
    """Return the section a heading paragraph starts, if it is one.

    Args:
        paragraph: Paragraph text.

    Returns:
        The section, or None if the paragraph is not a heading.
    """
    return SECTION_HEADINGS.get(paragraph.rstrip(":").strip())


def is_boilerplate(paragraph: str) -> bool:
    """Check whether a paragraph starts the closing contact block.

    Args:
        paragraph: Paragraph text.

    Returns:
        True for boilerplate.
    """
    return paragraph.startswith(BOILERPLATE_PREFIXES)


def continues_previous(previous: Entry | None, paragraph: str, section: Section) -> bool:
    """Decide whether a paragraph continues the previous entry.

    Entries split by a column or page break resume at the top of the next
    column. A paragraph is a continuation when it starts mid-sentence, or
    when the previous entry did not end a sentence.

    Args:
        previous: The last entry so far, or None.
        paragraph: The paragraph being classified.
        section: The current section.

    Returns:
        True if the paragraph belongs to `previous`.
    """
    if previous is None or previous.section is not section:
        return False
    return (
        paragraph[:1].islower()
        or paragraph.startswith("County)")
        or not previous.text.rstrip().endswith(SENTENCE_ENDINGS)
    )


def unique_key(key: str, seen: dict[str, int]) -> str:
    """Make a key unique within one edition by adding " #2", " #3", and so on.

    Args:
        key: The company key.
        seen: Counts of keys used so far; updated in place.

    Returns:
        The key, suffixed if it was already used.
    """
    seen[key] = seen.get(key, 0) + 1
    return key if seen[key] == 1 else f"{key} #{seen[key]}"


def new_entry(paragraph: str, section: Section, seen: dict[str, int]) -> Entry:
    """Start an entry from its first paragraph.

    Args:
        paragraph: The entry's first paragraph.
        section: The section it appears in.
        seen: Key counts for `unique_key`; updated in place.

    Returns:
        A new entry. `low_confidence` is set when no company name is found.
    """
    printed = extract.find_company(paragraph)
    low_confidence = not printed
    if low_confidence:
        printed = paragraph[:FALLBACK_NAME_LENGTH]
    # The key comes from the name as printed, so adding a correction to
    # config/names.toml later changes only how the name is shown: matching
    # across editions and profile page addresses stay the same.
    key = unique_key(extract.company_key(printed), seen)
    return Entry(
        key=key,
        company=extract.tidy_name(printed),
        name_as_printed=printed,
        section=section,
        text=paragraph,
        low_confidence=low_confidence,
    )


def split_entries(paragraphs: list[str]) -> SplitResult:
    """Group paragraphs into entries by section.

    Paragraphs before the first section heading (the title block) and
    after the boilerplate are ignored.

    Args:
        paragraphs: Paragraphs in reading order.

    Returns:
        The entries, the labor disputes note, and any warnings.
    """
    result = SplitResult()
    section: Section | None = None
    seen: dict[str, int] = {}
    for paragraph in paragraphs:
        heading = section_heading(paragraph)
        if heading:
            section = heading
            continue
        if is_boilerplate(paragraph):
            section = None
            continue
        if section is None or not paragraph:
            continue
        previous = result.entries[-1] if result.entries else None
        if previous is not None and continues_previous(previous, paragraph, section):
            previous.text = join_lines([previous.text, paragraph])
            continue
        if section is Section.LABOR_DISPUTES and not extract.find_company(paragraph):
            result.labor_disputes_note = (result.labor_disputes_note + " " + paragraph).strip()
            continue
        entry = new_entry(paragraph, section, seen)
        if entry.low_confidence:
            result.warnings.append(f"No company name found: {paragraph[:60]!r}")
        result.entries.append(entry)
    return result


def enrich(entry: Entry, as_of: date) -> None:
    """Fill in an entry's extracted facts in place.

    Args:
        entry: An entry with `text` set.
        as_of: The edition's update date, for stale-date checks.
    """
    entry.text = extract.normalize(entry.text)
    entry.county = extract.find_county(entry.text)
    entry.town = extract.find_town(entry.text, entry.county)
    entry.county = entry.county or extract.town_county(entry.town)
    entry.addresses = extract.find_addresses(entry.text)
    entry.category = categorize(entry.text)
    entry.expected_date, entry.expected_when = promised_date(entry.text)
    entry.event_date, entry.event_when = event_date(entry.text)
    entry.facts = extract_facts(entry.text, entry.section, entry.name_as_printed or entry.company)
    entry.stage = stage_of(entry.text, entry.section)
    entry.reason = find_reason(entry.text)
    entry.reason_theme = reason_theme(entry.reason)
    entry.job_mentions = [f.phrase for f in entry.facts if f.is_jobs]
    entry.money_mentions = [f.phrase for f in entry.facts_of("money")]
    entry.wage_mentions = [f.phrase for f in entry.facts_of("wage")]
    entry.warn_notice = extract.has_warn_notice(entry.text)
    entry.union = extract.find_union(entry.text)
    if entry.section is Section.LAYOFFS:
        entry.workers_affected = workers_affected(entry)
    entry.stale_flags = stale_sentences(entry.text, as_of)


def workers_affected(entry: Entry) -> int | None:
    """Pick the number of workers a layoff or closing affects.

    The first jobs-lost figure wins ("49 workers will be impacted"); then
    the first count of current staff ("the store employed eight people"),
    since a closing affects everyone it employs.

    Args:
        entry: A layoff entry with `facts` set.

    Returns:
        The number, or None if the entry states none.
    """
    for kinds in (("jobs_lost",), ("jobs_existing", "jobs")):
        found = entry.facts_of(*kinds)
        if found and found[0].value is not None:
            return int(found[0].value)
    return None
