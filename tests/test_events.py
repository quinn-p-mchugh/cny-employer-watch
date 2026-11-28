"""Tests for stages and reasons (cew/events.py)."""

import pytest

from cew.events import find_reason, pipeline_stages, reason_theme, stage_label, stage_of
from cew.models import Section

EXP, LAY = Section.EXPANSIONS, Section.LAYOFFS


@pytest.mark.parametrize(
    ("text", "section", "stage"),
    [
        ("A STARBUCKS coffee shop is being proposed at 5357 W. Taft Road.", EXP, "proposed"),
        ("BYRNE DAIRY is planning a $120 million expansion.", EXP, "planned"),
        ("Developers plan to turn a vacant church into a venue.", EXP, "planned"),
        ("UPSTATE MEDICAL UNIVERSITY has broken ground on a new institute.", EXP, "under_construction"),
        ("TRADER JOE'S will open by the end of 2026.", EXP, "opening_soon"),
        ("PLAYA BOWLS opened on June 20, 2026.", EXP, "opened"),
        ("CAYUGA MILK INGREDIENTS completed a $150 million expansion.", EXP, "completed"),
        ("LOTTE GLOBAL has bought the plant for $160 million.", EXP, "acquired"),
        ("COUNTRYMAX is closing its store.", LAY, "closing"),
        ("SPAGHETTI WAREHOUSE closed on December 31, 2025.", LAY, "closed"),
        ("FEDEX filed a WARN notice with the state.", LAY, "laid_off"),
        ("Nothing happens here.", EXP, ""),
    ],
)
def test_stage_of(text, section, stage):
    assert stage_of(text, section) == stage


@pytest.mark.parametrize(
    ("text", "reason", "theme"),
    [
        ("It laid off 32 workers on May 8, 2025, due to recent tariffs.", "due to recent tariffs", "Tariffs and trade"),
        ("It is closing due to the retirement of its owner.", "due to the retirement of its owner", "Owner retirement"),
        (
            "It will lay off 14 employees due to contract loss/termination and economic funding loss.",
            "due to contract loss/termination and economic funding loss",
            "Lost contracts or funding",
        ),
        ("It closed due to rising costs and economic challenges.", "due to rising costs and economic challenges",
         "Costs and the economy"),
        ("FEDEX closed due to the closing of its center at 6313 Running Ridge Road.",
         "due to the closing of its center", ""),
        ("It closed.", "", ""),
    ],
)  # fmt: skip
def test_reasons(text, reason, theme):
    assert find_reason(text) == reason
    assert reason_theme(reason) == theme


def test_pipeline_order_and_labels():
    assert [s.id for s in pipeline_stages()][:4] == ["proposed", "planned", "approved", "under_construction"]
    assert stage_label("opening_soon") == "Opening soon"


def test_november_stages(nov2026):
    by_key = nov2026.by_key()
    assert by_key["HANNAFORD"].stage == "proposed"
    assert by_key["SAAB"].stage == "opened"
    assert by_key["FULTON THERMAL CORP"].reason_theme == "Tariffs and trade"
    assert sum(1 for e in nov2026.entries if e.stage) >= 100
