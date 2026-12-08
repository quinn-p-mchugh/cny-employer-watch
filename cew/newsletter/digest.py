"""The scannable newsletter: one line per business, changes first.

Each line starts with the business and its town, since readers of a list
mostly see its first words. Then comes what changed since the last report
(for updated items), the figures a reader acts on (pay, jobs, workers,
dollars), the report's own first sentence, and a date or next step.

Lines sit under "🆕 New", "🔄 Updated", and "Still listed" labels, or show
the status after the town ("**Carvana (Cicero)**, 🆕 New") where there is
no label. An item counts as updated only when a fact changed (see
`cew.changes`), not when the report merely reworded its paragraph.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from typing import TYPE_CHECKING

from cew.changes import DONE_STAGES, change_text, deltas, is_pending, word_diff
from cew.charts import is_recent
from cew.compare import same_text
from cew.dates import OVERDUE_GRACE_DAYS, is_overdue, split_sentences
from cew.events import stage_label
from cew.models import Edition, Entry
from cew.newsletter.config import StatusMarks
from cew.newsletter.sections import find_events, more_line
from cew.newsletter.select import (
    STATUS_ORDER,
    Item,
    entry_status,
    in_window,
    item_date,
    matches,
    named_roles,
    rank_value,
)
from cew.newsletter.writer import fill
from cew.prose import (
    display_name,
    entry_anchor,
    linked,
    long_date,
    name_and_place,
    pay_phrase,
    readable_text,
    reason_phrase,
    where,
)

if TYPE_CHECKING:
    from cew.newsletter.config import Audience, Group, Settings
    from cew.newsletter.render import NewsletterInput

SENTENCE_CHARS = 220
"""The report's sentence on a line is cut at a word near this length."""

NEXT_STEP_PHRASES = (
    "planning board", "zoning board", "town board", "village board", "city council", "common council",
    "public hearing", "site plan", "variance", "permit application", "building permit", "is reviewing",
    "are reviewing", "under review",
    "seeking approval", "will apply", "will vote", "approval",
)  # fmt: skip
"""A later sentence with one of these phrases says what a project waits on."""


DONE = frozenset(DONE_STAGES)
"""Stages that mean the event already happened, whatever date the item gives."""


def is_upcoming(entry: Entry, as_of: str) -> bool:
    """Whether an item is still ahead: dated on or after the report, and not already done.

    "Closed its store in January 2025" in a January 22 report is dated
    January 31 but has happened.

    Args:
        entry: An entry.
        as_of: The report's date, ISO.

    Returns:
        True if the item is still ahead.
    """
    when = item_date(entry)
    if when < as_of:
        return False
    return not (entry.stage in DONE and when[:7] == as_of[:7])


def _too_old(entry: Entry, group: Group, as_of: str) -> bool:
    """Whether an item is dated more than the group's `max_age_days` before the report.

    For a group matched by phrases, the date of the matching sentence
    counts: a job fair on October 21 is recent even when the project it
    belongs to was promised for January.

    Args:
        entry: An entry, as placed (see `as_placed`).
        group: The group, for its `max_age_days` and phrases.
        as_of: The report's date, ISO.

    Returns:
        True if the item is dated too long before the report for this group.
    """
    if not group.max_age_days:
        return False
    dated = [e.iso for e in find_events([entry], group.phrases) if e.iso] if group.phrases else []
    when = max(dated, default="") or item_date(entry)
    return bool(when) and when < (date.fromisoformat(as_of) - timedelta(days=group.max_age_days)).isoformat()


@dataclass
class Updates:
    """Which businesses changed since the last report, and how.

    Attributes:
        text: Current key to a sentence saying what changed.
        wording_only: Current keys whose paragraph changed but no fact did.
        previous: Current key to the matching entry in the previous report.
    """

    text: dict[str, str] = field(default_factory=dict)
    wording_only: list[str] = field(default_factory=list)
    previous: dict[str, Entry] = field(default_factory=dict)


def find_updates(inp: NewsletterInput, redline: bool) -> Updates:
    """Compare every matched business with the previous report, fact by fact.

    Args:
        inp: Newsletter input.
        redline: Strike through old values and bold new ones.

    Returns:
        The updates; empty on a first report.
    """
    updates = Updates()
    if inp.previous is None or inp.comparison.baseline:
        return updates
    before = inp.previous.by_key()
    updated = set(inp.comparison.updated)
    for entry in inp.edition.entries:
        old = before.get(inp.comparison.matches.get(entry.key, ""))
        if old is None:
            continue
        updates.previous[entry.key] = old
        if entry.key in updated:
            updates.text[entry.key] = change_text(old, entry, redline)
    updates.wording_only = list(inp.comparison.reworded)
    return updates


def _jobs_new(entry: Entry, limit: int) -> list[str]:
    """New-jobs phrases, with construction jobs marked as temporary.

    Args:
        entry: An entry.
        limit: Most phrases.

    Returns:
        Phrases such as "330 temporary construction jobs".
    """
    phrases = []
    for f in entry.facts_of("jobs_new")[:limit]:
        phrase = f.phrase
        if "construction" in phrase.lower() and "temporary" not in phrase.lower():
            phrase = phrase.replace("construction", "temporary construction", 1)
        phrases.append(phrase)
    return phrases


def _employs(entry: Entry) -> list[str]:
    """Existing staff as "employs 51", from the first such figure.

    Args:
        entry: An entry.

    Returns:
        A one-item list such as ["employs 51"], or an empty list.
    """
    values = [f.value for f in entry.facts_of("jobs_existing") if f.value]
    return [f"employs {int(values[0]):,}"] if values else []


def _money(entry: Entry) -> list[str]:
    """The largest dollar figure, usually the project's cost.

    Args:
        entry: An entry.

    Returns:
        A one-item list such as ["$130 million"], or an empty list.
    """
    facts = entry.facts_of("money")
    return [max(facts, key=lambda f: f.value_max or f.value or 0).phrase] if facts else []


FIGURES = {
    "wage": lambda e, n: [pay_phrase(e).removeprefix("pay of ")] if e.facts_of("wage") else [],
    "jobs_new": _jobs_new,
    "jobs_existing": lambda e, n: _employs(e),
    "jobs_lost": lambda e, n: [f"{e.workers_affected:,} workers affected"] if e.workers_affected else [],
    "money": lambda e, n: _money(e),
    "role": lambda e, n: named_roles(e)[:1],
    "warn": lambda e, n: ["WARN notice filed"] if e.warn_notice else [],
}
"""How each figure field of an audience becomes phrases, in the order the audience lists them."""


def figures(entry: Entry, fields: tuple[str, ...], limit: int = 2) -> list[str]:
    """The figures a reader acts on, labeled by what they count.

    Args:
        entry: An entry.
        fields: The audience's fields, in order; fields that are not
            figures are skipped.
        limit: Most phrases per field.

    Returns:
        Phrases such as "$17 to $35 an hour" or "employs 51", without repeats.
    """
    found = [p for name in fields if name in FIGURES for p in FIGURES[name](entry, limit) if p]
    return list(dict.fromkeys(found))


def short_sentence(entry: Entry, limit: int = SENTENCE_CHARS) -> str:
    """The report's first sentence, readable, cut at a word boundary if long.

    Args:
        entry: An entry.
        limit: Length to cut near.

    Returns:
        The sentence.
    """
    sentences = split_sentences(entry.text)
    text = readable_text(sentences[0] if sentences else entry.text, entry)
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;") + "…"


def next_step(entry: Entry) -> str:
    """A later sentence saying what a project waits on, such as a board review, or "".

    Args:
        entry: An entry.

    Returns:
        The sentence, made readable, or "".
    """
    for sentence in split_sentences(entry.text)[1:]:
        if any(p in sentence.lower() for p in NEXT_STEP_PHRASES):
            return readable_text(sentence, entry)
    return ""


def _extras(entry: Entry, fields: tuple[str, ...], said: str, as_of: str, grace_days: int) -> list[str]:
    """Reason, date, and next step, when asked for and not already said.

    Args:
        entry: An entry.
        fields: The audience's fields; only reason, expected, and next_step are used.
        said: Text already on the line, so nothing is repeated.
        as_of: The report's date, ISO.
        grace_days: Days after a promised date before it counts as passed.

    Returns:
        Sentences such as "Reason given: a contract loss."
    """
    extra = []
    if "reason" in fields and entry.reason and entry.reason not in said:
        extra.append(f"Reason given: {reason_phrase(entry.reason)}.")
    if "expected" in fields and entry.expected_when and entry.expected_when not in said:
        if is_overdue(entry.expected_date, as_of, grace_days):
            extra.append(f"Was due {entry.expected_when}; no update in the report yet.")
        elif entry.expected_date < as_of:
            extra.append(f"Due {entry.expected_when}.")
        else:
            extra.append(f"Expected {entry.expected_when}.")
    if "next_step" in fields:
        step = next_step(entry)
        if step and step not in said:
            extra.append(f"Next step: {step}")
    return extra


@dataclass(frozen=True)
class LineStyle:
    """How lines are written: the newsletter's way, or the full report's.

    Attributes:
        as_of: The report's date, ISO.
        marks: Status marks.
        updates: Field-level changes since the last report.
        full: True for the full report: quote whole paragraphs (with the
            words that changed since the last report marked), give unchanged
            businesses full lines, and anchor each line for links.
        grace_days: Days after a promised date before a line calls it passed.
    """

    as_of: str
    marks: StatusMarks = field(default_factory=StatusMarks)
    updates: Updates = field(default_factory=Updates)
    full: bool = False
    grace_days: int = OVERDUE_GRACE_DAYS

    def quote(self, entry: Entry) -> str:
        """The report's words for an entry: its first sentence, or in the full report its whole paragraph.

        In the full report, a paragraph that changed since the last report
        shows removed words struck through and added words in bold.

        Args:
            entry: An entry.

        Returns:
            The quote's text.
        """
        if not self.full:
            return short_sentence(entry)
        text = readable_text(entry.text, entry)
        old = self.updates.previous.get(entry.key)
        if old is None or same_text(old.text, entry.text):
            return text
        return word_diff(readable_text(old.text, old), text, shorten=False)

    def line(self, item: Item, fields: tuple[str, ...], show_status: bool = True) -> str:
        """One business as a Markdown list item.

        Args:
            item: The item; its status is "new", "updated", or "listed".
            fields: What to show, from the audience.
            show_status: False when the line sits under a status label already.

        Returns:
            Two lines: the business and what a reader acts on, then the report's
            words quoted under it, for example
            "- **Carvana (Cicero)**, 🆕 New: $17 to $35 an hour; 200 full-time jobs."
            and, indented under it, "> Online used-car retailer Carvana plans ...".
        """
        e = item.entry
        quote = self.quote(e)
        update = self.updates.text.get(e.key, "") if item.status == "updated" else ""
        parts = [update] if update else []
        figs = figures(e, fields)
        if figs:
            text = "; ".join(figs)
            parts.append(text[:1].upper() + text[1:] + ".")
        parts += _extras(e, fields, " ".join([*parts, quote]), self.as_of, self.grace_days)
        anchor = f'<span id="{entry_anchor(e)}"></span>' if self.full else ""
        return _with_quote(f"- {anchor}{_head(item, self.marks, show_status)}", parts, quote)


def line(item: Item, fields: tuple[str, ...], as_of: str) -> str:
    """One business as a newsletter line, with no changes to compare; see `LineStyle.line`.

    Args:
        item: The item.
        fields: What to show, from the audience.
        as_of: The report's date, ISO.

    Returns:
        The Markdown list item.
    """
    return LineStyle(as_of).line(item, fields)


def _with_quote(head: str, parts: list[str], sentence: str) -> str:
    """A list line, then the report's sentence as a quote inside the same list item.

    Args:
        head: The line's start, such as "- **Carvana (Cicero)**".
        parts: Sentences after the head.
        sentence: The report's words, quoted under the line.

    Returns:
        The list item, with the quote indented inside it.
    """
    first = head + (": " + " ".join(parts) if parts else "")
    return f"{first}\n\n  > {sentence}"


def _head(item: Item, marks: StatusMarks | None, show_status: bool = True) -> str:
    """The business, its town, and its status: "**Carvana (Cicero)**, 🆕 New".

    Args:
        item: The item.
        marks: Status marks; the defaults when None.
        show_status: False when a status label above already says it.

    Returns:
        Markdown.
    """
    head = name_and_place(item.entry, item.url)
    if show_status and item.status in ("new", "updated"):
        head += f", {(marks or StatusMarks()).tag(item.status)}"
    return head


def status_lines(items: list[Item], fields: tuple[str, ...], style: LineStyle, compare: bool) -> list[str]:
    """A subsection's items under status labels, changes first.

    New and updated businesses get a full line each, under a bold "🆕 New"
    or "🔄 Updated" label. In the newsletter, businesses with no change
    share one line of names, since the reader has seen them before; the
    full report gives them full lines too.

    Args:
        items: The subsection's items, in order.
        fields: What each line shows.
        style: How lines are written; `style.marks.style` picks labels or parent bullets.
        compare: False on a first report, when nothing can be new or
            updated; every item then gets a full line and no label.

    Returns:
        Markdown lines.
    """
    if not compare:
        return [style.line(i, fields) for i in items]
    marks = style.marks
    groups = [(s, [i for i in items if i.status == s]) for s in ("new", "updated", "listed")]
    lines: list[str] = []
    for status, group in groups:
        if not group:
            continue
        if status == "listed" and not style.full:
            text = f"**{marks.tag('listed')}:** {_names(group)}."
            lines += [f"- {text}"] if marks.style == "bullets" else ([""] if lines else []) + [text]
            continue
        body = [style.line(i, fields, show_status=False) for i in group]
        if marks.style == "bullets":
            lines.append(f"- **{marks.tag(status)}**")
            lines += ["  " + x if x else x for b in body for x in b.split("\n")]
        else:
            lines += [*([""] if lines else []), f"**{marks.tag(status)}**", "", *body]
    return lines


def _names(items: list[Item]) -> str:
    """Names (linked to their pages) and towns, joined: "Micron Technology Inc. (Clay), Rite Aid (Liverpool)".

    Args:
        items: Items to name.

    Returns:
        The names, comma-separated.
    """
    return ", ".join(
        linked(display_name(i.entry.company), i.url) + (f" ({where(i.entry)})" if where(i.entry) else "") for i in items
    )


@dataclass(frozen=True)
class Block:
    """A subsection's items, ready to list.

    Attributes:
        title: The heading, or "" for none.
        items: Items to list.
        hidden: How many more fit but were cut.
    """

    title: str
    items: list[Item]
    hidden: int = 0


def candidates(inp: NewsletterInput, audience: Audience, settings: Settings, updates: Updates) -> list[Item]:
    """Every item that fits an audience's filters and date window, before limits.

    Args:
        inp: Newsletter input.
        audience: The audience.
        settings: Newsletter settings.
        updates: Field-level changes since the last report.

    Returns:
        Items in report order.
    """
    edition: Edition = inp.edition
    year = int(edition.edition_date[:4])
    items = [
        Item(e, entry_status(e, inp.comparison), inp.tracks.get(e.key), inp.profile_url(e.key))
        for e in edition.entries
        if matches(as_placed(e, updates), audience, settings)
        and (not audience.recent_only or is_recent(e, year, settings.charts.recent_years))
    ]
    return [i for i in items if in_window(i, audience, edition.edition_date)]


def as_placed(entry: Entry, updates: Updates) -> Entry:
    """The entry as sections should see it when placing it.

    A business that just opened or finished is shown where it was last time,
    as an update ("Went from planned to open ..."), so TTM's new plant stays under hiring and a
    finished casino expansion under projects, instead of falling out of
    every section because "opened" and "completed" are not stages they list.

    Args:
        entry: An entry in this report.
        updates: Field-level changes.

    Returns:
        The entry, with its previous stage when it is updated and just reached a done stage.
    """
    old = updates.previous.get(entry.key)
    if entry.key in updates.text and old and entry.stage in DONE and old.stage and old.stage not in DONE:
        return replace(entry, stage=old.stage)
    return entry


def _ordered(items: list[Item], group: Group | None, audience: Audience, as_of: str) -> list[Item]:
    """Dated groups soonest (or latest) first; others new, updated, then the rest, largest first.

    Args:
        items: A group's items.
        group: The group, or None for an audience without groups.
        audience: The audience, for its ranking.
        as_of: The report's date, ISO.

    Returns:
        The items in display order.
    """
    if group and group.when == "upcoming":
        return sorted(items, key=lambda i: item_date(i.entry))
    if group and group.when == "past":
        dated = sorted((i for i in items if item_date(i.entry)), key=lambda i: item_date(i.entry), reverse=True)
        return dated + [i for i in items if not item_date(i.entry)]
    return sorted(items, key=lambda i: (STATUS_ORDER[i.status], -rank_value(i.entry, audience.rank_by)))


def _caps(group: Group | None, audience: Audience, settings: Settings) -> dict[str, int]:
    """Limits per status: the group's, else the audience's, else the newsletter's.

    Args:
        group: The group, or None.
        audience: The audience.
        settings: Newsletter settings.

    Returns:
        Limit by status: {"new": ..., "updated": ..., "listed": ...}.
    """

    def pick(name: str) -> int:
        """The first limit set, from the most specific level.

        Args:
            name: The setting, such as "max_new".

        Returns:
            The limit.
        """
        return (getattr(group, name, 0) if group else 0) or getattr(audience, name) or getattr(settings, name)

    return {"new": pick("max_new"), "updated": pick("max_updated"), "listed": pick("max_listed")}


def _limited(ordered: list[Item], caps: dict[str, int], settings: Settings) -> tuple[list[Item], int]:
    """Keep each status up to its limit, in order; return the kept items and how many were cut.

    Cut updates are not counted when the "changes" part is in the layout,
    since it lists them in full ("Also changed").

    Args:
        ordered: Items in display order.
        caps: Limit by status (see `_caps`).
        settings: Newsletter settings, to tell whether "Also changed" is in the layout.

    Returns:
        (kept items, how many more to mention in "And N more").
    """
    kept: list[Item] = []
    seen: Counter[str] = Counter()
    for item in ordered:
        seen[item.status] += 1
        if seen[item.status] <= caps[item.status]:
            kept.append(item)
    shown_later = "changes" in settings.order and settings.changes.enabled
    cut = [i for i in ordered if i not in kept and not (shown_later and i.status == "updated")]
    return kept, len(cut)


def blocks(
    items: list[Item], audience: Audience, settings: Settings, as_of: str, updates: Updates | None = None
) -> list[Block]:
    """Sort items into the audience's groups, order them, and apply the limits per status.

    Args:
        items: Candidate items.
        audience: The audience.
        settings: Newsletter settings.
        as_of: The report's date, ISO.
        updates: Field-level changes, so a business that just opened is
            placed by its previous stage.

    Returns:
        One block per group with items (one untitled block when the audience has no groups).
    """
    updates = updates or Updates()
    if not audience.groups:
        kept, hidden = _limited(_ordered(items, None, audience, as_of), _caps(None, audience, settings), settings)
        return [Block("", kept, hidden)] if kept else []
    placed: dict[int, list[Item]] = {}
    for item in items:
        entry = as_placed(item.entry, updates)
        upcoming = is_upcoming(item.entry, as_of)
        index = next(
            (n for n, g in enumerate(audience.groups) if g.fits(entry, upcoming) and not _too_old(entry, g, as_of)),
            None,
        )
        if index is not None:
            placed.setdefault(index, []).append(item)
    out = []
    for n, group in enumerate(audience.groups):
        if n in placed:
            caps = _caps(group, audience, settings)
            kept, hidden = _limited(_ordered(placed[n], group, audience, as_of), caps, settings)
            out.append(Block(fill(group.title, days=audience.past_days), kept, hidden))
    return out


BRIEF_SENTENCE_CHARS = 160
"""The report's sentence in an "In 60 seconds" bullet is cut near this length."""


def brief_bullet(
    label: str, item: Item, fields: tuple[str, ...], marks: StatusMarks, update: str = "", show_status: bool = False
) -> str:
    """One "In 60 seconds" bullet: the label, the business, what changed, its figures, and what it is.

    The status is left off by default, since the bullet sits under a status label.

    Args:
        label: The bullet's topic, such as "Hiring".
        item: The item.
        fields: Figures to show.
        marks: Status marks.
        update: What changed, for an updated item.
        show_status: Show the status after the town.

    Returns:
        The bullet, with the report's sentence quoted under it.
    """
    figs = figures(item.entry, fields, 1)[:2]
    parts = [update] if update else []
    if figs:
        text = "; ".join(figs)
        parts.append(text[:1].upper() + text[1:] + ".")
    sentence = short_sentence(item.entry, BRIEF_SENTENCE_CHARS)
    return _with_quote(f"- **{label}:** {_head(item, marks, show_status)}", parts, sentence)


def report_gap(inp: NewsletterInput, gap_days: int) -> int:
    """Days between the previous report in the archive and this one, when more than `gap_days`, else 0.

    Args:
        inp: Newsletter input.
        gap_days: Gaps longer than this are reported.

    Returns:
        Days, or 0.
    """
    if inp.previous is None:
        return 0
    days = (date.fromisoformat(inp.edition.edition_date) - date.fromisoformat(inp.previous.edition_date)).days
    return days if days > gap_days else 0


def counts_sentence(inp: NewsletterInput, updates: Updates, settings: Settings) -> str:
    """Counts of new, updated, and dropped businesses since the last report, with a gap warning.

    Args:
        inp: Newsletter input.
        updates: Field-level changes.
        settings: Newsletter settings, for marks and `gap_days`.

    Returns:
        The sentence.
    """
    c, m = inp.comparison, settings.marks
    since = long_date(inp.previous.edition_date) if inp.previous else ""

    def count(n: int, status: str, noun: bool = False) -> str:
        """A count with its status: "67 businesses are 🆕 New".

        Args:
            n: The count.
            status: The status, for its mark and word.
            noun: Say "business" or "businesses" after the number.

        Returns:
            The phrase.
        """
        what = (" business" if n == 1 else " businesses") if noun else ""
        return f"{n}{what} {'is' if n == 1 else 'are'} **{m.tag(status)}**"

    text = (
        f"Since the state's report of {since}, {count(len(c.added), 'new', noun=True)}, "
        f"{count(len(updates.text), 'updated')}, and {count(len(c.removed), 'dropped')}."
    )
    if report_gap(inp, settings.changes.gap_days):
        text += (
            f" Any reports published between {since} and {long_date(inp.edition.edition_date)} are not in our "
            "archive, so these numbers may add up several reports' worth of changes."
        )
    return text


def brief_section(inp: NewsletterInput, settings: Settings, updates: Updates) -> list[str]:
    """The "In 60 seconds" part: what changed, then the top item of each section, grouped by status.

    Like the sections below it, the bullets sit under "🆕 New" and
    "🔄 Updated" (as bold labels or parent bullets, per `[status_marks]
    style`), so each bullet's label can name its topic: "Hiring",
    "Layoff", "Project", "Biggest change".

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        updates: Field-level changes.

    Returns:
        Markdown lines.
    """
    picks: list[tuple[str, str]] = []  # (status, bullet)
    as_of = inp.edition.edition_date
    used: set[str] = set()
    compare = not inp.comparison.baseline
    for audience in settings.audiences:
        found = blocks(candidates(inp, audience, settings, updates), audience, settings, as_of, updates)
        choices = [i for i in found[0].items if i.entry.key not in used] if found else []
        if choices:
            label = audience.brief_label or audience.title
            top = min(choices, key=lambda i: (STATUS_ORDER[i.status], -rank_value(i.entry, audience.rank_by)))
            used.add(top.entry.key)
            update = updates.text.get(top.entry.key, "")
            picks.append((top.status, brief_bullet(label, top, audience.fields, settings.marks, update, not compare)))
    best = _biggest_update(inp, updates, used)
    if best:
        item = Item(best, "updated", url=inp.profile_url(best.key))
        fields = ("jobs_new", "wage", "jobs_lost", "money")
        picks.append(("updated", brief_bullet("Biggest change", item, fields, settings.marks, updates.text[best.key])))
    counts = [f"- **What changed:** {counts_sentence(inp, updates, settings)}"] if compare else []
    picks = picks[: max(0, settings.brief_items - len(counts))]
    if not picks and not counts:
        return []
    lines = ["## In 60 seconds", "", *counts]
    if not compare:
        return [*lines, *[b for _, b in picks], ""]
    return [*lines, *_by_status(picks, settings.marks), ""]


def _by_status(picks: list[tuple[str, str]], marks: StatusMarks) -> list[str]:
    """Bullets under status labels, or nested under status bullets, in the order new, updated, listed.

    Args:
        picks: (status, bullet) pairs.
        marks: Status marks; `marks.style` picks labels or bullets.

    Returns:
        Markdown lines.
    """
    lines: list[str] = []
    for status in ("new", "updated", "listed"):
        group = [b for st, b in picks if st == status]
        if not group:
            continue
        if marks.style == "bullets":
            lines.append(f"- **{marks.tag(status)}**")
            lines += ["  " + x if x else x for b in group for x in b.split("\n")]
        else:
            lines += ["", f"**{marks.tag(status)}**", "", *group]
    return lines


def _biggest_update(inp: NewsletterInput, updates: Updates, used: set[str]) -> Entry | None:
    """The update that matters most, not already in a bullet: a stage change, then a date, then the largest.

    Args:
        inp: Newsletter input.
        updates: Field-level changes.
        used: Keys already in a bullet.

    Returns:
        The entry, or None when nothing else was updated.
    """
    by_key = inp.edition.by_key()
    ranked = []
    for key in (k for k in updates.text if k not in used):
        e, old = by_key[key], updates.previous[key]
        kinds = {d.field for d in deltas(old, e)}
        order = 0 if "stage" in kinds or "warn" in kinds else 1 if "date" in kinds else 2
        ranked.append((order, -rank_value(e, "jobs"), e))
    return min(ranked, key=lambda r: r[:2])[2] if ranked else None


def _successor(inp: NewsletterInput, gone: Entry) -> str:
    """A current entry that mentions a dropped business by name, such as a buyer of its plant.

    Args:
        inp: Newsletter input.
        gone: The dropped entry.

    Returns:
        The current business's name, or "".
    """
    names = {gone.company, display_name(gone.company), gone.name_as_printed or ""} - {""}
    patterns = [re.compile(rf"\b{re.escape(n)}\b", re.IGNORECASE) for n in names]
    for e in inp.edition.entries:
        if e.key != gone.key and any(p.search(e.text) for p in patterns):
            return display_name(e.company)
    return ""


def _dropped_line(inp: NewsletterInput, e: Entry, pending: bool) -> str:
    """One business that left the report.

    Args:
        inp: Newsletter input.
        e: The dropped entry, from the previous report.
        pending: True when it was last listed as not yet done.

    Returns:
        A Markdown list line.
    """
    stage = stage_label(e.stage).lower()
    due = f", due {e.expected_when}" if pending and e.expected_when else ""
    text = f"last listed as {stage}{due}." if stage else "no stage given."
    successor = _successor(inp, e)
    if successor:
        text += f" Now mentioned under **{successor}**."
    return f"- {name_and_place(e, inp.profile_url(e.key, previous=True))}: {text}"


def changes_section(inp: NewsletterInput, settings: Settings, updates: Updates, listed: set[str]) -> list[str]:
    """The "Also changed" part: updates no section above showed, and businesses that left the report.

    The sections above carry most changes, each where it matters to its
    readers. This part catches the rest, so no change is lost: updates that
    fit no section or were cut by its limits, businesses the report no
    longer lists (which no section can show), and a count of wording-only
    edits.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        updates: Field-level changes.
        listed: Keys already shown in earlier parts.

    Returns:
        Markdown lines, or none on a first report or when nothing is left to show.
    """
    cfg = settings.changes
    if not cfg.enabled or inp.previous is None or inp.comparison.baseline:
        return []
    style = line_style(inp, settings, updates)
    by_key, before = inp.edition.by_key(), inp.previous.by_key()
    rest = [k for k in updates.text if k not in listed]
    gone = [before[k] for k in inp.comparison.removed if k in before]
    if not rest and not gone and not updates.wording_only:
        return []
    lines = [f"## {fill(cfg.title, since=long_date(inp.previous.edition_date))}", ""]
    if rest:
        lines += [f"### {settings.marks.tag('updated')}", ""]
        fields = ("jobs_new", "wage", "jobs_lost", "money", "expected")
        lines += [style.line(Item(by_key[k], "updated", url=inp.profile_url(k)), fields, False) for k in rest]
        lines.append("")
        listed.update(rest)
    lines += _dropped_lines(inp, settings, gone)
    if updates.wording_only:
        n = len(updates.wording_only)
        where_marked = (
            "Their quotes in this report mark every word that changed."
            if settings.full
            else f"[The full report]({inp.report_url}) marks every word that changed."
        )
        lines += [f"*{n} more {'business' if n == 1 else 'businesses'} had wording changes only. {where_marked}*", ""]
    return lines


def line_style(inp: NewsletterInput, settings: Settings, updates: Updates) -> LineStyle:
    """How this draft writes its lines: the newsletter's way, or the full report's.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings; `settings.full` picks the full report's way.
        updates: Field-level changes.

    Returns:
        The line style.
    """
    return LineStyle(inp.edition.edition_date, settings.marks, updates, settings.full, settings.promises.grace_days)


def rest_section(inp: NewsletterInput, settings: Settings, updates: Updates, listed: set[str]) -> list[str]:
    """The full report's last list: every entry no part above showed, so the report lists them all.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings; only the full report has this part.
        updates: Field-level changes.
        listed: Keys already shown; updated in place.

    Returns:
        Markdown lines, or none in the newsletter or when every entry was shown.
    """
    if not settings.full:
        return []
    rest = [e for e in inp.edition.entries if e.key not in listed]
    if not rest:
        return []
    items = [Item(e, entry_status(e, inp.comparison), inp.tracks.get(e.key), inp.profile_url(e.key)) for e in rest]
    fields = ("wage", "jobs_new", "jobs_existing", "jobs_lost", "warn", "money", "reason", "expected")
    lines = [
        "## Everything else in this report",
        "",
        "Entries that fit none of the sections above, often older news the report still carries.",
        "",
        *status_lines(items, fields, line_style(inp, settings, updates), not inp.comparison.baseline),
        "",
    ]
    listed.update(e.key for e in rest)
    return lines


def _dropped_names(inp: NewsletterInput, gone: list[Entry]) -> str:
    """Dropped businesses as one line of linked names and towns.

    Args:
        inp: Newsletter input, for links to company pages.
        gone: Entries from the previous report.

    Returns:
        The names, comma-separated.
    """
    return _names([Item(e, "listed", url=inp.profile_url(e.key, previous=True)) for e in gone])


def _dropped_lines(inp: NewsletterInput, settings: Settings, gone: list[Entry]) -> list[str]:
    """Businesses that left the report: never confirmed first, then the rest.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        gone: Entries from the previous report that left.

    Returns:
        Markdown lines, or none when nothing left.
    """
    if not gone:
        return []
    cfg = settings.changes
    lines = [f"### {settings.marks.tag('dropped')}", ""]
    if cfg.dropped_note:
        lines += [cfg.dropped_note, ""]
    for title, pending in (("Never confirmed", True), ("Happened, or old news", False)):
        group = [e for e in gone if is_pending(e) == pending]
        if group and not pending and not settings.full:
            # What happened is old news: the newsletter names these; the full report gives each a line.
            lines += [f"**{title}:** {_dropped_names(inp, group)}.", ""]
        elif group:
            lines += [f"**{title}**", ""]
            for e in group[: cfg.max_dropped]:
                text = _dropped_line(inp, e, pending)
                # The full report quotes each dropped entry's last paragraph.
                lines.append(f"{text}\n\n  > {readable_text(e.text, e)}" if settings.full else text)
            lines += more_line(len(group) - cfg.max_dropped, inp.report_url)
            lines.append("")
    return lines


def about_section(inp: NewsletterInput, settings: Settings) -> list[str]:
    """A short note under the title: what this is, and what each status means.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        Markdown lines, or none when `[about] text` is empty.
    """
    if not settings.about:
        return []
    m = settings.marks
    text = fill(
        settings.about.strip(),
        new=f"**{m.tag('new')}**",
        updated=f"**{m.tag('updated')}**",
        dropped=f"**{m.tag('dropped')}**",
        site_url=inp.site.url,
    )
    return [text, ""]


def survey_line(text: str, url: str) -> list[str]:
    """A survey line, or none when no survey address is set.

    Args:
        text: The line, with "{url}" for the address.
        url: The survey's address.

    Returns:
        Markdown lines.
    """
    return [fill(text, url=url), ""] if url and text else []
