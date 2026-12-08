"""Read `newsletter.toml` into typed settings."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

from cew.dates import OVERDUE_GRACE_DAYS

if TYPE_CHECKING:
    from cew.models import Entry

ITEM_FIELDS = frozenset({
    "place", "category", "jobs_new", "jobs_lost", "jobs_existing", "jobs_retained", "wage", "money",
    "area", "address", "expected", "warn", "union", "status", "stage", "reason", "context", "role", "next_step",
})  # fmt: skip
"""Fields an audience's list lines can show."""

RANKINGS = frozenset({"jobs", "new_jobs", "money", "workers_affected"})


class ConfigError(ValueError):
    """Raised when `newsletter.toml` has a setting the code cannot use."""


WHEN_VALUES = frozenset({"", "upcoming", "past"})


@dataclass(frozen=True)
class Group:
    """A subsection of an audience's section.

    Attributes:
        title: Its heading; "{days}" becomes the audience's `past_days`.
        stages: Only items at these stages; empty for any.
        phrases: Only items whose text contains one of these phrases, case
            ignored; empty for any.
        fact_kinds: Only items with a figure of one of these kinds; empty for any.
        when: "upcoming" for items dated on or after the report's date,
            "past" for the rest (latest first), or "" for any. Dated groups
            are sorted by date.
        max_new: Most new businesses with a full line; 0 uses the audience's limit.
        max_updated: Most updated businesses with a full line; 0 uses the audience's limit.
        max_listed: Most unchanged businesses named; 0 uses the audience's limit.
        max_age_days: Above 0 to leave out items dated more than this many
            days before the report, such as a job fair from two years ago.
    """

    title: str
    stages: tuple[str, ...] = ()
    phrases: tuple[str, ...] = ()
    fact_kinds: tuple[str, ...] = ()
    when: str = ""
    max_new: int = 0
    max_updated: int = 0
    max_listed: int = 0
    max_age_days: int = 0

    def fits(self, entry: Entry, dated_upcoming: bool) -> bool:
        """Whether an item belongs in this group.

        Args:
            entry: The item's entry.
            dated_upcoming: Whether the item is dated on or after the report's date.

        Returns:
            True if every filter the group sets matches.
        """
        lowered = entry.text.lower()
        if self.stages and entry.stage not in self.stages:
            return False
        if self.fact_kinds and not entry.facts_of(*self.fact_kinds):
            return False
        if self.phrases and not any(p.lower() in lowered for p in self.phrases):
            return False
        return not self.when or (self.when == "upcoming") == dated_upcoming


@dataclass(frozen=True)
class SurveySettings:
    """A link to a reader survey, near the top and at the end of each issue.

    Attributes:
        url: The survey's address; leave empty for no survey lines.
        top: Line under the title; "{url}" becomes the address.
        bottom: Line at the end; "{url}" becomes the address.
    """

    url: str = ""
    top: str = ""
    bottom: str = ""


@dataclass(frozen=True)
class PitchSettings:
    """A note on who makes the newsletter and how to work with them.

    Attributes:
        top: Line under the newsletter's title; "" for none.
        bottom: Paragraph at the end of the newsletter; "" for none.
        site: Footer on every page of the website; "" for none.
    """

    top: str = ""
    bottom: str = ""
    site: str = ""


@dataclass(frozen=True)
class StatusMarks:
    """Emoji shown before the words "New", "Updated", and "Off the list".

    The words are always shown too, so the status never rests on the emoji
    alone. Leave a mark empty to show only the word.

    Attributes:
        new: Mark for businesses not in the last report.
        updated: Mark for businesses with a changed fact.
        dropped: Mark for businesses the report no longer lists.
        listed: Mark for businesses listed before with no change.
        style: "labels" (a bold label line over each status) or "bullets"
            (each status a parent bullet, its businesses nested under it).
    """

    new: str = "🆕"
    updated: str = "🔄"
    dropped: str = "➖"
    listed: str = ""
    style: str = "labels"

    def tag(self, status: str) -> str:
        """The mark and word for a status: "🆕 New", "🔄 Updated", "➖ Off the list".

        Args:
            status: "new", "updated", "dropped", or "listed".

        Returns:
            The mark, a space, and the word.
        """
        mark, word = {
            "new": (self.new, "New"),
            "updated": (self.updated, "Updated"),
            "dropped": (self.dropped, "Off the list"),
            "listed": (self.listed, "Still listed, no change"),
        }[status]
        return f"{mark} {word}".strip()


@dataclass(frozen=True)
class ChangeSettings:
    """The "Also changed" part: updates not shown above, and items that left the report.

    Attributes:
        enabled: Whether to include the part.
        title: Its heading; "{since}" becomes the previous report's date.
        redline: Strike through the old value and bold the new one
            ("moved from ~~May~~ to **June**"). The words still say "from"
            and "to", so the line reads right where the formatting is lost.
        gap_days: When the previous report in the archive is more than this
            many days older, the heading says reports are missing in between.
        max_dropped: Most items listed under each kind of dropped item.
        dropped_note: A line under the "Off the list" heading.
    """

    enabled: bool = True
    title: str = "Also changed since {since}"
    redline: bool = True
    gap_days: int = 45
    max_dropped: int = 10
    dropped_note: str = ""


@dataclass(frozen=True)
class Audience:
    """One audience's section of the newsletter.

    Attributes:
        id: Short identifier.
        title: Section heading.
        enabled: Whether the section is included.
        words: Word limit for the AI paragraph.
        focus: What this reader cares about, for the prompt.
        sections: Report sections to draw entries from.
        fact_kinds: Entries must have one of these fact kinds; empty for any.
        categories: Entries must be in one of these categories; empty for any.
        fields: What each list line shows, in order.
        rank_by: How entries are ordered, largest first.
        prompt: Prompt template file, relative to the repository root.
        max_new: Most new businesses per subsection; 0 uses the newsletter's `max_new`.
        max_updated: Most updated businesses per subsection; 0 uses the newsletter's `max_updated`.
        max_listed: Most unchanged businesses per subsection (named in one
            line, or given full lines on a first report); 0 uses the
            newsletter's `max_listed`.
        recent_only: Leave out entries whose latest mentioned year is older
            than `[charts] recent_years` allows (old news DOL still carries).
        useful_for: Who the section helps most, shown in italics under its heading.
        stages: Only entries at these stages (see `config/events.toml`); empty for any.
        style: "sentences" (readable sentences, the default) or "list"
            (one compact line of figures per entry).
        past_days: When above 0, leave out items dated more than this many
            days before the report. Undated items are kept only when new or
            updated since the last report.
        groups: Subsections, in order. Each item goes under the first group
            it fits; items that fit none are left out. Empty for no subsections.
        note: A line under the heading, such as where to get help.
        brief_label: Label of this section's bullet in "In 60 seconds";
            empty uses the title.
        calendar_label: This section's row title on the calendar; empty
            uses the title.
    """

    id: str
    title: str
    enabled: bool = True
    words: int = 80
    focus: str = ""
    sections: tuple[str, ...] = ("expansions",)
    fact_kinds: tuple[str, ...] = ()
    categories: tuple[str, ...] = ()
    fields: tuple[str, ...] = ("place", "status")
    rank_by: str = "jobs"
    prompt: str = "prompts/audience.md"
    max_new: int = 0
    max_updated: int = 0
    max_listed: int = 0
    recent_only: bool = False
    useful_for: str = ""
    stages: tuple[str, ...] = ()
    style: str = "sentences"
    past_days: int = 0
    groups: tuple[Group, ...] = ()
    note: str = ""
    brief_label: str = ""
    calendar_label: str = ""


@dataclass(frozen=True)
class LlmSettings:
    """How to call AI models.

    Attributes:
        enabled: Whether to call a model at all.
        api_key_env: Environment variable holding the OpenRouter key.
        preferred_models: Model ids tried first, if currently free.
        min_context_tokens: Smallest acceptable context window.
        attempts_per_paragraph: Models tried per paragraph.
        max_requests: Request cap per run.
        temperature: Sampling temperature.
        timeout_seconds: Per-request timeout.
        system_prompt: System prompt template file.
    """

    enabled: bool = True
    api_key_env: str = "OPENROUTER_API_KEY"
    preferred_models: tuple[str, ...] = ()
    min_context_tokens: int = 16000
    attempts_per_paragraph: int = 3
    max_requests: int = 30
    temperature: float = 0.3
    timeout_seconds: int = 90
    system_prompt: str = "prompts/system.md"


@dataclass(frozen=True)
class StorySettings:
    """Top stories: the edition's biggest developments, told in a few sentences each.

    Attributes:
        enabled: Whether to include the section.
        count: How many stories.
        min_layoff_stories: Stories kept for layoffs or closings, if any exist.
        words: Word limit per story.
        prompt: Story prompt template file.
    """

    enabled: bool = True
    count: int = 4
    min_layoff_stories: int = 1
    words: int = 70
    prompt: str = "prompts/story.md"


@dataclass(frozen=True)
class PromiseSettings:
    """Promises to watch: dates coming up, and promised dates already past.

    Attributes:
        enabled: Whether to include the section.
        upcoming_days: How far ahead "coming up" looks.
        max_upcoming: Most upcoming items listed.
        max_overdue: Most overdue items listed.
        grace_days: A promised date counts as passed only this many days
            after it, so news the report has not caught up with yet is not
            called a broken promise.
    """

    enabled: bool = True
    upcoming_days: int = 180
    max_upcoming: int = 8
    max_overdue: int = 6
    grace_days: int = OVERDUE_GRACE_DAYS


@dataclass(frozen=True)
class EventSettings:
    """Settings for the job fairs and events block.

    Attributes:
        enabled: Whether to include the block.
        title: Its heading.
        keywords: Phrases that mark a sentence as an event, case ignored.
        past_days: Events held up to this many days before the report are
            listed as recently held; older ones are left out.
        max_items: Most events listed.
        note: A line under the heading.
    """

    enabled: bool = True
    title: str = "Job fairs and other events"
    keywords: tuple[str, ...] = ("job fair", "career fair", "hiring event", "public hearing")
    past_days: int = 60
    max_items: int = 8
    note: str = ""


CALENDAR_CHART = "calendar"
"""The newsletter's calendar of dated items (see `cew.newsletter.timeline`)."""

LEAD_CHART = "lead"
"""Chart name meaning "sectors" on a first edition and "changes" after that."""


@dataclass(frozen=True)
class ChartSettings:
    """Which charts the draft includes, and how jobs figures are filtered.

    Attributes:
        include: Chart names, in order (see `cew.charts.CHARTS`, plus "lead").
            Every other chart is offered in the draft issue to paste in.
        megaproject_jobs: Jobs figures above this are left out of jobs bars
            and named in the subtitle.
        recent_years: Jobs figures count only from entries that mention a
            year this recent (1: this year or last).
        calendar_groups: Row groups for dated entries no section shows,
            by stage id (see `config/events.toml`), in display order.
        calendar_days_back: The calendar opens this many days before the report.
        calendar_days_ahead: ... and runs this many days after it. On the
            website, readers can drag or zoom to any date.
    """

    include: tuple[str, ...] = (LEAD_CHART,)
    megaproject_jobs: int = 5000
    recent_years: int = 1
    calendar_groups: dict[str, tuple[str, ...]] = field(default_factory=dict)
    calendar_days_back: int = 90
    calendar_days_ahead: int = 365


def _charts(raw: dict) -> ChartSettings:
    """Build and check the `[charts]` table.

    Args:
        raw: The `[charts]` table.

    Returns:
        The chart settings.

    Raises:
        ConfigError: If a setting is invalid.
    """
    from cew.charts import CHARTS  # charts import Altair, which is slow to load

    raw = {**raw, "calendar_groups": {k: tuple(v) for k, v in raw.get("calendar_groups", {}).items()}}
    fields: dict[str, Any] = {k: tuple(v) if isinstance(v, list) else v for k, v in raw.items()}
    settings = ChartSettings(**fields)
    unknown = set(settings.include) - set(CHARTS) - {LEAD_CHART, CALENDAR_CHART}
    if unknown:
        choices = [LEAD_CHART, CALENDAR_CHART, *CHARTS]
        raise ConfigError(f"[charts] include: unknown charts {sorted(unknown)}; choose from {choices}.")
    return settings


SECTION_NAMES = (
    "about", "brief", "summary", "intro", "glance", "events", "charts", "stories", "themes", "audiences", "changes",
    "promises", "howto",
)  # fmt: skip
"""Parts of the newsletter, for `[layout] order`."""


@dataclass(frozen=True)
class Settings:
    """Everything in `newsletter.toml`.

    Attributes:
        root: Repository root, for resolving prompt files.
        name: Newsletter name.
        tagline: One-line description.
        counties: Counties to include; empty for all.
        max_new: Most new businesses per subsection.
        max_updated: Most updated businesses per subsection.
        max_listed: Most unchanged businesses per subsection.
        max_figures: Most figures shown per field of a list line.
        repeat_companies: Whether a company may be listed under several audiences.
        footer: Closing text; "{site_url}" is filled in.
        subscribe_line: Optional line after the footer.
        tone: Tone description for the model.
        banned_phrases: Phrases that make a paragraph be rejected.
        allowed_names: Capitalized words a paragraph may use even when the
            data does not contain them.
        stories: Top-story settings.
        promises: Promises-to-watch settings.
        events: Job fairs and events settings.
        changes: "What changed" settings.
        survey: Reader survey link.
        brief_items: Most bullets in "In 60 seconds".
        marks: Emoji for each status.
        pitch: Who makes the newsletter, at its top and end and in the site footer.
        about: A short note under the title on what the newsletter is and
            how to read the statuses; "{new}", "{updated}", "{dropped}" and
            "{site_url}" are filled in.
        themes_enabled: Whether to include the themes section.
        themes_prompt: Themes prompt template file.
        themes_words: Themes paragraph word limit.
        order: Section order, from `SECTION_NAMES`, plus "audience:<id>" to
            place one audience; "audiences" lists the ones not placed that way.
        how_to_read: Closing note on where the facts come from and how to read them.
        charts: Chart settings.
        intro_enabled: Whether to write an intro paragraph.
        intro_prompt: Intro prompt template file.
        intro_words: Intro word limit.
        llm: Model settings.
        audiences: Enabled audiences, in order.
        full: True for the full report on the website: the same parts as
            the newsletter, but every entry, whole paragraphs, and no AI
            (see `full_report_settings`).
    """

    root: Path
    name: str
    tagline: str
    counties: tuple[str, ...]
    max_new: int
    max_updated: int
    max_listed: int
    max_figures: int
    repeat_companies: bool
    footer: str
    subscribe_line: str
    tone: str
    banned_phrases: tuple[str, ...]
    allowed_names: tuple[str, ...]
    stories: StorySettings
    promises: PromiseSettings
    events: EventSettings
    changes: ChangeSettings
    survey: SurveySettings
    brief_items: int
    marks: StatusMarks
    pitch: PitchSettings
    about: str
    themes_enabled: bool
    themes_prompt: str
    themes_words: int
    order: tuple[str, ...]
    how_to_read: str
    charts: ChartSettings
    intro_enabled: bool
    intro_prompt: str
    intro_words: int
    llm: LlmSettings
    audiences: tuple[Audience, ...] = field(default_factory=tuple)
    full: bool = False

    def read_prompt(self, relative: str) -> str:
        """Read a prompt template.

        Args:
            relative: Path relative to the repository root.

        Returns:
            The template text.
        """
        return (self.root / relative).read_text(encoding="utf-8")


NO_LIMIT = 1_000_000
"""A limit no report reaches."""


def full_report_settings(settings: Settings) -> Settings:
    """The newsletter's settings for the full report: same parts, same order, no limits.

    The full report is the newsletter with every entry and whole
    paragraphs, so the two can never disagree. Only limits change here;
    `full` tells the renderer to quote whole paragraphs and list every
    entry, and AI paragraphs are off.

    Args:
        settings: The newsletter's settings.

    Returns:
        Settings for the full report.
    """
    no_caps: dict[str, Any] = {"max_new": 0, "max_updated": 0, "max_listed": 0}
    audiences = tuple(
        replace(a, **no_caps, words=0, groups=tuple(replace(g, **no_caps) for g in a.groups))
        for a in settings.audiences
    )
    return replace(
        settings,
        full=True,
        repeat_companies=False,  # each entry once, so each line's anchor id is unique
        max_new=NO_LIMIT,
        max_updated=NO_LIMIT,
        max_listed=NO_LIMIT,
        audiences=audiences,
        changes=replace(settings.changes, max_dropped=NO_LIMIT),
        promises=replace(settings.promises, max_upcoming=NO_LIMIT, max_overdue=NO_LIMIT),
        events=replace(settings.events, max_items=NO_LIMIT),
        llm=replace(settings.llm, enabled=False),
    )


def _tuples(raw: dict) -> dict:
    """The table with its lists as tuples.

    Args:
        raw: A TOML table.

    Returns:
        A copy with lists turned into tuples.
    """
    return {k: tuple(v) if isinstance(v, list) else v for k, v in raw.items()}


def _audience(raw: dict) -> Audience:
    """Build and check one audience block.

    Args:
        raw: One `[[audience]]` table.

    Returns:
        The audience.

    Raises:
        ConfigError: If a setting is invalid.
    """
    raw = dict(raw)
    groups = tuple(Group(**_tuples(g)) for g in raw.pop("group", []))
    audience = Audience(**{**_tuples(raw), "groups": groups})
    for g in groups:
        if g.when not in WHEN_VALUES:
            raise ConfigError(f'Audience {audience.id!r}: group when must be "upcoming", "past", or empty.')
    unknown = set(audience.fields) - ITEM_FIELDS
    if unknown:
        raise ConfigError(f"Audience {audience.id!r}: unknown fields {sorted(unknown)}.")
    if audience.style not in ("sentences", "list"):
        raise ConfigError(f'Audience {audience.id!r}: style must be "sentences" or "list".')
    if audience.rank_by not in RANKINGS:
        raise ConfigError(f"Audience {audience.id!r}: rank_by must be one of {sorted(RANKINGS)}.")
    return audience


def _marks(raw: dict) -> StatusMarks:
    """Build and check `[status_marks]`.

    Args:
        raw: The `[status_marks]` table.

    Returns:
        The status marks.

    Raises:
        ConfigError: If a setting is invalid.
    """
    marks = StatusMarks(**raw)
    if marks.style not in ("labels", "bullets"):
        raise ConfigError('[status_marks] style must be "labels" or "bullets".')
    return marks


def load_settings(path: Path) -> Settings:
    """Read the newsletter settings.

    Args:
        path: `newsletter.toml`.

    Returns:
        The settings, with disabled audiences dropped.

    Raises:
        ConfigError: If a setting is invalid.
    """
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    news, style, intro = raw["newsletter"], raw.get("style", {}), raw.get("intro", {})
    themes, layout = raw.get("themes", {}), raw.get("layout", {})
    order = tuple(layout.get("order", SECTION_NAMES))
    audience_ids = {f"audience:{a['id']}" for a in raw.get("audience", [])}
    unknown = set(order) - set(SECTION_NAMES) - audience_ids
    if unknown:
        raise ConfigError(f"[layout] order: unknown sections {sorted(unknown)}; choose from {list(SECTION_NAMES)}.")
    llm_raw = raw.get("llm", {})
    llm_fields: dict[str, Any] = {k: tuple(v) if isinstance(v, list) else v for k, v in llm_raw.items()}
    llm = LlmSettings(**llm_fields)
    audiences = tuple(a for a in (_audience(r) for r in raw.get("audience", [])) if a.enabled)
    return Settings(
        root=path.parent,
        name=news["name"],
        tagline=news.get("tagline", ""),
        counties=tuple(news.get("counties", [])),
        max_new=news.get("max_new", 10),
        max_updated=news.get("max_updated", 5),
        max_listed=news.get("max_listed", 8),
        max_figures=news.get("max_figures", 3),
        repeat_companies=news.get("repeat_companies", False),
        footer=news.get("footer", ""),
        subscribe_line=news.get("subscribe_line", ""),
        tone=style.get("tone", "plain"),
        banned_phrases=tuple(style.get("banned_phrases", ["—"])),
        allowed_names=tuple(style.get("allowed_names", [])),
        stories=StorySettings(**raw.get("stories", {})),
        promises=PromiseSettings(**raw.get("promises", {})),
        events=EventSettings(**_tuples(raw.get("events", {}))),
        changes=ChangeSettings(**raw.get("changes", {})),
        survey=SurveySettings(**raw.get("survey", {})),
        brief_items=raw.get("brief", {}).get("max_items", 5),
        marks=_marks(raw.get("status_marks", {})),
        pitch=PitchSettings(**raw.get("pitch", {})),
        about=raw.get("about", {}).get("text", ""),
        themes_enabled=themes.get("enabled", True),
        themes_prompt=themes.get("prompt", "prompts/themes.md"),
        themes_words=themes.get("words", 90),
        order=order,
        how_to_read=raw.get("how_to_read", {}).get("text", ""),
        charts=_charts(raw.get("charts", {})),
        intro_enabled=intro.get("enabled", True),
        intro_prompt=intro.get("prompt", "prompts/intro.md"),
        intro_words=intro.get("words", 90),
        llm=llm,
        audiences=audiences,
    )
