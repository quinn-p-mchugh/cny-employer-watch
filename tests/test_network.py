"""Tests for code that talks to DOL's site and OpenRouter, with the network replaced by stand-ins."""

import io
import json
import urllib.error
import urllib.request
from email.message import Message

import pytest
from conftest import ROOT

import pipeline
from cew import fetch
from cew.newsletter import openrouter
from cew.newsletter.openrouter import Client, ModelError

REPORT_PDF = (ROOT / "archive" / "2026-11-23.pdf").read_bytes()


class FakeReply(io.BytesIO):
    """What `urlopen` returns: a readable body with headers and a final URL."""

    def __init__(self, body: bytes, url: str = "https://x", content_type: str = ""):
        super().__init__(body)
        self.headers = Message()
        if content_type:
            self.headers["Content-Type"] = content_type
        self._url = url

    def geturl(self) -> str:
        return self._url


def serve(monkeypatch, pages: dict[str, FakeReply]) -> list[urllib.request.Request]:
    """Answer `urlopen` from `pages` by URL, and record each request."""
    sent = []

    def urlopen(request, timeout=None):
        sent.append(request)
        url = request if isinstance(request, str) else request.full_url
        return pages[url]

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return sent


def test_fetch_once_names_the_project_and_follows_redirects(monkeypatch):
    sent = serve(monkeypatch, {"https://dol/p": FakeReply(b"%PDF-1.7", "https://dol/r.pdf", "application/pdf")})
    reply = fetch.fetch_once("https://dol/p")
    assert (reply.body, reply.url, reply.content_type, reply.is_pdf) == (
        b"%PDF-1.7", "https://dol/r.pdf", "application/pdf", True
    )  # fmt: skip
    assert "cny-employer-watch" in sent[0].get_header("User-agent")


def test_download_current_takes_a_pdf_served_directly(monkeypatch):
    serve(monkeypatch, {"https://dol/p": FakeReply(b"%PDF-1.7 report", "https://dol/r.pdf")})
    assert fetch.download_current("https://dol/p").body == b"%PDF-1.7 report"


def test_download_current_follows_the_report_link_on_an_html_page(monkeypatch):
    page = b'<a href="/files/other.pdf">x</a> <a href="/files/expcont_0.pdf">report</a>'
    serve(monkeypatch, {
        "https://dol/p": FakeReply(page, "https://dol/p", "text/html"),
        "https://dol/files/expcont_0.pdf": FakeReply(b"%PDF-1.7 report", "https://dol/files/expcont_0.pdf"),
    })  # fmt: skip
    assert fetch.download_current("https://dol/p").body == b"%PDF-1.7 report"


def test_download_current_refuses_a_page_with_no_pdf_link(monkeypatch):
    serve(monkeypatch, {"https://dol/p": FakeReply(b"<p>Moved</p>", "https://dol/p", "text/html")})
    with pytest.raises(fetch.DownloadError, match="No PDF link"):
        fetch.download_current("https://dol/p")


def test_download_current_refuses_a_link_that_is_not_a_pdf(monkeypatch):
    serve(monkeypatch, {
        "https://dol/p": FakeReply(b'<a href="expcont.pdf">r</a>', "https://dol/p", "text/html"),
        "https://dol/expcont.pdf": FakeReply(b"<html>Access denied</html>", "https://dol/expcont.pdf", "text/html"),
    })  # fmt: skip
    with pytest.raises(fetch.DownloadError, match="did not return a PDF"):
        fetch.download_current("https://dol/p")


def test_cmd_fetch_archives_a_new_edition_once(monkeypatch, tmp_path):
    monkeypatch.setattr(pipeline, "download_current", lambda: fetch.Response(REPORT_PDF, "application/pdf", "u"))
    paths = pipeline.Paths(tmp_path)
    assert pipeline.cmd_fetch(paths) == ["2026-11-23"]
    assert (tmp_path / "archive" / "2026-11-23.pdf").read_bytes() == REPORT_PDF
    assert pipeline.cmd_fetch(paths) == []


def test_post_json_sends_json_with_headers_and_decodes_the_reply(monkeypatch):
    sent = serve(monkeypatch, {"https://or/chat": FakeReply(b'{"ok": true}')})
    assert openrouter._post_json("https://or/chat", {"a": 1}, {"Authorization": "Bearer k"}, 5) == {"ok": True}
    request = sent[0]
    assert json.loads(request.data) == {"a": 1}
    assert request.get_header("Content-type") == "application/json"
    assert request.get_header("Authorization") == "Bearer k"


def test_fetch_models_returns_the_data_list(monkeypatch):
    serve(monkeypatch, {openrouter.MODELS_URL: FakeReply(b'{"data": [{"id": "m:free"}]}')})
    assert openrouter.fetch_models() == [{"id": "m:free"}]


def http_error(body: bytes, code: int = 429) -> urllib.error.HTTPError:
    """An HTTP error whose body is `body`."""
    return urllib.error.HTTPError("https://or/chat", code, "error", Message(), io.BytesIO(body))


def test_error_detail_reads_openrouters_message_or_nothing():
    assert openrouter._error_detail(http_error(b'{"error": {"message": "Rate limit exceeded"}}')) == (
        " (Rate limit exceeded)"
    )
    assert openrouter._error_detail(http_error(b"<html>Bad gateway</html>")) == ""
    assert openrouter._error_detail(http_error(b'{"error": null}')) == ""


def test_client_reports_http_errors_with_openrouters_message(monkeypatch):
    def refuse(*args):
        raise http_error(b'{"error": {"message": "Rate limit exceeded"}}')

    monkeypatch.setattr(openrouter, "_post_json", refuse)
    client = Client(api_key="k", site_url="u", app_name="n")
    with pytest.raises(ModelError, match=r"HTTP 429 \(Rate limit exceeded\)"):
        client.chat("m", "s", "u")
    assert client.log == ["m: HTTP 429 (Rate limit exceeded)"]
