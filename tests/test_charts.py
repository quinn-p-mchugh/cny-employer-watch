"""Tests for the accessible charts (cew/charts.py)."""

import json

import vl_convert as vlc
from conftest import make_edition, make_entry

from cew.charts import CLOSINGS_COLOR, OPENINGS_COLOR, plural, site_markdown, trend_chart, write_charts
from cew.models import Section


def test_charts_are_written_with_words(nov2026, tmp_path):
    charts = write_charts(tmp_path, [nov2026])
    assert [c.name for c in charts] == ["counties", "industries", "pipeline"]
    counties = charts[0]
    assert counties.title == "Onondaga County had the most activity"
    assert counties.lines[0] == "Onondaga: 69 openings, 14 closings."
    assert "Madison: 3 openings, 1 closing." in counties.lines
    assert counties.lines[-1].startswith("County not stated")
    for chart in charts:
        assert all(chart.files[ext].stat().st_size > 0 for ext in ("png", "html", "json"))
        assert chart.files["png"].read_bytes().startswith(b"\x89PNG")


def test_every_bar_has_a_screen_reader_label_and_numbers_are_not_read_twice(nov2026, tmp_path):
    (counties, *_) = write_charts(tmp_path, [nov2026])
    svg = vlc.vegalite_to_svg(json.loads(counties.files["json"].read_text()))
    assert 'aria-label="Onondaga: 69 openings"' in svg
    assert 'aria-label="Madison: 1 closing"' in svg
    assert "text mark" not in svg


def test_colors_and_text_size(nov2026, tmp_path):
    (counties, *_) = write_charts(tmp_path, [nov2026])
    spec = json.loads(counties.files["json"].read_text())
    assert spec["config"]["axis"]["labelFontSize"] >= 14
    assert spec["config"]["background"] == "#ffffff"
    text = json.dumps(spec)
    assert OPENINGS_COLOR in text and CLOSINGS_COLOR in text


def test_trend_needs_three_editions():
    entries = [make_entry("A", "a"), make_entry("B", "b", Section.LAYOFFS)]
    eds = [make_edition(f"2026-1{i}-01", entries) for i in range(3)]
    assert trend_chart(eds[:2]) is None
    _, info = trend_chart(eds)
    assert info.lines[0] == "2026-10-01: 1 opening, 1 closing."


def test_site_markdown_embeds_and_lists_numbers(nov2026, tmp_path):
    charts = write_charts(tmp_path, [nov2026])
    md = site_markdown(charts, "2026-11-23")
    assert '<iframe src="../charts/2026-11-23/counties.html" title="Onondaga County had the most activity"' in md
    assert "- Onondaga: 69 openings, 14 closings." in md


def test_plural():
    got = [plural(1, "opening"), plural(2, "opening"), plural(0, "closing")]
    assert got == ["1 opening", "2 openings", "0 closings"]
