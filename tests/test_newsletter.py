"""Tests for the newsletter: settings, model choice, paragraph checks and the draft."""

from pathlib import Path

import pytest
from conftest import ROOT

from cew.compare import compare_editions
from cew.knowledge import track_companies
from cew.newsletter import openrouter, render
from cew.newsletter.config import ConfigError, load_settings
from cew.newsletter.openrouter import Client, ModelError, choose_free_models
from cew.newsletter.render import NewsletterInput, render_newsletter
from cew.newsletter.writer import numbers_in, problems_with
from cew.site import SiteInfo

SETTINGS = load_settings(ROOT / "newsletter.toml")
BANNED = SETTINGS.banned_phrases


def test_settings_load_every_audience():
    assert [a.id for a in SETTINGS.audiences] == [
        "job_seekers", "recruiters", "real_estate", "construction", "b2b", "workforce",
    ]  # fmt: skip
    for audience in SETTINGS.audiences:
        assert (ROOT / audience.prompt).exists()


def test_bad_settings_are_rejected(tmp_path):
    text = (ROOT / "newsletter.toml").read_text().replace('"place", "jobs_new"', '"place", "nonsense"', 1)
    (tmp_path / "newsletter.toml").write_text(text)
    with pytest.raises(ConfigError, match="nonsense"):
        load_settings(tmp_path / "newsletter.toml")


MODELS = [
    {"id": "a/paid", "pricing": {"prompt": "0.000001", "completion": "0.000002"}, "context_length": 128000},
    {"id": "b/small:free", "pricing": {"prompt": "0", "completion": "0"}, "context_length": 4000},
    {"id": "c/big:free", "pricing": {"prompt": "0", "completion": "0"}, "context_length": 128000, "created": 2},
    {"id": "d/zero", "pricing": {"prompt": "0", "completion": "0"}, "context_length": 32000, "created": 1},
    {"id": "e/pref:free", "pricing": {"prompt": "0", "completion": "0"}, "context_length": 32000},
    {"id": "f/image:free", "context_length": 64000, "architecture": {"output_modalities": ["image"]}},
]


def test_choose_free_models():
    assert choose_free_models(MODELS, ("gone/model:free", "e/pref:free"), 16000) == [
        "e/pref:free",
        "c/big:free",
        "d/zero",
    ]


def test_numbers_must_come_from_the_data():
    data = '{"figures": ["224 new jobs", "$1,300"]}'
    assert problems_with("Byrne Dairy plans 224 new jobs.", data, 80, BANNED) == []
    assert problems_with("Byrne Dairy plans 225 new jobs.", data, 80, BANNED) == ["numbers not in the data: 225"]
    assert numbers_in("1,300") == {"1300"}


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        ("A big plan — really.", "banned phrases"),
        ("**Bold** claims.", "Markdown"),
        ("word " * 200, "words"),
    ],
)
def test_paragraph_rules(text, problem):
    assert any(problem in p for p in problems_with(text, "", 80, BANNED))


class FakeClient(Client):
    """Answers from a script instead of the network."""

    def __init__(self, replies):
        super().__init__(api_key="k", site_url="u", app_name="n", max_requests=50)
        self.replies = list(replies)

    def chat(self, model, system, user):
        self.requests_made += 1
        reply = self.replies.pop(0) if self.replies else "Plain words."
        if isinstance(reply, Exception):
            raise reply
        return reply


def newsletter_input(nov2026):
    site = SiteInfo("owner/repo")
    tracks = {t.latest.key: t for t in track_companies([nov2026])}
    return NewsletterInput(nov2026, None, compare_editions(None, nov2026), tracks, site, "report", "pdf")


def test_draft_without_a_key_has_lists_and_no_ai(nov2026, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    text, notes = render_newsletter(newsletter_input(nov2026), SETTINGS)
    assert "## For job seekers" in text and "**MICRON TECHNOLOGY INC.** (Clay, Onondaga)" in text
    assert "—" not in text
    assert "AI model" not in text
    assert any("OPENROUTER_API_KEY" in n for n in notes)


def test_draft_lists_each_company_once(nov2026, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    text, _ = render_newsletter(newsletter_input(nov2026), SETTINGS)
    assert text.count("**MICRON TECHNOLOGY INC.**") == 1


def test_draft_uses_good_paragraphs_and_skips_failing_models(nov2026, monkeypatch):
    replies = [ModelError("x: HTTP 429"), "Openings outnumber closings this month.", "It adds 999 jobs."]
    fake = FakeClient(replies)

    def writer_with_fake(settings, site):
        writer = render.Writer(settings, fake, ["one:free", "two:free", "three:free"])
        return writer

    monkeypatch.setattr(render, "make_writer", writer_with_fake)
    text, notes = render_newsletter(newsletter_input(nov2026), SETTINGS)
    assert "Openings outnumber closings this month." in text
    assert "999" not in text
    assert any("HTTP 429" in n for n in notes)
    assert any("numbers not in the data: 999" in n for n in notes)
    assert "drafted by an AI model (three:free, two:free)" in text


def test_client_reads_openai_style_replies(monkeypatch):
    client = Client(api_key="k", site_url="u", app_name="n", max_requests=1)
    monkeypatch.setattr(openrouter, "_post_json", lambda *a: {"choices": [{"message": {"content": " Hi. "}}]})
    assert client.chat("m", "s", "u") == "Hi."
    with pytest.raises(openrouter.BudgetExhaustedError):
        client.chat("m", "s", "u")


def test_client_reports_api_errors(monkeypatch):
    client = Client(api_key="k", site_url="u", app_name="n")
    monkeypatch.setattr(openrouter, "_post_json", lambda *a: {"error": {"message": "Rate limit exceeded"}})
    with pytest.raises(ModelError, match="Rate limit"):
        client.chat("m", "s", "u")


def test_prompt_files_exist():
    for name in ("system.md", "intro.md", "audience.md"):
        assert (Path(ROOT) / "prompts" / name).read_text().strip()
