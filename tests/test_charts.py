"""Tests for the accessible charts (cew/charts.py) and the employer table (cew/table.py)."""

import json

import pytest
import vl_convert as vlc
from conftest import make_edition, make_entry

from cew.charts import (
    CHARTS,
    CLOSINGS_COLOR,
    OPENINGS_COLOR,
    ChartContext,
    filter_jobs,
    is_recent,
    plural,
    site_markdown,
    write_charts,
)
from cew.compare import compare_editions
from cew.models import Fact, Section
from cew.table import table_page


@pytest.fixture(scope="module")
def nov_charts(nov2026, tmp_path_factory):
    folder = tmp_path_factory.mktemp("charts")
    ctx = ChartContext([nov2026], compare_editions(None, nov2026))
    return {c.name: c for c in write_charts(folder, ctx)}


def test_every_chart_with_data_is_written(nov_charts):
    # "changes" needs a previous edition and "trend" needs three.
    assert set(nov_charts) == set(CHARTS) - {"changes", "trend"}
    for chart in nov_charts.values():
        assert chart.files["png"].read_bytes().startswith(b"\x89PNG")
        assert chart.files["html"].stat().st_size and chart.files["json"].stat().st_size
        assert chart.lines and chart.alt and chart.audience


def test_sector_scorecard_words(nov_charts):
    sectors = nov_charts["sectors"]
    assert sectors.title == "Manufacturing: the most jobs added, as stated"
    assert sectors.lines[0].startswith("Manufacturing: 19 openings, 3 closings,")
    assert any("MICRON TECHNOLOGY INC." in line and "left out" in line for line in sectors.lines)
    assert sectors.lines[-1] == "Many entries give no jobs figure, so jobs totals undercount."


def test_layoffs_newest_first_and_counts(nov_charts):
    layoffs = nov_charts["layoffs"]
    assert layoffs.title == "295 workers affected, as stated, in the 12 most recent of 21"
    assert layoffs.lines[0] == "NOVANTA CORPORATION: March 31, 2027 · 49 workers · WARN."


def test_employers_leave_out_megaprojects_and_old_news(nov_charts):
    lines = nov_charts["employers"].lines
    assert lines[0] == "Adding: TTM TECHNOLOGIES, 400."
    assert not any(line.startswith("Adding: MICRON") or "TRAMMELL" in line for line in lines)


def test_every_mark_has_a_screen_reader_label_and_labels_are_not_read_twice(nov_charts):
    svg = vlc.vegalite_to_svg(json.loads(nov_charts["sectors"].files["json"].read_text()))
    assert 'aria-label="Manufacturing: 19 openings"' in svg
    assert "text mark" not in svg
    svg = vlc.vegalite_to_svg(json.loads(nov_charts["upcoming"].files["json"].read_text()))
    assert 'aria-label="TRADER JOE’S: Opening soon, by the end of 2026"' in svg


def test_colors_and_text_size(nov_charts):
    spec = json.loads(nov_charts["towns"].files["json"].read_text())
    assert spec["config"]["axis"]["labelFontSize"] >= 14
    assert spec["config"]["background"] == "#ffffff"
    assert OPENINGS_COLOR in json.dumps(spec) and CLOSINGS_COLOR in json.dumps(spec)


def jobs_entry(key, n, text="It will add jobs in 2026.", section=Section.EXPANSIONS):
    kind = "jobs_new" if section is Section.EXPANSIONS else "jobs_lost"
    return make_entry(key, text, section, facts=[Fact(kind, n, phrase=f"{n} jobs")])


def test_jobs_filter():
    edition = make_edition("2026-11-23", [
        jobs_entry("BIG", 9000), jobs_entry("OLD", 1500, "It hired 1,500 by 2022."), jobs_entry("OK", 40),
    ])  # fmt: skip
    ctx = ChartContext([edition], compare_editions(None, edition))
    split = filter_jobs(ctx, edition.entries)
    assert [e.key for e in split.counted] == ["OK"]
    assert split.note(5000) == "Projects over 5,000 jobs (BIG) left out; 1 older item left out"
    assert is_recent(edition.entries[2], 2026, 1) and not is_recent(edition.entries[1], 2026, 1)


def test_changes_and_trend_appear_with_more_editions(tmp_path):
    eds = [
        make_edition("2026-09-01", [jobs_entry("A", 10), jobs_entry("B", 5, section=Section.LAYOFFS)]),
        make_edition("2026-10-01", [jobs_entry("A", 10), jobs_entry("C", 7, "C closed its bakery in 2026.")]),
        make_edition(
            "2026-11-01",
            [
                jobs_entry("A", 12, "It will add 12 jobs in 2026."),
                jobs_entry("D", 3, "D plans a warehouse with loading docks near Route 31 in 2027."),
            ],
        ),
    ]
    ctx = ChartContext(eds, compare_editions(eds[1], eds[2]))
    names = [c.name for c in write_charts(tmp_path, ctx)]
    assert "changes" in names and "trend" in names
    changes = CHARTS["changes"](ctx)[1]
    assert changes.title == "1 new, 1 updated, 1 dropped since the last edition"


def test_stale_chart_files_are_removed(tmp_path):
    (tmp_path / "changes.png").write_bytes(b"old")
    edition = make_edition("2026-11-01", [jobs_entry("A", 10)])
    write_charts(tmp_path, ChartContext([edition], compare_editions(None, edition)))
    assert not (tmp_path / "changes.png").exists()


def test_site_markdown(nov_charts):
    md = site_markdown(list(nov_charts.values()), "2026-11-23")
    assert '<iframe src="../charts/2026-11-23/sectors.html"' in md
    assert "- Manufacturing: 19 openings, 3 closings," in md


def test_plural():
    got = [plural(1, "opening"), plural(2, "opening"), plural(0, "closing")]
    assert got == ["1 opening", "2 openings", "0 closings"]


def test_table_page(nov2026):
    page = table_page(nov2026, "../editions/2026-11-23.html")
    assert page.count("<tr data-kind=") == 104
    assert '<label>Industry<select name="category">' in page
    assert 'role="status" aria-live="polite"' in page
    assert '<th scope="row">TTM TECHNOLOGIES</th>' in page
    assert "<script src" not in page and "<link" not in page  # self-contained
    assert "—" not in page
