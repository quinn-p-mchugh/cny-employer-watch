"""Assign each entry an industry category from `config/categories.toml`."""

from __future__ import annotations

import re
import tomllib
from functools import cache
from pathlib import Path

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "categories.toml"
OTHER = "Other"
"""Category for entries that match no keyword."""


@cache
def load_categories(path: Path = CONFIG_PATH) -> dict[str, re.Pattern[str]]:
    """Read the categories and compile one whole-word pattern for each.

    Keywords also match their plurals ("airline" matches "airlines").

    Args:
        path: The TOML file.

    Returns:
        Category name to a pattern matching any of its keywords, in file order.
    """
    raw = tomllib.loads(path.read_text(encoding="utf-8"))["categories"]
    return {
        name: re.compile(r"(?<![\w-])(?:" + "|".join(map(re.escape, words)) + r")(?:e?s)?(?![\w-])", re.IGNORECASE)
        for name, words in raw.items()
    }


def categorize(text: str) -> str:
    """Pick the category whose keywords appear most often.

    Args:
        text: Entry text.

    Returns:
        A category name, or "Other".

    Examples:
        >>> categorize("7 BREW drive-thru coffee shop opened")
        'Food and drink'
    """
    best, best_hits = OTHER, 0
    for name, pattern in load_categories().items():
        hits = len(pattern.findall(text))
        if hits > best_hits:
            best, best_hits = name, hits
    return best
