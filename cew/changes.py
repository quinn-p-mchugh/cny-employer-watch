"""What changed in an entry between two reports, field by field.

The report rewrites paragraphs often without changing anything a reader
acts on: a word dropped, a typo fixed. Comparing whole paragraphs marks all
of those as "updated". This module compares the facts the pipeline
extracts instead (stage, promised date, jobs, workers affected, pay, dollar
amounts, WARN notice, report section), so an update names what changed:
"opening moved from November 2024 to January 9, 2025".
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from cew.events import stage_label
from cew.models import Entry, Section
from cew.prose import pay_phrase

DONE_STAGES = {"opened": "open", "closed": "closed", "completed": "complete", "laid_off": "laid off"}
"""Stages that mean a promise was kept, with the word for the state they reach."""

DAY_IN_DATE = re.compile(r"\d{1,2},\s*\d{4}")
"""A date that names a day ("June 22, 2026"), which takes "on" rather than "in"."""

PENDING_STAGES = frozenset({"proposed", "planned", "approved", "under_construction", "opening_soon", "closing"})
"""Stages that mean something has not happened yet."""


@dataclass(frozen=True)
class Delta:
    """One field that changed.

    Attributes:
        field: "stage", "date", "jobs", "workers", "pay", "money", "warn", or "section".
        was: The old value, in words ("" when there was none).
        now: The new value, in words.
    """

    field: str
    was: str
    now: str


def _largest(entry: Entry, kind: str) -> float:
    """The largest figure of one kind, or 0.

    Args:
        entry: An entry.
        kind: A fact kind, such as "jobs_new".

    Returns:
        The figure.
    """
    return max((f.value_max or f.value or 0 for f in entry.facts_of(kind)), default=0)


def _largest_phrase(entry: Entry, kind: str) -> str:
    """The phrase of the largest figure of one kind, or "".

    Args:
        entry: An entry.
        kind: A fact kind, such as "money".

    Returns:
        The phrase.
    """
    facts = entry.facts_of(kind)
    return max(facts, key=lambda f: f.value_max or f.value or 0).phrase if facts else ""


def deltas(old: Entry, new: Entry) -> list[Delta]:
    """Compare the facts of one business in two reports.

    Args:
        old: The entry in the previous report.
        new: The entry in this report.

    Returns:
        What changed, most telling first. Empty when only wording changed.

    Examples:
        >>> from cew.models import Entry, Section
        >>> a = Entry("A", "A", Section.EXPANSIONS, "", stage="opening_soon", expected_when="May 2026")
        >>> b = Entry("A", "A", Section.EXPANSIONS, "", stage="opening_soon", expected_when="June 2026")
        >>> deltas(a, b)
        [Delta(field='date', was='May 2026', now='June 2026')]
    """
    found: list[Delta] = []
    if old.section is not new.section:
        found.append(Delta("section", old.section.title, new.section.title))
    if old.stage and new.stage and old.stage != new.stage:
        found.append(Delta("stage", stage_label(old.stage), stage_label(new.stage)))
    done = new.stage in DONE_STAGES and old.stage != new.stage
    if old.expected_when != new.expected_when and new.expected_when and not done:
        found.append(Delta("date", old.expected_when, new.expected_when))
    return found + _figure_deltas(old, new)


def _figure_deltas(old: Entry, new: Entry) -> list[Delta]:
    """Changes in jobs, workers affected, pay, dollar amounts, and WARN notice.

    Args:
        old: The entry in the previous report.
        new: The entry in this report.

    Returns:
        What changed, in display order.
    """
    found: list[Delta] = []
    if _largest(old, "jobs_new") != _largest(new, "jobs_new") and new.facts_of("jobs_new"):
        found.append(Delta("jobs", _largest_phrase(old, "jobs_new"), _largest_phrase(new, "jobs_new")))
    if new.section is Section.LAYOFFS and new.workers_affected and old.workers_affected != new.workers_affected:
        was = f"{old.workers_affected:,}" if old.workers_affected else ""
        found.append(Delta("workers", was, f"{new.workers_affected:,}"))
    if pay_phrase(old) != pay_phrase(new) and pay_phrase(new):
        found.append(Delta("pay", pay_phrase(old).removeprefix("pay of "), pay_phrase(new).removeprefix("pay of ")))
    if _largest(old, "money") != _largest(new, "money") and new.facts_of("money"):
        found.append(Delta("money", _largest_phrase(old, "money"), _largest_phrase(new, "money")))
    if new.warn_notice and not old.warn_notice:
        found.append(Delta("warn", "", "filed"))
    return found


LABELS = {
    "section": "moved in the report",
    "stage": "stage",
    "date": "expected date",
    "jobs": "jobs",
    "workers": "workers affected",
    "pay": "pay",
    "money": "dollar figure",
}


def _from_to(was: str, now: str, redline: bool) -> str:
    """The phrase "from X to Y", with X struck through and Y bold when `redline` is set.

    Args:
        was: The old value.
        now: The new value.
        redline: Strike through and bold.

    Returns:
        The phrase.
    """
    if redline:
        return f"from ~~{was}~~ to **{now}**"
    return f"from {was} to {now}"


def _done_text(old: Entry, new: Entry | None, done: str) -> str:
    """How a business reached a done stage: "Went from planned to open on June 22, 2026".

    Args:
        old: The entry in the previous report.
        new: The entry in this report, for the date it happened; None for no date.
        done: The state reached, such as "open".

    Returns:
        The phrase, without a final period.
    """
    was = stage_label(old.stage).lower() or "listed"
    due = f" (due {old.expected_when})" if old.expected_when else ""
    when = ""
    if new is not None and new.event_when and new.event_date > (old.event_date or ""):
        when = f" {'on' if DAY_IN_DATE.search(new.event_when) else 'in'} {new.event_when}"
    return f"Went from {was}{due} to {done}{when}"


def delta_text(delta: Delta, old: Entry, redline: bool = True, new: Entry | None = None) -> str:
    """One change in plain words.

    The words carry the meaning ("from ... to ..."), so the sentence still
    reads right when strikethrough is lost: pasted as plain text, or read
    aloud by a screen reader, which usually does not announce it.

    Args:
        delta: The change.
        old: The entry in the previous report, for what it promised.
        redline: Strike through old values and bold new ones.
        new: The entry in this report, for the date a promise was kept.

    Returns:
        A phrase starting with a capital letter, without a final period.

    Examples:
        >>> from cew.models import Entry, Section
        >>> old = Entry("A", "A", Section.EXPANSIONS, "", expected_when="May 2026")
        >>> delta_text(Delta("date", "May 2026", "June 2026"), old)
        'Expected date moved from ~~May 2026~~ to **June 2026**'
        >>> old = Entry("A", "A", Section.EXPANSIONS, "", stage="opening_soon", expected_when="May 2026")
        >>> new = Entry("A", "A", Section.EXPANSIONS, "", event_when="June 2, 2026", event_date="2026-06-02")
        >>> delta_text(Delta("stage", "Opening soon", "Opened"), old, new=new)
        'Went from opening soon (due May 2026) to open on June 2, 2026'
    """
    if delta.field == "warn":
        return "WARN notice now filed"
    if delta.field == "stage" and delta.now in {stage_label(s) for s in DONE_STAGES}:
        stage_id = next(s for s in DONE_STAGES if stage_label(s) == delta.now)
        return _done_text(old, new, DONE_STAGES[stage_id])
    label = LABELS[delta.field]
    if not delta.was:
        return f"{label[:1].upper() + label[1:]} now given: {delta.now}"
    verb = "moved" if delta.field in ("date", "section") else "changed"
    if delta.field == "stage":
        return f"Stage changed {_from_to(delta.was.lower(), delta.now.lower(), redline)}"
    return f"{label[:1].upper() + label[1:]} {verb} {_from_to(delta.was, delta.now, redline)}"


def change_text(old: Entry, new: Entry, redline: bool = True, limit: int = 2) -> str:
    """What changed for one business, as a sentence, or "" when only wording changed.

    Args:
        old: The entry in the previous report.
        new: The entry in this report.
        redline: Strike through old values and bold new ones.
        limit: Most changes named.

    Returns:
        For example "Date moved from ~~November 2024~~ to **January 9, 2025**."
    """
    texts = [delta_text(d, old, redline, new) for d in deltas(old, new)[:limit]]
    texts = texts[:1] + [t[:1].lower() + t[1:] for t in texts[1:]]
    return "; ".join(texts) + "." if texts else ""


def is_pending(entry: Entry) -> bool:
    """Whether an entry was last listed as not yet done ("will open", "proposed", "closing").

    Args:
        entry: An entry from the previous report.

    Returns:
        True for pending stages, or an unknown stage with a promised date.
    """
    return entry.stage in PENDING_STAGES or (not entry.stage and bool(entry.expected_when))


UNCHANGED_RUN_LIMIT = 16
"""Unchanged stretches longer than this many words are shortened in short diffs."""
UNCHANGED_KEEP = 6
"""Words kept at each end of a shortened unchanged stretch."""


def word_diff(old: str, new: str, shorten: bool = True) -> str:
    """Show word-level changes as Markdown: ~~removed~~ **added**.

    Args:
        old: Previous text.
        new: Current text.
        shorten: Cut long unchanged stretches to their ends with an ellipsis.
            The full report shows whole paragraphs, so it passes False.

    Returns:
        The marked-up text.

    Examples:
        >>> word_diff("opens in 2026", "opens in 2027")
        'opens in ~~2026~~ **2027**'
    """
    a = re.sub(r"\s+", " ", old).strip().split(" ")
    b = re.sub(r"\s+", " ", new).strip().split(" ")
    parts: list[str] = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_opcodes():
        if op == "equal":
            same = a[i1:i2]
            if shorten and len(same) > UNCHANGED_RUN_LIMIT:
                same = [*same[:UNCHANGED_KEEP], "…", *same[-UNCHANGED_KEEP:]]
            parts.append(" ".join(same))
        if op in ("delete", "replace"):
            parts.append("~~" + " ".join(a[i1:i2]) + "~~")
        if op in ("insert", "replace"):
            parts.append("**" + " ".join(b[j1:j2]) + "**")
    return " ".join(p for p in parts if p)
