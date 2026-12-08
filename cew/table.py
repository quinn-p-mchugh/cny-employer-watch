"""A searchable, sortable table of every entry in an edition, for the site.

One self-contained HTML page per edition (`docs/tables/<edition>.html`),
with no external scripts or styles. It is built for screen readers and
keyboards first: real form labels, a native table with a caption and
column headers, sort buttons that announce their state, and a live
result count. Without JavaScript the full table still shows.
"""

from __future__ import annotations

import html
from pathlib import Path

from cew.charts import jobs_added, jobs_lost
from cew.compare import Comparison
from cew.events import stage_label
from cew.models import Edition, Entry, Section
from cew.newsletter.select import context_sentence, named_roles
from cew.prose import display_name, readable_text

PAGE_TITLE = "Every business"


def _when(entry: Entry) -> tuple[str, str]:
    """The entry's date for sorting and as printed: promised date, else event date.

    Args:
        entry: An entry.

    Returns:
        (ISO date, date as printed); ("", "") when it gives none.
    """
    if entry.expected_date:
        return entry.expected_date, entry.expected_when
    return entry.event_date, entry.event_when


def _jobs(entry: Entry) -> tuple[int, str]:
    """A signed jobs figure for sorting, and its text.

    Args:
        entry: An entry.

    Returns:
        (jobs added, or minus workers affected; the figure as text).
    """
    if entry.section is Section.LAYOFFS:
        n = jobs_lost(entry)
        return -n, (f"{n:,} affected" if n else "")
    n = jobs_added(entry)
    return n, (f"{n:,} new" if n else "")


def reason_theme_label(entry: Entry) -> str:
    """The reason theme as the reasons chart labels it, or "" if no reason is given.

    Args:
        entry: An entry.

    Returns:
        The label.
    """
    return entry.reason_theme or ("Other reason" if entry.reason else "")


def row_html(entry: Entry, status: str = "", profile: str = "") -> str:
    """One table row, with data attributes for filtering and sorting.

    Args:
        entry: An entry.
        status: "New", "Updated", or "Listed" since the last edition, or "".
        profile: Link to the employer's profile page, or "".

    Returns:
        The row's HTML.
    """
    e = html.escape
    kind = "Opening" if entry.section is Section.EXPANSIONS else "Closing"
    date_key, date_text = _when(entry)
    jobs_key, jobs_text = _jobs(entry)
    pay = "; ".join(f.phrase for f in entry.facts_of("wage"))
    roles = "; ".join(named_roles(entry))
    attrs = {
        "data-kind": kind,
        "data-category": entry.category,
        "data-county": entry.county or "Not stated",
        "data-stage": stage_label(entry.stage),
        "data-pay": "yes" if pay else "no",
        "data-date": date_key,
        "data-jobs": str(jobs_key),
        "data-company": display_name(entry.company),
        "data-town": entry.town,
        "data-theme": reason_theme_label(entry),
        "data-status": status,
    }
    attr_text = " ".join(f'{k}="{e(v)}"' for k, v in attrs.items())
    cells = [
        f'<th scope="row"><a href="{e(profile)}">{e(display_name(entry.company))}</a></th>'
        if profile
        else f'<th scope="row">{e(display_name(entry.company))}</th>',
        f"<td>{e(kind)}</td>",
        f'<td class="what">{e(readable_text(context_sentence(entry), entry))}'
        + (f' <span class="note">Roles: {e(roles)}.</span>' if roles else "")
        + (f' <span class="note">{e(entry.reason[:1].upper() + entry.reason[1:])}.</span>' if entry.reason else "")
        + "</td>",
        f"<td>{e(stage_label(entry.stage))}</td>",
        f"<td>{e(entry.category)}</td>",
        f"<td>{e(', '.join(p for p in (entry.town, entry.county) if p))}</td>",
        f'<td class="num">{e(jobs_text)}</td>',
        f"<td>{e(pay)}</td>",
        f"<td>{e(date_text)}</td>",
    ]
    return f"<tr {attr_text}>" + "".join(cells) + "</tr>"


def _options(values: list[str]) -> str:
    """<option> elements for a filter, after an "All" option.

    Args:
        values: The filter's values.

    Returns:
        HTML.
    """
    return '<option value="">All</option>' + "".join(
        f'<option value="{html.escape(v)}">{html.escape(v)}</option>' for v in values
    )


STYLE = """
/* Always light, to match the report pages and charts it is opened from. */
:root { color-scheme: light; --surface: #ffffff; --plane: #f9f9f9; --ink: #191919; --ink-2: #555555;
  --line: #e7e7e7; --accent: #1b64be; --focus: #1b64be; }
* { box-sizing: border-box; }
body { margin: 0; background: var(--plane); color: var(--ink);
  font: 16px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
main { max-width: 1200px; margin: 0 auto; padding: 16px; }
h1 { font-size: 1.6rem; margin: 0.5rem 0; }
a { color: var(--accent); }
form { display: flex; flex-wrap: wrap; gap: 12px 16px; align-items: end; background: var(--surface);
  padding: 12px; border: 1px solid var(--line); border-radius: 8px; }
label { display: flex; flex-direction: column; font-size: 0.9rem; color: var(--ink-2); gap: 4px; }
label.check { flex-direction: row; align-items: center; gap: 8px; color: var(--ink); }
input, select, button { font: inherit; color: var(--ink); background: var(--surface);
  border: 1px solid var(--ink-2); border-radius: 6px; padding: 6px 8px; min-height: 44px; }
input[type=checkbox] { min-height: auto; width: 20px; height: 20px; }
:focus-visible { outline: 3px solid var(--focus); outline-offset: 2px; }
#count { font-weight: 600; margin: 12px 0; }
.wrap { overflow-x: auto; background: var(--surface); border: 1px solid var(--line); border-radius: 8px; }
table { border-collapse: collapse; width: 100%; min-width: 960px; }
caption { text-align: left; padding: 12px; color: var(--ink-2); }
th, td { text-align: left; vertical-align: top; padding: 10px 12px; border-top: 1px solid var(--line); }
thead th { position: sticky; top: 0; background: var(--surface); border-top: 0; white-space: nowrap; }
thead button { border: 0; background: none; padding: 0; min-height: auto; font-weight: 700; cursor: pointer; }
thead button::after { content: " \\2195"; color: var(--ink-2); }
th[aria-sort=ascending] button::after { content: " \\2191"; }
th[aria-sort=descending] button::after { content: " \\2193"; }
tbody th { font-weight: 700; }
td.num { white-space: nowrap; }
td.what { min-width: 22rem; }
.note { color: var(--ink-2); }
@media (forced-colors: active) { thead button::after { color: CanvasText; } }
"""

SCRIPT = """
(() => {
  const form = document.getElementById("filters");
  const rows = Array.from(document.querySelectorAll("tbody tr"));
  const count = document.getElementById("count");
  const body = document.querySelector("tbody");
  const filters = ["kind", "category", "county", "town", "stage", "theme", "status"]
    .filter(f => form[f]);
  let sort = "";
  function apply() {
    const q = form.q.value.trim().toLowerCase();
    let shown = 0;
    for (const row of rows) {
      const ok = (!q || row.textContent.toLowerCase().includes(q))
        && filters.every(f => !form[f].value || row.dataset[f] === form[f].value)
        && (!form.pay.checked || row.dataset.pay === "yes");
      row.hidden = !ok;
      if (ok) shown++;
    }
    count.textContent = shown + " of " + rows.length + " entries shown";
    const params = new URLSearchParams();
    if (form.q.value.trim()) params.set("q", form.q.value.trim());
    for (const f of filters) if (form[f].value) params.set(f, form[f].value);
    if (form.pay.checked) params.set("pay", "yes");
    if (sort) params.set("sort", sort);
    const query = params.toString();
    history.replaceState(null, "", query ? "?" + query : location.pathname);
  }
  function sortBy(key, asc) {
    const th = document.querySelector('thead button[data-key="' + key + '"]').closest("th");
    document.querySelectorAll("thead th").forEach(h => h.removeAttribute("aria-sort"));
    th.setAttribute("aria-sort", asc ? "ascending" : "descending");
    const numeric = key === "jobs";
    rows.sort((a, b) => {
      const x = a.dataset[key] || "", y = b.dataset[key] || "";
      if (!x && y) return 1;
      if (x && !y) return -1;
      const c = numeric ? Number(x) - Number(y) : x.localeCompare(y);
      return asc ? c : -c;
    });
    rows.forEach(r => body.appendChild(r));
    sort = key + (asc ? "-asc" : "-desc");
  }
  // Filters and sort can come from the link, so charts can open a filtered view.
  const given = new URLSearchParams(location.search);
  if (given.get("q")) form.q.value = given.get("q");
  for (const f of filters) {
    const v = given.get(f);
    if (v && Array.from(form[f].options).some(o => o.value === v)) form[f].value = v;
  }
  form.pay.checked = given.get("pay") === "yes";
  const wanted = /^(company|kind|stage|category|jobs|date)-(asc|desc)$/.exec(given.get("sort") || "");
  if (wanted) sortBy(wanted[1], wanted[2] === "asc");
  form.addEventListener("input", apply);
  form.addEventListener("submit", e => e.preventDefault());
  form.addEventListener("reset", () => setTimeout(apply));
  for (const button of document.querySelectorAll("thead button")) {
    button.addEventListener("click", () => {
      const asc = button.closest("th").getAttribute("aria-sort") !== "ascending";
      sortBy(button.dataset.key, asc);
      apply();
    });
  }
  form.addEventListener("reset", () => { sort = ""; });
  apply();
})();
"""


def _sort_header(label: str, key: str | None) -> str:
    """A column header, with a sort button when the column can be sorted.

    Args:
        label: The column's heading.
        key: The sort key, or None if the column cannot be sorted.

    Returns:
        A <th> element.
    """
    if not key:
        return f'<th scope="col">{label}</th>'
    return f'<th scope="col"><button type="button" data-key="{key}">{label}</button></th>'


def entry_statuses(edition: Edition, comparison: Comparison | None) -> dict[str, str]:
    """Each entry's status since the last edition: "New", "Updated", or "Listed".

    Args:
        edition: The edition.
        comparison: Its comparison with the previous edition, or None.

    Returns:
        Entry key to status; empty for a first edition, which has nothing to compare.
    """
    if comparison is None or comparison.baseline:
        return {}
    added, changed = set(comparison.added), set(comparison.updated)
    return {e.key: "New" if e.key in added else "Updated" if e.key in changed else "Listed" for e in edition.entries}


def table_page(
    edition: Edition, back_link: str, comparison: Comparison | None = None, profiles: dict[str, str] | None = None
) -> str:
    """Build the page.

    Args:
        edition: The edition.
        back_link: Relative link to the edition's report page.
        comparison: The edition compared with the previous one, for the status filter.
        profiles: Entry key to company profile slug, for links on employer names.

    Returns:
        A complete HTML document.
    """
    profiles = profiles or {}
    statuses = entry_statuses(edition, comparison)
    entries = [e for e in edition.entries if e.section is not Section.LABOR_DISPUTES]
    towns = sorted({e.town for e in entries if e.town})
    themes = sorted({reason_theme_label(e) for e in entries if reason_theme_label(e)})
    status_filter = (
        f'<label>Since last edition<select name="status">{_options(["New", "Updated", "Listed"])}</select></label>'
        if statuses
        else ""
    )
    cats = sorted({e.category for e in entries if e.category})
    counties = sorted({e.county or "Not stated" for e in entries})
    stages = sorted({stage_label(e.stage) for e in entries if e.stage})
    headers = "".join(
        _sort_header(label, key)
        for label, key in [
            ("Employer", "company"), ("Type", "kind"), ("What is happening", None), ("Stage", "stage"),
            ("Industry", "category"), ("Place", None), ("Jobs (as stated)", "jobs"), ("Pay", None), ("Date", "date"),
        ]
    )  # fmt: skip
    rows = "\n".join(
        row_html(e, statuses.get(e.key, ""), f"../companies/{profiles[e.key]}.html" if e.key in profiles else "")
        for e in entries
    )
    title = f"{PAGE_TITLE} in the {edition.edition_month} report"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>{STYLE}</style>
</head>
<body>
<main>
<p><a href="{html.escape(back_link)}#charts">Back to the charts</a> ·
<a href="{html.escape(back_link)}">{html.escape(edition.edition_month)} report</a> ·
<a href="../companies/">All company profiles</a></p>
<h1>{html.escape(title)}</h1>
<p>Every opening and closing in NYS DOL's report updated {html.escape(edition.edition_date)}.
Search, filter, and sort to find the employers that matter to you. Figures are as the report states them;
many entries give none.</p>
<form id="filters" role="search" aria-label="Filter entries">
<label>Search<input type="search" name="q" placeholder="Name, town, words in the entry"></label>
<label>Type<select name="kind">{_options(["Opening", "Closing"])}</select></label>
<label>Industry<select name="category">{_options(cats)}</select></label>
<label>County<select name="county">{_options(counties)}</select></label>
<label>Town<select name="town">{_options(towns)}</select></label>
<label>Stage<select name="stage">{_options(stages)}</select></label>
<label>Reason given<select name="theme">{_options(themes)}</select></label>
{status_filter}
<label class="check"><input type="checkbox" name="pay"> Pay stated</label>
<button type="reset">Clear filters</button>
</form>
<p id="count" role="status" aria-live="polite">{len(entries)} entries</p>
<div class="wrap" role="region" aria-labelledby="caption" tabindex="0">
<table>
<caption id="caption">Entries in the {html.escape(edition.edition_month)} edition.
Use the column buttons to sort.</caption>
<thead><tr>{headers}</tr></thead>
<tbody>
{rows}
</tbody>
</table>
</div>
</main>
<script>{SCRIPT}</script>
</body>
</html>
"""


def table_link(edition_id: str) -> str:
    """Markdown linking an edition's site page to its table.

    Args:
        edition_id: The edition.

    Returns:
        A paragraph with the link.
    """
    return f"**[Search, filter, and sort every employer in this edition](../tables/{edition_id}.html)**\n\n"


def write_table(
    docs: Path,
    edition: Edition,
    comparison: Comparison | None = None,
    profiles: dict[str, str] | None = None,
    footer: str = "",
) -> Path:
    """Write an edition's table page.

    Args:
        docs: The `docs/` folder.
        edition: The edition.
        comparison: Its comparison with the previous edition, for the status filter.
        profiles: Entry key to company profile slug.
        footer: HTML added at the end of the page, such as the site footer.

    Returns:
        The page's path.
    """
    folder = docs / "tables"
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{edition.edition_id}.html"
    page = table_page(edition, f"../editions/{edition.edition_id}.html", comparison, profiles)
    if footer:
        page = page.replace("</main>", f"{footer}\n</main>", 1)
    path.write_text(page, encoding="utf-8")
    return path
