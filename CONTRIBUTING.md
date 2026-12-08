# Contributing and repairs

New here? Read [How it works](README.md#how-it-works) in the README, then [ARCHITECTURE.md](ARCHITECTURE.md) for the modules, data types, and a run step by step.

## When the parser breaks

DOL writes the report in Word and edits it by hand. Most breakages come from a layout change. The pipeline then holds the edition back and opens a "Pipeline needs a look" issue, so nothing wrong is published.

1. **Reproduce it.** Copy the PDF from `archive/` and run:

   ```bash
   python pipeline.py build
   ```

   The problems print to the terminal and land in `problems.md`.

2. **Find the stage that broke.** Open a Python shell:

   ```python
   import pdfplumber
   from cew.layout import read_paragraphs
   from cew.entries import split_entries
   paragraphs = read_paragraphs(pdfplumber.open("archive/2027-01-20.pdf"))
   result = split_entries(paragraphs)
   ```

   - If `paragraphs` are jumbled (words from two columns mixed, page numbers in text), the layout changed. See the constants at the top of `cew/layout.py`. `COLUMN_SPLIT_X` is where the left column ends; `PARAGRAPH_GAP` is the line spacing that starts a new paragraph. Print a page's words with `pdf.pages[0].extract_words()` to see the new positions.
   - If paragraphs look right but entries do not, check `SECTION_HEADINGS` and `BOILERPLATE_PREFIXES` in `cew/entries.py`. DOL may have reworded a heading.
   - If entries look right but a field is wrong, the fix is usually in a `config/` file (below), not code.

3. **Pin the fix with a test.** Add a regression test for the new edition next to `tests/test_regression_nov2026.py`, with counts you checked by hand against the PDF.

4. **Rebuild and check the golden file:**

   ```bash
   UPDATE_GOLDEN=1 python -m pytest -q tests/test_compare_and_report.py
   ```

   Then read the diff of `tests/golden/` before committing.

The sanity limits live in `cew/checks.py`. Change them only if DOL's report really has shrunk.

## Scanned PDFs

Scanned PDFs (pictures of pages with no text, such as photocopier scans) are not supported. The parser reads text, so it refuses them with "Page 1 has no text, so this looks like a scanned image." OCR was tried and misread enough company names to break matching across editions. Use a PDF with text instead, such as the one DOL publishes.

## Fixing a field without code

| Symptom | File | Fix |
|---|---|---|
| A jobs figure is under "Unclassified numbers", or has the wrong kind | `config/facts.toml` | Add the counted noun to `[nouns] jobs`, or the verb to the right `[verbs]` list |
| An entry has the wrong industry | `config/categories.toml` | Add or move a keyword |
| A building or office shows up as a town | `config/places.toml` | Add the word to `not_place_words` |
| An entry has no town, though the text names one | `config/places.toml` | Add the place to its county in `[known_places]`, or a named site to `[landmarks]` |
| An acronym is read as a company name | `cew/extract.py` | Add it to `NOT_COMPANY_NAMES` |

Words in `config/facts.toml` are dictionary forms: `worker`, not `workers`; `hire`, not `hired`. To see the forms spaCy uses for a sentence:

```bash
python -c "from cew.nlp import parse; print([(t.text, t.lemma_, t.dep_, t.head.text) for t in parse('It hired 12 welders.')])"
```

## Before a pull request

```bash
ruff check . && ruff format --check . && pydoclint cew pipeline.py scripts && mypy && python -m pytest -q && pip-audit -r requirements.txt --require-hashes --disable-pip
```

CI runs the same checks, and runs the tests under [coverage.py](https://coverage.readthedocs.io/) to list the lines and branches no test runs. To see that list locally:

```bash
coverage run -m pytest -q && coverage report
```

There is no minimum: use the list to find untested code worth a test, not to chase a number. Output that may be published must not contain em dashes; the tests check the report and the newsletter.

## Code style

- **Every function, method, and class has a Google-style docstring**, private and nested ones included: a one-line summary, then `Args:`, `Returns:` and, where it raises, `Raises:`. `ruff` checks public names, `pydoclint` checks that the sections match the signature, and `tests/test_docstrings.py` fails on any function or class without one.
- **Each function does one thing.** `ruff` fails a function with more than 25 statements, 6 arguments, or a complexity above 8. When one grows past that, split it at a natural seam (one step, one sentence, one panel) rather than raising the limit.
- **Module-level constants** get a docstring string on the line after them, saying what the value is for. No tool checks this; reviewers do.
- **No duplicated logic.** If the newsletter and the site need the same number or wording, both call one function (see `Comparison.updated` and `newsletter_input`).

## Upgrading dependencies

Dependencies are listed once, in `pyproject.toml`: what the pipeline needs under `[project] dependencies`, and tools for checks and tests under `[dependency-groups] dev`. `requirements.txt` is generated from it. It pins every package, including the ones those depend on, with hashes, so results do not change between runs and a tampered download is refused ([pip: repeatable installs](https://pip.pypa.io/en/stable/topics/repeatable-installs/)). Do not edit it by hand.

To add, remove, or upgrade a dependency, edit `pyproject.toml`, then regenerate the lock file with [uv](https://docs.astral.sh/uv/) (`pip install uv`):

```bash
uv pip compile pyproject.toml --group dev --generate-hashes --universal --python-version 3.12 -o requirements.txt
```

To upgrade everything the pins allow, add `--upgrade`. When upgrading spaCy, upgrade `en_core_web_sm` to the matching release. Then run the tests and read the golden-file diff: a new model can change which numbers are classified.
