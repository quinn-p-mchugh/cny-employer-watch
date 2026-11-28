"""Regression tests against the November 2026 edition (archive/2026-11-23.pdf).

Expected values were counted by hand from the PDF on 2026-11-28.
Workers affected rose from 528 to 538 when number classification moved to
spaCy, which reads ZERRILLO GARDENS' "operates with 10 staff members".
"""

from cew.models import Section
from cew.stats import edition_stats


def test_header(nov2026):
    assert nov2026.edition_date == "2026-11-23"
    assert nov2026.edition_month == "November 2026"
    assert nov2026.pages == 12
    assert nov2026.warnings == []


def test_section_counts(nov2026):
    stats = edition_stats(nov2026)
    assert stats.count(Section.EXPANSIONS) == 83
    assert stats.count(Section.LAYOFFS) == 21
    assert nov2026.labor_disputes_note == "None to report."


def test_layoff_totals(nov2026):
    stats = edition_stats(nov2026)
    assert stats.layoff_workers_stated == 538
    assert stats.layoff_entries_with_number == 12
    assert stats.warn_notices == 6


def test_entries_split_across_columns_are_joined(nov2026):
    by_key = nov2026.by_key()
    assert "Cortlandville Planning Board" in by_key["BYRNE DAIRY"].text
    assert "Salt City Constructors" in by_key["INTERSTATE 81"].text
    assert "first two fabrication plants" in by_key["MICRON TECHNOLOGY INC"].text


def test_page_numbers_do_not_leak_into_text(nov2026):
    by_key = nov2026.by_key()
    assert by_key["FELIX SCHOELLER NORTH AMERICA"].county == "Oswego"
    assert by_key["SPAGHETTI WAREHOUSE"].county == "Onondaga"
    assert by_key["CAYUGA MILK INGREDIENTS"].text.endswith("shelf life.")


def test_entries_after_page_breaks_are_separate(nov2026):
    keys = set(nov2026.by_key())
    assert {"ANHEUSER BUSCH", "CHARCOAL GRILL & MODERN BUFFET", "VILLAGE BAGEL CO"} <= keys


def test_no_low_confidence_entries(nov2026):
    assert [e.key for e in nov2026.entries if e.low_confidence] == []


def test_unions(nov2026):
    by_key = nov2026.by_key()
    assert by_key["OSWEGO BEVERAGE COMPANY"].union == "Teamsters Local 1149"
    assert by_key["PIEDMONT AIRLINES"].union.startswith("Communications Workers of America")


def test_towns_addresses_and_categories(nov2026):
    by_key = nov2026.by_key()
    zerrillo = by_key["ZERRILLO GARDENS"]
    assert (zerrillo.town, zerrillo.workers_affected, zerrillo.category) == ("East Syracuse", 10, "Agriculture")
    assert by_key["AMERICAN FREIGHT FURNITURE AND MATTRESS"].addresses == ["4124 NYS 31", "2410 Erie Blvd. East"]
    assert by_key["7 BREW"].town == "Oswego"
    assert by_key["7 BREW"].category == "Food and drink"
    assert sum(1 for e in nov2026.entries if e.town) >= 90


def test_jobs_facts(nov2026):
    by_key = nov2026.by_key()
    assert [(f.kind, f.value) for f in by_key["BYRNE DAIRY"].facts_of("jobs_new")] == [("jobs_new", 224)]
    assert by_key["MARQUARDT SWITCHES"].facts_of("jobs_retained")[0].value == 60
    unclassified = [f for e in nov2026.entries for f in e.facts_of("other")]
    assert len(unclassified) <= 3
