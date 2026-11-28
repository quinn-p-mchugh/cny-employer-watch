"""Compare two editions entry by entry."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from cew.models import Edition


@dataclass
class Comparison:
    """How one edition differs from the previous one.

    Attributes:
        baseline: True when there is no previous edition.
        added: Keys new in this edition.
        removed: Keys gone since the previous edition.
        changed: Keys whose text changed.
        moved: Keys whose section changed.
    """

    baseline: bool
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    moved: list[str] = field(default_factory=list)


def same_text(a: str, b: str) -> bool:
    """Compare two texts, ignoring whitespace differences.

    Args:
        a: First text.
        b: Second text.

    Returns:
        True if the texts match.
    """
    return re.sub(r"\s+", " ", a).strip() == re.sub(r"\s+", " ", b).strip()


def compare_editions(previous: Edition | None, current: Edition) -> Comparison:
    """Match entries by key and classify each difference.

    Args:
        previous: The earlier edition, or None for the first edition.
        current: The edition to describe.

    Returns:
        The comparison. Lists keep the current edition's reading order
        (removed keys keep the previous edition's order).
    """
    if previous is None:
        return Comparison(baseline=True, added=[e.key for e in current.entries])
    old = previous.by_key()
    new = current.by_key()
    return Comparison(
        baseline=False,
        added=[k for k in new if k not in old],
        removed=[k for k in old if k not in new],
        changed=[k for k in new if k in old and not same_text(old[k].text, new[k].text)],
        moved=[k for k in new if k in old and old[k].section is not new[k].section],
    )
