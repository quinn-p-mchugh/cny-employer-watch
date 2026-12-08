"""Helpers that turn parsed data into plain, readable English.

DOL prints company names in capitals and the pipeline stores ISO dates.
Readers should see "Trader Joe's" and "November 23, 2026". Names the
automatic rules get wrong (FedEx, McFarland Johnson) are fixed in
`config/names.toml`; a name written there in mixed case is used as is.
"""

from __future__ import annotations

import calendar
import re
import tomllib
from datetime import date
from functools import cache
from pathlib import Path

from cew.extract import NAMES_CONFIG
from cew.models import Entry

SMALL_WORDS = frozenset({"a", "an", "and", "at", "by", "for", "in", "of", "on", "or", "the", "to"})
"""Words kept lower case inside a name ("Laboratory Alliance of Central New York")."""

ABBREVIATIONS = {"INC": "Inc", "CORP": "Corp", "CO": "Co", "COS": "Cos", "LTD": "Ltd", "ST": "St"}
"""Business abbreviations written in title case ("SRC, Inc.")."""

VOWELS = frozenset("AEIOU")

_WORD = re.compile(r"[A-Za-z][A-Za-z’'.]*")


@cache
def known_acronyms(path: Path = NAMES_CONFIG) -> frozenset[str]:
    """Acronyms that contain a vowel and so need listing, such as "JMA".

    Args:
        path: `config/names.toml`.

    Returns:
        The acronyms, in capitals.
    """
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return frozenset(a.upper() for a in raw.get("acronyms", {}).get("keep", []))


def _title_word(word: str, first: bool) -> str:
    """Title-case one word of an all-caps name.

    Args:
        word: The word.
        first: Whether it starts the name.

    Returns:
        The word in title case.
    """
    core = word.rstrip(".,")
    tail = word[len(core) :]
    letters = re.sub(r"[^A-Za-z]", "", core)
    if core.upper() in ABBREVIATIONS:
        return ABBREVIATIONS[core.upper()] + tail
    if not first and core.lower() in SMALL_WORDS:
        return core.lower() + tail
    initials = re.fullmatch(r"(?:[A-Z]\.)*[A-Z]", core) is not None  # M, N.A
    if initials or core.upper() in known_acronyms() or not set(letters.upper()) & VOWELS:
        return word  # an initial or acronym: M., N.A., JMA, SRC, TTM, LLC
    return "-".join(part[:1].upper() + part[1:].lower() for part in core.split("-")) + tail


def display_name(name: str) -> str:
    """Write a company name the way readers expect to see it.

    Names already in mixed case (set in `config/names.toml`) are kept.

    Args:
        name: The name as stored.

    Returns:
        The name in normal capitalization.

    Examples:
        >>> display_name("TRADER JOE’S")
        'Trader Joe’s'
        >>> display_name("SRC, INC.")
        'SRC, Inc.'
        >>> display_name("LABORATORY ALLIANCE OF CENTRAL NEW YORK, LLC")
        'Laboratory Alliance of Central New York, LLC'
        >>> display_name("COMMUNITY BANK, N.A.")
        'Community Bank, N.A.'
        >>> display_name("FedEx")
        'FedEx'
    """
    if name != name.upper():
        return name
    words = name.split(" ")
    return " ".join(_title_word(w, i == 0) for i, w in enumerate(words))


def readable_text(text: str, entry: Entry) -> str:
    """Replace the entry's all-caps company name in its text with the readable name.

    Args:
        text: Text from the entry.
        entry: The entry.

    Returns:
        The text, with "TRADER JOE'S" written as "Trader Joe's".
    """
    shown = display_name(entry.company)
    for printed in sorted({entry.name_as_printed, entry.company} - {""}, key=len, reverse=True):
        # A correction may drop a possessive ("LOCKHEED MARTIN'S" -> "LOCKHEED MARTIN");
        # in the report's sentence it is still a possessive ("Lockheed Martin's plant").
        possessive = printed.upper().endswith(("'S", "’S")) and not entry.company.upper().endswith(("'S", "’S"))
        replacement = shown + "'s" if possessive else shown
        for variant in {printed, printed.replace("’", "'"), printed.replace("'", "’")}:
            text = text.replace(variant, replacement)
    return text


_FULL_MONTH = re.compile(r"\b(" + "|".join(m for m in calendar.month_name if m) + r")(?= \d)")


def short_months(text: str) -> str:
    """Abbreviate month names that start a date, for charts, where space is short.

    Only a month followed by a day or year changes ("October 1, 2026",
    "October 2026"); "May" as a word, seasons, and other text stay.

    Args:
        text: Chart text.

    Returns:
        The text with "Oct 1, 2026" for "October 1, 2026".

    Examples:
        >>> short_months("Layoffs: September 10, 2026 · may close in March 2027")
        'Layoffs: Sep 10, 2026 · may close in Mar 2027'
    """
    return _FULL_MONTH.sub(lambda m: m.group(1)[:3], text)


def long_date(iso: str) -> str:
    """Write an ISO date in words.

    Args:
        iso: A date such as "2026-11-23".

    Returns:
        For example "November 23, 2026".

    Examples:
        >>> long_date("2026-11-23")
        'November 23, 2026'
    """
    d = date.fromisoformat(iso)
    return f"{calendar.month_name[d.month]} {d.day}, {d.year}"


def join_words(items: list[str], last: str = "and") -> str:
    """Join phrases as a reader would, with the Oxford comma: "a", "a and b", "a, b, and c".

    Args:
        items: The phrases.
        last: The word before the final phrase.

    Returns:
        The joined text.

    Examples:
        >>> join_words(["jobs", "pay", "dates"])
        'jobs, pay, and dates'
        >>> join_words(["jobs", "pay"])
        'jobs and pay'
    """
    items = [i for i in items if i]
    if len(items) <= 2:
        return f" {last} ".join(items)
    return ", ".join(items[:-1]) + f", {last} " + items[-1]


ADDED_PAY = ("an additional", "additional", "another", "an extra", "extra")
"""Qualifiers that mark a pay figure as a premium on top of base pay."""


def pay_phrase(entry: Entry, limit: int = 2) -> str:
    """The entry's pay as a phrase, with premiums added rather than offered as an alternative.

    Base rates are alternatives ("$17 an hour or $40,000 a year"); a rate
    the report gives as "an additional $10 an hour" comes on top of them.

    Args:
        entry: An entry with wage facts.
        limit: The most base rates to list.

    Returns:
        For example "pay of $18 to $21 an hour, plus an additional $10 an
        hour", or "" when no pay is stated.
    """
    wages = entry.facts_of("wage")
    base = [f.phrase for f in wages if f.qualifier.lower() not in ADDED_PAY][:limit]
    added = [f.phrase for f in wages if f.qualifier.lower() in ADDED_PAY][:1]
    if not base:
        return join_words(added)
    return "pay of " + join_words(base, "or") + "".join(f", plus {a}" for a in added)


def place_phrase(entry: Entry) -> str:
    """Where an entry is, for a sentence: " in Cicero", " in Oswego County", or "".

    Args:
        entry: An entry.

    Returns:
        The phrase, with a leading space.
    """
    if entry.town:
        return f" in {entry.town}"
    if entry.county:
        return f" in {entry.county} County"
    return ""


def bold_name(sentence: str, entry: Entry) -> str:
    """Bold the company's name in a sentence, or lead with it if it is missing.

    Args:
        sentence: A readable sentence about the entry.
        entry: The entry.

    Returns:
        Markdown.
    """
    shown = display_name(entry.company)
    if shown in sentence:
        return sentence.replace(shown, f"**{shown}**", 1)
    return f"**{shown}**: {sentence}"


def entry_anchor(entry: Entry) -> str:
    """The id of an item's line on its report page, so other pages can link to it.

    Keys are unique within a report, so the id is too.

    Args:
        entry: An item.

    Returns:
        For example "entry-ttm-technologies".

    Examples:
        >>> from cew.models import Entry, Section
        >>> entry_anchor(Entry("TRADER JOE", "TRADER JOE'S", Section.EXPANSIONS, ""))
        'entry-trader-joe'
    """
    return "entry-" + re.sub(r"[^a-z0-9]+", "-", entry.key.lower()).strip("-")


REASON_STARTERS = ("due to ", "because of ", "as a result of ", "citing ", "amid ", "in response to ")
"""Words that introduce a reason and read badly after "Reason given:"."""


def reason_phrase(reason: str) -> str:
    """A reason without its starter words, for "Reason given: ...".

    Args:
        reason: A reason as the report gives it.

    Returns:
        The reason, without its starter.

    Examples:
        >>> reason_phrase("due to recent tariffs")
        'recent tariffs'
    """
    for starter in REASON_STARTERS:
        if reason.lower().startswith(starter):
            return reason[len(starter) :]
    return reason


def linked(text: str, url: str) -> str:
    """Text as a Markdown link when there is an address.

    Args:
        text: The link text.
        url: The address, or "" for no link.

    Returns:
        Markdown.

    Examples:
        >>> linked("Acme", "acme.html"), linked("Acme", "")
        ('[Acme](acme.html)', 'Acme')
    """
    return f"[{text}]({url})" if url else text


def where(entry: Entry) -> str:
    """The entry's town, or "X County", or "".

    Args:
        entry: An entry.

    Returns:
        The place.
    """
    if entry.town:
        return entry.town
    return f"{entry.county} County" if entry.county else ""


def name_and_place(entry: Entry, url: str = "") -> str:
    """The business and its town, bold, the name linked to its page: "**[Carvana](...) (Cicero)**".

    Args:
        entry: An entry.
        url: Its company page, or "" for no link.

    Returns:
        Markdown.
    """
    place = f" ({where(entry)})" if where(entry) else ""
    return f"**{linked(display_name(entry.company), url)}{place}**"
