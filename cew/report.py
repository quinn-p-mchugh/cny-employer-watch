"""Render an edition and its comparison as a Markdown report.

Each `section_*` function returns the lines for one report section, so
sections can be tested and reordered independently. Output must not
contain em dashes (it is published as-is).
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass

from cew.compare import Comparison
from cew.models import Edition, Entry, Section
from cew.stats import EditionStats, edition_stats

SOURCE_TITLE = "Central New York Expansions, Contractions and Labor Disputes"
DISCLAIMER = (
    "> Generated automatically from DOL's PDF. Counts and figures are pulled from the report's "
    "own wording by pattern matching; they are not official employment statistics. "
    "Check the PDF before relying on any single figure."
)
NOT_AVAILABLE = "n/a"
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


def entry_line(entry: Entry) -> str:
    """Format one entry as a single bullet's text.

    Args:
        entry: The entry.

    Returns:
        For example "**FEDEX** (Clay, Onondaga): 22 workers affected; WARN notice".
    """
    line = f"**{entry.company}**"
    place = ", ".join(p for p in (entry.town, entry.county) if p)
    if place:
        line += f" ({place})"
    details: list[str] = []
    if entry.workers_affected:
        details.append(f"{entry.workers_affected} workers affected")
    if entry.warn_notice:
        details.append("WARN notice")
    if entry.union:
        details.append(entry.union)
    if entry.job_mentions and entry.section is not Section.LAYOFFS:
        details.append("; ".join(entry.job_mentions[:MAX_JOB_MENTIONS]))
    if entry.wage_mentions:
        details.append("; ".join(entry.wage_mentions[:MAX_WAGE_MENTIONS]))
    if details:
        line += ": " + "; ".join(details)
    return line


def section_header(ctx: ReportContext) -> list[str]:
    """Title, source link, comparison note and disclaimer.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    cur = ctx.current
    lines = [
        f"# {cur.edition_month} edition, updated {cur.edition_date}",
        "",
        f"Source: NYS DOL, *{SOURCE_TITLE}*. [Original PDF]({ctx.pdf_url}). {cur.pages} pages.",
    ]
    if ctx.previous:
        link = f" ([PDF]({ctx.previous_pdf_url}))." if ctx.previous_pdf_url else "."
        lines.append(f"Compared with the edition updated {ctx.previous.edition_date}{link}")
    else:
        lines.append("This is the first archived edition, so it is a baseline listing, not a comparison.")
    return [*lines, "", DISCLAIMER, ""]


def section_glance(ctx: ReportContext) -> list[str]:
    """The "At a glance" table and the labor disputes note.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    s, p = ctx.stats, ctx.previous_stats

    def prev(value: int | None) -> str:
        return str(value) if p is not None else NOT_AVAILABLE

    lines = ["## At a glance", "", "| | This edition | Previous |", "|---|---|---|"]
    for section in (Section.EXPANSIONS, Section.LAYOFFS):
        lines.append(f"| {section.title} entries | {s.count(section)} | {prev(p.count(section) if p else None)} |")
    lines += [
        f"| Workers affected, as stated in layoff entries ({s.layoff_entries_with_number} of "
        f"{s.layoff_entries} give a number) | {s.layoff_workers_stated} | "
        f"{prev(p.layoff_workers_stated if p else None)} |",
        f"| WARN notices mentioned | {s.warn_notices} | {prev(p.warn_notices if p else None)} |",
        f"| Entries with possibly stale dates | {s.stale_entries} | {prev(p.stale_entries if p else None)} |",
    ]
    c = ctx.comparison
    if not c.baseline:
        lines.append(f"| New / removed / changed entries | {len(c.added)} / {len(c.removed)} / {len(c.changed)} | |")
    note = ctx.current.labor_disputes_note or "(see entries)"
    return [*lines, "", f"**Labor disputes / union activity:** {note}", ""]


def section_entry_group(title: str, keys: list[str], source: Edition) -> list[str]:
    """A list of whole entries, grouped by report section.

    Args:
        title: Heading, for example "New entries".
        keys: Keys of the entries to list.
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
                lines += [f"- {entry_line(entry)}", f"  > {entry.text}"]
            lines.append("")
    if not keys:
        lines += ["None.", ""]
    return lines


def section_changed(ctx: ReportContext) -> list[str]:
    """Entries whose wording changed, as word diffs.

    Args:
        ctx: Report context with a previous edition.

    Returns:
        Markdown lines.
    """
    keys = ctx.comparison.changed
    cur, old = ctx.current.by_key(), ctx.previous.by_key() if ctx.previous else {}
    match = ctx.comparison.matches
    lines = [
        f"## Changed entries ({len(keys)})",
        "",
        "Removed words are ~~struck through~~; added words are **bold**.",
        "",
    ]
    for k in keys:
        before = old[match[k]]
        renamed = f" (was **{before.company}**)" if before.company != cur[k].company else ""
        lines.append(f"- **{cur[k].company}**{renamed}: {word_diff(before.text, cur[k].text)}")
    if not keys:
        lines.append("None.")
    return [*lines, ""]


def section_moved(ctx: ReportContext) -> list[str]:
    """Entries that moved between sections.

    Args:
        ctx: Report context with a previous edition.

    Returns:
        Markdown lines, or none if nothing moved.
    """
    keys = ctx.comparison.moved
    if not keys or not ctx.previous:
        return []
    cur, old, match = ctx.current.by_key(), ctx.previous.by_key(), ctx.comparison.matches
    lines = ["## Moved between sections", ""]
    lines += [f"- **{cur[k].company}**: {old[match[k]].section.title} → {cur[k].section.title}" for k in keys]
    return [*lines, ""]


def section_layoffs(ctx: ReportContext) -> list[str]:
    """Every layoff and closing entry, one line each.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    lines = ["## Layoffs and closings", ""]
    lines += [f"- {entry_line(e)}" for e in ctx.current.in_section(Section.LAYOFFS)]
    return [*lines, ""]


def section_counties(ctx: ReportContext) -> list[str]:
    """Entry counts by county and section.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    counts = ctx.stats.entries_by_county
    lines = ["## Entries by county", "", "| County | Expansions | Layoffs |", "|---|---|---|"]
    for county in sorted({county for _, county in counts}):
        lines.append(
            f"| {county} | {counts.get((Section.EXPANSIONS, county), 0)} | "
            f"{counts.get((Section.LAYOFFS, county), 0)} |"
        )
    return [*lines, ""]


def section_stale(ctx: ReportContext) -> list[str]:
    """Sentences that promise a date already past.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    stale = [e for e in ctx.current.entries if e.stale_flags]
    lines = [
        f"## Possibly stale wording ({len(stale)})",
        "",
        f"Sentences that use future tense with a date before {ctx.current.edition_date}.",
        "",
    ]
    lines += [f"- **{e.company}**: {sentence}" for e in stale for sentence in e.stale_flags]
    return [*lines, ""]


def section_all_entries(ctx: ReportContext) -> list[str]:
    """Every entry by section, for a baseline edition.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines.
    """
    lines = ["## All entries", ""]
    for section in Section:
        group = ctx.current.in_section(section)
        if group:
            lines += [f"### {section.title} ({len(group)})", ""]
            lines += [f"- {entry_line(e)}" for e in group]
            lines.append("")
    return lines


def section_unclassified(ctx: ReportContext) -> list[str]:
    """Numbers that no rule in `config/facts.toml` classified.

    A number here that should have been caught means a word is missing
    from that file.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines, or none if every number was classified.
    """
    rows = [(e, f) for e in ctx.current.entries for f in e.facts_of("other")]
    if not rows:
        return []
    lines = [
        f"## Unclassified numbers ({len(rows)})",
        "",
        "Numbers the parser could not label. If one is a jobs figure, add its noun or verb to `config/facts.toml`.",
        "",
    ]
    lines += [f'- **{e.company}**: "{f.phrase}" in: {f.sentence}' for e, f in rows]
    return [*lines, ""]


def section_warnings(ctx: ReportContext) -> list[str]:
    """Parser warnings and low-confidence entries.

    Args:
        ctx: Report context.

    Returns:
        Markdown lines, or none if there is nothing to warn about.
    """
    low = [e for e in ctx.current.entries if e.low_confidence]
    if not low and not ctx.current.warnings:
        return []
    lines = ["## Parser warnings", ""]
    lines += [f"- {w}" for w in ctx.current.warnings]
    lines += [f"- Low-confidence entry: {e.text[:LOW_CONFIDENCE_PREVIEW]}…" for e in low]
    return [*lines, ""]


def render_report(ctx: ReportContext) -> str:
    """Render the full report.

    Args:
        ctx: Report context.

    Returns:
        The report as Markdown.
    """
    lines = section_header(ctx) + section_glance(ctx)
    if not ctx.comparison.baseline and ctx.previous:
        lines += section_entry_group("New entries", ctx.comparison.added, ctx.current)
        lines += section_entry_group("Removed entries", ctx.comparison.removed, ctx.previous)
        lines += section_changed(ctx) + section_moved(ctx)
    lines += section_layoffs(ctx) + section_counties(ctx) + section_stale(ctx)
    if ctx.comparison.baseline:
        lines += section_all_entries(ctx)
    lines += section_unclassified(ctx) + section_warnings(ctx)
    return "\n".join(lines)
