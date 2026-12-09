"""Newsletter parts beyond the audience sections: job fairs and events, and coming up."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from cew.dates import DATE_PATTERN, earliest_date, is_overdue, period_end, split_sentences
from cew.events import stage_label
from cew.models import Entry
from cew.newsletter.select import entry_status
from cew.newsletter.writer import fill
from cew.prose import bold_name, display_name, long_date, name_and_place, readable_text

if TYPE_CHECKING:
    from cew.newsletter.config import Settings
    from cew.newsletter.render import NewsletterInput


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
