"""Tests for classifying numbers (cew/facts.py) and industry categories."""

import pytest

from cew.categories import categorize
from cew.dates import promised_date
from cew.facts import extract_facts
from cew.models import Section

EXP, LAY = Section.EXPANSIONS, Section.LAYOFFS


def kinds(text, section=EXP, company=""):
    return [(f.kind, f.value, f.value_max) for f in extract_facts(text, section, company)]


@pytest.mark.parametrize(
    ("text", "section", "expected"),
    [
        ("Forty-nine workers will be impacted between June and July.", LAY, [("jobs_lost", 49, None)]),
        ("The company has laid off 19 employees due to cuts.", LAY, [("jobs_lost", 19, None)]),
        ("It will transfer 180 of its local jobs to Mexico.", LAY, [("jobs_lost", 180, None)]),
        ("The company employed eight people.", LAY, [("jobs_existing", 8, None)]),
        ("At its busiest time, the nursery operates with 10 staff members.", LAY, [("jobs_existing", 10, None)]),
        ("The plant will add 400 new jobs.", EXP, [("jobs_new", 400, None)]),
        ("It will hire 80 to 100 workers.", EXP, [("jobs_new", 80, 100)]),
        ("The store will employ around 35 employees.", EXP, [("jobs_new", 35, None)]),
        ("The shop employs 50 workers.", EXP, [("jobs_existing", 50, None)]),
        ("The deal will retain 145 existing positions.", EXP, [("jobs_retained", 145, None)]),
        ("The firm hired 12 welders.", EXP, [("jobs_new", 12, None)]),
        (
            "It will add about 70 jobs to the plant's 450-person workforce.",
            EXP,
            [("jobs_new", 70, None), ("jobs_existing", 450, None)],
        ),
    ],
)
def test_jobs_figures(text, section, expected):
    assert kinds(text, section) == expected


def test_money_wages_and_quantities():
    text = "A $13 million, 80,000-square-foot plant on 120 acres will pay $17 to $35 an hour."
    assert kinds(text) == [
        ("money", 13_000_000, None),
        ("area_sqft", 80_000, None),
        ("acres", 120, None),
        ("wage", 17, 35),
    ]


def test_qualifier_and_phrase():
    (fact,) = extract_facts("The expansion will add at least 20 new jobs.", EXP)
    assert (fact.qualifier, fact.phrase, fact.verb, fact.unit) == ("at least", "at least 20 new jobs", "add", "job")
    assert fact.sentence == "The expansion will add at least 20 new jobs."


@pytest.mark.parametrize(
    "text",
    [
        "The store is at 5600 Newport Road in Camillus.",
        "It opened on June 22, 2026, at 10 a.m.",
        "The site is near Interstate 81 and Route 31.",
        "Workers are in Teamsters Local 1149.",
        "The company makes 5G equipment.",
        "The building at 7526 and 7546 Morgan Road is empty.",
    ],
)
def test_skipped_numbers(text):
    assert kinds(text) == []


def test_numbers_in_the_company_name_are_skipped():
    assert kinds("7 BREW drive-thru coffee shop employs 50 workers.", company="7 BREW") == [("jobs_existing", 50, None)]


def test_unclassified_numbers_are_kept_as_other():
    assert [f.kind for f in extract_facts("The college recruits in 26 of its departments.", EXP)] == ["other"]


@pytest.mark.parametrize(
    ("text", "category"),
    [
        ("7 BREW drive-thru coffee shop opened.", "Food and drink"),
        ("PIEDMONT AIRLINES will close its base at the airport.", "Logistics and transportation"),
        ("The semiconductor plant will make memory chips.", "Semiconductors and technology"),
        ("Nothing to see here.", "Other"),
    ],
)
def test_categorize(text, category):
    assert categorize(text) == category


def test_promised_date():
    assert promised_date("It opened in 2020. It plans to expand by spring 2027.") == ("2027-06-20", "spring 2027")
    assert promised_date("It opened in 2020.") == ("", "")


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("Forty-nine workers will be impacted.", 49),
        ("One hundred and twenty-five workers will be impacted.", 125),
        ("Two thousand workers will be impacted.", 2000),
        ("A dozen workers will be impacted.", 12),
        ("Three hundred workers will be impacted.", 300),
        ("1,300 workers will be impacted.", 1300),
    ],
)
def test_number_words(text, value):
    assert kinds(text, LAY) == [("jobs_lost", value, None)]


def test_vague_amounts_have_no_value():
    (fact,) = extract_facts("The project will create hundreds of jobs.", EXP)
    assert (fact.kind, fact.value, fact.phrase) == ("jobs_new", None, "hundreds of jobs")


def test_sentence_start_qualifier_is_lowered():
    facts = extract_facts("The lab will add 25 new jobs. Another 10 new jobs will be added later.", EXP, "")
    assert [f.phrase for f in facts if f.kind == "jobs_new"] == ["25 new jobs", "another 10 new jobs"]
