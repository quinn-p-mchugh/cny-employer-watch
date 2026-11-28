#!/usr/bin/env python3
"""CNY Employer Watch command line.

Usage:
    python pipeline.py fetch   # download DOL's current PDF; archive it if new
    python pipeline.py inbox   # move PDFs dropped in inbox/ into archive/
    python pipeline.py build   # parse every archived edition; write data/, reports/, docs/

`fetch` and `inbox` set the GitHub Actions step outputs `new` ("true" or
"false") and `editions` (space-separated new edition ids).

Any command that finds something a person should look at (a rejected
upload, a PDF that will not parse, an edition that fails the sanity checks)
writes it to `problems.md` and sets the step output `problems=true`; the
workflow turns that file into an issue.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from dataclasses import dataclass
from pathlib import Path

from cew.archive import archive_pdf
from cew.checks import edition_problems
from cew.compare import compare_editions
from cew.fetch import download_current
from cew.history import build_history, write_history_csv
from cew.models import Edition
from cew.parse import NotTheReportError, parse_pdf
from cew.report import ReportContext, render_report
from cew.site import SiteInfo, write_site
from cew.stats import one_line_summary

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
    def reports(self) -> Path:
        """One Markdown report per edition."""
        return self.root / "reports"

    @property
    def rejected(self) -> Path:
        """Uploads that were not the report, kept for a person to look at."""
        return self.inbox / "rejected"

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
    for pdf in sorted(paths.archive.glob("*.pdf")):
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


def write_reports(paths: Paths, site: SiteInfo, editions: list[Edition]) -> tuple[dict[str, str], dict[str, str]]:
    """Compare each edition with the one before it and write its report.

    Args:
        paths: Repository folders.
        site: Site locations, for PDF links.
        editions: Editions, oldest first.

    Returns:
        Report Markdown and one-line summaries, each by edition id.
    """
    paths.reports.mkdir(parents=True, exist_ok=True)
    reports: dict[str, str] = {}
    summaries: dict[str, str] = {}
    previous: Edition | None = None
    for edition in editions:
        comparison = compare_editions(previous, edition)
        ctx = ReportContext(
            current=edition,
            previous=previous,
            comparison=comparison,
            pdf_url=site.pdf_url(edition.edition_id),
            previous_pdf_url=site.pdf_url(previous.edition_id) if previous else None,
        )
        reports[edition.edition_id] = render_report(ctx)
        (paths.reports / f"{edition.edition_id}.md").write_text(reports[edition.edition_id], encoding="utf-8")
        counts = (
            (None, None, None)
            if comparison.baseline
            else (len(comparison.added), len(comparison.removed), len(comparison.changed))
        )
        summaries[edition.edition_id] = one_line_summary(edition, *counts)
        previous = edition
    return reports, summaries


def cmd_build(paths: Paths, site: SiteInfo) -> None:
    """Rebuild all derived files from the archive.

    Args:
        paths: Repository folders.
        site: Site locations.
    """
    editions, problems = parse_archive(paths)
    report_problems(paths, problems)
    if not editions:
        print("No archived editions yet.")
        return
    reports, summaries = write_reports(paths, site, editions)
    write_history_csv(build_history(editions), paths.data / "entries.csv")
    write_site(paths.root, site, editions, reports, summaries)
    shutil.copy(paths.data / "entries.csv", paths.root / "docs" / "data" / "entries.csv")
    print(f"Built {len(editions)} edition(s); latest {editions[-1].edition_id}.")


def main(argv: list[str] | None = None) -> int:
    """Run one pipeline command.

    Args:
        argv: Command-line arguments without the program name.

    Returns:
        A process exit code.
    """
    parser = argparse.ArgumentParser(description="CNY Employer Watch pipeline.")
    parser.add_argument("command", choices=["fetch", "inbox", "build"])
    args = parser.parse_args(argv)
    paths = Paths(Path(__file__).resolve().parent)
    site = SiteInfo(os.environ.get("GITHUB_REPOSITORY", DEFAULT_REPO))
    if args.command == "build":
        cmd_build(paths, site)
        return 0
    new = cmd_fetch(paths) if args.command == "fetch" else cmd_inbox(paths)
    set_github_output(new="true" if new else "false", editions=" ".join(new))
    return 0


if __name__ == "__main__":
    sys.exit(main())
