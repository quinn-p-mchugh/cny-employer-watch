"""Find every number in an entry and say what it counts.

Each number becomes a `Fact`. spaCy's grammar parse supplies the noun the
number counts ("10 staff *members*") and the verb that governs it ("the
nursery *operates* with 10 staff members"). Both are looked up in
`config/facts.toml`, so new wording is handled by editing word lists, not
code. Numbers that match no list get kind "other" and are listed in each
report under "Unclassified numbers", where a person can spot a missing word.

Street numbers, years, days of the month, times, route numbers, and numbers
inside the company's own name are skipped.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from spacy.tokens import Doc, Token

from cew.extract import NUMBER_WORDS, SCALES, words_to_number
from cew.models import Fact, Section
from cew.nlp import parse

CONFIG_PATH = Path(__file__).resolve().parents[1] / "config" / "facts.toml"

JOB_KINDS = ("jobs_new", "jobs_lost", "jobs_retained", "jobs_existing", "jobs")
"""Kinds for jobs figures. "jobs" means the verb did not settle which kind."""

QUALIFIERS = (
    "at least", "more than", "up to", "about", "around", "approximately", "nearly", "over",
    "an additional", "another", "almost", "roughly", "fewer than", "less than", "as many as",
)  # fmt: skip
"""Words before a number that make it approximate or a bound."""

MULTIPLIERS = {"thousand": 1e3, "million": 1e6, "billion": 1e9}
"""Words after a numeral that scale it ("$13 million")."""

VAGUE_AMOUNTS = frozenset({"dozens", "hundreds", "thousands", "scores"})
"""Words that count something without an exact number. Their facts have no value."""
FUTURE_HEADS = frozenset({"plan", "expect", "anticipate", "hope", "intend", "look"})
"""Verbs that make the verb under them a future plan ("expects to employ")."""

ADDRESS_LOOKAHEAD = 5
"""Tokens after a number searched for a street word."""

WORD_LOOKAHEAD_CHARS = 24
"""Characters after a number searched for a unit or pay-rate phrase."""

MONTHS = frozenset("january february march april may june july august september october november december".split())
_YEAR = re.compile(r"^(19|20)\d\d$")


@dataclass(frozen=True)
class Rules:
    """Word lists from `config/facts.toml`.

    Attributes:
        nouns: Kind to the noun lemmas that give a number that kind.
        verbs: Jobs kind to governing verb lemmas.
        people_verbs: Verbs whose object is always people.
        new_modifiers: Adjectives on a jobs noun that make it new jobs.
        quantities: Kind to unit phrases that follow a number.
        wage_after: Phrases after a dollar amount that make it a pay rate.
        wage_before: Words before a dollar amount that make it a pay rate.
        skip_before: Words before a number that make it a name or route.
        street_words: Words that end a street address.
    """

    nouns: dict[str, frozenset[str]]
    verbs: dict[str, frozenset[str]]
    people_verbs: frozenset[str]
    new_modifiers: frozenset[str]
    quantities: dict[str, tuple[str, ...]]
    wage_after: tuple[str, ...]
    wage_before: frozenset[str]
    skip_before: frozenset[str]
    street_words: frozenset[str]


@cache
def load_rules(path: Path = CONFIG_PATH) -> Rules:
    """Read the word lists.

    Args:
        path: The TOML file.

    Returns:
        The rules.
    """
    raw = tomllib.loads(path.read_text(encoding="utf-8"))
    return Rules(
        nouns={k: frozenset(v) for k, v in raw["nouns"].items()},
        verbs={k: frozenset(v) for k, v in raw["verbs"].items()},
        people_verbs=frozenset(raw["people_verbs"]["words"]),
        new_modifiers=frozenset(raw["modifiers"]["jobs_new"]),
        quantities={k: tuple(v) for k, v in raw["quantities"].items()},
        wage_after=tuple(raw["wages"]["after"]),
        wage_before=frozenset(raw["wages"]["before"]),
        skip_before=frozenset(raw["skip"]["before"]),
        street_words=frozenset(raw["skip"]["street_words"]),
    )


@dataclass
class NumberSpan:
    """A number as written, with its range, dollar sign, and multiplier.

    Attributes:
        start: Index of the first token ("$" or the number).
        end: Index after the last token.
        anchor: The token spaCy attaches the number by (the last number).
        value: The number, or None for a vague amount ("hundreds").
        value_max: Upper end of a range ("80 to 100"), or None.
        money: True if a "$" came first.
    """

    start: int
    end: int
    anchor: Token
    value: float | None
    value_max: float | None
    money: bool


def _is_number_word(doc: Doc, i: int) -> bool:
    """True if token `i` can continue a run of number words ("one hundred and five").

    Args:
        doc: The parsed sentence.
        i: A token index.

    Returns:
        True if it can continue the run.
    """
    if i >= len(doc):
        return False
    word = doc[i].lower_
    if word in NUMBER_WORDS:
        return True
    if word == "and":
        return i + 1 < len(doc) and doc[i + 1].lower_ in NUMBER_WORDS and doc[i - 1].lower_ in SCALES
    return word == "-" and doc[i - 1].is_alpha and i + 1 < len(doc) and doc[i + 1].lower_ in NUMBER_WORDS


def number_value(doc: Doc, i: int) -> tuple[float | None, int] | None:
    """Read the number starting at token `i`.

    Reads numerals ("1,300", "16.50"), number words ("forty - nine", "one
    hundred and five", "a dozen") and vague amounts ("hundreds"), then a
    trailing "million" or "billion".

    Args:
        doc: Parsed text.
        i: Token index.

    Returns:
        The value (None for vague amounts) and the index after the number,
        or None if no number starts here.
    """
    if i >= len(doc):
        return None
    word = doc[i].lower_
    if word in VAGUE_AMOUNTS:
        return None, i + 1
    starts_with_a = word == "a" and i + 1 < len(doc) and doc[i + 1].lower_ in ("dozen", "hundred", "thousand")
    if starts_with_a or (doc[i].is_alpha and word in NUMBER_WORDS):
        end = i + 1
        while _is_number_word(doc, end):
            end += 1
        number = words_to_number([t.text for t in doc[i:end] if t.text != "-"])
        return (float(number), end) if number is not None else None
    digits = doc[i].text.replace(",", "")
    if not re.fullmatch(r"\d+(\.\d+)?", digits):
        return None
    value, end = float(digits), i + 1
    if end < len(doc) and doc[end].lower_ in MULTIPLIERS:
        value, end = value * MULTIPLIERS[doc[end].lower_], end + 1
    return value, end


def read_number(doc: Doc, i: int) -> NumberSpan | None:
    """Read a number, a "$" before it, and a range after it.

    Args:
        doc: Parsed text.
        i: Index of a "$" or a number token.

    Returns:
        The span, or None if no number starts at `i`.
    """
    money = doc[i].text == "$"
    first = number_value(doc, i + 1 if money else i)
    if first is None:
        return None
    value, end = first
    value_max = None
    if end + 1 < len(doc) and doc[end].lower_ in ("to", "-"):
        j = end + 1
        if doc[j].text == "$":
            j, money = j + 1, True
        second = number_value(doc, j)
        if second:
            value_max, end = second
    return NumberSpan(i, end, anchor_token(doc, i, end), value, value_max, money)


def anchor_token(doc: Doc, start: int, end: int) -> Token:
    """Pick the token that ties a number to the rest of the sentence.

    That is the one token whose parse head lies outside the number, as
    "hundred" in "one hundred and twenty-five workers" hangs off "workers".

    Args:
        doc: Parsed text.
        start: First token of the number.
        end: Index after the number.

    Returns:
        The token.
    """
    tokens = [t for t in doc[start:end] if t.text != "$"]
    outside = [t for t in tokens if not start <= t.head.i < end or t.head == t]
    return outside[0] if outside else tokens[-1]


def _text_after(doc: Doc, span: NumberSpan) -> str:
    """Lower-case text right after a number, without a joining hyphen.

    Args:
        doc: The parsed sentence.
        span: The number's tokens.

    Returns:
        The text.
    """
    if span.end >= len(doc):
        return ""
    start = doc[span.end].idx
    return doc.text[start : start + WORD_LOOKAHEAD_CHARS].lower().lstrip("- ")


def _end_of_words(doc: Doc, start: int, words: str) -> int:
    """Index after the tokens from `start` that spell `words` (hyphens aside).

    Args:
        doc: The parsed sentence.
        start: The first token index.
        words: The words to match.

    Returns:
        The index after the match, or `start` when the words do not follow.
    """
    target = len(words.replace("-", "").replace(" ", ""))
    end, seen = start, 0
    while end < len(doc) and seen < target:
        seen += len(doc[end].text.replace("-", ""))
        end += 1
    return end


def _is_address(doc: Doc, span: NumberSpan, rules: Rules) -> bool:
    """True when capitalized words then a street word follow ("5600 Newport Road").

    Args:
        doc: The parsed sentence.
        span: The number's tokens.
        rules: Classification rules, for street words.

    Returns:
        True if the number is a house number.
    """
    for token in doc[span.end : span.end + ADDRESS_LOOKAHEAD]:
        if token.lower_ in rules.street_words and token.text[:1].isupper():
            return True
        if not (token.text[:1].isupper() or token.is_digit or token.lower_ in (".", "-", "and", "&")):
            return False
    return False


def _is_code(doc: Doc, span: NumberSpan) -> bool:
    """True for a number glued to letters, such as "5G" or "3D".

    Args:
        doc: The parsed sentence.
        span: The number's tokens.

    Returns:
        True if the number is part of a code.
    """
    last = doc[span.end - 1]
    return not last.whitespace_ and span.end < len(doc) and doc[span.end].is_alpha


def should_skip(doc: Doc, span: NumberSpan, rules: Rules, name_chars: set[int]) -> bool:
    """Decide whether a number is an address, date, time, route, or part of a name.

    Args:
        doc: Parsed text.
        span: The number.
        rules: Word lists.
        name_chars: Character offsets covered by the company's name.

    Returns:
        True if the number is not a quantity.
    """
    first = doc[span.start]
    before = doc[span.start - 1].lower_ if span.start else ""
    plain = not span.money and span.value_max is None
    checks = (
        first.idx in name_chars,
        before in rules.skip_before or (before.endswith("-") and before[:-1] in rules.skip_before),
        before in MONTHS,
        plain and bool(_YEAR.match(first.text)),
        _text_after(doc, span).startswith(("a.m.", "p.m.", "am ", "pm ")),
        _is_code(doc, span),
        not span.money and _is_address(doc, span, rules),
    )
    return any(checks)


def counted_noun(anchor: Token) -> Token | None:
    """Find the noun a number counts.

    Handles "40 workers", "80 to 100 workers" (the range's first number
    hangs off the second) and "transfer 180 of its jobs".

    Args:
        anchor: The number token.

    Returns:
        The noun, or None.
    """
    head = anchor
    while head.dep_ in ("nummod", "quantmod", "compound", "nmod") and head.head != head:
        head = head.head
        if head.pos_ in ("NOUN", "PROPN"):
            return head
    for child in anchor.children:
        if child.dep_ == "prep" and child.lower_ == "of":
            return next((c for c in child.children if c.dep_ == "pobj"), None)
    return None


def governing_verb(token: Token) -> Token | None:
    """Find the nearest verb above a token in the parse.

    Args:
        token: A number or noun.

    Returns:
        The verb, or None.
    """
    return next((a for a in token.ancestors if a.pos_ in ("VERB", "AUX")), None)


def noun_kind(noun: Token | None, rules: Rules) -> str | None:
    """Look up the kind for a counted noun ("staff members" counts as jobs).

    Args:
        noun: The counted noun, or None.
        rules: Word lists.

    Returns:
        A kind from `[nouns]`, or None.
    """
    if noun is None:
        return None
    lemmas = {noun.lemma_.lower()} | {c.lemma_.lower() for c in noun.children if c.dep_ == "compound"}
    return next((kind for kind, words in rules.nouns.items() if lemmas & words), None)


def is_future(verb: Token) -> bool:
    """Check whether a verb is a plan: "will employ", "expects to employ".

    Args:
        verb: A verb token.

    Returns:
        True for future or planned actions.
    """
    if any(c.dep_ == "aux" and c.lower_ in ("will", "would") for c in verb.children):
        return True
    return verb.dep_ == "xcomp" and verb.head.lemma_.lower() in FUTURE_HEADS


def jobs_kind(noun: Token | None, verb: Token | None, qualifier: str, section: Section, rules: Rules) -> str:
    """Decide what kind of jobs figure a number is.

    Args:
        noun: The counted noun, or None.
        verb: The governing verb, or None.
        qualifier: Words before the number, such as "an additional".
        section: The entry's report section.
        rules: Word lists.

    Returns:
        One of `JOB_KINDS`.
    """
    modifiers = {c.lemma_.lower() for c in noun.children if c.dep_ in ("amod", "compound")} if noun else set()
    if modifiers & rules.new_modifiers or qualifier in ("an additional", "another"):
        return "jobs_new"
    lemma = verb.lemma_.lower() if verb is not None else ""
    kind = next((k for k, words in rules.verbs.items() if lemma in words), "jobs")
    if kind == "jobs_existing" and section is Section.EXPANSIONS and verb is not None and is_future(verb):
        return "jobs_new"
    if kind == "jobs" and section is Section.LAYOFFS:
        return "jobs_lost"
    return kind


def find_qualifier(doc: Doc, start: int) -> tuple[str, int]:
    """Find an approximate-size word right before a number.

    Args:
        doc: Parsed text.
        start: Index of the number's first token.

    Returns:
        The qualifier (or "") and the index where it starts.
    """
    for words in (3, 2, 1):
        if start - words >= 0:
            text = doc[start - words : start].text.lower()
            if text in QUALIFIERS:
                return text, start - words
    return "", start


def classify(doc: Doc, span: NumberSpan, section: Section, rules: Rules) -> Fact:
    """Turn one number into a fact.

    Args:
        doc: Parsed text.
        span: The number.
        section: The entry's report section.
        rules: Word lists.

    Returns:
        The fact.
    """
    qualifier, start = find_qualifier(doc, span.start)
    sentence = span.anchor.sent.text.strip()
    fact = Fact(kind="other", value=span.value, value_max=span.value_max, qualifier=qualifier, sentence=sentence)
    if span.money:
        end = _classify_money(doc, span, start, fact, rules)
    else:
        end = _classify_count(doc, span, fact, section, rules)
    fact.phrase = _lower_sentence_start(doc, start, span.start, doc[start:end].text)
    return fact


def _classify_money(doc: Doc, span: NumberSpan, start: int, fact: Fact, rules: Rules) -> int:
    """Label a dollar amount as pay (a wage) or money, from the words around it.

    Args:
        doc: Parsed text.
        span: The number.
        start: Index of the phrase's first token, qualifier included.
        fact: The fact; its kind and unit are set here.
        rules: Word lists.

    Returns:
        The index after the phrase; a wage takes its rate words ("an hour") too.
    """
    after = _text_after(doc, span)
    before = {t.lower_ for t in doc[max(0, start - 4) : start]} | {doc[max(0, start - 2) : start].text.lower()}
    is_wage = after.startswith(rules.wage_after) or bool(before & rules.wage_before)
    fact.kind, fact.unit = ("wage" if is_wage else "money"), "USD"
    return min(len(doc), span.end + 2) if is_wage else span.end


def _classify_count(doc: Doc, span: NumberSpan, fact: Fact, section: Section, rules: Rules) -> int:
    """Label a count: a quantity such as acres, a kind of jobs, or another counted noun.

    Args:
        doc: Parsed text.
        span: The number.
        fact: The fact; its kind, unit, and verb are set here.
        section: The entry's report section, for the kind of jobs.
        rules: Word lists.

    Returns:
        The index after the phrase, including its unit or noun.
    """
    after = _text_after(doc, span)
    quantity = next((k for k, units in rules.quantities.items() if after.startswith(units)), None)
    if quantity:
        fact.kind, fact.unit = quantity, quantity
        unit = next(u for u in rules.quantities[quantity] if after.startswith(u))
        return _end_of_words(doc, span.end, unit)
    noun = counted_noun(span.anchor)
    kind = noun_kind(noun, rules)
    verb = governing_verb(noun if noun is not None else span.anchor)
    fact.verb = verb.lemma_.lower() if verb is not None else ""
    fact.unit = noun.lemma_.lower() if noun is not None else ""
    if kind == "jobs" and is_size_modifier(doc, span, noun):
        fact.kind = "jobs_existing"
    elif kind == "jobs" or (kind is None and _is_people_object(noun or span.anchor, verb, rules)):
        fact.kind = jobs_kind(noun, verb, fact.qualifier, section, rules)
    elif kind:
        fact.kind = kind
    end = span.end
    if noun is not None and 0 <= noun.i - end < ADDRESS_LOOKAHEAD:
        end = noun.i + 1
    return end


def _lower_sentence_start(doc: Doc, start: int, number_start: int, phrase: str) -> str:
    """Lower-case a qualifier capitalized only because it starts the sentence.

    "Another 10 new jobs will be added" gives the phrase "another 10 new
    jobs", so it reads right in the middle of a list.

    Args:
        doc: Parsed text.
        start: Index of the phrase's first token.
        number_start: Index of the number's first token.
        phrase: The phrase as printed.

    Returns:
        The phrase, with its first letter lowered when that is safe.
    """
    first = doc[start]
    if start < number_start and first.is_sent_start and first.is_title and first.pos_ != "PROPN":
        return phrase[:1].lower() + phrase[1:]
    return phrase


def is_size_modifier(doc: Doc, span: NumberSpan, noun: Token | None) -> bool:
    """True for a hyphenated size such as "450-person workforce" or "a 30-employee firm".

    These describe how big something already is, not jobs being added or cut.

    Args:
        doc: Parsed text.
        span: The number.
        noun: The counted noun.

    Returns:
        True if the number is hyphenated to its noun and that noun describes another noun.
    """
    hyphenated = span.end < len(doc) and doc[span.end].text == "-"
    return hyphenated and noun is not None and noun.dep_ in ("amod", "compound", "nmod")


def _is_people_object(target: Token, verb: Token | None, rules: Rules) -> bool:
    """True when a number or its noun is the object of a people-only verb ("hired 12 welders").

    Only direct objects and subjects count, so "recruit in 26 of its
    departments" is not read as 26 jobs.

    Args:
        target: The number or its noun.
        verb: The governing verb, or None.
        rules: Classification rules, for people-only verbs.

    Returns:
        True if it counts people.
    """
    return (
        verb is not None
        and verb.lemma_.lower() in rules.people_verbs
        and target.head == verb
        and target.dep_ in ("dobj", "nsubj", "nsubjpass")
    )


def name_offsets(text: str, company: str) -> set[int]:
    """Character offsets covered by every occurrence of the company name.

    Args:
        text: Entry text.
        company: Company name.

    Returns:
        Offsets, so numbers in names such as "7 BREW" are skipped.
    """
    offsets: set[int] = set()
    if company:
        for match in re.finditer(re.escape(company), text):
            offsets.update(range(match.start(), match.end()))
    return offsets


def _may_start_number(token: Token) -> bool:
    """Cheap test for tokens worth passing to `read_number`.

    Args:
        token: A token.

    Returns:
        True if the token may begin a number.
    """
    return token.like_num or token.text == "$" or token.lower_ in VAGUE_AMOUNTS or token.lower_ == "a"


def extract_facts(text: str, section: Section, company: str = "") -> list[Fact]:
    """Find and classify every number in an entry.

    Args:
        text: Entry text, normalized.
        section: The entry's report section.
        company: Company name, whose own numbers are skipped.

    Returns:
        Facts in reading order.

    Examples:
        >>> [(f.kind, f.value, f.phrase) for f in extract_facts(
        ...     "At its busiest, the nursery operates with 10 staff members.", Section.LAYOFFS)]
        [('jobs_existing', 10.0, '10 staff members')]
    """
    rules = load_rules()
    doc = parse(text)
    names = name_offsets(text, company)
    facts: list[Fact] = []
    i = 0
    while i < len(doc):
        span = read_number(doc, i) if _may_start_number(doc[i]) else None
        if span is None:
            i += 1
            continue
        if not should_skip(doc, span, rules, names):
            fact = classify(doc, span, section, rules)
            if not (fact.kind == "other" and fact.value == 1):
                facts.append(fact)
        i = span.end
    return facts
