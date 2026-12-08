#!/usr/bin/env python3
"""CNY Employer Watch command line.

Usage:
    python pipeline.py fetch   # download DOL's current PDF; archive it if new
    python pipeline.py inbox   # move PDFs dropped in inbox/ into archive/
    python pipeline.py build   # parse every archived edition; write data/ and docs/
    python pipeline.py newsletter [--edition ID]   # write newsletter/<ID>.md (default: latest)

`fetch` and `inbox` set the GitHub Actions step outputs `new` ("true" or
"false") and `editions` (space-separated new edition ids).

Any command that finds something a person should look at (a rejected
upload, a PDF that will not parse, an edition that fails the sanity checks)
writes it to `problems.md` and sets the step output `problems=true`; the
workflow turns that file into an issue.

`newsletter` writes notes on the AI step (which models answered, what was
rejected) to `newsletter-notes.md` for the workflow to add to the issue.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from dataclasses import dataclass, replace
from pathlib import Path

from cew.archive import archive_pdf, archived_pdfs
from cew.charts import VENDOR_DIR, ChartContext, site_markdown, write_charts
from cew.checks import edition_problems
from cew.compare import compare_editions
from cew.fetch import download_current
from cew.history import build_history, write_history_csv
from cew.knowledge import profile_slugs, track_companies, write_knowledge
from cew.models import Edition
from cew.newsletter.config import Settings, load_settings
from cew.newsletter.digest import find_updates
from cew.newsletter.render import (
    NewsletterInput,
    chart_gallery,
    chosen_charts,
    render_newsletter,
    render_report,
    write_newsletter,
)
from cew.newsletter.timeline import calendar
from cew.parse import NotTheReportError, parse_pdf
from cew.report import maintainer_notes
from cew.site import SiteInfo, footer_html, write_layout, write_site
from cew.stats import one_line_summary
from cew.table import table_link, write_table

DEFAULT_REPO = "quinn-p-mchugh/cny-employer-watch"
"""Used when not running in GitHub Actions, which sets GITHUB_REPOSITORY."""


@dataclass(frozen=True)
class Paths:
    """Repository folders.

    Attributes:
        root: Repository root.
    """

    root: Path

    @property
    def archive(self) -> Path:
        """Archived edition PDFs."""
        return self.root / "archive"

    @property
    def inbox(self) -> Path:
        """PDFs uploaded by hand, waiting to be archived."""
        return self.root / "inbox"

    @property
    def data(self) -> Path:
        """Parsed editions and the history CSV."""
        return self.root / "data"

    @property
    def rejected(self) -> Path:
        """Uploads that were not the report, kept for a person to look at."""
        return self.inbox / "rejected"

    @property
    def charts(self) -> Path:
        """Chart images, interactive pages, and specs, one folder per edition."""
        return self.root / "docs" / "charts"

    @property
    def newsletter(self) -> Path:
        """Newsletter drafts, one per edition."""
        return self.root / "newsletter"

    @property
    def newsletter_notes(self) -> Path:
        """Notes from the last newsletter run, for the workflow; never committed."""
        return self.root / "newsletter-notes.md"

    @property
    def problems(self) -> Path:
        """Problems found by the last command, for the workflow to report."""
        return self.root / "problems.md"


def report_problems(paths: Paths, problems: list[str]) -> None:
    """Write problems for the workflow to turn into an issue, and print them.

    Args:
        paths: Repository folders.
        problems: Problems in plain words; nothing is written if empty.
    """
    if not problems:
        return
    for problem in problems:
        print(f"PROBLEM: {problem}", file=sys.stderr)
    with paths.problems.open("a", encoding="utf-8") as f:
        f.writelines(f"- {problem}\n" for problem in problems)
    set_github_output(problems="true")


def set_github_output(**values: str) -> None:
    """Write step outputs when running in GitHub Actions; otherwise do nothing.

    Args:
        **values: Output names and values.
    """
    path = os.environ.get("GITHUB_OUTPUT")
    if not path:
        return
    with open(path, "a", encoding="utf-8") as f:
        for name, value in values.items():
            f.write(f"{name}={value}\n")


def cmd_fetch(paths: Paths) -> list[str]:
    """Download the current edition and archive it if new.

    Args:
        paths: Repository folders.

    Returns:
        New edition ids (zero or one).
    """
    pdf = download_current()
    edition_id = archive_pdf(pdf.body, pdf.url, paths.archive)
    return [edition_id] if edition_id else []


def inbox_pdfs(inbox: Path) -> list[Path]:
    """List PDFs waiting in the inbox, ignoring hidden files.

    Args:
        inbox: The inbox folder.

    Returns:
        PDF paths, sorted by name.
    """
    return [p for p in sorted(inbox.glob("*")) if not p.name.startswith(".") and p.suffix.lower() == ".pdf"]


def cmd_inbox(paths: Paths) -> list[str]:
    """Archive and remove every PDF in the inbox.

    A file that is not the report moves to `inbox/rejected/` and is
    reported as a problem, so it does not fail every later run.

    Args:
        paths: Repository folders.

    Returns:
        New edition ids.
    """
    new: list[str] = []
    problems: list[str] = []
    for pdf in inbox_pdfs(paths.inbox):
        try:
            edition_id = archive_pdf(pdf.read_bytes(), f"inbox/{pdf.name}", paths.archive)
        except NotTheReportError as e:
            paths.rejected.mkdir(parents=True, exist_ok=True)
            pdf.rename(paths.rejected / pdf.name)
            problems.append(f"Upload `inbox/{pdf.name}` was rejected and moved to `inbox/rejected/`: {e}")
            continue
        pdf.unlink()
        if edition_id:
            new.append(edition_id)
    report_problems(paths, problems)
    return new


def parse_archive(paths: Paths) -> tuple[list[Edition], list[str]]:
    """Parse every archived PDF and save each as JSON.

    Each PDF is parsed on its own, so one that fails does not stop the
    others. Editions that fail `edition_problems` are saved as JSON but
    not returned, so they never reach a report or the newsletter.

    Args:
        paths: Repository folders.

    Returns:
        Editions that passed, oldest first, and problems found.
    """
    out_dir = paths.data / "editions"
    out_dir.mkdir(parents=True, exist_ok=True)
    editions: list[Edition] = []
    problems: list[str] = []
    for pdf in archived_pdfs(paths.archive):
        try:
            edition = parse_pdf(pdf)
        except Exception as e:  # any parser failure is reported, not fatal
            problems.append(f"`archive/{pdf.name}` could not be parsed: {type(e).__name__}: {e}")
            continue
        (out_dir / f"{edition.edition_id}.json").write_text(
            json.dumps(edition.to_dict(), indent=1, ensure_ascii=False), encoding="utf-8"
        )
        found = edition_problems(edition)
        if found:
            problems += [f"Edition {edition.edition_id} held back: {p}" for p in found]
            continue
        editions.append(edition)
    return editions, problems


def edition_input(
    paths: Paths, site: SiteInfo, settings: Settings, editions: list[Edition], index: int, slugs: dict
) -> NewsletterInput:
    """Write an edition's charts, including the newsletter's calendar, and return its newsletter input.

    The newsletter and the full report both start here, so they show the
    same charts from the same data.

    Args:
        paths: Repository folders.
        site: Site locations.
        settings: Newsletter settings.
        editions: Publishable editions, oldest first.
        index: Which edition.
        slugs: Company page slugs by edition id, then entry key.

    Returns:
        The newsletter input, with its charts.
    """
    edition_id = editions[index].edition_id
    inp = newsletter_input(site, editions, index, [], slugs)
    cal = calendar(inp, settings, find_updates(inp, settings.changes.redline))
    ctx = chart_context(editions[: index + 1], settings, slugs.get(edition_id, {}))
    charts = write_charts(paths.charts / edition_id, ctx, [cal] if cal else [])
    return replace(inp, charts=charts)


def newsletter_input(site: SiteInfo, editions: list[Edition], index: int, charts: list, slugs: dict) -> NewsletterInput:
    """Everything the newsletter and the full report are built from, for one edition.

    Both use this, so they always describe an edition from the same data.

    Args:
        site: Site locations.
        editions: Publishable editions, oldest first.
        index: Which edition.
        charts: Charts written for it.
        slugs: Company page slugs by edition id, then entry key (see `profile_slugs`).

    Returns:
        The input.
    """
    edition = editions[index]
    previous = editions[index - 1] if index else None
    target = edition.edition_id
    tracks = {t.latest.key: t for t in track_companies(editions[: index + 1]) if t.last_seen == target}
    return NewsletterInput(
        edition=edition,
        previous=previous,
        comparison=compare_editions(previous, edition),
        tracks=tracks,
        site=site,
        report_url=f"{site.url}/editions/{target}.html",
        pdf_url=site.pdf_url(target),
        charts=charts,
        next_edition=editions[index + 1] if index + 1 < len(editions) else None,
        profiles=slugs.get(target, {}),
        previous_profiles=slugs.get(previous.edition_id, {}) if previous else {},
    )


def remove_orphans(paths: Paths) -> None:
    """Delete derived files for editions no longer in the archive.

    Newsletter drafts are kept: they record what was sent.

    Args:
        paths: Repository folders.
    """
    archived = {p.stem for p in archived_pdfs(paths.archive)}
    derived = [
        *(paths.data / "editions").glob("*.json"),
        *(paths.root / "docs" / "editions").glob("*.md"),
        *(paths.root / "docs" / "tables").glob("*.html"),
        *(paths.root / "docs" / "maintainers").glob("*.md"),
    ]
    for folder in paths.charts.glob("*") if paths.charts.exists() else []:
        if folder.is_dir() and folder.name not in archived and folder.name != VENDOR_DIR:
            print(f"Removing {folder.relative_to(paths.root)}: its PDF is no longer archived.")
            shutil.rmtree(folder)
    for path in derived:
        if path.stem not in archived:
            print(f"Removing {path.relative_to(paths.root)}: its PDF is no longer archived.")
            path.unlink()


def chart_context(editions: list[Edition], settings: Settings, profiles: dict[str, str] | None = None) -> ChartContext:
    """Set up charts for the last of `editions`.

    Args:
        editions: Editions up to and including the one charted, oldest first.
        settings: Newsletter settings, for the chart filters.
        profiles: Entry key to company profile slug, for drill-down links.

    Returns:
        The chart context.
    """
    previous = editions[-2] if len(editions) > 1 else None
    return ChartContext(
        editions=editions,
        comparison=compare_editions(previous, editions[-1]),
        megaproject_jobs=settings.charts.megaproject_jobs,
        recent_years=settings.charts.recent_years,
        upcoming_days=settings.promises.upcoming_days,
        profiles=profiles or {},
    )


def build_edition(
    paths: Paths, site: SiteInfo, settings: Settings, editions: list[Edition], index: int, slugs: dict
) -> tuple[str, str, str]:
    """Write one edition's table, charts, and maintainers' notes, and render its report page.

    Args:
        paths: Repository folders.
        site: Site locations.
        settings: Newsletter settings.
        editions: Publishable editions, oldest first.
        index: Which edition.
        slugs: Company page slugs by edition id, then entry key.

    Returns:
        (report Markdown, one-line summary for the feed, Markdown to add
        after the report: the table link, the charts the report doesn't
        show in place, and the maintainers' notes link).
    """
    ed = editions[index]
    inp = edition_input(paths, site, settings, editions, index, slugs)
    footer = footer_html(settings.pitch.site)
    write_table(paths.root / "docs", ed, inp.comparison, slugs.get(ed.edition_id, {}), footer)
    c = inp.comparison
    counts = (None, None, None) if c.baseline else (len(c.added), len(c.removed), len(c.updated))
    maintainers = paths.root / "docs" / "maintainers"
    maintainers.mkdir(parents=True, exist_ok=True)
    (maintainers / f"{ed.edition_id}.md").write_text(maintainer_notes(ed), encoding="utf-8")
    shown = {
        chart.name for chart in chosen_charts(inp, settings)
    }  # in the report already, where the newsletter has them
    more_charts = [chart for chart in inp.charts if chart.name not in shown]
    notes = f"\n[Notes for maintainers](../maintainers/{ed.edition_id}.html)\n"
    extra = table_link(ed.edition_id) + site_markdown(more_charts, ed.edition_id) + notes
    return render_report(inp, settings), one_line_summary(ed, *counts), extra


def cmd_build(paths: Paths, site: SiteInfo) -> None:
    """Rebuild all derived files from the archive.

    Args:
        paths: Repository folders.
        site: Site locations.
    """
    remove_orphans(paths)
    editions, problems = parse_archive(paths)
    report_problems(paths, problems)
    if not editions:
        print("No archived editions yet.")
        return
    write_history_csv(build_history(editions), paths.root / "docs" / "data" / "entries.csv")
    settings = load_settings(paths.root / "newsletter.toml")
    slugs = profile_slugs(write_knowledge(paths.root, site, editions))
    reports, summaries, extras = {}, {}, {}
    for i, ed in enumerate(editions):
        reports[ed.edition_id], summaries[ed.edition_id], extras[ed.edition_id] = build_edition(
            paths, site, settings, editions, i, slugs
        )
    write_site(paths.root, site, editions, reports, summaries, extras)
    write_layout(paths.root / "docs", settings.pitch.site)
    print(f"Built {len(editions)} edition(s); latest {editions[-1].edition_id}.")


def cmd_newsletter(paths: Paths, site: SiteInfo, edition_id: str | None) -> Path | None:
    """Write the newsletter draft for one edition.

    Args:
        paths: Repository folders.
        site: Site locations.
        edition_id: The edition, or None for the latest.

    Returns:
        The draft's path, or None if the edition is missing or held back.
    """
    editions, problems = parse_archive(paths)
    report_problems(paths, problems)
    ids = [e.edition_id for e in editions]
    target = edition_id or (ids[-1] if ids else None)
    if target not in ids:
        print(f"No publishable edition {target!r}; no newsletter written.")
        return None
    index = ids.index(target)
    settings = load_settings(paths.root / "newsletter.toml")
    slugs = profile_slugs(track_companies(editions))
    inp = edition_input(paths, site, settings, editions, index, slugs)
    text, notes = render_newsletter(inp, settings)
    out = paths.newsletter / f"{target}.md"
    write_newsletter(out, text)
    gallery = chart_gallery(inp, settings)
    if gallery:
        write_newsletter(paths.newsletter / f"{target}-charts.md", gallery)
    paths.newsletter_notes.write_text("".join(f"- {n}\n" for n in notes), encoding="utf-8")
    for note in notes:
        print(f"NOTE: {note}")
    print(f"Wrote {out.relative_to(paths.root)}.")
    return out


def main(argv: list[str] | None = None) -> int:
    """Run one pipeline command.

    Args:
        argv: Command-line arguments without the program name.

    Returns:
        A process exit code.
    """
    parser = argparse.ArgumentParser(description="CNY Employer Watch pipeline.")
    parser.add_argument("command", choices=["fetch", "inbox", "build", "newsletter"])
    parser.add_argument("--edition", help="Edition id for `newsletter` (default: the latest).")
    args = parser.parse_args(argv)
    paths = Paths(Path(__file__).resolve().parent)
    site = SiteInfo(os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO))
    if args.command == "build":
        cmd_build(paths, site)
        return 0
    if args.command == "newsletter":
        cmd_newsletter(paths, site, args.edition)
        return 0
    new = cmd_fetch(paths) if args.command == "fetch" else cmd_inbox(paths)
    set_github_output(new="true" if new else "false", editions=" ".join(new))
    return 0


if __name__ == "__main__":
    sys.exit(main())
