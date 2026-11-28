import pytest

from cew import extract


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("On August 18, 2026, defense and aerospace contractor SAAB opened", "SAAB"),
        ("M. LEMP JEWELERS jewelry store", "M. LEMP JEWELERS"),
        ("7 BREW drive-thru coffee shop", "7 BREW"),
        ("SRC, INC. has been awarded", "SRC, INC."),
        ("that the U.S. Navy has awarded LOCKHEED MARTIN’S plant", "LOCKHEED MARTIN’S"),
        ("Liverpool Lodging Ventures LLC plans a FAIRFIELD INN & SUITES hotel", "FAIRFIELD INN & SUITES"),
        ("According to a WARN notice filed with the state, FEDEX will", "FEDEX"),
        ("no capitals here", ""),
    ],
)
def test_find_company(text, name):
    assert extract.find_company(text) == name


@pytest.mark.parametrize(
    ("name", "key"),
    [("TRADER JOE’S", "TRADER JOE"), ("SRC, INC.", "SRC INC"), ("CHICK-FIL-A", "CHICK FIL A")],
)
def test_company_key(name, key):
    assert extract.company_key(name) == key


@pytest.mark.parametrize(
    ("text", "county"),
    [
        ("in Cicero (Onondaga County) on", "Onondaga"),
        ("in DeWitt (Onondaga Cunty). They", "Onondaga"),
        ("at the Fenner Wind Farm in Madison County.", "Madison"),
        ("Penn Yan-based (Yates County) company in Geddes (Onondaga County)", "Onondaga"),
        ("in Syracuse.", ""),
    ],
)
def test_find_county(text, county):
    assert extract.find_county(text) == county


@pytest.mark.parametrize(
    ("token", "number"),
    [("45", 45), ("1,300", 1300), ("eight", 8), ("forty-nine", 49), ("Twenty-two", 22), ("many", None)],
)
def test_word_to_int(token, number):
    assert extract.word_to_int(token) == number


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("Forty-nine workers will be impacted between", 49),
        ("A total of 59 workers will be impacted at the site.", 59),
        ("will transfer 180 of its local jobs", 180),
        ("The company employed eight people.", 8),
        ("has laid off 19 employees due to cuts", 19),
        ("will lay off 14 employees on June 30", 14),
        ("is closing its store", None),
    ],
)
def test_find_workers_affected(text, number):
    assert extract.find_workers_affected(text) == number


def test_find_job_mentions():
    text = "will add 400 new jobs and employs over 500 local workers"
    assert extract.find_job_mentions(text) == ["400 new jobs", "over 500 local workers"]


def test_find_money_and_wages():
    text = "a $13 million investment; pay starts at $17 to $35 an hour"
    assert extract.find_money_mentions(text)[0] == "$13 million"
    assert extract.find_wage_mentions(text) == ["$17 to $35 an hour"]


@pytest.mark.parametrize(
    ("text", "union"),
    [
        ("Workers are part of the Teamsters Local 1149 union.", "Teamsters Local 1149"),
        ("represented by the Communications Workers of America (CWA) union", "Communications Workers of America (CWA)"),
        ("No union here.", ""),
    ],
)
def test_find_union(text, union):
    assert extract.find_union(text) == union


def test_has_warn_notice():
    assert extract.has_warn_notice("filed a WARN notice with the state")
    assert not extract.has_warn_notice("a warning")
