"""Newsletter parts beyond the audience lists: top stories, themes, and promises."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from cew.charts import is_recent
from cew.dates import DATE_PATTERN, earliest_date, is_overdue, period_end, split_sentences
from cew.events import stage_headline, stage_label
from cew.models import Entry, Section
from cew.newsletter.select import STATUS_ORDER, Item, entry_status, model_data
from cew.newsletter.writer import fill
from cew.prose import bold_name, display_name, join_words, long_date, name_and_place, place_phrase, readable_text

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

    New and changed entries come first, then the largest. Old news DOL
    still carries is left out. At least `min_layoff_stories` are layoffs
    or closings, when any exist.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        The stories, biggest first.
    """
    year = int(inp.edition.edition_date[:4])
    entries = [
        e
        for e in inp.edition.entries
        if (not settings.counties or e.county in settings.counties) and is_recent(e, year, settings.charts.recent_years)
    ]
    items = [Item(e, entry_status(e, inp.comparison), inp.tracks.get(e.key)) for e in entries]
    items.sort(key=lambda i: (STATUS_ORDER[i.status], -story_size(i.entry)))
    count = settings.stories.count
    layoffs = [i for i in items if i.entry.section is Section.LAYOFFS][: settings.stories.min_layoff_stories]
    others = [i for i in items if i not in layoffs][: max(0, count - len(layoffs))]
    return sorted(others + layoffs, key=lambda i: -story_size(i.entry))


def story_headline(entry: Entry) -> str:
    """A plain headline for a story, such as "Trader Joe's plans to open in Camillus".

    Args:
        entry: The story's entry.

    Returns:
        The headline, from the stage's template in `config/events.toml`.
    """
    return stage_headline(entry.stage, display_name(entry.company), place_phrase(entry))


def fallback_story(entry: Entry) -> str:
    """The report's own first sentences, with names made readable, when no model writes the story.

    Args:
        entry: The story's entry.

    Returns:
        The sentences.
    """
    sentences = split_sentences(entry.text)[:FALLBACK_SENTENCES]
    return readable_text(" ".join(sentences), entry)


def stories_section(inp: NewsletterInput, settings: Settings, writer: Writer, listed: set[str]) -> list[str]:
    """The biggest developments, each with a plain headline and a short story.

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
    lines = ["## What's happening", ""]
    prompt = settings.read_prompt(settings.stories.prompt)
    for item in stories:
        e = item.entry
        data = {**model_data(item), "company": display_name(e.company), "text": readable_text(e.text, e)}
        text = writer.paragraph(f"story {e.company}", prompt, data, settings.stories.words) or fallback_story(e)
        lines += [f"### {story_headline(e)}", "", text, ""]
        if not settings.repeat_companies:
            listed.add(e.key)
    return lines


def _counts(entries: list[Entry], attr: str) -> dict[str, int]:
    """Count entries by an attribute, most common first, skipping blanks.

    Args:
        entries: Entries.
        attr: The attribute, such as "reason_theme".

    Returns:
        Counts by value.
    """
    return dict(Counter(getattr(e, attr) for e in entries if getattr(e, attr)).most_common())


def themes_data(inp: NewsletterInput) -> dict:
    """The patterns across an edition, for the patterns paragraph.

    Args:
        inp: Newsletter input.

    Returns:
        A JSON-ready dict of counts and examples.
    """
    expansions = inp.edition.in_section(Section.EXPANSIONS)
    layoffs = inp.edition.in_section(Section.LAYOFFS)
    reasons = [
        {"company": display_name(e.company), "reason": e.reason, "theme": e.reason_theme} for e in layoffs if e.reason
    ]
    return {
        "openings_by_industry": _counts(expansions, "category"),
        "closings_by_industry": _counts(layoffs, "category"),
        "openings_by_stage": {stage_label(k): v for k, v in _counts(expansions, "stage").items()},
        "closings_by_stage": {stage_label(k): v for k, v in _counts(layoffs, "stage").items()},
        "reasons_given_for_closings": reasons,
        "entries_by_county": _counts(inp.edition.entries, "county"),
    }


def reasons_paragraph(reasons: list[dict]) -> str:
    """The reasons businesses gave for closing or cutting jobs, as one paragraph.

    Args:
        reasons: From `themes_data`.

    Returns:
        Markdown, or "" if no reason was given.
    """
    if not reasons:
        return ""
    by_theme: dict[str, list[str]] = {}
    for r in reasons:
        if r["theme"]:  # a reason with no theme ("the closing of its shipping center") explains little
            by_theme.setdefault(r["theme"], []).append(r["company"])
    if not by_theme:
        return ""
    parts = [f"{theme.lower()} ({join_words(names)})" for theme, names in by_theme.items()]
    return f"**Why businesses say they are closing or cutting jobs:** {join_words(parts)}."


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
    reasons = reasons_paragraph(data["reasons_given_for_closings"])
    if not paragraph and not reasons:
        return []
    lines = ["## The bigger picture", ""]
    lines += [x for part in (paragraph, reasons) if part for x in (part, "")]
    return lines


def promises_section(inp: NewsletterInput, settings: Settings) -> list[str]:
    """What is due soon, and promised dates that have passed, in sentences.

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
        (
            e
            for e in dated
            if today.isoformat() <= e.expected_date and earliest_date(e.expected_when, e.expected_date) <= horizon
        ),
        key=lambda e: e.expected_date,
    )
    overdue = sorted(
        (e for e in dated if is_overdue(e.expected_date, today.isoformat(), p.grace_days)),
        key=lambda e: e.expected_date,
    )
    overdue = overdue if p.max_overdue else []
    if not upcoming and not overdue:
        return []
    lines = ["## Coming up", ""]
    if upcoming:
        lines += [f"Due in the next {p.upcoming_days // 30} months:", ""]
        lines += [
            f"- {e.expected_when[:1].upper() + e.expected_when[1:]}: {name_and_place(e, inp.profile_url(e.key))}, "
            f"{(stage_label(e.stage) or 'expected').lower()}."
            for e in upcoming[: p.max_upcoming]
        ]
        lines += more_line(len(upcoming) - p.max_upcoming, inp.report_url)
        lines.append("")
    if overdue:
        lines += [
            "Promised dates that have passed, with no update in the report yet. These are worth asking about:",
            "",
        ]
        lines += [
            f"- {name_and_place(e, inp.profile_url(e.key))}: was due {e.expected_when}{_listed_for(inp, e)}."
            for e in overdue[: p.max_overdue]
        ]
        lines += more_line(len(overdue) - p.max_overdue, inp.report_url)
        lines.append("")
    return lines


def more_line(hidden: int, report_url: str) -> list[str]:
    """A line saying how many more items the full report has, when a list was cut.

    Args:
        hidden: How many were cut.
        report_url: The full report's address.

    Returns:
        A one-line list, or an empty list when nothing was cut.
    """
    return [f"- And {hidden} more in [the full report]({report_url})."] if hidden > 0 else []


def _listed_for(inp: NewsletterInput, entry: Entry) -> str:
    """How long the archive has listed an entry, when it is more than one edition.

    Args:
        inp: Newsletter input, for company histories.
        entry: An entry.

    Returns:
        A phrase such as "; it has been listed since May 1, 2025", or "".
    """
    track = inp.tracks.get(entry.key)
    if track and len(track.appearances) > 1:
        return f"; it has been listed since {long_date(track.first_seen[:10])}"
    return ""


@dataclass(frozen=True)
class Event:
    """A job fair, hearing, or other dated event an entry mentions.

    Attributes:
        entry: The entry it comes from.
        when: The date as printed, or "".
        iso: The date, ISO, or "".
        text: The event's sentences, made readable.
    """

    entry: Entry
    when: str
    iso: str
    text: str


def find_events(entries: list[Entry], keywords: tuple[str, ...]) -> list[Event]:
    """Find sentences about events, such as "will hold a job fair ... on October 21, 2026".

    A matching sentence with no date of its own ("The job fair was held at
    ...") is added to the entry's event before it.

    Args:
        entries: Report entries.
        keywords: Phrases that mark an event, case ignored.

    Returns:
        Events in report order.
    """
    events: list[Event] = []
    for entry in entries:
        last: Event | None = None
        for sentence in split_sentences(entry.text):
            if not any(k.lower() in sentence.lower() for k in keywords):
                last = None
                continue
            match = next((m for m in DATE_PATTERN.finditer(sentence) if m.group("month_year")), None)
            end = period_end(match) if match else None
            text = readable_text(sentence, entry)
            if not end and last is not None:
                last = Event(entry, last.when, last.iso, f"{last.text} {text}")
                events[-1] = last
                continue
            last = Event(entry, match.group(0) if match and end else "", end.isoformat() if end else "", text)
            events.append(last)
    return events


def _event_line(event: Event, held: bool) -> str:
    """One event: the date first, then what and where.

    Args:
        event: The event.
        held: Whether it was already held.

    Returns:
        A Markdown list line.
    """
    name = display_name(event.entry.company)
    text = bold_name(event.text, event.entry) if name in event.text else f"{event.text} (listed under **{name}**)"
    if not event.when:
        return f"- **Date not given:** {text}"
    return f"- **{event.when[:1].upper() + event.when[1:]}**{' (held)' if held else ''}: {text}"


def events_section(inp: NewsletterInput, settings: Settings) -> list[str]:
    """Job fairs, hearings, and other dated events: upcoming first, then recently held.

    Events held more than `past_days` before the report are left out.
    Undated ones are kept only if the entry is new or updated since the
    last report.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        Markdown lines, or none if there are no events to list.
    """
    cfg = settings.events
    if not cfg.enabled:
        return []
    as_of = inp.edition.edition_date
    cutoff = (date.fromisoformat(as_of) - timedelta(days=cfg.past_days)).isoformat()
    entries = [e for e in inp.edition.entries if not settings.counties or e.county in settings.counties]
    events = find_events(entries, cfg.keywords)
    upcoming = sorted((e for e in events if e.iso >= as_of), key=lambda e: e.iso)
    held = sorted((e for e in events if cutoff <= e.iso < as_of), key=lambda e: e.iso, reverse=True)
    undated = [e for e in events if not e.iso and entry_status(e.entry, inp.comparison) in ("new", "updated")]
    chosen = (upcoming + undated + held)[: cfg.max_items]
    if not chosen:
        return []
    lines = [f"## {cfg.title}", ""]
    if cfg.note:
        lines += [fill(cfg.note, days=cfg.past_days), ""]
    lines += [_event_line(e, e in held) for e in chosen]
    return [*lines, ""]
