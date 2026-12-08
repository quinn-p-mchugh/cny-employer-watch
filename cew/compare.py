"""Compare two editions entry by entry.

Entries are matched in three passes, so a reworded company name or a
reordered pair of same-name entries is reported as "changed" rather than
as one removal plus one addition:

1. Same key and same text.
2. Same company (key without its " #2" suffix), most similar text first.
3. Different company name but nearly the same text (a rename).
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field

from cew.changes import deltas
from cew.models import Edition, Entry

RENAME_MIN_SIMILARITY = 0.6
"""Texts at least this similar (0 to 1) count as the same entry under a new name."""

_DUPLICATE_SUFFIX = re.compile(r" #\d+$")


@dataclass
class Comparison:
    """How one edition differs from the previous one.

    Attributes:
        baseline: True when there is no previous edition.
        added: Current keys with no match in the previous edition.
        removed: Previous keys with no match in the current edition.
        changed: Current keys whose text changed, for any reason.
        updated: Current keys where a fact changed (stage, promised date,
            jobs, workers affected, pay, dollar figure, WARN notice or
            section; see `cew.changes.deltas`). Every count of "updated"
            businesses, in the newsletter, report, charts, table, and feed,
            comes from this list.
        reworded: Current keys whose text changed but no fact did.
        moved: Current keys whose section changed.
        renamed: Current keys matched to a previous entry with another key.
        matches: Current key to the matching previous key, for every match.
    """

    baseline: bool
    added: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    changed: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    reworded: list[str] = field(default_factory=list)
    moved: list[str] = field(default_factory=list)
    renamed: list[str] = field(default_factory=list)
    matches: dict[str, str] = field(default_factory=dict)


def normalize_space(text: str) -> str:
    """Collapse runs of whitespace.

    Args:
        text: Any text.

    Returns:
        The text with single spaces and no outer whitespace.
    """
    return re.sub(r"\s+", " ", text).strip()


def same_text(a: str, b: str) -> bool:
    """Compare two texts, ignoring whitespace differences.

    Args:
        a: First text.
        b: Second text.

    Returns:
        True if the texts match.
    """
    return normalize_space(a) == normalize_space(b)


def similarity(a: str, b: str) -> float:
    """Score how alike two texts are, word by word.

    Args:
        a: First text.
        b: Second text.

    Returns:
        A ratio from 0 (nothing shared) to 1 (identical).

    Examples:
        >>> similarity("opens in 2026", "opens in 2027")
        0.6666666666666666
    """
    return difflib.SequenceMatcher(a=a.split(), b=b.split(), autojunk=False).ratio()


def base_key(key: str) -> str:
    """Drop the " #2" suffix that `unique_key` adds to repeated names.

    Args:
        key: An entry key.

    Returns:
        The company part of the key.

    Examples:
        >>> base_key("DUNKIN #2")
        'DUNKIN'
    """
    return _DUPLICATE_SUFFIX.sub("", key)


def _greedy_pairs(candidates: list[tuple[float, str, str]], matches: dict[str, str]) -> None:
    """Accept candidate (score, new, old) pairs best first, each key used once.

    Args:
        candidates: (score, new key, old key), any order.
        matches: New key to old key; updated in place.
    """
    used_old = set(matches.values())
    for _, new_key, old_key in sorted(candidates, reverse=True):
        if new_key not in matches and old_key not in used_old:
            matches[new_key] = old_key
            used_old.add(old_key)


def other_site(new: Entry, old: Entry) -> bool:
    """Whether two entries name different towns, so they describe different sites.

    A chain's second location, or a project that moved, is a new entry
    and a dropped one, not an update: "Chick-fil-A, approved in DeWitt"
    then "Chick-fil-A, proposed in Fairmount" is two restaurants.

    Args:
        new: An entry in the current edition.
        old: An entry in the previous edition.

    Returns:
        True when both name a town and the towns differ.

    Examples:
        >>> from cew.models import Entry, Section
        >>> a = Entry("A", "A", Section.EXPANSIONS, "", town="DeWitt")
        >>> other_site(a, Entry("A", "A", Section.EXPANSIONS, "", town="Fairmount")), other_site(a, a)
        (True, False)
    """
    return bool(new.town and old.town and new.town != old.town)


def match_entries(old: list[Entry], new: list[Entry]) -> dict[str, str]:
    """Pair current entries with previous ones.

    Args:
        old: Previous edition's entries.
        new: Current edition's entries.

    Returns:
        Current key to previous key, for every entry that has a match.
    """
    old_by_key = {e.key: e for e in old}
    matches = {e.key: e.key for e in new if e.key in old_by_key and same_text(e.text, old_by_key[e.key].text)}

    def unmatched() -> tuple[list[Entry], list[Entry]]:
        """The entries not matched yet.

        Returns:
            (new entries, old entries) without a match.
        """
        used = set(matches.values())
        return [e for e in new if e.key not in matches], [e for e in old if e.key not in used]

    rest_new, rest_old = unmatched()
    same_company = [
        (n, o) for n in rest_new for o in rest_old if base_key(n.key) == base_key(o.key) and not other_site(n, o)
    ]
    _greedy_pairs([(similarity(n.text, o.text), n.key, o.key) for n, o in same_company], matches)
    rest_new, rest_old = unmatched()
    scored = [(similarity(n.text, o.text), n.key, o.key) for n in rest_new for o in rest_old if not other_site(n, o)]
    _greedy_pairs([c for c in scored if c[0] >= RENAME_MIN_SIMILARITY], matches)
    return matches


def compare_editions(previous: Edition | None, current: Edition) -> Comparison:
    """Match entries and classify each difference.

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
    matches = match_entries(previous.entries, current.entries)
    matched_old = set(matches.values())
    pairs = [(e, old[matches[e.key]]) for e in current.entries if e.key in matches]
    changed = [n.key for n, o in pairs if not same_text(n.text, o.text)]
    updated = [n.key for n, o in pairs if deltas(o, n)]
    updated_keys = set(updated)
    return Comparison(
        baseline=False,
        added=[e.key for e in current.entries if e.key not in matches],
        removed=[e.key for e in previous.entries if e.key not in matched_old],
        changed=changed,
        updated=updated,
        reworded=[k for k in changed if k not in updated_keys],
        moved=[n.key for n, o in pairs if n.section is not o.section],
        renamed=[n.key for n, o in pairs if n.key != o.key],
        matches=matches,
    )
