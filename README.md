# CNY Employer Watch

An open archive of NYS DOL's **Central New York Expansions, Contractions and Labor Disputes** report, a plain record of what changed between editions, and a ready-to-paste newsletter for each new edition. It covers who is opening, expanding, closing and laying off in Cayuga, Cortland, Madison, Onondaga and Oswego counties.

DOL's website keeps only the current edition. This repo keeps every one.

## What it does

A GitHub Actions workflow runs twice each weekday afternoon:

1. **Fetch** the current PDF from [DOL's report page](https://dol.ny.gov/statistics-central-ny-expansions-contractions-and-labor-disputes). If it matches an archived file, stop.
2. **Archive** a new PDF as `archive/<latest-update-date>.pdf`.
3. **Parse** every archived edition into entries in `data/editions/*.json`: company, section, town, county, street addresses, industry, WARN notices, unions, promised dates, and every number in the text with what it counts (new jobs, jobs lost, pay, dollars, square feet and so on).
4. **Check** each edition looks sane. One that does not (far too few entries, an empty section) is held back and an issue is opened, so a broken parse is never published.
5. **Compare** each edition with the one before it: new, removed, changed and renamed entries (with a word-level diff), section moves, county counts, the stated-layoff total, and promises whose date has passed.
6. **Publish** a GitHub Pages site in `docs/`: a report per edition, charts, a searchable table, company profiles, a cumulative `entries.csv` and an RSS feed, plus a knowledge graph in `data/`.
7. **Draft the newsletter** for each new edition in `newsletter/`, and open an issue containing it, so it arrives by email ready to paste into Substack.

The facts and lists come only from DOL's own wording. A free AI model writes just the short summary paragraphs in the newsletter, and the workflow throws out any paragraph that uses a number not in the report. Without an AI key, or if every model fails, the draft goes out without those paragraphs.

## What the newsletter contains

In this order by default; `[layout] order` in `newsletter.toml` changes it.

1. **Intro:** a short AI-written opening on the edition as a whole.
2. **At a glance:** counts of openings, closings, workers affected and WARN notices.
3. **Chart:** one by default, the sector scorecard on a first edition and "what changed" after that. The other charts are offered at the bottom of the draft issue, ready to paste in (see below).
4. **Top stories:** the edition's biggest developments, each retold in two or three sentences from that entry's text, with its place, stage and main figures. If the AI step fails, DOL's own first sentences are used, credited.
5. **Patterns this edition:** an AI paragraph on industries, stages and the reasons businesses gave, then the plain list of reasons given for layoffs and closings ("due to recent tariffs").
6. **A section per audience** (below). Each line shows what is happening (stage, figures, dates) and DOL's own first sentence in italics.
7. **Promises to watch:** openings and closings due in the next six months, and promised dates that have passed without the report saying what happened.

## Who the newsletter is for

One newsletter, with a section for each reader. Each section's filters, fields and order are set in `newsletter.toml`. A company is listed once, under the first section it fits (`repeat_companies` changes this):

| Section | What it lists |
|---|---|
| Job seekers | Employers hiring, how many, pay when stated, when |
| Recruiters and staffing firms | Layoffs and closings, WARN notices, unions |
| Real estate and property owners | Sites being built, expanded or emptied, with addresses and project sizes |
| Contractors and the building trades | Projects with square footage, acreage, dollars and timing |
| Businesses that sell to businesses | New and growing businesses that will need suppliers |
| Career centers, colleges and workforce boards | Workers needing retraining, and what growing employers want |

## Setup (one time, about 15 minutes)

1. **Settings > Actions > General > Workflow permissions:** choose **Read and write permissions**.
2. **Settings > Pages:** under "Build and deployment", set Source to **GitHub Actions**. Then **Actions > Publish site > Run workflow** once. The site appears at `https://<owner>.github.io/<repo>/` within a few minutes. (Not "Deploy from a branch": GitHub does not rebuild that kind of site when a workflow commits, so it would miss new editions. `.github/workflows/pages.yml` publishes after every watch run instead.)
3. **AI summaries (optional, free):**
   1. Make an account at [openrouter.ai](https://openrouter.ai) and create an API key. No payment is needed for free models.
   2. In this repo, go to **Settings > Secrets and variables > Actions > New repository secret**. Name it `OPENROUTER_API_KEY` and paste the key.
4. **Actions > Watch DOL report > Run workflow** to test the download from GitHub.
5. To get emails, **Watch** the repo (Custom > Issues).

## Each new edition (about 5 minutes)

1. You get an email for a **"Newsletter draft: <date>"** issue.
2. Open the issue on GitHub, select the draft from its title down to the line before "Notes", and copy it.
3. In Substack, start a new post and paste. Copying the rendered issue (not the raw Markdown) should keep headings, bold text, lists and links. Check this on your first edition.
4. Read it over, then publish or schedule it.
5. Close the issue.

Substack has no official way to post through code, so this last step stays manual. Unofficial tools that log in with your browser cookies exist, but they break often and risk your account.

## What needs you, and when

The workflow only opens an issue when something needs a person:

| Issue | What to do |
|---|---|
| Newsletter draft | Paste it into Substack (above). |
| Download from DOL failed | DOL's site blocked GitHub or was down. Download the PDF in a browser and upload it to `inbox/` (Add file > Upload files). Any file name works. |
| Pipeline needs a look | An upload was not the report, a PDF would not parse, or an edition failed the sanity checks. The issue says which. If DOL changed the layout, see [CONTRIBUTING.md](CONTRIBUTING.md). |
| No new DOL edition in 45 days | GitHub turns off scheduled workflows after 60 days without a commit. Check DOL's page; upload a PDF to `inbox/` if there is a new one. |

Each report also lists **Unclassified numbers**: figures the parser could not label. If one should have been a jobs figure, add its noun or verb to `config/facts.toml`. No code changes are needed.

## Charts

Every chart is made for every edition and shown on the site. The draft includes the ones named in `[charts] include` (by default just `lead`); the draft issue lists the rest under "More charts you can add", each with its image, alt text and its numbers in words, ready to paste in.

| Name | Shows | Mainly for |
|---|---|---|
| `sectors` | Openings, closings, and stated jobs added and lost, by industry | Everyone |
| `changes` | New, updated and dropped entries by industry (second edition on) | Everyone |
| `upcoming` | Openings and closings due in the next months, by employer | Job seekers, recruiters |
| `layoffs` | Layoffs and closings, newest first, with workers affected and WARN notices | Recruiters, career centers |
| `towns` | Openings and closings in the busiest towns | Real estate, business-to-business sellers |
| `projects` | Projects not yet open, by promised date, with passed dates marked | Contractors, real estate |
| `reasons` | Reasons given for layoffs and closings, by theme | Career centers, workforce boards |
| `employers` | Employers adding and cutting the most jobs | Job seekers, recruiters |
| `pipeline` | Projects by stage, proposed to opened | Real estate, contractors |
| `counties` | Openings and closings by county | Site |
| `trend` | Openings and closings per edition (third edition on) | Everyone |

`lead` means `sectors` on a first edition and `changes` after that.

**Honest scales.** The report rarely names job types and often gives no jobs figure, so jobs charts say "as stated" and the scorecard notes that totals undercount. Projects above `megaproject_jobs` (Micron's 9,000) are left out of jobs bars and named in the subtitle, and entries whose latest year is older than `recent_years` (old news DOL still carries) do not count toward jobs.

**Accessibility.** Charts are made with [Altair](https://altair-viz.github.io/) (Vega-Lite) and saved in `docs/charts/<edition>/` as a PNG, an interactive page and JSON:

- Openings and closings sit in separate panels or rows with text labels, so color is never the only cue.
- Every bar and point is labeled. The blue and orange pair was checked for colorblind readers.
- Large text on a solid white background, readable on a phone and in dark-mode email.
- Each mark has its own screen-reader label, and every chart's numbers are written out as text.

Substack may not carry images over when you paste. If a chart is missing, drag its PNG from `docs/charts/<edition>/` into the post, set its alt text to the line given, and paste its "In numbers" line as the caption.

**Drill-down.** On the site, every bar and point is a link. A bar such as "Openings" in Manufacturing opens the employer table filtered to those entries; an employer's bar or point opens its company profile. Under each chart, "Show the employers behind each bar or point" lists the same links as plain text, for keyboard and screen-reader users (chart marks themselves cannot take keyboard focus). The chart library is saved once in `docs/charts/vendor/` and served from the site, so charts load no code from outside servers.

**Timelines** show a dashed line for today. On the site that is the reader's own date, and "date passed" markers follow it; in a newsletter image it is the date the image was made, written on the line.

**Searchable table.** Each edition gets `docs/tables/<edition>.html`: every entry, searchable and filterable by type, industry, county, town, stage, reason given, "since last edition" and "pay stated", and sortable by employer, type, stage, industry, jobs or date. Filters and sort order are kept in the link (for example `?category=Manufacturing&kind=Opening&sort=jobs-desc`), so a filtered view can be shared or bookmarked. Employer names link to their profiles. It works with a keyboard and screen reader and needs no outside scripts. The newsletter footer links to it.

**Company profiles.** `docs/companies/<company>.html` shows each employer's details, figures and history across editions, with word-level changes; `docs/companies/` lists them all.

## Customizing

Everything below is plain text. Edit it on GitHub and the next run uses it.

| File | Controls |
|---|---|
| `newsletter.toml` | Name, tagline, footer, counties, items per section, which parts and charts appear and in what order, top stories, what each list line shows, AI settings, tone, banned phrases, allowed names |
| `prompts/*.md` | What the AI is asked to write. `system.md` holds the rules for every paragraph. |
| `config/facts.toml` | Which nouns and verbs make a number a jobs figure, money, pay, square feet and so on |
| `config/categories.toml` | Industry categories and their keywords |
| `config/events.toml` | Stages (proposed, opened, closing and so on), the words that start a stated reason, and reason themes |
| `config/places.toml` | Words that mean a name is a building or office, not a town |
| `config/names.toml` | Company name corrections, such as "LOCKHEED MARTIN'S" to "LOCKHEED MARTIN". Names not listed are used as printed. |

To make a section for a new audience, copy an `[[audience]]` block in `newsletter.toml` and change its title, focus and filters.

### About the AI step

- **Models.** Each run asks OpenRouter's public model list which models are free right now. Models in `preferred_models` go first; any other free model is the fallback, so a retired model never breaks the run.
- **Limits.** Free OpenRouter accounts get 50 requests a day, and failed requests count. A newsletter uses about 7 to 20. `max_requests` caps it.
- **Checks.** A paragraph is rejected and the next model tried if it uses a number or a capitalized name that is not in the data it was given, a banned phrase, Markdown, or too many words. Regional names such as "Syracuse" are always allowed (`allowed_names`). The issue's Notes list which model wrote each paragraph, what was rejected and why.
- **Privacy.** Only facts already in DOL's public report are sent. Some free model providers may keep prompts.

## Data for people and AI tools

- `data/editions/<date>.json`: every entry with all extracted fields. See [docs/DATA.md](docs/DATA.md).
- `docs/data/entries.csv`: one row per company ever listed, with first and last edition.
- `docs/companies/<company>.md`: one profile per company with its history across editions (a page on the site, plain Markdown on GitHub).
- `data/graph.json`: companies, towns, counties, categories, unions and editions as nodes and edges. NetworkX, Gephi and Cytoscape can read this node-link layout.
- `docs/llms.txt`: an index of these files for AI tools ([llms.txt convention](https://llmstxt.org)).

## Running locally

```bash
pip install -r requirements.txt
```

```bash
python pipeline.py build
```

```bash
python pipeline.py newsletter
```

```bash
python -m pytest -q
```

```bash
ruff check . && ruff format --check .
```

`build` rebuilds everything from `archive/`. `newsletter` writes `newsletter/<latest>.md`, with AI paragraphs only if `OPENROUTER_API_KEY` is set. Tests include unit, regression, golden-file and doctests. `pip install -r requirements.txt` also installs spaCy's English model.

If a change to the report is intended, refresh the golden file and review the diff before committing:

```bash
UPDATE_GOLDEN=1 python -m pytest -q tests/test_compare_and_report.py
```

## Code layout

Each module does one job, in pipeline order:

| Module | Job |
|---|---|
| `cew/fetch.py` | Download the PDF from DOL, with retries |
| `cew/archive.py` | Validate and store it as `archive/<update-date>.pdf` |
| `cew/layout.py` | PDF word positions to paragraphs in reading order |
| `cew/entries.py` | Paragraphs to entries, joining entries split across columns |
| `cew/extract.py` | Company, county, town, addresses, union |
| `cew/nlp.py` | Loads spaCy's English model once |
| `cew/facts.py` | Every number in an entry, and what it counts |
| `cew/categories.py` | Industry category |
| `cew/dates.py` | Promised dates and overdue promises |
| `cew/parse.py` | One PDF to an `Edition` |
| `cew/checks.py` | Sanity checks that hold back a bad parse |
| `cew/compare.py` | Added, removed, changed, renamed and moved entries |
| `cew/stats.py` | Counts for tables and the feed |
| `cew/report.py` | Markdown report, one function per section |
| `cew/history.py` | `entries.csv` across all editions |
| `cew/site.py` | GitHub Pages site and RSS feed |
| `cew/events.py` | Stage and stated reason |
| `cew/charts.py` | Accessible charts: PNG, interactive HTML and spec |
| `cew/table.py` | Searchable, sortable table of every entry |
| `cew/knowledge.py` | Company profiles, graph and llms.txt |
| `cew/newsletter/` | Settings, entry selection, OpenRouter client, paragraph checks, draft |
| `pipeline.py` | Command line that wires them together |

Shared types live in `cew/models.py`. Docstrings follow the Google style, and `ruff` enforces them.

## Limitations

- The parser reads a two-column Word layout by word position. DOL edits the document by hand, so layout changes can break it. The sanity checks hold back an edition that parses badly, and the tests pin the November 2026 edition's counts.
- Figures are what the report states, found by pattern matching and grammar parsing. They are not official employment statistics.
- "Possibly stale wording" is a hint list, not a verdict.
- The archive starts with the November 2026 edition. "First listed" means first listed in this archive.

## Licenses

- **Code:** GNU AGPL-3.0 (see `LICENSE`). If you run a modified version as a public service, you must share your changes.
- **Reports, data, profiles and newsletter drafts** in `data/`, `docs/` and `newsletter/`: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Credit "CNY Employer Watch" and NYS DOL.
- **The PDFs in `archive/`** are NYS Department of Labor's publications, kept here for reference. They are not covered by the licenses above.
