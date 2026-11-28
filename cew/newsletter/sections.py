"""Newsletter parts beyond the audience lists: top stories, themes and promises."""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import TYPE_CHECKING

from cew.dates import split_sentences
from cew.events import stage_label
from cew.models import Entry, Section
from cew.newsletter.select import STATUS_ORDER, Item, entry_status, model_data
from cew.newsletter.writer import fill

if TYPE_CHECKING:
    from cew.newsletter.config import Settings
    from cew.newsletter.render import NewsletterInput
    from cew.newsletter.writer import Writer

FALLBACK_SENTENCES = 2
"""DOL sentences used when a story cannot be written."""

MONEY_PER_JOB = 100_000
"""For ranking stories: $100,000 of investment counts like one job."""


def story_size(entry: Entry) -> float:
    """How big a development is, for choosing top stories.

    Args:
        entry: An entry.

    Returns:
        The largest jobs figure plus the largest dollar figure in jobs-equivalent.
    """
    jobs = max((f.value_max or f.value or 0 for f in entry.facts if f.is_jobs), default=0)
    money = max((f.value or 0 for f in entry.facts_of("money")), default=0)
    return max(jobs, entry.workers_affected or 0) + money / MONEY_PER_JOB


def choose_stories(inp: NewsletterInput, settings: Settings) -> list[Item]:
    """Pick the edition's top stories.

    New and changed entries come first, then the largest. At least
    `min_layoff_stories` are layoffs or closings, when any exist.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        The stories, biggest first.
    """
    entries = [e for e in inp.edition.entries if not settings.counties or e.county in settings.counties]
    items = [Item(e, entry_status(e, inp.comparison), inp.tracks.get(e.key)) for e in entries]
    items.sort(key=lambda i: (STATUS_ORDER[i.status], -story_size(i.entry)))
    count = settings.stories.count
    layoffs = [i for i in items if i.entry.section is Section.LAYOFFS][: settings.stories.min_layoff_stories]
    others = [i for i in items if i not in layoffs][: max(0, count - len(layoffs))]
    return sorted(others + layoffs, key=lambda i: -story_size(i.entry))


def story_facts_line(entry: Entry) -> str:
    """The plain facts under a story: place, stage and the main figures.

    Args:
        entry: The story's entry.

    Returns:
        For example "Cortlandville, Cortland · Planned · 224 new jobs · $120 million".
    """
    figures = [f.phrase for f in entry.facts if f.is_jobs or f.kind in ("money", "wage", "area_sqft", "acres")]
    parts = [", ".join(p for p in (entry.town, entry.county) if p), stage_label(entry.stage), *figures[:3]]
    return " · ".join(p for p in parts if p)


def fallback_story(entry: Entry) -> str:
    """DOL's own first sentences, used when no model writes the story.

    Args:
        entry: The story's entry.

    Returns:
        The sentences, credited.
    """
    sentences = split_sentences(entry.text)[:FALLBACK_SENTENCES]
    return "From DOL's report: " + " ".join(sentences)


def stories_section(inp: NewsletterInput, settings: Settings, writer: Writer, listed: set[str]) -> list[str]:
    """The top stories.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        writer: Model writer.
        listed: Keys already shown; the stories' keys are added.

    Returns:
        Markdown lines.
    """
    if not settings.stories.enabled:
        return []
    stories = choose_stories(inp, settings)
    lines = ["## Top stories", ""]
    prompt = settings.read_prompt(settings.stories.prompt)
    for item in stories:
        e = item.entry
        data = {**model_data(item), "text": e.text}
        text = writer.paragraph(f"story {e.company}", prompt, data, settings.stories.words)
        lines += [f"### {e.company}", "", text or fallback_story(e), "", f"*{story_facts_line(e)}*", ""]
        if not settings.repeat_companies:
            listed.add(e.key)
    return lines


def _counts(entries: list[Entry], attr: str) -> dict[str, int]:
    """Count entries by an attribute, most common first, skipping blanks."""
    return dict(Counter(getattr(e, attr) for e in entries if getattr(e, attr)).most_common())


def themes_data(inp: NewsletterInput) -> dict:
    """The patterns across an edition, for the themes paragraph.

    Args:
        inp: Newsletter input.

    Returns:
        A JSON-ready dict of counts and examples.
    """
    expansions = inp.edition.in_section(Section.EXPANSIONS)
    layoffs = inp.edition.in_section(Section.LAYOFFS)
    reasons = [{"company": e.company, "reason": e.reason, "theme": e.reason_theme} for e in layoffs if e.reason]
    return {
        "openings_by_industry": _counts(expansions, "category"),
        "closings_by_industry": _counts(layoffs, "category"),
        "openings_by_stage": {stage_label(k): v for k, v in _counts(expansions, "stage").items()},
        "closings_by_stage": {stage_label(k): v for k, v in _counts(layoffs, "stage").items()},
        "reasons_given_for_closings": reasons,
        "entries_by_county": _counts(inp.edition.entries, "county"),
    }


def themes_section(inp: NewsletterInput, settings: Settings, writer: Writer) -> list[str]:
    """Patterns across the edition, and the reasons given for closings.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        writer: Model writer.

    Returns:
        Markdown lines.
    """
    if not settings.themes_enabled:
        return []
    data = themes_data(inp)
    prompt = fill(settings.read_prompt(settings.themes_prompt), edition_month=inp.edition.edition_month)
    paragraph = writer.paragraph("themes", prompt, data, settings.themes_words)
    lines = ["## Patterns this edition", ""]
    if paragraph:
        lines += [paragraph, ""]
    reasons = data["reasons_given_for_closings"]
    if reasons:
        lines += ["**Reasons given for layoffs and closings:**", ""]
        lines += [f"- {r['company']}: {r['reason']}" for r in reasons]
        lines.append("")
    return lines


def promises_section(inp: NewsletterInput, settings: Settings) -> list[str]:
    """Dates coming up soon, and promised dates already past.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        Markdown lines, or none if there is nothing to list.
    """
    p = settings.promises
    if not p.enabled:
        return []
    today = date.fromisoformat(inp.edition.edition_date)
    horizon = (today + timedelta(days=p.upcoming_days)).isoformat()
    dated = [e for e in inp.edition.entries if e.expected_date]
    upcoming = sorted(
        (e for e in dated if today.isoformat() <= e.expected_date <= horizon), key=lambda e: e.expected_date
    )
    overdue = sorted((e for e in dated if e.expected_date < today.isoformat()), key=lambda e: e.expected_date)
    if not upcoming and not overdue:
        return []
    lines = ["## Promises to watch", ""]
    if upcoming:
        lines += [f"**Coming up in the next {p.upcoming_days // 30} months:**", ""]
        lines += [
            f"- **{e.company}**{_place(e)}: {stage_label(e.stage) or 'Expected'}, {e.expected_when}"
            for e in upcoming[: p.max_upcoming]
        ]
        lines.append("")
    if overdue:
        lines += ["**Promised dates that have passed** (the report has not said what happened):", ""]
        lines += [
            f"- **{e.company}**{_place(e)}: promised {e.expected_when}{_listed_for(inp, e)}"
            for e in overdue[: p.max_overdue]
        ]
        lines.append("")
    return lines


def _place(entry: Entry) -> str:
    """Format the place as " (Town, County)", or "" when none is known."""
    place = ", ".join(p for p in (entry.town, entry.county) if p)
    return f" ({place})" if place else ""


def _listed_for(inp: NewsletterInput, entry: Entry) -> str:
    """How long the archive has listed an entry, when it is more than one edition."""
    track = inp.tracks.get(entry.key)
    if track and len(track.appearances) > 1:
        return f"; listed since {track.first_seen}"
    return ""
