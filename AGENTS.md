# AGENTS.md

Instructions for AI coding agents working on CNY Employer Watch. People should start with the [README](README.md). This file covers what an agent needs and links to the human docs rather than repeating them, as the [AGENTS.md format](https://agents.md/) suggests. Its layout follows GitHub's [lessons from over 2,500 AGENTS.md files](https://github.blog/ai-and-ml/github-copilot/how-to-write-a-great-agents-md-lessons-from-over-2500-repositories/): commands first, then structure, style, and boundaries.

Each rule either links its source or is marked **house rule**: a decision the maintainer made for this project.

## Commands

```bash
pip install -r requirements.txt          # also installs spaCy's English model
python pipeline.py build                 # rebuild data and site from archive/
python pipeline.py newsletter            # write newsletter/<latest>.md
```

While iterating, run only the tests for what you changed, as [temporalio/sdk-python](https://github.com/temporalio/sdk-python/blob/main/AGENTS.md) and [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai/blob/main/AGENTS.md) advise. For example:

```bash
python -m pytest -q tests/test_newsletter.py -k grace
```

Then run every check CI runs before saying a change is done:

```bash
ruff check . && ruff format --check . && pydoclint cew pipeline.py scripts && mypy && python -m pytest -q && pip-audit -r requirements.txt --require-hashes --disable-pip
```

When a change to the report is intended, refresh the golden file, then read the diff of `tests/golden/`:

```bash
UPDATE_GOLDEN=1 python -m pytest -q tests/test_compare_and_report.py
```

## Where things are

- `cew/`: the pipeline, one module per job. [ARCHITECTURE.md](ARCHITECTURE.md) lists every module and the data passed between them.
- `cew/newsletter/`: the newsletter and the full report, drawn by the same code.
- `config/*.toml`: words and places the parser uses. `newsletter.toml`: limits, labels, section order, and windows. [CONTRIBUTING.md](CONTRIBUTING.md) says which file fixes which symptom.
- `archive/`: DOL's PDFs, one per edition. `inbox/`: new PDFs waiting to be processed.
- `docs/` and `newsletter/`: written by the pipeline. Do not edit them by hand; change the code or config and rebuild.
- `tests/golden/`: the expected full report. `tests/test_docstrings.py`: fails on a function or class without a docstring.

## Boundaries

**Always**
- Run the checks above, and show their output.
- If output changes, run `build` and `newsletter`, and commit the regenerated files with the code. `tests/test_pipeline.py` fails until you do.
- Update README.md, ARCHITECTURE.md, and CHANGELOG.md in the same change when behavior changes. Keep the changelog for people, grouped as Added, Changed, and Fixed under an Unreleased heading ([Keep a Changelog](https://keepachangelog.com/en/1.1.0/)).

**Ask the maintainer first**
- Any change to what readers see: wording, labels, headings, sections, order, or chart design. Give the reason and the evidence with the proposal.
- A new dependency or tool. Dependencies live in `pyproject.toml`; `requirements.txt` is generated from it (CONTRIBUTING.md, "Upgrading dependencies"). Never edit it by hand.
- Changing a lint limit, a test's expectation, or the golden file beyond what the task asked for.
- Merging to `main`.

**Never**
- Commit secrets. `OPENROUTER_API_KEY` is a GitHub Actions secret. "Never commit secrets" was the most common helpful rule in GitHub's study.
- Reword a quote from DOL's report. Quotes are word for word.
- Skip, disable, or loosen a test to get a green run.
- Update the golden file without reading its diff.

## How to work with the maintainer

These come from mistakes made earlier in this project. **House rules.**

- **Answer every question asked.** Before moving on, check that each question in the maintainer's message has an answer. Do not fold an answer into the end of a long reply.
- **When asked for the best approach, recommend one.** Give the recommendation, the sources, and what it costs. Do not hand back a menu of options.
- **Give context for every proposal.** Say what problem it solves and how you know, so the maintainer can decide without asking.
- **Push back** when a request has a weakness, with the reason and a source, then do what the maintainer decides.
- **Do the smallest change that solves the problem.** Avoid unrelated cleanups in a behavior change. Add a dependency only if it clearly pays for itself and is actively maintained (see the [OpenSSF Scorecard "Maintained" check](https://github.com/ossf/scorecard/blob/main/docs/checks.md)). An unmaintained docstring checker was turned down for this reason.
- **Show evidence, not claims.** Report the command you ran and its output, or a screenshot ([Claude Code best practices](https://code.claude.com/docs/en/best-practices)). Read the rebuilt newsletter, not just the test results. For the interactive calendar, click a name, a bar, a dot, and a date label in a browser and check each opens the company page. Earlier, chart links were reported as working when they were not.

## What makes the newsletter and report useful

The first version restated DOL's report as one long list. Readers already have that report, so it added little. These rules exist to prevent that.

- **Lead with what changed.** The value is in the change since the last report, not the current state. Put the most important information first ([NN/g, inverted pyramid](https://www.nngroup.com/articles/inverted-pyramid/)). Each line says what changed ("Went from planned to open on June 22, 2026") before the background.
- **Summary first, details on request.** "In 60 seconds" leads to the sections, and each name links to its company page ([NN/g, progressive disclosure](https://www.nngroup.com/articles/progressive-disclosure/)).
- **Orient new readers.** Explain what a number or status means before using it, as "How this works" does for New, Updated, and Off the list. "The first rule of plain language is: write for your audience" ([digital.gov](https://digital.gov/guides/plain-language)).
- **Cut noise.** These are **house rules**:
  - Count something as updated only when a fact changed: stage, date, jobs, workers, pay, money, WARN notice, or section. Wording-only edits are counted, not listed.
  - Fold businesses with no change into one line of names.
  - Leave out old news. Entries whose latest year is older than `[charts] recent_years` stay out of totals and the calendar.
  - Call a date passed only after `[promises] grace_days`.
  - Treat the same name in a different town as a different business.
- **One source for every number.** The newsletter, the full report, and the charts must never disagree. Each number comes from one function: "updated" from `Comparison.updated` in `cew/compare.py`, field changes from `cew/changes.py`. Kent Beck's design rules include "no duplicated logic" ([Martin Fowler](https://martinfowler.com/bliki/BeckDesignRules.html)). The full report is the newsletter with `full_report_settings` (`cew/newsletter/config.py`). Apart from navigation, it differs only in showing every entry, full quotes, and extra charts.
- **Settings, not code, for editorial choices.** Limits (per status: `max_new`, `max_updated`, `max_listed`), windows, labels, and section order live in `newsletter.toml`. **House rule.**

## Writing that gets published

This covers the newsletter, the report, company pages, and chart text.

- **Labels say exactly what they mean.** Headings and labels describe their topic or purpose ([WCAG 2.4.6](https://www.w3.org/WAI/WCAG21/Understanding/headings-and-labels.html)).
  - Name the report by its date: "compared with the report of January 22, 2025", not "the report" or "last time".
  - Avoid catch-all labels like "Other dated items", "Facts", or a bare "Now open". Group items and say what each date marks ("Opened: September 14, 2026").
- **Link text names the destination** ([WCAG 2.4.4](https://www.w3.org/WAI/WCAG21/Understanding/link-purpose-in-context.html)). A business's name links to its page.
- **One idea per sentence.** Use headings so readers can scan ([digital.gov](https://digital.gov/guides/plain-language/writing/clear-short)).
- **Be consistent.** The same thing looks the same everywhere ([NN/g, consistency and standards](https://www.nngroup.com/articles/consistency-and-standards/)):
  - a status is always its emoji and its word ("🆕 New", "🔄 Updated", "➖ Off the list");
  - a business is always its bold name and town ("**Byrne Dairy & Deli (Camillus)**");
  - DOL's sentence is always quoted under the line.
- **Never use color or an emoji alone to carry meaning** ([WCAG 1.4.1](https://www.w3.org/WAI/WCAG21/Understanding/use-of-color.html)).
- **Use the serial (Oxford) comma:** "jobs, workers, and pay" ([APA Style](https://apastyle.apa.org/style-grammar-guidelines/punctuation/serial-comma)).
- **No em dashes. House rule.** Tests fail if one appears in the report, the newsletter, or a chart page.
- **Dates:**
  - Write dates in full in text: "October 1, 2026".
  - Charts use short months, "Oct 1, 2026", through `short_months` in `cew/prose.py`. The GOV.UK style guide allows truncated months "when space is an issue" ([GOV.UK A to Z](https://guidance.publishing.service.gov.uk/writing-to-gov-uk-standards/style-guides/a-to-z-style-guide/)). Alt text keeps full months.
- **Outreach copy stays factual and in the third person.** This is the line about the maintainer's work in `[pitch]`. **House rule.**

## Charts

- **Two-part text alternative.** Give every chart a short alt text and a long text version of its data ([W3C, complex images](https://www.w3.org/WAI/tutorials/images/complex/)). `ChartInfo` in `cew/charts.py` carries both.
- **3:1 contrast.** Marks needed to read a chart need 3:1 contrast against the background, unless text labels give the same information ([WCAG 1.4.11](https://www.w3.org/WAI/WCAG21/Understanding/non-text-contrast.html)). Known gap: the closings orange, `#f47230`, is 2.88:1 against white.
- **Desaturate context.** Emphasize what readers care about and desaturate the rest ([Datawrapper](https://www.datawrapper.de/blog/emphasize-with-color-in-data-visualizations)). On the calendar, items ahead are full color and past items have a faded fill with a full-color outline.
- **One window, two views.** The calendar opens on a window set in `newsletter.toml`: 90 days back and 365 ahead. The website version scrolls beyond it; the newsletter image lists later items as text under it. **House rule.**

## Code

- **Docstrings follow the [Google Python Style Guide, section 3.8](https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings):**
  - a summary line, then `Args:`, `Returns:` (or `Yields:`), and `Raises:` where they apply;
  - module-level constants get a docstring on the line after them;
  - `pydoclint` checks that the sections match the signature;
  - `tests/test_docstrings.py` currently requires a docstring on every function and class.
- **Prefer small, focused functions** ([Google Python Style Guide, 3.18](https://google.github.io/styleguide/pyguide.html#318-function-length)). Here `ruff` fails a function with more than 25 statements, 6 arguments, or a complexity above 8 (`pyproject.toml`). Split at a natural seam instead of raising the limit.
- **No duplicated logic** ([Beck's design rules](https://martinfowler.com/bliki/BeckDesignRules.html)). Before writing a helper, search `cew/` for one that already does the job.
- **Pin a fix with a test.** For a parser or data fix, add a regression test with counts checked by hand against the PDF (CONTRIBUTING.md, "When the parser breaks").

## Sources

For people and agents checking where a rule comes from.

**Writing AGENTS.md**
- [AGENTS.md format](https://agents.md/)
- [GitHub: how to write a great AGENTS.md, lessons from over 2,500 repositories](https://github.blog/ai-and-ml/github-copilot/how-to-write-a-great-agents-md-lessons-from-over-2500-repositories/)
- [Claude Code docs: CLAUDE.md and AGENTS.md](https://code.claude.com/docs/en/memory)
- [Anthropic: using CLAUDE.md files](https://www.claude.com/blog/using-claude-md-files)
- [Claude Code best practices](https://code.claude.com/docs/en/best-practices)

**Example AGENTS.md files from Python projects**
- [apache/airflow](https://github.com/apache/airflow/blob/main/AGENTS.md)
- [openai/openai-agents-python](https://github.com/openai/openai-agents-python/blob/main/AGENTS.md)
- [pydantic/pydantic-ai](https://github.com/pydantic/pydantic-ai/blob/main/AGENTS.md)
- [temporalio/sdk-python](https://github.com/temporalio/sdk-python/blob/main/AGENTS.md)

**Content and UX**
- [NN/g: inverted pyramid](https://www.nngroup.com/articles/inverted-pyramid/)
- [NN/g: progressive disclosure](https://www.nngroup.com/articles/progressive-disclosure/)
- [NN/g: consistency and standards](https://www.nngroup.com/articles/consistency-and-standards/)
- [digital.gov: plain language guide](https://digital.gov/guides/plain-language)
- [digital.gov: clear, short writing](https://digital.gov/guides/plain-language/writing/clear-short)
- [APA Style: serial comma](https://apastyle.apa.org/style-grammar-guidelines/punctuation/serial-comma)
- [GOV.UK A to Z style guide (dates)](https://guidance.publishing.service.gov.uk/writing-to-gov-uk-standards/style-guides/a-to-z-style-guide/)

**Accessibility and charts**
- [WCAG 2.1, 1.4.1 Use of color](https://www.w3.org/WAI/WCAG21/Understanding/use-of-color.html)
- [WCAG 2.1, 1.4.11 Non-text contrast](https://www.w3.org/WAI/WCAG21/Understanding/non-text-contrast.html)
- [WCAG 2.1, 2.4.4 Link purpose](https://www.w3.org/WAI/WCAG21/Understanding/link-purpose-in-context.html)
- [WCAG 2.1, 2.4.6 Headings and labels](https://www.w3.org/WAI/WCAG21/Understanding/headings-and-labels.html)
- [W3C: complex images](https://www.w3.org/WAI/tutorials/images/complex/)
- [Datawrapper: emphasize with color](https://www.datawrapper.de/blog/emphasize-with-color-in-data-visualizations)

**Code and maintenance**
- [Google Python Style Guide, 3.8 Comments and docstrings](https://google.github.io/styleguide/pyguide.html#38-comments-and-docstrings)
- [Google Python Style Guide, 3.18 Function length](https://google.github.io/styleguide/pyguide.html#318-function-length)
- [Martin Fowler: Beck design rules](https://martinfowler.com/bliki/BeckDesignRules.html)
- [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/)
- [OpenSSF Scorecard checks ("Maintained")](https://github.com/ossf/scorecard/blob/main/docs/checks.md)
