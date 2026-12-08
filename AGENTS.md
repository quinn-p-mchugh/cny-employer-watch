# AGENTS.md

Instructions for AI coding agents working on this repository. People should start with the [README](README.md). This file adds what an agent needs and points to the human docs rather than repeating them, as the [AGENTS.md format](https://agents.md/) suggests.

Read before changing code:

- [README.md, "How it works"](README.md#how-it-works): what the pipeline does and who reads the output.
- [ARCHITECTURE.md](ARCHITECTURE.md): every module, the data types passed between stages, and a run step by step.
- [CONTRIBUTING.md](CONTRIBUTING.md): fixing the parser, fixing fields in `config/`, and code style.

## Commands

Install (also installs spaCy's English model):

```bash
pip install -r requirements.txt
```

Rebuild the site from `archive/`:

```bash
python pipeline.py build
```

Write the newsletter for the latest edition:

```bash
python pipeline.py newsletter
```

Run every check CI runs, before saying a change is done:

```bash
ruff check . && ruff format --check . && pydoclint cew pipeline.py scripts && python -m pytest -q
```

When a change to the report is intended, refresh the golden file, then read the diff of `tests/golden/` before committing:

```bash
UPDATE_GOLDEN=1 python -m pytest -q tests/test_compare_and_report.py
```

## Before a change is done

- Run the checks above. All must pass.
- If output changes, run `build` and `newsletter`, and commit the regenerated files with the code.
- Do not edit generated output by hand. The pipeline writes `newsletter/` and most of `docs/` (see `cew/site.py` and `cew/knowledge.py`). Change the code or the config, then rebuild.
- Add a line to `CHANGELOG.md` under the unreleased version for anything a reader or maintainer would notice.
- Never commit keys. `OPENROUTER_API_KEY` is a GitHub Actions secret (README, "Setup").

## Code

- Every function, method, and class has a [Google-style docstring](https://google.github.io/styleguide/pyguide.html#383-functions-and-methods): a summary line, then `Args:`, `Returns:`, and `Raises:` where they apply. This project requires one on private and nested functions too, which is stricter than Google's guide. `pydoclint` checks that the sections match the signature, and `tests/test_docstrings.py` fails on any function or class without one.
- Module-level constants get a docstring on the line after them.
- Each function does one thing. `ruff` fails a function with more than 25 statements, 6 arguments, or a complexity above 8 (`pyproject.toml`). Split the function; do not raise the limits.
- One source for every number and phrase. The newsletter and the full report are drawn by the same code (`render_newsletter` and `render_report` in `cew/newsletter/render.py`, with `full_report_settings` in `cew/newsletter/config.py`). Apart from navigation, the full report differs only in showing every entry, full quotes, and extra charts. Every "updated" count comes from `Comparison.updated` in `cew/compare.py`. Do not compute either a second time.
- Prefer settings over code. Limits, wording, and section order live in `newsletter.toml`; place names, industries, and fact words live in `config/`.

## Writing that gets published

This covers the newsletter, the report, company pages, and chart text.

- No em dashes. Tests fail if one appears in the report, the newsletter, or a chart page.
- Use the serial (Oxford) comma: "jobs, workers, and pay". [APA Style](https://apastyle.apa.org/style-grammar-guidelines/punctuation/serial-comma) requires it; this project uses it in every file.
- Quote DOL's text word for word. Never reword a quote.
- Write dates in full in text ("October 1, 2026"). Charts use short months ("Oct 1, 2026") to save room, through `short_months` in `cew/prose.py`. Alt text keeps full months.
- Show status with words, never with an emoji or a color alone ("🆕 New", "🔄 Updated"). WCAG 2.1 requires that color is ["not used as the only visual means of conveying information"](https://www.w3.org/WAI/WCAG21/Understanding/use-of-color.html).

## Charts

- Give every chart a short alt text and a long text version of its data. The W3C [complex images tutorial](https://www.w3.org/WAI/tutorials/images/complex/) calls for this "two-part text alternative" for graphs and charts. `ChartInfo` in `cew/charts.py` carries both.
- Marks needed to read a chart need 3:1 contrast against the background ([WCAG 2.1, 1.4.11](https://www.w3.org/WAI/WCAG21/Understanding/non-text-contrast.html)). The criterion does not apply when text labels on the chart give the same information. Known gap: the closings orange, `#f47230`, is 2.88:1 against white.
- Calendar (`cew/newsletter/timeline.py` and `calendar_chart` in `cew/charts.py`): past items are filled with a faded tint and keep a full-color outline; future items are full color. This is a project decision. After changing the website calendar, check in a browser that clicking a name, bar, dot, or date label opens the company page, and that dragging pans without opening a page.
