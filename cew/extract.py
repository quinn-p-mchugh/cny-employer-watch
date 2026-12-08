"""Pull facts out of one entry's text by pattern matching.

Every function here takes plain text and returns a value, so each can be
tested on a single sentence.
"""

from __future__ import annotations

import re
import tomllib
from functools import cache
from pathlib import Path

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
_CAPS_TOKEN = re.compile(r"^[A-Z0-9][A-Z0-9&.,’'\-]*$")

_UNION_PATTERNS = (
    re.compile(r"Teamsters Local \d+"),
    re.compile(r"Communications Workers of America(?: \(CWA\))?"),
    re.compile(r"\b(?:UAW|SEIU|IBEW|CSEA|AFSCME)\b(?: Local \d+)?"),
    re.compile(r"\b[A-Z][\w.&]*(?: [A-Z][\w.&]*)* Local \d+"),
)
_COUNTY_IN_PARENS = re.compile(r"\(([^()]*?)\b(" + "|".join(COUNTIES) + r")\s+C[a-z]*nty\)")
_COUNTY_PLAIN = re.compile(r"\b(" + "|".join(COUNTIES) + r")\s+County\b")
_NAME_WORD = r"[A-Z][\w.'’-]*"
_TOWN_BEFORE_COUNTY = re.compile(
    r"\b(?:in|of|at|near|to)\s+(?:downtown\s+|the\s+)?(?:(?i:town|village|city|hamlet)\s+of\s+)?"
    rf"({_NAME_WORD}(?:\s+{_NAME_WORD}){{0,3}})\s+\((?:[^()]*?\s)?({'|'.join(COUNTIES)})\s+C[a-z]*nty\)"
)
PLACES_CONFIG = Path(__file__).resolve().parents[1] / "config" / "places.toml"


@cache
def place_rules(path: Path = PLACES_CONFIG) -> tuple[frozenset[str], frozenset[str]]:
    """Read the words that rule out a place name, and names that are never towns.

    Args:
        path: The TOML file.

    Returns:
        (not_place_words, not_places). Counties are not in `not_places`:
        Oswego and Cortland are also cities.
    """
    raw = tomllib.loads(path.read_text(encoding="utf-8"))["places"]
    return frozenset(raw["not_place_words"]), frozenset(raw["not_places"])


@cache
def known_places(path: Path = PLACES_CONFIG) -> dict[str, str]:
    """Read the region's place names and the county each is in.

    Args:
        path: The TOML file.

    Returns:
        Place name to county, with "" for a place in more than one county.
    """
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    table = dict(raw.get("known_places", {}))
    shared = table.pop("both_counties", [])
    places = {name: county for county, names in table.items() for name in names}
    places.update(dict.fromkeys(shared, ""))
    return places


@cache
def landmarks(path: Path = PLACES_CONFIG) -> dict[str, str]:
    """Read named sites and the town each is in.

    Args:
        path: The TOML file.

    Returns:
        Site name to town.
    """
    return dict(tomllib.loads(path.read_text(encoding="utf-8")).get("landmarks", {}))


@cache
def _known_place_pattern() -> re.Pattern[str]:
    """Match a known place after "in", "of", "at", or "near", not followed by another name.

    Returns:
        The compiled pattern; group 1 is the place.
    """
    names = "|".join(re.escape(n) for n in sorted(known_places(), key=len, reverse=True))
    return re.compile(
        r"\b(?:in|of|at|near)\s+(?:the\s+|downtown\s+)?(?:(?i:town|village|city|hamlet)\s+of\s+)?"
        rf"({names})(?=['’]s\b|[^\w\s'’]|\s+[a-z]|\s*$)"
    )


def town_county(town: str) -> str:
    """The county a known town is in.

    Args:
        town: A place name.

    Returns:
        The county, or "" if the place is unknown or spans counties.

    Examples:
        >>> town_county("Clay")
        'Onondaga'
        >>> town_county("Bridgeport")
        ''
    """
    return known_places().get(town, "")


_STREET_TYPE = (
    r"(?:Street|St\.|Road|Rd\.|Avenue|Ave\.|Boulevard|Blvd\.|Drive|Dr\.|Lane|Ln\.|Parkway|Pkwy\.?|Way|"
    r"Place|Pl\.|Court|Ct\.|Circle|Highway|Hwy\.?|Turnpike|Plaza|Terrace|Trail|Pike|Row|Square)"
)
_ADDRESS = re.compile(
    r"\b\d{1,6}[A-Z]?(?:-\d+)?(?:\s+(?:and|&)\s+\d{1,6}[A-Z]?)?\s+"
    r"(?:(?:NYS|NY|State|US|U\.S\.)\s+(?:Route\s+)?\d+[A-Z]?|Route\s+\d+[A-Z]?"
    rf"|(?:[NSEW]\.?\s+)?(?:[A-Z0-9][\w.'’-]*\s+){{0,4}}?{_STREET_TYPE})"
    r"(?:\s+(?:East|West|North|South|Extension))?(?![\w])"
)


def normalize(text: str) -> str:
    """Straighten curly quotes and collapse whitespace.

    Args:
        text: Raw text.

    Returns:
        Normalized text.
    """
    text = text.replace("’", "'").replace("“", '"').replace("”", '"')
    return re.sub(r"\s+", " ", text).strip()


SCALES = {"hundred": 100, "thousand": 1_000, "million": 1_000_000, "billion": 1_000_000_000}
"""Number words that multiply what comes before them."""

_SMALL_NUMBERS = {**{w: n for n, w in enumerate(_ONES)}, **_TENS}
_MULTIPLY_CURRENT = {"dozen": 12, "hundred": 100}
"""Words that multiply only the number just before them ("two hundred thousand")."""

NUMBER_WORDS = frozenset({*_SMALL_NUMBERS, *SCALES, "dozen"})
"""Every word `words_to_number` understands, besides "a" and "and"."""


def words_to_number(words: list[str]) -> int | None:
    """Convert English number words to an int.

    Handles "eight", "forty-nine", "one hundred twenty-five", "two
    thousand", "a dozen", and "three million". Hyphens may be split out as
    separate words or left in.

    Args:
        words: The words in order.

    Returns:
        The number, or None if any word is not a number word.

    Examples:
        >>> words_to_number(["one", "hundred", "and", "twenty-five"])
        125
        >>> words_to_number(["a", "dozen"])
        12
    """
    parts = [p for w in words for p in w.lower().replace("-", " ").split()]
    if not parts or not any(p in NUMBER_WORDS for p in parts):
        return None
    total = current = 0
    for i, part in enumerate(parts):
        if part in _SMALL_NUMBERS:
            current += _SMALL_NUMBERS[part]
        elif part in _MULTIPLY_CURRENT:
            current = (current or 1) * _MULTIPLY_CURRENT[part]
        elif part in SCALES:
            total, current = total + (current or 1) * SCALES[part], 0
        elif not (part == "and" and i) and not (part == "a" and i == 0):
            return None
    return total + current


def word_to_int(token: str) -> int | None:
    """Convert a numeral or a single number word to an int.

    Args:
        token: For example "45", "1,300", "eight", or "forty-nine".

    Returns:
        The number, or None if the token is not a number.

    Examples:
        >>> word_to_int("forty-nine")
        49
    """
    t = token.lower().replace(",", "")
    if t.isdigit():
        return int(t)
    return words_to_number([t])


def _letters(token: str) -> str:
    """Return only the ASCII letters in a token.

    Args:
        token: A word as printed.

    Returns:
        The letters.
    """
    return re.sub(r"[^A-Za-z]", "", token)


def _is_caps(token: str) -> bool:
    """Check whether a token can be part of an upper-case company name.

    Args:
        token: A word as printed.

    Returns:
        True if it is upper case or a joining symbol.
    """
    if token == "&":
        return True
    if not _CAPS_TOKEN.match(token):
        return False
    letters = _letters(token)
    return letters == "" or letters.isupper()


def _trim_run(run: list[str], at_sentence_start: bool) -> list[str]:
    """Strip leading clause-ending numbers ("18," "2026,"), dangling "&", and a sentence-initial "A".

    Args:
        run: Upper-case words in a row.
        at_sentence_start: Whether the run starts a sentence.

    Returns:
        The trimmed words.
    """
    while run and _letters(run[0]) == "" and (run[0].endswith(",") or run[0] == "&"):
        run.pop(0)
    while run and run[-1] == "&":
        run.pop()
    if at_sentence_start and len(run) > 1 and run[0] == SENTENCE_START_ARTICLE:
        run.pop(0)
    return run


def _is_name(name: str, run_length: int) -> bool:
    """Decide whether a trimmed upper-case run is a company name.

    Args:
        name: The trimmed run, joined.
        run_length: How many words it has.

    Returns:
        True if it reads as a company name.
    """
    if not name or len(_letters(name)) < MIN_NAME_LETTERS:
        return False
    if name.strip(".,") in NOT_COMPANY_NAMES:
        return False
    return not (run_length == 1 and name.split(" ")[0].strip(".,") in NOT_COMPANY_NAMES)


NAMES_CONFIG = Path(__file__).resolve().parents[1] / "config" / "names.toml"


@cache
def name_corrections(path: Path = NAMES_CONFIG) -> dict[str, str]:
    """Read the company name corrections.

    Args:
        path: The TOML file.

    Returns:
        Name as found to name to show, with keys using straight apostrophes.
    """
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return {k.replace("’", "'"): v for k, v in raw.get("corrections", {}).items()}


def tidy_name(name: str) -> str:
    """Apply a correction from `config/names.toml`, if there is one.

    Args:
        name: Company name as found.

    Returns:
        The name to use.

    Examples:
        >>> tidy_name("LOCKHEED MARTIN’S")
        'Lockheed Martin'
        >>> tidy_name("TRADER JOE’S")
        'TRADER JOE’S'
    """
    return name_corrections().get(name.replace("’", "'"), name)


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


def find_town(text: str, county: str = "") -> str:
    """Find the town, village, or city an entry is in.

    DOL usually writes "in Cicero (Onondaga County)". When it does not,
    a place from `config/places.toml` is used ("in Clay", "in the town of
    Manlius"), then a named site's town ("the Camillus Commons plaza"),
    then the first place name spaCy finds.

    Args:
        text: Entry text.
        county: The entry's county. When given, only "(County)" mentions
            of that county are used, so the town and county agree.

    Returns:
        The place name, or "" if none is found.

    Examples:
        >>> find_town("at 5671 Circle Drive East in Cicero (Onondaga County) on")
        'Cicero'
        >>> find_town("in downtown Syracuse (Onondaga County)")
        'Syracuse'
        >>> find_town("in Onondaga County at 7526 Morgan Road in Clay.")
        'Clay'
        >>> find_town("students in the Fulton City School District (Oswego County).")
        ''
    """
    for match in _TOWN_BEFORE_COUNTY.finditer(text):
        if county and match.group(2) != county:
            continue
        place = clean_place(match.group(1))
        if place:
            return place
    for match in _known_place_pattern().finditer(text):
        if not county or town_county(match.group(1)) in (county, ""):
            return match.group(1)
    for site, town in landmarks().items():
        if site in text and (not county or town_county(town) in (county, "")):
            return town
    from cew.nlp import parse  # spaCy loads slowly; only load it when needed

    places = (clean_place(e.text) for e in parse(text).ents if e.label_ == "GPE")
    return next((p for p in places if p), "")


def clean_place(name: str) -> str:
    """Tidy a candidate place name, or reject it.

    Args:
        name: Words that may name a town.

    Returns:
        The name without "the", "downtown", or a possessive, or "" if it
        names a building, office, or region (see `config/places.toml`).

    Examples:
        >>> clean_place("Syracuse's")
        'Syracuse'
        >>> clean_place("the Hills Building")
        ''
    """
    bad_words, not_places = place_rules()
    name = re.sub(r"^(?:the\s+|downtown\s+|(?:town|village|city|hamlet)\s+of\s+)+", "", name, flags=re.IGNORECASE)
    name = re.sub(r"['’]s$", "", name)
    if name in not_places or name.isupper() or set(name.split()) & bad_words:
        return ""
    return name


def find_addresses(text: str) -> list[str]:
    """Find street addresses.

    Args:
        text: Entry text.

    Returns:
        Addresses as printed, in order, without repeats.

    Examples:
        >>> find_addresses("at 4124 NYS 31 in Clay and at 2410 Erie Blvd. East in Syracuse")
        ['4124 NYS 31', '2410 Erie Blvd. East']
    """
    return list(dict.fromkeys(m.group(0) for m in _ADDRESS.finditer(text)))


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
