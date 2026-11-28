"""Store edition PDFs under `archive/`, named by their update date."""

from __future__ import annotations

import hashlib
import tempfile
from pathlib import Path

from cew.parse import NotTheReportError, read_update_date

PDF_MAGIC = b"%PDF-"
MIN_PDF_BYTES = 20_000
"""Real editions are several hundred KB; anything tiny is a link or an error page."""


def sha256(data: bytes) -> str:
    """Hash bytes.

    Args:
        data: File contents.

    Returns:
        The hex SHA-256 digest.
    """
    return hashlib.sha256(data).hexdigest()


def archived_hashes(archive_dir: Path) -> dict[str, str]:
    """Map the hash of every archived PDF to its edition id.

    Args:
        archive_dir: The archive folder.

    Returns:
        A dict from SHA-256 to file stem.
    """
    return {sha256(p.read_bytes()): p.stem for p in sorted(archive_dir.glob("*.pdf"))}


def check_pdf_bytes(data: bytes, source: str) -> None:
    """Reject data that cannot be a report PDF.

    Args:
        data: Downloaded or uploaded bytes.
        source: Where the bytes came from, for error messages.

    Raises:
        NotTheReportError: If the bytes are not a PDF or are too small.
    """
    if not data.startswith(PDF_MAGIC) or len(data) < MIN_PDF_BYTES:
        raise NotTheReportError(f"{source}: not a valid report PDF ({len(data)} bytes).")


def next_edition_id(update_date: str, archive_dir: Path) -> str:
    """Choose a free archive name for an edition.

    Same-day reissues with different bytes get "-2", "-3" and so on.

    Args:
        update_date: ISO update date, for example "2026-11-23".
        archive_dir: The archive folder.

    Returns:
        An id with no existing file in `archive_dir`.
    """
    edition_id, n = update_date, 2
    while (archive_dir / f"{edition_id}.pdf").exists():
        edition_id, n = f"{update_date}-{n}", n + 1
    return edition_id


def update_date_of(data: bytes) -> str:
    """Read the update date from PDF bytes.

    Args:
        data: PDF contents.

    Returns:
        The ISO update date.

    Raises:
        NotTheReportError: If the PDF is not the report or cannot be read.
    """
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "edition.pdf"
        path.write_bytes(data)
        try:
            return read_update_date(path).isoformat()
        except NotTheReportError:
            raise
        except Exception as e:  # pdfplumber raises many types for damaged files
            raise NotTheReportError(f"PDF cannot be read: {e}") from e


def archive_pdf(data: bytes, source: str, archive_dir: Path) -> str | None:
    """Validate and store a PDF as `archive/<update-date>.pdf`.

    Args:
        data: PDF contents.
        source: Where the bytes came from, for messages.
        archive_dir: The archive folder; created if missing.

    Returns:
        The new edition id, or None if identical bytes are already archived.

    Raises:
        NotTheReportError: If the data is not the report.
    """
    check_pdf_bytes(data, source)
    archive_dir.mkdir(parents=True, exist_ok=True)
    known = archived_hashes(archive_dir)
    digest = sha256(data)
    if digest in known:
        print(f"{source}: identical to archived edition {known[digest]}; nothing new.")
        return None
    edition_id = next_edition_id(update_date_of(data), archive_dir)
    (archive_dir / f"{edition_id}.pdf").write_bytes(data)
    print(f"{source}: archived as archive/{edition_id}.pdf")
    return edition_id
