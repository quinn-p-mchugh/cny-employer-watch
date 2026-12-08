"""Tests for failure handling: retries, rejected uploads, sanity checks, and entry matching."""

import urllib.error

import pytest
from conftest import ROOT, make_edition, make_entry

import pipeline
from cew import fetch
from cew.checks import MIN_ENTRIES, edition_problems
from cew.compare import compare_editions
from cew.extract import find_company
from cew.models import Section


def test_fetch_retries_server_errors_then_succeeds(monkeypatch):
    calls = []

    def flaky(url):
        calls.append(url)
        if len(calls) < 3:
            raise urllib.error.HTTPError(url, 503, "busy", {}, None)
        return fetch.Response(b"%PDF-1.7", "application/pdf", url)

    monkeypatch.setattr(fetch, "fetch_once", flaky)
    monkeypatch.setattr(fetch.time, "sleep", lambda s: None)
    assert fetch.fetch("https://x", delays=(1, 1)).is_pdf
    assert len(calls) == 3


def test_fetch_does_not_retry_client_errors(monkeypatch):
    def missing(url):
        raise urllib.error.HTTPError(url, 404, "gone", {}, None)

    monkeypatch.setattr(fetch, "fetch_once", missing)
    with pytest.raises(urllib.error.HTTPError):
        fetch.fetch("https://x", delays=(1,))


def test_inbox_moves_bad_uploads_aside(tmp_path):
    paths = pipeline.Paths(tmp_path)
    paths.inbox.mkdir()
    (paths.inbox / "menu.pdf").write_bytes(b"%PDF-" + b"0" * 30_000)
    assert pipeline.cmd_inbox(paths) == []
    assert (paths.rejected / "menu.pdf").exists()
    assert "menu.pdf" in paths.problems.read_text()


def test_inbox_archives_the_report(tmp_path):
    paths = pipeline.Paths(tmp_path)
    paths.inbox.mkdir()
    (paths.inbox / "download.pdf").write_bytes((ROOT / "archive" / "2026-11-23.pdf").read_bytes())
    assert pipeline.cmd_inbox(paths) == ["2026-11-23"]
    assert not paths.problems.exists()


def test_sanity_checks(nov2026):
    assert edition_problems(nov2026) == []
    tiny = make_edition("2026-12-01", [make_entry("A", "a")])
    problems = edition_problems(tiny)
    assert any(f"at least {MIN_ENTRIES}" in p for p in problems)
    assert any("Layoffs" in p for p in problems)


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("A CHICK-FIL-A restaurant is proposed", "CHICK-FIL-A"),
        ("It opened. A STARBUCKS will follow.", "STARBUCKS"),
        ("Diners can visit A TASTE OF ITALY on Main Street.", "A TASTE OF ITALY"),
        ("AN OLD FASHIONED BAKERY opened", "AN OLD FASHIONED BAKERY"),
        ("THE PINK TELEGRAM opened", "THE PINK TELEGRAM"),
    ],
)
def test_sentence_initial_article_is_dropped_only_there(text, name):
    assert find_company(text) == name


def test_renamed_entry_counts_as_changed():
    text = "The store at 12 Main Street in Cicero (Onondaga County) will open in March 2027 with 40 workers."
    old = make_edition("1", [make_entry("ACME STORES", text)])
    new = make_edition("2", [make_entry("ACME STORES INC", text.replace("March", "April"))])
    cmp = compare_editions(old, new)
    assert (cmp.added, cmp.removed, cmp.changed, cmp.renamed) == ([], [], ["ACME STORES INC"], ["ACME STORES INC"])
    assert cmp.matches == {"ACME STORES INC": "ACME STORES"}


def test_reordered_duplicates_match_by_text():
    a = "DUNKIN opened at 1 Elm Street in Clay."
    b = "DUNKIN will open at 9 Oak Road in Salina next spring."
    old = make_edition("1", [make_entry("DUNKIN", a), make_entry("DUNKIN #2", b)])
    new = make_edition("2", [make_entry("DUNKIN", b), make_entry("DUNKIN #2", a)])
    cmp = compare_editions(old, new)
    assert cmp.changed == [] and cmp.matches == {"DUNKIN": "DUNKIN #2", "DUNKIN #2": "DUNKIN"}


def test_unrelated_entries_are_not_matched():
    old = make_edition("1", [make_entry("A", "A closed its bakery.", Section.LAYOFFS)])
    new = make_edition("2", [make_entry("B", "B will build a 200-unit apartment complex.")])
    cmp = compare_editions(old, new)
    assert (cmp.added, cmp.removed) == (["B"], ["A"])


def test_build_removes_files_of_editions_no_longer_archived(tmp_path):
    paths = pipeline.Paths(tmp_path)
    tables = paths.root / "docs" / "tables"
    for folder, name in ((paths.data / "editions", "gone.json"), (tables, "gone.html")):
        folder.mkdir(parents=True)
        (folder / name).write_text("x")
    paths.archive.mkdir()
    pipeline.remove_orphans(paths)
    assert not (paths.data / "editions" / "gone.json").exists()
    assert not (tables / "gone.html").exists()
