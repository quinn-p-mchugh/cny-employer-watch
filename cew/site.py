"""Write the GitHub Pages site (`docs/`) and its RSS feed."""

from __future__ import annotations

import html
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from cew.models import Edition

SITE_TITLE = "CNY Employer Watch"
SITE_DESCRIPTION = (
    "Every edition of NYS DOL's Central New York Expansions, Contractions and Labor "
    "Disputes report, archived and compared: who is opening, expanding, closing and laying off."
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
        front_matter = f'---\ntitle: "{ed.edition_month} edition (updated {ed.edition_date})"\n---\n\n'
        (folder / f"{ed.edition_id}.md").write_text(
            front_matter + reports[ed.edition_id] + "\n\n" + extras.get(ed.edition_id, "") + "\n[All editions](../)\n",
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
        "NYS DOL's website keeps only the current edition of this report. This site keeps all of "
        "them, and lists what changed between editions.",
        "",
        f"**Latest:** [{latest.edition_month} edition, updated {latest.edition_date}]"
        f"(editions/{latest.edition_id}.html)",
        "",
        "## All editions",
        "",
    ]
    for ed in reversed(editions):
        lines.append(
            f"- [{ed.edition_month}, updated {ed.edition_date}](editions/{ed.edition_id}.html) "
            f"([original PDF]({site.pdf_url(ed.edition_id)}))"
        )
    lines += [
        "",
        "## Data",
        "",
        "- [entries.csv](data/entries.csv): every entry ever seen, with first and last edition it appeared in.",
        f"- [Source code and raw files](https://github.com/{site.repo})",
        "- [RSS feed](feed.xml)",
        "",
        "## About",
        "",
        f"Source: [NYS Department of Labor, Central NY Expansions, Contractions and Labor Disputes]({DOL_PAGE}). "
        "The original PDFs are DOL's work. Summaries and data here are generated automatically by "
        "pattern matching and may contain errors; check the original PDF before relying on a figure.",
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
        title = html.escape(f"{ed.edition_month} edition, updated {ed.edition_date}")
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
