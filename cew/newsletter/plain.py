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
    """Entries in the openings and closings sections."""
    return [e for e in entries if e.section is not Section.LABOR_DISPUTES]


def _strip_starter(reason: str) -> str:
    """Drop the starter words from a reason: "due to recent tariffs" becomes "recent tariffs"."""
    for starter in ("due to ", "because of ", "as a result of ", "citing ", "amid ", "in response to "):
        if reason.lower().startswith(starter):
            return reason[len(starter) :]
    return reason


def summary_sentences(inp: NewsletterInput, ctx: ChartContext) -> list[str]:
    """Four or five sentences on what this edition says, from the data alone.

    Args:
        inp: Newsletter input.
        ctx: Chart context, for the honest jobs filter (no megaprojects or old news).

    Returns:
        The sentences.
    """
    entries = _business(inp.edition.entries)
    opening = [e for e in entries if e.section is Section.EXPANSIONS]
    closing = [e for e in entries if e.section is Section.LAYOFFS]
    sentences = []
    c = inp.comparison
    if c.baseline:
        sentences.append(
            f"The state Department of Labor's latest report on Central New York lists {len(opening)} businesses "
            f"opening, growing or planning projects, and {len(closing)} closing or cutting jobs."
        )
    else:
        sentences.append(
            f"Since the last report, {len(c.added)} businesses were added to the list, {len(c.updated)} had "
            f"updates and {len(c.removed)} dropped off. In all, it lists {len(opening)} businesses opening or "
            f"growing and {len(closing)} closing or cutting jobs."
        )
    counties = Counter(e.county for e in entries if e.county)
    if counties:
        county, n = counties.most_common(1)[0]
        sentences.append(f"Most of the activity, {n} of {len(entries)} items, is in {county} County.")
    counted = filter_jobs(ctx, entries).counted
    adding = sorted((e for e in counted if jobs_added(e)), key=jobs_added, reverse=True)
    if adding:
        top = adding[0]
        by_sector = Counter()
        for e in adding:
            by_sector[e.category] += jobs_added(e)
        sector = by_sector.most_common(1)[0][0]
        sentences.append(
            f"{sector} accounts for the most new jobs the report mentions; the single largest is "
            f"{display_name(top.company)}, with {jobs_added(top):,}{place_phrase(top)}."
        )
    cutting = sorted((e for e in closing if jobs_lost(e)), key=jobs_lost, reverse=True)
    if cutting:
        top = cutting[0]
        sentences.append(
            f"The largest cut is at {display_name(top.company)}{place_phrase(top)}, "
            f"where {jobs_lost(top):,} workers are affected."
        )
    themes = Counter(e.reason_theme for e in closing if e.reason_theme)
    if len(themes) >= 2:
        names = [t.lower() for t, _ in themes.most_common(2)]
        sentences.append(f"Businesses that are closing most often point to {join_words(names)}.")
    return sentences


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
