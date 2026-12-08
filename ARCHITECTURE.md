# Architecture

How CNY Employer Watch works under the hood, from the outside in. The [README](README.md#how-it-works) covers the first two levels: the system in its world (level 1) and its moving parts (level 2). This page goes further:

- **Level 3, components:** the Python modules inside the pipeline and what each does.
- **Level 4, code:** the data types every stage passes along.
- **A run, step by step:** what happens when DOL posts a new edition.

The levels follow the [C4 model](https://c4model.com/). Each diagram has a text explanation under it, so nothing here depends on seeing the picture.

## Level 3: components of the pipeline

`pipeline.py` is a small command line with four commands (`fetch`, `inbox`, `build`, `newsletter`). Everything it runs lives in the `cew` package, one module per job, in this order:

```mermaid
flowchart TB
    accTitle: Level 3, components of the pipeline
    accDescr: The modules of the cew package, one row per stage, in order. Ingest fetches and archives the PDF. Parse turns it into an Edition of entries and fills in each entry's fields. Check holds back a bad parse. Analyze compares editions and follows companies. Publish writes the report, charts, table, CSV, site, profiles, and graph. Newsletter picks entries, asks OpenRouter for paragraphs, checks them, and writes the draft. Plain-text settings steer parsing and the newsletter.

    subgraph ingest["1 · Ingest"]
        direction LR
        fetch["fetch.py<br/>download the PDF"] --> archive["archive.py<br/>keep it only if new<br/>(file or text)"]
    end

    subgraph parse["2 · Parse"]
        direction LR
        parsepy["parse.py<br/>runs this stage"] --> layout["layout.py<br/>word positions<br/>to paragraphs"] --> entries["entries.py<br/>paragraphs to entries"]
        entries --> fill["fills in each entry:<br/>extract.py · company, town, address<br/>facts.py + nlp.py · numbers (spaCy)<br/>events.py · stage, reason<br/>categories.py · industry<br/>dates.py · dates, overdue promises"]
    end

    subgraph check["3 · Check"]
        checks["checks.py<br/>hold back a bad parse"]
    end

    subgraph analyze["4 · Analyze"]
        direction LR
        compare["compare.py<br/>new, changed, renamed,<br/>removed"] --> knowledge["knowledge.py<br/>each company's<br/>history"]
        stats["stats.py<br/>counts"]
    end

    subgraph publish["5 · Publish"]
        outputs["writes docs/ and data/:<br/>report.py · maintainers' notes<br/>charts.py · charts with drill-down<br/>table.py · searchable table<br/>history.py · entries.csv<br/>site.py · home page, RSS<br/>knowledge.py · profiles, graph, llms.txt"]
    end

    subgraph letter["6 · Newsletter"]
        direction LR
        select["newsletter/select.py, digest.py,<br/>sections.py<br/>pick entries and word them;<br/>also the full report"] --> writer["writer.py + openrouter.py<br/>AI paragraphs, checked"] --> render["render.py<br/>the draft"]
    end

    settings[("Plain-text settings<br/>config/*.toml · newsletter.toml · prompts/")]

    ingest --> parse --> check --> analyze
    analyze --> publish
    analyze --> letter
    settings -. "word lists" .-> parse
    settings -. "audiences, prompts" .-> letter

    classDef default fill:#ffffff,stroke:#1b64be,color:#191919
    classDef store fill:#eef4fc,stroke:#1b64be,color:#191919
    class settings store
```

In words:

1. **Ingest.** `fetch.py` downloads the PDF from DOL's page. `archive.py` checks it is the report, compares its file and its text with every archived edition (fingerprints are cached in `archive/fingerprints.json`), and stores it only if it is new.
2. **Parse.** `parse.py` drives the rest. `layout.py` reads the two-column PDF by word position into paragraphs. `entries.py` groups paragraphs into entries, joins entries split across columns, and fills in each one using `extract.py`, `facts.py` (spaCy finds the noun each number counts and the verb governing it), `events.py`, `categories.py`, and `dates.py`.
3. **Check.** `checks.py` holds back an edition that parsed badly, so it never reaches a report or the newsletter.
4. **Analyze.** `compare.py` matches entries to the previous edition by key, then by text, so renamed entries count as changed. `knowledge.py` chains those matches into each company's history.
5. **Publish.** The edition report, charts, searchable table, `entries.csv`, home page, RSS feed, company profiles, knowledge graph, and `llms.txt`.
6. **Newsletter.** `select.py` and `sections.py` choose and word each section's entries. `writer.py` asks free models through `openrouter.py` for short paragraphs and rejects any that use a number or name not in the data. `render.py` assembles the draft.

Plain-text settings steer most of this, so new wording or a new audience needs no code change: `config/facts.toml`, `events.toml`, `categories.toml`, `places.toml`, `names.toml`, `newsletter.toml`, and `prompts/`.

### Every module

| Module | Job |
|---|---|
| `cew/fetch.py` | Download the PDF from DOL, with retries |
| `cew/archive.py` | Validate it and store it as `archive/<update-date>.pdf`, unless the same file or text is already archived |
| `cew/layout.py` | PDF word positions to paragraphs in reading order |
| `cew/entries.py` | Paragraphs to entries, joining entries split across columns; fills in each entry |
| `cew/extract.py` | Company (with `config/names.toml` corrections), county, town, addresses, union |
| `cew/nlp.py` | Loads spaCy's English model once |
| `cew/facts.py` | Every number in an entry, and what it counts |
| `cew/categories.py` | Industry category |
| `cew/events.py` | Stage and stated reason |
| `cew/dates.py` | Promised dates, event dates, and overdue promises |
| `cew/parse.py` | One PDF to an `Edition` |
| `cew/checks.py` | Sanity checks that hold back a bad parse |
| `cew/compare.py` | Added, removed, changed, renamed, and moved entries; `updated` (a fact changed) and `reworded` (wording only), the one source for every "updated" count |
| `cew/stats.py` | Counts for tables and the feed |
| `cew/prose.py` | Plain English from parsed data: readable names, dates, places, and pay |
| `cew/report.py` | Maintainers' notes per report: unlabeled numbers and parser warnings |
| `cew/changes.py` | What changed in a business between two reports, fact by fact, in plain words; word-level diffs |
| `cew/history.py` | `docs/data/entries.csv` across all editions |
| `cew/site.py` | GitHub Pages home page and RSS feed |
| `cew/charts.py` | Accessible charts with drill-down links: PNG and interactive HTML |
| `cew/table.py` | Searchable, sortable table of every entry |
| `cew/knowledge.py` | Company histories, profile pages, graph, and `llms.txt` |
| `cew/newsletter/config.py` | Reads and checks `newsletter.toml` |
| `cew/newsletter/select.py` | Picks and formats each audience's entries |
| `cew/newsletter/digest.py` | One line per business, subsections, "In 60 seconds", and "What changed" |
| `cew/newsletter/timeline.py` | The calendar chart's rows, from the sections' own items |
| `cew/newsletter/sections.py` | Events, coming up, and the optional top stories and patterns |
| `cew/newsletter/openrouter.py` | Lists free models and calls them |
| `cew/newsletter/writer.py` | Asks for paragraphs and rejects ones that break the rules |
| `cew/newsletter/plain.py` | Sentences built from the data alone, so the draft reads well without AI |
| `cew/newsletter/render.py` | Assembles the draft and the chart gallery |
| `pipeline.py` | Command line that wires them together |

## Level 4: the data every stage passes along

Stages hand each other typed objects, defined mostly in `cew/models.py`. Only `to_dict` and `from_dict` know the JSON layout in `data/editions/*.json`.

```mermaid
classDiagram
    accTitle: Level 4, the main data types
    accDescr: An Edition holds many Entries; each Entry holds many Facts and belongs to one Section. A Comparison relates two Editions. A Track follows one company through many Appearances, each pairing an Edition with an Entry. ChartContext builds ChartInfo objects. Settings holds Audiences and chart settings.

    class Edition {
        edition_id: str
        edition_date: str
        edition_month: str
        entries: list~Entry~
        warnings: list~str~
        in_section(section)
        by_key()
    }
    class Entry {
        key: str
        company: str
        name_as_printed: str
        section: Section
        text: str
        town, county, category: str
        stage, reason: str
        expected_date, event_date: str
        workers_affected: int
        facts: list~Fact~
    }
    class Fact {
        kind: str
        value: float
        value_max: float
        qualifier, unit, verb: str
        phrase, sentence: str
    }
    class Section {
        <<enumeration>>
        EXPANSIONS
        LAYOFFS
        LABOR_DISPUTES
    }
    class Comparison {
        baseline: bool
        added, removed: list~str~
        changed, moved, renamed: list~str~
        matches: dict
    }
    class Track {
        slug: str
        appearances: list~Appearance~
        first_seen, last_seen
    }
    class Appearance {
        edition: Edition
        entry: Entry
    }
    class ChartContext {
        editions: list~Edition~
        comparison: Comparison
        profiles: dict
        table_url()
        profile_url(entry)
    }
    class ChartInfo {
        name, title, alt: str
        lines: list~str~
        files: dict
        spec: dict
    }
    class Settings {
        audiences: list~Audience~
        charts: ChartSettings
        llm: LlmSettings
        order: list~str~
    }

    Edition "1" *-- "many" Entry
    Entry "1" *-- "many" Fact
    Entry --> Section
    Comparison ..> Edition : compares two
    Track "1" *-- "many" Appearance
    Appearance --> Edition
    Appearance --> Entry
    ChartContext ..> ChartInfo : builds
    Settings ..> ChartContext : chart filters
```

In words:

- An **Edition** is one parsed PDF. It holds **Entries**, one per company paragraph, each in a **Section** (expansions, layoffs, or labor disputes).
- An **Entry** keeps its text and everything pulled from it. `company` is the name to show; `name_as_printed` is exactly what DOL printed, and the `key` comes from it, so name corrections never break matching or move a profile page.
- A **Fact** is one number with what it counts: a kind (new jobs, jobs lost, money, pay, square feet, ...), its value or range, and the phrase and sentence it came from.
- A **Comparison** says how an edition differs from the one before it. `matches` pairs current keys with previous ones, including renames.
- A **Track** follows one company across editions; each **Appearance** pairs an edition with that company's entry. Tracks become profile pages and the graph.
- **ChartContext** holds what charts are built from, including the links for drill-down; each chart comes back as a **ChartInfo** with its words (title, alt text, numbers as sentences) and files.
- **Settings** is `newsletter.toml`, read and checked: audiences, chart choices, AI model settings, and the order of the newsletter's parts.

Field definitions for the published JSON and CSV are in [docs/DATA.md](docs/DATA.md).

## A run, step by step

What happens when DOL posts a new edition:

```mermaid
sequenceDiagram
    accTitle: A scheduled run that finds a new edition
    accDescr: The Watch workflow downloads the PDF from DOL, archives it, runs the tests, rebuilds every edition, writes the newsletter draft with paragraphs from OpenRouter, commits everything, and opens an issue with the draft. The Publish site workflow then builds and deploys the site. The maintainer gets the issue by email, pastes the draft into Substack, and publishes it.

    autonumber
    participant Cron as GitHub schedule
    participant Watch as Watch DOL report<br/>(watch.yml)
    participant DOL as NYS DOL website
    participant OR as OpenRouter
    participant Repo as Repository (main)
    participant Pages as Publish site<br/>(pages.yml)
    participant You as Maintainer
    participant Sub as Substack

    Cron->>Watch: weekday afternoons, twice
    Watch->>Watch: pipeline.py inbox (PDFs uploaded by hand)
    Watch->>DOL: pipeline.py fetch
    DOL-->>Watch: current PDF
    Watch->>Watch: archive it if its file and text are new
    Watch->>Watch: pytest (stop if the parser is broken)
    Watch->>Watch: pipeline.py build: parse every edition, check, compare, publish
    Watch->>OR: pipeline.py newsletter: list free models, ask for paragraphs
    OR-->>Watch: paragraphs (any with unknown numbers or names are rejected)
    Watch->>Repo: commit archive/, data/, docs/, newsletter/
    Watch->>You: issue "Newsletter draft: date" (by email)
    Repo->>Pages: after the watch run finishes
    Pages->>Pages: Jekyll builds docs/
    Pages-->>You: site updated on GitHub Pages
    You->>Sub: paste the draft, review, publish
```

In words:

1. The **Watch DOL report** workflow runs twice each weekday afternoon. It first archives any PDF uploaded by hand to `inbox/`, then downloads the current PDF.
2. If the PDF's file and text are both new, it is archived. Otherwise the run ends, quietly.
3. The tests run. If they fail, the run stops before publishing anything, and GitHub marks it as failed (by default, GitHub emails you about failed scheduled runs).
4. `pipeline.py build` re-parses every archived edition from scratch, holds back any that fail the checks, compares each with the one before, and rewrites `data/` and `docs/`. A correction to a config file therefore reaches every past edition at once. Files are written only when they change.
5. `pipeline.py newsletter` writes the draft. Lists and figures come straight from the data. Free models write the short paragraphs, and each paragraph is checked; without a working model the draft still goes out, without them.
6. The workflow commits, then opens a **"Newsletter draft"** issue, which GitHub emails to you.
7. The **Publish site** workflow starts when the watch run finishes and deploys `docs/` to GitHub Pages.
8. You paste the draft into Substack, review it, and publish.

If anything needs a person (a failed download, a rejected upload, an edition that failed the checks, or no new edition for 45 days), the workflow opens an issue saying what and why. See [What needs you, and when](README.md#what-needs-you-and-when).
