"""Tests for the novelty-vs-OpenReview evaluation harness.

All seams injected: no network, no model, an isolated store.

The harness's one job is to report only what was assessed. A paper whose run
failed, or whose claims got no verdict, has no score; these tests pin that it
is counted beside the result and never inside it.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from research_companion import store
from research_companion.eval.novelty_openreview import (
    VERDICT_SCORES,
    load_cases,
    permutation_pvalue,
    run_cases,
    run_info,
    score_paper,
)
from research_companion.prompts import extraction_prompt_sha256, novelty_prompt_sha256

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


def _run(script, humans: dict[str, float], *, calls=None, **kwargs) -> dict:
    """Seed every paper in *script* with its reviewer score and run them all."""
    cases = [_seed(pid, humans[pid]) for pid in script]
    return run_cases(cases, llm=_llm_for(script, calls), search=_fake_search, **kwargs)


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


# ---------------------------------------------------------------------------
# The result: agreement over assessed papers only, with denominators
# ---------------------------------------------------------------------------

_ORDERED = {
    "local:nv_a": [("anticipated", 1.0)],
    "local:nv_b": [("overlaps", 1.0)],
    "local:nv_c": [("incremental", 1.0)],
    "local:nv_d": [("novel", 1.0)],
}
_ORDERED_HUMANS = {"local:nv_a": 1, "local:nv_b": 2, "local:nv_c": 3, "local:nv_d": 4}


def test_not_assessed_papers_are_outside_the_correlation():
    # nv_e fails. Its reviewer score is the highest, so counting it at any
    # middling score would break the perfect rank order of the other four.
    script = {**_ORDERED, "local:nv_e": [("BROKEN", 1.0)]}
    r = _run(script, {**_ORDERED_HUMANS, "local:nv_e": 5})
    assert (r["n_cases"], r["n_assessed"], r["n_not_assessed"]) == (5, 4, 1)
    assert r["rank_agreement"] == pytest.approx(1.0)
    assert r["agreement_note"] == ""


def test_p_value_is_the_permutation_test_on_the_assessed_pairs():
    script = {**_ORDERED, "local:nv_e": [("BROKEN", 1.0)]}
    r = _run(script, {**_ORDERED_HUMANS, "local:nv_e": 5})
    assessed = [p for p in r["papers"] if p["assessed"]]
    assert len(assessed) == 4
    assert r["permutation_p"] == permutation_pvalue(
        [p["human_novelty"] for p in assessed], [p["model_score"] for p in assessed])


def test_fewer_than_three_assessed_gives_none_not_zero():
    script = {"local:nv_a": [("novel", 1.0)], "local:nv_b": [("overlaps", 1.0)]}
    r = _run(script, {"local:nv_a": 4, "local:nv_b": 2})
    assert r["rank_agreement"] is None and r["permutation_p"] is None
    assert r["agreement_note"] == "2 assessed, at least 3 needed"


def test_identical_model_scores_give_none_not_zero():
    script = {pid: [("novel", 1.0)] for pid in ("local:nv_a", "local:nv_b", "local:nv_c")}
    r = _run(script, {"local:nv_a": 2, "local:nv_b": 3, "local:nv_c": 4})
    assert r["n_assessed"] == 3
    assert r["rank_agreement"] is None and r["permutation_p"] is None
    assert r["agreement_note"] == "model scores do not vary"


def test_identical_reviewer_scores_give_none_not_zero():
    script = {"local:nv_a": [("novel", 1.0)], "local:nv_b": [("overlaps", 1.0)],
              "local:nv_c": [("anticipated", 1.0)]}
    r = _run(script, {"local:nv_a": 3, "local:nv_b": 3, "local:nv_c": 3})
    assert r["rank_agreement"] is None and r["permutation_p"] is None
    assert r["agreement_note"] == "reviewer scores do not vary"


def test_claim_totals_cover_every_paper():
    script = {"local:nv_a": [("novel", 1.0), ("maybe", 1.0)], "local:nv_b": [("overlaps", 1.0)]}
    r = _run(script, {"local:nv_a": 4, "local:nv_b": 2})
    assert r["claims"] == {"total": 3, "assessed": 2,
                           "by_verdict": {"novel": 1, "overlaps": 1, "unassessed": 1}}


# ---------------------------------------------------------------------------
# Reading cases: a row that cannot be used is listed, not fatal and not lost
# ---------------------------------------------------------------------------


def test_bad_rows_are_listed_with_line_numbers(tmp_path):
    rows = [
        '{"paper_id": "local:nv_a", "human_novelty": 4, "title": "Kept"}',
        "not json",
        '{"human_novelty": 3}',
        '{"paper_id": "local:nv_b"}',
        '{"paper_id": "local:nv_c", "human_novelty": "high"}',
        '{"paper_id": "local:nv_d", "human_novelty": true}',
        '{"paper_id": "local:nv_e", "human_novelty": 7}',
        '{"paper_id": "local:nv_f", "human_novelty": NaN}',
        '{"paper_id": "local:nv_a", "human_novelty": 2}',
    ]
    path = tmp_path / "cases.jsonl"
    path.write_text("\n".join(rows) + "\n", encoding="utf-8")

    cases, skipped = load_cases(path)

    assert cases == [{"paper_id": "local:nv_a", "human_novelty": 4.0, "title": "Kept"}]
    assert [s["line"] for s in skipped] == [2, 3, 4, 5, 6, 7, 8, 9]
    reasons = {s["line"]: s["reason"] for s in skipped}
    assert reasons[2].startswith("not valid JSON")
    assert reasons[3] == "missing 'paper_id'"
    assert reasons[4] == "missing 'human_novelty'"
    for line in (5, 6, 7, 8):
        assert reasons[line] == "'human_novelty' is not a number between 1 and 5"
    assert reasons[9] == "duplicate paper_id"


# ---------------------------------------------------------------------------
# The run record: which model, which prompt, which limits
# ---------------------------------------------------------------------------


def test_limit_runs_only_the_first_n_cases():
    calls: list[str] = []
    script = {pid: [("novel", 1.0)] for pid in ("local:nv_a", "local:nv_b", "local:nv_c")}
    r = _run(script, {"local:nv_a": 2, "local:nv_b": 3, "local:nv_c": 4}, calls=calls, limit=2)
    assert [p["paper_id"] for p in r["papers"]] == ["local:nv_a", "local:nv_b"]
    assert r["n_cases"] == 2
    assert "local:nv_c" not in calls


def test_run_record_names_the_model_and_the_prompt():
    info = run_info(provider="ollama", model="m1", cases_file="c.jsonl", limit=5)
    assert (info["provider"], info["model"], info["limit"]) == ("ollama", "m1", 5)
    assert info["cases_file"] == "c.jsonl"
    assert info["prompt_sha256"] == novelty_prompt_sha256()
    assert (info["fulltext_char_limit"], info["abstract_char_limit"]) == (20000, 300)
    assert info["date"].endswith("+00:00")


def test_run_record_resolves_the_default_provider_and_model():
    # conftest pins the provider to anthropic; no model given means its default.
    from research_companion import llm

    info = run_info(provider=None, model=None, cases_file="c.jsonl", limit=None)
    assert info["provider"] == "anthropic"
    assert info["model"] == llm.default_model("anthropic")


def test_recorded_truncation_limits_match_the_agent():
    # The harness records the agent's truncation as constants of the run. If
    # the agent's limits change, this fails until the record changes with them.
    from research_companion.agents import novelty

    src = Path(novelty.__file__).read_text(encoding="utf-8")
    assert "fulltext[:20000]" in src
    assert "abstract[:300]" in src


def test_result_carries_run_and_skipped_rows():
    script = {"local:nv_a": [("novel", 1.0)]}
    skipped = [{"line": 2, "reason": "not valid JSON (Expecting value)"}]
    r = _run(script, {"local:nv_a": 4}, run={"provider": "x"}, skipped_rows=skipped)
    assert r["run"] == {"provider": "x"}
    assert r["n_skipped_rows"] == 1
    assert r["skipped_rows"] == skipped


def test_result_without_skipped_rows_says_zero():
    r = _run({"local:nv_a": [("novel", 1.0)]}, {"local:nv_a": 4})
    assert r["n_skipped_rows"] == 0 and r["skipped_rows"] == []
    assert r["run"] == {}
