"""Tests for the novelty-vs-OpenReview evaluation harness.

All seams injected: no network, no model, an isolated store.

The harness's one job is to report only what was assessed. A paper whose run
failed, or whose claims got no verdict, has no score; these tests pin that it
is counted beside the result and never inside it.
"""
from __future__ import annotations

import json

from research_companion import store
from research_companion.eval.novelty_openreview import (
    VERDICT_SCORES,
    run_cases,
    score_paper,
)
from research_companion.prompts import extraction_prompt_sha256

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _seed(pid: str, human: float, *, text: bool = True) -> dict:
    """Seed one paper (metadata, extraction, optionally text); return its case."""
    store.PaperMetadata(paper_id=pid, title=f"Test paper {pid}", authors=["Author A"]).save()
    store.save_extraction(
        pid,
        {
            "concepts": [{"name": "RAG", "definition": "retrieval-augmented generation"}],
            "methods": [], "datasets": [], "claims": [], "results": [], "related_work": [],
        },
        prompt_sha=extraction_prompt_sha256(),
    )
    if text:
        store.save_text(pid, f"Fulltext of {pid}. We propose X here.")
    return {"paper_id": pid, "human_novelty": float(human)}


def _llm_for(script: dict[str, list[tuple[str, float]]], calls: list[str] | None = None):
    """A fake model driven by a script: paper_id -> [(verdict, confidence), ...].

    The contribution call returns one claim per script entry, named so the
    comparison call can find its entry again. A verdict of "BROKEN" answers
    with text that is not JSON, which makes the agent run fail.
    """

    def _note(pid: str) -> None:
        if calls is not None:
            calls.append(pid)

    def llm(prompt: str) -> str:
        if '"evidence_quote"' in prompt:
            for pid, entries in script.items():
                if f"Test paper {pid}" in prompt:
                    _note(pid)
                    return json.dumps({"claims": [
                        {"text": f"{pid} claim {i}", "kind": "method",
                         "evidence_quote": "We propose X"}
                        for i in range(len(entries))
                    ]})
            raise AssertionError("contribution prompt for a paper the script does not know")
        for pid, entries in script.items():
            for i, (verdict, confidence) in enumerate(entries):
                if f"{pid} claim {i}" in prompt:
                    _note(pid)
                    if verdict == "BROKEN":
                        return "not json"
                    return json.dumps({"verdict": verdict, "confidence": confidence,
                                       "closest_prior": [], "rationale": "scripted"})
        raise AssertionError("comparison prompt for a claim the script does not know")

    return llm


def _fake_search(query: str):
    """One related paper for any query."""
    from research_companion.discover import DiscoveredPaper
    return [
        DiscoveredPaper(
            title="Related Work", authors=[], year=2023,
            citation_count=0, arxiv_id=None, doi=None, s2_id=None, url="",
        )
    ]


def _only_record(script, *, human: float = 4, text: bool = True, calls=None) -> dict:
    """Run the single paper in *script* and return its record."""
    (pid,) = script
    case = _seed(pid, human, text=text)
    result = run_cases([case], llm=_llm_for(script, calls), search=_fake_search)
    (record,) = result["papers"]
    return record


# ---------------------------------------------------------------------------
# Scoring: only claims with a real verdict count
# ---------------------------------------------------------------------------


def test_verdict_to_score_mapping():
    """novel=5, incremental=3.5, overlaps=2, anticipated=1."""
    assert VERDICT_SCORES["novel"] == 5.0
    assert VERDICT_SCORES["incremental"] == 3.5
    assert VERDICT_SCORES["overlaps"] == 2.0
    assert VERDICT_SCORES["anticipated"] == 1.0


def test_score_uses_only_assessed_claims():
    claims = [{"verdict": "novel", "confidence": 1.0},
              {"verdict": "unassessed", "confidence": 1.0},
              {"verdict": "anticipated", "confidence": 1.0}]
    assert score_paper(claims) == 3.0  # (5.0 + 1.0) / 2, the unassessed claim ignored


def test_score_is_none_without_an_assessed_claim():
    assert score_paper([]) is None
    assert score_paper([{"verdict": "unassessed", "confidence": 0.9}]) is None


def test_score_plain_mean_when_confidences_are_zero():
    assert score_paper([{"verdict": "novel", "confidence": 0.0},
                        {"verdict": "overlaps", "confidence": 0.0}]) == 3.5


# ---------------------------------------------------------------------------
# Per-paper record: assessed, or not assessed with a reason
# ---------------------------------------------------------------------------


def test_mixed_claims_are_scored_on_the_assessed_ones():
    rec = _only_record({"local:nv_a": [("novel", 1.0), ("maybe", 1.0)]})
    assert rec["assessed"] is True
    assert rec["model_score"] == 5.0
    assert (rec["claims_total"], rec["claims_assessed"]) == (2, 1)
    assert rec["verdict_counts"] == {"novel": 1, "unassessed": 1}
    assert rec["claims"] == [{"verdict": "novel", "confidence": 1.0},
                             {"verdict": "unassessed", "confidence": 1.0}]
    assert rec["prior_art_count"] == 1
    assert rec["reason"] == "" and rec["error"] == ""


def test_failed_run_is_not_assessed():
    rec = _only_record({"local:nv_a": [("BROKEN", 1.0)]})
    assert rec["assessed"] is False
    assert rec["model_score"] is None
    assert rec["reason"].startswith("agent run failed: ")
    assert rec["error"]


def test_paper_with_no_claims_is_not_assessed():
    rec = _only_record({"local:nv_a": []})
    assert rec["assessed"] is False and rec["model_score"] is None
    assert rec["reason"] == "no claims were extracted"
    assert rec["error"] == ""


def test_paper_with_only_unassessed_claims_is_not_assessed():
    rec = _only_record({"local:nv_a": [("maybe", 1.0)]})
    assert rec["assessed"] is False and rec["model_score"] is None
    assert rec["reason"] == "no claim received a verdict"
    assert (rec["claims_total"], rec["claims_assessed"]) == (1, 0)


def test_paper_without_text_is_not_assessed_and_costs_nothing():
    calls: list[str] = []
    rec = _only_record({"local:nv_a": [("novel", 1.0)]}, text=False, calls=calls)
    assert rec["assessed"] is False and rec["model_score"] is None
    assert rec["reason"] == "no text in the store for this paper"
    assert calls == []
