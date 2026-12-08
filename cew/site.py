"""Write the GitHub Pages site (`docs/`) and its RSS feed."""

from __future__ import annotations

import html
import re
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cew.models import Edition
from cew.prose import long_date

SITE_TITLE = "CNY Employer Watch"
SITE_DESCRIPTION = (
    "A plain guide to who is opening, growing, closing, and cutting jobs in Central New York, "
    "from every New York State Department of Labor report on the region's employers."
)
DOL_PAGE = "https://dol.ny.gov/statistics-central-ny-expansions-contractions-and-labor-disputes"
JEKYLL_THEME = "jekyll-theme-primer"
FEED_ITEM_LIMIT = 30


@dataclass(frozen=True)
class SiteInfo:
    """Where the site and its files live.

    Attributes:
        repo: GitHub "owner/name".
    """

    repo: str

    @property
    def url(self) -> str:
        """The GitHub Pages URL."""
        owner, _, name = self.repo.partition("/")
        return f"https://{owner}.github.io/{name}"

    def raw_url(self, path: str) -> str:
        """Direct link to a file on the main branch, usable as an image source.

        Args:
            path: Repository-relative path.

        Returns:
            The URL.
        """
        return f"https://raw.githubusercontent.com/{self.repo}/main/{path}"

    def pdf_url(self, edition_id: str) -> str:
        """Raw download link for an archived PDF.

        Args:
            edition_id: The edition id.

        Returns:
            The URL.
        """
        return f"https://github.com/{self.repo}/raw/main/archive/{edition_id}.pdf"


def write_config(docs: Path) -> None:
    """Write Jekyll's `_config.yml`.

    Args:
        docs: The `docs/` folder.
    """
    (docs / "_config.yml").write_text(
        f"title: {SITE_TITLE}\ndescription: >-\n  {SITE_DESCRIPTION}\ntheme: {JEKYLL_THEME}\n",
        encoding="utf-8",
    )


def write_edition_pages(
    docs: Path, editions: list[Edition], reports: dict[str, str], extras: dict[str, str] | None = None
) -> None:
    """Write one page per edition from its report.

    Args:
        docs: The `docs/` folder.
        editions: All editions.
        reports: Report Markdown by edition id.
        extras: Markdown to add after the report, by edition id (charts).
    """
    extras = extras or {}
    folder = docs / "editions"
    folder.mkdir(parents=True, exist_ok=True)
    for ed in editions:
        front_matter = f'---\ntitle: "The {ed.edition_month} report (updated {long_date(ed.edition_date)})"\n---\n\n'
        (folder / f"{ed.edition_id}.md").write_text(
            front_matter + reports[ed.edition_id] + "\n\n" + extras.get(ed.edition_id, "") + "\n[All reports](../)\n",
            encoding="utf-8",
        )


def index_markdown(site: SiteInfo, editions: list[Edition]) -> str:
    """Build the home page.

    Args:
        site: Site locations.
        editions: All editions, oldest first.

    Returns:
        Markdown for `index.md`.
    """
    latest = editions[-1]
    lines = [
        f"# {SITE_TITLE}",
        "",
        SITE_DESCRIPTION,
        "",
        "The New York State Department of Labor keeps a short report on employers in Cayuga, "
        "Cortland, Madison, Onondaga, and Oswego counties: who is opening, expanding, closing, or "
        "laying people off. It updates the report twice a month, on its "
        "[labor data press release days](https://dol.ny.gov/labor-data-press-release-schedule), "
        "and its website only keeps the latest version. "
        "This site keeps every report, shows what changed between them, and puts it all in plain words.",
        "",
        f"**Start here:** [the {latest.edition_month} report, updated {long_date(latest.edition_date)}]"
        f"(editions/{latest.edition_id}.html), or "
        f"[search every business in it](tables/{latest.edition_id}.html).",
        "",
        "## Every report",
        "",
    ]
    for ed in reversed(editions):
        lines.append(
            f"- [The {ed.edition_month} report, updated {long_date(ed.edition_date)}](editions/{ed.edition_id}.html) "
            f"([the state's original]({site.pdf_url(ed.edition_id)}))"
        )
    lines += [
        "",
        "## More ways to explore",
        "",
        "- [Company profiles](companies/): each business's history across reports.",
        "- [Download the data](data/entries.csv) as a spreadsheet (CSV): one row per business, "
        "with the first and last report it appeared in.",
        "- [Follow by RSS](feed.xml) to hear about each new report.",
        f"- [How this works, and the code behind it](https://github.com/{site.repo}).",
        "",
        "## About",
        "",
        f"Everything here comes from the state's report, which is on the [Department of Labor's website]({DOL_PAGE}). "
        "Figures are the ones the report gives, picked out of its text automatically, so mistakes are "
        "possible. Check the original before relying on a single figure.",
        "",
    ]
    return "\n".join(lines)


def feed_xml(site: SiteInfo, editions: list[Edition], summaries: dict[str, str], now: datetime) -> str:
    """Build the RSS 2.0 feed, newest edition first.

    Args:
        site: Site locations.
        editions: All editions, oldest first.
        summaries: One-line summary by edition id.
        now: Time for `lastBuildDate`. `write_site` passes the latest
            edition's date, so rebuilding without a new edition changes nothing.

    Returns:
        The feed XML.
    """
    items = []
    for ed in reversed(editions[-FEED_ITEM_LIMIT:]):
        link = f"{site.url}/editions/{ed.edition_id}.html"
        title = html.escape(f"The {ed.edition_month} report, updated {long_date(ed.edition_date)}")
        summary = html.escape(summaries.get(ed.edition_id, ""))
        items.append(
            f"<item><title>{title}</title><link>{link}</link><guid>{link}</guid>"
            f"<description>{summary}</description></item>"
        )
    built = now.strftime("%a, %d %b %Y %H:%M:%S +0000")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n<rss version="2.0"><channel>'
        f"<title>{SITE_TITLE}</title><link>{site.url}/</link>"
        f"<description>{html.escape(SITE_DESCRIPTION)}</description><lastBuildDate>{built}</lastBuildDate>"
        + "".join(items)
        + "</channel></rss>\n"
    )


LAYOUT = """\
<!DOCTYPE html>
<html lang="{{ page.lang | default: site.lang | default: "en-US" }}">
  <head>
    <meta charset="UTF-8">
    <meta http-equiv="X-UA-Compatible" content="IE=edge">
    <meta name="viewport" content="width=device-width, initial-scale=1">

{% seo %}
    <link rel="stylesheet" href="{{ "/assets/css/style.css?v=" | append: site.github.build_revision | relative_url }}">
    {% include head-custom.html %}
  </head>
  <body>
    <div class="container-lg px-3 my-5 markdown-body">
      {% if site.title and site.title != page.title %}
      <h1><a href="{{ "/" | absolute_url }}">{{ site.title }}</a></h1>
      {% endif %}

      {{ content }}

      {% include pitch.html %}
    </div>
  </body>
</html>
"""
"""The Primer theme's page layout, with the site footer from `[pitch] site` added.

Written by the build so the footer appears on every Markdown page. The
theme's GitHub "Improve this page" footer and its heading-link script
(loaded from an outside server) are left out.
"""

LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")


def markdown_links_to_html(text: str) -> str:
    """Escape text and turn its Markdown links into HTML links.

    Args:
        text: Plain text with "[words](https://...)" links.

    Returns:
        HTML.

    Examples:
        >>> markdown_links_to_html("Hi & [book a time](https://cal.com/x).")
        'Hi &amp; <a href="https://cal.com/x">book a time</a>.'
    """
    escaped = html.escape(text, quote=False)
    return LINK.sub(lambda m: f'<a href="{html.escape(m.group(2))}">{m.group(1)}</a>', escaped)


def footer_html(text: str) -> str:
    """The site footer as HTML, or "" when there is no text.

    Args:
        text: The `[pitch] site` text, with Markdown links.

    Returns:
        A `<footer>` element.
    """
    if not text.strip():
        return ""
    return (
        '<footer class="site-pitch" style="border-top:1px solid #d0d7de;margin-top:3em;padding-top:1em;'
        f'font-size:0.9em;color:#57606a"><p>{markdown_links_to_html(text.strip())}</p></footer>'
    )


def write_layout(docs: Path, pitch: str) -> None:
    """Write the page layout and its footer include.

    Args:
        docs: The `docs/` folder.
        pitch: The `[pitch] site` text.
    """
    (docs / "_layouts").mkdir(parents=True, exist_ok=True)
    (docs / "_includes").mkdir(parents=True, exist_ok=True)
    (docs / "_layouts" / "default.html").write_text(LAYOUT, encoding="utf-8")
    (docs / "_includes" / "pitch.html").write_text(footer_html(pitch) + "\n", encoding="utf-8")


def write_site(
    root: Path,
    site: SiteInfo,
    editions: list[Edition],
    reports: dict[str, str],
    summaries: dict[str, str],
    extras: dict[str, str] | None = None,
) -> None:
    """Write every site file under `root/docs`.

    Args:
        root: Repository root.
        site: Site locations.
        editions: All editions, oldest first.
        reports: Report Markdown by edition id.
        summaries: One-line summary by edition id.
        extras: Markdown to add to each edition's page, by edition id.
    """
    docs = root / "docs"
    (docs / "data").mkdir(parents=True, exist_ok=True)
    write_config(docs)
    write_edition_pages(docs, editions, reports, extras)
    (docs / "index.md").write_text(index_markdown(site, editions), encoding="utf-8")
    latest = datetime.fromisoformat(editions[-1].edition_date).replace(tzinfo=UTC)
    (docs / "feed.xml").write_text(feed_xml(site, editions, summaries, latest), encoding="utf-8")
