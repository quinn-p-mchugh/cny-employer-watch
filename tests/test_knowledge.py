"""Tests for company tracking, profiles, the graph, and llms.txt."""

import json

from conftest import make_edition, make_entry

from cew.knowledge import graph, llms_txt, slugify, track_companies, write_knowledge
from cew.models import Section
from cew.site import SiteInfo


def three_editions():
    text = "ACME will open a store at 12 Main Street in Cicero (Onondaga County) in March 2027."
    return [
        make_edition("2026-11-23", [make_entry("ACME", text, county="Onondaga", town="Cicero")]),
        make_edition("2026-12-17", [make_entry("ACME INC", text.replace("March", "April"), county="Onondaga")]),
        make_edition("2027-01-20", [make_entry("BETA", "BETA closed.", Section.LAYOFFS)]),
    ]


def test_tracks_follow_renamed_entries():
    tracks = track_companies(three_editions())
    assert [(t.slug, len(t.appearances), t.first_seen, t.last_seen) for t in tracks] == [
        ("acme", 2, "2026-11-23", "2026-12-17"),
        ("beta", 1, "2027-01-20", "2027-01-20"),
    ]


def test_graph_links_companies_places_and_editions():
    g = graph(track_companies(three_editions()))
    ids = {n["id"] for n in g["nodes"]}
    assert {"company:acme", "county:onondaga", "edition:2026-12-17"} <= ids
    listed = [e for e in g["edges"] if e["source"] == "company:acme" and e["type"] == "listed_in"]
    assert len(listed) == 2


def test_write_knowledge(tmp_path):
    (tmp_path / "docs").mkdir()
    editions = three_editions()
    write_knowledge(tmp_path, SiteInfo("owner/repo"), editions)
    profile = (tmp_path / "docs" / "companies" / "acme.md").read_text()
    assert not (tmp_path / "data" / "companies").exists()  # one copy only
    assert "# Acme Inc" in profile
    assert "It is not in the latest report; it was last listed on December 17, 2026." in profile
    assert "~~March~~ **April**" in profile
    assert json.loads((tmp_path / "data" / "graph.json").read_text())["format"] == "node-link"
    assert "raw.githubusercontent.com/owner/repo/main/data/graph.json" in (tmp_path / "docs" / "llms.txt").read_text()


def test_slugify_and_llms_txt():
    assert slugify("LOCKHEED MARTIN’S") == "lockheed-martin-s"
    assert llms_txt(SiteInfo("o/r"), three_editions()).startswith("# CNY Employer Watch\n\n> ")


def test_real_edition_profiles(nov2026):
    tracks = track_companies([nov2026])
    assert len(tracks) == len(nov2026.entries)
    assert len({t.slug for t in tracks}) == len(tracks)


def test_profiles_are_published_on_the_site(tmp_path):
    from cew.knowledge import profile_slugs

    (tmp_path / "docs").mkdir()
    tracks = write_knowledge(tmp_path, SiteInfo("owner/repo"), three_editions())
    page = (tmp_path / "docs" / "companies" / "acme.md").read_text()
    assert page.startswith('---\ntitle: "Acme Inc"\n---')
    assert "### [The Test 2026 report (November 23, 2026)](../editions/2026-11-23.html#entry-acme)" in page
    assert "https://github.com/owner/repo/blob/main/docs/companies/acme.md" in page
    index = (tmp_path / "docs" / "companies" / "index.md").read_text()
    assert "- [Acme Inc](acme.html) (last listed December 17, 2026)" in index
    assert profile_slugs(tracks)["2026-12-17"] == {"ACME INC": "acme"}


def test_shared_names_get_their_town():
    from cew.knowledge import profile_titles

    editions = [
        make_edition(
            "2026-11-23",
            [
                make_entry("STARBUCKS", "A STARBUCKS opens in Camillus.", town="Camillus", company="STARBUCKS"),
                make_entry("STARBUCKS 2", "A STARBUCKS opens in Manlius.", town="Manlius", company="STARBUCKS"),
                make_entry("SAAB", "SAAB opened in DeWitt.", town="DeWitt"),
            ],
        )
    ]
    titles = sorted(profile_titles(track_companies(editions)).values())
    assert titles == ["Saab", "Starbucks, Camillus", "Starbucks, Manlius"]


def test_profile_shows_latest_entry_then_what_changed():
    from cew.knowledge import company_profile

    editions = three_editions()[:2]
    editions[0].entries[0].expected_when = "March 2027"
    editions[1].entries[0].expected_when = "April 2027"
    (track,) = track_companies(editions)
    page = company_profile(track, "2026-12-17", lambda ed: f"../editions/{ed.edition_id}.html")
    latest = page[page.index("## Latest entry") : page.index("## What changed")]
    assert (
        "*From the state Department of Labor's [report of December 17, 2026]"
        "(../editions/2026-12-17.html#entry-acme-inc), the latest.*"
    ) in latest
    change = page[page.index("## What changed") : page.index("## Key facts")]
    assert (
        "*Compared with the [report of November 23, 2026](../editions/2026-11-23.html#entry-acme), "
        "where Acme Inc had its previous entry.*"
    ) in change
    assert "- **In short:** Expected date moved from ~~March 2027~~ to **April 2027**." in change
    assert "- **Exact wording** (crossed out: removed; bold: added): " in change
    assert "~~March~~ **April**" in change
    gone = company_profile(track, "2027-01-20")  # no longer listed: its last update still shows
    assert "December 17, 2026. Later reports no longer list it.*" in gone
    assert "## What changed" in gone
