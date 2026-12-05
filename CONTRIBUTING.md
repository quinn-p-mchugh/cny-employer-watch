# Contributing and repairs

New here? Read [How it works](README.md#how-it-works) in the README, then [ARCHITECTURE.md](ARCHITECTURE.md) for the modules, data types and a run step by step.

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

Older editions sometimes exist only as photocopier scans: pictures of pages with no text. The parser reads text, so it refuses them with "Page 1 has no text, so this looks like a scanned image."

Add a text layer with [OCRmyPDF](https://ocrmypdf.readthedocs.io/) (free; needs Tesseract and unpaper):

```bash
ocrmypdf --rotate-pages --deskew --clean --tesseract-config config/ocr.cfg scan.pdf archive/2024-06-03.pdf
```

`--clean` only cleans the copy Tesseract reads; the page images stay as scanned. `config/ocr.cfg` stops Tesseract from reading the wide gaps in justified text as dashes or bars, which the report never prints and which split company names.

Name the file by its "Latest update on" date, then run `python pipeline.py build`. OCR still misreads the odd letter (for example `O'REILLY` as `Q'REILLY`). Compare the new edition's company names with its neighbours and fix any you find before relying on its comparisons.

## Fixing a field without code

| Symptom | File | Fix |
|---|---|---|
| A jobs figure is under "Unclassified numbers", or has the wrong kind | `config/facts.toml` | Add the counted noun to `[nouns] jobs`, or the verb to the right `[verbs]` list |
| An entry has the wrong industry | `config/categories.toml` | Add or move a keyword |
| A building or office shows up as a town | `config/places.toml` | Add the word to `not_place_words` |
| An acronym is read as a company name | `cew/extract.py` | Add it to `NOT_COMPANY_NAMES` |

Words in `config/facts.toml` are dictionary forms: `worker`, not `workers`; `hire`, not `hired`. To see the forms spaCy uses for a sentence:

```bash
python -c "from cew.nlp import parse; print([(t.text, t.lemma_, t.dep_, t.head.text) for t in parse('It hired 12 welders.')])"
```

## Before a pull request

```bash
ruff check . && ruff format --check . && python -m pytest -q
```

CI runs the same checks. Write plain, short docstrings in the Google style; `ruff` checks them. Output that may be published must not contain em dashes; the tests check the report and the newsletter.

## Upgrading dependencies

Versions are pinned in `requirements.txt` so results do not change between runs. When upgrading spaCy, upgrade `en_core_web_sm` to the matching release. Then run the tests and read the golden-file diff: a new model can change which numbers are classified.
