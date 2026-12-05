"""Read `newsletter.toml` into typed settings."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ITEM_FIELDS = frozenset({
    "place", "category", "jobs_new", "jobs_lost", "jobs_existing", "jobs_retained", "wage", "money",
    "area", "address", "expected", "warn", "union", "status", "stage", "reason", "context", "role",
})  # fmt: skip
"""Fields an audience's list lines can show."""

RANKINGS = frozenset({"jobs", "new_jobs", "money", "workers_affected"})


class ConfigError(ValueError):
    """Raised when `newsletter.toml` has a setting the code cannot use."""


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
        group_by: "category" to list entries under industry subheadings, or "".
        max_items: Most entries for this audience; 0 uses the newsletter's `max_items`.
        recent_only: Leave out entries whose latest mentioned year is older
            than `[charts] recent_years` allows (old news DOL still carries).
        useful_for: Who the section helps most, shown in italics under its heading.
        stages: Only entries at these stages (see `config/events.toml`); empty for any.
        style: "sentences" (readable sentences, the default) or "list"
            (one compact line of figures per entry).
        past_days: When above 0, split the section into upcoming and past
            items by the item's date, and leave out items dated more than
            this many days before the report. Undated items are kept only
            when new or updated since the last report.
        upcoming_title: Heading over items dated on or after the report's date.
        past_title: Heading over the rest; "{days}" becomes `past_days`.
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
    group_by: str = ""
    max_items: int = 0
    recent_only: bool = False
    useful_for: str = ""
    stages: tuple[str, ...] = ()
    style: str = "sentences"
    past_days: int = 0
    upcoming_title: str = "Upcoming"
    past_title: str = "Past (last {days} days; earlier ones not included)"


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
    """

    enabled: bool = True
    upcoming_days: int = 180
    max_upcoming: int = 8
    max_overdue: int = 6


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
    """

    include: tuple[str, ...] = (LEAD_CHART,)
    megaproject_jobs: int = 5000
    recent_years: int = 1


def _charts(raw: dict) -> ChartSettings:
    """Build and check the `[charts]` table."""
    from cew.charts import CHARTS  # charts import Altair, which is slow to load

    settings = ChartSettings(**{k: tuple(v) if isinstance(v, list) else v for k, v in raw.items()})
    unknown = set(settings.include) - set(CHARTS) - {LEAD_CHART}
    if unknown:
        raise ConfigError(f"[charts] include: unknown charts {sorted(unknown)}; choose from {[LEAD_CHART, *CHARTS]}.")
    return settings


SECTION_NAMES = (
    "summary", "intro", "glance", "events", "charts", "stories", "themes", "audiences", "promises", "howto",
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
        max_items: Most entries listed per audience.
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
        themes_enabled: Whether to include the themes section.
        themes_prompt: Themes prompt template file.
        themes_words: Themes paragraph word limit.
        order: Section order, from `SECTION_NAMES`.
        how_to_read: Closing note on where the facts come from and how to read them.
        charts: Chart settings.
        intro_enabled: Whether to write an intro paragraph.
        intro_prompt: Intro prompt template file.
        intro_words: Intro word limit.
        llm: Model settings.
        audiences: Enabled audiences, in order.
    """

    root: Path
    name: str
    tagline: str
    counties: tuple[str, ...]
    max_items: int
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

    def read_prompt(self, relative: str) -> str:
        """Read a prompt template.

        Args:
            relative: Path relative to the repository root.

        Returns:
            The template text.
        """
        return (self.root / relative).read_text(encoding="utf-8")


def _audience(raw: dict) -> Audience:
    """Build and check one audience block."""
    tuples = {k: tuple(v) for k, v in raw.items() if isinstance(v, list)}
    audience = Audience(**{**raw, **tuples})
    unknown = set(audience.fields) - ITEM_FIELDS
    if unknown:
        raise ConfigError(f"Audience {audience.id!r}: unknown fields {sorted(unknown)}.")
    if audience.style not in ("sentences", "list"):
        raise ConfigError(f'Audience {audience.id!r}: style must be "sentences" or "list".')
    if audience.group_by not in ("", "category"):
        raise ConfigError(f'Audience {audience.id!r}: group_by must be "category" or empty.')
    if audience.rank_by not in RANKINGS:
        raise ConfigError(f"Audience {audience.id!r}: rank_by must be one of {sorted(RANKINGS)}.")
    return audience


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
    unknown = set(order) - set(SECTION_NAMES)
    if unknown:
        raise ConfigError(f"[layout] order: unknown sections {sorted(unknown)}; choose from {list(SECTION_NAMES)}.")
    llm_raw = raw.get("llm", {})
    llm = LlmSettings(**{k: tuple(v) if isinstance(v, list) else v for k, v in llm_raw.items()})
    audiences = tuple(a for a in (_audience(r) for r in raw.get("audience", [])) if a.enabled)
    return Settings(
        root=path.parent,
        name=news["name"],
        tagline=news.get("tagline", ""),
        counties=tuple(news.get("counties", [])),
        max_items=news.get("max_items", 10),
        max_figures=news.get("max_figures", 3),
        repeat_companies=news.get("repeat_companies", False),
        footer=news.get("footer", ""),
        subscribe_line=news.get("subscribe_line", ""),
        tone=style.get("tone", "plain"),
        banned_phrases=tuple(style.get("banned_phrases", ["—"])),
        allowed_names=tuple(style.get("allowed_names", [])),
        stories=StorySettings(**raw.get("stories", {})),
        promises=PromiseSettings(**raw.get("promises", {})),
        events=EventSettings(**{k: tuple(v) if isinstance(v, list) else v for k, v in raw.get("events", {}).items()}),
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
