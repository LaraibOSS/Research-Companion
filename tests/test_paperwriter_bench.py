"""Writing a library paper again without its text, and counting the result.

The "real paper" here is produced by the paper writer's own hand-off text
and read back by the real reference parser, not written by hand.
"""
from __future__ import annotations

import json

import pytest

from research_companion import cli, store
from research_companion.paperwriter import bench, handoff, outline, project, write
from research_companion.paperwriter import cli as paper_cli

PAPERS = (("arxiv:1", "Looped Transformers Reuse One Block"), ("arxiv:2", "Adaptive Computation Time"),
          ("arxiv:3", "Soil Chemistry of Wet Fields"), ("arxiv:4", "Universal Transformers"))
SENTENCE = "Depth matters a great deal for accuracy."
REAL = "arxiv:9"


@pytest.fixture
def lab(isolated_papergraph_dir):
    for pid, title in PAPERS:
        store.PaperMetadata(paper_id=pid, title=title, authors=["Ada Lovelace"], year=2020,
                            added_at="2024-01-01T00:00:00Z").save()
        store.save_text(pid, f"{title}. {SENTENCE}")
    return isolated_papergraph_dir


def _real_paper(cite: list[int], *, abstract: str = "Depth and accuracy in looped models.",
                paper_id: str = REAL, title: str = "Depth Matters For Accuracy In Loops") -> None:
    """A library paper whose reference list names the numbered PAPERS."""
    p = project.new_project(title, "An idea.")
    p["outline"] = outline.standard_outline()
    sid = next(s["id"] for s in p["outline"] if s["kind"] == "introduction")
    sources = [{"n": i, "paper_id": PAPERS[k][0], "title": PAPERS[k][1], "section": "Full Text",
                "text": SENTENCE, "shortened": False} for i, k in enumerate(cite, start=1)]
    body = "Depth matters " + "".join(f"[S{i}]" for i in range(1, len(cite) + 1)) + "."
    quotes = [{"source": "S1", "quote": SENTENCE}]
    cleaned, check = write.check_text(p, body, sources, quotes)
    p["sections"][sid] = {"text": cleaned, "sources": sources, "quotes": quotes, "check": check}
    text, _ = handoff.draft_text(p)
    store.PaperMetadata(paper_id=paper_id, title=title, authors=["R. Real"], year=2024,
                        abstract=abstract, added_at="2024-01-01T00:00:00Z").save()
    store.save_text(paper_id, text)


class Model:
    """Cites the first passage it is shown, with a quote that is in it."""

    def __init__(self, answer: str | None = None):
        self.prompts: list[str] = []
        self.answer = answer

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        if self.answer is not None:
            return self.answer
        return json.dumps({"text": "Depth matters [S1].", "quotes": [{"source": "S1", "quote": SENTENCE}]})


def test_a_paper_that_cannot_be_compared_is_not_usable_and_says_why(lab):
    assert bench.case_for("arxiv:404") == {
        "paper_id": "arxiv:404", "usable": False, "reason": "There is no paper arxiv:404 in your library."}
    # arxiv:1 has no abstract.
    assert "no abstract" in bench.case_for("arxiv:1")["reason"]
    store.PaperMetadata(paper_id="arxiv:7", title="Abstract But No List", authors=[], year=2020,
                        abstract="Words.", added_at="2024-01-01T00:00:00Z").save()
    store.save_text("arxiv:7", "Abstract But No List. Nothing is cited here.")
    assert "No reference list could be read" in bench.case_for("arxiv:7")["reason"]
    _real_paper([0, 1, 3])
    case = bench.case_for(REAL)
    assert case["usable"] is True
    assert (case["their_references"], case["their_references_in_library"]) == (3, 3)


def test_a_paper_none_of_whose_references_are_in_the_library_is_not_usable(lab):
    _real_paper([0, 1])
    for pid, _title in PAPERS[:2]:
        store.remove_paper(pid)
    case = bench.case_for(REAL)
    assert case["usable"] is False and case["their_references"] == 2
    assert "None of its 2 references are in your library" in case["reason"]


def test_the_paper_being_written_again_is_never_shown_to_the_writer(lab):
    _real_paper([0, 1, 3])
    model = Model()
    got = bench.run_case(REAL, model)
    assert got["usable"] is True and got["own_passages_shown"] == 0
    assert len(model.prompts) == 2 and got["model_calls"] == 2
    p = project.load_project(got["project_id"])
    assert p["withheld"] == [REAL] and p["benchmark"] == {"paper_id": REAL}
    shown = {s["paper_id"] for section in p["sections"].values() for s in section["sources"]}
    assert shown and REAL not in shown
    # Without the rule the paper's own text would have been offered: it is the closest match.
    assert REAL in {s["paper_id"] for s in write.retrieve_sources("Depth Matters For Accuracy In Loops")}
    # The idea is the abstract, and only the asked sections are ticked.
    assert p["idea"] == "Depth and accuracy in looped models."
    assert [i["kind"] for i in p["outline"] if i["include"]] == ["introduction", "related_work"]


def test_the_counts_of_a_case_come_with_their_totals(lab):
    _real_paper([0, 1, 3])
    got = bench.run_case(REAL, Model())
    assert got["sections"] == {"written": 2, "included": 2} and got["sections_failed"] == []
    assert got["citations"]["total"] == 2 and got["citations"]["verified"] == 2
    assert got["references_cited"] == 1
    assert got["cited_of_theirs"] + got["cited_not_in_theirs"] == 1
    total = bench.summary([got, bench.case_for("arxiv:1")])
    assert (total["cases"], total["ran"], total["not_run"], total["model_calls"]) == (2, 1, 1, 2)
    assert total["their_references"] == 3 and total["their_references_citable"] == 3
    assert total["searches_not_run"] == 0 and got["search"] == {"asked": False, "in_use": 0}
    assert total["citations"] == {"total": 2, "verified": 2, "verified_share": 1.0}
    assert "its own text was withheld" in total["note"]


def test_nothing_ran_has_no_share(lab):
    total = bench.summary([bench.case_for("arxiv:1")])
    assert total["ran"] == 0 and total["cited_share_of_all"] is None
    assert total["citations"]["verified_share"] is None


def test_a_section_whose_answer_cannot_be_read_is_counted_as_not_written(lab):
    _real_paper([0, 1, 3])
    got = bench.run_case(REAL, Model(answer="not json"))
    assert got["sections"] == {"written": 0, "included": 2}
    assert [f["section"] for f in got["sections_failed"]] == ["Introduction", "Related Work"]
    assert got["citations"]["verified_share"] is None


def test_the_command_line_prints_the_plan_and_spends_nothing_without_yes(lab, capsys, monkeypatch):
    _real_paper([0, 1, 3])
    model = Model()
    before = len(project.list_projects())       # the fixture's own project
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", model)
    assert cli.main(["paper", "bench"]) == 0
    out = capsys.readouterr().out
    assert "arxiv:9  Depth Matters For Accuracy In Loops: 3 of its 3 references are in your library" in out
    assert "arxiv:1  Looped Transformers Reuse One Block: cannot be used." in out
    assert "1 of 5 papers can be used. Writing introduction, related_work for each is 2 model calls." in out
    assert "Nothing was written and no model was called." in out
    assert model.prompts == [] and len(project.list_projects()) == before
    # --yes with no paper named would spend on every paper in the library.
    assert cli.main(["paper", "bench", "--yes"]) == 1
    assert "name the papers to write again" in capsys.readouterr().err
    assert model.prompts == [] and len(project.list_projects()) == before


def test_the_command_line_writes_the_named_papers_and_prints_the_totals(lab, capsys, monkeypatch):
    _real_paper([0, 1, 3])
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", Model())
    assert cli.main(["paper", "bench", REAL, "arxiv:1", "--sections", "introduction", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "1 of 1 sections written" in out and "1 model calls." in out
    assert "Citations: 1 of 1 verified (100%)." in out
    assert "Looped Transformers Reuse One Block: not run. It has no abstract" in out
    assert "Total: 1 of 2 papers written, 1 model calls." in out
    assert "its own text was withheld" in out
    assert cli.main(["paper", "bench", REAL, "--sections", "poetry", "--yes"]) == 1
    assert "unknown section poetry" in capsys.readouterr().err
    assert cli.main(["paper", "bench", "arxiv:1", "--yes"]) == 1
    assert "arxiv:1: It has no abstract" in capsys.readouterr().err


ABSTRACT = " ".join(["Tied weights across depth change what a looped model can learn and how it scales"] * 2)


def _found(title: str, arxiv: str, abstract: str = ABSTRACT) -> dict:
    return {"title": title, "authors": ["A. Author"], "year": 2023, "abstract": abstract,
            "arxiv_id": arxiv, "doi": None, "citation_count": 3}


def test_a_search_puts_found_papers_in_use_and_never_the_paper_itself(lab):
    _real_paper([0, 1, 3], title="Depth Matters: Accuracy In Looped Models")
    asked = []

    def search(query, *, limit=15):
        asked.append(query)
        return [_found("Depth Matters: Accuracy In Looped Models", "2401.00009"),
                _found("Tied Weights", "2302.00002"), _found("No Abstract Here", "2302.00003", abstract=""),
                _found("Universal Transformers", "1807.03819"), _found("Third Paper", "2302.00004")]

    got = bench.run_case(REAL, Model(), find=1, search_fn=search)
    # The whole title, then each part around the colon that is long enough to search for.
    assert asked == ["Depth Matters: Accuracy In Looped Models", "Accuracy In Looped Models"]
    assert got["search"] == {"asked": True, "ran": True, "searches": 2, "searches_failed": 0, "found": 5,
                             "in_use": 1, "own_paper_found_and_left_out": 1,
                             # The search now also looks up what the library cites most;
                             # this library's papers cite nothing in common.
                             "cited_by_library": {"asked": 0, "found": 0, "failed": 0}}
    p = project.load_project(got["project_id"])
    # Not the paper itself, not one with no abstract, not one already in the library.
    assert [c["title"] for c in p["literature"]["candidates"] if c["use"]] == ["Tied Weights"]
    assert got["own_passages_shown"] == 0


def test_a_search_that_could_not_be_run_is_said_and_the_case_is_still_written(lab, capsys, monkeypatch):
    _real_paper([0, 1, 3])

    def down(query, *, limit=15):
        raise RuntimeError("catalogue down")

    got = bench.run_case(REAL, Model(), find=5, search_fn=down)
    assert got["search"]["ran"] is False and "None of the searches could be run" in got["search"]["reason"]
    assert got["sections"]["written"] == 2
    assert bench.summary([got])["searches_not_run"] == 1
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", Model())
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "search_fn", down)
    assert cli.main(["paper", "bench", REAL, "--find", "5", "--yes"]) == 0
    out = capsys.readouterr().out
    assert "Search: could not be run, so this was written from your library alone." in out
    assert "The search could not be run for 1 of 1 papers" in out
    assert cli.main(["paper", "bench", REAL, "--find", "99", "--yes"]) == 1
    assert "--find takes a number from 0 to 40" in capsys.readouterr().err


def test_a_reference_found_and_used_counts_as_one_the_writer_could_cite(lab):
    _real_paper([0, 1, 3])
    store.remove_paper("arxiv:4")       # Universal Transformers is now outside the library

    def search(query, *, limit=15):
        return [_found("Universal Transformers", "1807.03819")]

    got = bench.run_case(REAL, Model(), find=3, search_fn=search)
    assert got["their_references_in_library"] == 2
    assert got["their_references_in_use_from_catalogue"] == 1 and got["their_references_citable"] == 3


def _unit(paper: str, text: str) -> dict:
    return {"paper_id": f"found:{paper}", "paper_title": paper, "section_title": "Abstract", "text": text,
            "basis": "abstract"}


def test_a_literature_section_takes_one_passage_from_each_paper_before_a_second(isolated_papergraph_dir):
    units = [_unit("a", "looped depth looped depth looped depth"), _unit("a", "looped depth looped depth"),
             _unit("b", "looped models"), _unit("c", "soil chemistry")]
    plain = write.retrieve_sources("looped depth", k=2, extra_units=units)
    assert [s["title"] for s in plain] == ["a", "a"]
    spread = write.retrieve_sources("looped depth", k=2, extra_units=units, spread=True)
    assert [s["title"] for s in spread] == ["a", "b"]
    # With room left, a paper's second passage is still shown.
    more = write.retrieve_sources("looped depth", k=4, extra_units=units, spread=True)
    assert sorted(s["title"] for s in more).count("a") == 2 and len(more) >= 3


def test_related_work_is_shown_more_passages_and_spread_and_method_is_not(lab, monkeypatch):
    asked = {}
    real = write.retrieve_sources

    def spy(query, **kwargs):
        asked[kwargs["spread"]] = kwargs["k"]
        return real(query, **kwargs)

    monkeypatch.setattr(write, "retrieve_sources", spy)
    p = project.new_project("Depth In Loops", "An idea.")
    p["outline"] = outline.standard_outline()
    by_kind = {s["kind"]: s["id"] for s in p["outline"]}
    model = Model()
    write.write_section(p, by_kind["related_work"], model)
    assert asked == {True: write.K_RELATED_WORK}
    write.write_section(p, by_kind["method"], model)
    assert asked == {True: write.K_RELATED_WORK, False: write.K_SOURCES}
    assert "go through the SOURCES one by one" in model.prompts[0]


# ---------------------------------------------------------------------------
# A whole run, as the Lab's Benchmark panel asks for it
# ---------------------------------------------------------------------------

def _lab_client(llm=None):
    from fastapi.testclient import TestClient

    from research_companion.agents.bus import Bus
    from research_companion.lab_api import create_lab_app

    return TestClient(create_lab_app(Bus(), llm=llm))


def test_the_library_cases_leave_out_the_draft_and_papers_handed_over_from_the_writer(lab):
    _real_paper([0, 1])
    _real_paper([0], paper_id="arxiv:8", title="My Own Draft About Loops")
    store.set_draft_paper_id("arxiv:8")
    store.PaperMetadata(paper_id="paperwriter:pp-1", title="Handed over", authors=[],
                        parse_source=project.HANDOFF_SOURCE).save()
    ids = [c["paper_id"] for c in bench.library_cases()]
    assert REAL in ids and "arxiv:8" not in ids and "paperwriter:pp-1" not in ids
    usable = [c["paper_id"] for c in bench.library_cases() if c["usable"]]
    assert usable == [REAL]


def test_a_run_is_saved_and_read_back_with_its_totals(lab):
    _real_paper([0, 1])
    assert bench.load_last() is None
    result = bench.run([REAL, REAL], Model(), section_kinds=("introduction",))
    assert [c["paper_id"] for c in result["cases"]] == [REAL]            # named twice, run once
    assert result["summary"]["ran"] == 1 and result["summary"]["model_calls"] == 1
    assert result["sections_asked"] == ["introduction"]
    assert bench.load_last() == result


def test_a_run_refuses_no_papers_too_many_papers_and_an_unknown_section(lab):
    model = Model()
    for ids, kinds in (([], ("introduction",)),
                       ([f"arxiv:{i}" for i in range(bench.MAX_CASES + 1)], ("introduction",)),
                       ([REAL], ("poetry",))):
        with pytest.raises(bench.BenchError):
            bench.run(ids, model, section_kinds=kinds)
    assert model.prompts == [] and bench.load_last() is None


def test_a_paper_whose_model_call_fails_is_recorded_and_the_rest_go_on(lab, monkeypatch):
    _real_paper([0, 1])
    _real_paper([0, 1], paper_id="arxiv:7", title="Another Paper On Depth In Loops")
    real = bench.run_case

    def flaky(pid, llm, **kw):
        if pid == "arxiv:7":
            raise ConnectionError("provider is down")
        return real(pid, llm, **kw)

    monkeypatch.setattr(bench, "run_case", flaky)
    result = bench.run(["arxiv:7", REAL], Model(), section_kinds=("introduction",))
    failed, ok = result["cases"]
    assert failed["usable"] is False and failed["failed"] is True
    assert "provider is down" in failed["reason"]
    assert ok["usable"] is True
    assert (result["summary"]["cases"], result["summary"]["ran"], result["summary"]["not_run"]) == (2, 1, 1)


def test_the_lab_lists_cases_runs_only_on_a_post_and_keeps_the_last_run(lab):
    _real_paper([0, 1])
    model = Model()
    c = _lab_client(llm=model)
    listed = c.get("/api/paper-bench/cases").json()
    assert listed["default_sections"] == list(bench.DEFAULT_KINDS)
    assert [x["paper_id"] for x in listed["cases"] if x["usable"]] == [REAL]
    assert c.get("/api/paper-bench/last").json() == {"ran": False}
    assert c.get("/api/paper-bench/run").status_code == 405              # never on a bare GET
    assert model.prompts == []
    assert c.post("/api/paper-bench/run", json={"paper_ids": []}).status_code == 400
    res = c.post("/api/paper-bench/run", json={"paper_ids": [REAL], "sections": ["introduction"]}).json()
    assert res["ran"] is True and res["summary"]["model_calls"] == 1 == len(model.prompts)
    assert c.get("/api/paper-bench/last").json()["summary"] == res["summary"]


def test_a_benchmark_project_is_marked_in_the_list_of_projects(lab):
    _real_paper([0, 1])
    bench.run([REAL], Model(), section_kinds=("introduction",))
    mine = project.new_project("My paper", "An idea.")
    project.save_project(mine)
    marks = {p["title"]: p["benchmark"] for p in project.list_projects()}
    assert marks == {"Depth Matters For Accuracy In Loops": True, "My paper": False}


# -- a run that goes on while the page is closed ---------------------------------

def _second_paper() -> str:
    _real_paper([0], paper_id="arxiv:10", title="Loops And Depth At Test Time")
    return "arxiv:10"


def test_a_run_saves_what_it_has_after_each_paper_and_marks_it_unfinished(lab, monkeypatch):
    """A run is one model call per paper per section. Saved only at the end,
    a stopped Lab lost every paid call already made."""
    _real_paper([0, 1])
    other = _second_paper()
    seen = []

    def progress(done, total, title):
        last = bench.load_last()
        seen.append((done, total, title, last and last["finished"], last and len(last["cases"])))

    result = bench.run([REAL, other], Model(), section_kinds=("introduction",), on_progress=progress)
    assert seen == [(0, 2, "Depth Matters For Accuracy In Loops", None, None),
                    (1, 2, "Loops And Depth At Test Time", False, 1),
                    (2, 2, "", True, 2)]
    assert result["finished"] is True and result["papers_asked"] == 2
    assert bench.load_last()["finished"] is True


def test_a_run_stops_without_saving_elsewhere_when_the_research_is_switched(lab, monkeypatch):
    """The store follows the open research. A run that went on after a switch
    would write its drafts and its result into the other research."""
    _real_paper([0, 1])
    other = _second_paper()
    opened = {"id": store.active_workspace_id()}
    monkeypatch.setattr(store, "active_workspace_id", lambda: opened["id"])
    model = Model()

    def progress(done, total, title):
        if done == 1:
            opened["id"] = "another-research"

    saved = []
    real_save = bench.save_last
    monkeypatch.setattr(bench, "save_last", lambda r: (saved.append(len(r["cases"])), real_save(r))[1])
    with pytest.raises(bench.BenchError) as err:
        bench.run([REAL, other], model, section_kinds=("introduction",), on_progress=progress)
    assert "stopped after 1 of 2 papers" in str(err.value) and "switched" in str(err.value)
    assert len(model.prompts) == 1          # the second paper was never sent to the model
    assert saved == [1]                     # nothing was saved after the switch


def _wait_bench(c, timeout=15.0):
    import time

    deadline = time.time() + timeout
    while time.time() < deadline:
        status = c.get("/api/paper-bench/status").json()
        if status["status"] != "running":
            return status
        time.sleep(0.05)
    raise AssertionError("the benchmark run did not finish")


def test_the_lab_starts_a_run_in_the_background_and_reports_how_far_it_is(lab):
    _real_paper([0, 1])
    other = _second_paper()
    model = Model()
    with _lab_client(llm=model) as c:
        assert c.get("/api/paper-bench/status").json() == {"status": "none"}
        assert c.get("/api/paper-bench/start").status_code == 405            # never on a bare GET
        assert c.post("/api/paper-bench/start", json={"paper_ids": []}).status_code == 400
        assert c.post("/api/paper-bench/start",
                      json={"paper_ids": [REAL], "sections": ["no_such"]}).status_code == 400
        assert model.prompts == []
        res = c.post("/api/paper-bench/start", json={"paper_ids": [REAL, other], "sections": ["introduction"]})
        assert res.status_code == 202
        started = res.json()
        assert started["status"] == "running" and started["total"] == 2 and started["model_calls"] == 2
        done = _wait_bench(c)
        assert (done["status"], done["done"], done["total"], done["detail"]) == ("done", 2, 2, None)
        last = c.get("/api/paper-bench/last").json()
        assert last["finished"] is True and last["summary"]["model_calls"] == 2 == len(model.prompts)
        # Shown with the other running jobs while it runs, and gone from that list after.
        assert c.get("/api/jobs").json()["jobs"] == []


def test_a_second_run_is_refused_while_one_is_going_and_so_is_switching_research(lab):
    import threading

    _real_paper([0, 1])
    gate, entered = threading.Event(), threading.Event()

    class Slow(Model):
        def __call__(self, prompt):
            entered.set()
            gate.wait(10)
            return super().__call__(prompt)

    model = Slow()
    with _lab_client(llm=model) as c:
        body = {"paper_ids": [REAL], "sections": ["introduction"]}
        assert c.post("/api/paper-bench/start", json=body).status_code == 202
        assert entered.wait(10)
        try:
            again = c.post("/api/paper-bench/start", json=body)
            assert again.status_code == 409 and "already running" in again.json()["detail"]
            running = c.get("/api/paper-bench/status").json()
            assert (running["status"], running["done"], running["total"]) == ("running", 0, 1)
            assert running["current"] == "Depth Matters For Accuracy In Loops"
            assert [j["kind"] for j in c.get("/api/jobs").json()["jobs"]] == ["paper-bench"]
            switch = c.post(f"/api/workspaces/{store.active_workspace_id()}/activate")
            assert switch.status_code == 409
        finally:
            gate.set()
        assert _wait_bench(c)["status"] == "done"
        assert len(model.prompts) == 1


def test_a_run_that_fails_outright_says_why_and_is_not_shown_as_done(lab, monkeypatch):
    _real_paper([0, 1])

    def boom(*a, **k):
        raise RuntimeError("disk is full")

    monkeypatch.setattr(bench, "save_last", boom)
    with _lab_client(llm=Model()) as c:
        assert c.post("/api/paper-bench/start",
                      json={"paper_ids": [REAL], "sections": ["introduction"]}).status_code == 202
        status = _wait_bench(c)
        assert status["status"] == "failed" and "disk is full" in status["detail"]
