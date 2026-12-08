"""Find past editions of the report on DOL's server and in the Wayback Machine.

Backfill helper. Run it from the repository root on a machine that can
reach dol.ny.gov and web.archive.org:

    python scripts/find_editions.py

It probes DOL's dated upload folders (documents/YYYY/MM/expcont[_N].pdf),
asks the Wayback Machine for every archived copy of those files and of the
report page, downloads each PDF, and copies new, readable editions to inbox/.
Files already in archive/ (same bytes or same text), scans, and other PDFs
are skipped and listed in backfill-manifest.json. Commit the new files in
inbox/ and the watch workflow archives and processes them.

As of December 2026, DOL answers "Access denied" (403) for every past
edition and serves only the current one. scripts/dol-locked-editions.txt
lists the 125 locked files found then, from June 2021 on. The Wayback
Machine refused connections from cloud machines, so run this from a home
connection.
"""

from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cew.archive import PDF_MAGIC, fingerprints, sha256, text_fingerprint
from cew.fetch import USER_AGENT
from cew.parse import NotTheReportError, ScannedPdfError, read_update_date

DOL = "https://dol.ny.gov/system/files/documents/{year}/{month:02d}/expcont{suffix}.pdf"
SUFFIXES = ["", *(f"_{n}" for n in range(10))]
FIRST_YEAR = 2019
REPORT_PAGE = "dol.ny.gov/statistics-central-ny-expansions-contractions-and-labor-disputes"
CDX = "https://web.archive.org/cdx/search/cdx"
CDX_QUERIES = [
    {"url": "dol.ny.gov/system/files/documents/", "matchType": "prefix", "filter": "original:.*expcont.*"},
    {"url": REPORT_PAGE},
    {"url": "labor.ny.gov/stats/", "matchType": "prefix", "filter": "original:(?i).*(expcont|expan|contract).*"},
    {"url": "www.labor.ny.gov/stats/", "matchType": "prefix", "filter": "original:(?i).*(expcont|expan|contract).*"},
]


def get(url: str, timeout: int = 90) -> bytes | None:
    """GET a URL, returning None on 404 or after three failed tries.

    Args:
        url: The address.
        timeout: Seconds to wait for a reply.

    Returns:
        The body, or None.
    """
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as e:
            if e.code in (403, 404, 410):
                return None
        except Exception as e:  # network errors: retry
            print(f"  retry {url}: {e}", flush=True)
        time.sleep(5 * (attempt + 1))
    return None


def dol_candidates() -> list[str]:
    """Every dated DOL upload path the report could have used.

    Returns:
        URLs, oldest month first.
    """
    today = date.today()
    return [
        DOL.format(year=y, month=m, suffix=s)
        for y in range(FIRST_YEAR, today.year + 1)
        for m in range(1, 13)
        if (y, m) <= (today.year, today.month)
        for s in SUFFIXES
    ]


def wayback_candidates() -> list[str]:
    """Wayback Machine copies of report files and the report page, one per distinct capture.

    Returns:
        Wayback Machine URLs for the original files.
    """
    urls: list[str] = []
    for query in CDX_QUERIES:
        params = {**query, "output": "json", "fl": "timestamp,original,statuscode", "collapse": "digest"}
        body = get(f"{CDX}?{urllib.parse.urlencode(params)}", timeout=300)
        rows = json.loads(body)[1:] if body and body.strip() else []
        print(f"CDX {query['url']}: {len(rows)} captures", flush=True)
        for timestamp, original, status in rows:
            if status in ("200", "301", "302", "-"):
                urls.append(f"https://web.archive.org/web/{timestamp}id_/{original}")
    return urls


def classify(path: Path, known_files: set[str], known_texts: set[str]) -> tuple[str, str]:
    """Return (status, update date) for a downloaded PDF.

    Args:
        path: The downloaded file.
        known_files: SHA-256 hashes of archived files.
        known_texts: Text fingerprints of archived files.

    Returns:
        (status, update date); status is "new" or says why the file is skipped.
    """
    data = path.read_bytes()
    if sha256(data) in known_files:
        return "already archived (same file)", ""
    try:
        update = read_update_date(path).isoformat()
    except ScannedPdfError:
        return "scan (no text)", ""
    except NotTheReportError as e:
        return f"not the report: {e}", ""
    except Exception as e:  # damaged PDFs raise many types
        return f"unreadable: {e}", ""
    if text_fingerprint(path) in known_texts:
        return "already archived (same text)", update
    return "new", update


def download_all() -> list[tuple[str, bytes | None]]:
    """Probe DOL's upload folders and download every Wayback Machine capture.

    Returns:
        (url, body) for every DOL file found and every capture; body is
        None when a download failed.
    """
    candidates = dol_candidates()
    print(f"Probing {len(candidates)} DOL paths", flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        dol_hits = [(u, b) for u, b in zip(candidates, pool.map(get, candidates), strict=True) if b]
    print(f"DOL hits: {len(dol_hits)}", flush=True)
    wayback = wayback_candidates()
    print(f"Downloading {len(wayback)} Wayback captures", flush=True)
    return dol_hits + [(u, get(u)) for u in wayback]


def keep_if_new(entry: dict, path: Path, body: bytes, root: Path, known_texts: set[str]) -> None:
    """Copy a new edition to inbox/, unless another download already had the same text.

    Args:
        entry: The file's manifest entry; updated in place.
        path: The downloaded file.
        body: Its bytes.
        root: The repository root.
        known_texts: Text fingerprints already archived or kept; updated in place.
    """
    text = text_fingerprint(path)
    if text in known_texts:
        entry["status"] = "duplicate text of another download"
        return
    known_texts.add(text)
    url = entry["url"]
    source = "dol" if "dol.ny.gov/system" in url and "web.archive" not in url else "wayback"
    target = root / "inbox" / f"{entry['update_date']}-{source}-{sha256(body)[:8]}.pdf"
    target.write_bytes(body)
    entry["inbox"] = target.name


def triage(hits: list[tuple[str, bytes | None]], root: Path) -> list[dict]:
    """Classify every download and copy new editions to inbox/.

    Args:
        hits: (url, body) pairs from `download_all`.
        root: The repository root.

    Returns:
        One manifest entry per download, saying what was done with it.
    """
    work = root / "backfill-downloads"
    work.mkdir(exist_ok=True)
    known = fingerprints(root / "archive")
    known_files = {h["file"] for h in known.values()}
    known_texts = {h["text"] for h in known.values()}
    seen: dict[str, str] = {}
    manifest: list[dict[str, Any]] = []
    for url, body in hits:
        if not body or not body.startswith(PDF_MAGIC):
            manifest.append({"url": url, "status": "not a PDF"})
            continue
        digest = sha256(body)
        if digest in seen:
            manifest.append({"url": url, "status": f"duplicate of {seen[digest]}"})
            continue
        seen[digest] = url
        path = work / f"{digest[:12]}.pdf"
        path.write_bytes(body)
        status, update = classify(path, known_files, known_texts)
        entry = {"url": url, "status": status, "update_date": update, "bytes": len(body)}
        if status == "new":
            keep_if_new(entry, path, body, root, known_texts)
        manifest.append(entry)
        print(json.dumps(entry), flush=True)
    return manifest


def main() -> None:
    """Probe, download, classify, and copy new editions to inbox/, then write backfill-manifest.json."""
    root = Path(__file__).resolve().parent.parent
    manifest = triage(download_all(), root)
    manifest.sort(key=lambda e: (e.get("update_date") or "9999", e["url"]))
    (root / "backfill-manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    added = [e for e in manifest if e.get("inbox")]
    print(f"\n{len(added)} new editions copied to inbox/", flush=True)
    for e in added:
        print(f"  {e['update_date']}  {e['inbox']}  {e['url']}")


if __name__ == "__main__":
    main()
