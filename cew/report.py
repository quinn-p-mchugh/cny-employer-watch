"""Write the page for one report: what it lists and what changed since the last one.

This is the site's full record of a report, in plain words. Each
`section_*` function returns the lines for one part, so parts can be
tested and reordered on their own. Output must not contain em dashes
(it is published as is).
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from cew.compare import Comparison
from cew.models import Edition, Entry, Section
from cew.prose import bold_name, display_name, first_sentence, join_words, long_date, pay_phrase, readable_text
from cew.stats import NO_COUNTY, EditionStats, edition_stats

SOURCE_TITLE = "Central New York Expansions, Contractions and Labor Disputes"
ABOUT = (
    "Figures on this page are the ones the report gives, picked out of its text automatically. "
    "They are not official employment statistics, and many items give none. "
    "Check the original report before relying on a single figure."
)
UNCHANGED_RUN_LIMIT = 16
"""Unchanged stretches longer than this many words are shortened in diffs."""
UNCHANGED_KEEP = 6
"""Words kept at each end of a shortened unchanged stretch."""
MAX_JOB_MENTIONS = 4
MAX_WAGE_MENTIONS = 3
LOW_CONFIDENCE_PREVIEW = 80


@dataclass(frozen=True)
class ReportContext:
    """Everything a report section needs.

    Attributes:
        current: The edition being described.
        previous: The edition before it, or None.
        comparison: How `current` differs from `previous`.
        pdf_url: Link to the current edition's PDF.
        previous_pdf_url: Link to the previous edition's PDF, or None.
    """

    current: Edition
    previous: Edition | None
    comparison: Comparison
    pdf_url: str
    previous_pdf_url: str | None = None

    @property
    def stats(self) -> EditionStats:
        """Counts for the current edition."""
        return edition_stats(self.current)

    @property
    def previous_stats(self) -> EditionStats | None:
        """Counts for the previous edition, if any."""
        return edition_stats(self.previous) if self.previous else None


def word_diff(old: str, new: str) -> str:
    """Show word-level changes as Markdown: ~~removed~~ **added**.

    Long unchanged stretches are shortened with an ellipsis.

    Args:
        old: Previous text.
        new: Current text.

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
            if len(same) > UNCHANGED_RUN_LIMIT:
                same = [*same[:UNCHANGED_KEEP], "…", *same[-UNCHANGED_KEEP:]]
            parts.append(" ".join(same))
        if op in ("delete", "replace"):
            parts.append("~~" + " ".join(a[i1:i2]) + "~~")
        if op in ("insert", "replace"):
            parts.append("**" + " ".join(b[j1:j2]) + "**")
    return " ".join(p for p in parts if p)


def _where(entry: Entry) -> str:
    """Where an item is: " in Cicero (Onondaga County)", " in Oswego County", or ""."""
    if entry.town and entry.county:
        return f" in {entry.town} ({entry.county} County)"
    if entry.town or entry.county:
        return f" in {entry.town or entry.county + ' County'}"
    return ""


def _facts(entry: Entry) -> list[str]:
    """The item's key figures as short phrases."""
    facts: list[str] = []
    if entry.workers_affected:
        facts.append(f"{entry.workers_affected:,} workers affected")
    if entry.section is not Section.LAYOFFS and entry.job_mentions:
        facts.append(join_words(entry.job_mentions[:MAX_JOB_MENTIONS]))
    if entry.wage_mentions:
        facts.append(pay_phrase(entry, MAX_WAGE_MENTIONS))
    return facts


def entry_line(entry: Entry) -> str:
    """Describe one item in a sentence or two: name, place and the key facts.

    Args:
        entry: The item.

    Returns:
        For example "**FedEx** in North Syracuse (Onondaga County): 22 workers
        affected, with a WARN notice filed. Reason given: the closing of its
        shipping center."
    """
    facts = _facts(entry)
    sentence = f"**{display_name(entry.company)}**{_where(entry)}" + (": " + join_words(facts) if facts else "")
    if entry.warn_notice:
        sentence += ", with a WARN notice filed" if facts else ": a WARN notice was filed"
    if entry.union:
        sentence += f". Workers are represented by {entry.union}"
    sentence += "."
    if entry.reason:
        sentence += f" Reason given: {entry.reason.removeprefix('due to ')}."
    return sentence


def entry_summary(entry: Entry) -> str:
    """The report's own first sentence, made readable, then figures and reasons it leaves out.

    Args:
        entry: The item.

    Returns:
        For example "**Crunch Fitness** will close its gym location in the DeWitt
        Town Center ... on September 18, 2026."
    """
    sentence = first_sentence(entry)
    # Bare job counts ("200 jobs") mean little out of their sentence, so only
    # workers affected and pay are added.
    facts = [f for f in _facts(entry) if f.endswith("workers affected") or f.startswith("pay of ")]
    extra = [f for f in facts if f.split(" workers")[0] not in sentence and f.removeprefix("pay of ") not in sentence]
    if entry.warn_notice and "WARN" not in sentence:
        extra.append("a WARN notice was filed")
    text = bold_name(sentence, entry)
    if extra:
        text += f" The report also mentions {join_words(extra)}."
    if entry.reason and entry.reason not in sentence:
        text += f" Reason given: {entry.reason.removeprefix('due to ')}."
    return text


def section_header(ctx: ReportContext) -> list[str]:
    """Title, where the report comes from, what it is compared with, and how to read it.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    cur = ctx.current
    lines = [
        f"# The {cur.edition_month} report, updated {long_date(cur.edition_date)}",
        "",
        f"This page covers the New York State Department of Labor's *{SOURCE_TITLE}* report "
        f"([original, {cur.pages} pages]({ctx.pdf_url})).",
    ]
    if ctx.previous:
        link = f" ([original]({ctx.previous_pdf_url}))" if ctx.previous_pdf_url else ""
        lines[-1] += f" It is compared with the report updated {long_date(ctx.previous.edition_date)}{link}."
    else:
        lines[-1] += " It is the first report in this archive, so there is nothing earlier to compare it with."
    return [*lines, "", ABOUT, ""]


def _with_previous(now: int, before: int | None) -> str:
    """Write a count, with the last report's count when there is one: "83 (79 in the last report)"."""
    return f"{now:,}" if before is None else f"{now:,} ({before:,} in the last report)"


def section_glance(ctx: ReportContext) -> list[str]:
    """The main counts, as short sentences.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    s, p = ctx.stats, ctx.previous_stats

    def prev(value_of):
        return value_of(p) if p else None

    lines = [
        "## At a glance",
        "",
        f"- Businesses opening, growing or planning projects: "
        f"{_with_previous(s.count(Section.EXPANSIONS), prev(lambda x: x.count(Section.EXPANSIONS)))}",
        f"- Businesses closing or cutting jobs: "
        f"{_with_previous(s.count(Section.LAYOFFS), prev(lambda x: x.count(Section.LAYOFFS)))}",
        f"- Workers affected by layoffs, where the report gives a number: "
        f"{_with_previous(s.layoff_workers_stated, prev(lambda x: x.layoff_workers_stated))} "
        f"({s.layoff_entries_with_number} of {s.layoff_entries} layoff items give one)",
        f"- WARN notices (the advance warning New York requires before larger layoffs): "
        f"{_with_previous(s.warn_notices, prev(lambda x: x.warn_notices))}",
        "- Items with a promised date that has passed: "
        f"{_with_previous(s.stale_entries, prev(lambda x: x.stale_entries))}",
    ]
    c = ctx.comparison
    if not c.baseline:
        lines.append(
            f"- Since the last report: {len(c.added)} added, {len(c.changed)} updated and {len(c.removed)} dropped"
        )
    note = ctx.current.labor_disputes_note or "see the items below"
    return [*lines, "", f"**Strikes and union activity:** {note}", ""]


def section_entry_group(title: str, keys: list[str], source: Edition) -> list[str]:
    """Whole items under a heading, grouped by part of the report, with the report's own text.

    Args:
        title: Heading, for example "Added since the last report".
        keys: Keys of the items to list.
        source: Edition the keys belong to.

    Returns:
        Markdown lines.
    """
    by_key = source.by_key()
    lines = [f"## {title} ({len(keys)})", ""]
    for section in Section:
        group = [by_key[k] for k in keys if by_key[k].section is section]
        if group:
            lines += [f"### {section.title}", ""]
            for entry in group:
                lines += [f"- {entry_line(entry)}", f"  > {readable_text(entry.text, entry)}"]
            lines.append("")
    if not keys:
        lines += ["None.", ""]
    return lines


def section_changed(ctx: ReportContext) -> list[str]:
    """Items whose wording changed, showing exactly what changed.

    Args:
        ctx: Report context with a previous edition.

    Returns:
        Markdown lines.
    """
    keys = ctx.comparison.changed
    cur, old = ctx.current.by_key(), ctx.previous.by_key() if ctx.previous else {}
    match = ctx.comparison.matches
    lines = [
        f"## Updated since the last report ({len(keys)})",
        "",
        "Words the report removed are ~~struck through~~; words it added are **bold**.",
        "",
    ]
    for k in keys:
        before = old[match[k]]
        renamed = f" (listed before as {display_name(before.company)})" if before.company != cur[k].company else ""
        lines.append(f"- **{display_name(cur[k].company)}**{renamed}: {word_diff(before.text, cur[k].text)}")
    if not keys:
        lines.append("None.")
    return [*lines, ""]


def section_moved(ctx: ReportContext) -> list[str]:
    """Items that moved between parts of the report, such as from openings to closings.

    Args:
        ctx: Report context with a previous edition.

    Returns:
        Markdown lines, or none if nothing moved.
    """
    keys = ctx.comparison.moved
    if not keys or not ctx.previous:
        return []
    cur, old, match = ctx.current.by_key(), ctx.previous.by_key(), ctx.comparison.matches
    lines = ["## Moved to another part of the report", ""]
    lines += [
        f'- **{display_name(cur[k].company)}** moved from "{old[match[k]].section.title}" '
        f'to "{cur[k].section.title}".'
        for k in keys
    ]
    return [*lines, ""]


def section_layoffs(ctx: ReportContext) -> list[str]:
    """Every layoff and closing.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    lines = ["## Layoffs and closings", ""]
    lines += [f"- {entry_summary(e)}" for e in ctx.current.in_section(Section.LAYOFFS)]
    return [*lines, ""]


def section_counties(ctx: ReportContext) -> list[str]:
    """How many items fall in each county.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    counts = ctx.stats.entries_by_county
    lines = [
        "## Where the activity is",
        "",
        "| County | Opening or growing | Closing or cutting jobs |",
        "|---|---|---|",
    ]
    for county in sorted({county for _, county in counts}, key=lambda c: (c == NO_COUNTY, c)):
        name = "County not named" if county == NO_COUNTY else county
        lines.append(
            f"| {name} | {counts.get((Section.EXPANSIONS, county), 0)} | {counts.get((Section.LAYOFFS, county), 0)} |"
        )
    return [*lines, ""]


def section_stale(ctx: ReportContext) -> list[str]:
    """Sentences that promise something by a date that has already passed.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    stale = [e for e in ctx.current.entries if e.stale_flags]
    lines = [
        f"## Promised dates that have passed ({len(stale)})",
        "",
        f"These sentences say something will happen by a date before {long_date(ctx.current.edition_date)}. "
        "The report may simply not have been updated; they are worth checking, not proof of a problem.",
        "",
    ]
    lines += [
        f"- **{display_name(e.company)}**: {readable_text(sentence, e)}" for e in stale for sentence in e.stale_flags
    ]
    return [*lines, ""]


def entry_anchor(entry: Entry) -> str:
    """The id of an item's line in its report page, so other pages can link to it.

    Keys are unique within a report, so the id is too.

    Args:
        entry: An item.

    Returns:
        For example "entry-ttm-technologies".

    Examples:
        >>> from cew.models import Entry, Section
        >>> entry_anchor(Entry("TRADER JOE", "TRADER JOE'S", Section.EXPANSIONS, ""))
        'entry-trader-joe'
    """
    return "entry-" + re.sub(r"[^a-z0-9]+", "-", entry.key.lower()).strip("-")


def section_all_entries(ctx: ReportContext) -> list[str]:
    """Every item, by part of the report, each with an anchor other pages link to.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    title = "## Every item" if ctx.comparison.baseline else "## Every item in this report"
    lines = [title, ""]
    if not ctx.comparison.baseline:
        lines += ["Each item as it reads now, whether or not it changed.", ""]
    for section in Section:
        group = ctx.current.in_section(section)
        if group:
            lines += [f"### {section.title} ({len(group)})", ""]
            lines += [f'- <span id="{entry_anchor(e)}"></span>{entry_summary(e)}' for e in group]
            lines.append("")
    return lines


def section_unclassified(ctx: ReportContext) -> list[str]:
    """Numbers the parser could not label, for maintainers.

    A number here that should have been caught means a word is missing
    from `config/facts.toml`.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines, or none if every number was labeled.
    """
    rows = [(e, f) for e in ctx.current.entries for f in e.facts_of("other")]
    if not rows:
        return []
    lines = [
        f"## For maintainers: numbers not recognized ({len(rows)})",
        "",
        "The parser could not tell what these numbers count. If one is a jobs figure, "
        "add its noun or verb to `config/facts.toml`.",
        "",
    ]
    lines += [f'- **{display_name(e.company)}**: "{f.phrase}", in: {readable_text(f.sentence, e)}' for e, f in rows]
    return [*lines, ""]


def section_warnings(ctx: ReportContext) -> list[str]:
    """Problems the parser noticed, for maintainers.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines, or none if there is nothing to warn about.
    """
    low = [e for e in ctx.current.entries if e.low_confidence]
    if not low and not ctx.current.warnings:
        return []
    lines = ["## For maintainers: parser warnings", ""]
    lines += [f"- {w}" for w in ctx.current.warnings]
    lines += [f"- No company name found in: {e.text[:LOW_CONFIDENCE_PREVIEW]}…" for e in low]
    return [*lines, ""]


def render_report(ctx: ReportContext) -> str:
    """Write the whole page.

    Args:
        ctx: Report context.

    Returns:
        The page as Markdown.
    """
    lines = section_header(ctx) + section_glance(ctx)
    if not ctx.comparison.baseline and ctx.previous:
        lines += section_entry_group("Added since the last report", ctx.comparison.added, ctx.current)
        lines += section_entry_group("Dropped since the last report", ctx.comparison.removed, ctx.previous)
        lines += section_changed(ctx) + section_moved(ctx)
    lines += section_layoffs(ctx) + section_counties(ctx) + section_stale(ctx)
    lines += section_all_entries(ctx)
    lines += section_unclassified(ctx) + section_warnings(ctx)
    return "\n".join(lines)
