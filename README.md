# CNY Employer Watch

An open archive of NYS DOL's **Central New York Expansions, Contractions and Labor Disputes** report, a plain record of what changed between editions, and a ready-to-paste newsletter for each new edition. It covers who is opening, expanding, closing, and laying off in Cayuga, Cortland, Madison, Onondaga, and Oswego counties.

DOL's report page shows only the current edition. This repo keeps every one.

## What it does

A GitHub Actions workflow runs twice each weekday afternoon:

1. **Fetch** the current PDF from [DOL's report page](https://dol.ny.gov/statistics-central-ny-expansions-contractions-and-labor-disputes). If it matches an archived file, stop.
2. **Archive** a new PDF as `archive/<latest-update-date>.pdf`.
3. **Parse** every archived edition into entries in `data/editions/*.json`: company, section, town, county, street addresses, industry, WARN notices, unions, promised dates, and every number in the text with what it counts (new jobs, jobs lost, pay, dollars, square feet, and so on).
4. **Check** each edition looks sane. One that does not (far too few entries, an empty section) is held back and an issue is opened, so a broken parse is never published.
5. **Compare** each edition with the one before it: new, removed, changed, and renamed entries (with a word-level diff), section moves, county counts, the stated-layoff total, and promises whose date has passed.
6. **Publish** a GitHub Pages site in `docs/`: a report per edition, charts, a searchable table, company profiles, a cumulative `entries.csv`, and an RSS feed, plus a knowledge graph in `data/`.
7. **Draft the newsletter** for the newest edition in `newsletter/`, and open an issue containing it, so it arrives by email ready to paste into Substack. Older editions added later (a backfill) are archived and published on the site but get no draft.

The facts and lists come only from DOL's own wording. A free AI model writes just the short summary paragraphs in the newsletter, and the workflow throws out any paragraph that uses a number not in the report. Without an AI key, or if every model fails, the draft goes out without those paragraphs.

## How it works

Two diagrams, from the outside in. [ARCHITECTURE.md](ARCHITECTURE.md) continues with the code's components, its data types, and a run step by step. The levels follow the [C4 model](https://c4model.com/).

### Level 1: the system and the people and services around it

```mermaid
flowchart LR
    accTitle: Level 1, system context
    accDescr: NYS DOL publishes the report PDF. CNY Employer Watch, running on GitHub, archives and analyzes it, asks OpenRouter's free AI models for short paragraphs, and publishes a website and a newsletter draft. The maintainer gets the draft by email and posts it to Substack, which sends it to readers. Readers also use the website. Contributors change code and settings through GitHub.

    dol["NYS Department of Labor<br/><i>publishes the report PDF<br/>on its website</i>"]:::external
    system["<b>CNY Employer Watch</b><br/><i>archives every edition, finds what<br/>changed, publishes a site, and drafts<br/>the newsletter; runs on GitHub</i>"]:::system
    ai["OpenRouter<br/><i>free AI models write<br/>short paragraphs only</i>"]:::external
    you(["Maintainer<br/><i>reviews and sends<br/>each issue</i>"]):::person
    substack["Substack<br/><i>emails the newsletter</i>"]:::external
    readers(["Readers<br/><i>job seekers, recruiters, real estate,<br/>contractors, businesses, career centers</i>"]):::person
    contrib(["Contributors<br/><i>improve code and<br/>word lists</i>"]):::person

    dol -- "PDF, downloaded twice<br/>each weekday" --> system
    system -- "edition facts" --> ai
    ai -- "paragraphs, checked<br/>before use" --> system
    system -- "draft, as a GitHub<br/>issue email" --> you
    you -- "paste and publish" --> substack
    substack -- "newsletter" --> readers
    system -- "website: reports, charts,<br/>table, profiles, data" --> readers
    contrib -- "pull requests" --> system

    classDef system fill:#1b64be,stroke:#0e3d7e,color:#ffffff
    classDef external fill:#666666,stroke:#3d3d3d,color:#ffffff
    classDef person fill:#0e3d7e,stroke:#0b2a57,color:#ffffff
```

In words: the system downloads DOL's PDF, works out what changed, and publishes two things. One is a **website** anyone can browse. The other is a **newsletter draft** it emails to you as a GitHub issue; you paste it into Substack, which sends it to subscribers. Free AI models only write short summary paragraphs, and any paragraph using a number or name not in the report is thrown out.

### Level 2: the moving parts

```mermaid
flowchart TB
    accTitle: Level 2, containers
    accDescr: Three GitHub Actions workflows run the pipeline. Watch DOL report runs the pipeline command line on a schedule, reading DOL's site, the archive, and the settings, calling OpenRouter, writing data, site, and drafts back to the repository, and opening issues. Publish site deploys the docs folder to GitHub Pages after each watch run. CI tests pull requests. The repository holds the archived PDFs, parsed data, site files, drafts, and plain-text settings.

    subgraph github["GitHub"]
        direction TB
        subgraph actions["GitHub Actions"]
            watch["<b>Watch DOL report</b><br/>watch.yml<br/><i>weekday afternoons, twice</i>"]:::container
            publish["<b>Publish site</b><br/>pages.yml<br/><i>after each watch run</i>"]:::container
            ci["<b>CI</b><br/>ci.yml<br/><i>tests every pull request</i>"]:::container
        end
        cli["<b>pipeline.py</b><br/>Python command line:<br/>fetch, inbox, build, newsletter<br/><i>package: cew/</i>"]:::container
        subgraph repo["Repository files"]
            direction LR
            archive[("archive/<br/>DOL's PDFs")]:::store
            config[("config/, newsletter.toml,<br/>prompts/<br/>plain-text settings")]:::store
            data[("data/<br/>parsed editions,<br/>knowledge graph")]:::store
            docs[("docs/<br/>the website: reports, charts,<br/>table, profiles, CSV, RSS")]:::store
            drafts[("newsletter/<br/>drafts")]:::store
        end
        issues["Issues<br/><i>drafts and problems,<br/>emailed to you</i>"]:::container
        pages["GitHub Pages<br/><i>the public site</i>"]:::container
    end

    dol["NYS DOL website"]:::external
    ai["OpenRouter API"]:::external

    watch -- runs --> cli
    cli -- "download" --> dol
    cli -- "paragraphs" --> ai
    cli -- "reads" --> archive & config
    cli -- "writes" --> archive & data & docs & drafts
    watch -- "commits, then opens" --> issues
    publish -- "builds docs/ and deploys" --> pages
    ci -- "runs tests on" --> cli

    classDef container fill:#1b64be,stroke:#0e3d7e,color:#ffffff
    classDef store fill:#ffffff,stroke:#1b64be,color:#191919
    classDef external fill:#666666,stroke:#3d3d3d,color:#ffffff
```

In words:

- **Watch DOL report** (`.github/workflows/watch.yml`) runs the `pipeline.py` command line: `inbox` and `fetch` to archive a new PDF, `build` to re-parse every edition and rewrite the data and site, and `newsletter` to write the draft. It commits the results and opens issues.
- **Publish site** (`.github/workflows/pages.yml`) deploys `docs/` to GitHub Pages after each watch run.
- **CI** (`.github/workflows/ci.yml`) runs the tests and lint on every pull request.
- **The repository** is the only storage. `archive/` holds DOL's PDFs, the source of everything else. `data/` and `docs/` are rebuilt from the PDFs on every build. `config/`, `newsletter.toml`, and `prompts/` are plain-text settings anyone can edit on GitHub.

## What the newsletter contains

A scannable guide built around what changed since the last report, in this order by default; `[layout] order` in `newsletter.toml` changes it. Each business starts with its name and town in bold, "**Carvana (Cicero)**", then what changed, the figures a reader acts on (pay, jobs, workers affected, dollars), and a date or next step. DOL's own first sentence is quoted directly under it, inside the same bullet.

1. **How this works:** a short note for new and returning readers on where the list comes from and what New, Updated, and Off the list mean (`[about]`).
2. **In 60 seconds:** how many businesses are new, updated, and off the list since the last report, then the top hiring, layoff, and project item and the biggest change, grouped under "🆕 New" and "🔄 Updated" like the sections, each with its figures and a sentence on what it is.
3. **What happens when:** a calendar of every dated entry, with a today line. Rows are grouped like the sections (job fairs, hiring, layoffs, projects); entries no section shows are grouped by stage (`[charts.calendar_groups]`: openings, earlier layoffs and closings, other projects, contracts and sales). Each row says what its date marks ("Opened: September 14, 2026", "Proposed: Fall 2026"). Vague dates (a season, a month, "by the end of 2026") are bars; exact days are dots. It opens on a window, 90 days back to a year ahead (`[charts] calendar_days_back` and `calendar_days_ahead`). Each group has its own date axis; items that have passed are filled in a faded tint of their color, as calendars dim past events, and items still ahead in full color. On the website it fills the window and is interactive: drag the dates sideways or scroll to zoom to any date, and each name, bar, dot, and date label links to its company page (hover for the full sentence). A future date on a business whose stage already happened ("opened", but "spring 2027") reads "Due". The newsletter's image shows every entry in the window, and items later than the window are listed as text under it.
4. **Hiring now:** employers the report says are hiring, recruiting, or holding a job fair within the last 90 days, pay first. Then **Jobs announced, hiring later**, with construction-only jobs marked as temporary.
5. **Job fairs and other events:** upcoming job fairs, public hearings, and similar events, date first, with a link to the state's Central New York career fair directory.
6. **Layoffs:** "Upcoming" and "Past" (90 days), with workers affected, WARN notice, reason, and date, and where laid-off workers can get help.
7. **Projects and construction:** "Approved or under construction" and "Proposed or planned", with the project's cost and its next step, such as a planning board review.
8. **Also changed since the last report:** what the sections above don't show. That covers updates that fit no section or were cut by its limits, the businesses that left the report (split into "never confirmed", last listed as not yet done, and the rest), and a count of wording-only edits.
9. **Coming up:** at most five dates in the next six months.
10. A footer with links to the searchable table, the full report, and DOL's PDF, and a reader survey link when `[survey] url` is set.

**How an update is found.** The report often rewords a paragraph without changing any fact. An item counts as updated only when its stage, promised date, new jobs, workers affected, pay, largest dollar figure, WARN notice, or report section changed (`cew/changes.py`, stored as `Comparison.updated` and `reworded` in `cew/compare.py`). Every count of updated businesses, in the newsletter, the full report, the charts, the table, and the RSS feed, comes from that one list, so they never disagree. The line then names the change, for example "Expected date moved from ~~November 2024~~ to **January 9, 2025**". The words "from" and "to" stay, so the line still reads right if the strikethrough is lost when pasted or read aloud. `redline = false` in `[changes]` turns the strikethrough off. Wording-only edits are counted and left to the full report, which quotes every paragraph with the changed words marked.

**Changes first.** In each subsection, new and updated businesses get a full line each, grouped under "🆕 New" and "🔄 Updated". Businesses with no change share one "Still listed, no change" line of names and towns. Limits are set per status, not per section: `max_new` (10), `max_updated` (5), and `max_listed` (8) in `[newsletter]`, which a section or subsection can override. A business that just opened or finished stays in the section it was in last time, as an update ("Now open"), rather than dropping out because "opened" is not a stage the section lists. `style` in `[status_marks]` shows the statuses as bold labels (`"labels"`, the default) or as parent bullets with the businesses nested under them (`"bullets"`). A first report, with nothing to compare, lists every business in full.

**Links.** Every business name in the newsletter links to its company page on the site, including businesses that left the report. Links to a web page work in any email client, unlike jump links within an email.

**Status marks.** Each status has an emoji (`[status_marks]`) and always its name too, so nobody has to know the emoji to read it. Set a mark to `""` to show only the name. Screen readers read both, for example "new button New".

**Gaps in the archive.** When the previous archived report is more than 45 days older (`gap_days`), the counts say reports in between are missing, since the changes then add up several reports.

AI paragraphs are off by default (`words = 0` in each section). Stories, themes, and charts are still available: add `stories`, `themes`, or `charts` to `[layout] order`.

## Who the newsletter is for

One newsletter, with a section for each group of readers. Each section's filters, fields, subsections (`[[audience.group]]`) and order are set in an `[[audience]]` block in `newsletter.toml`. A company is listed once, in the first part it fits (`repeat_companies` changes this):

| Section | Most useful for | What it lists |
|---|---|---|
| Hiring now | Job seekers, recruiters, and career centers | Employers hiring now, then jobs announced for later: pay, jobs, roles named, when |
| Layoffs | People affected, recruiters, and career centers | Layoffs and closings under "Upcoming" and "Past": workers affected, WARN notice, the reason given, when. Past ones more than 90 days old (`past_days`) are left out |
| Projects and construction | Contractors, real estate, and businesses looking for customers | Projects by stage, largest investment first: cost, jobs, when, next step |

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
3. In Substack, start a new post and paste. Copying the rendered issue (not the raw Markdown) should keep headings, bold text, lists, and links. Check this on your first edition.
4. Read it over, then publish or schedule it.
5. Close the issue.

Substack has no official way to post through code, so this last step stays manual. Unofficial tools that log in with your browser cookies exist, but they break often and risk your account.

## What needs you, and when

The workflow only opens an issue when something needs a person:

| Issue | What to do |
|---|---|
| Newsletter draft | Paste it into Substack (above). |
| Download from DOL failed | DOL's site blocked GitHub or was down. Download the PDF in a browser and upload it to `inbox/` (Add file > Upload files). Any file name works. |
| Pipeline needs a look | An upload was not the report, a PDF would not parse, or an edition failed the sanity checks. The issue says which. Later problems are added as comments while it is open. If DOL changed the layout, see [CONTRIBUTING.md](CONTRIBUTING.md). |
| No new DOL edition in 45 days | GitHub turns off scheduled workflows after 60 days without a commit. Check DOL's page; upload a PDF to `inbox/` if there is a new one. |

Each report also lists **Unclassified numbers**: figures the parser could not label. If one should have been a jobs figure, add its noun or verb to `config/facts.toml`. No code changes are needed.

## Charts

Every chart is made for every edition and shown on the site. The draft includes the ones named in `[charts] include` (by default just `lead`); the draft issue lists the rest under "More charts you can add", each with its image, alt text, and its numbers in words, ready to paste in.

| Name | Shows | Mainly for |
|---|---|---|
| `sectors` | Openings, closings, and stated jobs added and lost, by industry | Everyone |
| `changes` | New, updated, and dropped entries by industry (second edition on) | Everyone |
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

**Accessibility.** Charts are made with [Altair](https://altair-viz.github.io/) (Vega-Lite) and saved in `docs/charts/<edition>/` as a PNG, an interactive page, and JSON:

- Openings and closings sit in separate panels or rows with text labels, so color is never the only cue.
- Every bar and point is labeled. The blue and orange pair was checked for colorblind readers.
- Large text on a solid white background, readable on a phone and in dark-mode email.
- Each mark has its own screen-reader label, and every chart's numbers are written out as text.

Substack may not carry images over when you paste. If a chart is missing, drag its PNG from `docs/charts/<edition>/` into the post, set its alt text to the line given, and paste its "In numbers" line as the caption.

**Drill-down.** On the site, every bar and point is a link. A bar such as "Openings" in Manufacturing opens the employer table filtered to those entries; an employer's bar or point opens its company profile. Under each chart, "Show the employers behind each bar or point" lists the same links as plain text, for keyboard and screen-reader users (chart marks themselves cannot take keyboard focus). The chart library is saved once in `docs/charts/vendor/` and served from the site, so charts load no code from outside servers.

**Timelines** show a dashed line for today. On the site that is the reader's own date, and "date passed" markers follow it; in a newsletter image it is the date the image was made, written on the line.

**Searchable table.** Each edition gets `docs/tables/<edition>.html`: every entry, searchable and filterable by type, industry, county, town, stage, reason given, "since last edition", and "pay stated", and sortable by employer, type, stage, industry, jobs, or date. Filters and sort order are kept in the link (for example `?category=Manufacturing&kind=Opening&sort=jobs-desc`), so a filtered view can be shared or bookmarked. Employer names link to their profiles. It works with a keyboard and screen reader and needs no outside scripts. The newsletter footer links to it.

**Company profiles.** `docs/companies/<company>.html` shows each employer's details, figures, and history across editions; `docs/companies/` lists them all. When a business's entry changed in the last report that listed it, the page shows "Latest entry", DOL's full paragraph with an italic line saying which report it is from ("the latest", or that later reports no longer list it), then "What changed", compared with the report that listed it before: the facts that changed in plain words, then the paragraph word by word. Businesses no longer listed get the same, as their last update before they dropped off. The report date in each italic line, and each history heading, links to the business's own line in that report.

**Report pages.** Each edition's page is the newsletter in full, built by the same code (`render_report` in `cew/newsletter/render.py` with `full_report_settings`), so the two cannot disagree. The differences: every entry is listed (no "And N more"; entries that fit no section go under "Everything else in this report"), each quote is the whole paragraph with words changed since the last report marked, unchanged businesses get full lines, and the page adds links to the previous and next reports, an "On this page" list, shortcuts into the filtered table, every chart, and a link to maintainers' notes (`docs/maintainers/<edition>.md`: numbers the parser could not label, and parser warnings). Each entry's line has an anchor (`#entry-<key>`) that company pages link to. AI paragraphs are never used in the full report.

## Customizing

Everything below is plain text. Edit it on GitHub and the next run uses it.

| File | Controls |
|---|---|
| `newsletter.toml` | Name, tagline, footer, the note on who makes it (`[pitch]`, also the site footer), survey link, counties, items per section, subsections, which parts and charts appear and in what order, what each line shows, strikethrough for changes, AI settings, tone, banned phrases, allowed names |
| `prompts/*.md` | What the AI is asked to write. `system.md` holds the rules for every paragraph. |
| `config/facts.toml` | Which nouns and verbs make a number a jobs figure, money, pay, square feet, and so on |
| `config/categories.toml` | Industry categories and their keywords |
| `config/events.toml` | Stages (proposed, opened, closing, and so on), the words that start a stated reason, and reason themes |
| `config/places.toml` | Words that mean a name is a building or office, not a town; the region's towns and their counties; named sites and their towns |
| `config/names.toml` | Company name corrections, such as "LOCKHEED MARTIN'S" to "LOCKHEED MARTIN". Names not listed are used as printed. |

To make a section for a new audience, copy an `[[audience]]` block in `newsletter.toml` and change its title, focus, and filters.

### About the AI step

- **Models.** Each run asks OpenRouter's public model list which models are free right now. Models in `preferred_models` go first; any other free model is the fallback, so a retired model never breaks the run.
- **Limits.** Free OpenRouter accounts get 50 requests a day, and failed requests count. A newsletter uses about 7 to 20. `max_requests` caps it.
- **Checks.** A paragraph is rejected and the next model tried if it uses a number or a capitalized name that is not in the data it was given, a banned phrase, Markdown, or too many words. Regional names such as "Syracuse" are always allowed (`allowed_names`). The issue's Notes list which model wrote each paragraph, what was rejected, and why.
- **Privacy.** Only facts already in DOL's public report are sent. Some free model providers may keep prompts.

## Data for people and AI tools

- `data/editions/<date>.json`: every entry with all extracted fields. See [docs/DATA.md](docs/DATA.md).
- `docs/data/entries.csv`: one row per item ever listed, with its first and last edition. A company with two sites, such as two Starbucks, has two rows.
- `docs/companies/<company>.md`: one profile per company with its history across editions (a page on the site, plain Markdown on GitHub).
- `data/graph.json`: companies, towns, counties, categories, unions, and editions as nodes and edges. NetworkX, Gephi, and Cytoscape can read this node-link layout.
- `docs/llms.txt`: an index of these files for AI tools ([llms.txt convention](https://llmstxt.org)).

## Running locally

Needs Python 3.12 or later. CI and the workflows run 3.12.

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

`build` rebuilds everything from `archive/`. `newsletter` writes `newsletter/<latest>.md`, with AI paragraphs only if `OPENROUTER_API_KEY` is set. Tests include unit, regression, golden-file, and doctests. `pip install -r requirements.txt` also installs spaCy's English model.

If a change to the report is intended, refresh the golden file and review the diff before committing:

```bash
UPDATE_GOLDEN=1 python -m pytest -q tests/test_compare_and_report.py
```

## Code layout

Each module does one job, in pipeline order. [ARCHITECTURE.md](ARCHITECTURE.md) lists them all, with a component diagram and the data types they pass along. Shared types live in `cew/models.py`. Docstrings follow the Google style, and `ruff` enforces them.

## Limitations

- The parser reads a two-column Word layout by word position. DOL edits the document by hand, so layout changes can break it. The sanity checks hold back an edition that parses badly, and the tests pin the November 2026 edition's counts.
- Figures are what the report states, found by pattern matching and grammar parsing. They are not official employment statistics.
- "Possibly stale wording" is a hint list, not a verdict.
- The archive starts with the December 2024 edition and has gaps where an edition could not be found. "First listed" means first listed in this archive.

## Licenses

- **Code:** GNU AGPL-3.0 (see `LICENSE`). If you run a modified version as a public service, you must share your changes.
- **Reports, data, profiles, and newsletter drafts** in `data/`, `docs/`, and `newsletter/`: [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Credit "CNY Employer Watch" and NYS DOL.
- **The PDFs in `archive/`** are NYS Department of Labor's publications, kept here for reference. They are not covered by the licenses above.
