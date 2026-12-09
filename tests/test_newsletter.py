"""Tests for the newsletter: settings, model choice, paragraph checks, and the draft."""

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
from cew.prose import entry_anchor
from cew.site import SiteInfo

SETTINGS = load_settings(ROOT / "newsletter.toml")
BANNED = SETTINGS.banned_phrases


def test_settings_load_every_audience():
    assert [a.id for a in SETTINGS.audiences] == ["hiring", "cutting", "building"]
    assert all(a.useful_for for a in SETTINGS.audiences)
    for audience in SETTINGS.audiences:
        assert (ROOT / audience.prompt).exists()


def test_bad_settings_are_rejected(tmp_path):
    text = (ROOT / "newsletter.toml").read_text().replace('"jobs_new", "role"', '"jobs_new", "nonsense"', 1)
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
    data = '{"company": "BYRNE DAIRY", "figures": ["224 new jobs", "$1,300"]}'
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


def test_draft_without_a_key_reads_well_on_its_own(nov2026, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    text, notes = render_newsletter(newsletter_input(nov2026), SETTINGS)
    assert "From the state's report updated November 23, 2026." in text
    assert "**How this works.**" in text and "**🔄 Updated** means a fact changed" in text
    assert "## In 60 seconds\n\n- **Hiring:** **Micron Technology Inc. (Clay)**: 9,000 direct jobs" in text
    assert "- **Project:** **Anheuser-Busch (Baldwinsville)**: $13 million.\n\n  > Anheuser-Busch has" in text
    assert "(🆕 New)" not in text  # a first report has nothing to compare
    assert (
        "- **Carvana (Cicero)**: $17 to $35 an hour; 200 full-time jobs.\n\n  > Online used-car retailer Carvana"
        in text
    )
    body = text.split("\n---\n")[0]
    assert "MICRON TECHNOLOGY" not in body and "updated 2026-11-23" not in body  # no shouting names or ISO dates
    assert "—" not in text and " · " not in text.split("---")[0]
    assert "AI model" not in text
    assert any("OPENROUTER_API_KEY" in n for n in notes)
    assert any("[survey] url" in n for n in notes)


def test_draft_lists_each_company_once(nov2026, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    text, _ = render_newsletter(newsletter_input(nov2026), SETTINGS)
    lists = text[text.index("## Hiring now") : text.index("## Coming up")]
    assert lists.count("**Micron Technology Inc. (Clay)**") == 1  # fits hiring and projects; listed once


def test_draft_sections_follow_layout_order(nov2026, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    text, _ = render_newsletter(newsletter_input(nov2026), SETTINGS)
    headings = ["## In 60 seconds", "## Hiring now", "## Layoffs", "## Projects and construction", "## Coming up"]
    assert [text.index(h) for h in headings] == sorted(text.index(h) for h in headings)
    assert "## What changed" not in text  # a first report has nothing to compare
    assert "Promised dates that have passed" not in text  # max_overdue = 0


def test_invented_names_are_rejected():
    data = '{"company": "BYRNE DAIRY", "place": "Cortlandville, Cortland"}'
    allowed = SETTINGS.allowed_names
    assert problems_with("The plant in Cortlandville will grow. Byrne Dairy says so.", data, 80, BANNED, allowed) == []
    problems = problems_with("Byrne Dairy joins Acme Foods in Syracuse.", data, 80, BANNED, allowed)
    assert problems == ["names not in the data: Acme, Foods"]


def test_draft_uses_good_paragraphs_and_skips_failing_models(nov2026, monkeypatch):
    from dataclasses import replace

    settings = replace(SETTINGS, audiences=tuple(replace(a, words=70) for a in SETTINGS.audiences))
    replies = [ModelError("x: HTTP 429"), "Openings outnumber closings this month.", "It adds 999 jobs."]
    fake = FakeClient(replies)

    def writer_with_fake(settings, site):
        writer = render.Writer(settings, fake, ["one:free", "two:free", "three:free"])
        return writer

    monkeypatch.setattr(render, "make_writer", writer_with_fake)
    text, notes = render_newsletter(newsletter_input(nov2026), settings)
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
    for name in ("system.md", "audience.md"):
        assert (Path(ROOT) / "prompts" / name).read_text().strip()


def test_model_choice_skips_routers_and_non_text_models_and_puts_reasoning_last():
    free = {"prompt": "0", "completion": "0"}
    models = [
        {"id": "openrouter/free", "pricing": free, "context_length": 200000},
        {"id": "google/lyria-3-pro-preview", "pricing": free, "context_length": 64000,
         "architecture": {"input_modalities": ["text"], "output_modalities": ["text", "audio"]}},
        {"id": "x/thinker:free", "pricing": free, "context_length": 64000, "created": 9,
         "supported_parameters": ["reasoning", "max_tokens"]},
        {"id": "y/plain:free", "pricing": free, "context_length": 32000, "created": 1,
         "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]}},
    ]  # fmt: skip
    assert choose_free_models(models, (), 16000) == ["y/plain:free", "x/thinker:free"]
    assert openrouter.reasoning_ids(models) == {"x/thinker:free"}


def test_reasoning_models_get_reasoning_settings(monkeypatch):
    sent = []

    def fake_post(url, body, headers, timeout):
        sent.append(body)
        return {"choices": [{"message": {"content": "Hi."}}]}

    monkeypatch.setattr(openrouter, "_post_json", fake_post)
    client = Client(api_key="k", site_url="u", app_name="n", reasoning_models={"think:free"})
    client.chat("think:free", "s", "u")
    client.chat("plain:free", "s", "u")
    assert sent[0]["reasoning"] == openrouter.REASONING_SETTINGS
    assert "reasoning" not in sent[1]


def test_empty_reply_says_why(monkeypatch):
    reply = {"choices": [{"message": {"content": None}, "finish_reason": "length"}]}
    monkeypatch.setattr(openrouter, "_post_json", lambda *a: reply)
    with pytest.raises(ModelError, match="finish_reason=length .ran out of tokens"):
        Client(api_key="k", site_url="u", app_name="n").chat("m", "s", "u")


def test_calendar_in_draft_and_the_rest_in_the_gallery(nov2026, tmp_path, monkeypatch):
    from dataclasses import replace

    from cew.charts import ChartContext, write_charts
    from cew.newsletter.digest import find_updates
    from cew.newsletter.render import chart_gallery
    from cew.newsletter.timeline import calendar

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    inp = newsletter_input(nov2026)
    cal = calendar(inp, SETTINGS, find_updates(inp, True))
    assert cal[2] is not None  # the image has its own, windowed chart
    folder = tmp_path / "docs" / "charts" / "2026-11-23"
    charts = write_charts(folder, ChartContext([nov2026], compare_editions(None, nov2026)), [cal])
    inp = replace(inp, charts=charts)
    text, _ = render_newsletter(inp, SETTINGS)
    assert "## What happens when: job fairs, hiring, layoffs, and projects" in text
    assert "docs/charts/2026-11-23/calendar.png" in text and "layoffs.png" not in text
    assert "The same items are listed in the sections below.](" in text  # short alt text
    assert text.index("## In 60 seconds") < text.index("## What happens when") < text.index("## Hiring now")
    gallery = chart_gallery(inp, SETTINGS)
    assert "Name: `layoffs`" in gallery and "`calendar`" not in gallery
    assert gallery.count("Alt text: ") == len(charts) - 1


def test_calendar_holds_every_dated_entry_and_the_image_its_window(nov2026):
    from cew.newsletter.digest import find_updates
    from cew.newsletter.timeline import image_rows, later_notes, site_rows, window

    inp = newsletter_input(nov2026)
    rows = site_rows(inp, SETTINGS, find_updates(inp, True))
    first, last = window(inp, SETTINGS)
    assert (first, last) == ("2026-08-25", "2027-11-23")  # calendar_days_back 90, calendar_days_ahead 365
    keys = {r["description"] for r in rows}
    assert len(keys) == len(rows) and len({r["label"] for r in rows}) == len(rows)  # each business once
    lanes = {r["lane"] for r in rows}
    assert {"Openings and expansions", "Earlier layoffs and closings"} <= lanes  # entries no section shows
    seven = next(r for r in rows if r["label"] == "7 Brew")
    assert (seven["lane"], seven["when"]) == ("Openings and expansions", "Opened: September 14, 2026 · Oswego")
    assert min(r["start"] for r in rows) < first  # the website keeps dates outside the window
    assert min(r["end"] for r in rows) >= "2025"  # but not old news: recent_years = 1
    shown = image_rows(rows, first, last)
    assert shown and all(first <= r["start"] <= r["end"] <= last for r in shown)
    aquarium = next(r for r in shown if r["label"] == "Aquarium")
    assert (aquarium["start"], aquarium["end"], aquarium["exact"]) == ("2026-09-22", "2026-12-20", False)
    joes = next(r for r in shown if r["label"] == "Trader Joe’s")  # "by the end of 2026": a deadline, not a day
    assert (joes["start"], joes["end"], joes["exact"]) == ("2026-11-23", "2026-12-31", False)
    assert next(r for r in shown if r["label"] == "FedEx")["exact"]
    later = {**rows[0], "start": "2028-03-20", "end": "2028-06-20", "date": "Spring 2028", "what": "Planned",
             "lane": "Other projects", "place": "Clay", "status": ""}  # fmt: skip
    assert later_notes([*rows, later], last)[-2].startswith("- **Spring 2028:** ")
    assert later_notes([*rows, later], last)[-2].endswith(" (Clay), planned (other projects).")
    assert later_notes(rows, "2099-01-01") == []


def test_hiring_now_comes_before_jobs_announced_and_skips_old_news(nov2026, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    text, _ = render_newsletter(newsletter_input(nov2026), SETTINGS)
    seekers = text[text.index("## Hiring now") : text.index("## Layoffs")]
    now = seekers[: seekers.index("### Jobs announced, hiring later")]
    assert "**Trader Joe’s (Camillus)**: $18 to $21 an hour, plus an additional $10 an hour." in now
    assert "**Micron Technology Inc. (Clay)**" in now  # its October 2026 job fair is recent
    assert "**Carvana**" not in now and "Interstate 81" not in now  # no hiring yet; a 2024 job fair
    assert "330 temporary construction jobs" in seekers
    assert "Trammell Crow" not in seekers


def test_building_section_skips_contracts_and_sales(nov2026, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    text, _ = render_newsletter(newsletter_input(nov2026), SETTINGS)
    building = text[text.index("## Projects and construction") : text.index("## Coming up")]
    assert "Lotte" not in building and "SRC" not in building
    assert "### Approved or under construction" in building
    assert "Next step: Cor will apply for site approval of the hotel later in 2025." in building


def test_readable_names_and_dates():
    from cew.prose import display_name, long_date

    names = ("TRADER JOE’S", "SRC, INC.", "NEW YORK BUS SALES", "THE CASTLE", "JMA WIRELESS")
    expected = ["Trader Joe’s", "SRC, Inc.", "New York Bus Sales", "The Castle", "JMA Wireless"]
    assert [display_name(n) for n in names] == expected
    assert long_date("2026-11-23") == "November 23, 2026"


def test_figures_read_right(nov2026, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    text, _ = render_newsletter(newsletter_input(nov2026), SETTINGS)
    building = text[text.index("## Projects and construction") : text.index("## Coming up")]
    assert "**Fairfield Inn & Suites (Clay)**: $24.1 million." in building  # the project, not its tax break
    coming = text[text.index("## Coming up") : text.index("\n---\n")]
    assert "Spring 2027: **Gradiant Corp. (Syracuse)**, opened." in coming  # due within six months of its start
    assert "- And " in coming and "more in [the full report](report)." in coming


def test_line_keeps_possessive_in_the_reports_sentence():
    from cew.models import Entry, Section
    from cew.newsletter.digest import line
    from cew.newsletter.select import Item

    entry = Entry(
        "LOCKHEED MARTIN", "LOCKHEED MARTIN", Section.EXPANSIONS,
        "The Navy awarded LOCKHEED MARTIN'S plant in Salina a contract.", town="Salina",
        name_as_printed="LOCKHEED MARTIN'S",
    )  # fmt: skip
    assert line(Item(entry, "new"), (), "2026-11-23") == (
        "- **Lockheed Martin (Salina)**, 🆕 New\n\n  > The Navy awarded Lockheed Martin's plant in Salina a contract."
    )


def test_pay_premium_is_added_not_offered_instead():
    from conftest import make_entry

    from cew.facts import extract_facts
    from cew.prose import pay_phrase

    text = "Crew members will start at $18 to $21 an hour with an additional $10 an hour for working on Sundays."
    entry = make_entry("TJ", text)
    entry.facts = extract_facts(text, entry.section, "")
    assert pay_phrase(entry) == "pay of $18 to $21 an hour, plus an additional $10 an hour"


def test_layoffs_split_into_upcoming_and_recent_past(nov2026, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    text, _ = render_newsletter(newsletter_input(nov2026), SETTINGS)
    layoffs = text[text.index("## Layoffs") : text.index("## Projects and construction")]
    upcoming = layoffs[layoffs.index("### Upcoming") : layoffs.index("### Past")]
    assert "**Novanta Corporation (North Syracuse)**" in upcoming
    past = layoffs[layoffs.index("### Past (last 90 days; earlier layoffs not included)") :]
    assert "**Piedmont Airlines (Syracuse)**" in past
    assert "**FedEx (North Syracuse)**" in past  # its layoffs ran to August 28, within 90 days
    assert "Fulton Thermal" not in layoffs  # May 2025
    assert "Maurer Funeral Home" not in layoffs  # August 24, 91 days before the report


def test_undated_event_sentence_joins_the_one_before():
    from conftest import make_entry

    from cew.newsletter.sections import find_events

    entry = make_entry("X", "X held a job fair on June 5, 2026. The job fair was held at the CNY Works Career Center.")
    (event,) = find_events([entry], ("job fair",))
    assert event.iso == "2026-06-05" and event.text.endswith("CNY Works Career Center.")


def test_what_changed_names_the_change_and_skips_wording_only():
    from conftest import make_entry

    from cew.models import Edition
    from cew.newsletter.config import full_report_settings
    from cew.newsletter.digest import changes_section, find_updates

    def edition(day, entries):
        return Edition(day, day, "x", 1, entries)

    old = edition("2024-12-19", [
        make_entry("PICKLE", "PICKLE will open in November 2024.", stage="opening_soon", expected_when="November 2024"),
        make_entry("CAFE", "CAFE opened two more locations.", stage="opened"),
        make_entry("BAGHDAD", "BAGHDAD will open January 30, 2024.", stage="opening_soon",
                   expected_when="January 30, 2024"),
        make_entry("NEXGEN", "NEXGEN closed its plant.", stage="closed"),
    ])  # fmt: skip
    new = edition("2025-01-22", [
        make_entry("PICKLE", "PICKLE will open on January 9, 2025.", stage="opening_soon",
                   expected_when="January 9, 2025"),
        make_entry("CAFE", "CAFE opened two more stores.", stage="opened"),
        make_entry("ONSEMI", "ONSEMI bought the former NEXGEN plant.", stage="acquired"),
    ])  # fmt: skip
    inp = NewsletterInput(
        new, old, compare_editions(old, new), {}, SiteInfo("o/r"), "report", "pdf",
        profiles={"PICKLE": "pickle"}, previous_profiles={"NEXGEN": "nexgen"},
    )  # fmt: skip
    updates = find_updates(inp, redline=True)
    assert updates.text == {"PICKLE": "Expected date moved from ~~November 2024~~ to **January 9, 2025**."}
    assert updates.wording_only == ["CAFE"]
    text = "\n".join(changes_section(inp, SETTINGS, updates, set()))
    page = "https://o.github.io/r/companies"
    assert (
        f"## Also changed since December 19, 2024\n\n### 🔄 Updated\n\n- **[Pickle]({page}/pickle.html)**: Expected"
        in text
    )
    assert "### ➖ Off the list" in text
    assert "*1 more business had wording changes only." in text
    hidden = "\n".join(changes_section(inp, SETTINGS, updates, {"PICKLE"}))
    assert "### 🔄 Updated" not in hidden  # already shown in a section
    assert "**Never confirmed**\n\n- **Baghdad**: last listed as opening soon, due January 30, 2024." in text
    assert f"**Happened, or old news:** [Nexgen]({page}/nexgen.html)." in text  # names only in the newsletter
    full = "\n".join(changes_section(inp, full_report_settings(SETTINGS), updates, set()))
    assert f"- **[Nexgen]({page}/nexgen.html)**: last listed as closed. Now mentioned under **Onsemi**." in full


@pytest.mark.parametrize(
    ("style", "expected"),
    [
        (
            "labels",
            [
                "**🆕 New**", "", "- **A (Clay)**\n\n  > A opened.", "", "**🔄 Updated**", "",
                "- **B**: Now open.\n\n  > B opened.", "", "**Still listed, no change:** C (Salina).",
            ],
        ),
        (
            "bullets",
            [
                "- **🆕 New**", "  - **A (Clay)**", "", "    > A opened.", "- **🔄 Updated**",
                "  - **B**: Now open.", "", "    > B opened.", "- **Still listed, no change:** C (Salina).",
            ],
        ),
    ],
)  # fmt: skip
def test_status_lines_put_changes_first_and_shorten_the_rest(style, expected):
    from conftest import make_entry

    from cew.newsletter.config import StatusMarks
    from cew.newsletter.digest import LineStyle, Updates, status_lines
    from cew.newsletter.select import Item

    items = [
        Item(make_entry("C", "C is open.", town="Salina"), "listed"),
        Item(make_entry("A", "A opened.", town="Clay"), "new"),
        Item(make_entry("B", "B opened."), "updated"),
    ]
    updates = Updates(text={"B": "Now open."})
    style_ = LineStyle("2026-11-23", StatusMarks(style=style), updates)
    assert status_lines(items, (), style_, compare=True) == expected
    assert status_lines(items, (), style_, compare=False)[0] == "- **C (Salina)**\n\n  > C is open."
    full = status_lines(items, (), LineStyle("2026-11-23", StatusMarks(), updates, full=True), compare=True)
    assert '- <span id="entry-c"></span>**C (Salina)**\n\n  > C is open.' in full  # the report lists it in full


def test_limits_apply_per_status_and_finished_projects_stay_in_their_section():
    from dataclasses import replace

    from conftest import make_entry

    from cew.newsletter.digest import Updates, blocks
    from cew.newsletter.select import Item

    audience = replace(SETTINGS.audiences[2], max_new=1, max_updated=1, max_listed=1)
    items = [
        Item(make_entry(k, f"{k} is proposed.", stage="proposed"), status)
        for k, status in (("N1", "new"), ("N2", "new"), ("U1", "updated"), ("L1", "listed"), ("L2", "listed"))
    ]
    done = make_entry("DONE", "DONE completed its project.", stage="completed")
    items.append(Item(done, "updated"))
    updates = Updates(
        text={"U1": "x", "DONE": "Now complete."},
        previous={"DONE": make_entry("DONE", "DONE is building.", stage="under_construction")},
    )
    found = blocks(items, audience, SETTINGS, "2026-11-23", updates)
    assert [(b.title, [i.entry.key for i in b.items], b.hidden) for b in found] == [
        ("Approved or under construction", ["DONE"], 0),
        ("Proposed or planned (watch for hearings)", ["N1", "U1", "L1"], 2),
    ]


def test_pitch_at_top_and_end(nov2026, monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    text, _ = render_newsletter(newsletter_input(nov2026), SETTINGS)
    top, end = text.split("\n---\n")
    assert "[book a free 15-minute chat](https://cal.com/quinnm)" in top[: top.index("## In 60 seconds")]
    assert end.lstrip().startswith("**About this newsletter.**")


def test_site_footer_on_every_page(tmp_path):
    from cew.site import write_layout

    write_layout(tmp_path, "Made by Q & co. [Book a time](https://cal.com/quinnm).")
    assert "{% include pitch.html %}" in (tmp_path / "_layouts" / "default.html").read_text()
    footer = (tmp_path / "_includes" / "pitch.html").read_text()
    assert 'Made by Q &amp; co. <a href="https://cal.com/quinnm">Book a time</a>.' in footer
    write_layout(tmp_path, "")
    assert (tmp_path / "_includes" / "pitch.html").read_text() == "\n"


def test_brief_groups_its_bullets_by_status():
    from cew.newsletter.config import StatusMarks
    from cew.newsletter.digest import _by_status

    picks = [("new", "- **Hiring:** A"), ("updated", "- **Biggest change:** B"), ("new", "- **Layoff:** C")]
    assert _by_status(picks, StatusMarks()) == [
        "", "**🆕 New**", "", "- **Hiring:** A", "- **Layoff:** C", "", "**🔄 Updated**", "",
        "- **Biggest change:** B",
    ]  # fmt: skip
    assert _by_status(picks, StatusMarks(style="bullets"))[:3] == [
        "- **🆕 New**",
        "  - **Hiring:** A",
        "  - **Layoff:** C",
    ]


def test_successor_matches_whole_names_only():
    from conftest import make_edition, make_entry

    from cew.newsletter.digest import _successor

    new = make_edition("2026-12-17", [make_entry("CAFE", "CAFE serves drinkable yogurt."),
                                      make_entry("ONSEMI", "ONSEMI bought the former INKA plant.")])  # fmt: skip
    inp = NewsletterInput(new, None, compare_editions(None, new), {}, SiteInfo("o/r"), "report", "pdf")
    assert _successor(inp, make_entry("INKA", "INKA closed.")) == "Onsemi"
    lone = make_edition("2026-12-17", [make_entry("CAFE", "CAFE serves drinkable yogurt.")])
    inp = NewsletterInput(lone, None, compare_editions(None, lone), {}, SiteInfo("o/r"), "report", "pdf")
    assert _successor(inp, make_entry("INKA", "INKA closed.")) == ""  # "drinkable" is not Inka


def test_cut_updates_are_not_counted_when_also_changed_lists_them():
    from dataclasses import replace

    from conftest import make_entry

    from cew.newsletter.digest import _limited
    from cew.newsletter.select import Item

    items = [Item(make_entry(f"U{n}", "x"), "updated") for n in range(3)] + [Item(make_entry("N", "x"), "new")]
    caps = {"new": 0, "updated": 1, "listed": 1}
    assert _limited(items, caps, SETTINGS) == (items[:1], 1)  # only the cut new item is "more"
    no_changes = replace(SETTINGS, order=tuple(p for p in SETTINGS.order if p != "changes"))
    assert _limited(items, caps, no_changes)[1] == 3


def test_report_order_contents_and_browse_links(nov2026, monkeypatch):
    from dataclasses import replace

    from cew.newsletter.config import full_report_settings
    from cew.newsletter.render import browse_links, render_report, report_order, with_contents

    full = full_report_settings(SETTINGS)
    order = report_order(full)
    assert order[order.index("changes") + 1] == "rest" and "rest" not in report_order(SETTINGS)
    assert report_order(replace(full, order=("brief", "promises")))[-1] == "rest"
    lines = ["intro", "## One", "## Two, too", "## Three"]
    assert with_contents(lines)[1] == "**On this page:** [One](#one) | [Two, too](#two-too) | [Three](#three)"
    inp = newsletter_input(nov2026)
    assert browse_links(inp, SETTINGS) == []
    assert "../tables/2026-11-23.html?kind=Opening&pay=yes" in browse_links(inp, full)[0]
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    report = render_report(inp, SETTINGS)
    for entry in nov2026.entries:  # every entry, exactly once
        assert report.count(f'<span id="{entry_anchor(entry)}"></span>') == 1
    assert "## Everything else in this report" in report


def test_gap_warning_names_the_dates():
    from conftest import make_edition, make_entry

    from cew.newsletter.digest import Updates, counts_sentence

    old = make_edition("2025-01-22", [make_entry("A", "A opened.")])
    new = make_edition("2026-11-23", [make_entry("A", "A opened.")])
    inp = NewsletterInput(new, old, compare_editions(old, new), {}, SiteInfo("o/r"), "report", "pdf")
    assert "between January 22, 2025 and November 23, 2026 are not in our archive" in counts_sentence(
        inp, Updates(), SETTINGS
    )


def test_calendar_page_links_names_and_fills_the_window(nov2026):
    from dataclasses import replace

    from cew.charts import chart_page, label_links
    from cew.newsletter.digest import find_updates
    from cew.newsletter.timeline import calendar, date_marks

    inp = replace(newsletter_input(nov2026), profiles={"TRADER JOE": "trader-joe"})
    chart, info, image = calendar(inp, SETTINGS, find_updates(inp, True))
    spec = chart.to_dict()
    page = chart_page(spec, info, "lib.js", "table.html")
    assert info.fluid and "view.width = Math.max(240, document.documentElement.clientWidth" in page
    assert label_links(spec)["Trader Joe’s"].endswith("/companies/trader-joe.html")
    panels = {"data": {"values": [{"label": "Retail", "href": "a"}, {"label": "Retail", "href": "b"}]}}
    assert label_links(panels) == {}  # one label, two links: none is right
    assert 'const label = e.target.closest(".role-axis-label text");' in page
    saab = next(e for e in nov2026.entries if e.key == "SAAB")
    assert date_marks(saab, ("2026-11-23", "2028-12-31", "By the end of 2028"), "2026-11-23") == "Due"
    novanta = next(e for e in nov2026.entries if e.key == "NOVANTA CORPORATION")
    assert date_marks(novanta, ("2027-03-31", "2027-03-31", "March 31, 2027"), "2026-11-23") == "Layoffs"


def test_promised_date_counts_as_passed_only_after_the_grace_period():
    """A date a few days old is not yet called a broken promise; one past the grace period is."""
    from cew.dates import is_overdue
    from cew.newsletter.config import PromiseSettings

    assert not is_overdue("2026-11-18", "2026-11-23")
    assert not is_overdue("2026-11-09", "2026-11-23")
    assert is_overdue("2026-11-08", "2026-11-23")
    assert is_overdue("2026-11-18", "2026-11-23", grace_days=0)
    assert not is_overdue("", "2026-11-23")
    assert PromiseSettings().grace_days == 14


def test_event_lines_put_the_date_first_and_name_the_business():
    """Upcoming, already held, and undated events, including one whose text does not name the business."""
    from conftest import make_entry

    from cew.newsletter.sections import Event, _event_line

    e = make_entry("micron", "Micron will hold a job fair.", company="Micron")
    assert _event_line(Event(e, "march 3, 2027", "2027-03-03", "Micron will hold a job fair."), held=False) == (
        "- **March 3, 2027**: **Micron** will hold a job fair."
    )
    assert _event_line(Event(e, "October 21, 2026", "2026-10-21", "Micron held a job fair."), held=True) == (
        "- **October 21, 2026** (held): **Micron** held a job fair."
    )
    assert _event_line(Event(e, "", "", "A hearing is planned."), held=False) == (
        "- **Date not given:** A hearing is planned. (listed under **Micron**)"
    )
