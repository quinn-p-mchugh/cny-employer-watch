import os
from pathlib import Path

from conftest import make_edition, make_entry

from cew.compare import compare_editions, same_text
from cew.models import Section
from cew.report import ReportContext, entry_line, render_report, word_diff
from cew.site import SiteInfo

GOLDEN = Path(__file__).parent / "golden" / "2026-11-23.md"
SITE = SiteInfo("quinn-p-mchugh/cny-employer-watch")


def two_editions():
    old = make_edition(
        "2026-11-23",
        [make_entry("A", "A will open in 2027."), make_entry("B", "B opened."), make_entry("C", "C closed.")],
    )
    new = make_edition(
        "2026-12-17",
        [
            make_entry("A", "A will open in March 2027."),
            make_entry("C", "C closed.", Section.LAYOFFS),
            make_entry("D", "D opened."),
        ],
    )
    return old, new


def test_same_text_ignores_whitespace():
    assert same_text("a  b\n", "a b")


def test_compare_baseline():
    _, new = two_editions()
    cmp = compare_editions(None, new)
    assert cmp.baseline and cmp.added == ["A", "C", "D"]


def test_compare_classifies_changes():
    old, new = two_editions()
    cmp = compare_editions(old, new)
    assert (cmp.added, cmp.removed, cmp.changed, cmp.moved) == (["D"], ["B"], ["A"], ["C"])


def test_word_diff():
    assert word_diff("opens in 2026", "opens in 2027") == "opens in ~~2026~~ **2027**"


def test_entry_line():
    entry = make_entry("FEDEX", "x", Section.LAYOFFS, county="Onondaga", workers_affected=22, warn_notice=True)
    assert entry_line(entry) == "**Fedex** in Onondaga County: 22 workers affected, with a WARN notice filed."


def test_report_sections_for_a_comparison():
    old, new = two_editions()
    ctx = ReportContext(new, old, compare_editions(old, new), "new.pdf", "old.pdf")
    report = render_report(ctx)
    for heading in ("Added", "Dropped", "Updated"):
        assert f"## {heading} since the last report" in report
    for heading in ("## Moved to another part",):
        assert heading in report
    assert "A will open in **March** 2027." in report
    assert "—" not in report  # published as-is, so no em dashes


def test_baseline_report_matches_golden_file(nov2026):
    """Any change to the November report must be deliberate.

    To accept an intended change, run with UPDATE_GOLDEN=1 and review the diff.
    """
    ctx = ReportContext(nov2026, None, compare_editions(None, nov2026), SITE.pdf_url(nov2026.edition_id))
    report = render_report(ctx)
    if os.environ.get("UPDATE_GOLDEN"):
        GOLDEN.write_text(report, encoding="utf-8")
    assert report == GOLDEN.read_text(encoding="utf-8")
    assert "—" not in report
