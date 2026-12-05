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
        ("A new TRADER JOE’S grocery store will open", "TRADER JOE’S"),
        ("WENDY'S fast-food restaurant opened", "WENDY'S"),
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
    ("text", "town"),
    [
        ("at 5671 Circle Drive East in Cicero (Onondaga County) on", "Cicero"),
        ("in downtown Syracuse (Onondaga County)", "Syracuse"),
        ("in the Town of Clay (Onondaga County)", "Clay"),
        ("in North Syracuse (Onondaga County) on May 21", "North Syracuse"),
        ("Penn Yan-based (Yates County) company in Geddes (Onondaga County)", "Geddes"),
    ],
)
def test_find_town(text, town):
    assert extract.find_town(text) == town


@pytest.mark.parametrize(
    ("text", "addresses"),
    [
        ("at 240 Route 104 East in Oswego", ["240 Route 104 East"]),
        ("at 300 S. Warren Street in downtown Syracuse", ["300 S. Warren Street"]),
        ("at 4124 NYS 31 in Clay and at 2410 Erie Blvd. East", ["4124 NYS 31", "2410 Erie Blvd. East"]),
        ("at 7526 and 7546 Morgan Road in Clay", ["7526 and 7546 Morgan Road"]),
        ("will hire 40 people in Salina", []),
    ],
)
def test_find_addresses(text, addresses):
    assert extract.find_addresses(text) == addresses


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


def test_corrections_change_only_listed_names():
    assert extract.tidy_name("LOCKHEED MARTIN’S") == "Lockheed Martin"
    assert extract.tidy_name("LOCKHEED MARTIN'S") == "Lockheed Martin"
    assert extract.tidy_name("TRADER JOE’S") == "TRADER JOE’S"
    assert extract.tidy_name("MARTIN'S DELI") == "MARTIN'S DELI"


@pytest.mark.parametrize(
    ("text", "town", "county"),
    [
        ("AMAZON is proposing a warehouse in Onondaga County at 7526 Morgan Road in Clay.", "Clay", "Onondaga"),
        ("The center is at 5427 North Burdick Street in the town of Manlius.", "Manlius", "Onondaga"),
        ("PLANET FITNESS will open in the Camillus Commons plaza (Onondaga County).", "Camillus", "Onondaga"),
        ("The proposal is for Syracuse's Inner Harbor.", "Syracuse", "Onondaga"),
        ("The college held a job fair at Onondaga Community College in Syracuse.", "Syracuse", "Onondaga"),
        ("It transports students in the Fulton City School District (Oswego County).", "", "Oswego"),
    ],
)
def test_town_without_a_county_after_it(text, town, county):
    found_county = extract.find_county(text)
    found_town = extract.find_town(text, found_county)
    assert (found_town, found_county or extract.town_county(found_town)) == (town, county)
