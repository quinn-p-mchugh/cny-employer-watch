"""Notes for maintainers on one report: numbers the parser could not label, and parser warnings.

Readers get the newsletter's layout as the full report (see
`cew.newsletter.render.render_report`); these notes are published on a
separate page, linked from the bottom of the report.
"""

from __future__ import annotations

from cew.models import Edition
from cew.prose import display_name, long_date, readable_text

LOW_CONFIDENCE_PREVIEW = 80


def section_unclassified(edition: Edition) -> list[str]:
    """Numbers the parser could not label.

    A number here that should have been caught means a word is missing
    from `config/facts.toml`.

    Args:
        edition: The edition.

    Returns:
        Markdown lines, or none if every number was labeled.
    """
    rows = [(e, f) for e in edition.entries for f in e.facts_of("other")]
    if not rows:
        return []
    lines = [
        f"## Numbers not recognized ({len(rows)})",
        "",
        "The parser could not tell what these numbers count. If one is a jobs figure, "
        "add its noun or verb to `config/facts.toml`.",
        "",
    ]
    lines += [f'- **{display_name(e.company)}**: "{f.phrase}", in: {readable_text(f.sentence, e)}' for e, f in rows]
    return [*lines, ""]


def section_warnings(edition: Edition) -> list[str]:
    """Problems the parser noticed.

    Args:
        edition: The edition.

    Returns:
        Markdown lines, or none if there is nothing to warn about.
    """
    low = [e for e in edition.entries if e.low_confidence]
    if not low and not edition.warnings:
        return []
    lines = ["## Parser warnings", ""]
    lines += [f"- {w}" for w in edition.warnings]
    lines += [f"- No company name found in: {e.text[:LOW_CONFIDENCE_PREVIEW]}…" for e in low]
    return [*lines, ""]


def maintainer_notes(edition: Edition) -> str:
    """The maintainers' page for one report.

    Args:
        edition: The edition.

    Returns:
        Markdown with front matter.
    """
    body = section_unclassified(edition) + section_warnings(edition)
    title = f"Notes for maintainers: the report of {long_date(edition.edition_date)}"
    lines = [f'---\ntitle: "{title}"\n---', "", f"# {title}", ""]
    lines += body or ["Every number was labeled, and the parser raised no warnings.", ""]
    lines += [f"[Back to the report](../editions/{edition.edition_id}.html)", ""]
    return "\n".join(lines)
