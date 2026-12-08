"""Ask free AI models for short paragraphs, and reject any that break the rules.

A paragraph is rejected when it contains a number or a capitalized name
that is not in the data it was given, a banned phrase, Markdown
formatting, or too many words. The next model is then tried. Every rejection is recorded, so the draft can say
what happened.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from cew.dates import split_sentences
from cew.newsletter.config import Settings
from cew.newsletter.openrouter import BudgetExhaustedError, Client, ModelError

_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")
_MARKDOWN = re.compile(r"(^|\n)\s*(#|[-*] |\d+\. )|\*\*|__|\[[^\]]*\]\(")
WORD_LIMIT_SLACK = 1.25
"""Paragraphs may run this much over their word limit before being rejected."""


def numbers_in(text: str) -> set[str]:
    """Find the numbers in a text, without thousands separators.

    Args:
        text: Any text.

    Returns:
        Numbers as strings, for example {"1300", "16.50"}.

    Examples:
        >>> sorted(numbers_in("1,300 jobs at $16.50, in 2027."))
        ['1300', '16.50', '2027']
    """
    return {m.group(0).replace(",", "").rstrip(".") for m in _NUMBER.finditer(text)}


_WORD = re.compile(r"[A-Za-z][\w’'.-]*")
_POSSESSIVE = re.compile(r"(?:['’]s|['’])$")


def unknown_names(paragraph: str, data_text: str, allowed: tuple[str, ...] = ()) -> list[str]:
    """Find capitalized words that appear nowhere in the data.

    The first word of each sentence is skipped, since it is capitalized
    anyway. Matching ignores case, so "Micron" matches "MICRON".

    Args:
        paragraph: The model's reply.
        data_text: The data the model was given.
        allowed: Extra names that are always fine, such as "Central New York".

    Returns:
        The unknown words, in order, without repeats.

    Examples:
        >>> unknown_names("Openings lead. Micron and Acme grow in Clay.", '{"company": "MICRON", "place": "Clay"}')
        ['Acme']
    """
    known = (data_text + " " + " ".join(allowed)).lower()
    found: list[str] = []
    for sentence in split_sentences(paragraph):
        for word in _WORD.findall(sentence)[1:]:
            name = _POSSESSIVE.sub("", word.rstrip(".-"))
            if name[:1].isupper() and name.lower() not in known and name not in found:
                found.append(name)
    return found


def problems_with(
    paragraph: str, data_text: str, words: int, banned: tuple[str, ...], allowed_names: tuple[str, ...] = ()
) -> list[str]:
    """List the rules a paragraph breaks.

    Args:
        paragraph: The model's reply.
        data_text: The data the model was given.
        words: The word limit.
        banned: Phrases not allowed anywhere.
        allowed_names: Names allowed even if not in the data.

    Returns:
        Problems in plain words; empty if the paragraph is usable.
    """
    problems: list[str] = []
    invented = numbers_in(paragraph) - numbers_in(data_text)
    if invented:
        problems.append(f"numbers not in the data: {', '.join(sorted(invented))}")
    names = unknown_names(paragraph, data_text, allowed_names)
    if names:
        problems.append(f"names not in the data: {', '.join(names)}")
    lower = paragraph.lower()
    used = [b for b in banned if b.lower() in lower]
    if used:
        problems.append(f"banned phrases: {', '.join(used)}")
    if _MARKDOWN.search(paragraph):
        problems.append("Markdown formatting")
    count = len(paragraph.split())
    if count > words * WORD_LIMIT_SLACK:
        problems.append(f"{count} words (limit {words})")
    return problems


def fill(template: str, **values: object) -> str:
    """Fill "{name}" placeholders, leaving any other braces alone.

    Prompt files are edited by hand, so a stray brace must not break them.

    Args:
        template: Text with placeholders.
        **values: Placeholder values.

    Returns:
        The filled text.

    Examples:
        >>> fill("Hi {name}, {other}", name="Ana")
        'Hi Ana, {other}'
    """
    for name, value in values.items():
        template = template.replace("{" + name + "}", str(value))
    return template


def clean(reply: str) -> str:
    """Strip a reply down to the paragraph: no surrounding quotes or thinking tags.

    Args:
        reply: Raw model text.

    Returns:
        The paragraph.
    """
    reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.DOTALL)
    return " ".join(reply.split()).strip().strip('"').strip()


@dataclass
class Writer:
    """Writes paragraphs with whichever free model works.

    Attributes:
        settings: Newsletter settings.
        client: OpenRouter client, or None to write nothing.
        models: Model ids to try, best first.
        notes: What happened, for the draft's notes.
        used_models: Models whose paragraphs were kept.
    """

    settings: Settings
    client: Client | None
    models: list[str]
    notes: list[str] = field(default_factory=list)
    used_models: set[str] = field(default_factory=set)

    def paragraph(self, label: str, prompt: str, data: object, words: int) -> str:
        """Write one paragraph, trying models in turn.

        Args:
            label: Name for notes, such as "intro".
            prompt: Prompt with every placeholder filled except "{data}".
            data: Facts for the model, JSON-ready.
            words: Word limit.

        Returns:
            The paragraph, or "" if no model produced a usable one.
        """
        if self.client is None or not self.models:
            return ""
        data_text = json.dumps(data, ensure_ascii=False, indent=1)
        system = fill(self.settings.read_prompt(self.settings.llm.system_prompt), tone=self.settings.tone, words=words)
        user = fill(prompt, data=data_text)
        for model in list(self.models[: self.settings.llm.attempts_per_paragraph]):
            try:
                text = clean(self.client.chat(model, system, user))
            except BudgetExhaustedError as e:
                self.notes.append(f"{label}: {e}")
                return ""
            except ModelError as e:
                # Rate-limited, retired, or broken: do not spend requests on it again this run.
                self.models.remove(model)
                self.notes.append(f"{label}: {e}")
                continue
            problems = problems_with(text, data_text, words, self.settings.banned_phrases, self.settings.allowed_names)
            if not problems:
                self.used_models.add(model)
                self.notes.append(f"{label}: written by {model}")
                return text
            self.notes.append(f"{label}: {model} rejected ({'; '.join(problems)})")
        self.notes.append(f"{label}: no paragraph; every model tried failed")
        return ""
