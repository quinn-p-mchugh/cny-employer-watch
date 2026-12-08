import os
from pathlib import Path

from conftest import make_edition, make_entry

from cew.changes import word_diff
from cew.compare import compare_editions, same_text
from cew.knowledge import track_companies
from cew.models import Section
from cew.newsletter.config import load_settings
from cew.newsletter.render import NewsletterInput, render_newsletter, render_report
from cew.site import SiteInfo

GOLDEN = Path(__file__).parent / "golden" / "2026-11-23.md"
SITE = SiteInfo("quinn-p-mchugh/cny-employer-watch")
SETTINGS = load_settings(Path(__file__).parent.parent / "newsletter.toml")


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
    assert (cmp.updated, cmp.reworded) == (["C"], ["A"])  # C moved section (a fact); A only reworded


def test_word_diff():
    assert word_diff("opens in 2026", "opens in 2027") == "opens in ~~2026~~ **2027**"
    long = " ".join(["word"] * 30)
    assert "…" in word_diff(long + " a", long + " b") and "…" not in word_diff(long + " a", long + " b", shorten=False)


def report_input(new, old=None):
    tracks = {t.latest.key: t for t in track_companies([e for e in (old, new) if e])}
    return NewsletterInput(new, old, compare_editions(old, new), tracks, SITE, "report", "pdf")


def test_report_is_the_newsletter_with_every_entry(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    old, new = two_editions()
    inp = report_input(new, old)
    report = render_report(inp, SETTINGS)
    newsletter, _ = render_newsletter(inp, SETTINGS)
    counts = "Since the state's report of November 23, 2026, 1 business is **🆕 New**, 1 is **🔄 Updated**"
    assert counts in report and counts in newsletter  # one count, from one function
    assert report.startswith("# The Test 2026 report, updated December 17, 2026\n\n[Previous report:")
    for key in ("A", "C", "D"):
        assert report.count(f'<span id="entry-{key.lower()}"></span>') == 1  # every entry, once
    assert "A will open in **March** 2027." in report  # whole paragraph, changed words marked
    assert "And " not in report.split("\n---\n")[0]  # no limits
    assert "—" not in report  # published as-is, so no em dashes


def test_baseline_report_matches_golden_file(nov2026, monkeypatch):
    """Any change to the November report must be deliberate.

    To accept an intended change, run with UPDATE_GOLDEN=1 and review the diff.
    """
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    report = render_report(report_input(nov2026), SETTINGS)
    if os.environ.get("UPDATE_GOLDEN"):
        GOLDEN.write_text(report, encoding="utf-8")
    assert report == GOLDEN.read_text(encoding="utf-8")
    assert "—" not in report


def test_entries_in_different_towns_are_different_sites():
    old = make_edition("2026-11-23", [make_entry("CHICK-FIL-A", "CHICK-FIL-A approved in DeWitt.", town="DeWitt")])
    new = make_edition(
        "2026-12-17", [make_entry("CHICK-FIL-A", "CHICK-FIL-A proposed in Fairmount.", town="Fairmount")]
    )
    cmp = compare_editions(old, new)
    assert (cmp.added, cmp.removed, cmp.updated) == (["CHICK-FIL-A"], ["CHICK-FIL-A"], [])
