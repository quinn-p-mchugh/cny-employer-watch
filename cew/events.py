"""Say what is happening in an entry: its stage and the stated reason.

Rules live in `config/events.toml`. Stages come from phrases in the
entry's first sentence (the one DOL uses for the main event), then the
whole entry. Reasons are the clause after "due to", "because of" and
similar words, trimmed before addresses and dates.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from cew.dates import split_sentences
from cew.models import Section

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "events.toml"

_REASON_STOP = re.compile(
    r"\s+(?:at\s+\d|between\s|on\s+(?:[A-Z][a-z]+\s+\d|\d)|in\s+(?:[A-Z][\w.'-]*\s*)+\("
    r"|by\s+(?:mid-|the end of\s+)?\d{4}|which\s|and\s+will\s)"
)
"""Where a reason clause stops: before an address, a date, a place, or a new clause."""


@dataclass(frozen=True)
class Stage:
    """One stage from the config.

    Attributes:
        id: Identifier stored on entries.
        label: Name shown to readers.
        section: The report section it applies to.
        pipeline: Whether it is a step in the development pipeline.
        pattern: Compiled phrases.
        headline: Story headline template with {name} and {where}.
    """

    id: str
    label: str
    section: Section
    pipeline: bool
    pattern: re.Pattern[str]
    headline: str = "{name}{where}"


@dataclass(frozen=True)
class EventRules:
    """Everything in `config/events.toml`.

    Attributes:
        stages: Stages in priority order.
        reason_start: Pattern for the words that start a reason.
        reason_words: Most words kept from a reason.
        themes: Theme name to a pattern of its words, in order.
    """

    stages: tuple[Stage, ...]
    reason_start: re.Pattern[str]
    reason_words: int
    themes: dict[str, re.Pattern[str]]


def _phrases(words: list[str]) -> re.Pattern[str]:
    """Compile phrases into one whole-word, any-case pattern.

    Args:
        words: Phrases.

    Returns:
        The pattern.
    """
    return re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, words)) + r")(?![\w-])", re.IGNORECASE)


@cache
def load_rules(path: Path = CONFIG_PATH) -> EventRules:
    """Read the stage and reason rules.

    Args:
        path: The TOML file.

    Returns:
        The rules.
    """
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    stages = tuple(
        Stage(
            s["id"],
            s["label"],
            Section(s["section"]),
            s.get("pipeline", False),
            _phrases(s["phrases"]),
            s.get("headline", "{name}{where}"),
        )  # fmt: skip
        for s in raw["stage"]
    )
    reasons = raw["reasons"]
    return EventRules(
        stages=stages,
        reason_start=_phrases(reasons["starters"]),
        reason_words=reasons.get("max_words", 14),
        themes={name: _phrases(words) for name, words in reasons.get("themes", {}).items()},
    )


def stage_of(text: str, section: Section) -> str:
    """Find an entry's stage.

    Args:
        text: Entry text.
        section: The entry's section; only stages for it are considered.

    Returns:
        A stage id, or "" if none matches.

    Examples:
        >>> stage_of("A STARBUCKS is being proposed at 5357 W. Taft Road.", Section.EXPANSIONS)
        'proposed'
        >>> stage_of("COUNTRYMAX is closing its store.", Section.LAYOFFS)
        'closing'
    """
    stages = [s for s in load_rules().stages if s.section is section]
    sentences = split_sentences(text)
    for chunk in (sentences[0] if sentences else "", text):
        for stage in stages:
            if stage.pattern.search(chunk):
                return stage.id
    return ""


def stage_label(stage_id: str) -> str:
    """Return a stage's reader-facing name.

    Args:
        stage_id: A stage id.

    Returns:
        Its label, or "" for an unknown id.
    """
    return next((s.label for s in load_rules().stages if s.id == stage_id), "")


def stage_headline(stage_id: str, name: str, where: str) -> str:
    """A story headline for an entry's stage, from `config/events.toml`.

    Args:
        stage_id: The entry's stage.
        name: The company's readable name.
        where: " in <town>", or "".

    Returns:
        For example "Trader Joe's plans to open in Camillus".

    Examples:
        >>> stage_headline("opening_soon", "Trader Joe's", " in Camillus")
        "Trader Joe's plans to open in Camillus"
    """
    template = next((s.headline for s in load_rules().stages if s.id == stage_id), "{name}{where}")
    return template.replace("{name}", name).replace("{where}", where)


def pipeline_stages() -> list[Stage]:
    """The development pipeline's stages, in pipeline order.

    Returns:
        Stages marked `pipeline` in the config, ordered from idea to open.
    """
    order = ["proposed", "planned", "approved", "under_construction", "opening_soon", "opened", "completed"]
    stages = [s for s in load_rules().stages if s.pipeline]
    return sorted(stages, key=lambda s: order.index(s.id) if s.id in order else len(order))


def find_reason(text: str) -> str:
    """Find the reason an entry gives, such as "due to recent tariffs".

    Args:
        text: Entry text.

    Returns:
        The reason, starting with its starter words, or "".

    Examples:
        >>> find_reason("FULTON THERMAL CORP. laid off 32 workers on May 8, 2025, due to recent tariffs.")
        'due to recent tariffs'
        >>> find_reason("FEDEX filed a WARN notice due to the closing of its center at 6313 Running Ridge Road.")
        'due to the closing of its center'
    """
    rules = load_rules()
    for sentence in split_sentences(text):
        match = rules.reason_start.search(sentence)
        if not match:
            continue
        clause = re.split(r"[.;:]\s|[.;:]$|,\s", sentence[match.start() :])[0]
        clause = _REASON_STOP.split(clause)[0]
        words = clause.strip(' ."”').replace('"', "").split()
        return " ".join(words[: rules.reason_words])
    return ""


def reason_theme(reason: str) -> str:
    """Group a reason into a broad theme.

    Args:
        reason: A reason from `find_reason`.

    Returns:
        A theme name from the config, or "" if none matches.

    Examples:
        >>> reason_theme("due to rising costs and economic challenges")
        'Costs and the economy'
    """
    if not reason:
        return ""
    return next((name for name, pattern in load_rules().themes.items() if pattern.search(reason)), "")
