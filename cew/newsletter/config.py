"""Read `newsletter.toml` into typed settings."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

ITEM_FIELDS = frozenset({
    "place", "category", "jobs_new", "jobs_lost", "jobs_existing", "jobs_retained", "wage", "money",
    "area", "address", "expected", "warn", "union", "status", "stage", "reason", "context",
})  # fmt: skip
"""Fields an audience's list lines can show."""

RANKINGS = frozenset({"jobs", "money", "workers_affected"})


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
        intro_enabled=intro.get("enabled", True),
        intro_prompt=intro.get("prompt", "prompts/intro.md"),
        intro_words=intro.get("words", 90),
        llm=llm,
        audiences=audiences,
    )
