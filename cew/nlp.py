"""Load spaCy's English model once and parse text with it.

The model is pinned in `requirements.txt` so results do not change between
runs. Parsing is cached, because the same entry text is parsed by several
extractors.
"""

from __future__ import annotations

from functools import cache, lru_cache

import spacy
from spacy.language import Language
from spacy.tokens import Doc

MODEL = "en_core_web_sm"
"""spaCy's small English model: grammar parse, lemmas, and place names."""

PARSE_CACHE_SIZE = 4096


@cache
def model() -> Language:
    """Load the model on first use.

    Returns:
        The spaCy pipeline.

    Raises:
        OSError: If the model is not installed. Run
            `pip install -r requirements.txt`, which installs it.
    """
    return spacy.load(MODEL)


@lru_cache(maxsize=PARSE_CACHE_SIZE)
def parse(text: str) -> Doc:
    """Parse text.

    Args:
        text: Any text.

    Returns:
        The parsed document. Treat it as read-only: it is shared.
    """
    return model()(text)
