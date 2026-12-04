"""Follow each company across editions and export what is known about it.

Three outputs, rebuilt from scratch on every build:

- `data/companies/<slug>.md`: one profile per company, with every edition
  it appeared in and how its wording changed. These are the history an LLM
  (or a person) cannot get from any single PDF.
- `data/graph.json`: the same facts as nodes and edges (company, town,
  county, category, union, edition), in the plain node-link layout that
  graph tools such as NetworkX, Gephi and Cytoscape read.
- `docs/llms.txt`: an index of the data files for AI tools, following the
  llms.txt convention (https://llmstxt.org).

Entries are linked from one edition to the next with `compare_editions`,
so a renamed entry keeps its history.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from cew.compare import compare_editions, same_text
from cew.events import stage_label
from cew.models import Edition, Entry
from cew.report import entry_line, word_diff
from cew.site import SITE_DESCRIPTION, SITE_TITLE, SiteInfo

GRAPH_FORMAT = "node-link"
"""The graph layout: {"nodes": [...], "edges": [...]}, one object per node and edge."""


@dataclass
class Appearance:
    """One edition's entry for a company.

    Attributes:
        edition: The edition.
        entry: The company's entry in it.
    """

    edition: Edition
    entry: Entry


@dataclass
class Track:
    """A company's entries across editions, oldest first.

    Attributes:
        slug: File-name-safe id, stable as long as the first key is.
        appearances: Its entries, one per edition it appeared in.
    """

    slug: str
    appearances: list[Appearance] = field(default_factory=list)

    @property
    def latest(self) -> Entry:
        """The most recent entry."""
        return self.appearances[-1].entry

    @property
    def first_seen(self) -> str:
        """Id of the first edition with the company."""
        return self.appearances[0].edition.edition_id

    @property
    def last_seen(self) -> str:
        """Id of the last edition with the company."""
        return self.appearances[-1].edition.edition_id


def slugify(key: str) -> str:
    """Make a file-name-safe id from an entry key.

    Args:
        key: An entry key.

    Returns:
        Lower-case letters, digits and hyphens.

    Examples:
        >>> slugify("CHARCOAL GRILL & MODERN BUFFET #2")
        'charcoal-grill-modern-buffet-2'
    """
    return re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")


def _new_track(key: str, used: set[str]) -> Track:
    """Start a track with a slug not used yet."""
    slug, n = slugify(key), 2
    while slug in used:
        slug, n = f"{slugify(key)}-{n}", n + 1
    used.add(slug)
    return Track(slug=slug)


def track_companies(editions: list[Edition]) -> list[Track]:
    """Link each edition's entries to the previous edition's.

    Args:
        editions: Editions, oldest first.

    Returns:
        One track per company, in order of first appearance.
    """
    tracks: list[Track] = []
    used: set[str] = set()
    by_key: dict[str, Track] = {}
    previous: Edition | None = None
    for edition in editions:
        matches = compare_editions(previous, edition).matches if previous else {}
        current: dict[str, Track] = {}
        for entry in edition.entries:
            old_key = matches.get(entry.key)
            track = by_key[old_key] if old_key else _new_track(entry.key, used)
            if not old_key:
                tracks.append(track)
            track.appearances.append(Appearance(edition, entry))
            current[entry.key] = track
        by_key, previous = current, edition
    return tracks


def _fact_lines(entry: Entry) -> list[str]:
    """One line per classified number, skipping unclassified ones."""
    return [f"- {f.phrase} ({f.kind.replace('_', ' ')})" for f in entry.facts if f.kind not in ("other", "durations")]


def _timeline(track: Track) -> list[str]:
    """Each appearance, with the text or how it changed."""
    lines: list[str] = []
    previous: Entry | None = None
    for a in track.appearances:
        e = a.entry
        lines += [f"### {a.edition.edition_id} ({a.edition.edition_month}), {e.section.title}", ""]
        if previous is None:
            lines.append(e.text)
        elif same_text(previous.text, e.text):
            lines.append("Unchanged.")
        else:
            diff = word_diff(previous.text, e.text)
            lines.append(f"Changed (removed words ~~struck~~, added words **bold**): {diff}")
        lines.append("")
        previous = e
    return lines


def company_profile(track: Track, latest_edition: str) -> str:
    """Write one company's profile.

    Args:
        track: The company's entries.
        latest_edition: Id of the newest edition, to say whether the
            company is still listed.

    Returns:
        Markdown.
    """
    e = track.latest
    still = "yes" if track.last_seen == latest_edition else f"no (last listed {track.last_seen})"
    details = [
        ("Category", e.category),
        ("Town", e.town),
        ("County", e.county),
        ("Addresses", "; ".join(e.addresses)),
        ("Section", e.section.title),
        ("Stage", stage_label(e.stage)),
        ("Reason given", e.reason),
        ("Union", e.union),
        ("Workers affected (as stated)", str(e.workers_affected or "")),
        ("Promised date", e.expected_when),
        ("WARN notice", "yes" if e.warn_notice else ""),
        ("In the latest edition", still),
        ("First listed in this archive", track.first_seen),
        ("Editions listed in", str(len(track.appearances))),
    ]
    lines = [f"# {e.company}", "", f"Summary line: {entry_line(e)}", ""]
    lines += [f"- **{name}:** {value}" for name, value in details if value]
    facts = _fact_lines(e)
    if facts:
        lines += ["", "## Figures in the latest entry", "", *facts]
    lines += ["", "## Timeline", "", *_timeline(track)]
    lines += ["Source: NYS DOL, Central New York Expansions, Contractions and Labor Disputes.", ""]
    return "\n".join(lines)


def _node(nodes: dict[str, dict], kind: str, label: str, **attrs: object) -> str:
    """Add a node once and return its id."""
    node_id = f"{kind}:{slugify(label)}"
    nodes.setdefault(node_id, {"id": node_id, "type": kind, "label": label, **attrs})
    return node_id


def _company_edges(track: Track, nodes: dict[str, dict], edges: list[dict]) -> None:
    """Add a company's node and its edges to places, category, union and editions."""
    e = track.latest
    company = f"company:{track.slug}"
    nodes[company] = {
        "id": company,
        "type": "company",
        "label": e.company,
        "profile": f"companies/{track.slug}.md",
        "first_seen": track.first_seen,
        "last_seen": track.last_seen,
    }
    if e.county:
        county = _node(nodes, "county", e.county)
        if e.town:
            town = _node(nodes, "town", e.town)
            edges.append({"source": company, "target": town, "type": "located_in"})
            edges.append({"source": town, "target": county, "type": "in_county"})
        else:
            edges.append({"source": company, "target": county, "type": "located_in"})
    if e.category:
        edges.append({"source": company, "target": _node(nodes, "category", e.category), "type": "in_category"})
    if e.union:
        edges.append({"source": company, "target": _node(nodes, "union", e.union), "type": "represented_by"})
    for a in track.appearances:
        edition = _node(nodes, "edition", a.edition.edition_id, month=a.edition.edition_month)
        edge = {"source": company, "target": edition, "type": "listed_in", "section": a.entry.section.value}
        if a.entry.workers_affected:
            edge["workers_affected"] = a.entry.workers_affected
        jobs = [f.value for f in a.entry.facts_of("jobs_new") if f.value]
        if jobs:
            edge["jobs_new_max"] = max(jobs)
        edges.append(edge)


def graph(tracks: list[Track]) -> dict:
    """Build the knowledge graph.

    Args:
        tracks: Company tracks.

    Returns:
        {"format", "nodes", "edges"}, ready for `json.dumps`.
    """
    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    for track in tracks:
        _company_edges(track, nodes, edges)
    unique_edges = list({json.dumps(e, sort_keys=True): e for e in edges}.values())
    return {"format": GRAPH_FORMAT, "nodes": list(nodes.values()), "edges": unique_edges}


def llms_txt(site: SiteInfo, editions: list[Edition]) -> str:
    """Write the llms.txt index of data files.

    Args:
        site: Site locations.
        editions: Editions, oldest first.

    Returns:
        The file's text.
    """
    raw = f"https://raw.githubusercontent.com/{site.repo}/main"
    latest = editions[-1].edition_id
    lines = [
        f"# {SITE_TITLE}",
        "",
        f"> {SITE_DESCRIPTION} Figures are pulled from DOL's wording by pattern matching; "
        "check the original PDF before relying on one.",
        "",
        "## Data",
        "",
        f"- [Latest edition, parsed]({raw}/data/editions/{latest}.json): every entry with company, section, "
        "town, county, addresses, category and classified figures (jobs, money, wages, area).",
        f"- [Latest report]({raw}/reports/{latest}.md): what changed since the previous edition.",
        f"- [Company profiles]({raw}/data/companies/README.md): one Markdown file per company with its history "
        "across editions.",
        f"- [Knowledge graph]({raw}/data/graph.json): companies, towns, counties, categories, unions and "
        "editions as nodes and edges.",
        f"- [All entries]({raw}/data/entries.csv): one row per company ever listed.",
        "",
        "## Optional",
        "",
        f"- [Field definitions]({raw}/docs/DATA.md)",
        f"- [Source code](https://github.com/{site.repo})",
        "",
    ]
    return "\n".join(lines)


def profile_slugs(tracks: list[Track]) -> dict[str, dict[str, str]]:
    """Map each edition's entry keys to their company profile slug.

    Args:
        tracks: Company tracks.

    Returns:
        Edition id to {entry key: slug}.
    """
    slugs: dict[str, dict[str, str]] = {}
    for track in tracks:
        for a in track.appearances:
            slugs.setdefault(a.edition.edition_id, {})[a.entry.key] = track.slug
    return slugs


def site_profile(track: Track, latest_edition: str, repo: str) -> str:
    """A company profile as a site page, with links to its editions and the table.

    Args:
        track: The company's entries.
        latest_edition: Id of the newest edition.
        repo: GitHub "owner/name", for the data file link.

    Returns:
        Markdown with front matter.
    """
    title = track.latest.company.replace('"', "'")
    body = company_profile(track, latest_edition)
    for a in track.appearances:
        ed = a.edition
        heading = f"### {ed.edition_id} ({ed.edition_month}), "
        body = body.replace(heading, f"### [{ed.edition_id} ({ed.edition_month})](../editions/{ed.edition_id}.html), ")
    last = track.last_seen
    links = (
        f"[Every employer in the {last} edition](../tables/{last}.html) · "
        f"[All company profiles](./) · [Data file](https://github.com/{repo}/blob/main/data/companies/{track.slug}.md)"
    )
    return f'---\ntitle: "{title}"\n---\n\n{body}\n{links}\n'


def site_index(tracks: list[Track], latest_edition: str) -> str:
    """The site's list of every company profile.

    Args:
        tracks: Company tracks.
        latest_edition: Id of the newest edition.

    Returns:
        Markdown with front matter.
    """
    lines = ["---", 'title: "Company profiles"', "---", "", "# Company profiles", "",
             f"{len(tracks)} companies, each with its history across editions. Latest edition: {latest_edition}.",
             ""]  # fmt: skip
    for track in sorted(tracks, key=lambda t: t.latest.company):
        marker = "" if track.last_seen == latest_edition else f" (last listed {track.last_seen})"
        lines.append(f"- [{track.latest.company}]({track.slug}.html){marker}")
    return "\n".join([*lines, "", "[Back to the site](../)", ""])


def write_knowledge(root: Path, site: SiteInfo, editions: list[Edition]) -> list[Track]:
    """Write company profiles (data files and site pages), the graph and llms.txt.

    Args:
        root: Repository root.
        site: Site locations.
        editions: Editions that passed the sanity checks, oldest first.

    Returns:
        The company tracks, for the newsletter.
    """
    tracks = track_companies(editions)
    latest = editions[-1].edition_id
    folder = root / "data" / "companies"
    shutil.rmtree(folder, ignore_errors=True)
    folder.mkdir(parents=True)
    index = ["# Company profiles", "", f"{len(tracks)} companies. Latest edition: {latest}.", ""]
    for track in sorted(tracks, key=lambda t: t.slug):
        (folder / f"{track.slug}.md").write_text(company_profile(track, latest), encoding="utf-8")
        marker = "" if track.last_seen == latest else f" (last listed {track.last_seen})"
        index.append(f"- [{track.latest.company}]({track.slug}.md){marker}")
    (folder / "README.md").write_text("\n".join([*index, ""]), encoding="utf-8")
    pages = root / "docs" / "companies"
    shutil.rmtree(pages, ignore_errors=True)
    pages.mkdir(parents=True)
    for track in tracks:
        (pages / f"{track.slug}.md").write_text(site_profile(track, latest, site.repo), encoding="utf-8")
    (pages / "index.md").write_text(site_index(tracks, latest), encoding="utf-8")
    (root / "data" / "graph.json").write_text(
        json.dumps(graph(tracks), indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (root / "docs" / "llms.txt").write_text(llms_txt(site, editions), encoding="utf-8")
    return tracks
