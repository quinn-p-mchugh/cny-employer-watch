"""Find dates in entry text and flag promises whose date has passed."""

from __future__ import annotations

import calendar
import re
from datetime import date, timedelta

MONTHS = {name.lower(): number for number, name in enumerate(calendar.month_name) if name}
"""Month name (lower case) to month number."""

SEASON_ENDS = {"spring": (6, 20), "summer": (9, 22), "fall": (12, 20), "autumn": (12, 20), "winter": (3, 20)}
SEASON_STARTS = {"spring": (3, 20), "summer": (6, 21), "fall": (9, 22), "autumn": (9, 22), "winter": (12, 21)}
"""Last (month, day) of each season; winter ends in the following year."""

FUTURE_CUES = re.compile(
    r"\b(will|plans? to|plans? on|planning to|is planning|expects? to|is expected to|slated to|"
    r"should|could|hopes to|targeted for|is closing|is looking to|by the end of)\b",
    re.IGNORECASE,
)
"""Wording that promises something in the future."""

REPORTED_SPEECH = re.compile(r"\b(was reported|was announced|had been|were reported)\b", re.IGNORECASE)
"""Sentences that recount old news, whose future tense is not a promise."""

DATE_PATTERN = re.compile(
    r"\b(?:(?P<month>" + "|".join(MONTHS) + r")\s+(?:(?P<day>\d{1,2}),\s+)?(?P<month_year>20\d\d)"
    r"|(?:(?:early|mid|late|the end of|end of)[\s-]+)?(?P<season>spring|summer|fall|autumn|winter)\s+"
    r"(?P<season_year>20\d\d)"
    r"|(?:(?:by|in|before|until)\s+(?:the end of\s+)?(?:mid-)?)(?P<year>20\d\d)\b)",
    re.IGNORECASE,
)
"""Dates like "June 22, 2026", "March 2025", "spring 2027", "by 2025"."""

_SENTENCE_BREAK = re.compile(r"(?<=[a-z0-9)][.!?])\s+(?=[A-Z])")


def period_end(match: re.Match[str]) -> date | None:
    """Return the last day of the period a `DATE_PATTERN` match names.

    "March 2025" ends on March 31, 2025; "spring 2027" on June 20, 2027;
    "by 2025" on December 31, 2025. A full date ends on itself.

    Args:
        match: A match from `DATE_PATTERN`.

    Returns:
        The end date, or None if the match is not a valid date.
    """
    try:
        if match.group("month_year"):
            year = int(match.group("month_year"))
            month = MONTHS[match.group("month").lower()]
            day = int(match.group("day")) if match.group("day") else calendar.monthrange(year, month)[1]
            return date(year, month, day)
        if match.group("season_year"):
            year = int(match.group("season_year"))
            season = match.group("season").lower()
            month, day = SEASON_ENDS[season]
            return date(year + (1 if season == "winter" else 0), month, day)
        if match.group("year"):
            return date(int(match.group("year")), 12, 31)
    except ValueError:
        return None
    return None


def earliest_date(when: str, end: str) -> str:
    """The first day a promised period could arrive, for "is it coming up soon?".

    A promise is stored by the end of its period, so "spring 2027" is not
    called late before June 20. To ask whether it may happen soon, its
    start counts instead.

    Args:
        when: The promise as written, such as "spring 2027" or "March 2027".
        end: Its stored end date, ISO.

    Returns:
        The ISO start date of the season or month, or `end` for anything else.

    Examples:
        >>> earliest_date("spring 2027", "2027-06-20")
        '2027-03-20'
        >>> earliest_date("winter 2027", "2028-03-20")
        '2027-12-21'
        >>> earliest_date("March 2027", "2027-03-31")
        '2027-03-01'
        >>> earliest_date("by the end of 2026", "2026-12-31")
        '2026-12-31'
    """
    match = DATE_PATTERN.search(when)
    if not match or not end:
        return end
    if match.group("season_year"):
        month, day = SEASON_STARTS[match.group("season").lower()]
        return date(int(match.group("season_year")), month, day).isoformat()
    if match.group("month_year") and not match.group("day"):
        return end[:8] + "01"
    return end


def split_sentences(text: str) -> list[str]:
    """Split text into sentences without breaking on initials like "M.".

    Args:
        text: Entry text.

    Returns:
        Sentences in order.
    """
    return [s.strip() for s in _SENTENCE_BREAK.split(text) if s.strip()]


def is_stale(sentence: str, as_of: date) -> bool:
    """Check whether a sentence promises something by a date already past.

    The sentence must contain future wording, and a past date must appear
    after that wording. Reported speech ("It was reported ... will hire")
    is ignored.

    Args:
        sentence: One sentence.
        as_of: The edition's update date.

    Returns:
        True if the promise is overdue.

    Examples:
        >>> is_stale("The bank will open four branches by 2025.", date(2026, 11, 23))
        True
    """
    if REPORTED_SPEECH.search(sentence):
        return False
    cue = FUTURE_CUES.search(sentence)
    if not cue:
        return False
    for match in DATE_PATTERN.finditer(sentence, cue.start()):
        end = period_end(match)
        if end and end < as_of:
            return True
    return False


_YEAR_ONLY = re.compile(r"\b(19[89]\d|20\d\d)\b")


def event_date(text: str) -> tuple[str, str]:
    """Find the first month-and-year date in an entry, past or future.

    Used to place layoffs and projects on a timeline. "June 22, 2026" gives
    that day; "October 2026" gives the last day of October.

    Args:
        text: Entry text.

    Returns:
        The ISO date and the date as printed, or ("", "") if none.

    Examples:
        >>> event_date("FULTON THERMAL CORP. laid off 32 workers on May 8, 2025, due to recent tariffs.")
        ('2025-05-08', 'May 8, 2025')
    """
    for match in DATE_PATTERN.finditer(text):
        if match.group("month_year"):
            end = period_end(match)
            if end:
                return end.isoformat(), match.group(0)
    return "", ""


def latest_year(text: str) -> int | None:
    """The most recent year an entry mentions, to spot old news still carried.

    Args:
        text: Entry text.

    Returns:
        The latest year from 1980 on, or None if no year is mentioned.

    Examples:
        >>> latest_year("As of September 22, 2022, 1,000 workers had been hired by Thanksgiving 2022.")
        2022
    """
    years = [int(y) for y in _YEAR_ONLY.findall(text)]
    return max(years) if years else None


def promised_date(text: str) -> tuple[str, str]:
    """Find the first date an entry promises something by.

    Uses the same rules as `is_stale`: future wording, then a date after it,
    outside reported speech. The date may be past or future.

    Args:
        text: Entry text.

    Returns:
        The period's last day as an ISO date and the date as printed, or
        ("", "") if no promise is found.

    Examples:
        >>> promised_date("Work began in 2024. The store will open in spring 2027.")
        ('2027-06-20', 'spring 2027')
    """
    for sentence in split_sentences(text):
        if REPORTED_SPEECH.search(sentence):
            continue
        cue = FUTURE_CUES.search(sentence)
        if not cue:
            continue
        for match in DATE_PATTERN.finditer(sentence, cue.start()):
            end = period_end(match)
            if end:
                return end.isoformat(), match.group(0)
    return "", ""


def stale_sentences(text: str, as_of: date) -> list[str]:
    """List an entry's sentences that promise a date already past.

    Args:
        text: Entry text.
        as_of: The edition's update date.

    Returns:
        Overdue sentences in order.
    """
    return [s for s in split_sentences(text) if is_stale(s, as_of)]


OVERDUE_GRACE_DAYS = 14
"""Days after a promised date before it counts as passed with no news (`[promises] grace_days`)."""


def is_overdue(due: str, as_of: str, grace_days: int = OVERDUE_GRACE_DAYS) -> bool:
    """Whether a promised date passed more than `grace_days` before the report.

    A date a few days before the report is usually just news the report
    has not caught up with yet, not a broken promise.

    Args:
        due: The promised date, ISO, or "".
        as_of: The report's date, ISO.
        grace_days: Days of grace after the promised date.

    Returns:
        True when the date is that far past.

    Examples:
        >>> is_overdue("2026-11-18", "2026-11-23"), is_overdue("2026-10-01", "2026-11-23")
        (False, True)
    """
    return bool(due) and due < (date.fromisoformat(as_of) - timedelta(days=grace_days)).isoformat()
