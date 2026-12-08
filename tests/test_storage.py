"""Tests for archiving, history, fetch parsing, and the site."""

import csv
from datetime import UTC, datetime

import pytest
from conftest import NOV_2026_PDF, make_edition, make_entry

from cew.archive import archive_pdf, archived_pdfs, next_edition_id
from cew.fetch import find_pdf_link
from cew.history import build_history, write_history_csv
from cew.models import Edition
from cew.parse import NotTheReportError, ScannedPdfError, parse_pdf
from cew.site import SiteInfo, feed_xml, index_markdown


def test_archive_pdf_names_by_update_date_and_skips_duplicates(tmp_path):
    data = NOV_2026_PDF.read_bytes()
    assert archive_pdf(data, "test", tmp_path) == "2026-11-23"
    assert archive_pdf(data, "test", tmp_path) is None


def test_archive_pdf_rejects_non_pdfs(tmp_path):
    with pytest.raises(NotTheReportError):
        archive_pdf(b"https://dol.ny.gov/expcont_0.pdf", "link", tmp_path)


def test_next_edition_id(tmp_path):
    (tmp_path / "2026-11-23.pdf").write_bytes(b"x")
    assert next_edition_id("2026-11-23", tmp_path) == "2026-11-23-2"
    assert next_edition_id("2026-12-17", tmp_path) == "2026-12-17"


def test_find_pdf_link_prefers_report_file():
    html = '<a href="/other.pdf">x</a><a href="/files/2026/11/expcont_0.pdf">y</a>'
    assert find_pdf_link(html, "https://dol.ny.gov/page") == "https://dol.ny.gov/files/2026/11/expcont_0.pdf"
    assert find_pdf_link("<p>none</p>", "https://dol.ny.gov/page") is None


def test_history_tracks_first_and_last_seen(tmp_path):
    first = make_edition("2026-11-23", [make_entry("A", "a"), make_entry("B", "b")])
    second = make_edition("2026-12-17", [make_entry("A", "a2")])
    rows = build_history([first, second])
    by_key = {r.key: r for r in rows}
    assert (by_key["A"].first_seen, by_key["A"].last_seen, by_key["A"].editions) == ("2026-11-23", "2026-12-17", 2)
    assert by_key["A"].text == "a2" and by_key["A"].in_latest
    assert not by_key["B"].in_latest
    path = tmp_path / "entries.csv"
    write_history_csv(rows, path)
    assert [r["key"] for r in csv.DictReader(path.open())] == ["A", "B"]


def test_edition_round_trips_through_json(nov2026):
    assert Edition.from_dict(nov2026.to_dict()) == nov2026


def test_site_index_and_feed():
    site = SiteInfo("owner/repo")
    eds = [make_edition("2026-11-23", []), make_edition("2026-12-17", [])]
    index = index_markdown(site, eds)
    assert index.index("updated December 17, 2026]") < index.index("updated November 23, 2026]")
    feed = feed_xml(site, eds, {"2026-12-17": "summary & more"}, datetime(2026, 12, 17, tzinfo=UTC))
    assert "https://owner.github.io/repo/editions/2026-12-17.html" in feed
    assert "summary &amp; more" in feed


def test_same_text_with_different_bytes_is_not_a_new_edition(tmp_path):
    data = NOV_2026_PDF.read_bytes()
    assert archive_pdf(data, "first", tmp_path) == "2026-11-23"
    # Same document, different bytes: an extra comment after the end marker.
    assert archive_pdf(data + b"\n% re-encoded\n", "second", tmp_path) is None
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2026-11-23.pdf", "fingerprints.json"]


def test_reissues_sort_after_the_original(tmp_path):
    for name in ("2026-11-23-2", "2026-12-17", "2026-11-23"):
        (tmp_path / f"{name}.pdf").write_bytes(b"x")
    assert [p.stem for p in archived_pdfs(tmp_path)] == ["2026-11-23", "2026-11-23-2", "2026-12-17"]


def blank_pdf() -> bytes:
    """Build a one-page PDF with no text, like a photocopier scan."""
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R >>",
        b"<< /Length 0 >>\nstream\n\nendstream",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for n, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % n + body + b"\nendobj\n"
    out += b"%" + b"x" * 25_000 + b"\n"  # pad past the minimum size check
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def test_scanned_pdf_is_named_as_such(tmp_path):
    path = tmp_path / "scan.pdf"
    path.write_bytes(blank_pdf())
    with pytest.raises(ScannedPdfError, match="not supported"):
        parse_pdf(path)
    with pytest.raises(ScannedPdfError, match="not supported"):
        archive_pdf(path.read_bytes(), "scan", tmp_path / "archive")
