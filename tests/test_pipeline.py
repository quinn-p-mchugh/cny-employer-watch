"""End-to-end: `build` and `newsletter` on a copy of the archive reproduce the committed output."""

import shutil
from pathlib import Path

import pytest
from conftest import ROOT

import pipeline
from cew.site import SiteInfo

TEXT_SUFFIXES = {".md", ".html", ".json", ".csv", ".xml", ".yml", ".txt", ".js"}
"""Files compared byte for byte. Images are left out: fonts can render differently between machines."""


def text_files(folder):
    """Paths of the text files under `folder`, relative to it."""
    return {p.relative_to(folder) for p in folder.rglob("*") if p.is_file() and p.suffix in TEXT_SUFFIXES}


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """Run `build` and `newsletter` in a fresh folder holding only the inputs a run reads."""
    root = tmp_path_factory.mktemp("repo")
    for name in ("archive", "prompts"):
        shutil.copytree(ROOT / name, root / name)
    shutil.copy(ROOT / "newsletter.toml", root)
    with pytest.MonkeyPatch.context() as mp:
        mp.delenv("OPENROUTER_API_KEY", raising=False)
        mp.delenv("GITHUB_OUTPUT", raising=False)
        paths, site = pipeline.Paths(root), SiteInfo(pipeline.DEFAULT_REPO)
        pipeline.cmd_build(paths, site)
        draft = pipeline.cmd_newsletter(paths, site, None)
    return root, draft


@pytest.mark.parametrize("folder", ["docs", "data", "newsletter"])
def test_a_fresh_run_reproduces_the_committed_output(built, folder):
    """If this fails, the code changed the output: run `build` and `newsletter`, and commit what they write."""
    root, _ = built
    made, committed = text_files(root / folder), text_files(ROOT / folder) - {Path("DATA.md")}  # written by hand
    assert made == committed
    differ = [str(p) for p in sorted(made) if (root / folder / p).read_bytes() != (ROOT / folder / p).read_bytes()]
    assert not differ, f"Rebuild and commit: {differ[:10]}"


def test_newsletter_drafts_the_latest_edition_and_says_why_ai_is_off(built):
    root, draft = built
    assert draft == root / "newsletter" / "2026-11-23.md"
    assert "No OPENROUTER_API_KEY secret is set" in (root / "newsletter-notes.md").read_text()
    assert not (root / "problems.md").exists()
