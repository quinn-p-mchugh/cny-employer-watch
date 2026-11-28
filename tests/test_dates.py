from datetime import date

import pytest

from cew.dates import DATE_PATTERN, is_stale, period_end, split_sentences, stale_sentences

AS_OF = date(2026, 11, 23)


@pytest.mark.parametrize(
    ("text", "end"),
    [
        ("June 22, 2026", date(2026, 6, 22)),
        ("March 2025", date(2025, 3, 31)),
        ("spring 2027", date(2027, 6, 20)),
        ("winter 2026", date(2027, 3, 20)),
        ("by 2025", date(2025, 12, 31)),
        ("by mid-2025", date(2025, 12, 31)),
    ],
)
def test_period_end(text, end):
    assert period_end(DATE_PATTERN.search(text)) == end


@pytest.mark.parametrize(
    ("sentence", "stale"),
    [
        ("The bank will open four branches by the end of 2025.", True),
        ("The store will open in spring 2027.", False),
        ("It was reported on September 16, 2021, that AMAZON will start hiring.", False),
        ("The store opened on June 20, 2026.", False),
        ("Work began in May 2024 and it is slated to open in fall 2026.", False),
        ("It plans to open before summer 2026.", True),
    ],
)
def test_is_stale(sentence, stale):
    assert is_stale(sentence, AS_OF) is stale


def test_split_sentences_keeps_initials():
    assert split_sentences("M. LEMP JEWELERS is closing. It opened in 1990.") == [
        "M. LEMP JEWELERS is closing.",
        "It opened in 1990.",
    ]


def test_stale_sentences_returns_only_overdue():
    text = "It will open by 2025. It will hire in spring 2027."
    assert stale_sentences(text, AS_OF) == ["It will open by 2025."]
