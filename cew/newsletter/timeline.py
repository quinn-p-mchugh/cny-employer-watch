"""The calendar: every dated item in a report, on one timeline.

The rows come from the same functions as the newsletter's sections
(`candidates`, `blocks`, `find_events`), so the calendar never dates a
business differently from them.

Both versions hold every dated entry. The website's is interactive: it
opens on a window (`[charts] calendar_days_back` to `calendar_days_ahead`)
and can be dragged or zoomed to any date. The newsletter's image shows
the entries in that window.
"""

from __future__ import annotations

from collections import Counter
from datetime import date, timedelta
from typing import TYPE_CHECKING

from cew.changes import DONE_STAGES
from cew.charts import calendar_chart
from cew.dates import earliest_date
from cew.events import stage_label
from cew.models import Entry
from cew.newsletter.config import full_report_settings
from cew.newsletter.digest import Updates, blocks, candidates
from cew.newsletter.sections import find_events
from cew.newsletter.select import Item, entry_status, item_date
from cew.prose import display_name, linked, long_date, where

if TYPE_CHECKING:
    import altair as alt

    from cew.charts import ChartInfo
    from cew.newsletter.config import Settings
    from cew.newsletter.render import NewsletterInput

NAME_CHARS = 26
"""Row labels longer than this are cut with an ellipsis; the town goes after the date."""

OTHER_LANE = "Other news with a date"
"""Row title for dated entries that no section shows and no `[charts] calendar_groups` group takes."""

TITLE = "What happens when: job fairs, hiring, layoffs, and projects"
"""The calendar's title."""


def item_span(item: Item, as_of: str) -> tuple[str, str, str]:
    """When an item happens: the first and last day it could mean, and the date in words.

    A season or month covers its whole span; a deadline ("by the end of
    2026") runs from the report's date to the deadline; an exact day is
    one day.

    Args:
        item: An item.
        as_of: The report's date, ISO.

    Returns:
        (start, end, when): ISO dates and the date as the report words it;
        ("", "", "") when the item gives no date.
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


def window(inp: NewsletterInput, settings: Settings) -> tuple[str, str]:
    """The window the calendar opens on, from `[charts] calendar_days_back` to `calendar_days_ahead`.

    Args:
        inp: Newsletter input, for the report's date.
        settings: Newsletter settings.

    Returns:
        (first, last), ISO dates.
    """
    as_of = date.fromisoformat(inp.edition.edition_date)
    back = timedelta(days=settings.charts.calendar_days_back)
    ahead = timedelta(days=settings.charts.calendar_days_ahead)
    return (as_of - back).isoformat(), (as_of + ahead).isoformat()


def event_items(inp: NewsletterInput, settings: Settings) -> list[tuple[Item, tuple[str, str, str]]]:
    """Dated job fairs, hearings, and other events, as the events section finds them.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings, for the event keywords.

    Returns:
        (item, (start, end, when)) for each event with a date.
    """
    if not settings.events.enabled:
        return []
    found = []
    for event in find_events(inp.edition.entries, settings.events.keywords):
        if event.iso:
            item = Item(event.entry, entry_status(event.entry, inp.comparison), url=inp.profile_url(event.entry.key))
            found.append((item, (event.iso, event.iso, event.when[:1].upper() + event.when[1:])))
    return found


def section_items(inp: NewsletterInput, settings: Settings, updates: Updates) -> list[tuple[str, Item]]:
    """Every item the sections show, with its section's calendar label, in section order.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings; their limits decide which items are shown.
        updates: Field-level changes.

    Returns:
        (lane, item) pairs.
    """
    pairs = []
    for audience in settings.audiences:
        items = candidates(inp, audience, settings, updates)
        found = blocks(items, audience, settings, inp.edition.edition_date, updates)
        pairs += [(audience.calendar_label or audience.title, i) for b in found for i in b.items]
    return pairs


def other_lane(stage: str, groups: dict[str, tuple[str, ...]]) -> str:
    """The row group for an entry no section shows, by its stage.

    Args:
        stage: The entry's stage id, or "".
        groups: `[charts] calendar_groups`: group title to stage ids.

    Returns:
        The first group listing the stage, else `OTHER_LANE`.
    """
    return next((title for title, stages in groups.items() if stage in stages), OTHER_LANE)


def other_items(inp: NewsletterInput, shown: set[str], groups: dict[str, tuple[str, ...]]) -> list[tuple[str, Item]]:
    """Entries no section shows, grouped by stage, groups in `calendar_groups` order.

    Args:
        inp: Newsletter input.
        shown: Keys already on the calendar.
        groups: `[charts] calendar_groups`.

    Returns:
        (lane, item) pairs.
    """
    order = [*groups, OTHER_LANE]
    pairs = [
        (other_lane(e.stage, groups), Item(e, entry_status(e, inp.comparison), url=inp.profile_url(e.key)))
        for e in inp.edition.entries
        if e.key not in shown
    ]
    return sorted(pairs, key=lambda pair: order.index(pair[0]))


def make_row(lane: str, item: Item, span: tuple[str, str, str], what: str) -> dict:
    """One calendar row, as `calendar_chart` takes it.

    Args:
        lane: The row group's title.
        item: The item.
        span: (start, end, when), from `item_span` or an event.
        what: What the date marks, such as "Opened" or "Proposed"; "" when
            the group title already says (job fairs and events).

    Returns:
        The row. Its "when" reads like "Opened: September 14, 2026 · Oswego".
    """
    start, end, when = span
    e = item.entry
    status = item.status if item.status in ("new", "updated") else ""
    name, place = display_name(e.company), where(e)
    dated = f"{what}: {when}" if what else when
    description = f"{name}{f' ({place})' if place else ''}, {dated}" + (f", {status}." if status else ".")
    return {
        "lane": lane, "name": name, "place": place, "start": start, "end": end, "exact": start == end,
        "what": what, "date": when, "when": f"{dated} · {place}" if place else dated, "status": status,
        "href": item.url,
        "description": description,
    }  # fmt: skip


def label_rows(rows: list[dict]) -> list[dict]:
    """Give each row its label: the name, cut to fit, with the town when two rows share a name.

    Args:
        rows: Rows from `make_row`.

    Returns:
        The same rows, each with a "label" unique on the calendar.
    """
    counts = Counter(r["name"] for r in rows)
    for r in rows:
        name = r["name"] if len(r["name"]) <= NAME_CHARS else r["name"][: NAME_CHARS - 1].rstrip(" ,") + "…"
        r["label"] = f"{name} ({r['place']})" if counts[r["name"]] > 1 and r["place"] else name
    return rows


def dated_rows(pairs: list[tuple[str, Item, tuple[str, str, str], str]]) -> list[dict]:
    """Rows for the items that have a date, each business once, sorted by date within its group.

    Args:
        pairs: (lane, item, span, what) for every candidate item, lanes in display order.

    Returns:
        Labeled rows.
    """
    seen: set[str] = set()
    rows = []
    for lane, item, span, what in pairs:
        if span[1] and item.entry.key not in seen:
            seen.add(item.entry.key)
            rows.append(make_row(lane, item, span, what))
    lanes = list(dict.fromkeys(r["lane"] for r in rows))
    rows.sort(key=lambda r: (lanes.index(r["lane"]), r["end"]))
    return label_rows(rows)


def all_pairs(inp: NewsletterInput, settings: Settings, updates: Updates, complete: bool) -> list[tuple]:
    """Every candidate for the calendar: events, then each section's items, then (if complete) the rest.

    Args:
        inp: Newsletter input.
        settings: Settings whose limits decide which section items count.
        updates: Field-level changes.
        complete: Add every other entry, grouped by `[charts] calendar_groups`.

    Returns:
        (lane, item, span, what) tuples; "what" is the item's stage in
        words, or "" for events.
    """
    as_of = inp.edition.edition_date
    pairs = [(settings.events.title, item, span, "") for item, span in event_items(inp, settings)]
    sections = section_items(inp, settings, updates)
    if complete:
        shown = {item.entry.key for _, item, _, _ in pairs} | {item.entry.key for _, item in sections}
        sections += other_items(inp, shown, settings.charts.calendar_groups)
    pairs += [(lane, item, span, date_marks(item.entry, span, as_of)) for lane, item, span in
              ((lane, item, item_span(item, as_of)) for lane, item in sections)]  # fmt: skip
    return pairs


UPCOMING_WORDS = {"closed": "Closing", "laid_off": "Layoffs"}
"""What a future date marks on an entry whose stage says it already closed or laid people off."""


def date_marks(entry: Entry, span: tuple[str, str, str], as_of: str) -> str:
    """What an item's date marks, in a word or two, such as "Opened" or "Proposed".

    A date still ahead on an entry whose stage says it already happened
    ("opened", but "spring 2027") is a promise about something else, such
    as a second location, so it reads "Due" rather than "Opened". A future
    date on a closing or layoff still says which ("Layoffs", "Closing").

    Args:
        entry: The entry.
        span: (start, end, when), from `item_span`.
        as_of: The report's date, ISO.

    Returns:
        The words, or "" when the entry has no stage.
    """
    if entry.stage in DONE_STAGES and span[1] > as_of:
        return UPCOMING_WORDS.get(entry.stage, "Due")
    return stage_label(entry.stage)


def overlaps(row: dict, first: str, last: str) -> bool:
    """Whether a row's dates fall at least partly within a window.

    Args:
        row: A row.
        first: The window's first day, ISO.
        last: Its last day, ISO.

    Returns:
        True if they overlap.
    """
    return row["start"] <= last and row["end"] >= first


def clipped(row: dict, first: str, last: str) -> dict:
    """A copy of a row with its bar cut to a window, for the static image.

    Args:
        row: A row.
        first: The window's first day, ISO.
        last: Its last day, ISO.

    Returns:
        The clipped copy; "when" still gives the full date in words.
    """
    return {**row, "start": max(row["start"], first), "end": min(row["end"], last)}


def image_rows(rows: list[dict], first: str, last: str) -> list[dict]:
    """The newsletter image's rows: every row that falls in the window, its bar cut to the window.

    Args:
        rows: The website's rows (every dated entry).
        first: The window's first day, ISO.
        last: Its last day, ISO.

    Returns:
        The rows in the window, clipped.
    """
    return [clipped(r, first, last) for r in rows if overlaps(r, first, last)]


def site_rows(inp: NewsletterInput, settings: Settings, updates: Updates) -> list[dict]:
    """The website's rows: every entry dated this year or recently, placed as the full report places it.

    Dates older than `[charts] recent_years` before the report's year (the
    same threshold the sections use for old news) are left out, so a 2019
    opening the report still carries does not crowd the calendar.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings; the full report's (no limits) are used.
        updates: Field-level changes.

    Returns:
        Rows, not clipped, so dragging the calendar reveals them.
    """
    oldest = str(int(inp.edition.edition_date[:4]) - settings.charts.recent_years)
    rows = dated_rows(all_pairs(inp, full_report_settings(settings), updates, True))
    return label_rows([r for r in rows if r["end"][:4] >= oldest])


def later_line(row: dict) -> str:
    """One later item as a list line: "- **Spring 2028:** [Name](link) (Town), planned (other projects), new.".

    Args:
        row: A row from `make_row`.

    Returns:
        A Markdown list line.
    """
    place = f" ({row['place']})" if row["place"] else ""
    what = f"{row['what'].lower()} ({row['lane'].lower()})" if row["what"] else row["lane"].lower()
    status = f", {row['status']}" if row["status"] else ""
    return f"- **{row['date']}:** {linked(row['name'], row['href'])}{place}, {what}{status}."


def later_notes(rows: list[dict], last: str) -> list[str]:
    """Items that start after the window, as text to print under the chart.

    Args:
        rows: The website's rows (every dated entry).
        last: The window's last day, ISO.

    Returns:
        Markdown lines: a lead-in, then one line per item, soonest first;
        none when nothing is later.
    """
    later = sorted((r for r in rows if r["start"] > last), key=lambda r: r["start"])
    if not later:
        return []
    return [f"**Later than {long_date(last)}:**", "", *(later_line(r) for r in later), ""]


def calendar(
    inp: NewsletterInput, settings: Settings, updates: Updates
) -> tuple[alt.TopLevelMixin, ChartInfo, alt.TopLevelMixin | None] | None:
    """The calendar for an edition: the website's interactive chart, its words, and the newsletter's image.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        updates: Field-level changes.

    Returns:
        (site chart, words, image chart), or None when nothing is dated.
        The image chart is None when nothing falls in the window; the
        image is then drawn from the site chart.
    """
    first, last = window(inp, settings)
    everything = site_rows(inp, settings, updates)
    if not everything:
        return None
    period = f"{long_date(first)} to {long_date(last)}"
    site = calendar_chart(everything, first, last, TITLE, f"From {period}", True)
    site[1].notes = later_notes(everything, last)
    shown = image_rows(everything, first, last)
    image = calendar_chart(shown, first, last, TITLE, f"From {period}", False) if shown else None
    return site[0], site[1], image[0] if image else None
