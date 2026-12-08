"""Plain-English building blocks for the newsletter.

Everything here is built from parsed data alone, so it is always accurate
and always available. The AI paragraphs, when they work, sit on top; when
they fail, these sentences carry the newsletter on their own.
"""

from __future__ import annotations

from collections import Counter
from typing import TYPE_CHECKING

from cew.charts import filter_jobs, jobs_added, jobs_lost
from cew.models import Entry, Section
from cew.prose import display_name, join_words, long_date, place_phrase

if TYPE_CHECKING:
    from cew.charts import ChartContext
    from cew.newsletter.config import Audience, Settings
    from cew.newsletter.render import NewsletterInput


def _business(entries: list[Entry]) -> list[Entry]:
    """Entries in the openings and closings sections.

    Args:
        entries: Entries.

    Returns:
        The entries, without labor disputes.
    """
    return [e for e in entries if e.section is not Section.LABOR_DISPUTES]


def summary_sentences(inp: NewsletterInput, ctx: ChartContext) -> list[str]:
    """Four or five sentences on what this edition says, from the data alone.

    Args:
        inp: Newsletter input.
        ctx: Chart context, for the honest jobs filter (no megaprojects or old news).

    Returns:
        The sentences.
    """
    entries = _business(inp.edition.entries)
    closing = [e for e in entries if e.section is Section.LAYOFFS]
    sentences = [
        _counts_sentence(inp, entries),
        _county_sentence(entries),
        _jobs_sentence(filter_jobs(ctx, entries).counted),
        _cut_sentence(closing),
        _reasons_sentence(closing),
    ]
    return [x for x in sentences if x]


def _counts_sentence(inp: NewsletterInput, entries: list[Entry]) -> str:
    """How many businesses are opening and closing, and on a later report what changed.

    Args:
        inp: Newsletter input, for the comparison.
        entries: Openings and closings.

    Returns:
        The sentence.
    """
    opening = sum(1 for e in entries if e.section is Section.EXPANSIONS)
    closing = len(entries) - opening
    c = inp.comparison
    if c.baseline:
        return (
            f"The state Department of Labor's latest report on Central New York lists {opening} businesses "
            f"opening, growing, or planning projects, and {closing} closing or cutting jobs."
        )
    return (
        f"Since the last report, {len(c.added)} businesses were added to the list, {len(c.updated)} had "
        f"updates, and {len(c.removed)} dropped off. In all, it lists {opening} businesses opening or "
        f"growing and {closing} closing or cutting jobs."
    )


def _county_sentence(entries: list[Entry]) -> str:
    """Which county has the most activity.

    Args:
        entries: Openings and closings.

    Returns:
        The sentence, or "" when no entry names a county.
    """
    counties = Counter(e.county for e in entries if e.county)
    if not counties:
        return ""
    county, n = counties.most_common(1)[0]
    return f"Most of the activity, {n} of {len(entries)} items, is in {county} County."


def _jobs_sentence(counted: list[Entry]) -> str:
    """The industry adding the most jobs, and the single largest employer adding them.

    Args:
        counted: Entries whose jobs figures count (see `filter_jobs`).

    Returns:
        The sentence, or "" when none adds jobs.
    """
    adding = sorted((e for e in counted if jobs_added(e)), key=jobs_added, reverse=True)
    if not adding:
        return ""
    by_sector: Counter[str] = Counter()
    for e in adding:
        by_sector[e.category] += jobs_added(e)
    top = adding[0]
    return (
        f"{by_sector.most_common(1)[0][0]} accounts for the most new jobs the report mentions; the single largest "
        f"is {display_name(top.company)}, with {jobs_added(top):,}{place_phrase(top)}."
    )


def _cut_sentence(closing: list[Entry]) -> str:
    """The largest layoff that states how many workers.

    Args:
        closing: Layoffs and closings.

    Returns:
        The sentence, or "" when none gives a number.
    """
    cutting = sorted((e for e in closing if jobs_lost(e)), key=jobs_lost, reverse=True)
    if not cutting:
        return ""
    top = cutting[0]
    return (
        f"The largest cut is at {display_name(top.company)}{place_phrase(top)}, "
        f"where {jobs_lost(top):,} workers are affected."
    )


def _reasons_sentence(closing: list[Entry]) -> str:
    """The two reasons closing businesses give most often.

    Args:
        closing: Layoffs and closings.

    Returns:
        The sentence, or "" with fewer than two reasons.
    """
    themes = Counter(e.reason_theme for e in closing if e.reason_theme)
    if len(themes) < 2:
        return ""
    names = [t.lower() for t, _ in themes.most_common(2)]
    return f"Businesses that are closing most often point to {join_words(names)}."


def section_lead(audience: Audience) -> str:
    """The italic line saying who a section is most useful for.

    Args:
        audience: The section.

    Returns:
        Markdown, or "".
    """
    return f"*Most useful for {audience.useful_for}.*" if audience.useful_for else ""


def how_to_read(inp: NewsletterInput, settings: Settings) -> list[str]:
    """The closing note on where the facts come from and how to read them.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        Markdown lines.
    """
    if not settings.how_to_read:
        return []
    text = settings.how_to_read.replace("{site_url}", inp.site.url).replace(
        "{edition_date}", long_date(inp.edition.edition_date)
    )
    return ["## How to read this", "", text.strip(), ""]
