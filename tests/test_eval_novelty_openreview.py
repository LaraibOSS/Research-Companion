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
from research_companion.eval._common import BenchFormatError
from research_companion.eval.novelty_openreview import (
    VERDICT_SCORES,
    checkpoint_header,
    load_cases,
    load_checkpoint,
    main,
    paper_record,
    permutation_pvalue,
    render_markdown,
    run_cases,
    run_info,
    score_paper,
    summary_lines,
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


# ---------------------------------------------------------------------------
# Checkpoint: an interrupted run resumes without paying twice
# ---------------------------------------------------------------------------

_RUN = {"provider": "a", "model": "m1", "prompt_sha256": "s"}
_TWO = {"local:nv_a": [("novel", 1.0)], "local:nv_b": [("overlaps", 1.0)]}
_TWO_HUMANS = {"local:nv_a": 4, "local:nv_b": 2}


def test_second_run_reuses_the_checkpoint_and_makes_no_calls(tmp_path):
    cp = tmp_path / "cp.jsonl"
    first = _run(_TWO, _TWO_HUMANS, run=_RUN, checkpoint=cp)
    calls: list[str] = []
    second = _run(_TWO, _TWO_HUMANS, run=_RUN, checkpoint=cp, calls=calls)
    assert calls == []
    assert second["papers"] == first["papers"]
    assert second["n_assessed"] == 2


def test_failed_run_is_retried_on_resume(tmp_path):
    cp = tmp_path / "cp.jsonl"
    broken = {"local:nv_a": [("novel", 1.0)], "local:nv_b": [("BROKEN", 1.0)]}
    first = _run(broken, _TWO_HUMANS, run=_RUN, checkpoint=cp)
    assert [p["assessed"] for p in first["papers"]] == [True, False]
    assert set(load_checkpoint(cp, checkpoint_header(_RUN))) == {"local:nv_a"}

    calls: list[str] = []
    second = _run(_TWO, _TWO_HUMANS, run=_RUN, checkpoint=cp, calls=calls)
    assert set(calls) == {"local:nv_b"}
    assert [p["assessed"] for p in second["papers"]] == [True, True]


def test_paper_with_nothing_assessable_is_not_run_again(tmp_path):
    # The run completed and found no claims: that is a result, not an outage.
    cp = tmp_path / "cp.jsonl"
    script = {"local:nv_a": []}
    _run(script, {"local:nv_a": 4}, run=_RUN, checkpoint=cp)
    calls: list[str] = []
    second = _run(script, {"local:nv_a": 4}, run=_RUN, checkpoint=cp, calls=calls)
    assert calls == []
    assert second["papers"][0]["reason"] == "no claims were extracted"


def test_paper_without_text_is_not_checkpointed(tmp_path):
    # Adding the paper's text later must be picked up by the next run.
    cp = tmp_path / "cp.jsonl"
    case = _seed("local:nv_a", 4, text=False)
    run_cases([case], llm=_llm_for({"local:nv_a": [("novel", 1.0)]}), search=_fake_search,
              run=_RUN, checkpoint=cp)
    assert load_checkpoint(cp, checkpoint_header(_RUN)) == {}


def test_checkpoint_from_another_model_stops_before_any_call(tmp_path):
    cp = tmp_path / "cp.jsonl"
    _run(_TWO, _TWO_HUMANS, run=_RUN, checkpoint=cp)
    calls: list[str] = []
    with pytest.raises(BenchFormatError, match="model.*m1.*m2"):
        _run(_TWO, _TWO_HUMANS, run={**_RUN, "model": "m2"}, checkpoint=cp, calls=calls)
    assert calls == []


def test_checkpoint_needs_a_run_record(tmp_path):
    with pytest.raises(ValueError, match="run"):
        _run(_TWO, _TWO_HUMANS, checkpoint=tmp_path / "cp.jsonl")


def test_truncated_last_line_is_ignored(tmp_path):
    cp = tmp_path / "cp.jsonl"
    _run({"local:nv_a": [("novel", 1.0)]}, {"local:nv_a": 4}, run=_RUN, checkpoint=cp)
    with cp.open("a", encoding="utf-8") as fh:
        fh.write('{"paper_id": "local:nv_b", "hum')
    assert set(load_checkpoint(cp, checkpoint_header(_RUN))) == {"local:nv_a"}


def test_resume_after_a_truncated_line_leaves_a_readable_checkpoint(tmp_path):
    cp = tmp_path / "cp.jsonl"
    _run({"local:nv_a": [("novel", 1.0)]}, {"local:nv_a": 4}, run=_RUN, checkpoint=cp)
    with cp.open("a", encoding="utf-8") as fh:
        fh.write('{"paper_id": "local:nv_b", "hum')
    _run(_TWO, _TWO_HUMANS, run=_RUN, checkpoint=cp)
    assert set(load_checkpoint(cp, checkpoint_header(_RUN))) == {"local:nv_a", "local:nv_b"}


def test_damaged_line_in_the_middle_is_an_error_with_its_line_number(tmp_path):
    cp = tmp_path / "cp.jsonl"
    _run(_TWO, _TWO_HUMANS, run=_RUN, checkpoint=cp)
    lines = cp.read_text(encoding="utf-8").splitlines()
    lines[1] = lines[1][:20]
    cp.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises(BenchFormatError, match="line 2"):
        load_checkpoint(cp, checkpoint_header(_RUN))


def test_interrupted_run_keeps_finished_papers(tmp_path):
    cp = tmp_path / "cp.jsonl"
    scripted = _llm_for(_TWO)

    def llm(prompt: str) -> str:
        if "local:nv_b" in prompt:
            raise KeyboardInterrupt
        return scripted(prompt)

    cases = [_seed(pid, _TWO_HUMANS[pid]) for pid in _TWO]
    with pytest.raises(KeyboardInterrupt):
        run_cases(cases, llm=llm, search=_fake_search, run=_RUN, checkpoint=cp)
    assert set(load_checkpoint(cp, checkpoint_header(_RUN))) == {"local:nv_a"}


def test_corrected_label_is_used_without_a_rerun(tmp_path):
    cp = tmp_path / "cp.jsonl"
    script = {"local:nv_a": [("novel", 1.0)]}
    _run(script, {"local:nv_a": 4}, run=_RUN, checkpoint=cp)
    calls: list[str] = []
    second = _run(script, {"local:nv_a": 2}, run=_RUN, checkpoint=cp, calls=calls)
    assert second["papers"][0]["human_novelty"] == 2.0
    assert second["papers"][0]["model_score"] == 5.0
    assert calls == []


# ---------------------------------------------------------------------------
# What a person sees: denominators first, "n/a" where nothing was computed
# ---------------------------------------------------------------------------

_FIVE = {**_ORDERED, "local:nv_e": [("BROKEN", 1.0)]}
_FIVE_HUMANS = {**_ORDERED_HUMANS, "local:nv_e": 5}


def test_summary_leads_with_denominators():
    # nv_e fails outright, so it has no claims to count; nv_d has one claim
    # with a verdict and one without.
    script = {**_FIVE, "local:nv_d": [("novel", 1.0), ("maybe", 1.0)]}
    r = _run(script, _FIVE_HUMANS)
    lines = summary_lines(r)
    assert lines[:2] == ["papers: 4 assessed of 5 (1 not assessed)",
                         "claims: 4 assessed of 5"]
    assert lines[2].startswith("rank agreement (Spearman): 1.000   permutation p = 0.")
    assert lines[2].endswith("(10,000 permutations, seed 42)")
    assert len(lines) == 3


def test_summary_says_na_when_agreement_was_not_computed():
    r = _run(_TWO, _TWO_HUMANS)
    assert summary_lines(r)[2] == "rank agreement (Spearman): n/a (2 assessed, at least 3 needed)"


def test_summary_names_the_skipped_lines():
    skipped = [{"line": 3, "reason": "x"}, {"line": 7, "reason": "y"}]
    r = _run(_TWO, _TWO_HUMANS, skipped_rows=skipped)
    assert summary_lines(r)[3] == "rows skipped: 2 (lines 3, 7)"


def test_markdown_shows_not_assessed_papers_as_na():
    script = {"local:nv_a": [("novel", 1.0)], "local:nv_b": [("maybe", 1.0)]}
    md = render_markdown(_run(script, _TWO_HUMANS, run=_RUN))
    assert "| local:nv_a | 5.00 | 4.0 | yes |  |" in md
    assert "| local:nv_b | n/a | 2.0 | no | no claim received a verdict |" in md
    assert "papers: 1 assessed of 2 (1 not assessed)" in md
    assert "provider a, model m1" in md


def test_markdown_keeps_a_reason_inside_its_table_cell():
    r = _run(_TWO, _TWO_HUMANS)
    r["papers"][0]["reason"] = "agent run failed: bad | pipe\nand a newline"
    row = next(line for line in render_markdown(r).splitlines() if "local:nv_a" in line)
    assert row.endswith("| agent run failed: bad \\| pipe and a newline |")


def _cases_file(tmp_path, script, humans) -> Path:
    path = tmp_path / "cases.jsonl"
    path.write_text(
        "".join(json.dumps(_seed(pid, humans[pid])) + "\n" for pid in script),
        encoding="utf-8",
    )
    return path


def test_main_writes_json_and_markdown(tmp_path, capsys):
    cases_file = _cases_file(tmp_path, _FIVE, _FIVE_HUMANS)
    out = tmp_path / "out"
    rc = main([str(cases_file), "--out", str(out)], llm=_llm_for(_FIVE), search=_fake_search)
    assert rc == 0

    saved = json.loads((out / "novelty_openreview.json").read_text(encoding="utf-8"))
    assert (saved["n_cases"], saved["n_assessed"]) == (5, 4)
    assert saved["permutation_p"] is not None
    assert saved["run"]["prompt_sha256"] == novelty_prompt_sha256()
    assert saved["run"]["cases_file"] == str(cases_file)

    md = (out / "novelty_openreview.md").read_text(encoding="utf-8")
    assert "papers: 4 assessed of 5 (1 not assessed)" in md

    printed = capsys.readouterr().out
    assert printed.startswith("papers: 4 assessed of 5 (1 not assessed)")
    assert "local:nv_e" in printed and "not assessed: agent run failed" in printed


def test_main_json_flag_prints_only_json(tmp_path, capsys):
    cases_file = _cases_file(tmp_path, _TWO, _TWO_HUMANS)
    rc = main([str(cases_file), "--json", "--out", str(tmp_path / "out")],
              llm=_llm_for(_TWO), search=_fake_search)
    assert rc == 0
    printed = json.loads(capsys.readouterr().out)  # stdout must parse as a whole
    assert printed["n_cases"] == 2


def test_main_limit_and_skipped_rows_reach_the_result(tmp_path, capsys):
    cases_file = _cases_file(tmp_path, _FIVE, _FIVE_HUMANS)
    with cases_file.open("a", encoding="utf-8") as fh:
        fh.write("not json\n")
    main([str(cases_file), "--json", "--limit", "2"], llm=_llm_for(_FIVE), search=_fake_search)
    printed = json.loads(capsys.readouterr().out)
    assert printed["n_cases"] == 2
    assert printed["run"]["limit"] == 2
    assert [s["line"] for s in printed["skipped_rows"]] == [6]


def test_main_resumes_from_a_checkpoint(tmp_path, capsys):
    cases_file = _cases_file(tmp_path, _TWO, _TWO_HUMANS)
    cp = tmp_path / "cp.jsonl"
    main([str(cases_file), "--checkpoint", str(cp)], llm=_llm_for(_TWO), search=_fake_search)
    calls: list[str] = []
    rc = main([str(cases_file), "--checkpoint", str(cp)],
              llm=_llm_for(_TWO, calls), search=_fake_search)
    assert rc == 0 and calls == []


def test_main_refuses_a_mismatched_checkpoint(tmp_path, capsys):
    cases_file = _cases_file(tmp_path, _TWO, _TWO_HUMANS)
    cp = tmp_path / "cp.jsonl"
    main([str(cases_file), "--checkpoint", str(cp), "--model", "m1"],
         llm=_llm_for(_TWO), search=_fake_search)
    capsys.readouterr()
    calls: list[str] = []
    rc = main([str(cases_file), "--checkpoint", str(cp), "--model", "m2"],
              llm=_llm_for(_TWO, calls), search=_fake_search)
    assert rc == 2 and calls == []
    captured = capsys.readouterr()
    assert "written by a different run" in captured.err
    assert captured.out == ""


def test_main_reports_an_unreadable_cases_file(tmp_path, capsys):
    rc = main([str(tmp_path / "missing.jsonl")], llm=_llm_for({}), search=_fake_search)
    assert rc == 2
    assert "Cannot read" in capsys.readouterr().err


def test_json_output_stays_parseable_when_the_agents_print(tmp_path, capsys):
    # A paper that was added but never built makes the graph build print a
    # notice to stdout on every agent run. It must not land in the --json output.
    store.PaperMetadata(paper_id="local:nv_unbuilt", title="Unbuilt", authors=["A"]).save()
    store.save_text("local:nv_unbuilt", "Some text.")
    cases_file = _cases_file(tmp_path, _TWO, _TWO_HUMANS)
    rc = main([str(cases_file), "--json"], llm=_llm_for(_TWO), search=_fake_search)
    assert rc == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["n_cases"] == 2
    assert "without cached extraction" in captured.err


# ---------------------------------------------------------------------------
# A failed run names what actually failed
# ---------------------------------------------------------------------------


def test_failed_search_is_named_as_the_reason():
    def search(query: str):
        raise ConnectionError("S2 unreachable")

    case = _seed("local:nv_a", 4)
    r = run_cases([case], llm=_llm_for({"local:nv_a": [("novel", 1.0)]}), search=search)
    assert r["papers"][0]["reason"] == "agent run failed: S2 unreachable"
    assert r["papers"][0]["prior_art_count"] is None


def test_missing_extraction_is_named_as_the_reason():
    store.PaperMetadata(paper_id="local:nv_a", title="Test paper local:nv_a",
                        authors=["A"]).save()
    store.save_text("local:nv_a", "Fulltext. We propose X here.")
    r = run_cases([{"paper_id": "local:nv_a", "human_novelty": 4.0}],
                  llm=_llm_for({"local:nv_a": [("novel", 1.0)]}), search=_fake_search)
    reason = r["papers"][0]["reason"]
    assert reason.startswith("agent run failed: ")
    assert "extraction" in reason
    assert "dependency failed" not in reason


# ---------------------------------------------------------------------------
# The harness fails closed by itself, whatever it is handed
# ---------------------------------------------------------------------------


def test_score_ignores_a_confidence_that_is_not_a_finite_number():
    claims = [{"verdict": "novel", "confidence": float("nan")},
              {"verdict": "overlaps", "confidence": 1.0}]
    assert score_paper(claims) == 2.0
    assert score_paper([{"verdict": "novel", "confidence": None},
                        {"verdict": "overlaps", "confidence": "high"}]) == 3.5


def test_record_survives_claims_with_no_usable_verdict_or_confidence():
    from research_companion.agents.base import AgentResult

    novelty = AgentResult(agent="novelty", ok=True, data={"claims": [
        {"verdict": None, "confidence": None},
        {"verdict": ["novel"], "confidence": "high"},
        "not a claim",
    ]})
    rec = paper_record({"paper_id": "local:nv_a", "human_novelty": 4}, {"novelty": novelty})
    assert rec["assessed"] is False and rec["model_score"] is None
    assert rec["verdict_counts"] == {"unassessed": 3}
    assert rec["reason"] == "no claim received a verdict"
    json.dumps(rec)  # must be writable to the checkpoint


def test_reused_record_is_rescored_from_its_claims(tmp_path, monkeypatch):
    # The checkpoint keeps each claim's verdict so that a change to the score
    # map is applied to old and new papers alike, not mixed within one result.
    cp = tmp_path / "cp.jsonl"
    script = {"local:nv_a": [("novel", 1.0)]}
    first = _run(script, {"local:nv_a": 4}, run=_RUN, checkpoint=cp)
    assert first["papers"][0]["model_score"] == 5.0

    monkeypatch.setitem(VERDICT_SCORES, "novel", 4.0)
    calls: list[str] = []
    second = _run(script, {"local:nv_a": 4}, run=_RUN, checkpoint=cp, calls=calls)
    assert calls == []
    assert second["papers"][0]["model_score"] == 4.0


def test_reused_record_cannot_carry_a_score_its_claims_do_not_support(tmp_path):
    cp = tmp_path / "cp.jsonl"
    cp.write_text(
        json.dumps({"header": checkpoint_header(_RUN)}) + "\n"
        + json.dumps({"paper_id": "local:nv_a", "assessed": True, "model_score": 5.0,
                      "claims": [{"verdict": "unassessed", "confidence": 1.0}]}) + "\n",
        encoding="utf-8",
    )
    r = _run({"local:nv_a": [("novel", 1.0)]}, {"local:nv_a": 4}, run=_RUN, checkpoint=cp)
    rec = r["papers"][0]
    assert rec["assessed"] is False and rec["model_score"] is None
    assert rec["reason"] == "no claim received a verdict"


def test_checkpoint_record_without_claims_is_refused(tmp_path):
    cp = tmp_path / "cp.jsonl"
    cp.write_text(
        json.dumps({"header": checkpoint_header(_RUN)}) + "\n"
        + json.dumps({"paper_id": "local:nv_a"}) + "\n",
        encoding="utf-8",
    )
    with pytest.raises(BenchFormatError, match="line 2"):
        load_checkpoint(cp, checkpoint_header(_RUN))


def test_complete_last_line_without_a_newline_is_kept(tmp_path):
    cp = tmp_path / "cp.jsonl"
    _run({"local:nv_a": [("novel", 1.0)]}, {"local:nv_a": 4}, run=_RUN, checkpoint=cp)
    cp.write_bytes(cp.read_bytes().rstrip(b"\n"))
    _run(_TWO, _TWO_HUMANS, run=_RUN, checkpoint=cp)
    assert set(load_checkpoint(cp, checkpoint_header(_RUN))) == {"local:nv_a", "local:nv_b"}


# ---------------------------------------------------------------------------
# Arguments are checked before anything is spent
# ---------------------------------------------------------------------------


def test_main_rejects_an_out_that_is_a_file_before_running(tmp_path, capsys):
    cases_file = _cases_file(tmp_path, _TWO, _TWO_HUMANS)
    not_a_dir = tmp_path / "out"
    not_a_dir.write_text("in the way", encoding="utf-8")
    calls: list[str] = []
    rc = main([str(cases_file), "--out", str(not_a_dir)],
              llm=_llm_for(_TWO, calls), search=_fake_search)
    assert rc == 2 and calls == []
    assert "error: " in capsys.readouterr().err


def test_main_rejects_a_checkpoint_that_is_a_directory_before_running(tmp_path, capsys):
    cases_file = _cases_file(tmp_path, _TWO, _TWO_HUMANS)
    calls: list[str] = []
    rc = main([str(cases_file), "--checkpoint", str(tmp_path)],
              llm=_llm_for(_TWO, calls), search=_fake_search)
    assert rc == 2 and calls == []
    assert "error: " in capsys.readouterr().err


@pytest.mark.parametrize("limit", ["0", "-1"])
def test_main_rejects_a_limit_below_one(tmp_path, capsys, limit):
    # cases[:-1] would silently drop the last case and report a smaller run.
    cases_file = _cases_file(tmp_path, _TWO, _TWO_HUMANS)
    calls: list[str] = []
    with pytest.raises(SystemExit) as exc:
        main([str(cases_file), f"--limit={limit}"], llm=_llm_for(_TWO, calls),
             search=_fake_search)
    assert exc.value.code == 2 and calls == []


def test_run_cases_rejects_a_limit_below_one():
    with pytest.raises(ValueError, match="limit"):
        run_cases([], limit=-1)


def test_result_is_still_printed_when_it_cannot_be_saved(tmp_path, capsys, monkeypatch):
    # The run is paid for by the time the files are written. A failed write
    # must not take the result with it.
    real_write = store.atomic_write_text

    def refuse_the_result(path, text):
        # Only the harness's own files: the store writes through this too.
        if Path(path).name.startswith("novelty_openreview."):
            raise OSError("disk full")
        real_write(path, text)

    monkeypatch.setattr(store, "atomic_write_text", refuse_the_result)
    cases_file = _cases_file(tmp_path, _TWO, _TWO_HUMANS)
    rc = main([str(cases_file), "--out", str(tmp_path / "out")],
              llm=_llm_for(_TWO), search=_fake_search)
    captured = capsys.readouterr()
    assert rc == 2
    assert "disk full" in captured.err
    assert captured.out.startswith("papers: 2 assessed of 2 (0 not assessed)")
