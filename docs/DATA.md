---
title: Data fields
---

# Data fields

Every value is pulled from the wording of NYS DOL's *Central New York Expansions, Contractions and Labor Disputes* report. None are official statistics. Check the original PDF before relying on one.

## `data/editions/<edition>.json`

One file per edition. The edition id is the "Latest update on" date, with `-2`, `-3`, and so on for same-day reissues.

| Field | Meaning |
|---|---|
| `edition_id` | File name, usually the update date, such as `2026-11-23` |
| `edition_date` | The "Latest update on" date (ISO) |
| `edition_month` | Edition label, such as `November 2026` |
| `pages` | Pages in the PDF |
| `labor_disputes_note` | Text under Labor Disputes that names no company, such as `None to report.` |
| `warnings` | Parser warnings |
| `entries` | The entries, in reading order (below) |

### Entry fields

| Field | Meaning |
|---|---|
| `key` | Matching key from the name as printed, such as `TRADER JOE`. Repeated names get ` #2`. Name corrections never change it, so matching and profile addresses stay stable. |
| `company` | Company name to show: as printed, unless `config/names.toml` corrects it |
| `name_as_printed` | Company name exactly as the report prints it |
| `section` | `expansions`, `layoffs`, or `labor_disputes` |
| `text` | The whole entry, with quotes straightened |
| `county` | First of the five counties named, or empty |
| `town` | Town, village, city, or hamlet named with that county, or empty |
| `addresses` | Street addresses as printed |
| `category` | Industry, from `config/categories.toml`; `Other` when nothing matches |
| `expected_date` | Last day of the first promised period (ISO): "spring 2027" is `2027-06-20`, "by 2025" is `2025-12-31` |
| `expected_when` | That promise as printed, such as `spring 2027` |
| `event_date` | Last day of the first month-and-year date in the entry, past or future (ISO): "laid off on May 8, 2025" is `2025-05-08` |
| `event_when` | That date as printed |
| `facts` | Every number in the entry (below) |
| `stage` | What is happening, from `config/events.toml`: `proposed`, `planned`, `approved`, `under_construction`, `opening_soon`, `opened`, `completed`, `acquired`, `funded`, `expanding`, `hiring`, `closing`, `closed`, `laid_off`, or empty |
| `reason` | The reason given, from "due to", "because of", and similar words, such as `due to recent tariffs` |
| `reason_theme` | The reason's broad theme, such as `Tariffs and trade` |
| `workers_affected` | Layoff entries only: the first jobs-lost figure, else the first count of current staff |
| `job_mentions`, `money_mentions`, `wage_mentions` | Phrases of the jobs, money, and pay facts |
| `warn_notice` | `true` if the entry mentions a WARN notice (New York's advance notice of large layoffs and closings) |
| `union` | Union named, such as `Teamsters Local 1149` |
| `stale_flags` | Sentences that promise something by a date before the edition's date |
| `low_confidence` | `true` when no company name was found |

### Fact fields

| Field | Meaning |
|---|---|
| `kind` | What the number is (below) |
| `value` | The number. Dollar amounts are in dollars: "$13 million" is `13000000`. Empty for vague amounts such as "hundreds of jobs". |
| `value_max` | Upper end of a range: "80 to 100 workers" has `value` 80 and `value_max` 100 |
| `qualifier` | Words before the number, such as `at least`, `about`, `up to`, `an additional` |
| `unit` | The counted noun's dictionary form (`worker`), or `USD`, or the quantity kind |
| `verb` | Dictionary form of the verb governing the number (`hire`, `lay`, `employ`) |
| `phrase` | The words as printed, such as `at least 20 new jobs` |
| `sentence` | The sentence the number is in |

### Fact kinds

| Kind | Example |
|---|---|
| `jobs_new` | "will add 400 new jobs", "will hire 80 to 100 workers", "will employ 35 employees" (for an opening) |
| `jobs_lost` | "laid off 19 employees", "49 workers will be impacted", "transfer 180 of its jobs" |
| `jobs_retained` | "will retain 145 existing positions" |
| `jobs_existing` | "employs 50 workers", "operates with 10 staff members" |
| `jobs` | A jobs figure whose verb does not say which kind |
| `money` | "$13 million investment" |
| `wage` | "$17 to $35 an hour", "$70,000 a year" |
| `area_sqft` | "80,000-square-foot" |
| `feet` | "252,000 feet" (floor area or length; the report does not say) |
| `acres` | "120 acres" |
| `power_mw` | "140-megawatt" |
| `percent` | "15%" |
| `rooms`, `housing_units`, `locations`, `floors`, `contracts`, `durations` | Counts of hotel rooms, homes, stores or sites, floors, contracts or grants, and years or months |
| `other` | No rule matched. These are listed in each report under "Unclassified numbers". |

Street numbers, years, days of the month, times, route and union-local numbers, codes such as "5G", and numbers inside a company's name are not facts.

## `docs/data/entries.csv`

One row per company ever listed, built from every edition. Values come from the latest edition the company appears in.

| Column | Meaning |
|---|---|
| `key`, `company`, `section`, `stage`, `category`, `town`, `county` | As above |
| `addresses` | Addresses separated by `; ` |
| `first_seen`, `last_seen` | First and last edition ids with the entry |
| `in_latest` | Whether the newest edition lists it |
| `editions` | How many editions list it |
| `workers_affected` | As above |
| `jobs_new` | Largest new-jobs figure stated (largest, not total, since entries often restate totals) |
| `expected_date`, `reason` | As above |
| `warn_notice`, `text` | As above |

## `docs/companies/<slug>.md`

One profile per company: its latest details and figures, then a timeline of every edition it appeared in, with word-level changes. Entries whose company name changed between editions keep one profile. `index.md` in that folder lists them all.

## `data/graph.json`

```json
{"format": "node-link", "nodes": [...], "edges": [...]}
```

| Node `type` | `id` example | Extra fields |
|---|---|---|
| `company` | `company:byrne-dairy` | `label`, `profile`, `first_seen`, `last_seen` |
| `town` | `town:cicero` | `label` |
| `county` | `county:onondaga` | `label` |
| `category` | `category:manufacturing` | `label` |
| `union` | `union:teamsters-local-1149` | `label` |
| `edition` | `edition:2026-11-23` | `label`, `month` |

| Edge `type` | From, to | Extra fields |
|---|---|---|
| `located_in` | company to town (or to county when no town is named) | |
| `in_county` | town to county | |
| `in_category` | company to category | |
| `represented_by` | company to union | |
| `listed_in` | company to edition | `section`, `workers_affected`, `jobs_new_max` |
