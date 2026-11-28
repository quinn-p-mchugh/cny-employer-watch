# Changelog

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

- First release: archive, parse, compare, report, CSV, GitHub Pages site and RSS feed.
