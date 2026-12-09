"""Plain-English lines built from settings and data alone, with no AI."""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cew.newsletter.config import Audience


def section_lead(audience: Audience) -> str:
    """The italic line saying who a section is most useful for.

    Args:
        audience: The section.

    Returns:
        Markdown, or "".
    """
    return f"*Most useful for {audience.useful_for}.*" if audience.useful_for else ""
