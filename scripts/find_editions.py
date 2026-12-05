"""Find past editions of the report on DOL's server and in the Wayback Machine.

Backfill helper. Run it from the repository root on a machine that can
reach dol.ny.gov and web.archive.org:

    python scripts/find_editions.py

It probes DOL's dated upload folders (documents/YYYY/MM/expcont[_N].pdf),
asks the Wayback Machine for every archived copy of those files and of the
report page, downloads each PDF, and copies new, readable editions to inbox/.
Files already in archive/ (same bytes or same text), scans and other PDFs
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
    """GET a URL, returning None on 404 or after three failed tries."""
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
    """Every dated DOL upload path the report could have used."""
    today = date.today()
    return [
        DOL.format(year=y, month=m, suffix=s)
        for y in range(FIRST_YEAR, today.year + 1)
        for m in range(1, 13)
        if (y, m) <= (today.year, today.month)
        for s in SUFFIXES
    ]


def wayback_candidates() -> list[str]:
    """Wayback Machine copies of report files and the report page, one per distinct capture."""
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
    """Return (status, update date) for a downloaded PDF."""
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


def main() -> None:
    """Probe, download, classify and copy new editions to inbox/."""
    root = Path(__file__).resolve().parent.parent
    work = root / "backfill-downloads"
    work.mkdir(exist_ok=True)
    known = fingerprints(root / "archive")
    known_files = {h["file"] for h in known.values()}
    known_texts = {h["text"] for h in known.values()}

    candidates = dol_candidates()
    print(f"Probing {len(candidates)} DOL paths", flush=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        dol_hits = [(u, b) for u, b in zip(candidates, pool.map(get, candidates), strict=True) if b]
    print(f"DOL hits: {len(dol_hits)}", flush=True)
    wayback = wayback_candidates()
    print(f"Downloading {len(wayback)} Wayback captures", flush=True)
    hits = dol_hits + [(u, get(u)) for u in wayback]

    seen: dict[str, str] = {}
    manifest = []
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
            text = text_fingerprint(path)
            if text in known_texts:
                entry["status"] = "duplicate text of another download"
            else:
                known_texts.add(text)
                source = "dol" if "dol.ny.gov/system" in url and "web.archive" not in url else "wayback"
                target = root / "inbox" / f"{update}-{source}-{digest[:8]}.pdf"
                target.write_bytes(body)
                entry["inbox"] = target.name
        manifest.append(entry)
        print(json.dumps(entry), flush=True)

    manifest.sort(key=lambda e: (e.get("update_date") or "9999", e["url"]))
    (root / "backfill-manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8")
    added = [e for e in manifest if e.get("inbox")]
    print(f"\n{len(added)} new editions copied to inbox/", flush=True)
    for e in added:
        print(f"  {e['update_date']}  {e['inbox']}  {e['url']}")


if __name__ == "__main__":
    main()
