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
from cew.newsletter.select import Item, named_roles
from cew.prose import bold_name, display_name, first_sentence, join_words, long_date, pay_phrase, place_phrase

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
            f"Since the last report, {len(c.added)} businesses were added to the list, {len(c.changed)} had "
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


def _jobs_lost_phrase(entry: Entry) -> list[str]:
    """Phrase such as "180 workers affected", for a layoff entry that states a number."""
    n = jobs_lost(entry) if entry.section is Section.LAYOFFS else 0
    return [f"{n:,} workers affected"] if n else []


FIGURES = {
    "jobs_new": lambda e: [f.phrase for f in e.facts_of("jobs_new")][:2],
    "jobs_lost": _jobs_lost_phrase,
    "wage": lambda e: [pay_phrase(e)] if e.facts_of("wage") else [],
    "money": lambda e: [max(e.facts_of("money"), key=lambda f: f.value_max or f.value or 0).phrase]
    if e.facts_of("money")
    else [],
    "role": lambda e: named_roles(e)[:1],
}
"""How each list field becomes a phrase for the "The report mentions ..." sentence."""


def _figures_sentence(entry: Entry, sentence: str, fields: tuple[str, ...]) -> str:
    """A short sentence with figures the first sentence leaves out, or ""."""
    parts = [
        phrase
        for name in fields
        if name in FIGURES
        for phrase in FIGURES[name](entry)
        if phrase.removeprefix("pay of ") not in sentence and phrase.split(" workers")[0] not in sentence
    ]
    return f"The report mentions {join_words(list(dict.fromkeys(parts)))}." if parts else ""


def _date_sentence(entry: Entry, sentence: str, as_of: str) -> str:
    """When something is due, or that a promised date has passed, or ""."""
    if not entry.expected_when or entry.expected_when in sentence:
        return ""
    if entry.expected_date < as_of:
        return f"It was due {entry.expected_when}; the report has not said whether that happened."
    return f"Expected {entry.expected_when}."


def item_sentence(item: Item, audience: Audience, as_of: str) -> str:
    """One list item as readable sentences: DOL's own first sentence, then anything it leaves out.

    Args:
        item: The item.
        audience: Its section, for which details to add.
        as_of: The edition date.

    Returns:
        A Markdown list line. The company's name is bolded inside DOL's
        sentence, in normal capitalization, and a reason, figure or date the
        sentence leaves out is added in plain words.
    """
    e = item.entry
    sentence = first_sentence(e)
    extra = [_figures_sentence(e, sentence, audience.fields)]
    if "reason" in audience.fields and e.reason and e.reason not in sentence:
        extra.append(f"The reason given: {_strip_starter(e.reason)}.")
    if "expected" in audience.fields:
        extra.append(_date_sentence(e, sentence, as_of))
    new = "New this time: " if item.status == "new" else ""
    return "- " + new + bold_name(sentence, e) + "".join(f" {x}" for x in extra if x)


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
