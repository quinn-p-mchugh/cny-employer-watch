from datetime import date

from conftest import make_entry

from cew.entries import continues_previous, enrich, section_heading, split_entries, unique_key
from cew.models import Section


def test_section_heading():
    assert section_heading("LAYOFFS, CLOSINGS:") is Section.LAYOFFS
    assert section_heading("FEDEX closed.") is None


def test_continues_previous():
    open_entry = make_entry("A", "A opened in Pulaski (Oswego")
    closed_entry = make_entry("A", "A opened.")
    assert continues_previous(open_entry, "County). It employs 5.", Section.EXPANSIONS)
    assert continues_previous(closed_entry, "plans have been submitted.", Section.EXPANSIONS)
    assert not continues_previous(closed_entry, "B opened.", Section.EXPANSIONS)
    assert not continues_previous(open_entry, "B closed.", Section.LAYOFFS)
    assert not continues_previous(None, "B opened.", Section.EXPANSIONS)


def test_unique_key():
    seen: dict[str, int] = {}
    assert [unique_key("A", seen), unique_key("A", seen), unique_key("B", seen)] == ["A", "A #2", "B"]


def test_split_entries():
    paragraphs = [
        "title junk",
        "EXPANSIONS, OPENINGS, RECALLS:",
        "ACME opened in Cicero (Onondaga",
        "County). It employs 5 people.",
        "BETA will open.",
        "LAYOFFS, CLOSINGS:",
        "GAMMA closed.",
        "LABOR DISPUTES/UNION ACTIVITY:",
        "None to report.",
        "This report prepared by:",
        "NEW YORK STATE DEPT. OF LABOR",
    ]
    result = split_entries(paragraphs)
    assert [(e.key, e.section) for e in result.entries] == [
        ("ACME", Section.EXPANSIONS),
        ("BETA", Section.EXPANSIONS),
        ("GAMMA", Section.LAYOFFS),
    ]
    assert result.entries[0].text == "ACME opened in Cicero (Onondaga County). It employs 5 people."
    assert result.labor_disputes_note == "None to report."
    assert result.warnings == []


def test_enrich_layoff_entry():
    entry = make_entry(
        "FEDEX",
        "FEDEX filed a WARN notice. Twenty-two workers are impacted in Clay (Onondaga County).",
        Section.LAYOFFS,
    )
    enrich(entry, date(2026, 11, 23))
    assert (entry.county, entry.workers_affected, entry.warn_notice) == ("Onondaga", 22, True)


def test_adding_a_correction_later_keeps_keys_and_profile_addresses(monkeypatch):
    from cew import extract
    from cew.knowledge import slugify

    paragraphs = ["EXPANSIONS, OPENINGS, RECALLS:", "ACME CO will open a plant in Clay (Onondaga County)."]
    before = split_entries(paragraphs).entries[0]
    monkeypatch.setattr(extract, "name_corrections", lambda: {"ACME CO": "ACME CORPORATION"})
    after = split_entries(paragraphs).entries[0]
    assert (before.company, after.company) == ("ACME CO", "ACME CORPORATION")
    assert before.key == after.key == "ACME CO"
    assert slugify(before.key) == slugify(after.key)
