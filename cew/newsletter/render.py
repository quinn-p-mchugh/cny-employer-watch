"""Assemble the newsletter draft for one edition."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from cew.charts import ChartContext, ChartInfo, chart_embed
from cew.compare import Comparison
from cew.knowledge import Track
from cew.models import Edition, Entry, Section
from cew.newsletter import openrouter
from cew.newsletter.config import LEAD_CHART, Audience, Settings, full_report_settings
from cew.newsletter.digest import (
    Block,
    Updates,
    about_section,
    blocks,
    brief_section,
    candidates,
    changes_section,
    find_updates,
    line_style,
    more_line,
    rest_section,
    status_lines,
    survey_line,
)
from cew.newsletter.plain import how_to_read, section_lead, summary_sentences
from cew.newsletter.sections import events_section, promises_section, stories_section, themes_section
from cew.newsletter.select import item_line, model_data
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
        next_edition: The edition after this one, for the full report's links.
        profiles: Company page slug by entry key, for this edition.
        previous_profiles: The same for the previous edition, for
            businesses that left the report.
    """

    edition: Edition
    previous: Edition | None
    comparison: Comparison
    tracks: dict[str, Track]
    site: SiteInfo
    report_url: str
    pdf_url: str
    charts: list[ChartInfo] = field(default_factory=list)
    next_edition: Edition | None = None
    profiles: dict[str, str] = field(default_factory=dict)
    previous_profiles: dict[str, str] = field(default_factory=dict)

    def profile_url(self, key: str, previous: bool = False) -> str:
        """The company page for an entry key, or "" when it has none.

        Args:
            key: An entry key.
            previous: Look the key up in the previous edition.

        Returns:
            An absolute address on the site.
        """
        slug = (self.previous_profiles if previous else self.profiles).get(key)
        return f"{self.site.url}/companies/{slug}.html" if slug else ""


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
        f"- {s.count(Section.EXPANSIONS)} openings, expansions, and recalls; "
        f"{s.count(Section.LAYOFFS)} layoffs and closings.",
        f"- {s.layoff_workers_stated} workers affected by layoffs, where the report gives a number "
        f"({s.layoff_entries_with_number} of {s.layoff_entries} entries).",
        f"- {s.warn_notices} WARN notices (the state's advance notice of large layoffs).",
    ]
    c = inp.comparison
    if not c.baseline:
        counts = f"{len(c.added)} new, {len(c.updated)} updated, {len(c.removed)} dropped"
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
    inp: NewsletterInput,
    audience: Audience,
    settings: Settings,
    writer: Writer,
    listed: set[str],
    updates: Updates | None = None,
) -> list[str]:
    """One audience's heading, note, optional paragraph, and lines.

    Args:
        inp: Newsletter input.
        audience: The audience.
        settings: Newsletter settings.
        writer: Model writer, for the optional paragraph (`words` above 0).
        listed: Keys listed in earlier parts; skipped unless
            `repeat_companies`, and updated in place.
        updates: Field-level changes since the last report.

    Returns:
        Markdown lines, or none if no entry matches.
    """
    updates = updates if updates is not None else find_updates(inp, settings.changes.redline)
    items = candidates(inp, audience, settings, updates)
    if not settings.repeat_companies:
        items = [i for i in items if i.entry.key not in listed]
    as_of = inp.edition.edition_date
    found = blocks(items, audience, settings, as_of, updates)
    if not found:
        return []
    lines = [f"## {audience.title}", ""]
    lead = section_lead(audience)
    if lead:
        lines += [lead, ""]
    if audience.note:
        lines += [fill(audience.note, days=audience.past_days), ""]
    lines += _paragraph(inp, audience, settings, writer, [i for b in found for i in b.items])
    for block in found:
        lines += _block_lines(block, inp, audience, settings, updates)
        listed.update(i.entry.key for i in block.items)
    return lines


def _paragraph(inp: NewsletterInput, audience: Audience, settings: Settings, writer: Writer, shown: list) -> list[str]:
    """The optional AI paragraph under a section heading, when `words` is above 0.

    Args:
        inp: Newsletter input.
        audience: The section.
        settings: Newsletter settings.
        writer: Model writer.
        shown: The items the section lists, sent to the model.

    Returns:
        Markdown lines: the paragraph, or none.
    """
    if not audience.words:
        return []
    prompt = fill(
        settings.read_prompt(audience.prompt),
        title=audience.title,
        title_lower=audience.title[:1].lower() + audience.title[1:],
        focus=audience.focus,
        edition_month=inp.edition.edition_month,
    )
    paragraph = writer.paragraph(audience.id, prompt, [model_data(i) for i in shown], audience.words)
    return [paragraph, ""] if paragraph else []


def _block_lines(
    block: Block, inp: NewsletterInput, audience: Audience, settings: Settings, updates: Updates
) -> list[str]:
    """One subsection: its heading, lines, and "And N more".

    Args:
        block: The subsection.
        inp: Newsletter input.
        audience: Its section.
        settings: Newsletter settings.
        updates: Field-level changes.

    Returns:
        Markdown lines.
    """
    as_of = inp.edition.edition_date
    lines = [f"### {block.title}", ""] if block.title else []
    if audience.style == "list":
        lines += [item_line(i, audience, as_of, settings.max_figures) for i in block.items]
    else:
        compare = not inp.comparison.baseline
        lines += status_lines(block.items, audience.fields, line_style(inp, settings, updates), compare)
    more = more_line(block.hidden, inp.report_url)
    return [*lines, *([""] if more and lines and not lines[-1].lstrip().startswith("- ") else []), *more, ""]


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
    """The entries with the biggest jobs figures, for the intro.

    Args:
        inp: Newsletter input.

    Returns:
        Up to `LARGEST_COUNT` entries as dicts, for the model.
    """

    def size(e: Entry) -> float:
        """An entry's largest jobs figure.

        Args:
            e: An entry.

        Returns:
            The figure, or 0.
        """
        return max((f.value_max or f.value or 0 for f in e.facts if f.is_jobs), default=0)

    top = sorted(inp.edition.entries, key=size, reverse=True)[:LARGEST_COUNT]
    return [{"company": e.company, "section": e.section.title, "figures": e.job_mentions} for e in top if size(e)]


def footer(inp: NewsletterInput, settings: Settings, writer: Writer) -> list[str]:
    """Sources, method note, and the AI disclosure.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.
        writer: Model writer, for which models were used.

    Returns:
        Markdown lines.
    """
    lines = ["---", ""]
    # On the website the site footer carries the pitch, so the full report leaves it out here.
    if settings.pitch.bottom.strip() and not settings.full:
        lines += [settings.pitch.bottom.strip(), ""]
    lines += [fill(settings.footer, site_url=inp.site.url), ""]
    table = f"{inp.site.url}/tables/{inp.edition.edition_id}.html"
    if settings.full:
        lines.append(
            f"You can [search, filter, and sort every business in this report]({table}) "
            f"or see [the state's original PDF]({inp.pdf_url})."
        )
    else:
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
    survey = survey_line(settings.survey.bottom, settings.survey.url)
    if survey:
        lines += ["", *survey[:1]]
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
    title = (
        f"# The {inp.edition.edition_month} report, updated {long_date(inp.edition.edition_date)}"
        if settings.full
        else f"# {settings.name}: {inp.edition.edition_month}"
    )
    lines = [
        *([] if settings.full else [PASTE_NOTE, ""]),
        title,
        "",
        *report_nav(inp, settings),
        *browse_links(inp, settings),
        f"*{settings.tagline} From the state's report updated {long_date(inp.edition.edition_date)}.*",
        "",
        *survey_line(settings.survey.top, settings.survey.url),
        *([settings.pitch.top.strip(), ""] if settings.pitch.top.strip() else []),
    ]
    if not settings.survey.url:
        writer.notes.append("No survey link: set `[survey] url` in newsletter.toml to add one at the top and end.")
    listed: set[str] = set()
    updates = find_updates(inp, settings.changes.redline)
    for part in report_order(settings):
        lines += _part(part, inp, settings, writer, listed, updates)
    lines += footer(inp, settings, writer)
    if settings.full:
        lines = with_contents(lines)
    if writer.client:
        writer.notes.append(f"{writer.client.requests_made} model requests used.")
    return "\n".join(lines), writer.notes


def report_order(settings: Settings) -> tuple[str, ...]:
    """The parts in order: the newsletter's, plus the full report's list of every other entry after "changes".

    Args:
        settings: Newsletter settings.

    Returns:
        Part names in order.
    """
    if not settings.full:
        return settings.order
    order = list(settings.order)
    order.insert(order.index("changes") + 1 if "changes" in order else len(order), "rest")
    return tuple(order)


def report_nav(inp: NewsletterInput, settings: Settings) -> list[str]:
    """Links to the previous and next reports, for the full report on the website; none in the newsletter.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings; only the full report has links.

    Returns:
        Markdown lines.
    """
    if not settings.full:
        return []
    links = []
    if inp.previous:
        links.append(f"[Previous report: {long_date(inp.previous.edition_date)}]({inp.previous.edition_id}.html)")
    links.append("[All reports](../)")
    if inp.next_edition:
        links.append(f"[Next report: {long_date(inp.next_edition.edition_date)}]({inp.next_edition.edition_id}.html)")
    return [" | ".join(links), ""]


def browse_links(inp: NewsletterInput, settings: Settings) -> list[str]:
    """Shortcuts into the searchable table, filtered, for the full report; none in the newsletter.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings; only the full report has links.

    Returns:
        Markdown lines.
    """
    if not settings.full:
        return []
    table = f"../tables/{inp.edition.edition_id}.html"
    views = [
        ("Hiring, with pay stated", "kind=Opening&pay=yes"),
        ("Most new jobs", "kind=Opening&sort=jobs-desc"),
        ("Layoffs and closings, newest first", "kind=Closing&sort=date-desc"),
    ]
    if not inp.comparison.baseline:
        views += [("New since the last report", "status=New"), ("Updated since the last report", "status=Updated")]
    return ["**Browse the table:** " + " | ".join(f"[{label}]({table}?{query})" for label, query in views), ""]


def heading_id(heading: str) -> str:
    """The id the website (kramdown) gives a heading, for links to it.

    Args:
        heading: A heading's text, without the leading #s.

    Returns:
        The id.

    Examples:
        >>> heading_id("Also changed since January 22, 2025")
        'also-changed-since-january-22-2025'
    """
    text = re.sub(r"[^a-zA-Z0-9 -]", "", heading).strip().lower().replace(" ", "-")
    return re.sub(r"^[^a-z]+", "", text) or "section"


def with_contents(lines: list[str]) -> list[str]:
    """Add "On this page", a list of links to the second-level headings, before the first one.

    Args:
        lines: The page's Markdown lines.

    Returns:
        The lines with the contents list added.
    """
    headings = [x[3:] for x in lines if x.startswith("## ")]
    if len(headings) < 3:
        return lines
    first = next(n for n, x in enumerate(lines) if x.startswith("## "))
    contents = ["**On this page:** " + " | ".join(f"[{h}](#{heading_id(h)})" for h in headings), ""]
    return [*lines[:first], *contents, *lines[first:]]


def render_report(inp: NewsletterInput, settings: Settings) -> str:
    """The full report for the website: the newsletter with every entry and whole paragraphs.

    It is the same renderer with `full_report_settings`, so the report and
    the newsletter can never disagree. The site adds the charts after it.

    Args:
        inp: Newsletter input.
        settings: The newsletter's settings.

    Returns:
        Markdown.
    """
    text, _ = render_newsletter(inp, full_report_settings(settings))
    return text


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


def chart_block(chart: ChartInfo, site: SiteInfo, alt: str = "") -> list[str]:
    """One chart as Markdown: bold title, image with alt text, and a link to the interactive chart.

    Args:
        chart: The chart.
        site: Site locations, for image and page URLs.
        alt: Alt text; the chart's full description when empty.

    Returns:
        Markdown lines.
    """
    png = chart.files["png"]
    rel = png.as_posix()[png.as_posix().index("docs/charts/") :]
    page = f"{site.url}/{rel.removeprefix('docs/').removesuffix('.png')}.html"
    return [
        f"**{chart.title}.**",
        "",
        f"![{alt or chart.alt}]({site.raw_url(rel)})",
        "",
        f"*[Open the interactive chart]({page}) to see the employers behind each bar.*",
        "",
    ]


def charts_section(inp: NewsletterInput, settings: Settings) -> list[str]:
    """The charts chosen for the draft, each under its own heading.

    The newsletter shows each as an image with short alt text: the items
    are listed in the sections below, so the alt text points there instead
    of repeating them. The full report embeds the interactive chart, with
    its items as text.

    Args:
        inp: Newsletter input.
        settings: Newsletter settings.

    Returns:
        Markdown lines.
    """
    lines: list[str] = []
    for c in chosen_charts(inp, settings):
        lines += [f"## {c.title}", ""]
        if settings.full:
            lines += chart_embed(c, inp.edition.edition_id)
        else:
            alt = f"{c.title}. {c.alt.split('. ')[0]}. The same items are listed in the sections below."
            lines += chart_block(c, inp.site, alt)[2:]  # the heading replaces the bold title
        lines += c.notes
    return lines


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


def _part(
    name: str, inp: NewsletterInput, settings: Settings, writer: Writer, listed: set[str], updates: Updates
) -> list[str]:
    """Render one part named in `[layout] order`.

    Args:
        name: A part name, or "audience:<id>".
        inp: Newsletter input.
        settings: Newsletter settings.
        writer: Model writer.
        listed: Keys already shown; parts add theirs.
        updates: Field-level changes.

    Returns:
        The part's Markdown lines.
    """
    if name.startswith("audience:"):
        chosen = [a for a in settings.audiences if a.id == name.removeprefix("audience:")]
        return [text for a in chosen for text in audience_section(inp, a, settings, writer, listed, updates)]
    placed = {p.removeprefix("audience:") for p in settings.order if p.startswith("audience:")}
    parts = {
        "about": lambda: about_section(inp, settings),
        "brief": lambda: brief_section(inp, settings, updates),
        "changes": lambda: changes_section(inp, settings, updates, listed),
        "rest": lambda: rest_section(inp, settings, updates, listed),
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
            text
            for a in settings.audiences
            if a.id not in placed
            for text in audience_section(inp, a, settings, writer, listed, updates)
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
