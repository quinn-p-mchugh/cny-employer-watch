# CNY Employer Watch

An open archive of NYS DOL's **Central New York Expansions, Contractions and Labor Disputes** report, with a plain record of what changed between editions: who is opening, expanding, closing and laying off in Cayuga, Cortland, Madison, Onondaga and Oswego counties.

DOL's website keeps only the current edition. This repo keeps every one.

## What it does

A GitHub Actions workflow runs twice each weekday afternoon:

1. **Fetch** the current PDF from [DOL's report page](https://dol.ny.gov/statistics-central-ny-expansions-contractions-and-labor-disputes). If it matches an archived file, stop.
2. **Archive** a new PDF as `archive/<latest-update-date>.pdf`.
3. **Parse** every archived edition into entries (company, section, county, workers affected, WARN notices, unions, job and dollar figures) in `data/editions/*.json`.
4. **Compare** each edition with the one before it: new, removed and changed entries (with a word-level diff), section moves, county counts, the stated-layoff total, and sentences that promise a date that has already passed.
5. **Publish** reports to `reports/`, a cumulative `data/entries.csv`, and a GitHub Pages site in `docs/` with an RSS feed.
6. **Open an issue** for each new edition, so watchers get it by email.

No AI is involved. Everything is pattern matching on DOL's own wording.

## Setup (one time)

1. **Settings > Actions > General > Workflow permissions:** choose **Read and write permissions**.
2. **Settings > Pages:** Source **Deploy from a branch**, branch `main`, folder `/docs`.
3. **Actions > Watch DOL report > Run workflow** to test the download from GitHub.
4. To get emails for new editions, **Watch** the repo (Custom > Issues).

## If the automatic download fails

DOL's site may block GitHub's servers. When a download fails, the workflow opens an issue. To add an edition by hand:

1. Download the PDF from DOL's report page (in a browser, use Download, not Share).
2. In this repo, open the `inbox/` folder, then **Add file > Upload files**, and commit.

The workflow names, archives and processes it within a few minutes. Any file name works.

## Running locally

```
pip install -r requirements.txt
python pipeline.py build     # rebuild everything from archive/
python -m pytest -q          # unit, regression, golden-file and doctests
ruff check . && ruff format --check .
python pipeline.py fetch     # try a download
```

If a change to the report is intended, refresh the golden file with
`UPDATE_GOLDEN=1 python -m pytest -q tests/test_compare_and_report.py` and review the diff before committing.

## Code layout

Each module does one job, in pipeline order:

| Module | Job |
|---|---|
| `cew/fetch.py` | Download the PDF from DOL |
| `cew/archive.py` | Validate and store it as `archive/<update-date>.pdf` |
| `cew/layout.py` | PDF word positions to paragraphs in reading order |
| `cew/entries.py` | Paragraphs to entries, joining entries split across columns |
| `cew/extract.py` | Company, county, workers, money, wages, union from entry text |
| `cew/dates.py` | Dates and overdue promises |
| `cew/parse.py` | One PDF to an `Edition` |
| `cew/compare.py` | Added, removed, changed and moved entries |
| `cew/stats.py` | Counts for tables and the feed |
| `cew/report.py` | Markdown report, one function per section |
| `cew/history.py` | `entries.csv` across all editions |
| `cew/site.py` | GitHub Pages site and RSS feed |
| `pipeline.py` | Command line that wires them together |

Shared types live in `cew/models.py`. Docstrings follow the Google style, and `ruff` enforces them.

## Limitations

- The parser reads a two-column Word layout by word position. DOL edits the document by hand, so layout changes can break it. Entries it cannot name are listed under "Parser warnings" in each report, and the tests in `tests/` pin the November 2026 edition's counts.
- Figures are what the report states, found by pattern matching. They are not official employment statistics.
- "Possibly stale wording" is a hint list, not a verdict.
- GitHub turns off scheduled workflows in public repos after 60 days without repository activity. If that happens, re-enable it under **Actions**.

## Licenses

- **Code:** GNU AGPL-3.0 (see `LICENSE`).
- **Reports, data and summaries** in `reports/`, `data/` and `docs/`: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Credit "CNY Employer Watch" and NYS DOL.
- **The PDFs in `archive/`** are NYS Department of Labor's publications, kept here for reference. They are not covered by the licenses above.
