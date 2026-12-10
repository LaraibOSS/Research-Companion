"""Running chosen agents: plan, refuse clearly, execute, and keep earlier results."""
from __future__ import annotations

import json
import time

import pytest

from research_companion import store
from research_companion.agents.runner import (
    lane_summary,
    merge_report,
    plan_run,
    runnable_here,
)
from research_companion.prompts import extraction_prompt_sha256


def test_dependencies_are_added_and_reported():
    plan = plan_run(["novelty"])
    assert plan.ok
    assert plan.agents.index("ingest") < plan.agents.index("priorart") < plan.agents.index("novelty")
    assert set(plan.added) == {"ingest", "priorart"}
    assert plan.uses_model and plan.uses_network


def test_a_free_selection_uses_no_model():
    plan = plan_run(["statsoundness", "overlap"])
    assert plan.ok and not plan.uses_model and not plan.uses_network
    assert plan.agents == ["ingest", "statsoundness", "overlap"]


def test_every_problem_is_reported_at_once():
    plan = plan_run(["nonsense", "compliance", "problem", "rebuttal"])
    text = " ".join(plan.problems)
    assert not plan.ok
    assert "'nonsense'" in text
    assert "Venue rules checker needs a venue" in text
    assert "needs a problem statement" in text
    # The rebuttal drafter used to be refused here as command-line only. It
    # can now be given reviewer comments, so it is refused for lacking them.
    assert "Rebuttal drafter needs reviewer comments." in plan.problems


def test_a_need_nothing_here_can_supply_is_still_refused_plainly(monkeypatch):
    """No agent is command-line only today. The refusal must still work for
    the next agent whose need the Lab cannot supply."""
    from research_companion.agents import runner

    monkeypatch.delitem(runner.SUPPLIABLE, "reviewer comments")
    plan = plan_run(["rebuttal"])
    assert not plan.ok
    assert "only be given from the command line" in " ".join(plan.problems)
    assert not runnable_here("rebuttal")


def test_supplied_inputs_satisfy_needs():
    plan = plan_run(["compliance", "problem"],
                    inputs={"venue": "neurips", "problem_statement": "We study X."})
    assert plan.ok


def test_an_empty_selection_is_refused():
    assert not plan_run([]).ok


def test_every_agent_is_runnable_here():
    assert runnable_here("statsoundness") and runnable_here("problem")
    assert runnable_here("rebuttal")
    assert not runnable_here("no-such-agent")


def test_merging_keeps_earlier_lanes_and_recomputes_readiness():
    previous = {"paper_id": "p", "title": "T",
                "lanes": {"citation": {"ok": True, "error": "",
                                       "data": {"counts": {"verified": 9, "suspect": 0,
                                                           "unverified": 0}}}},
                "readiness": {"verdict": "stale"}}
    fresh = {"paper_id": "p", "title": "T",
             "lanes": {"statsoundness": {"ok": True, "error": "",
                                         "data": {"summary": {"n_tests": 0, "n_means": 0}}}}}
    merged = merge_report(previous, fresh)
    assert set(merged["lanes"]) == {"citation", "statsoundness"}
    assert merged["readiness"]["verdict"] == "ready"
    assert "statsoundness" in merged["readiness"]["coverage"]["nothing_checked"]


def test_lane_summary_states():
    assert lane_summary("x", None)["state"] == "not_run"
    assert lane_summary("x", {"ok": False, "error": "boom"}) == {
        "agent": "x", "state": "failed", "error": "boom", "headline": None}
    assert lane_summary("x", {"ok": True})["state"] == "done"


# --- through the Lab API -------------------------------------------------------

def _seed(paper_id="local:agentrun01"):
    store.PaperMetadata(paper_id=paper_id, title="A paper", authors=["A"]).save()
    store.save_text(paper_id, "Introduction. We report t(20) = 2.10, p = .049 in a test.")
    store.save_extraction(
        paper_id,
        {"concepts": [{"name": "RAG", "definition": "d"}], "methods": [], "datasets": [],
         "claims": [], "results": [], "related_work": []},
        prompt_sha=extraction_prompt_sha256())
    return paper_id


def _client(llm=None):
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from research_companion.agents.bus import Bus
    from research_companion.lab_api import create_lab_app

    app = create_lab_app(Bus(), llm=llm) if llm else create_lab_app(Bus())
    app.state.agent_context_overrides = {"_lookup": lambda ref: None,
                                         "_search": lambda q: []}
    return app, TestClient(app)


def _wait_job(client, job_id, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        job = client.get(f"/api/jobs/{job_id}").json()
        if job["status"] != "running":
            return job
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_run_free_agents_and_keep_the_result(isolated_papergraph_dir):
    pid = _seed()
    _app, c = _client()
    with c:
        r = c.post("/api/agents/run", json={"paper_id": pid, "agents": ["statsoundness"]})
        assert r.status_code == 202, r.text
        assert r.json()["agents"] == ["ingest", "statsoundness"]
        assert r.json()["uses_model"] is False
        assert _wait_job(c, r.json()["job_id"])["status"] == "done"

        report = store.load_review_report(pid)
        assert report["lanes"]["statsoundness"]["ok"] is True
        listing = c.get("/api/agents", params={"paper_id": pid}).json()
        last = {a["name"]: a["last"]["state"] for a in listing["agents"]}
        assert last["statsoundness"] == "done" and last["citation"] == "not_run"


def test_the_results_checker_runs_from_the_lab_with_a_folder(isolated_papergraph_dir,
                                                               tmp_path):
    """The folder a person types on the Agents page reaches the agent, the
    run is free, and the list colours a partly-found result neutral."""
    pid = "local:agentrun-results"
    store.PaperMetadata(paper_id=pid, title="A paper", authors=["A"]).save()
    store.save_text(pid, "We reach 92.3% accuracy; the baseline reaches 88.4%.")
    store.save_extraction(
        pid, {"concepts": [], "methods": [], "datasets": [], "claims": [],
              "results": [], "related_work": []},
        prompt_sha=extraction_prompt_sha256())
    runs = tmp_path / "runs"
    runs.mkdir()
    (runs / "eval.log").write_text("accuracy=92.31\n", encoding="utf-8")

    _app, c = _client()
    with c:
        refused = c.post("/api/agents/run", json={"paper_id": pid, "agents": ["results"]})
        assert refused.status_code == 400
        assert "Results checker needs a results folder." in str(refused.json())

        r = c.post("/api/agents/run", json={"paper_id": pid, "agents": ["results"],
                                            "results_folder": str(runs)})
        assert r.status_code == 202, r.text
        assert r.json()["agents"] == ["ingest", "results"]
        assert r.json()["uses_model"] is False
        assert _wait_job(c, r.json()["job_id"])["status"] == "done"

        lane = store.load_review_report(pid)["lanes"]["results"]
        assert lane["ok"] is True
        assert lane["data"]["counts"] == {"reported": 2, "found": 1, "not_found": 1}
        listing = c.get("/api/agents", params={"paper_id": pid}).json()
        last = {a["name"]: a["last"] for a in listing["agents"]}["results"]
        assert last["state"] == "done" and last["tone"] == "info"
        assert last["headline"].startswith("1 of 2 reported numbers appear")


def test_a_second_run_does_not_erase_the_first(isolated_papergraph_dir):
    pid = _seed()
    _app, c = _client()
    with c:
        for agents in (["statsoundness"], ["overlap"]):
            r = c.post("/api/agents/run", json={"paper_id": pid, "agents": agents})
            _wait_job(c, r.json()["job_id"])
    assert {"statsoundness", "overlap", "ingest"} <= set(store.load_review_report(pid)["lanes"])


def test_refusals_come_back_as_a_list(isolated_papergraph_dir, monkeypatch):
    monkeypatch.setattr("research_companion.lab_api._llm_provider_configured", lambda: False)
    _app, c = _client()
    with c:
        r = c.post("/api/agents/run", json={"paper_id": "local:nope",
                                            "agents": ["novelty", "compliance"]})
    assert r.status_code == 400
    problems = r.json()["detail"]["problems"]
    assert any("not in this research" in p for p in problems)
    assert any("no model is set up" in p for p in problems)
    assert any("needs a venue" in p for p in problems)


def test_a_model_agent_runs_with_the_configured_model(isolated_papergraph_dir):
    pid = _seed()
    calls = []

    def fake_llm(prompt):
        calls.append(prompt)
        return json.dumps({"themes": []})

    _app, c = _client(llm=fake_llm)
    with c:
        r = c.post("/api/agents/run", json={"paper_id": pid, "agents": ["taxonomy"]})
        assert r.status_code == 202, r.text
        assert r.json()["uses_model"] is True
        _wait_job(c, r.json()["job_id"])
    assert "taxonomy" in store.load_review_report(pid)["lanes"]


def test_listing_reports_runnability_and_model_state(isolated_papergraph_dir):
    _app, c = _client()
    body = c.get("/api/agents").json()
    by_name = {a["name"]: a for a in body["agents"]}
    assert by_name["rebuttal"]["runnable_here"] is True
    assert by_name["statsoundness"]["runnable_here"] is True
    assert "last" not in by_name["statsoundness"]
    assert isinstance(body["model_configured"], bool)


# --- from the command line -----------------------------------------------------

def test_run_agents_command_runs_free_agents_and_saves(isolated_papergraph_dir, capsys,
                                                       monkeypatch):
    from research_companion import cli

    pid = _seed()
    monkeypatch.setattr(cli, "RUN_AGENTS_OVERRIDES",
                        {"_lookup": lambda ref: None, "_search": lambda q: []})
    assert cli.main(["run-agents", pid, "statsoundness"]) == 0
    out = capsys.readouterr().out
    assert "Also running, because the chosen agents need them: Reader" in out
    assert "ok Statistics checker" in out
    assert "paid" not in out
    assert store.load_review_report(pid)["lanes"]["statsoundness"]["ok"] is True


def test_run_agents_command_refuses_with_reasons(isolated_papergraph_dir, capsys, monkeypatch):
    from research_companion import cli

    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    assert cli.main(["run-agents", "local:missing", "novelty", "compliance"]) == 1
    err = capsys.readouterr().err
    assert "not in this research" in err
    assert "no model key is set" in err
    assert "needs a venue" in err


def test_the_two_formerly_unreachable_agents_can_now_run(isolated_papergraph_dir, capsys,
                                                         monkeypatch):
    from research_companion import cli

    pid = _seed()
    monkeypatch.setattr(cli, "RUN_AGENTS_OVERRIDES", {
        "_lookup": lambda ref: None, "_search": lambda q: [],
        "_llm": lambda prompt: json.dumps({"refined_statement": "R", "gaps": [],
                                           "suggestions": []}),
    })
    # The new-work watcher searches recent work; keep it offline.
    monkeypatch.setattr("research_companion.discover.search_topic_with_fallback",
                        lambda q, **kw: [])
    rc = cli.main(["run-agents", pid, "tracker", "problem",
                   "--problem-statement", "Retrieval adds latency.", "--json"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["lanes"]["tracker"]["ok"] is True
    assert "problem" in payload["lanes"]
    assert rc in (0, 1)


# --- what a finished agent says ------------------------------------------------

def test_headlines_state_what_was_found_and_the_denominator():
    from research_companion.agents.headlines import headline

    assert headline("citation", {"counts": {"verified": 9, "suspect": 1, "unverified": 2}}) == (
        "9 found, 1 with mismatched details, 2 not found, of 12 references.")
    assert headline("citation", {"counts": {}}) == "No references were found to check."
    assert headline("statsoundness", {"summary": {"text": "no parseable statistics found"}}) == (
        "No parseable statistics found.")
    assert headline("compliance", {"checks": [{"status": "skipped"}]}) == (
        "No venue rule could be applied.")
    assert headline("compliance", {"checks": [{"status": "ok"}, {"status": "finding"}]}) == (
        "1 problem in 2 rules checked.")
    assert headline("novelty", {"counts": {"novel": 1, "unassessed": 2}}) == (
        "1 novel, 2 unassessed.")
    assert headline("venuefit", {"skipped": True, "reason": "unknown venue: x"}) == (
        "Not assessed: unknown venue: x.")


def test_an_unknown_or_malformed_result_gets_no_headline():
    from research_companion.agents.headlines import headline

    assert headline("problem", {"anything": 1}) is None
    assert headline("citation", None) is None
    assert headline("citation", {"counts": "not a dict"}) is None


def test_lane_summary_carries_the_headline():
    lane = {"ok": True, "data": {"count": 3}}
    assert lane_summary("priorart", lane)["headline"] == "Found 3 related papers."


# --- the full result of one check, through the Lab API ----------------------------

def test_the_result_endpoint_returns_every_finding_of_a_finished_check(isolated_papergraph_dir):
    pid = _seed()
    _app, c = _client()
    with c:
        r = c.post("/api/agents/run", json={"paper_id": pid, "agents": ["statsoundness"]})
        assert _wait_job(c, r.json()["job_id"])["status"] == "done"
        body = c.get("/api/agents/result", params={"paper_id": pid, "agent": "statsoundness"})
        assert body.status_code == 200, body.text
        detail = body.json()
        assert detail["state"] == "done" and detail["agent"] == "statsoundness"
        assert detail["title"] == "Statistics checker"
        assert detail["total"] == {"label": "reported tests and means", "n": 1}
        assert [i["title"] for g in detail["groups"] for i in g["items"]] == [
            "t(20) = 2.10, p = .049"]


def test_the_result_endpoint_says_when_a_check_has_not_run(isolated_papergraph_dir):
    pid = _seed()
    _app, c = _client()
    with c:
        detail = c.get("/api/agents/result", params={"paper_id": pid, "agent": "citation"}).json()
        assert detail["state"] == "not_run" and detail["groups"] == []


def test_the_result_endpoint_refuses_an_agent_with_no_results_view(isolated_papergraph_dir):
    pid = _seed()
    _app, c = _client()
    with c:
        assert c.get("/api/agents/result",
                     params={"paper_id": pid, "agent": "novelty"}).status_code == 404
        assert c.get("/api/agents/result",
                     params={"paper_id": "local:nope", "agent": "citation"}).status_code == 404


# --- the rebuttal drafter from the Lab -----------------------------------------

REVIEWS = """Reviewer 1
The paper does not compare against any baseline, which makes the results hard to judge.

Reviewer 2
The second experiment is described too briefly to be reproduced by other groups.
"""


def _rebuttal_llm(prompt):
    if '"kind"' in prompt:
        return json.dumps({"kind": "clarification"})
    if "baseline" in prompt:
        # quotes words that are in the seeded paper
        return json.dumps({"reply": 'We do: "We report t(20) = 2.10, p = .049 in a test".',
                           "planned_revision": "State the comparison earlier."})
    return json.dumps({"reply": 'As the paper says, "this sentence is nowhere in the paper".',
                       "planned_revision": ""})


def test_reviewer_comments_reach_the_rebuttal_drafter():
    from research_companion.agents.runner import context_data

    inputs = {"reviews_text": REVIEWS}
    plan = plan_run(["rebuttal"], inputs=inputs)
    assert plan.ok and plan.uses_model
    assert plan.agents == ["ingest", "rebuttal"]
    assert context_data(plan, inputs=inputs)["_reviews_text"] == REVIEWS
    assert "_reviews_text" not in context_data(plan, inputs={"reviews_text": "  "})


def test_the_rebuttal_drafter_runs_from_the_lab_and_flags_bad_quotes(isolated_papergraph_dir):
    pid = _seed()
    _app, c = _client(llm=_rebuttal_llm)
    with c:
        refused = c.post("/api/agents/run", json={"paper_id": pid, "agents": ["rebuttal"]})
        assert refused.status_code == 400
        assert "Rebuttal drafter needs reviewer comments." in str(refused.json())

        r = c.post("/api/agents/run", json={"paper_id": pid, "agents": ["rebuttal"],
                                            "reviews_text": REVIEWS})
        assert r.status_code == 202, r.text
        assert r.json()["uses_model"] is True
        assert _wait_job(c, r.json()["job_id"])["status"] == "done"

        listing = c.get("/api/agents", params={"paper_id": pid}).json()
        last = {a["name"]: a["last"] for a in listing["agents"]}["rebuttal"]
        assert last["state"] == "done"
        # one reply quotes words that are not in the paper: never green
        assert last["tone"] == "warn"
        assert last["headline"].startswith("Drafted 2 replies. 1 of 2 quote words")

        detail = c.get("/api/agents/result",
                       params={"paper_id": pid, "agent": "rebuttal"}).json()
        assert detail["total"] == {"label": "drafted replies", "n": 2}
        groups = {g["key"]: g for g in detail["groups"]}
        assert set(groups) == {"unverified", "verified"}
        bad = groups["unverified"]["items"][0]
        assert any("not found in the paper" in line for line in bad["lines"])
        assert any(line.startswith("Concern: ") for line in bad["lines"])
        assert detail["notes"][0].startswith("These are drafts written by a model.")


def test_a_reply_with_no_quotes_is_not_shown_as_verified():
    from research_companion.agents.findings import lane_detail, result_tone

    lane = {"ok": True, "data": {
        "drafts": [{"concern_id": "R1-1", "reply": "We agree and will revise.",
                    "evidence_status": "no_quotes", "unverified_spans": []}],
        "concerns": [{"concern_id": "R1-1", "reviewer": "R1", "text": "Too short."}],
        "changelog": []}}
    detail = lane_detail("rebuttal", lane)
    assert [g["key"] for g in detail["groups"]] == ["no_quotes"]
    assert detail["groups"][0]["tone"] == "muted"
    assert result_tone("rebuttal", lane) == "info"
    assert any("not a pass" in n for n in detail["notes"])


# -- a corrected split of the reviewer comments ---------------------------------------------

_EDITED = [{"reviewer": "R1", "text": "The baselines are weak and no tuned model is compared."},
           {"reviewer": "R1", "text": "   "},
           {"reviewer": "R2", "text": "Figure 3 has no error bars."},
           {"reviewer": "R1", "text": "The related work misses recent recurrent models."}]


def test_edited_concerns_get_ids_assigned_here_and_blanks_dropped():
    from research_companion.rebuttal.models import concerns_from_edited

    got = concerns_from_edited(_EDITED)
    assert [(c.concern_id, c.reviewer) for c in got] == [
        ("R1.1", "R1"), ("R2.1", "R2"), ("R1.2", "R1")]
    assert got[0].text == "The baselines are weak and no tuned model is compared."


def test_edited_concerns_are_refused_when_too_long_or_too_many():
    from research_companion.rebuttal import models

    with pytest.raises(ValueError, match="longer than 5,000 characters"):
        models.concerns_from_edited([{"reviewer": "R1", "text": "x" * 5001}])
    many = [{"reviewer": "R1", "text": f"Concern number {i} is long enough."}
            for i in range(models.MAX_CONCERNS + 1)]
    with pytest.raises(ValueError, match="at most 200"):
        models.concerns_from_edited(many)
    with pytest.raises(ValueError):
        models.concerns_from_edited("not a list")


def test_a_corrected_split_stands_in_for_the_pasted_comments():
    from research_companion.agents.runner import context_data

    plan = plan_run(["rebuttal"], inputs={"concerns": _EDITED})
    assert plan.problems == []
    data = context_data(plan, inputs={"concerns": _EDITED})
    assert [c.concern_id for c in data["_concerns"]] == ["R1.1", "R2.1", "R1.2"]


def test_a_split_with_every_concern_removed_is_refused_before_anything_is_spent():
    plan = plan_run(["rebuttal"], inputs={"reviews_text": "R1: something long enough here.",
                                          "concerns": [{"reviewer": "R1", "text": " "}]})
    assert plan.problems == ["Rebuttal drafter needs at least one concern to reply to."]


def test_split_reviews_endpoint_is_free_and_returns_the_real_split(isolated_papergraph_dir):
    from fastapi.testclient import TestClient

    from research_companion.agents.bus import Bus
    from research_companion.lab_api import create_lab_app
    from research_companion.rebuttal.segment import segment_reviews

    text = ("Reviewer 1\n1. The baselines are weak and no tuned model is compared.\n"
            "2. Figure 3 has no error bars at all.\n\nReviewer 2\n"
            "- The related work misses recent recurrent models.\n")
    app = create_lab_app(Bus())

    def boom(*a, **kw):
        raise AssertionError("the split must not call a model")

    app.state.llm = boom
    with TestClient(app) as c:
        got = c.post("/api/agents/split-reviews", json={"reviews_text": text}).json()
        empty = c.post("/api/agents/split-reviews", json={"reviews_text": "  "}).json()
    real = segment_reviews(text)
    assert got["n"] == len(real) == 3
    assert got["concerns"] == [{"reviewer": c.reviewer, "text": c.text} for c in real]
    assert empty == {"concerns": [], "n": 0}


def test_run_endpoint_uses_the_corrected_split_and_does_not_split_again(
        isolated_papergraph_dir, monkeypatch):
    def no_split(text):
        raise AssertionError("a corrected split must not be split again")

    monkeypatch.setattr("research_companion.rebuttal.segment.segment_reviews", no_split)
    pid = _seed()
    _app, c = _client(llm=_rebuttal_llm)
    with c:
        r = c.post("/api/agents/run", json={"paper_id": pid, "agents": ["rebuttal"],
                                            "concerns": _EDITED})
        assert r.status_code == 202, r.text
        assert _wait_job(c, r.json()["job_id"])["status"] == "done"
        detail = c.get("/api/agents/result",
                       params={"paper_id": pid, "agent": "rebuttal"}).json()
        assert detail["state"] == "done", detail
        # three concerns were sent (the blank one dropped), so three replies
        assert detail["total"] == {"label": "drafted replies", "n": 3}

        none = c.post("/api/agents/run", json={
            "paper_id": pid, "agents": ["rebuttal"],
            "concerns": [{"reviewer": "R1", "text": ""}]})
        assert none.status_code == 400
        assert "needs at least one concern to reply to" in str(none.json())
