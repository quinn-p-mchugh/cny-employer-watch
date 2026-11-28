"""Track every entry across all editions and write `entries.csv`."""

from __future__ import annotations

import csv
from dataclasses import asdict, dataclass
from pathlib import Path

from cew.models import Edition

CSV_COLUMNS = [
    "key", "company", "section", "county", "first_seen", "last_seen", "in_latest",
    "editions", "workers_affected", "warn_notice", "text",
]  # fmt: skip
"""Column order of `entries.csv`."""


@dataclass
class HistoryRow:
    """One entry's history across editions.

    Attributes:
        key: Entry key.
        company: Name as printed in the latest edition that has it.
        section: Section value in that edition.
        county: County in that edition.
        first_seen: Id of the first edition with the entry.
        last_seen: Id of the last edition with the entry.
        in_latest: Whether the latest edition has the entry.
        editions: Number of editions with the entry.
        workers_affected: Latest stated count, or "" if none.
        warn_notice: Latest WARN flag.
        text: Latest text.
    """

    key: str
    company: str
    section: str
    county: str
    first_seen: str
    last_seen: str
    in_latest: bool
    editions: int
    workers_affected: int | str
    warn_notice: bool
    text: str


def build_history(editions: list[Edition]) -> list[HistoryRow]:
    """Build one row per entry key seen in any edition.

    Args:
        editions: Editions in chronological order.

    Returns:
        Rows sorted by section, then key.
    """
    rows: dict[str, HistoryRow] = {}
    for edition in editions:
        for e in edition.entries:
            row = rows.get(e.key)
            rows[e.key] = HistoryRow(
                key=e.key,
                company=e.company,
                section=e.section.value,
                county=e.county,
                first_seen=row.first_seen if row else edition.edition_id,
                last_seen=edition.edition_id,
                in_latest=False,
                editions=(row.editions if row else 0) + 1,
                workers_affected=e.workers_affected or "",
                warn_notice=e.warn_notice,
                text=e.text,
            )
    latest = editions[-1].edition_id if editions else ""
    for row in rows.values():
        row.in_latest = row.last_seen == latest
    return sorted(rows.values(), key=lambda r: (r.section, r.key))


def write_history_csv(rows: list[HistoryRow], path: Path) -> None:
    """Write history rows as CSV.

    Args:
        rows: Rows from `build_history`.
        path: Output file; parent folders are created.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        for row in rows:
            writer.writerow(asdict(row))
