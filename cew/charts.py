"""Accessible charts for each edition, as PNG for the newsletter and HTML for the site.

Charts are built with Altair (Vega-Lite). PNGs are rendered by vl-convert,
a self-contained package, so no browser is needed. Every chart is written
for every edition; `newsletter.toml` picks which go in the draft, and the
rest are offered in the draft issue to paste in by hand.

Accessibility rules every chart follows:

- Openings and closings sit in separate panels or rows and carry text
  labels, so color is never the only cue.
- Every bar or point is labeled in dark text; the orange fill is below 3:1
  contrast on white, so labels are required, not decoration.
- Colors are a colorblind-safe pair (checked with a palette validator:
  worst colorblind difference 26.6, well above the 8 target).
- Text is large (14px labels, 18px titles at phone width) on a solid white
  background, so images stay readable in dark-mode email.
- Each mark has its own screen-reader label; label text is hidden from
  screen readers so values are not read twice.
- Each chart has a takeaway title, alt text listing every value, and its
  numbers as plain sentences for the newsletter and the site.
- No dual axes, pies, stacked bars, or rainbow scales.

Honest-scale rules for jobs figures:

- Only entries whose latest mentioned year is recent count toward jobs
  totals, so old news DOL still carries (a 2022 hiring item) does not
  inflate them.
- Projects above `megaproject_jobs` are left out of jobs bars and named in
  the subtitle, so one project does not flatten every other bar.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import altair as alt
import vl_convert as vlc

from cew.compare import Comparison
from cew.dates import latest_year
from cew.events import pipeline_stages, stage_label
from cew.models import Edition, Entry, Section
from cew.prose import display_name, long_date, short_months

OPENINGS_COLOR = "#257de0"
"""Blue, categorical slot 1. 3.9:1 on white."""

CLOSINGS_COLOR = "#f47230"
"""Orange, categorical slot 2. 2.9:1 on white, so every mark carries a label."""

INK = "#191919"
SECONDARY_INK = "#555555"
"""Axis and subtitle text; 7.5:1 on white."""

BASELINE = "#c2c2c2"
SURFACE = "#ffffff"
FONT = "system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif"

WIDTH = 560
"""Chart width in CSS pixels; fits a phone screen and Substack's column."""

LABEL_WIDTH = 210
"""Room for row labels at the left."""

PNG_SCALE = 2
"""PNG pixel density, for sharp images on high-resolution screens."""

ROW_HEIGHT = 30
MAX_ROWS = 12
"""Most rows in one chart; the rest fold into "Everything else" or are left out."""

OTHER = "Everything else"
NOT_STATED = "Not stated"


@dataclass
class ChartInfo:
    """One rendered chart and its words.

    Attributes:
        name: File stem and the name used in `newsletter.toml`, such as "sectors".
        title: Takeaway title shown above the chart.
        alt: Full description: what the chart is and every value in it.
            Used where the numbers are not printed next to the chart.
        lines: The same data as plain sentences, for readers who skip images.
        audience: Who the chart is mainly for, shown in the draft's gallery.
        files: Paths of the written files by extension ("png", "html").
        spec: The Vega-Lite spec, as written into the HTML page.
        notes: Markdown lines to print under the chart wherever it appears,
            such as calendar items later than the dates it shows.
        fluid: On the website, size the chart to the window's width (less
            `FLUID_MARGIN` on each side and room for its labels) instead of
            its fixed width.
    """

    name: str
    title: str
    alt: str
    lines: list[str]
    audience: str = ""
    files: dict[str, Path] = field(default_factory=dict)
    spec: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    fluid: bool = False

    @property
    def short_alt(self) -> str:
        """Brief alt text for places that print `lines` right under the image."""
        return f"{self.title}. {self.alt.split('. ')[0]}. The numbers follow in text."


@dataclass(frozen=True)
class ChartContext:
    """Everything the charts are built from.

    Attributes:
        editions: Editions up to and including the one charted, oldest first.
        comparison: The charted edition compared with the one before it.
        megaproject_jobs: Jobs figures above this are left out of jobs bars.
        recent_years: Jobs figures count only if the entry mentions a year
            at least this recent relative to the edition's year (1 means
            this year or last year).
        upcoming_days: How far ahead the "coming up" timeline looks.
        profiles: Entry key to company profile slug, for drill-down links.
    """

    editions: list[Edition]
    comparison: Comparison
    megaproject_jobs: int = 5000
    recent_years: int = 1
    upcoming_days: int = 180
    profiles: dict[str, str] = field(default_factory=dict)

    def table_url(self, edition_id: str | None = None, **filters: str) -> str:
        """Link from a chart page to the employer table, filtered.

        Args:
            edition_id: Which edition's table; the charted one by default.
            **filters: Table filters by name (kind, category, county, town,
                stage, theme, status, q, sort). Empty values are left out.

        Returns:
            A relative URL.
        """
        query = urlencode({k: v for k, v in filters.items() if v})
        return f"../../tables/{edition_id or self.edition.edition_id}.html" + (f"?{query}" if query else "")

    def profile_url(self, entry: Entry) -> str:
        """Link from a chart page to an employer's profile, or the table searched for it.

        Args:
            entry: An entry in the charted edition.

        Returns:
            A relative URL.
        """
        slug = self.profiles.get(entry.key)
        return f"../../companies/{slug}.html" if slug else self.table_url(q=entry.company)

    @property
    def edition(self) -> Edition:
        """The edition being charted."""
        return self.editions[-1]

    @property
    def today(self) -> date:
        """The edition's update date."""
        return date.fromisoformat(self.edition.edition_date)


# ---------------------------------------------------------------- helpers


def _theme() -> dict:
    """Vega-Lite config shared by every chart.

    Returns:
        The config, for `alt.Chart.configure`.
    """
    return {
        "background": SURFACE,
        "font": FONT,
        "padding": 12,
        "view": {"stroke": None},
        "title": {"fontSize": 18, "fontWeight": 600, "color": INK, "anchor": "start", "offset": 12,
                  "subtitleFontSize": 14, "subtitleColor": SECONDARY_INK, "subtitleLineHeight": 18},
        "axis": {"labelFontSize": 14, "titleFontSize": 14, "labelColor": INK, "titleColor": SECONDARY_INK,
                 "domainColor": BASELINE, "tickColor": BASELINE, "grid": False, "labelLimit": LABEL_WIDTH},
        "header": {"labelFontSize": 15, "labelFontWeight": 600, "labelColor": INK, "titleFontSize": 0},
        "text": {"fontSize": 14, "color": INK},
        "concat": {"spacing": 16},
    }  # fmt: skip


def plural(n: int, word: str) -> str:
    """Write a count with its noun: "1 opening", "2 openings".

    Args:
        n: The count.
        word: Singular noun.

    Returns:
        The phrase.

    Examples:
        >>> plural(1, "closing"), plural(0, "closing"), plural(2, "business")
        ('1 closing', '0 closings', '2 businesses')
    """
    if n == 1:
        return f"{n} {word}"
    return f"{n} {word}es" if word.endswith("s") else f"{n} {word}s"


def _kind(section: Section) -> str:
    """Panel name for a section.

    Args:
        section: A report section.

    Returns:
        "Openings" or "Closings".
    """
    return "Openings" if section is Section.EXPANSIONS else "Closings"


NAME_CHARS = 30
"""Row labels longer than this are cut with an ellipsis."""


def _name(entry: Entry) -> str:
    """A company name in normal capitals, cut to fit a row label.

    Args:
        entry: An entry.

    Returns:
        The name, at most `NAME_CHARS` long.
    """
    name = display_name(entry.company)
    return name if len(name) <= NAME_CHARS else name[: NAME_CHARS - 1].rstrip(" ,") + "…"


def _place(entry: Entry) -> str:
    """Town, else county, else "Not stated".

    Args:
        entry: An entry.

    Returns:
        The place.
    """
    return entry.town or entry.county or NOT_STATED


def _business(entries: list[Entry]) -> list[Entry]:
    """Entries in the openings and closings sections.

    Args:
        entries: Entries.

    Returns:
        The entries, without labor disputes.
    """
    return [e for e in entries if e.section is not Section.LABOR_DISPUTES]


def is_recent(entry: Entry, edition_year: int, recent_years: int) -> bool:
    """Check whether an entry is current news rather than an old item still carried.

    Args:
        entry: An entry.
        edition_year: The edition's year.
        recent_years: How many years back still counts as recent.

    Returns:
        True if the entry mentions no year or a recent one.
    """
    year = latest_year(entry.text)
    return year is None or year >= edition_year - recent_years


def jobs_added(entry: Entry) -> int:
    """The largest new-jobs figure an entry states (largest, not total, to avoid double counting).

    Args:
        entry: An entry.

    Returns:
        The figure, or 0.
    """
    values = [f.value_max or f.value or 0 for f in entry.facts_of("jobs_new")]
    return int(max(values, default=0))


def jobs_lost(entry: Entry) -> int:
    """Workers affected by a layoff or closing, as stated.

    Args:
        entry: An entry.

    Returns:
        The figure, or 0.
    """
    if entry.workers_affected:
        return entry.workers_affected
    values = [f.value_max or f.value or 0 for f in entry.facts_of("jobs_lost")]
    return int(max(values, default=0))


@dataclass(frozen=True)
class JobsFilter:
    """Which entries' jobs figures count, and what was left out.

    Attributes:
        counted: Entries whose figures count.
        megaprojects: Entries left out for being above the size cap.
        old: Entries left out as old news.
    """

    counted: list[Entry]
    megaprojects: list[Entry]
    old: list[Entry]

    def note(self, cap: int) -> str:
        """One line on what was left out, for a subtitle.

        Args:
            cap: The size cap.

        Returns:
            The note, or "" if nothing was left out.
        """
        parts = []
        if self.megaprojects:
            names = ", ".join(display_name(e.company) for e in self.megaprojects)
            parts.append(f"projects over {cap:,} jobs ({names}) left out")
        if self.old:
            parts.append(f"{plural(len(self.old), 'older item')} left out")
        note = "; ".join(parts)
        return note[:1].upper() + note[1:]


def filter_jobs(ctx: ChartContext, entries: list[Entry]) -> JobsFilter:
    """Split entries into those whose jobs figures count and those left out.

    Args:
        ctx: Chart context.
        entries: Entries to filter.

    Returns:
        The split.
    """
    year = ctx.today.year
    old = [e for e in entries if not is_recent(e, year, ctx.recent_years) and (jobs_added(e) or jobs_lost(e))]
    big = [e for e in entries if e not in old and jobs_added(e) > ctx.megaproject_jobs]
    counted = [e for e in entries if e not in old and e not in big]
    return JobsFilter(counted, big, old)


@dataclass(frozen=True)
class Panel:
    """One column of bars in a multi-panel chart.

    Attributes:
        title: Panel heading, such as "Openings".
        color: Bar color.
        noun: Singular noun for screen-reader labels, such as "opening".
    """

    title: str
    color: str
    noun: str


def _panels_chart(rows: list[dict], panels: list[Panel], title: str, subtitle: str) -> alt.HConcatChart:
    """Side-by-side bar panels that share one row order.

    Each panel has its own scale, since panels can measure different
    things (counts in one, jobs in another); there is never more than one
    scale per panel.

    Args:
        rows: {"label", "panel", "value", "text"} dicts. "text" is the bar
            label (defaults to the value).
        panels: Panels, left to right.
        title: Takeaway title.
        subtitle: What is counted, and anything left out.

    Returns:
        The chart.
    """
    order = list(dict.fromkeys(r["label"] for r in rows))
    for r in rows:
        noun = next(p.noun for p in panels if p.title == r["panel"])
        r.setdefault("text", f"{r['value']:,}")
        r["description"] = f"{r['label']}: {plural(r['value'], noun) if noun else r['text']}"
    panel_width = (WIDTH - LABEL_WIDTH) // len(panels)
    charts = []
    for i, panel in enumerate(panels):
        base = alt.Chart(alt.Data(values=rows), title=alt.TitleParams(panel.title, fontSize=15, anchor="start"))
        base = base.transform_filter(alt.datum.panel == panel.title)
        y = alt.Y("label:N", sort=order, title=None, axis=alt.Axis() if i == 0 else None)
        x = alt.X("value:Q", title=None, axis=None, scale=alt.Scale(domainMin=0))
        bars = base.mark_bar(height=18, cornerRadiusEnd=4, color=panel.color, cursor="pointer").encode(
            y=y, x=x, description=alt.Description("description:N"), href=alt.Href("href:N"),
            tooltip=[alt.Tooltip("label:N", title="Row"), alt.Tooltip("text:N", title=panel.title)],
        )  # fmt: skip
        labels = base.mark_text(align="left", dx=6, fontSize=14, color=INK, aria=False).encode(y=y, x=x, text="text:N")
        charts.append((bars + labels).properties(width=panel_width, height=ROW_HEIGHT * len(order)))
    return (
        alt.hconcat(*charts)
        .properties(title=alt.TitleParams(title, subtitle=[s for s in short_months(subtitle).split("\n") if s]))
        .configure(**_theme())
    )


def _single_bars(rows: list[dict], title: str, subtitle: str, color: str = OPENINGS_COLOR) -> alt.LayerChart:
    """One column of labeled horizontal bars.

    Args:
        rows: {"label", "value", "text", "description"} dicts, in display order.
        title: Takeaway title.
        subtitle: What is counted.
        color: Bar color.

    Returns:
        The chart.
    """
    order = [r["label"] for r in rows]
    base = alt.Chart(alt.Data(values=rows))
    y = alt.Y("label:N", sort=order, title=None)
    x = alt.X("value:Q", title=None, axis=None, scale=alt.Scale(domainMin=0))
    bars = base.mark_bar(height=18, cornerRadiusEnd=4, color=color, cursor="pointer").encode(
        y=y, x=x, description=alt.Description("description:N"), href=alt.Href("href:N"),
        tooltip=[alt.Tooltip("label:N"), alt.Tooltip("text:N")],
    )  # fmt: skip
    labels = base.mark_text(align="left", dx=6, fontSize=14, color=INK, aria=False).encode(y=y, x=x, text="text:N")
    return (
        (bars + labels)
        .properties(
            width=WIDTH - LABEL_WIDTH,
            height=ROW_HEIGHT * len(rows),
            title=alt.TitleParams(title, subtitle=[s for s in short_months(subtitle).split("\n") if s]),
        )
        .configure(**_theme())
    )


def _openings_or_closings(n: int) -> str:
    """Count openings and closings in words: "1 opening or closing", "3 openings and closings".

    Args:
        n: The count.

    Returns:
        The phrase.
    """
    return f"{n} opening or closing" if n == 1 else f"{n} openings and closings"


def _layoffs_or_closings(n: int) -> str:
    """Count layoffs in words: "1 layoff or closing", "21 layoffs and closings".

    Args:
        n: The count.

    Returns:
        The phrase.
    """
    return f"{n} layoff or closing" if n == 1 else f"{n} layoffs and closings"


def _info(name: str, title: str, subtitle: str, lines: list[str], audience: str, form: str) -> ChartInfo:
    """Build a chart's words: alt text from its form, subtitle, and lines.

    Args:
        name: The chart's name.
        title: Its title.
        subtitle: Its subtitle; the first line is used.
        lines: Its numbers as sentences.
        audience: Who it is mainly for.
        form: What kind of chart it is, such as "Bar chart".

    Returns:
        The chart's words.
    """
    first_line = subtitle.split("\n")[0].rstrip(".")
    first_line = first_line[:1].lower() + first_line[1:]  # keep month and place names capitalized
    alt_text = f"{form}: {first_line}. " + " ".join(lines)
    return ChartInfo(name, title, alt_text, lines, audience)


# ----------------------------------------------------------------- charts


def _sector_tally(entries: list[Entry], counted: list[Entry]) -> tuple[dict[str, dict[str, int]], list[str]]:
    """Openings, closings, and jobs added and lost, by industry, with the smallest rolled into "Everything else".

    Args:
        entries: Openings and closings.
        counted: Entries whose jobs figures count (see `filter_jobs`).

    Returns:
        (counts by industry and panel, industries to show in order).
    """
    counted_ids = set(map(id, counted))
    by_cat: dict[str, dict[str, int]] = {}
    for e in entries:
        row = by_cat.setdefault(e.category or "Other", {"Openings": 0, "Closings": 0, "Jobs added": 0, "Jobs lost": 0})
        row[_kind(e.section)] += 1
        if id(e) in counted_ids:
            row["Jobs added"] += jobs_added(e)
            row["Jobs lost"] += jobs_lost(e) if e.section is Section.LAYOFFS else 0
    ranked = sorted(by_cat, key=lambda c: (c == "Other", -(by_cat[c]["Openings"] + by_cat[c]["Closings"])))
    if len(ranked) >= MAX_ROWS:
        by_cat[OTHER] = {k: sum(by_cat[c][k] for c in ranked[MAX_ROWS - 1 :]) for k in by_cat[ranked[0]]}
        return by_cat, [*ranked[: MAX_ROWS - 1], OTHER]
    return by_cat, ranked


def sectors_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Sector scorecard: openings, closings, and stated jobs added and lost, by industry.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words.
    """
    entries = _business(ctx.edition.entries)
    jobs = filter_jobs(ctx, entries)
    by_cat, shown = _sector_tally(entries, jobs.counted)
    panels = [
        Panel("Openings", OPENINGS_COLOR, "opening"),
        Panel("Closings", CLOSINGS_COLOR, "closing"),
        Panel("Jobs added", OPENINGS_COLOR, "new job"),
        Panel("Jobs lost", CLOSINGS_COLOR, "lost job"),
    ]
    links = {
        "Openings": {"kind": "Opening"},
        "Closings": {"kind": "Closing"},
        "Jobs added": {"kind": "Opening", "sort": "jobs-desc"},
        "Jobs lost": {"kind": "Closing", "sort": "jobs-asc"},
    }
    rows: list[dict[str, Any]] = [
        {"label": c, "panel": p.title, "value": by_cat[c][p.title],
         "href": ctx.table_url(category="" if c == OTHER else c, **links[p.title])}
        for c in shown for p in panels
    ]  # fmt: skip
    lead = max(shown, key=lambda c: by_cat[c]["Jobs added"] - by_cat[c]["Jobs lost"])
    title = f"{lead} is adding the most jobs"
    note = jobs.note(ctx.megaproject_jobs)
    subtitle = "Businesses and the jobs the report gives, by industry\n" + (note + "." if note else "")
    lines = [
        f"{c}: {plural(by_cat[c]['Openings'], 'opening')}, {plural(by_cat[c]['Closings'], 'closing')}, "
        f"{by_cat[c]['Jobs added']:,} jobs added, and {by_cat[c]['Jobs lost']:,} lost."
        for c in shown
    ]
    if note:
        lines.append(note + ".")
    lines.append("Many entries give no jobs figure, so jobs totals undercount.")
    info = _info("sectors", title, subtitle, lines, "Everyone", "Table of bar charts")
    return _panels_chart(rows, panels, title, subtitle), info


def changes_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """What changed since the last edition: new, updated, and dropped entries by industry.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words, or None for a first (baseline) edition.
    """
    c = ctx.comparison
    if c.baseline or len(ctx.editions) < 2:
        return None
    current, previous = ctx.edition.by_key(), ctx.editions[-2].by_key()
    tally: dict[str, Counter] = {}
    for key, panel, source in [
        *((k, "New", current) for k in c.added),
        *((k, "Updated", current) for k in c.updated),
        *((k, "Dropped", previous) for k in c.removed),
    ]:
        tally.setdefault(source[key].category or "Other", Counter())[panel] += 1
    if not tally:
        return None
    order = sorted(tally, key=lambda k: -sum(tally[k].values()))[:MAX_ROWS]
    panels = [
        Panel("New", OPENINGS_COLOR, "new entry"),
        Panel("Updated", OPENINGS_COLOR, "updated entry"),
        Panel("Dropped", CLOSINGS_COLOR, "dropped entry"),
    ]

    def link(category: str, panel: str) -> str:
        """The table, filtered to one bar's entries.

        Args:
            category: The bar's industry.
            panel: "New", "Updated", or "Dropped".

        Returns:
            A relative URL; dropped entries link to the previous report's table.
        """
        if panel == "Dropped":
            return ctx.table_url(ctx.editions[-2].edition_id, category=category)
        return ctx.table_url(category=category, status=panel)

    rows = [{"label": k, "panel": p.title, "value": tally[k][p.title], "href": link(k, p.title)}
            for k in order for p in panels]  # fmt: skip
    title = f"{len(c.added)} new, {len(c.updated)} updated, {len(c.removed)} dropped since the last report"
    subtitle = f"Changes by industry since the report of {long_date(ctx.editions[-2].edition_date)}"
    lines = [
        f"{k}: {tally[k]['New']} new, {tally[k]['Updated']} updated, {tally[k]['Dropped']} dropped." for k in order
    ]
    info = _info("changes", title, subtitle, lines, "Everyone", "Table of bar charts")
    return _panels_chart(rows, panels, title, subtitle), info


def _timeline(
    entries: list[Entry], name: str, title: str, subtitle: str, ctx: ChartContext, audience: str
) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Named events placed on a date axis, one row each, labeled in words.

    Openings are blue circles, closings orange squares; dates already
    past are drawn hollow. Every point also has a text label, so neither
    color nor shape carries meaning alone.

    Args:
        entries: Entries with an `expected_date`, any order.
        name: Chart name.
        title: Takeaway title.
        subtitle: What is shown.
        ctx: Chart context, for the edition date and profile links.
        audience: Who the chart is for.

    Returns:
        The chart and its words, or None if there are no entries.
    """
    if not entries:
        return None
    today = ctx.today
    now = today.isoformat()
    upcoming = sorted((e for e in entries if e.expected_date >= now), key=lambda e: e.expected_date)
    passed = sorted((e for e in entries if e.expected_date < now), key=lambda e: e.expected_date, reverse=True)
    entries = sorted((upcoming + passed)[:MAX_ROWS], key=lambda e: e.expected_date)
    rows: list[dict[str, Any]] = []
    for e in entries:
        past = e.expected_date < today.isoformat()
        stage = stage_label(e.stage) or ("Opening" if e.section is Section.EXPANSIONS else "Closing")
        text = f"{stage}, {e.expected_when}" + (" (date passed)" if past else "")
        rows.append({
            "label": _name(e), "date": e.expected_date, "kind": _kind(e.section), "text": text,
            "when": short_months(f"{stage}, {e.expected_when}"), "company": display_name(e.company),
            "href": ctx.profile_url(e),
        })  # fmt: skip
    order = [r["label"] for r in rows]
    # "Date passed" and the hollow marker are worked out when the chart is
    # drawn, against the same "today" as the today line, so they always agree.
    base = alt.Chart(alt.Data(values=rows)).transform_calculate(
        passed="toDate(datum.date) < now()",
        shown=f"datum.when + (datum.passed ? '{DATE_PASSED}' : '')",
        description="datum.company + ': ' + datum.shown",
    )
    y = alt.Y("label:N", sort=order, title=None)
    x = alt.X(
        "date:T", title=None, axis=alt.Axis(format="%b %Y", labelAngle=0, tickCount=4, grid=True, gridColor="#e7e7e7")
    )
    kinds = [k for k in ("Openings", "Closings") if any(r["kind"] == k for r in rows)]
    colors = {"Openings": OPENINGS_COLOR, "Closings": CLOSINGS_COLOR}
    kind_scale = alt.Scale(domain=kinds, range=[colors[k] for k in kinds])
    points = base.mark_point(size=160, strokeWidth=2.5, opacity=1, cursor="pointer").encode(
        href=alt.Href("href:N"),
        y=y, x=x,
        color=alt.Color("kind:N", scale=kind_scale, legend=alt.Legend(title=None, orient="top", labelFontSize=14)),
        shape=alt.Shape("kind:N", scale=alt.Scale(domain=kinds, range=["circle" if k == "Openings" else "square"
                                                                       for k in kinds]),
                        legend=None),
        fill=alt.condition("!datum.passed", alt.Color("kind:N", scale=kind_scale, legend=None),
                           alt.value(SURFACE)),
        description=alt.Description("description:N"),
        tooltip=[alt.Tooltip("label:N", title="Employer"), alt.Tooltip("shown:N", title="When")],
    )  # fmt: skip
    labels = base.mark_text(align="left", dx=12, fontSize=13, color=INK, aria=False).encode(y=y, x=x, text="shown:N")
    chart = (
        (today_line() + points + labels)
        .properties(width=WIDTH - LABEL_WIDTH - 60, height=ROW_HEIGHT * len(rows),
                    title=alt.TitleParams(title, subtitle=short_months(subtitle)))
        .configure(**_theme())
    )  # fmt: skip
    lines = [f"{r['label']}: {r['text']}." for r in rows]
    return chart, _info(name, title, subtitle, lines, audience, "Timeline")


DATE_PASSED = " (date passed)"
TODAY_COLOR = "#767676"
"""Mid gray: 4.5:1 on white for the label, light enough that the line does not hide text it crosses."""


def today_line(label: bool = True) -> alt.LayerChart | alt.FacetChart:
    """A dashed vertical line at today's date, labeled with the date.

    "Today" is when the chart is drawn: the reader's date on the site, the
    build date in a newsletter image. The label spells the date out so an
    image read later is not misleading.

    Args:
        label: Write the date next to the line; stacked panels label only one.

    Returns:
        The line and its label, to layer under a timeline.
    """
    base = alt.Chart(alt.Data(values=[{}])).transform_calculate(
        today="now()", label="'Today, ' + timeFormat(now(), '%b %-d, %Y')"
    )
    rule = base.mark_rule(color=TODAY_COLOR, strokeDash=[5, 4], strokeWidth=1.5).encode(
        x="today:T", description=alt.Description("label:N")
    )
    if not label:
        return alt.layer(rule)
    text = base.mark_text(align="left", baseline="bottom", dx=4, dy=-4, fontSize=13, color=TODAY_COLOR,
                          fontWeight=600, aria=False).encode(x="today:T", y=alt.value(0), text="label:N")  # fmt: skip
    return rule + text


def upcoming_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Openings and closings due in the next few months, by employer.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words, or None if nothing is due.
    """
    start, end = ctx.today.isoformat(), (ctx.today + timedelta(days=ctx.upcoming_days)).isoformat()
    due = [e for e in _business(ctx.edition.entries) if e.expected_date and start <= e.expected_date <= end]
    months = ctx.upcoming_days // 30
    title = f"{_openings_or_closings(len(due))} due in the next {months} months"
    subtitle = "Dates as the report gives them; seasons and years are placed at their end"
    return _timeline(due, "upcoming", title, subtitle, ctx, "Job seekers, recruiters")


def projects_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Development projects not yet open, placed by their promised date.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words, or None if no project gives a date.
    """
    not_open = {s.id for s in pipeline_stages()} - {"opened", "completed"}
    projects = [e for e in ctx.edition.in_section(Section.EXPANSIONS) if e.stage in not_open and e.expected_date]
    passed = sum(1 for e in projects if e.expected_date < ctx.today.isoformat())
    title = f"{plural(len(projects), 'project')} with a promised date"
    if passed:
        title += f"; {passed} already passed"
    subtitle = "Projects not yet open: upcoming dates first, then the most recently passed (hollow)"
    return _timeline(projects, "projects", title, subtitle, ctx, "Contractors, real estate")


def layoffs_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Layoffs and closings in date order, with workers affected.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words, or None if there are none.
    """
    layoffs = ctx.edition.in_section(Section.LAYOFFS)
    if not layoffs:
        return None

    def when(e: Entry) -> tuple[str, str]:
        """A layoff's date: when it happened, else when it is due.

        Args:
            e: A layoff entry.

        Returns:
            (ISO date, date as printed); ("", "") when it gives none.
        """
        return (e.event_date, e.event_when) if e.event_date else (e.expected_date, e.expected_when)

    dated = sorted((e for e in layoffs if when(e)[0]), key=lambda e: when(e)[0], reverse=True)
    undated = sorted((e for e in layoffs if not when(e)[0]), key=lambda e: -jobs_lost(e))
    layoffs = (dated + undated)[:MAX_ROWS]
    rows: list[dict[str, Any]] = []
    for e in layoffs:
        n = jobs_lost(e)
        parts = [when(e)[1] or "date not stated", plural(n, "worker") if n else "number not stated"]
        if e.warn_notice:
            parts.append("WARN")
        rows.append({
            "label": _name(e), "href": ctx.profile_url(e),
            "value": n, "text": short_months(" · ".join(parts)),
            "description": f"{display_name(e.company)}, {when(e)[1] or 'date not stated'}: "
                           f"{plural(n, 'worker') if n else 'number of workers not stated'}"
                           f"{', WARN notice filed' if e.warn_notice else ''}",
        })  # fmt: skip
    total = sum(r["value"] for r in rows)
    everything = len(ctx.edition.in_section(Section.LAYOFFS))
    scope = _layoffs_or_closings(len(rows))
    if len(rows) < everything:
        scope = f"the {len(rows)} most recent of {everything} layoffs and closings"
    title = f"{total:,} workers affected in {scope}"
    subtitle = "Newest first, then those with no date; WARN marks the state's advance notice of a layoff"
    lines = [f"{r['description']}." for r in rows]
    info = _info("layoffs", title, subtitle, lines, "Recruiters, career centers", "Bar chart")
    return _single_bars(rows, title, subtitle, CLOSINGS_COLOR), info


def towns_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Openings and closings by town, for the busiest towns.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words.
    """
    entries = [e for e in _business(ctx.edition.entries) if e.town]
    totals = Counter(e.town for e in entries)
    shown = [t for t, _ in totals.most_common(MAX_ROWS)]
    counts = Counter((e.town, _kind(e.section)) for e in entries if e.town in shown)
    panels = [Panel("Openings", OPENINGS_COLOR, "opening"), Panel("Closings", CLOSINGS_COLOR, "closing")]
    rows = [{"label": t, "panel": p.title, "value": counts[(t, p.title)],
             "href": ctx.table_url(town=t, kind=p.title.removesuffix("s"))} for t in shown for p in panels]  # fmt: skip
    title = f"{shown[0]} had the most openings and closings" if shown else "Openings and closings by town"
    skipped = len(_business(ctx.edition.entries)) - len(entries)
    subtitle = f"Businesses listed in the {len(shown)} busiest towns" + (
        f"\n{plural(skipped, 'business')} name no town" if skipped else ""
    )
    lines = [
        f"{t}: {plural(counts[(t, 'Openings')], 'opening')}, {plural(counts[(t, 'Closings')], 'closing')}."
        for t in shown
    ]
    info = _info("towns", title, subtitle, lines, "Real estate, businesses that sell to businesses", "Bar charts")
    return _panels_chart(rows, panels, title, subtitle), info


def reasons_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Reasons given for layoffs and closings, grouped by theme.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words, or None if no reason is given.
    """
    layoffs = ctx.edition.in_section(Section.LAYOFFS)
    themes = Counter(e.reason_theme or ("Other reason" if e.reason else "") for e in layoffs)
    unstated = themes.pop("", 0)
    if not themes:
        return None
    ordered = [t for t, _ in themes.most_common() if t != "Other reason"] + (
        ["Other reason"] if "Other reason" in themes else []
    )
    examples = {t: [display_name(e.company) for e in layoffs if (e.reason_theme or "Other reason") == t and e.reason]
                for t in ordered}  # fmt: skip
    rows = [{"label": t, "value": themes[t], "text": str(themes[t]), "href": ctx.table_url(theme=t),
             "description": f"{t}: {_layoffs_or_closings(themes[t])} ({', '.join(examples[t])})"}
            for t in ordered]  # fmt: skip
    title = f"{ordered[0]} was the reason given most often"
    subtitle = f"Reasons given for layoffs and closings\n{unstated} of {len(layoffs)} gave no reason"
    lines = [f"{t}: {themes[t]} ({', '.join(examples[t])})." for t in ordered]
    lines.append(f"{unstated} of {len(layoffs)} layoffs and closings gave no reason.")
    info = _info("reasons", title, subtitle, lines, "Career centers, workforce boards", "Bar chart")
    return _single_bars(rows, title, subtitle, CLOSINGS_COLOR), info


def _employer_bars(
    ctx: ChartContext, entries: list[Entry], value: Callable[[Entry], int], noun: str, color: str, heading: str
) -> alt.Chart:
    """One panel of labeled bars, one per employer, each linked to its profile.

    Args:
        ctx: Chart context, for profile links.
        entries: Employers, in display order.
        value: Each employer's figure.
        noun: What the figure counts, such as "new job".
        color: Bar color.
        heading: The panel's title.

    Returns:
        The panel.
    """
    rows: list[dict[str, Any]] = [
        {"label": _name(e), "value": value(e), "text": f"{value(e):,}", "href": ctx.profile_url(e),
         "description": f"{display_name(e.company)}: {plural(value(e), noun)}"} for e in entries
    ]  # fmt: skip
    base = alt.Chart(alt.Data(values=rows), title=alt.TitleParams(heading, fontSize=15, anchor="start"))
    y = alt.Y("label:N", sort=[r["label"] for r in rows], title=None)
    x = alt.X("value:Q", title=None, axis=None, scale=alt.Scale(domainMin=0))
    bars = base.mark_bar(height=18, cornerRadiusEnd=4, color=color, cursor="pointer").encode(
        href=alt.Href("href:N"), y=y, x=x, description=alt.Description("description:N"), tooltip=["label:N", "text:N"]
    )
    text = base.mark_text(align="left", dx=6, fontSize=14, color=INK, aria=False).encode(y=y, x=x, text="text:N")
    return (bars + text).properties(width=WIDTH - LABEL_WIDTH, height=ROW_HEIGHT * max(len(rows), 1))


def employers_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """The employers adding and cutting the most jobs, as stated.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words, or None if no entry states a figure.
    """
    jobs = filter_jobs(ctx, _business(ctx.edition.entries))
    adding = sorted((e for e in jobs.counted if jobs_added(e)), key=jobs_added, reverse=True)[: MAX_ROWS // 2 + 2]
    cutting = sorted(
        (e for e in jobs.counted if e.section is Section.LAYOFFS and jobs_lost(e)), key=jobs_lost, reverse=True
    )[: MAX_ROWS // 2 + 2]
    if not adding and not cutting:
        return None

    parts = []
    if adding:
        parts.append(_employer_bars(ctx, adding, jobs_added, "new job", OPENINGS_COLOR, "Adding the most jobs"))
    if cutting:
        parts.append(_employer_bars(ctx, cutting, jobs_lost, "lost job", CLOSINGS_COLOR, "Cutting the most jobs"))
    note = jobs.note(ctx.megaproject_jobs)
    title = "The biggest moves, by jobs added or cut"
    subtitle = "The largest jobs figure the report gives for each business" + (f"\n{note}." if note else "")
    chart = (
        alt.vconcat(*parts)
        .properties(title=alt.TitleParams(title, subtitle=short_months(subtitle).split("\n")))
        .configure(**_theme())
    )
    lines = [f"Adding: {display_name(e.company)}, {jobs_added(e):,}." for e in adding]
    lines += [f"Cutting: {display_name(e.company)}, {jobs_lost(e):,}." for e in cutting]
    if note:
        lines.append(note + ".")
    info = _info("employers", title, subtitle, lines, "Job seekers, recruiters", "Bar charts")
    return chart, info


def counties_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Openings and closings by county.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words.
    """
    entries = _business(ctx.edition.entries)
    totals = Counter(e.county or "County not stated" for e in entries)
    shown = sorted(totals, key=lambda c: (c == "County not stated", -totals[c], c))
    counts = Counter((e.county or "County not stated", _kind(e.section)) for e in entries)
    panels = [Panel("Openings", OPENINGS_COLOR, "opening"), Panel("Closings", CLOSINGS_COLOR, "closing")]
    rows: list[dict[str, Any]] = [
        {"label": c, "panel": p.title, "value": counts[(c, p.title)],
         "href": ctx.table_url(county="Not stated" if c == "County not stated" else c, kind=p.title.removesuffix("s"))}
        for c in shown for p in panels
    ]  # fmt: skip
    title = f"{shown[0]} County had the most activity"
    subtitle = "Businesses listed in each county"
    lines = [
        f"{c}: {plural(counts[(c, 'Openings')], 'opening')}, {plural(counts[(c, 'Closings')], 'closing')}."
        for c in shown
    ]
    info = _info("counties", title, subtitle, lines, "Site only", "Bar charts")
    return _panels_chart(rows, panels, title, subtitle), info


def pipeline_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Development projects by stage, from proposed to opened.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words, or None if no entry has a pipeline stage.
    """
    counts = Counter(e.stage for e in ctx.edition.in_section(Section.EXPANSIONS))
    rows: list[dict[str, Any]] = [
        {
            "label": s.label,
            "value": n,
            "text": str(n),
            "description": f"{s.label}: {plural(n, 'project')}",
            "href": ctx.table_url(stage=s.label, kind="Opening"),
        }
        for s in pipeline_stages()
        for n in [counts.get(s.id, 0)]
    ]
    if not any(r["value"] for r in rows):
        return None
    ahead = sum(r["value"] for r in rows[:5])
    title = f"{ahead} projects are on the way, not yet open"
    subtitle = "Openings and expansions by stage, from first proposal to open"
    lines = [f"{r['label']}: {r['value']}." for r in rows]
    info = _info("pipeline", title, subtitle, lines, "Real estate, contractors", "Bar chart")
    return _single_bars(rows, title, subtitle), info


def trend_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Openings and closings per edition, once there are three editions.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words, or None with fewer than three editions.
    """
    if len(ctx.editions) < 3:
        return None
    recent = ctx.editions[-MAX_ROWS:]
    counts = Counter((ed.edition_id, _kind(e.section)) for ed in recent for e in _business(ed.entries))
    panels = [Panel("Openings", OPENINGS_COLOR, "opening"), Panel("Closings", CLOSINGS_COLOR, "closing")]
    rows = [{"label": ed.edition_id, "panel": p.title, "value": counts[(ed.edition_id, p.title)],
             "href": f"../../editions/{ed.edition_id}.html"}
            for ed in recent for p in panels]  # fmt: skip
    title = "Openings and closings over recent reports"
    subtitle = "Businesses listed in each report, oldest first"
    lines = [
        f"{ed.edition_id}: {plural(counts[(ed.edition_id, 'Openings')], 'opening')}, "
        f"{plural(counts[(ed.edition_id, 'Closings')], 'closing')}."
        for ed in recent
    ]
    info = _info("trend", title, subtitle, lines, "Everyone", "Bar charts")
    return _panels_chart(rows, panels, title, subtitle), info


LANE_COLORS = ("#6f42c1", OPENINGS_COLOR, CLOSINGS_COLOR, "#2e7d32", SECONDARY_INK, "#8a6d00", "#0b7285", "#b5179e")
"""Colors for the calendar's rows of business, in order. Each row is also titled, so color is never the only cue."""

PAST_FADE = 0.5
"""How far toward white a past item's fill is mixed (0 none, 1 white), as calendars dim past events.

Its outline keeps the full color, so the mark stays as easy to see as
before; only the inside fades. Opaque, so overlapping marks do not darken.
"""


def fade(color: str, amount: float = PAST_FADE) -> str:
    """A hex color mixed toward white.

    Args:
        color: A color as "#rrggbb".
        amount: The share of white, from 0 (unchanged) to 1 (white).

    Returns:
        The mixed color as "#rrggbb".

    Examples:
        >>> fade("#000000"), fade("#6f42c1", 0)
        ('#808080', '#6f42c1')
    """
    parts = (int(color[i : i + 2], 16) for i in (1, 3, 5))
    return "#" + "".join(f"{round(c + (255 - c) * amount):02x}" for c in parts)


def calendar_chart(
    rows: list[dict], start: str, end: str, title: str, subtitle: str, interactive: bool = False
) -> tuple[alt.TopLevelMixin, ChartInfo]:
    """One calendar of dated items, in titled groups (job fairs, hiring, layoffs, projects), with a today line.

    A vague date ("spring 2027", "March 2027", "by the end of 2026") is a
    bar from the first to the last day it could mean; an exact day is a
    dot. Each item is labeled with its date in words and its status, so
    neither the bar nor the color carries meaning alone. Each group has
    its own date axis, so dates can be read anywhere on a long calendar.
    Bars, dots, and date labels link to the company's page, and on the
    website so do the names.

    Args:
        rows: One dict per item: "lane", "label" (unique), "start" and
            "end" (ISO), "exact" (a single known day), "when" (the date in
            words), "status" ("" or a word such as "new"), "href" (a link,
            or ""), and "description" (a sentence). Rows are drawn in the
            order given.
        start: First day shown when the chart opens, ISO.
        end: Last day shown when the chart opens, ISO.
        title: Takeaway title.
        subtitle: What is shown.
        interactive: Let readers drag the dates sideways and zoom with the
            scroll wheel or a pinch (the website's version). Marks outside
            the dates shown are hidden.

    Returns:
        The chart and its words.
    """
    lanes = list(dict.fromkeys(r["lane"] for r in rows))
    data = [{**r, "order": n, "text": short_months(r["when"]) + (f" · {r['status']}" if r["status"] else "")}
            for n, r in enumerate(rows)]  # fmt: skip
    layers = _calendar_layers(lanes, start, end, interactive)
    if interactive:
        layers = layers.add_params(alt.selection_interval(bind="scales", encodings=["x"], name="move"))
    header = alt.Header(title=None, labelOrient="top", labelAnchor="start", labelAngle=0, labelFontSize=15,
                        labelFontWeight=600, labelPadding=6)  # fmt: skip
    chart = (
        layers.facet(row=alt.Row("lane:N", sort=lanes, header=header), data=alt.Data(values=data))
        .resolve_scale(y="independent")
        .resolve_axis(x="independent")
        .properties(title=alt.TitleParams(title, subtitle=[short_months(subtitle), _calendar_key(interactive)]))
        .configure(**_theme())
    )  # fmt: skip
    lines = [f"{r['lane']}: {r['description']}" for r in rows]
    info = _info("calendar", title, subtitle, lines, "Everyone", "Calendar")
    info.fluid = interactive
    return chart, info


def _calendar_layers(lanes: list[str], start: str, end: str, interactive: bool) -> alt.LayerChart | alt.FacetChart:
    """The calendar's layers for one group: today line, bars, dots, and date labels; names are the axis labels.

    Every mark but the today line links to its company and shows its
    sentence on hover; the page links the names (see `chart_page`). The tooltip also keeps the marks clickable when
    the chart can be dragged: Vega-Lite otherwise leaves only the layer
    holding the drag setting interactive.

    Args:
        lanes: Group titles in order, for colors.
        start: First day shown when the chart opens, ISO.
        end: Last day shown when the chart opens, ISO.
        interactive: Whether the chart can be dragged and zoomed; marks
            outside the dates shown are then hidden.

    Returns:
        The layers, to facet by group.
    """
    scale = alt.Scale(domain=[start, end])
    x = alt.X("start:T", title=None, scale=scale, axis=_calendar_axis())
    y = alt.Y("label:N", sort=alt.EncodingSortField("order"), title=None,
              axis=alt.Axis(ticks=False, domain=False, labelPadding=8, labelFontSize=14))  # fmt: skip
    lane_scale = alt.Scale(domain=lanes, range=list(LANE_COLORS[: len(lanes)]))
    stroke = alt.Stroke("lane:N", scale=lane_scale, legend=None)
    # Past items (ended before today) are filled in a faded tint of their color, items still ahead in full.
    colors = LANE_COLORS[: len(lanes)]
    tones = alt.Scale(domain=[*lanes, *(f"{lane} (past)" for lane in lanes)], range=[*colors, *map(fade, colors)])
    fill = alt.Fill("tone:N", scale=tones, legend=None)
    base = (
        alt.Chart()
        .transform_calculate(tone="toDate(datum.end) < now() ? datum.lane + ' (past)' : datum.lane")
        .encode(
            y=y,
            stroke=stroke,
            fill=fill,
            href="href:N",
            tooltip=alt.Tooltip("description:N"),
            description=alt.Description("description:N"),
        )
    )
    clip: dict[str, Any] = {"clip": True} if interactive else {}
    span = (
        base.transform_filter("!datum.exact")
        .mark_bar(height=10, cornerRadius=5, strokeWidth=2, cursor="pointer", **clip)
        .encode(x=x, x2="end:T")
    )
    dot = base.transform_filter("datum.exact").mark_point(
        filled=True, size=100, strokeWidth=2, opacity=1, cursor="pointer", **clip
    )
    ink = {"fill": alt.value(INK), "stroke": alt.value(None)}  # labels in plain dark text, whatever the date
    dates = base.mark_text(align="left", dx=9, fontSize=13, cursor="pointer", aria=False, **clip).encode(
        x=alt.X("end:T", scale=scale), text="text:N", **ink, **_in_view(interactive)
    )
    # One rule per group: the group's rows collapse to one before "today" is added.
    today = alt.Chart().transform_aggregate(rows="count()").transform_calculate(today="now()").mark_rule(
        color=TODAY_COLOR, strokeDash=[5, 4], strokeWidth=1.5, aria=False, **clip
    ).encode(x=alt.X("today:T", scale=scale))  # fmt: skip
    return alt.layer(today, span, dot.encode(x=x), dates).properties(
        width=WIDTH - LABEL_WIDTH - 60, height=alt.Step(ROW_HEIGHT)
    )


def _in_view(interactive: bool) -> dict:
    """On the draggable calendar, hide a date label whose start is left of the dates in view.

    Such a label would show only its clipped tail (", 2026 · DeWitt").

    Args:
        interactive: Whether the chart can be dragged.

    Returns:
        Extra encodings for the date labels; none for the static image.
    """
    if not interactive:
        return {}
    return {"opacity": alt.condition("+toDate(datum.end) >= +domain('x')[0]", alt.value(1), alt.value(0))}


def _calendar_key(interactive: bool) -> str:
    """The calendar's second subtitle line: what the dashed line means, and on the website how to move.

    Args:
        interactive: True for the website's version.

    Returns:
        The line.
    """
    move = " Drag sideways or scroll to see other dates." if interactive else ""
    return (
        "Dashed line: today. Faded marks have passed. Bars are seasons, months, "
        f"or deadlines; dots are exact days.{move}"
    )


def _calendar_axis() -> alt.Axis:
    """The calendar's date axis: month over year, so labels fit the narrow plot, with light grid lines.

    Returns:
        The axis.
    """
    return alt.Axis(
        labelExpr="[timeFormat(datum.value, '%b'), timeFormat(datum.value, '%Y')]",
        labelAngle=0, tickCount=5, grid=True, gridColor="#e7e7e7", labelOverlap=True,
    )  # fmt: skip


CHARTS: dict[str, Callable[[ChartContext], tuple[alt.TopLevelMixin, ChartInfo] | None]] = {
    "sectors": sectors_chart,
    "changes": changes_chart,
    "upcoming": upcoming_chart,
    "layoffs": layoffs_chart,
    "towns": towns_chart,
    "projects": projects_chart,
    "reasons": reasons_chart,
    "employers": employers_chart,
    "pipeline": pipeline_chart,
    "counties": counties_chart,
    "trend": trend_chart,
}
"""Every chart by name, in gallery order. Names are what `newsletter.toml` uses."""


# ------------------------------------------------------------------ output


VENDOR_DIR = "vendor"
"""Folder under `docs/charts/` holding the shared chart library."""

_SCRIPT = re.compile(r"<script[^>]*>(.*?)</script>", re.DOTALL)


def vendor_script(charts_root: Path) -> str:
    """Write the chart library once and return its file name.

    The library (Vega, Vega-Lite, and vega-embed) comes bundled inside
    vl-convert, so the site never loads code from an outside server. The
    file name carries vl-convert's version; older copies are removed.

    Args:
        charts_root: The `docs/charts/` folder.

    Returns:
        The file name, such as "vega-1.9.0.post1.js".
    """
    folder = charts_root / VENDOR_DIR
    name = f"vega-{vlc.__version__}.js"  # type: ignore[attr-defined]  # set at runtime; missing from its type stubs
    path = folder / name
    if not path.exists():
        folder.mkdir(parents=True, exist_ok=True)
        page = vlc.vegalite_to_html({"mark": "point"}, bundle=True)
        path.write_text(_SCRIPT.findall(page)[0], encoding="utf-8")
        for old in folder.glob("vega-*.js"):
            if old != path:
                old.unlink()
    return name


def linked_rows(spec: dict) -> list[dict]:
    """Every data row with a link in a chart's spec, depth first, in chart order.

    Args:
        spec: The Vega-Lite spec.

    Returns:
        The rows.
    """
    found: list[dict] = []

    def walk(node: object) -> None:
        """Collect linked rows from part of the spec.

        Args:
            node: A dict, list, or value from the spec.
        """
        if isinstance(node, dict):
            values = node.get("values")
            if isinstance(values, list):
                found.extend(row for row in values if isinstance(row, dict) and row.get("href"))
            for value in node.values():
                walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(spec)
    return found


def drill_links(spec: dict) -> list[tuple[str, str]]:
    """Every drill-down link in a chart, with words describing its bar or point.

    These are listed under the chart as ordinary links, because chart
    marks cannot be reached with a keyboard.

    Args:
        spec: The Vega-Lite spec.

    Returns:
        (text, url) pairs in chart order, without repeats or empty count bars.
    """
    found = []
    for row in linked_rows(spec):
        # A zero in a count panel is an empty bar; an employer row with no stated figure still counts.
        if row.get("panel") is not None and row.get("value") == 0:
            continue
        name = row.get("company", row.get("label", ""))
        text = row.get("description") or f"{name}: {row.get('when', '')}"
        found.append((text.rstrip(": "), row["href"]))
    return list(dict.fromkeys(found))


def label_links(spec: dict) -> dict[str, str]:
    """Links for axis labels that name exactly one linked row, so the page can link them.

    A label that stands for several links (an industry in a chart with one
    panel per kind of change) is left out, since no one link is right.

    Args:
        spec: The Vega-Lite spec.

    Returns:
        Label to link.
    """
    links: dict[str, set[str]] = {}
    for row in linked_rows(spec):
        if row.get("label"):
            links.setdefault(str(row["label"]), set()).add(row["href"])
    return {label: next(iter(hrefs)) for label, hrefs in links.items() if len(hrefs) == 1}


def chart_page(spec: dict, info: ChartInfo, library: str, table_url: str) -> str:
    """An interactive chart page that works offline and with assistive technology.

    Links in the chart open in the whole window, not inside the frame that
    embeds the page. Without JavaScript the page shows the PNG and its numbers.

    Args:
        spec: The Vega-Lite spec.
        info: The chart's words.
        library: Path from this page to the shared library.
        table_url: Link to the employer table.

    Returns:
        A complete HTML document.
    """
    e = html.escape
    numbers = "".join(f"<li>{e(line)}</li>" for line in info.lines)
    links = "".join(f'<li><a href="{e(url)}" target="_top">{e(text)}</a></li>' for text, url in drill_links(spec))
    link_list = (
        f"<details><summary>Show the employers behind each bar or point</summary><ul>{links}</ul></details>"
        if links
        else ""
    )
    spec_json = json.dumps(spec, ensure_ascii=False).replace("</", "<\\/")
    labels_json = json.dumps(label_links(spec), ensure_ascii=False).replace("</", "<\\/")
    embed = _fluid_embed(spec_json, info) if info.fluid else f"draw({spec_json});"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(info.title)}</title>
<style>
body {{ margin: 0 {FLUID_MARGIN if info.fluid else 0}px; background: #ffffff; color: #191919; font: 16px/1.5 {FONT}; }}
.hint {{ margin: 4px 12px 8px; color: #555555; font-size: 14px; }}
details {{ margin: 0 12px 12px; font-size: 14px; }}
summary {{ cursor: pointer; color: #1b64be; min-height: 24px; }}
details li {{ margin: 4px 0; }}
:focus-visible {{ outline: 3px solid #1b64be; outline-offset: 2px; }}
.sr-only {{ position: absolute; width: 1px; height: 1px; overflow: hidden;
  clip: rect(0 0 0 0); white-space: nowrap; }}
a {{ color: #1b64be; }}
svg a:focus-visible path, svg a:focus-visible rect {{ stroke: #191919; stroke-width: 3px; }}
img {{ max-width: 100%; height: auto; }}
.role-axis-label text {{ pointer-events: auto; cursor: pointer; }}
#chart, #chart.vega-embed {{ display: block; overflow-x: auto; }}
</style>
</head>
<body>
<div id="chart" role="figure" aria-label="{e(info.title)}"></div>
<p class="hint">Select a bar or point to see those employers.
<a href="{e(table_url)}" target="_top">Open the full table</a>.</p>
{link_list}
<div class="sr-only"><p>{e(info.title)}. In numbers:</p><ul>{numbers}</ul></div>
<noscript><img src="{e(info.name)}.png" alt="{e(info.alt)}"></noscript>
<script src="{e(library)}"></script>
<script>
// Axis labels that name a business open its page too, like its bar or point.
const LABEL_LINKS = {labels_json};
// A drag that starts on a linked mark moves the chart; it should not also open the link.
let pressed = null;
const box = document.getElementById("chart");
box.addEventListener("pointerdown", e => {{ pressed = [e.clientX, e.clientY]; }}, true);
box.addEventListener("click", e => {{
  const from = pressed;
  pressed = null;
  // e.detail is 0 for a keyboard activation, which has no pointer position.
  if (e.detail !== 0 && from && Math.hypot(e.clientX - from[0], e.clientY - from[1]) > 5) {{
    e.stopPropagation(); e.preventDefault(); return;
  }}
  const label = e.target.closest(".role-axis-label text");
  const href = label && LABEL_LINKS[label.textContent];
  if (href) window.top.location.href = href;
}}, true);
function draw(spec) {{
  return vegaEmbed("#chart", spec, {{renderer: "svg", actions: false, loader: {{target: "_top"}}}})
    .catch(err => {{ document.getElementById("chart").innerHTML =
      '<img src="{e(info.name)}.png" alt="{e(info.alt).replace("'", "&#39;")}">'; console.error(err); }});
}}
{embed}
</script>
</body>
</html>
"""


def _fluid_embed(spec_json: str, info: ChartInfo) -> str:
    """Script that draws a chart as wide as the window, and redraws it when the window is resized.

    Faceted charts cannot use Vega-Lite's own "container" width, so the
    plot's width is set from the window before drawing.

    Args:
        spec_json: The Vega-Lite spec as JSON.
        info: The chart's words, for its name.

    Returns:
        JavaScript.
    """
    room = 2 * FLUID_MARGIN + FLUID_LABEL_ROOM
    return f"""const spec = {spec_json};
let shown = null;
function fit() {{
  const view = spec.spec || spec;
  view.width = Math.max(240, document.documentElement.clientWidth - {room});
  if (shown) shown.finalize();  // release the previous drawing's listeners and timers
  return draw(spec).then(result => {{ shown = result || null; }});
}}
let resizing;
window.addEventListener("resize", () => {{ clearTimeout(resizing); resizing = setTimeout(fit, 200); }});
fit(); // {info.name} fills the window"""


def fixed_today(spec: dict, edition_date: str) -> dict:
    """Copy a spec with "today" pinned to the edition's date.

    The interactive page uses the reader's date (`now()`). The PNG pins it
    to the edition date instead, which is the day the image is made and
    sent, so rebuilding never changes a past edition's images (and never
    adds new copies of them to the repository's history).

    Args:
        spec: A Vega-Lite spec.
        edition_date: ISO date, such as "2026-11-23".

    Returns:
        A new spec.

    Examples:
        >>> fixed_today({"calculate": "now()"}, "2026-11-23")
        {'calculate': 'datetime(2026, 10, 23)'}
    """
    year, month, day = (int(x) for x in edition_date.split("-"))
    pinned = f"datetime({year}, {month - 1}, {day})"  # Vega months count from 0
    return json.loads(json.dumps(spec).replace("now()", pinned))


def save(
    chart: alt.TopLevelMixin,
    info: ChartInfo,
    folder: Path,
    edition_date: str,
    table_url: str = "",
    image: alt.TopLevelMixin | None = None,
) -> ChartInfo:
    """Write a chart as a PNG and an interactive HTML page.

    The spec is not written separately: it is inside the HTML page, and
    kept on `info.spec`.

    Args:
        chart: The chart.
        info: Its words; `files` and `spec` are filled in.
        folder: Output folder (`docs/charts/<edition>/`); created if missing.
        edition_date: The edition's ISO date, for the image's "today".
        table_url: Link to the employer table, for the page's hint.
        image: A different chart for the PNG, such as a calendar limited to
            what the newsletter shows; `chart` when None.

    Returns:
        `info`, with `files` and `spec` set.
    """
    folder.mkdir(parents=True, exist_ok=True)
    spec = chart.properties(description=info.alt).to_dict()
    library = f"../{VENDOR_DIR}/{vendor_script(folder.parent)}"
    paths = {ext: folder / f"{info.name}.{ext}" for ext in ("png", "html")}
    png_spec = spec if image is None else image.properties(description=info.alt).to_dict()
    png = vlc.vegalite_to_png(fixed_today(png_spec, edition_date), scale=PNG_SCALE)
    write_if_changed(paths["png"], png)
    write_if_changed(paths["html"], chart_page(spec, info, library, table_url).encode("utf-8"))
    info.files.update(paths)
    info.spec = spec
    return info


def write_if_changed(path: Path, data: bytes) -> None:
    """Write a file only when its bytes differ, so unchanged files keep their timestamps.

    Args:
        path: The file.
        data: Its new contents.
    """
    if not path.exists() or path.read_bytes() != data:
        path.write_bytes(data)


def write_charts(folder: Path, ctx: ChartContext, extra: list[tuple] | None = None) -> list[ChartInfo]:
    """Write every chart that has data for the charted edition.

    Files of charts that no longer apply (such as "changes" when a
    previous edition is removed) are deleted.

    Args:
        folder: Output folder for this edition's charts.
        ctx: Chart context.
        extra: Charts built elsewhere, such as the newsletter's calendar,
            as (chart, words) or (chart, words, image chart); written
            first and kept like the rest.

    Returns:
        The charts written: `extra`, then `CHARTS` order.
    """
    written = []
    for built in [*(extra or []), *(build(ctx) for build in CHARTS.values())]:
        if built:
            chart, info, *image = built
            written.append(save(chart, info, folder, ctx.edition.edition_date, ctx.table_url(), *image))
    keep = {p for info in written for p in info.files.values()}
    for stale in folder.glob("*.*") if folder.exists() else []:
        if stale not in keep:
            stale.unlink()
    return written


FLUID_MARGIN = 32
"""Pixels kept clear on each side of a chart sized to the window."""

FLUID_LABEL_ROOM = 520
"""Pixels a window-sized calendar leaves for names on the left and date labels on the right."""

IFRAME_EXTRA_HEIGHT = 240
"""Room for the title, subtitle, panel headers, and padding above the rows."""


def site_markdown(charts: list[ChartInfo], edition_id: str) -> str:
    """The charts section of an edition's site page.

    Each chart is embedded interactively, with its title for screen
    readers and its numbers as a list underneath.

    Args:
        charts: Charts for the edition.
        edition_id: The edition, for file paths.

    Returns:
        Markdown with embedded HTML.
    """
    if not charts:
        return ""
    lines = ["## Charts", ""]
    for c in charts:
        lines += [f"### {c.title}", "", *chart_embed(c, edition_id)]
    return "\n".join(lines)


def chart_embed(chart: ChartInfo, edition_id: str) -> list[str]:
    """One chart on a site page: interactive, then its numbers as a list and a link to the image.

    Args:
        chart: The chart.
        edition_id: The edition, for file paths.

    Returns:
        Markdown lines with embedded HTML.
    """
    height = max(len(chart.lines), 1) * ROW_HEIGHT + IFRAME_EXTRA_HEIGHT
    prefix = f"../charts/{edition_id}/{chart.name}"
    width = "" if chart.fluid else "max-width:720px"
    return [
        f'<iframe src="{prefix}.html" title="{chart.title}" width="100%" height="{height}" '
        f'style="border:0;{width}" loading="lazy"></iframe>',
        "",
        "In numbers:",
        "",
        *[f"- {line}" for line in chart.lines],
        "",
        f"[Chart image]({prefix}.png)",
        "",
    ]
