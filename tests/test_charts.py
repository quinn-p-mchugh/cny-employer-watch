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
        assert chart.files["html"].stat().st_size and chart.spec
        assert not chart.files["png"].with_suffix(".json").exists()
        assert chart.lines and chart.alt and chart.audience


def test_sector_scorecard_words(nov_charts):
    sectors = nov_charts["sectors"]
    assert sectors.title == "Manufacturing is adding the most jobs"
    assert sectors.lines[0].startswith("Manufacturing: 19 openings, 3 closings,")
    assert any("Micron Technology Inc." in line and "left out" in line for line in sectors.lines)
    assert sectors.lines[-1] == "Many entries give no jobs figure, so jobs totals undercount."


def test_layoffs_newest_first_and_counts(nov_charts):
    layoffs = nov_charts["layoffs"]
    assert layoffs.title == "295 workers affected in the 12 most recent of 21 layoffs and closings"
    assert layoffs.lines[0] == "Novanta Corporation, March 31, 2027: 49 workers, WARN notice filed."


def test_employers_leave_out_megaprojects_and_old_news(nov_charts):
    lines = nov_charts["employers"].lines
    assert lines[0] == "Adding: TTM Technologies, 400."
    assert not any(line.startswith("Adding: MICRON") or "TRAMMELL" in line for line in lines)


def test_every_mark_has_a_screen_reader_label_and_labels_are_not_read_twice(nov_charts):
    svg = vlc.vegalite_to_svg(nov_charts["sectors"].spec)
    assert 'aria-label="Manufacturing: 19 openings"' in svg
    assert "text mark" not in svg
    svg = vlc.vegalite_to_svg(nov_charts["upcoming"].spec)
    assert 'aria-label="Trader Joe’s: Opening soon, by the end of 2026"' in svg


def test_colors_and_text_size(nov_charts):
    spec = nov_charts["towns"].spec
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
    assert split.note(5000) == "Projects over 5,000 jobs (Big) left out; 1 older item left out"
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
    assert changes.title == "1 new, 1 updated, 1 dropped since the last report"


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
    assert '<th scope="row">TTM Technologies</th>' in page
    assert "<script src" not in page and "<link" not in page  # self-contained
    assert "—" not in page


def test_bars_link_to_the_filtered_table_and_profiles(nov_charts):
    from cew.charts import drill_links

    sectors = drill_links(nov_charts["sectors"].spec)
    assert ("Manufacturing: 19 openings", "../../tables/2026-11-23.html?category=Manufacturing&kind=Opening") in sectors
    assert any("sort=jobs-desc" in url for _, url in sectors)
    assert all(not text.endswith(": 0 openings") for text, _ in sectors)  # empty bars have no link
    towns = dict(drill_links(nov_charts["towns"].spec))
    assert towns["Syracuse: 17 openings"] == "../../tables/2026-11-23.html?town=Syracuse&kind=Opening"


def test_employer_marks_link_to_profiles(nov2026, tmp_path):
    from cew.charts import drill_links

    ctx = ChartContext([nov2026], compare_editions(None, nov2026), profiles={"NOVANTA CORPORATION": "novanta"})
    charts = {c.name: c for c in write_charts(tmp_path, ctx)}
    links = dict(drill_links(charts["layoffs"].spec))
    assert "../../companies/novanta.html" in links.values()
    # Without a profile, an employer links to the table searched for its name.
    assert any("?q=PIEDMONT+AIRLINES" in url for url in links.values())


def test_chart_page_is_self_contained_keyboard_friendly_and_opens_links_in_the_page(nov_charts):
    page = nov_charts["sectors"].files["html"].read_text()
    assert '<script src="../vendor/vega-' in page and "cdn.jsdelivr" not in page
    assert 'loader: {target: "_top"}' in page
    assert "<details><summary>Show the employers behind each bar or point</summary>" in page
    assert '<a href="../../tables/2026-11-23.html?category=Manufacturing&amp;kind=Opening" target="_top">' in page
    assert "<noscript><img" in page


def test_shared_library_is_written_once(nov_charts):
    folder = nov_charts["sectors"].files["html"].parent.parent / "vendor"
    files = list(folder.glob("vega-*.js"))
    assert len(files) == 1 and "vegaEmbed" in files[0].read_text()[-400:]


def test_timelines_have_a_today_line_and_work_out_passed_dates_when_drawn(nov_charts):
    spec = json.dumps(nov_charts["projects"].spec)
    assert "now()" in spec and "'Today, '" in spec
    assert "toDate(datum.date) < now()" in spec
    svg = vlc.vegalite_to_svg(json.loads(spec))
    assert "Today, " in svg


def test_table_reads_filters_from_the_link(nov2026):
    from cew.table import table_page

    page = table_page(nov2026, "../editions/2026-11-23.html", profiles={"TTM TECHNOLOGIES": "ttm-technologies"})
    for name in ("town", "theme", "stage", "category", "county", "kind"):
        assert f'name="{name}"' in page
    assert 'name="status"' not in page  # a first edition has nothing to compare
    assert "new URLSearchParams(location.search)" in page and "history.replaceState" in page
    assert '<th scope="row"><a href="../companies/ttm-technologies.html">TTM Technologies</a></th>' in page
    assert 'data-theme="Owner retirement"' in page
    assert 'href="../editions/2026-11-23.html#charts">Back to the charts' in page


def test_table_is_always_light_to_match_the_report(nov2026):
    from cew.table import table_page

    page = table_page(nov2026, "../editions/2026-11-23.html")
    assert "prefers-color-scheme: dark" not in page and "color-scheme: light" in page


def test_rebuilding_does_not_change_images(nov2026, tmp_path):
    ctx = ChartContext([nov2026], compare_editions(None, nov2026))
    first = {c.name: c.files["png"].read_bytes() for c in write_charts(tmp_path, ctx)}
    second = {c.name: c.files["png"].read_bytes() for c in write_charts(tmp_path, ctx)}
    assert first == second


def test_images_pin_today_to_the_edition_date(nov_charts):
    from cew.charts import fixed_today

    pinned = json.dumps(fixed_today(nov_charts["projects"].spec, "2026-11-23"))
    assert "now()" not in pinned and "datetime(2026, 10, 23)" in pinned
    assert "Today, Nov 23, 2026" in vlc.vegalite_to_svg(json.loads(pinned))
