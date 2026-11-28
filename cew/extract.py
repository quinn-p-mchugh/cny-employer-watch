"""Pull facts out of one entry's text by pattern matching.

Every function here takes plain text and returns a value, so each can be
tested on a single sentence.
"""

from __future__ import annotations

import re

COUNTIES = ("Cayuga", "Cortland", "Madison", "Onondaga", "Oswego")
"""Counties in DOL's Central New York region."""

NOT_COMPANY_NAMES = frozenset({
    "WARN", "LLC", "CNY", "CWA", "U.S.", "EDA", "OCC", "CMI", "OCIDA", "ULTRA",
    "N.A.", "II", "III", "NY", "NYS", "USA", "AI", "CEO", "CAD",
})  # fmt: skip
"""Upper-case tokens that are acronyms, not company names, when they come first."""

SENTENCE_START_ARTICLE = "A"
"""At the start of a sentence, the article "a" looks like an upper-case word.

DOL writes "A CHICK-FIL-A restaurant ...", so a leading "A" is dropped only
there. Mid-sentence, a capital "A" is part of a name and is kept, as are
"AN" and "THE" ("THE PINK TELEGRAM"). A real name that starts with "A " at
the very start of a sentence would lose its "A"; that only affects how the
name is shown."""

MIN_NAME_LETTERS = 3
"""A company name needs at least this many letters."""

_ONES = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen "
    "fourteen fifteen sixteen seventeen eighteen nineteen"
).split()
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}
_NUMBER = (
    r"(\d[\d,]*|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:-[a-z]+)?|" + "|".join(_ONES[1:]) + ")"
)

_CAPS_TOKEN = re.compile(r"^[A-Z0-9][A-Z0-9&.,’'\-]*$")

_WORKERS_PATTERNS = (
    re.compile(r"(?:lay off|laid off|layoffs? of)\s+" + _NUMBER),
    re.compile(
        r"(?:a total of\s+)?" + _NUMBER + r"\s+(?:of its\s+)?(?:local\s+)?(?:workers|employees|people)\s+"
        r"(?:will be|are|were|is)\s+(?:impacted|affected)"
    ),
    re.compile(r"transfer\s+" + _NUMBER + r"\s+of its"),
    re.compile(r"employed\s+(?:around|about|approximately)?\s*" + _NUMBER + r"\s+(?:workers|people|employees)"),
)
_JOBS_RE = re.compile(
    r"(?:(?:at least|about|around|more than|over|up to|an additional|another|nearly)\s+)?"
    r"\d[\d,]*(?:\s+to\s+\d[\d,]*)?\s+"
    r"(?:(?:new|full-time|part-time|local|permanent|construction|direct|spin-off|more|additional|"
    r"skilled-trade|high-paying|existing)\s+)*"
    r"(?:jobs|workers|employees|people|positions|staff(?: members)?)\b",
    re.IGNORECASE,
)
_MONEY_RE = re.compile(r"\$\d[\d,.]*(?:\s+(?:million|billion))?", re.IGNORECASE)
_WAGE_RE = re.compile(r"\$\d[\d,.]*(?:\s+to\s+\$\d[\d,.]*)?\s+(?:an hour|a year|per hour|per year)", re.IGNORECASE)
_UNION_PATTERNS = (
    re.compile(r"Teamsters Local \d+"),
    re.compile(r"Communications Workers of America(?: \(CWA\))?"),
    re.compile(r"\b(?:UAW|SEIU|IBEW|CSEA|AFSCME)\b(?: Local \d+)?"),
    re.compile(r"\b[A-Z][\w.&]*(?: [A-Z][\w.&]*)* Local \d+"),
)
_COUNTY_IN_PARENS = re.compile(r"\(([^()]*?)\b(" + "|".join(COUNTIES) + r")\s+C[a-z]*nty\)")
_COUNTY_PLAIN = re.compile(r"\b(" + "|".join(COUNTIES) + r")\s+County\b")


def normalize(text: str) -> str:
    """Straighten curly quotes and collapse whitespace.

    Args:
        text: Raw text.

    Returns:
        Normalized text.
    """
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip()


def word_to_int(token: str) -> int | None:
    """Convert a numeral or an English number word (to 99) to an int.

    Args:
        token: For example "45", "1,300", "eight" or "forty-nine".

    Returns:
        The number, or None if the token is not a number.

    Examples:
        >>> word_to_int("forty-nine")
        49
    """
    t = token.lower().replace(",", "")
    if t.isdigit():
        return int(t)
    if t in _ONES:
        return _ONES.index(t)
    if t in _TENS:
        return _TENS[t]
    tens, _, ones = t.partition("-")
    if tens in _TENS and ones in _ONES and 0 < _ONES.index(ones) < 10:
        return _TENS[tens] + _ONES.index(ones)
    return None


def _letters(token: str) -> str:
    """Return only the ASCII letters in a token."""
    return re.sub(r"[^A-Za-z]", "", token)


def _is_caps(token: str) -> bool:
    """Check whether a token can be part of an upper-case company name."""
    if token == "&":
        return True
    if not _CAPS_TOKEN.match(token):
        return False
    letters = _letters(token)
    return letters == "" or letters.isupper()


def _trim_run(run: list[str], at_sentence_start: bool) -> list[str]:
    """Strip leading clause-ending numbers ("18," "2026,"), dangling "&" and a sentence-initial "A"."""
    while run and _letters(run[0]) == "" and (run[0].endswith(",") or run[0] == "&"):
        run.pop(0)
    while run and run[-1] == "&":
        run.pop()
    if at_sentence_start and len(run) > 1 and run[0] == SENTENCE_START_ARTICLE:
        run.pop(0)
    return run


def _is_name(name: str, run_length: int) -> bool:
    """Decide whether a trimmed upper-case run is a company name."""
    if not name or len(_letters(name)) < MIN_NAME_LETTERS:
        return False
    if name.strip(".,") in NOT_COMPANY_NAMES:
        return False
    return not (run_length == 1 and name.split(" ")[0].strip(".,") in NOT_COMPANY_NAMES)


def find_company(text: str) -> str:
    """Find the first upper-case company name in an entry.

    DOL prints company names in capitals. This returns the first run of
    upper-case tokens that looks like a name, skipping dates and acronyms.

    Args:
        text: Entry text.

    Returns:
        The name as printed, or "" if none is found.

    Examples:
        >>> find_company("On August 18, 2026, defense contractor SAAB opened")
        'SAAB'
        >>> find_company("M. LEMP JEWELERS jewelry store")
        'M. LEMP JEWELERS'
    """
    tokens = text.split()
    i = 0
    while i < len(tokens):
        if not _is_caps(tokens[i]):
            i += 1
            continue
        j = i
        while j < len(tokens) and _is_caps(tokens[j]):
            j += 1
        at_sentence_start = i == 0 or tokens[i - 1].endswith((".", "!", "?"))
        run = _trim_run(tokens[i:j], at_sentence_start)
        name = " ".join(run).strip(" ,")
        if _is_name(name, len(run)):
            return name
        i = j
    return ""


def company_key(name: str) -> str:
    """Make a stable matching key from a company name.

    Args:
        name: Company name as printed.

    Returns:
        Upper-case key without punctuation or possessives.

    Examples:
        >>> company_key("TRADER JOE’S")
        'TRADER JOE'
    """
    key = normalize(name).upper()
    key = re.sub(r"'S\b", "", key)
    key = re.sub(r"[^A-Z0-9& ]", " ", key)
    return re.sub(r"\s+", " ", key).strip()


def find_county(text: str) -> str:
    """Find the first county named in an entry.

    Prefers the "(Onondaga County)" form and tolerates misspellings such
    as "Cunty".

    Args:
        text: Entry text.

    Returns:
        The county name, or "" if none is stated.
    """
    match = _COUNTY_IN_PARENS.search(text)
    if match:
        return match.group(2)
    match = _COUNTY_PLAIN.search(text)
    return match.group(1) if match else ""


def find_workers_affected(text: str) -> int | None:
    """Find the number of workers a layoff or closing affects.

    Patterns are tried in order of reliability: "laid off N", "N workers
    will be impacted", "transfer N of its jobs", "employed N people".

    Args:
        text: Entry text.

    Returns:
        The stated number, or None if no pattern matches.

    Examples:
        >>> find_workers_affected("Forty-nine workers will be impacted")
        49
    """
    lower = text.lower()
    for pattern in _WORKERS_PATTERNS:
        match = pattern.search(lower)
        if match:
            number = word_to_int(match.group(1))
            if number is not None:
                return number
    return None


def find_job_mentions(text: str) -> list[str]:
    """Find phrases that mention numbers of jobs, workers or people.

    Args:
        text: Entry text.

    Returns:
        Matching phrases in order, for example "400 new jobs".
    """
    return [normalize(m.group(0)) for m in _JOBS_RE.finditer(text)]


def find_money_mentions(text: str) -> list[str]:
    """Find dollar amounts.

    Args:
        text: Entry text.

    Returns:
        Matching amounts in order, for example "$13 million".
    """
    return [m.group(0) for m in _MONEY_RE.finditer(text)]


def find_wage_mentions(text: str) -> list[str]:
    """Find pay rates.

    Args:
        text: Entry text.

    Returns:
        Matching rates in order, for example "$17 to $35 an hour".
    """
    return [m.group(0) for m in _WAGE_RE.finditer(text)]


def has_warn_notice(text: str) -> bool:
    """Check whether an entry mentions a WARN notice.

    Args:
        text: Entry text.

    Returns:
        True if "WARN notice" appears.
    """
    return "WARN notice" in text


def find_union(text: str) -> str:
    """Find the union named in an entry.

    Args:
        text: Entry text.

    Returns:
        The union name, for example "Teamsters Local 1149", or "".
    """
    for pattern in _UNION_PATTERNS:
        match = pattern.search(text)
        if match:
            return match.group(0)
    return ""
