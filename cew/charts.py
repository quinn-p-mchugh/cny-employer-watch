"""Accessible charts for each edition, as PNG for the newsletter and HTML for the site.

Charts are built with Altair (Vega-Lite). PNGs are rendered by vl-convert,
a self-contained package, so no browser is needed.

Accessibility rules every chart follows:

- Openings and closings sit in separate side-by-side panels, so position
  tells them apart and color is never the only cue.
- Every bar is labeled with its number in dark text; the orange fill is
  below 3:1 contrast on white, so labels are required, not decoration.
- Colors are a colorblind-safe pair (checked with a palette validator:
  worst colorblind difference 26.6, well above the 8 target).
- Text is large (14px labels, 18px titles at phone width) on a solid white
  background, so images stay readable in dark-mode email.
- Each chart has a takeaway title, alt text listing every value, and a
  plain-text version for the newsletter and the site's data table.
- No dual axes, pies, stacked bars or rainbow scales.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import altair as alt

from cew.events import pipeline_stages
from cew.models import Edition, Section

OPENINGS_COLOR = "#257de0"
"""Blue, categorical slot 1. 3.9:1 on white."""

CLOSINGS_COLOR = "#f47230"
"""Orange, categorical slot 2. 2.9:1 on white, so every bar carries a label."""

INK = "#191919"
SECONDARY_INK = "#555555"
"""Axis and subtitle text; 7.5:1 on white."""

BASELINE = "#c2c2c2"
SURFACE = "#ffffff"
FONT = "system-ui, -apple-system, Segoe UI, Roboto, Helvetica, Arial, sans-serif"

WIDTH = 560
"""Chart width in CSS pixels; fits a phone screen and Substack's column."""

PNG_SCALE = 2
"""PNG pixel density, for sharp images on high-resolution screens."""

ROW_HEIGHT = 30
MAX_CATEGORIES = 8
"""Industries beyond this many fold into "Everything else"."""

OTHER = "Everything else"


@dataclass
class ChartInfo:
    """One rendered chart and its words.

    Attributes:
        name: File stem, such as "counties".
        title: Takeaway title shown above the chart.
        alt: Full description: what the chart is and every value in it.
            Used where the numbers are not printed next to the chart.
        lines: The same data as plain sentences, for readers who skip images.
        files: Paths of the written files by extension ("png", "html", "json").
    """

    name: str
    title: str
    alt: str
    lines: list[str]
    files: dict[str, Path] = field(default_factory=dict)

    @property
    def short_alt(self) -> str:
        """Brief alt text for places that print `lines` right under the image."""
        return f"{self.title}. {self.alt.split('. ')[0]}. The numbers follow in text."


def _theme() -> dict:
    """Vega-Lite config shared by every chart."""
    return {
        "background": SURFACE,
        "font": FONT,
        "padding": 12,
        "view": {"stroke": None},
        "title": {"fontSize": 18, "fontWeight": 600, "color": INK, "anchor": "start", "offset": 12,
                  "subtitleFontSize": 14, "subtitleColor": SECONDARY_INK},
        "axis": {"labelFontSize": 14, "titleFontSize": 14, "labelColor": INK, "titleColor": SECONDARY_INK,
                 "domainColor": BASELINE, "tickColor": BASELINE, "grid": False, "labelLimit": 220},
        "header": {"labelFontSize": 15, "labelFontWeight": 600, "labelColor": INK, "titleFontSize": 0},
        "text": {"fontSize": 14, "color": INK},
    }  # fmt: skip


def _paired_bars(rows: list[dict], label: str, title: str, subtitle: str) -> alt.FacetChart:
    """Two panels of horizontal bars, openings left and closings right.

    Args:
        rows: {"label", "kind" ("Openings" or "Closings"), "count"} dicts.
        label: Name of the row field, for tooltips and the screen-reader text.
        title: Takeaway title.
        subtitle: One line on what is counted.

    Returns:
        The chart.
    """
    order = list(dict.fromkeys(r["label"] for r in rows))
    base = alt.Chart(alt.Data(values=rows))
    y = alt.Y("label:N", sort=order, title=None)
    x = alt.X("count:Q", title=None, axis=None)
    color = alt.Color(
        "kind:N",
        scale=alt.Scale(domain=["Openings", "Closings"], range=[OPENINGS_COLOR, CLOSINGS_COLOR]),
        legend=None,
    )
    description = alt.Description("description:N")
    tooltip = [alt.Tooltip("label:N", title=label), alt.Tooltip("kind:N", title="Type"), alt.Tooltip("count:Q")]
    bars = base.mark_bar(height=18, cornerRadiusEnd=4).encode(
        y=y, x=x, color=color, tooltip=tooltip, description=description
    )
    labels = base.mark_text(align="left", dx=6, fontSize=14, color=INK, aria=False).encode(y=y, x=x, text="count:Q")
    return (
        (bars + labels)
        .properties(width=(WIDTH - 220) // 2, height=ROW_HEIGHT * len(order))
        .facet(column=alt.Column("kind:N", sort=["Openings", "Closings"], title=None))
        .resolve_scale(x="shared")
        .properties(title=alt.TitleParams(title, subtitle=subtitle))
        .configure(**_theme())
    )


def _rows(counts: dict[tuple[str, str], int], labels: list[str]) -> list[dict]:
    """Rows for `_paired_bars`, with a screen-reader description on each bar."""
    rows = []
    for name in labels:
        for kind in ("Openings", "Closings"):
            n = counts.get((name, kind), 0)
            noun = kind.lower().removesuffix("s")
            rows.append({"label": name, "kind": kind, "count": n, "description": f"{name}: {plural(n, noun)}"})
    return rows


def _kind(section: Section) -> str:
    """Panel name for a section."""
    return "Openings" if section is Section.EXPANSIONS else "Closings"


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


def _describe(rows: list[dict]) -> list[str]:
    """One sentence per row label: "Onondaga: 69 openings, 14 closings."."""
    by_label: dict[str, dict[str, int]] = {}
    for r in rows:
        by_label.setdefault(r["label"], {})[r["kind"]] = r["count"]
    return [
        f"{label}: {plural(v.get('Openings', 0), 'opening')}, {plural(v.get('Closings', 0), 'closing')}."
        for label, v in by_label.items()
    ]


def county_chart(edition: Edition) -> tuple[alt.FacetChart, ChartInfo]:
    """Openings and closings by county.

    Args:
        edition: An edition.

    Returns:
        The chart and its words.
    """
    entries = [e for e in edition.entries if e.section is not Section.LABOR_DISPUTES]
    counts = Counter((e.county or "County not stated", _kind(e.section)) for e in entries)
    totals = Counter(e.county or "County not stated" for e in entries)
    labels = sorted(totals, key=lambda c: (c == "County not stated", -totals[c], c))
    rows = _rows(counts, labels)
    top = labels[0]
    title = f"{top} County had the most activity"
    subtitle = "Report entries by county, this edition"
    lines = _describe(rows)
    alt_text = f"Bar chart: {subtitle.lower()}, openings and closings side by side. " + " ".join(lines)
    return _paired_bars(rows, "County", title, subtitle), ChartInfo("counties", title, alt_text, lines)


def industry_chart(edition: Edition) -> tuple[alt.FacetChart, ChartInfo]:
    """Openings and closings by industry.

    Args:
        edition: An edition.

    Returns:
        The chart and its words.
    """
    entries = [e for e in edition.entries if e.section is not Section.LABOR_DISPUTES]
    totals = Counter(e.category or "Other" for e in entries)
    keep = [c for c, _ in totals.most_common(MAX_CATEGORIES) if c != "Other"]

    def bucket(category: str) -> str:
        return category if category in keep else OTHER

    counts = Counter((bucket(e.category or "Other"), _kind(e.section)) for e in entries)
    labels = keep + ([OTHER] if any(bucket(e.category or "Other") == OTHER for e in entries) else [])
    rows = _rows(counts, labels)
    title = f"{keep[0]} led the list" if keep else "Entries by industry"
    subtitle = "Report entries by industry, this edition"
    lines = _describe(rows)
    alt_text = f"Bar chart: {subtitle.lower()}, openings and closings side by side. " + " ".join(lines)
    return _paired_bars(rows, "Industry", title, subtitle), ChartInfo("industries", title, alt_text, lines)


def pipeline_chart(edition: Edition) -> tuple[alt.Chart, ChartInfo] | None:
    """Development projects by stage, from proposed to opened.

    Args:
        edition: An edition.

    Returns:
        The chart and its words, or None if no entry has a pipeline stage.
    """
    stages = pipeline_stages()
    counts = Counter(e.stage for e in edition.in_section(Section.EXPANSIONS))
    rows = [{"stage": s.label, "count": counts.get(s.id, 0), "description": f"{s.label}: {counts.get(s.id, 0)}"}
            for s in stages]  # fmt: skip
    if not any(r["count"] for r in rows):
        return None
    order = [r["stage"] for r in rows]
    y = alt.Y("stage:N", sort=order, title=None)
    x = alt.X("count:Q", title=None, axis=None)
    base = alt.Chart(alt.Data(values=rows))
    bars = base.mark_bar(height=18, cornerRadiusEnd=4, color=OPENINGS_COLOR).encode(
        y=y,
        x=x,
        tooltip=[alt.Tooltip("stage:N", title="Stage"), alt.Tooltip("count:Q", title="Projects")],
        description=alt.Description("description:N"),
    )
    labels = base.mark_text(align="left", dx=6, fontSize=14, color=INK, aria=False).encode(y=y, x=x, text="count:Q")
    ahead = sum(r["count"] for r in rows[:5])
    title = f"{ahead} projects are on the way, not yet open"
    subtitle = "Openings and expansions by stage, from first proposal to open"
    sized = (bars + labels).properties(
        width=WIDTH - 200, height=ROW_HEIGHT * len(rows), title=alt.TitleParams(title, subtitle=subtitle)
    )
    chart = sized.configure(**_theme())
    lines = [f"{r['stage']}: {r['count']}." for r in rows]
    alt_text = f"Bar chart: {subtitle.lower()}. " + " ".join(lines)
    return chart, ChartInfo("pipeline", title, alt_text, lines)


def trend_chart(editions: list[Edition]) -> tuple[alt.FacetChart, ChartInfo] | None:
    """Openings and closings per edition, once there are enough editions.

    Args:
        editions: Editions up to the one being charted, oldest first.

    Returns:
        The chart and its words, or None with fewer than three editions.
    """
    if len(editions) < 3:
        return None
    recent = editions[-12:]
    counts = Counter((ed.edition_id, _kind(e.section)) for ed in recent for e in ed.entries
                     if e.section is not Section.LABOR_DISPUTES)  # fmt: skip
    rows = _rows(counts, [ed.edition_id for ed in recent])
    title = "Openings and closings over recent editions"
    subtitle = "Report entries per edition"
    lines = _describe(rows)
    alt_text = f"Bar chart: {subtitle.lower()}, openings and closings side by side, oldest first. " + " ".join(lines)
    return _paired_bars(rows, "Edition", title, subtitle), ChartInfo("trend", title, alt_text, lines)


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


def write_charts(folder: Path, editions: list[Edition]) -> list[ChartInfo]:
    """Write every chart for the last edition in `editions`.

    Args:
        folder: Output folder for this edition's charts.
        editions: Editions up to and including the one charted, oldest first.

    Returns:
        The charts written, in display order.
    """
    edition = editions[-1]
    built = [county_chart(edition), industry_chart(edition), pipeline_chart(edition), trend_chart(editions)]
    return [save(chart, info, folder) for chart, info in (b for b in built if b)]


IFRAME_EXTRA_HEIGHT = 140
"""Room for the title, panel headers and padding above the bars."""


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
        rows = max(len(c.lines), 1)
        height = rows * ROW_HEIGHT + IFRAME_EXTRA_HEIGHT
        src = f"../charts/{edition_id}/{c.name}.html"
        lines += [
            f'<iframe src="{src}" title="{c.title}" width="100%" height="{height}" '
            'style="border:0;max-width:640px" loading="lazy"></iframe>',
            "",
            f"**{c.title}.** In numbers:",
            "",
            *[f"- {line}" for line in c.lines],
            "",
            f"[Chart image]({'../charts/' + edition_id + '/' + c.name + '.png'}) · "
            f"[Chart data (Vega-Lite)]({'../charts/' + edition_id + '/' + c.name + '.json'})",
            "",
        ]
    return "\n".join(lines)
