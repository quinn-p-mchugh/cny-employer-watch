"""Assemble the newsletter draft for one edition."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

from cew.charts import ChartContext, ChartInfo
from cew.compare import Comparison
from cew.knowledge import Track
from cew.models import Edition, Section
from cew.newsletter import openrouter
from cew.newsletter.config import LEAD_CHART, Audience, Settings
from cew.newsletter.plain import how_to_read, item_sentence, section_lead, summary_sentences
from cew.newsletter.sections import events_section, promises_section, stories_section, themes_section
from cew.newsletter.select import Item, choose_items, item_line, model_data, rank_value, split_by_date
from cew.newsletter.writer import Writer, fill
from cew.prose import long_date
from cew.site import SiteInfo
from cew.stats import edition_stats

PASTE_NOTE = (
    "<!-- Paste-ready draft. To use it: open this file on GitHub (or the issue that links it), "
    "select the rendered text from the title down, copy, and paste into a new Substack post. "
    "Review it, then publish or schedule. -->"
)


@dataclass(frozen=True)
class NewsletterInput:
    """Everything one newsletter is built from.

    Attributes:
        edition: The edition.
        previous: The edition before it, or None.
        comparison: How they differ.
        tracks: Company history by current entry key.
        site: Site locations, for links.
        report_url: Link to the full report for this edition.
        pdf_url: Link to the original PDF.
        charts: Charts written for this edition.
    """

    edition: Edition
    previous: Edition | None
    comparison: Comparison
    tracks: dict[str, Track]
    site: SiteInfo
    report_url: str
    pdf_url: str
    charts: list[ChartInfo] = field(default_factory=list)


def glance(inp: NewsletterInput) -> list[str]:
    """The fixed "At a glance" lines, from counts alone.

    Args:
        inp: Newsletter input.

    Returns:
        Markdown lines.
    """
    s = edition_stats(inp.edition)
    lines = [
        "## At a glance",
        "",
        f"- {s.count(Section.EXPANSIONS)} openings, expansions and recalls; "
        f"{s.count(Section.LAYOFFS)} layoffs and closings.",
        f"- {s.layoff_workers_stated} workers affected by layoffs, where the report gives a number "
        f"({s.layoff_entries_with_number} of {s.layoff_entries} entries).",
        f"- {s.warn_notices} WARN notices (the state's advance notice of large layoffs).",
    ]
    c = inp.comparison
    if not c.baseline:
        counts = f"{len(c.added)} new, {len(c.changed)} updated, {len(c.removed)} dropped"
        lines.append(f"- Since the last edition: {counts}.")
    return [*lines, ""]


def make_writer(settings: Settings, site: SiteInfo) -> Writer:
    """Set up the model writer, or one that writes nothing.

    Args:
        settings: Newsletter settings.
        site: Site locations, sent to OpenRouter as the app's URL.

    Returns:
        A writer. Its notes say why it writes nothing, if so.
    """
    writer = Writer(settings, None, [])
    if not settings.llm.enabled:
        writer.notes.append("AI paragraphs are turned off in newsletter.toml.")
        return writer
    key = os.environ.get(settings.llm.api_key_env, "")
    if not key:
        writer.notes.append(f"No {settings.llm.api_key_env} secret is set, so no AI paragraphs were written.")
        return writer
    try:
        listed = openrouter.fetch_models()
        models = openrouter.choose_free_models(listed, settings.llm.preferred_models, settings.llm.min_context_tokens)
    except Exception as e:  # any network or format failure means: no paragraphs, not no draft
        writer.notes.append(f"Could not list OpenRouter models ({type(e).__name__}: {e}).")
        return writer
    if not models:
        writer.notes.append("OpenRouter listed no free models.")
    writer.client = openrouter.Client(
        api_key=key,
        site_url=site.url,
        app_name=settings.name,
        max_requests=settings.llm.max_requests,
        timeout=settings.llm.timeout_seconds,
        temperature=settings.llm.temperature,
        reasoning_models=openrouter.reasoning_ids(listed),
    )
    writer.models = models
    writer.notes.append(f"{len(models)} free models available; trying in this order: {', '.join(models[:8])}.")
    return writer


def audience_section(
    inp: NewsletterInput, audience: Audience, settings: Settings, writer: Writer, listed: set[str]
) -> list[str]:
    """One audience's heading, paragraph and list.

    Args:
        inp: Newsletter input.
        audience: The audience.
        settings: Newsletter settings.
        writer: Model writer.
        listed: Keys listed under earlier audiences; updated in place.

    Returns:
        Markdown lines, or none if no entry matches.
    """
    items = choose_items(inp.edition, inp.comparison, audience, settings, inp.tracks, listed)
    if not items:
        return []
    prompt = fill(
        settings.read_prompt(audience.prompt),
        title=audience.title,
        title_lower=audience.title[:1].lower() + audience.title[1:],
        focus=audience.focus,
        edition_month=inp.edition.edition_month,
    )
    paragraph = writer.paragraph(audience.id, prompt, [model_data(i) for i in items], audience.words)
    lines = [f"## {audience.title}", ""]
    lead = section_lead(audience)
    if lead:
        lines += [lead, ""]
    if paragraph:
        lines += [paragraph, ""]
    as_of = inp.edition.edition_date
    if audience.past_days:
        upcoming, past = split_by_date(items, as_of)
        for title, group in ((audience.upcoming_title, upcoming), (audience.past_title, past)):
            if group:
                lines += [f"### {fill(title, days=audience.past_days)}", ""]
                lines += [_line(i, audience, as_of, settings.max_figures) for i in group]
                lines.append("")
    elif audience.group_by == "category":
        lines += grouped_lines(items, audience, as_of, settings.max_figures)
    else:
        lines += [_line(i, audience, as_of, settings.max_figures) for i in items]
    return [*lines, ""]


def _line(item: Item, audience: Audience, as_of: str, limit: int) -> str:
    """One item in the audience's chosen style."""
    if audience.style == "sentences":
        return item_sentence(item, audience, as_of)
    return item_line(item, audience, as_of, limit)


def grouped_lines(items: list[Item], audience: Audience, as_of: str, limit: int) -> list[str]:
    """List items under industry subheadings, so readers can find their field.

    Groups are ordered by their largest stated jobs figure, then by size.

    Args:
        items: Chosen items, already ranked.
        audience: The audience, for the fields to show.
        as_of: The edition date.
        limit: Most figures per field.

    Returns:
        Markdown lines.
    """
    groups: dict[str, list[Item]] = {}
    for item in items:
        groups.setdefault(item.entry.category or "Other", []).append(item)

    def biggest(group: str) -> float:
        return max(rank_value(i.entry, audience.rank_by) for i in groups[group])

    order = sorted(groups, key=lambda g: (g == "Other", -biggest(g), -len(groups[g])))
    lines: list[str] = []
    for group in order:
        lines += [f"**{group}**", ""]
        lines += [_line(i, audience, as_of, limit) for i in groups[group]]
        lines.append("")
    return lines


def summary(inp: NewsletterInput, settings: Settings, writer: Writer) -> list[str]:
    """The short version: what this edition says about the local economy.

    The model rewrites the data-built sentences into a guiding paragraph;
    if it fails, the sentences themselves are used, so this part is never empty.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        writer: Model writer.

    Returns:
        Markdown lines.
    """
    if not settings.intro_enabled:
        return []
    editions = [e for e in (inp.previous, inp.edition) if e]
    ctx = ChartContext(editions, inp.comparison, settings.charts.megaproject_jobs, settings.charts.recent_years)
    sentences = summary_sentences(inp, ctx)
    prompt = fill(
        settings.read_prompt(settings.intro_prompt),
        edition_month=inp.edition.edition_month,
        edition_date=long_date(inp.edition.edition_date),
    )
    data = {"facts": sentences, "largest_items": _largest(inp)}
    text = writer.paragraph("summary", prompt, data, settings.intro_words) or " ".join(sentences)
    return ["## The short version", "", text, ""]


def intro(inp: NewsletterInput, settings: Settings, writer: Writer) -> list[str]:
    """The AI-written opening paragraph, if enabled and it succeeds.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        writer: Model writer.

    Returns:
        Markdown lines.
    """
    if not settings.intro_enabled:
        return []
    s, c = edition_stats(inp.edition), inp.comparison
    data = {
        "openings_and_expansions": s.count(Section.EXPANSIONS),
        "layoffs_and_closings": s.count(Section.LAYOFFS),
        "workers_affected_by_layoffs_as_stated": s.layoff_workers_stated,
        "warn_notices": s.warn_notices,
        "first_edition_compared": c.baseline,
        "new_entries": [inp.edition.by_key()[k].company for k in c.added][:15] if not c.baseline else [],
        "largest_items": _largest(inp),
    }
    prompt = fill(
        settings.read_prompt(settings.intro_prompt),
        edition_month=inp.edition.edition_month,
        edition_date=inp.edition.edition_date,
    )
    text = writer.paragraph("intro", prompt, data, settings.intro_words)
    return [text, ""] if text else []


LARGEST_COUNT = 5


def _largest(inp: NewsletterInput) -> list[dict]:
    """The entries with the biggest jobs figures, for the intro."""

    def size(e):
        return max((f.value_max or f.value or 0 for f in e.facts if f.is_jobs), default=0)

    top = sorted(inp.edition.entries, key=size, reverse=True)[:LARGEST_COUNT]
    return [{"company": e.company, "section": e.section.title, "figures": e.job_mentions} for e in top if size(e)]


def footer(inp: NewsletterInput, settings: Settings, writer: Writer) -> list[str]:
    """Sources, method note and the AI disclosure.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        writer: Model writer, for which models were used.

    Returns:
        Markdown lines.
    """
    lines = ["---", "", fill(settings.footer, site_url=inp.site.url), ""]
    table = f"{inp.site.url}/tables/{inp.edition.edition_id}.html"
    lines.append(
        f"You can [search every business in this report]({table}), read [the full report]({inp.report_url}) "
        f"or see [the state's original PDF]({inp.pdf_url})."
    )
    if writer.used_models:
        lines += [
            "",
            f"*The short summaries were drafted by an AI model ({', '.join(sorted(writer.used_models))}) "
            "from the report's figures and checked automatically; the lists come straight from the report.*",
        ]
    if settings.subscribe_line:
        lines += ["", settings.subscribe_line]
    return [*lines, ""]


def render_newsletter(inp: NewsletterInput, settings: Settings) -> tuple[str, list[str]]:
    """Build the draft.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        The Markdown draft and notes on what the AI step did.
    """
    writer = make_writer(settings, inp.site)
    lines = [
        PASTE_NOTE,
        "",
        f"# {settings.name}: {inp.edition.edition_month}",
        "",
        f"*{settings.tagline} From the state's report updated {long_date(inp.edition.edition_date)}.*",
        "",
    ]
    listed: set[str] = set()
    for part in settings.order:
        lines += _part(part, inp, settings, writer, listed)
    lines += footer(inp, settings, writer)
    if writer.client:
        writer.notes.append(f"{writer.client.requests_made} model requests used.")
    return "\n".join(lines), writer.notes


def chosen_charts(inp: NewsletterInput, settings: Settings) -> list[ChartInfo]:
    """The charts `[charts] include` names, in that order, with "lead" resolved.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        Charts that exist for this edition; names without data are skipped.
    """
    by_name = {c.name: c for c in inp.charts}
    names = []
    lead = "changes" if "changes" in by_name else "sectors"
    for wanted in settings.charts.include:
        name = lead if wanted == LEAD_CHART else wanted
        if name in by_name and name not in names:
            names.append(name)
    return [by_name[n] for n in names]


def chart_block(chart: ChartInfo, site: SiteInfo) -> list[str]:
    """One chart as Markdown: image with short alt text, its numbers, and links.

    Args:
        chart: The chart.
        site: Site locations, for image and page URLs.

    Returns:
        Markdown lines.
    """
    png = chart.files["png"]
    rel = png.as_posix()[png.as_posix().index("docs/charts/") :]
    page = f"{site.url}/{rel.removeprefix('docs/').removesuffix('.png')}.html"
    return [
        f"**{chart.title}.**",
        "",
        f"![{chart.alt}]({site.raw_url(rel)})",
        "",
        f"*[Open the interactive chart]({page}) to see the employers behind each bar.*",
        "",
    ]


def charts_section(inp: NewsletterInput, settings: Settings) -> list[str]:
    """The charts chosen for the draft.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        Markdown lines.
    """
    return [line for chart in chosen_charts(inp, settings) for line in chart_block(chart, inp.site)]


def chart_gallery(inp: NewsletterInput, settings: Settings) -> str:
    """Every chart not in the draft, ready to paste in, for the draft issue.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        Markdown, or "" if every chart is already in the draft.
    """
    chosen = {c.name for c in chosen_charts(inp, settings)}
    extra = [c for c in inp.charts if c.name not in chosen]
    if not extra:
        return ""
    lines = [
        "## More charts you can add",
        "",
        "Copy a chart's image and its *In numbers* line into the post. To make one permanent, add its name "
        "to `[charts] include` in `newsletter.toml`. When you paste an image into Substack, set its alt "
        "text to the line given.",
        "",
    ]
    for chart in extra:
        lines += [f"### {chart.title}", "", f"Name: `{chart.name}` · Mainly for: {chart.audience}", ""]
        lines += chart_block(chart, inp.site)
        lines += [f"Alt text: {chart.alt}", ""]
    return "\n".join(lines)


def _part(name: str, inp: NewsletterInput, settings: Settings, writer: Writer, listed: set[str]) -> list[str]:
    """Render one part named in `[layout] order`."""
    parts = {
        "summary": lambda: summary(inp, settings, writer),
        "intro": lambda: intro(inp, settings, writer),
        "howto": lambda: how_to_read(inp, settings),
        "glance": lambda: glance(inp),
        "charts": lambda: charts_section(inp, settings),
        "stories": lambda: stories_section(inp, settings, writer, listed),
        "themes": lambda: themes_section(inp, settings, writer),
        "promises": lambda: promises_section(inp, settings),
        "events": lambda: events_section(inp, settings),
        "audiences": lambda: [
            line for a in settings.audiences for line in audience_section(inp, a, settings, writer, listed)
        ],
    }
    return parts[name]()


def write_newsletter(path: Path, text: str) -> None:
    """Save a draft.

    Args:
        path: Output file; parent folders are created.
        text: The draft.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
