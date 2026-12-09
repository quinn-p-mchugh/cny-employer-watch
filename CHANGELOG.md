# Changelog

## 0.6.0 (unreleased)

### Fixed

- Pay given as a premium ("an additional $10 an hour" for Sundays) is added to the base pay, not offered as an alternative to it.
- Building projects show their largest dollar figure, the project's cost, not the first one the report mentions (often a tax break).
- Figures that start a sentence are written in lower case mid-list ("and another 10 new jobs").
- Towns are found when DOL names the place without a county after it ("in Clay", "in the town of Manlius") or names only a site ("the Camillus Commons plaza"), from new `[known_places]` and `[landmarks]` lists in `config/places.toml`. A town fills in a missing county.
- "Coming up" includes promises such as "spring 2027" when the season starts within six months, and says how many more items are in the full report when the lists are cut short.
- The watch workflow fails, instead of reporting success, when it cannot push its commit after three tries. Its commit message separates edition ids with spaces.
- Chart alt text keeps month names capitalized ("since the report of January 22, 2025").
- `ruff` refuses to run at a version other than the one CI uses, so local checks match CI.
- The same business in a different town (a chain's second location, a project that moved) is a new entry and a dropped one, not an update. November 2026 now shows 6 updates instead of 7: Chick-fil-A in DeWitt and Chick-fil-A in Fairmount are two restaurants.
- A promised date counts as passed only 14 days after it (`[promises] grace_days`), so a date the report has not caught up with yet is not called a broken promise. Inside that window a line says "Due November 18, 2026."
- The newsletter names businesses that left because they happened, or are old news, in one line; the full report keeps a line and quote for each.
- Charts write dates with short months ("Oct 1, 2026", "Oct 2026") to save room. Text, alt text, and quotes keep full month names.
- `AGENTS.md`: instructions for AI coding agents (commands, checks, code and writing rules, with sources). `CLAUDE.md` imports it for Claude Code.
- The website calendar leaves out dates older than `[charts] recent_years` before the report's year, as the sections do.
- Scanned PDFs with no text layer are now refused as unsupported scans, instead of failing with "No 'Latest update on' date on page 1". See CONTRIBUTING.md, "Scanned PDFs".

### Added

- A calendar near the top of the newsletter and full report ("What happens when"): every dated entry on one timeline, grouped by type, placed by the same functions as the sections. Entries no section shows are grouped by stage (`[charts.calendar_groups]`), and each row says what its date marks ("Opened: September 14, 2026"). Vague dates and deadlines are bars, exact days dots. It opens on a configurable window (`calendar_days_back`, `calendar_days_ahead`); on the website it fills the window and can be dragged and zoomed to any date, with names, bars, dots, and date labels linked to company pages. Each group has its own date axis; past items are filled in a faded tint (outline in full color), future ones in full color. The newsletter's image shows the window, with later items listed as text underneath.
- The newsletter is built around what changed since the last report. Each business is one line: name and town first, "(new)" or "(updated)", what changed, then pay, jobs, workers, or dollars, DOL's first sentence, and a date or next step.
- Field-level change detection (`cew/newsletter/changes.py`). An item counts as updated only when its stage, promised date, jobs, workers affected, pay, dollar figure, WARN notice, or section changed, and the line names the change with the old value struck through ("Expected date moved from ~~November 2024~~ to **January 9, 2025**"). Wording-only edits are counted, not listed. `[changes] redline` turns the strikethrough off.
- "How this works" under the title (`[about]`): where the list comes from and what New, Updated, and Off the list mean.
- Status marks: "🆕 New", "🔄 Updated", and "➖ Off the list", always with the words (`[status_marks]`).
- Each subsection lists new and updated businesses under "🆕 New" and "🔄 Updated", and folds unchanged ones into one "Still listed, no change" line of names. `[status_marks] style` picks bold labels or parent bullets.
- "In 60 seconds" at the top, its bullets grouped under "🆕 New" and "🔄 Updated" like the sections, each with its figures and a sentence on what it is, and "Also changed since ..." near the end: updates no section showed, and businesses that left the report, split into "never confirmed" and the rest, with a link when a new entry names a dropped business (a plant's new owner, for example). Gaps in the archive are called out.
- "Hiring now" (hiring, recruiting, or a job fair within 90 days) before "Jobs announced, hiring later". Construction-only jobs are marked as temporary.
- Projects split into "Approved or under construction" and "Proposed or planned", with the next step (a planning board review, a hearing) when the report gives one.
- Where laid-off workers can get help, under the Layoffs heading: Rapid Response, Central New York career centers, and the WARN dashboard.
- Every business name in the newsletter and full report links to its company page, including in "Coming up" and the dropped list. Towns follow names in parentheses, bold with the name, and DOL's sentence is quoted under each line.
- A business that opened, closed, or finished says how it got there: "Went from planned to open on June 22, 2026", with the date when the report gives one. Company pages label changes "In short" and "Exact wording", and name the report where the business had its previous entry.
- Company pages show "What changed" after "Latest entry" (the facts that changed, then the paragraph word by word) when the entry changed, including for businesses no longer listed, and link to the business's own line in each report. Each heading has an italic line saying which report it comes from. "What the latest report says" is now "Latest entry".
- A short note on who makes the newsletter and how to work with them (`[pitch]`): a line under the title, a paragraph at the end, and a footer on every website page.
- Every entry's line in the full report has an `#entry-<key>` anchor that company pages link to.
- `[survey]`: a reader survey link under the title and at the end.
- Limits per status: `max_new`, `max_updated`, and `max_listed`, for the newsletter, a section, or a subsection, replacing `max_items`. Updates are no longer cut to make room for new items.
- A business that just opened or finished stays in its section as an update, placed by its previous stage.
- `[[audience.group]]` subsections (by phrases, stages, figures, or date, with an age limit), `note`, `brief_label`, and `audience:<id>` in `[layout] order` to place one section.
- A "Job fairs and other events" block near the top of the newsletter: job fairs, public hearings, and similar events, date first, upcoming before recently held. Keywords, the look-back window (60 days) and the note are set in `[events]` in `newsletter.toml`.
- `past_days` for newsletter sections. The Layoffs section is split into "Upcoming" and "Past", and leaves out layoffs dated more than 90 days before the report.

### Changed

- Python 3.12 or later is required (`requires-python`, ruff's target), matching what CI tests. It was 3.11, which nothing tested.
- CI checks type hints with `mypy` (`cew/`, `pipeline.py`, `scripts/`). Its 88 first findings were missing annotations and gaps in libraries' type information, not bugs; they were fixed without changing output.
- CI measures test coverage, including branches, and lists what no test runs (86% at the start). There is no minimum.
- Tests now cover downloading the report from DOL (direct PDF, a page linking to it, and both failures), `pipeline.py fetch`, OpenRouter requests and error messages, and job fair lines, with the network replaced by stand-ins. An end-to-end test runs `build` and `newsletter` on a copy of the archive and fails if the result differs from the committed site, data, or newsletter, so output can't drift from the code that makes it.
- CI checks the locked packages for known vulnerabilities with `pip-audit`, on every push and each Monday. The first run found one in pytest 8.3.4 (PYSEC-2026-1845, a shared temporary folder on Unix); pytest is now 9.0.3.
- GitHub Actions are pinned to commit SHAs, with the version in a comment, as GitHub's security guide advises. Dependabot opens a pull request each month when one has a new release.
- Dependencies are listed once, in `pyproject.toml` (dev tools in `[dependency-groups] dev`, which now includes `pydoclint`). `requirements.txt` is a generated lock file that pins every package with hashes. See CONTRIBUTING.md, "Upgrading dependencies".
- Code style is enforced in CI: every function and class has a Google-style docstring with its arguments and return value (`pydoclint`, and `tests/test_docstrings.py` for private and nested ones), and functions stay under 25 statements (`ruff`). Six long functions were split; nine nested helpers and about a hundred docstrings were completed.
- The full report on the website is now the newsletter in full, built by the same code: every entry, whole paragraphs with changed words marked, no limits. It adds previous and next report links, an "On this page" list, shortcuts into the filtered table, and every chart. The old report's parts (added, dropped, and updated lists, county table, glance counts) are replaced by the newsletter's. Maintainers' notes move to `docs/maintainers/<edition>.md`.
- "Updated" means a fact changed, everywhere: newsletter, full report, charts, table filter, and RSS feed all count from `Comparison.updated`. Wording-only changes are `Comparison.reworded`. The November 2026 report now shows 7 updated, not 17.
- Section titles: "Who's hiring" is now "Hiring now", "Who's cutting jobs or closing" is "Layoffs", and "What's being built or proposed" is "Projects and construction".
- Default layout: In 60 seconds, Hiring now, events, Layoffs, Projects, What changed, Coming up. Stories, themes, charts, and "How to read this" are off by default but still available. AI paragraphs are off by default (`words = 0`).
- Events list only upcoming ones by default (`past_days = 0`); a recent job fair puts the employer under "Hiring now". "Coming up" lists at most five dates and leaves passed dates to the website (`max_overdue = 0`).
- `group_by` is replaced by `[[audience.group]]`.
- Only the newest edition gets a newsletter draft. Older editions added later are archived and published on the site without one.
- While a "Pipeline needs a look" issue is open, new problems are added to it as comments instead of opening another issue.
- Company profiles that share a name show the town in their title ("Starbucks, Camillus").

### Removed

- The first newsletter design's parts: "The short version", the intro, "At a glance", top stories, themes, "How to read this", the all-sections `audiences` part, and the compact "list" line style. The current layout used none of them. Their settings (`[intro]`, `[stories]`, `[themes]`, `[how_to_read]`, `max_figures`, an audience's `style`, each stage's `headline` in `config/events.toml`) and prompts (`intro.md`, `story.md`, `themes.md`) are gone too, about 150 statements in all. Output is unchanged.
- The June, August, and October 2024 editions from `archive/`. They were photocopier scans with no text, so they could not be parsed.

### Changed

- The newsletter is now a plain-language guide: a short version at the top; short stories under plain headlines; the bigger picture; three reader-focused sections (who's hiring, who's cutting jobs or closing, what's being built or proposed), each item written as sentences; what's coming up; and a short "how to read this". About 1,800 words instead of 3,100.
- Company names appear in normal capitalization ("Trader Joe's", "SRC, Inc."), with corrections and known acronyms in `config/names.toml`. Dates are written out ("November 23, 2026").
- Story headlines come from editable phrases per stage in `config/events.toml`.
- AI prompts ask for guidance, not lists, in plain words.

## 0.5.0 (2026-12-04)

### Added

- Drill-down: every chart bar and point links to the employer table filtered to match, or to the employer's profile. Each chart page lists the same links as text for keyboard and screen-reader users.
- Company profile pages on the site (`docs/companies/`), linked from charts and the table.
- The table reads filters and sort order from its link and keeps the link in step; new filters for town, reason given, and status since the last edition.
- A dashed "today" line on timelines; "date passed" markers follow it.
- `config/names.toml`: company name corrections.

### Changed

- Chart pages load the chart library from the site (`docs/charts/vendor/`), not an outside server.
- "LOCKHEED MARTIN'S" is shown as "LOCKHEED MARTIN", through `config/names.toml`. Other names are used as printed.

## 0.4.0 (2026-12-01)

### Added

- Charts for each audience, all made for every edition: sector scorecard, what changed, coming up, layoffs by date, towns, project timeline, reasons, employers adding and cutting jobs. `[charts] include` picks the draft's charts (default `lead`); the rest are offered in the draft issue with alt text and captions.
- A searchable, filterable, sortable table of every entry per edition (`docs/tables/`), linked from the site and the newsletter footer.
- Job seekers' list grouped by industry, ranked by new jobs, with named roles where the report gives them and old news left out (`group_by`, `rank_by = "new_jobs"`, `recent_only`).
- `event_date` and `event_when` on each entry.

### Changed

- Jobs charts leave out projects above `megaproject_jobs` and old news (`recent_years`), and say so in the subtitle.
- Charts show company names as DOL prints them.
- The county and industry charts are no longer in the draft by default; the county chart stays on the site.

### Fixed

- "450-person workforce" and similar hyphenated sizes count as existing staff, not new jobs.
- Defense and research firms are categorized as technology, not health care.

## 0.3.0 (2026-11-28)

### Added

- Newsletter parts: charts, top stories, patterns this edition (with the reasons given for layoffs and closings) and promises to watch. `[layout] order` sets which appear and where.
- Accessible charts with Altair: openings and closings by county and industry, projects by stage, and a trend once there are three editions. PNG for the newsletter, interactive pages on the site, screen-reader labels on every bar, and the numbers written out as text.
- Each entry's stage (proposed, opened, closing, and so on), stated reason, and reason theme, from `config/events.toml`.
- List lines can show DOL's own first sentence, so each says what happened.
- AI paragraphs are also rejected for names not in their data.

### Changed

- Free model choice: text-only models, no routers, direct-answer models before reasoning models, reasoning kept short, up to 5 tries per paragraph. Notes say which model wrote what and why others failed.

### Fixed

- A reissued PDF with the same text was archived as a new edition and, because of name sorting, treated as the older one. PDFs are now compared by text too, and reissues sort after the original.

## 0.2.0 (2026-11-28)

### Added

- Newsletter drafts for each new edition (`python pipeline.py newsletter`), with six audience sections set in `newsletter.toml` and prompts in `prompts/`. Free OpenRouter models write short paragraphs. Any paragraph that uses a number not in the report is rejected. Drafts arrive as GitHub issues, ready to paste into Substack.
- Every number in an entry is classified with spaCy (`cew/facts.py`, rules in `config/facts.toml`), including number words and vague amounts. Unclassified numbers are listed in each report.
- New entry fields: town, addresses, industry category, promised date, facts.
- Company profiles (`data/companies/`), a knowledge graph (`data/graph.json`) and `docs/llms.txt`.
- Sanity checks that hold back a badly parsed edition and open an issue.
- Documentation: `docs/DATA.md`, `CONTRIBUTING.md`.

### Changed

- Entries are matched across editions by company and text, so renamed or reordered entries show as changed.
- November 2026's stated workers affected rose from 528 to 538, because the parser now reads "operates with 10 staff members".
- A leading "A" is dropped from company names at the start of a sentence ("A CHICK-FIL-A").
- The RSS feed's build date is the latest edition's date, so rebuilding changes nothing.

### Fixed

- A file in `inbox/` that is not the report, or is damaged, is moved to `inbox/rejected/` instead of failing every later run.
- Downloads retry after network and server errors.
- The workflow rebases before pushing, and warns after 45 days without a new edition.

## 0.1.0 (2026-11-28)

- First release: archive, parse, compare, report, CSV, GitHub Pages site, and RSS feed.
