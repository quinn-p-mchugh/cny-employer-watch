"""The calendar: every dated item the newsletter's sections show, on one timeline.

The rows come from the same functions as the sections (`candidates`,
`blocks`, `find_events`), so the calendar can never show a business the
sections leave out, or date it differently.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import TYPE_CHECKING

from cew.charts import calendar_chart
from cew.dates import earliest_date
from cew.newsletter.digest import Updates, blocks, candidates
from cew.newsletter.sections import find_events
from cew.newsletter.select import STATUS_ORDER, Item, entry_status, item_date
from cew.prose import display_name, long_date, where

if TYPE_CHECKING:
    import altair as alt

    from cew.charts import ChartInfo
    from cew.newsletter.config import Settings
    from cew.newsletter.render import NewsletterInput

NAME_CHARS = 26
"""Row labels longer than this are cut with an ellipsis; the town goes after the date."""


def _label(name: str) -> str:
    """The row label: the business's name, cut to fit."""
    return name if len(name) <= NAME_CHARS else name[: NAME_CHARS - 1].rstrip(" ,") + "…"


def item_span(item: Item, as_of: str) -> tuple[str, str, str]:
    """When an item happens: first and last day it could mean, and the date in words.

    A season or month covers its whole span; a deadline ("by the end of
    2026") runs from the report's date to the deadline.

    Args:
        item: A section item.
        as_of: The report's date, ISO.

    Returns:
        (start, end, when), ISO dates; ("", "", "") when it gives no date.
    """
    e = item.entry
    end = item_date(e)
    if not end:
        return "", "", ""
    if e.expected_date == end and e.expected_when:
        when = e.expected_when
    elif e.event_date == end and e.event_when:
        when = e.event_when
    else:
        when = long_date(end)
    start = min(as_of, end) if when.lower().startswith("by ") else earliest_date(when, end)
    return start, end, when[:1].upper() + when[1:]


def calendar_rows(inp: NewsletterInput, settings: Settings, updates: Updates) -> list[dict]:
    """The calendar's rows: dated events, then each section's dated items, within the window.

    The window runs from the Layoffs section's look-back (`past_days`) to
    "Coming up"'s look-ahead (`[promises] upcoming_days`), so the calendar
    covers what those sections cover. Items appear in the first group
    they fit, like in the newsletter, at most `[charts] calendar_rows`.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        updates: Field-level changes.

    Returns:
        Rows for `calendar_chart`.
    """
    first, last = window(inp, settings)
    rows: list[dict] = []
    seen: set[str] = set()

    def add(lane: str, item: Item, start: str, end: str, when: str) -> None:
        if end and first <= end and start <= last and item.entry.key not in seen:
            seen.add(item.entry.key)
            rows.append(_row(lane, item, max(start, first), min(end, last), when, exact=start == end))

    if settings.events.enabled:
        for event in (e for e in find_events(inp.edition.entries, settings.events.keywords) if e.iso):
            item = Item(event.entry, entry_status(event.entry, inp.comparison), url=inp.profile_url(event.entry.key))
            add(settings.events.title, item, event.iso, event.iso, event.when[:1].upper() + event.when[1:])
    for audience in settings.audiences:
        found = blocks(
            candidates(inp, audience, settings, updates), audience, settings, inp.edition.edition_date, updates
        )
        as_of = inp.edition.edition_date
        for item in sorted((i for b in found for i in b.items), key=lambda i: item_span(i, as_of)[1]):
            add(audience.calendar_label or audience.title, item, *item_span(item, as_of))
    return _nearest(rows, date.fromisoformat(inp.edition.edition_date), settings.charts.calendar_rows)


def _row(lane: str, item: Item, start: str, end: str, when: str, exact: bool) -> dict:
    """One calendar row for `calendar_chart`; `start` and `end` are already clipped to the window."""
    e = item.entry
    status = item.status if item.status in ("new", "updated") else ""
    name, place = display_name(e.company), where(e)
    description = f"{name}{f' ({place})' if place else ''}, {when}" + (f", {status}." if status else ".")
    return {
        "lane": lane, "label": _label(name), "start": start, "end": end,
        "when": f"{when} · {place}" if place else when,
        "exact": exact, "status": status, "href": item.url, "description": description,
    }  # fmt: skip


def _nearest(rows: list[dict], as_of: date, limit: int) -> list[dict]:
    """At most `limit` rows: changes first, then the dates nearest the report, in their original order."""
    if len(rows) <= limit:
        return rows

    def rank(row: dict) -> tuple[int, int]:
        return STATUS_ORDER[row["status"] or "listed"], abs((date.fromisoformat(row["end"]) - as_of).days)

    keep = {id(r) for r in sorted(rows, key=rank)[:limit]}
    return [r for r in rows if id(r) in keep]


def window(inp: NewsletterInput, settings: Settings) -> tuple[str, str]:
    """The calendar's first and last day, ISO: the Layoffs look-back to the "Coming up" look-ahead."""
    as_of = date.fromisoformat(inp.edition.edition_date)
    back = max((a.past_days for a in settings.audiences), default=0) or 90
    return (as_of - timedelta(days=back)).isoformat(), (
        as_of + timedelta(days=settings.promises.upcoming_days)
    ).isoformat()


def calendar(inp: NewsletterInput, settings: Settings, updates: Updates) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """The calendar chart for an edition, or None when nothing is dated.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        updates: Field-level changes.

    Returns:
        The chart and its words.
    """
    rows = calendar_rows(inp, settings, updates)
    first, last = window(inp, settings)
    title = "What happens when: job fairs, hiring, layoffs and projects"
    subtitle = (
        f"From {long_date(first)} to {long_date(last)}. Bars cover vague dates such as a season; " "dots are exact days"
    )
    return calendar_chart(rows, first, last, title, subtitle)
