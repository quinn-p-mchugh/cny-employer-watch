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
- No dual axes, pies, stacked bars or rainbow scales.

Honest-scale rules for jobs figures:

- Only entries whose latest mentioned year is recent count toward jobs
  totals, so old news DOL still carries (a 2022 hiring item) does not
  inflate them.
- Projects above `megaproject_jobs` are left out of jobs bars and named in
  the subtitle, so one project does not flatten every other bar.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import altair as alt

from cew.compare import Comparison
from cew.dates import latest_year
from cew.events import pipeline_stages, stage_label
from cew.models import Edition, Entry, Section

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
        files: Paths of the written files by extension ("png", "html", "json").
    """

    name: str
    title: str
    alt: str
    lines: list[str]
    audience: str = ""
    files: dict[str, Path] = field(default_factory=dict)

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
    """

    editions: list[Edition]
    comparison: Comparison
    megaproject_jobs: int = 5000
    recent_years: int = 1
    upcoming_days: int = 180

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
    """Vega-Lite config shared by every chart."""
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
        >>> plural(1, "closing"), plural(0, "closing")
        ('1 closing', '0 closings')
    """
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _kind(section: Section) -> str:
    """Panel name for a section."""
    return "Openings" if section is Section.EXPANSIONS else "Closings"


NAME_CHARS = 30
"""Row labels longer than this are cut with an ellipsis."""


def _name(entry: Entry) -> str:
    """A company name as DOL prints it, cut to fit a row label."""
    name = entry.company
    return name if len(name) <= NAME_CHARS else name[: NAME_CHARS - 1].rstrip(" ,") + "…"


def _place(entry: Entry) -> str:
    """Town, else county, else "Not stated"."""
    return entry.town or entry.county or NOT_STATED


def _business(entries: list[Entry]) -> list[Entry]:
    """Entries in the openings and closings sections."""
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
            names = ", ".join(e.company for e in self.megaprojects)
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
        bars = base.mark_bar(height=18, cornerRadiusEnd=4, color=panel.color).encode(
            y=y, x=x, description=alt.Description("description:N"),
            tooltip=[alt.Tooltip("label:N", title="Row"), alt.Tooltip("text:N", title=panel.title)],
        )  # fmt: skip
        labels = base.mark_text(align="left", dx=6, fontSize=14, color=INK, aria=False).encode(y=y, x=x, text="text:N")
        charts.append((bars + labels).properties(width=panel_width, height=ROW_HEIGHT * len(order)))
    return (
        alt.hconcat(*charts)
        .properties(title=alt.TitleParams(title, subtitle=[s for s in subtitle.split("\n") if s]))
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
    bars = base.mark_bar(height=18, cornerRadiusEnd=4, color=color).encode(
        y=y, x=x, description=alt.Description("description:N"), tooltip=[alt.Tooltip("label:N"), alt.Tooltip("text:N")]
    )
    labels = base.mark_text(align="left", dx=6, fontSize=14, color=INK, aria=False).encode(y=y, x=x, text="text:N")
    return (
        (bars + labels)
        .properties(
            width=WIDTH - LABEL_WIDTH,
            height=ROW_HEIGHT * len(rows),
            title=alt.TitleParams(title, subtitle=[s for s in subtitle.split("\n") if s]),
        )
        .configure(**_theme())
    )


def _openings_or_closings(n: int) -> str:
    """Count openings and closings in words: "1 opening or closing", "3 openings and closings"."""
    return f"{n} opening or closing" if n == 1 else f"{n} openings and closings"


def _layoffs_or_closings(n: int) -> str:
    """Count layoffs in words: "1 layoff or closing", "21 layoffs and closings"."""
    return f"{n} layoff or closing" if n == 1 else f"{n} layoffs and closings"


def _info(name: str, title: str, subtitle: str, lines: list[str], audience: str, form: str) -> ChartInfo:
    """Build a chart's words: alt text from its form, subtitle and lines."""
    first_line = subtitle.split("\n")[0].rstrip(".").lower()
    alt_text = f"{form}: {first_line}. " + " ".join(lines)
    return ChartInfo(name, title, alt_text, lines, audience)


# ----------------------------------------------------------------- charts


def sectors_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """Sector scorecard: openings, closings, and stated jobs added and lost, by industry.

    Args:
        ctx: Chart context.

    Returns:
        The chart and its words.
    """
    entries = _business(ctx.edition.entries)
    jobs = filter_jobs(ctx, entries)
    counted = set(map(id, jobs.counted))
    by_cat: dict[str, dict[str, int]] = {}
    for e in entries:
        row = by_cat.setdefault(e.category or "Other", {"Openings": 0, "Closings": 0, "Jobs added": 0, "Jobs lost": 0})
        row[_kind(e.section)] += 1
        if id(e) in counted:
            row["Jobs added"] += jobs_added(e)
            row["Jobs lost"] += jobs_lost(e) if e.section is Section.LAYOFFS else 0
    ranked = sorted(by_cat, key=lambda c: (c == "Other", -(by_cat[c]["Openings"] + by_cat[c]["Closings"])))
    shown = ranked[: MAX_ROWS - 1] + ([OTHER] if len(ranked) >= MAX_ROWS else [])
    if len(ranked) >= MAX_ROWS:
        by_cat[OTHER] = {k: sum(by_cat[c][k] for c in ranked[MAX_ROWS - 1 :]) for k in by_cat[ranked[0]]}
    panels = [
        Panel("Openings", OPENINGS_COLOR, "opening"),
        Panel("Closings", CLOSINGS_COLOR, "closing"),
        Panel("Jobs added", OPENINGS_COLOR, "job added"),
        Panel("Jobs lost", CLOSINGS_COLOR, "job lost"),
    ]
    rows = [{"label": c, "panel": p.title, "value": by_cat[c][p.title]} for c in shown for p in panels]
    lead = max(shown, key=lambda c: by_cat[c]["Jobs added"] - by_cat[c]["Jobs lost"])
    title = f"{lead}: the most jobs added, as stated"
    note = jobs.note(ctx.megaproject_jobs)
    subtitle = "Report entries and stated jobs by industry, this edition\n" + (note + "." if note else "")
    lines = [
        f"{c}: {plural(by_cat[c]['Openings'], 'opening')}, {plural(by_cat[c]['Closings'], 'closing')}, "
        f"{by_cat[c]['Jobs added']:,} jobs added and {by_cat[c]['Jobs lost']:,} lost as stated."
        for c in shown
    ]
    if note:
        lines.append(note + ".")
    lines.append("Many entries give no jobs figure, so jobs totals undercount.")
    info = _info("sectors", title, subtitle, lines, "Everyone", "Table of bar charts")
    return _panels_chart(rows, panels, title, subtitle), info


def changes_chart(ctx: ChartContext) -> tuple[alt.TopLevelMixin, ChartInfo] | None:
    """What changed since the last edition: new, updated and dropped entries by industry.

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
        *((k, "Updated", current) for k in c.changed),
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
    rows = [{"label": k, "panel": p.title, "value": tally[k][p.title]} for k in order for p in panels]
    title = f"{len(c.added)} new, {len(c.changed)} updated, {len(c.removed)} dropped since the last edition"
    subtitle = f"Changes by industry since the edition updated {ctx.editions[-2].edition_date}"
    lines = [
        f"{k}: {tally[k]['New']} new, {tally[k]['Updated']} updated, {tally[k]['Dropped']} dropped." for k in order
    ]
    info = _info("changes", title, subtitle, lines, "Everyone", "Table of bar charts")
    return _panels_chart(rows, panels, title, subtitle), info


def _timeline(
    entries: list[Entry], name: str, title: str, subtitle: str, today: date, audience: str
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
        today: The edition date, to mark past dates.
        audience: Who the chart is for.

    Returns:
        The chart and its words, or None if there are no entries.
    """
    if not entries:
        return None
    now = today.isoformat()
    upcoming = sorted((e for e in entries if e.expected_date >= now), key=lambda e: e.expected_date)
    passed = sorted((e for e in entries if e.expected_date < now), key=lambda e: e.expected_date, reverse=True)
    entries = sorted((upcoming + passed)[:MAX_ROWS], key=lambda e: e.expected_date)
    rows = []
    for e in entries:
        past = e.expected_date < today.isoformat()
        stage = stage_label(e.stage) or ("Opening" if e.section is Section.EXPANSIONS else "Closing")
        text = f"{stage}, {e.expected_when}" + (" (date passed)" if past else "")
        rows.append({
            "label": _name(e), "date": e.expected_date, "kind": _kind(e.section), "text": text,
            "filled": "past" if past else "upcoming", "description": f"{e.company}: {text}",
        })  # fmt: skip
    order = [r["label"] for r in rows]
    base = alt.Chart(alt.Data(values=rows))
    y = alt.Y("label:N", sort=order, title=None)
    x = alt.X(
        "date:T", title=None, axis=alt.Axis(format="%b %Y", labelAngle=0, tickCount=4, grid=True, gridColor="#e7e7e7")
    )
    kinds = [k for k in ("Openings", "Closings") if any(r["kind"] == k for r in rows)]
    colors = {"Openings": OPENINGS_COLOR, "Closings": CLOSINGS_COLOR}
    kind_scale = alt.Scale(domain=kinds, range=[colors[k] for k in kinds])
    points = base.mark_point(size=160, strokeWidth=2.5, opacity=1).encode(
        y=y, x=x,
        color=alt.Color("kind:N", scale=kind_scale, legend=alt.Legend(title=None, orient="top", labelFontSize=14)),
        shape=alt.Shape("kind:N", scale=alt.Scale(domain=kinds, range=["circle" if k == "Openings" else "square"
                                                                       for k in kinds]),
                        legend=None),
        fill=alt.condition(alt.datum.filled == "upcoming", alt.Color("kind:N", scale=kind_scale, legend=None),
                           alt.value(SURFACE)),
        description=alt.Description("description:N"),
        tooltip=[alt.Tooltip("label:N", title="Employer"), alt.Tooltip("text:N", title="When")],
    )  # fmt: skip
    labels = base.mark_text(align="left", dx=12, fontSize=13, color=INK, aria=False).encode(y=y, x=x, text="text:N")
    chart = (
        (points + labels)
        .properties(width=WIDTH - LABEL_WIDTH - 60, height=ROW_HEIGHT * len(rows),
                    title=alt.TitleParams(title, subtitle=subtitle))
        .configure(**_theme())
    )  # fmt: skip
    lines = [f"{r['label']}: {r['text']}." for r in rows]
    return chart, _info(name, title, subtitle, lines, audience, "Timeline")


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
    return _timeline(due, "upcoming", title, subtitle, ctx.today, "Job seekers, recruiters")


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
    return _timeline(projects, "projects", title, subtitle, ctx.today, "Contractors, real estate")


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
        return (e.event_date, e.event_when) if e.event_date else (e.expected_date, e.expected_when)

    dated = sorted((e for e in layoffs if when(e)[0]), key=lambda e: when(e)[0], reverse=True)
    undated = sorted((e for e in layoffs if not when(e)[0]), key=lambda e: -jobs_lost(e))
    layoffs = (dated + undated)[:MAX_ROWS]
    rows = []
    for e in layoffs:
        n = jobs_lost(e)
        parts = [when(e)[1] or "date not stated", plural(n, "worker") if n else "number not stated"]
        if e.warn_notice:
            parts.append("WARN")
        rows.append({
            "label": _name(e),
            "value": n, "text": " · ".join(parts),
            "description": f"{e.company}, {when(e)[1] or 'date not stated'}: "
                           f"{plural(n, 'worker') if n else 'number of workers not stated'}"
                           f"{', WARN notice filed' if e.warn_notice else ''}",
        })  # fmt: skip
    total = sum(r["value"] for r in rows)
    everything = len(ctx.edition.in_section(Section.LAYOFFS))
    scope = _layoffs_or_closings(len(rows))
    if len(rows) < everything:
        scope = f"the {len(rows)} most recent of {everything}"
    title = f"{total:,} workers affected, as stated, in {scope}"
    subtitle = "Newest first, then entries with no date; WARN marks the state's advance layoff notice"
    lines = [f"{r['label']}: {r['text']}." for r in rows]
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
    rows = [{"label": t, "panel": p.title, "value": counts[(t, p.title)]} for t in shown for p in panels]
    title = f"{shown[0]} had the most openings and closings" if shown else "Openings and closings by town"
    skipped = len(_business(ctx.edition.entries)) - len(entries)
    subtitle = f"Report entries by town, {len(shown)} busiest towns" + (
        f"\n{plural(skipped, 'entry')} name no town" if skipped else ""
    )
    subtitle = subtitle.replace("entrys", "entries")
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
    examples = {t: [e.company for e in layoffs if (e.reason_theme or "Other reason") == t and e.reason]
                for t in ordered}  # fmt: skip
    rows = [{"label": t, "value": themes[t], "text": str(themes[t]),
             "description": f"{t}: {_layoffs_or_closings(themes[t])} ({', '.join(examples[t])})"}
            for t in ordered]  # fmt: skip
    title = f"{ordered[0]} was the reason given most often"
    subtitle = f"Reasons given for layoffs and closings\n{unstated} of {len(layoffs)} gave no reason"
    lines = [f"{t}: {themes[t]} ({', '.join(examples[t])})." for t in ordered]
    lines.append(f"{unstated} of {len(layoffs)} layoffs and closings gave no reason.")
    info = _info("reasons", title, subtitle, lines, "Career centers, workforce boards", "Bar chart")
    return _single_bars(rows, title, subtitle, CLOSINGS_COLOR), info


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

    def bars(entries: list[Entry], value: Callable[[Entry], int], noun: str, color: str, heading: str) -> alt.Chart:
        rows = [{"label": _name(e), "value": value(e), "text": f"{value(e):,}",
                 "description": f"{e.company}: {plural(value(e), noun)}"} for e in entries]  # fmt: skip
        order = [r["label"] for r in rows]
        base = alt.Chart(alt.Data(values=rows), title=alt.TitleParams(heading, fontSize=15, anchor="start"))
        y = alt.Y("label:N", sort=order, title=None)
        x = alt.X("value:Q", title=None, axis=None, scale=alt.Scale(domainMin=0))
        b = base.mark_bar(height=18, cornerRadiusEnd=4, color=color).encode(
            y=y, x=x, description=alt.Description("description:N"), tooltip=["label:N", "text:N"]
        )
        t = base.mark_text(align="left", dx=6, fontSize=14, color=INK, aria=False).encode(y=y, x=x, text="text:N")
        return (b + t).properties(width=WIDTH - LABEL_WIDTH, height=ROW_HEIGHT * max(len(rows), 1))

    parts = []
    if adding:
        parts.append(bars(adding, jobs_added, "job added", OPENINGS_COLOR, "Adding the most jobs"))
    if cutting:
        parts.append(bars(cutting, jobs_lost, "job lost", CLOSINGS_COLOR, "Cutting the most jobs"))
    note = jobs.note(ctx.megaproject_jobs)
    title = "The biggest moves, by stated jobs"
    subtitle = "Largest stated figure per employer" + (f"\n{note}." if note else "")
    chart = (
        alt.vconcat(*parts)
        .properties(title=alt.TitleParams(title, subtitle=subtitle.split("\n")))
        .configure(**_theme())
    )
    lines = [f"Adding: {e.company}, {jobs_added(e):,}." for e in adding]
    lines += [f"Cutting: {e.company}, {jobs_lost(e):,}." for e in cutting]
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
    rows = [{"label": c, "panel": p.title, "value": counts[(c, p.title)]} for c in shown for p in panels]
    title = f"{shown[0]} County had the most activity"
    subtitle = "Report entries by county, this edition"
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
    rows = [
        {"label": s.label, "value": n, "text": str(n), "description": f"{s.label}: {plural(n, 'project')}"}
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
    rows = [{"label": ed.edition_id, "panel": p.title, "value": counts[(ed.edition_id, p.title)]}
            for ed in recent for p in panels]  # fmt: skip
    title = "Openings and closings over recent editions"
    subtitle = "Report entries per edition, oldest first"
    lines = [
        f"{ed.edition_id}: {plural(counts[(ed.edition_id, 'Openings')], 'opening')}, "
        f"{plural(counts[(ed.edition_id, 'Closings')], 'closing')}."
        for ed in recent
    ]
    info = _info("trend", title, subtitle, lines, "Everyone", "Bar charts")
    return _panels_chart(rows, panels, title, subtitle), info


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


def save(chart: alt.TopLevelMixin, info: ChartInfo, folder: Path) -> ChartInfo:
    """Write a chart as PNG, interactive HTML and its Vega-Lite spec.

    Args:
        chart: The chart.
        info: Its words; `files` is filled in.
        folder: Output folder; created if missing.

    Returns:
        `info`, with `files` set.
    """
    folder.mkdir(parents=True, exist_ok=True)
    chart = chart.properties(description=info.alt)
    for ext in ("png", "html", "json"):
        path = folder / f"{info.name}.{ext}"
        if ext == "png":
            chart.save(path, scale_factor=PNG_SCALE)
        else:
            chart.save(path)
        info.files[ext] = path
    return info


def write_charts(folder: Path, ctx: ChartContext) -> list[ChartInfo]:
    """Write every chart that has data for the charted edition.

    Files of charts that no longer apply (such as "changes" when a
    previous edition is removed) are deleted.

    Args:
        folder: Output folder for this edition's charts.
        ctx: Chart context.

    Returns:
        The charts written, in `CHARTS` order.
    """
    written = []
    for build in CHARTS.values():
        built = build(ctx)
        if built:
            written.append(save(*built, folder))
    keep = {p for info in written for p in info.files.values()}
    for stale in folder.glob("*.*") if folder.exists() else []:
        if stale not in keep:
            stale.unlink()
    return written


IFRAME_EXTRA_HEIGHT = 170
"""Room for the title, subtitle, panel headers and padding above the rows."""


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
        height = max(len(c.lines), 1) * ROW_HEIGHT + IFRAME_EXTRA_HEIGHT
        prefix = f"../charts/{edition_id}/{c.name}"
        lines += [
            f"### {c.title}",
            "",
            f'<iframe src="{prefix}.html" title="{c.title}" width="100%" height="{height}" '
            'style="border:0;max-width:720px" loading="lazy"></iframe>',
            "",
            "In numbers:",
            "",
            *[f"- {line}" for line in c.lines],
            "",
            f"[Chart image]({prefix}.png) · [Chart data (Vega-Lite)]({prefix}.json)",
            "",
        ]
    return "\n".join(lines)
