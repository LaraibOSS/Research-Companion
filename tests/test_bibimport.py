"""Importing a .bib file into the library: the shared function, the Lab
endpoint, and the command line.

A preview must change nothing on disk. An entry that is already held must be
counted as such, not added again and not silently dropped.
"""
from __future__ import annotations

import argparse

import pytest

from research_companion import store
from research_companion.interop.bibimport import MAX_BIB_CHARS, import_bibtex

_fastapi = pytest.importorskip("fastapi", reason="fastapi required for lab_api tests")
from fastapi.testclient import TestClient  # noqa: E402

from research_companion.agents.bus import Bus  # noqa: E402
from research_companion.lab_api import create_lab_app  # noqa: E402

BIB = """
@article{smith2019, title={Imported Work}, author={Smith, Jane and Doe, John},
  year={2019}, doi={10.1000/xyz}, abstract={What it is about.}}
@inproceedings{vaswani2017, title={Attention Is All You Need},
  author={Vaswani, Ashish}, year={2017}, eprint={1706.03762}, archivePrefix={arXiv}}
@comment{ignored}
"""


def _ids():
    return sorted(p.paper_id for p in store.list_papers())


def test_preview_counts_and_writes_nothing():
    report = import_bibtex(BIB, dry_run=True)
    assert report["dry_run"] is True
    assert report["total"] == 2
    assert report["would_add"] == 2 and report["added"] == 0
    assert report["already_in_library"] == 0 and report["skipped"] == 0
    assert [r["outcome"] for r in report["rows"]] == ["would_add", "would_add"]
    assert _ids() == []


def test_import_saves_details_only_papers():
    report = import_bibtex(BIB, dry_run=False)
    assert report["added"] == 2 and report["would_add"] == 0
    assert _ids() == ["bibtex:smith2019", "bibtex:vaswani2017"]
    meta = store.PaperMetadata.load("bibtex:smith2019")
    assert meta.title == "Imported Work"
    assert meta.authors == ["Smith, Jane", "Doe, John"]
    assert meta.year == 2019
    assert meta.abstract == "What it is about."
    assert meta.source_url == "https://doi.org/10.1000/xyz"
    assert meta.parse_source == "bibtex"
    assert meta.full_text_available is False
    assert [r["paper_id"] for r in report["rows"]] == [
        "bibtex:smith2019", "bibtex:vaswani2017"]


def test_second_import_adds_nothing_and_says_why():
    import_bibtex(BIB, dry_run=False)
    again = import_bibtex(BIB, dry_run=False)
    assert again["added"] == 0
    assert again["already_in_library"] == 2
    assert again["total"] == 2
    assert _ids() == ["bibtex:smith2019", "bibtex:vaswani2017"]


def test_an_entry_the_library_holds_under_its_doi_or_arxiv_id_is_not_added_twice():
    store.PaperMetadata(paper_id="doi:10.1000/xyz", title="Imported Work",
                        authors=[], year=2019).save()
    store.PaperMetadata(paper_id="arxiv:1706.03762", title="Attention",
                        authors=[], year=2017).save()
    report = import_bibtex(BIB, dry_run=False)
    assert report["added"] == 0 and report["already_in_library"] == 2
    assert {r["outcome"] for r in report["rows"]} == {"already_in_library"}
    assert _ids() == ["arxiv:1706.03762", "doi:10.1000/xyz"]


def test_entries_that_cannot_be_added_are_counted_with_a_reason():
    text = ("@article{, title={No key}}\n"
            "@article{dup, title={One}}\n"
            "@article{dup, title={Two}}\n")
    report = import_bibtex(text, dry_run=False)
    assert report["total"] == 3
    assert report["added"] == 1 and report["skipped"] == 2
    reasons = [r["reason"] for r in report["rows"] if r["outcome"] == "skipped"]
    assert reasons == ["This entry has no citation key.",
                       "The same citation key appears earlier in this file."]
    # every entry is in exactly one count
    assert (report["added"] + report["would_add"] + report["already_in_library"]
            + report["skipped"]) == report["total"]


def test_no_entries_is_reported_not_raised():
    for text in ("", "not bibtex at all", None):
        report = import_bibtex(text, dry_run=False)
        assert report["total"] == 0 and report["rows"] == []
    assert _ids() == []


def test_a_title_missing_falls_back_to_the_key():
    report = import_bibtex("@misc{k1, year={2020}}", dry_run=False)
    assert report["rows"][0]["title"] == "k1"
    assert store.PaperMetadata.load("bibtex:k1").title == "k1"


def test_command_line_reports_the_same_counts(capsys, tmp_path):
    from research_companion.cli import _cmd_import_bib

    bib = tmp_path / "in.bib"
    bib.write_text(BIB, encoding="utf-8")
    assert _cmd_import_bib(argparse.Namespace(file=str(bib))) == 0
    assert "Imported 2 entries (0 already present)" in capsys.readouterr().out
    assert _cmd_import_bib(argparse.Namespace(file=str(bib))) == 0
    assert "Imported 0 entries (2 already present)" in capsys.readouterr().out


# ---------------------------------------------------------------------------
# POST /api/library/import-bib
# ---------------------------------------------------------------------------

def _client():
    return TestClient(create_lab_app(Bus()))


def test_endpoint_previews_by_default():
    c = _client()
    resp = c.post("/api/library/import-bib", json={"content": BIB})
    assert resp.status_code == 200
    data = resp.json()
    assert data["dry_run"] is True and data["would_add"] == 2
    assert _ids() == []


def test_endpoint_imports_when_asked():
    c = _client()
    data = c.post("/api/library/import-bib",
                  json={"content": BIB, "dry_run": False}).json()
    assert data["added"] == 2
    assert _ids() == ["bibtex:smith2019", "bibtex:vaswani2017"]
    listed = {p["paper_id"] for p in c.get("/api/papers").json()}
    assert {"bibtex:smith2019", "bibtex:vaswani2017"} <= listed


def test_endpoint_refuses_an_oversized_file():
    c = _client()
    resp = c.post("/api/library/import-bib",
                  json={"content": "x" * (MAX_BIB_CHARS + 1), "dry_run": False})
    assert resp.status_code == 413
    assert _ids() == []


def test_endpoint_is_not_reachable_by_get():
    """It changes the library, so a bare GET must not run it."""
    assert _client().get("/api/library/import-bib").status_code == 405
