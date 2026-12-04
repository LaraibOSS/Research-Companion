"""Fetching SciFact and turning its dev split into claim-audit cases.

The claim-audit benchmark has never been run on a real labelled set; its
tests use a fake model. SciFact (Wadden et al., 2020) is the standard one:
expert-written claims, each paired with the abstract it cites and labelled
SUPPORT, CONTRADICT or, by having no evidence, not enough information.

The rows in `fixtures/scifact_sample.json` are three real claims and their
three abstracts from the dev split.
"""
from __future__ import annotations

import hashlib
import io
import json
import tarfile
from pathlib import Path

import pytest

from research_companion.eval import claim_audit_bench
from research_companion.eval import scifact_fetch as sf

_REAL = json.loads((Path(__file__).parent / "fixtures" / "scifact_sample.json")
                   .read_text(encoding="utf-8"))
_CLAIMS, _CORPUS = _REAL["claims"], _REAL["corpus"]


def _jsonl(rows: list[dict]) -> bytes:
    return "".join(json.dumps(r) + "\n" for r in rows).encode("utf-8")


def _tarball(claims: list[dict] = _CLAIMS, corpus: list[dict] = _CORPUS,
             names: tuple[str, str] = ("data/claims_dev.jsonl", "data/corpus.jsonl")) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in zip(names, (_jsonl(claims), _jsonl(corpus)), strict=True):
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


@pytest.fixture
def pinned(monkeypatch):
    data = _tarball()
    monkeypatch.setattr(sf, "SHA256", hashlib.sha256(data).hexdigest())
    return data


# -- conversion ------------------------------------------------------------------

def test_each_claim_and_cited_abstract_becomes_one_case():
    cases, counts = sf.convert(_CLAIMS, _CORPUS)
    assert [(c["scifact_claim_id"], c["label"], c["type"]) for c in cases] == [
        (1, "not_supported", "noinfo"),
        (49, "supported", "support"),
        (51, "not_supported", "contradict")]
    assert counts == {"claims": 3, "cases": 3, "support": 1, "contradict": 1, "noinfo": 1,
                      "skipped_mixed_labels": 0, "skipped_missing_abstract": 0}


def test_the_passage_is_the_whole_abstract_for_every_type():
    # Not the rationale sentences: only SUPPORT and CONTRADICT cases have
    # them, so the length of the passage would give the label away.
    cases, _ = sf.convert(_CLAIMS, _CORPUS)
    by_doc = {d["doc_id"]: " ".join(d["abstract"]) for d in _CORPUS}
    assert all(c["passage"] == by_doc[c["doc_id"]] for c in cases)
    assert cases[1]["claim"] == "ADAR1 binds to Dicer to cleave pre-miRNA."


def test_a_cited_abstract_with_no_evidence_is_a_noinfo_case():
    claim = {"id": 7, "claim": "c", "cited_doc_ids": [5953485, 45638119],
             "evidence": {"5953485": [{"sentences": [1], "label": "SUPPORT"}]}}
    cases, counts = sf.convert([claim], _CORPUS)
    assert [(c["doc_id"], c["type"]) for c in cases] == [(5953485, "support"),
                                                          (45638119, "noinfo")]
    assert counts["cases"] == 2


def test_an_abstract_annotated_both_ways_is_skipped_and_counted():
    claim = {"id": 7, "claim": "c", "cited_doc_ids": [5953485],
             "evidence": {"5953485": [{"sentences": [1], "label": "SUPPORT"},
                                      {"sentences": [2], "label": "CONTRADICT"}]}}
    cases, counts = sf.convert([claim], _CORPUS)
    assert cases == [] and counts["skipped_mixed_labels"] == 1


def test_a_cited_abstract_missing_from_the_corpus_is_skipped_and_counted():
    claim = {"id": 7, "claim": "c", "cited_doc_ids": [999], "evidence": {}}
    cases, counts = sf.convert([claim], _CORPUS)
    assert cases == [] and counts["skipped_missing_abstract"] == 1


def test_the_converted_file_loads_in_the_claim_audit_benchmark(tmp_path, pinned):
    sf.fetch(tmp_path, download=lambda url: pinned)
    cases, skipped = claim_audit_bench.load_cases(tmp_path / "claims_dev.jsonl")
    assert len(cases) == 3 and skipped == []
    assert [c.type for c in cases] == ["noinfo", "support", "contradict"]


# -- fetching ----------------------------------------------------------------------

def test_fetch_writes_the_cases_and_a_source_record(tmp_path, pinned):
    urls = []
    record = sf.fetch(tmp_path, download=lambda u: urls.append(u) or pinned)
    assert urls == [sf.URL]
    saved = json.loads((tmp_path / "claims_dev.jsonl.source.json").read_text(encoding="utf-8"))
    assert saved == record
    assert record["sha256"] == hashlib.sha256(pinned).hexdigest()
    assert record["split"] == "dev" and record["counts"]["cases"] == 3
    assert "CC BY 4.0" in record["licence"] and "ODC-By" in record["licence"]


def test_a_download_that_is_not_the_pinned_file_is_refused(tmp_path, pinned):
    with pytest.raises(sf.ChecksumMismatch, match="nothing was written"):
        sf.fetch(tmp_path / "out", download=lambda u: pinned + b"x")
    assert not (tmp_path / "out").exists()


def test_an_archive_without_the_dev_split_is_refused(tmp_path, monkeypatch):
    data = _tarball(names=("data/other.jsonl", "data/corpus.jsonl"))
    monkeypatch.setattr(sf, "SHA256", hashlib.sha256(data).hexdigest())
    with pytest.raises(ValueError, match="claims_dev.jsonl"):
        sf.fetch(tmp_path / "out", download=lambda u: data)
    assert not (tmp_path / "out").exists()


def test_the_command_reports_a_refused_download(tmp_path, pinned, capsys):
    code = sf.main(["--dest", str(tmp_path)], download=lambda u: b"not the file")
    assert code == 2
    assert "nothing was written" in capsys.readouterr().err


def test_the_command_says_what_it_wrote(tmp_path, pinned, capsys):
    assert sf.main(["--dest", str(tmp_path)], download=lambda u: pinned) == 0
    out = capsys.readouterr().out
    assert "3 cases" in out and "1 support, 1 contradict, 1 noinfo" in out
