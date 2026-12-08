"""Follow each company across editions and export what is known about it.

Three outputs, rebuilt from scratch on every build:

- `docs/companies/<slug>.md`: one profile per company, with every edition
  it appeared in and how its wording changed. These are the history an LLM
  (or a person) cannot get from any single PDF. The site shows them as
  pages; on GitHub they read as plain Markdown.
- `data/graph.json`: the same facts as nodes and edges (company, town,
  county, category, union, edition), in the plain node-link layout that
  graph tools such as NetworkX, Gephi, and Cytoscape read.
- `docs/llms.txt`: an index of the data files for AI tools, following the
  llms.txt convention (https://llmstxt.org).

Entries are linked from one edition to the next with `compare_editions`,
so a renamed entry keeps its history.
"""

from __future__ import annotations

import json
import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from cew.changes import change_text, word_diff
from cew.compare import compare_editions, same_text
from cew.events import stage_label
from cew.models import Edition, Entry, Section
from cew.prose import bold_name, display_name, entry_anchor, linked, long_date, readable_text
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
        Lower-case letters, digits, and hyphens.

    Examples:
        >>> slugify("CHARCOAL GRILL & MODERN BUFFET #2")
        'charcoal-grill-modern-buffet-2'
    """
    return re.sub(r"[^a-z0-9]+", "-", key.lower()).strip("-")


def _new_track(key: str, used: set[str]) -> Track:
    """Start a track with a slug not used yet.

    Args:
        key: The first entry key of the company.
        used: Slugs already taken; the new one is added.

    Returns:
        An empty track with its slug.
    """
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


FACT_LABELS = {
    "jobs_new": "new jobs",
    "jobs_lost": "jobs lost or affected",
    "jobs_retained": "jobs kept",
    "jobs_existing": "current jobs",
    "jobs": "jobs",
    "money": "money",
    "wage": "pay",
    "area_sqft": "building size",
    "feet": "size or length",
    "acres": "land",
    "power_mw": "power",
    "percent": "percentage",
    "rooms": "rooms",
    "housing_units": "homes",
    "locations": "locations",
    "floors": "floors",
    "contracts": "contracts or grants",
}
"""Plain names for each kind of figure, for profile pages."""

SECTION_PLAIN = {
    Section.EXPANSIONS: "openings and expansions",
    Section.LAYOFFS: "layoffs and closings",
    Section.LABOR_DISPUTES: "strikes and union activity",
}
"""The report's sections in plain words."""

Link = Callable[[Edition], str]
"""Returns the address of an edition's page, or "" for no link."""


def _fact_lines(entry: Entry) -> list[str]:
    """One line per classified figure, such as "- **Building size:** 80,000-square-foot".

    Args:
        entry: An entry.

    Returns:
        Markdown list lines.
    """
    return [f"- **{FACT_LABELS[f.kind].capitalize()}:** {f.phrase}" for f in entry.facts if f.kind in FACT_LABELS]


def edition_heading(edition: Edition) -> str:
    """A report's name in words, such as "The November 2026 report (November 23, 2026)".

    Args:
        edition: An edition.

    Returns:
        The heading text.
    """
    return f"The {edition.edition_month} report ({long_date(edition.edition_date)})"


def _entry_link(link: Link, appearance: Appearance) -> str:
    """The address of a company's own line in a report page, or "".

    Args:
        link: Address of each edition's page.
        appearance: The company in one report.

    Returns:
        The address with the entry's anchor.
    """
    url = link(appearance.edition)
    return f"{url}#{entry_anchor(appearance.entry)}" if url else ""


def latest_change(track: Track, latest_edition: str, link: Link) -> list[str]:
    """What changed in a company's last report, compared with the report that listed it before.

    The facts that changed come first, in plain words ("Stage changed from
    planned to opened"); then the paragraph word by word, removed words
    struck through and added words in bold.

    Args:
        track: The company's entries.
        latest_edition: Id of the newest edition.
        link: Address of each edition's page.

    Returns:
        Markdown lines, or none when the company was listed only once or its
        text did not change. Companies no longer listed get it too: it shows
        their last update before they dropped off.
    """
    if len(track.appearances) < 2:
        return []
    before, now = track.appearances[-2], track.appearances[-1]
    if same_text(before.entry.text, now.entry.text):
        return []
    report = linked(f"report of {long_date(before.edition.edition_date)}", _entry_link(link, before))
    name = display_name(now.entry.company)
    lines = ["## What changed", "", f"*Compared with the {report}, where {name} had its previous entry.*", ""]
    facts = change_text(before.entry, now.entry) or "Only the wording changed. No dates, figures, or stages changed."
    old, new = readable_text(before.entry.text, before.entry), readable_text(now.entry.text, now.entry)
    lines += [
        f"- **In short:** {facts}",
        f"- **Exact wording** (crossed out: removed; bold: added): {word_diff(old, new)}",
        "",
    ]
    return lines


def latest_entry(track: Track, latest_edition: str, link: Link) -> list[str]:
    """The company's latest entry, under a fixed heading, with a line saying which report it is from.

    Args:
        track: The company's entries.
        latest_edition: Id of the newest edition.
        link: Address of each edition's page.

    Returns:
        Markdown lines.
    """
    last = track.appearances[-1]
    report = linked(f"report of {long_date(last.edition.edition_date)}", _entry_link(link, last))
    if track.last_seen == latest_edition:
        source = f"*From the state Department of Labor's {report}, the latest.*"
    else:
        source = f"*From the state Department of Labor's {report}. Later reports no longer list it.*"
    return ["## Latest entry", "", source, "", bold_name(readable_text(last.entry.text, last.entry), last.entry), ""]


def _timeline(track: Track, link: Link) -> list[str]:
    """Each report that lists the company, with its text or what changed.

    Args:
        track: The company's entries.
        link: Address of each edition's page.

    Returns:
        Markdown lines, one heading and paragraph per report.
    """
    lines: list[str] = []
    previous: Entry | None = None
    for a in track.appearances:
        e = a.entry
        heading = edition_heading(a.edition)
        url = _entry_link(link, a)
        lines += [f"### [{heading}]({url})" if url else f"### {heading}", ""]
        text = readable_text(e.text, e)
        if previous is None:
            lines.append(f"Listed under {SECTION_PLAIN[e.section]}. {text}")
        elif same_text(previous.text, e.text):
            lines.append("No change from the report before.")
        else:
            moved = "" if previous.section is e.section else f"Moved to {SECTION_PLAIN[e.section]}. "
            diff = word_diff(readable_text(previous.text, previous), text)
            lines.append(f"{moved}What changed (removed words struck through, added words in bold): {diff}")
        lines.append("")
        previous = e
    return lines


def _status(track: Track, latest_edition: str) -> str:
    """How long the archive has listed the company, and whether it still does.

    Args:
        track: The company's entries.
        latest_edition: Id of the newest edition.

    Returns:
        One sentence.
    """
    first = long_date(track.first_seen[:10])
    count = len(track.appearances)
    listed = f"Listed in {count} reports since {first}." if count > 1 else f"First listed on {first}."
    if track.last_seen == latest_edition:
        return f"{listed} It is in the latest report."
    return f"{listed} It is not in the latest report; it was last listed on {long_date(track.last_seen[:10])}."


def profile_titles(tracks: list[Track]) -> dict[str, str]:
    """Name each profile, adding the place when several share a name.

    Two Starbucks become "Starbucks, North Syracuse" and "Starbucks,
    Camillus". If the town is shared too, the street address is added.

    Args:
        tracks: Company tracks.

    Returns:
        Slug to title.
    """

    def where(t: Track, detail: int) -> str:
        """Where a company is, in more detail at each level.

        Args:
            t: The company's track.
            detail: 1 for the town (or county), 2 to add the street address.

        Returns:
            The place, or "".
        """
        e = t.latest
        parts = [e.town or (f"{e.county} County" if e.county else "")]
        if detail > 1:
            parts.append(e.addresses[0] if e.addresses else "")
        return ", ".join(x for x in parts if x)

    titles = {t.slug: display_name(t.latest.company) for t in tracks}
    for detail in (1, 2):
        counts: dict[str, int] = {}
        for title in titles.values():
            counts[title] = counts.get(title, 0) + 1
        for t in tracks:
            base = display_name(t.latest.company)
            if counts[titles[t.slug]] > 1 and where(t, detail):
                titles[t.slug] = f"{base}, {where(t, detail)}"
    return titles


def company_profile(track: Track, latest_edition: str, link: Link = lambda _: "", title: str = "") -> str:
    """Write one company's profile in plain words.

    Args:
        track: The company's entries.
        latest_edition: Id of the newest edition, to say whether the
            company is still listed.
        link: Address of each edition's page, for the history headings.
        title: The page heading; the company's name when empty.

    Returns:
        Markdown.
    """
    e = track.latest
    where = ", ".join(x for x in (e.town, f"{e.county} County" if e.county else "") if x)
    details = [
        ("Industry", e.category),
        ("Where", where),
        ("Address", "; ".join(e.addresses)),
        ("Part of the report", SECTION_PLAIN[e.section].capitalize()),
        ("Stage", stage_label(e.stage)),
        ("Reason given", e.reason),
        ("Union", e.union),
        ("Workers affected", f"{e.workers_affected:,}" if e.workers_affected else ""),
        ("Expected", e.expected_when),
        ("WARN notice filed", "yes" if e.warn_notice else ""),
    ]
    lines = [f"# {title or display_name(e.company)}", "", _status(track, latest_edition), ""]
    lines += latest_entry(track, latest_edition, link)
    lines += latest_change(track, latest_edition, link)
    lines += ["## Key facts", "", *[f"- **{name}:** {value}" for name, value in details if value], ""]
    facts = _fact_lines(e)
    if facts:
        lines += ["## Figures in the latest entry", "", *facts, ""]
    if len(track.appearances) > 1:
        lines += ["## History", "", *_timeline(track, link)]
    else:
        url = _entry_link(link, track.appearances[0])
        heading = edition_heading(track.appearances[0].edition)
        name = "t" + heading[1:]  # "the November 2026 report (...)", keeping the month's capital
        lines += [f"Listed only in [{name}]({url})." if url else f"Listed only in {name}.", ""]
    lines += [
        "Source: the New York State Department of Labor's report on Central New York employers "
        "(Expansions, Contractions and Labor Disputes).",
        "",
    ]
    return "\n".join(lines)


def _node(nodes: dict[str, dict], kind: str, label: str, **attrs: object) -> str:
    """Add a node once and return its id.

    Args:
        nodes: Nodes by id; updated in place.
        kind: Node type, such as "county".
        label: Its name.
        **attrs: More fields for the node.

    Returns:
        The node id, such as "county:onondaga".
    """
    node_id = f"{kind}:{slugify(label)}"
    nodes.setdefault(node_id, {"id": node_id, "type": kind, "label": label, **attrs})
    return node_id


def _company_edges(track: Track, nodes: dict[str, dict], edges: list[dict]) -> None:
    """Add a company's node and its edges to places, category, union, and editions.

    Args:
        track: The company's entries.
        nodes: Nodes by id; updated in place.
        edges: Edges; updated in place.
    """
    e = track.latest
    company = f"company:{track.slug}"
    nodes[company] = {
        "id": company,
        "type": "company",
        "label": e.company,
        "profile": f"docs/companies/{track.slug}.md",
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
        edge: dict[str, Any] = {
            "source": company, "target": edition, "type": "listed_in", "section": a.entry.section.value
        }  # fmt: skip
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
        "town, county, addresses, category, and classified figures (jobs, money, wages, area).",
        f"- [Latest report]({raw}/docs/editions/{latest}.md): what changed since the previous edition.",
        f"- [Company profiles]({raw}/docs/companies/index.md): one Markdown file per company with its history "
        "across editions.",
        f"- [Knowledge graph]({raw}/data/graph.json): companies, towns, counties, categories, unions, and "
        "editions as nodes and edges.",
        f"- [All entries]({raw}/docs/data/entries.csv): one row per company ever listed.",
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


def site_profile(track: Track, latest_edition: str, repo: str, title: str = "") -> str:
    """A company profile as a site page, with links to its editions and the table.

    Args:
        track: The company's entries.
        latest_edition: Id of the newest edition.
        repo: GitHub "owner/name", for the data file link.
        title: The page title (see `profile_titles`); the company's name when empty.

    Returns:
        Markdown with front matter.
    """
    title = title or display_name(track.latest.company)
    body = company_profile(track, latest_edition, lambda ed: f"../editions/{ed.edition_id}.html", title)
    title = title.replace('"', "'")
    last = next(a.edition for a in reversed(track.appearances))
    links = [
        f"[Every business in the {last.edition_month} report](../tables/{last.edition_id}.html)",
        "[All company profiles](./)",
        f"[This page as plain text](https://github.com/{repo}/blob/main/docs/companies/{track.slug}.md)",
    ]
    return f'---\ntitle: "{title}"\n---\n\n{body}\n' + "\n".join(f"- {x}" for x in links) + "\n"


def site_index(tracks: list[Track], latest_edition: str) -> str:
    """The site's list of every company profile.

    Args:
        tracks: Company tracks.
        latest_edition: Id of the newest edition.

    Returns:
        Markdown with front matter.
    """
    lines = ["---", 'title: "Company profiles"', "---", "", "# Company profiles", "",
             f"Every business the reports have listed, {len(tracks)} in all. Each page tells what the reports "
             "say about it and how that changed from one report to the next. Businesses no longer in the "
             f"latest report ({long_date(latest_edition[:10])}) show when they were last listed.",
             ""]  # fmt: skip
    titles = profile_titles(tracks)
    for track in sorted(tracks, key=lambda t: titles[t.slug].lower()):
        marker = "" if track.last_seen == latest_edition else f" (last listed {long_date(track.last_seen[:10])})"
        lines.append(f"- [{titles[track.slug]}]({track.slug}.html){marker}")
    return "\n".join([*lines, "", "[Back to the home page](../)", ""])


def write_knowledge(root: Path, site: SiteInfo, editions: list[Edition]) -> list[Track]:
    """Write company profile pages, the graph, and llms.txt.

    Args:
        root: Repository root.
        site: Site locations.
        editions: Editions that passed the sanity checks, oldest first.

    Returns:
        The company tracks, for the newsletter.
    """
    tracks = track_companies(editions)
    latest = editions[-1].edition_id
    pages = root / "docs" / "companies"
    shutil.rmtree(pages, ignore_errors=True)
    pages.mkdir(parents=True)
    titles = profile_titles(tracks)
    for track in tracks:
        page = site_profile(track, latest, site.repo, titles[track.slug])
        (pages / f"{track.slug}.md").write_text(page, encoding="utf-8")
    (pages / "index.md").write_text(site_index(tracks, latest), encoding="utf-8")
    (root / "data").mkdir(parents=True, exist_ok=True)
    (root / "data" / "graph.json").write_text(
        json.dumps(graph(tracks), indent=1, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    (root / "docs" / "llms.txt").write_text(llms_txt(site, editions), encoding="utf-8")
    return tracks
