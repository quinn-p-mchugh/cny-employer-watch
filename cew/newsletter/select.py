"""Pick each audience's entries and format them as list lines and model data."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

from cew.compare import Comparison
from cew.dates import DATE_PATTERN, is_overdue, period_end, split_sentences
from cew.events import stage_label
from cew.knowledge import Track
from cew.models import Entry
from cew.newsletter.config import Audience, Settings

STATUS_ORDER = {"new": 0, "updated": 1, "listed": 2}
STATUS_LABELS = {"new": "New", "updated": "Updated"}
CONTEXT_CHARS = 240
"""The context sentence under a list line is cut to about this length."""

SUMMARY_CHARS = 450
"""Entry text sent to the model is cut to this length."""

AREA_KINDS = ("area_sqft", "acres", "housing_units", "rooms", "feet", "floors")


@dataclass(frozen=True)
class Item:
    """One entry chosen for an audience.

    Attributes:
        entry: The entry.
        status: "new", "updated", or "listed".
        track: The company's history, if known.
        url: Its company page on the site, or "".
    """

    entry: Entry
    status: str
    track: Track | None = None
    url: str = ""


def entry_status(entry: Entry, comparison: Comparison) -> str:
    """Say whether an entry is new, changed, or unchanged since the last edition.

    Args:
        entry: An entry in the current edition.
        comparison: The current edition's comparison.

    Returns:
        "new", "updated" (a fact changed; see `Comparison.updated`) or
        "listed". Every entry of a first (baseline)
        edition is "listed", since nothing is known about what came before.
    """
    if comparison.baseline:
        return "listed"
    if entry.key in comparison.added:
        return "new"
    return "updated" if entry.key in comparison.updated else "listed"


def rank_value(entry: Entry, rank_by: str) -> float:
    """The size an audience's entries are ordered by.

    Args:
        entry: An entry.
        rank_by: "jobs" (any jobs figure), "new_jobs", "money", or "workers_affected".

    Returns:
        The largest matching figure, or 0.
    """
    if rank_by == "workers_affected" and entry.workers_affected:
        return entry.workers_affected
    kinds = {"money": ("money",), "new_jobs": ("jobs_new",)}.get(
        rank_by, ("jobs_new", "jobs_lost", "jobs_existing", "jobs_retained", "jobs")
    )
    values = [f.value_max or f.value or 0 for f in entry.facts_of(*kinds)]
    return max(values, default=0)


def matches(entry: Entry, audience: Audience, settings: Settings) -> bool:
    """Check an entry against an audience's filters and the county filter.

    Args:
        entry: An entry.
        audience: The audience.
        settings: Newsletter settings.

    Returns:
        True if the entry belongs in the audience's section.
    """
    if entry.section.value not in audience.sections:
        return False
    if settings.counties and entry.county not in settings.counties:
        return False
    if audience.categories and entry.category not in audience.categories:
        return False
    if audience.stages and entry.stage not in audience.stages:
        return False
    return not audience.fact_kinds or bool(entry.facts_of(*audience.fact_kinds))


def item_date(entry: Entry) -> str:
    """When an item happens: the latest date in its first sentence, or its event or promised date.

    "Between August 3, 2026 and August 28, 2026" gives August 28, when the
    last workers go.

    Args:
        entry: An entry.

    Returns:
        An ISO date, or "" if the entry gives none.
    """
    sentences = split_sentences(entry.text)
    found = [period_end(m) for m in DATE_PATTERN.finditer(sentences[0] if sentences else "") if m.group("month_year")]
    dates = [d.isoformat() for d in found if d] + [d for d in (entry.event_date, entry.expected_date) if d]
    return max(dates, default="")


def in_window(item: Item, audience: Audience, as_of: str) -> bool:
    """Whether an item is recent enough for a section with `past_days`.

    Args:
        item: The item.
        audience: Its section.
        as_of: The report's date, ISO.

    Returns:
        True when the section has no window, the item is dated within it
        or later, or it is undated but new or updated since the last report.
    """
    if not audience.past_days:
        return True
    when = item_date(item.entry)
    if not when:
        return item.status in ("new", "updated")
    return when >= (date.fromisoformat(as_of) - timedelta(days=audience.past_days)).isoformat()


def _phrases(entry: Entry, kinds: tuple[str, ...], limit: int) -> str:
    """Join the phrases of an entry's facts of some kinds, at most `limit` of them.

    Args:
        entry: An entry.
        kinds: Fact kinds.
        limit: Most phrases.

    Returns:
        The phrases, joined.
    """
    return "; ".join(f.phrase for f in entry.facts_of(*kinds)[:limit])


def _expected(entry: Entry, as_of: str) -> str:
    """Describe the promised date, noting when it has passed.

    Args:
        entry: An entry.
        as_of: The report's date, ISO.

    Returns:
        The phrase, or "".
    """
    if not entry.expected_when:
        return ""
    passed = " (date has passed)" if is_overdue(entry.expected_date, as_of) else ""
    return f"expected {entry.expected_when}{passed}"


def field_text(name: str, item: Item, as_of: str, limit: int) -> str:
    """Format one field of a list line.

    Args:
        name: A field from `ITEM_FIELDS` other than "place" and "status".
        item: The item.
        as_of: The edition's date, to tell past promises from future ones.
        limit: Most figures to show.

    Returns:
        The text, or "" when the entry has nothing for this field.
    """
    e = item.entry
    if name == "jobs_lost" and e.workers_affected:
        return f"{e.workers_affected} workers affected"
    simple = {
        "category": e.category if e.category != "Other" else "",
        "address": "; ".join(e.addresses),
        "expected": _expected(e, as_of),
        "warn": "WARN notice filed" if e.warn_notice else "",
        "union": e.union,
        "stage": stage_label(e.stage),
        "reason": e.reason,
        "role": "; ".join(named_roles(e)[:limit]),
        "money": _phrases(e, ("money",), limit),
        "area": _phrases(e, AREA_KINDS, limit),
    }
    if name in simple:
        return simple[name]
    return _phrases(e, (name,), limit)


def item_line(item: Item, audience: Audience, as_of: str, limit: int = 3) -> str:
    """Format an item as a Markdown list line.

    Args:
        item: The item.
        audience: Its audience, for the fields to show.
        as_of: The edition's date.
        limit: Most figures per field.

    Returns:
        For example "- New: **CARVANA** (Liverpool, Onondaga): 200 full-time jobs; $17 to $35 an hour".
    """
    e = item.entry
    label = STATUS_LABELS.get(item.status) if "status" in audience.fields else None
    line = "- " + (f"{label}: " if label else "") + f"**{e.company}**"
    place = ", ".join(p for p in (e.town, e.county) if p)
    if "place" in audience.fields and place:
        line += f" ({place})"
    skip = {"place", "status", "context"}
    context = context_sentence(e) if "context" in audience.fields else ""
    if e.reason and e.reason in context:
        skip.add("reason")  # already said in the context sentence
    details = [field_text(f, item, as_of, limit) for f in audience.fields if f not in skip]
    details = [d for d in details if d]
    line += ": " + "; ".join(details) if details else ""
    if context:
        line += f"  \n  *{context}*"
    return line


GENERIC_JOB_WORDS = frozenset({
    "job", "worker", "employee", "people", "person", "position", "staff", "employment", "workforce",
    "hire", "opening", "member", "listing", "personnel",
})  # fmt: skip
"""Jobs nouns that name no particular role."""


def named_roles(entry: Entry) -> list[str]:
    """Jobs phrases that name a role, such as "at least six new bus drivers".

    The report rarely names roles; most figures say only "jobs" or
    "workers", and those are left out.

    Args:
        entry: An entry.

    Returns:
        The phrases, in order.
    """
    return [f.phrase for f in entry.facts if f.is_jobs and f.unit and f.unit not in GENERIC_JOB_WORDS]


def context_sentence(entry: Entry) -> str:
    """DOL's own first sentence for an entry: usually the main event.

    Args:
        entry: An entry.

    Returns:
        The sentence, cut at a word boundary near `CONTEXT_CHARS`.

    Examples:
        >>> from cew.models import Entry, Section
        >>> context_sentence(Entry("A", "A", Section.LAYOFFS, "A closed. It had 5 workers."))
        'A closed.'
    """
    sentences = split_sentences(entry.text)
    sentence = sentences[0] if sentences else entry.text
    if len(sentence) <= CONTEXT_CHARS:
        return sentence
    return sentence[:CONTEXT_CHARS].rsplit(" ", 1)[0].rstrip(",;") + "…"


def model_data(item: Item) -> dict:
    """Describe an item for the model, with only facts from the report.

    Args:
        item: The item.

    Returns:
        A JSON-ready dict.
    """
    e = item.entry
    data = {
        "company": e.company,
        "status": item.status,
        "section": e.section.title,
        "place": ", ".join(p for p in (e.town, e.county) if p),
        "category": e.category,
        "stage": stage_label(e.stage),
        "reason": e.reason,
        "figures": [f.phrase for f in e.facts if f.kind not in ("other", "durations")],
        "promised_date": e.expected_when,
        "warn_notice": e.warn_notice,
        "union": e.union,
        "text": e.text[:SUMMARY_CHARS],
    }
    if item.track:
        data["first_listed_in_archive"] = item.track.first_seen
        data["editions_listed_in"] = len(item.track.appearances)
    return {k: v for k, v in data.items() if v not in ("", [], False, None)}
