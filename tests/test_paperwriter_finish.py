"""The paper writer's later steps: papers chosen for a section, where a number
sits in a table, a fix kept only when it helps, the hand-off to the Draft
page, the LaTeX options, and the command line.

The model is always a stand-in. What is pinned is what code decides.
"""
from __future__ import annotations

import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient

from research_companion import cli, store
from research_companion.agents.bus import Bus
from research_companion.lab_api import create_lab_app
from research_companion.paperwriter import assemble as asm
from research_companion.paperwriter import cli as paper_cli
from research_companion.paperwriter import handoff, outline, project, write
from research_companion.refcheck import parse as refparse

LOOP_TEXT = ("Looped transformers reuse one block many times. We find that looped models keep "
             "their accuracy when the number of loops is doubled at test time.")
ACT_TEXT = ("Adaptive computation time lets a recurrent network learn how many steps to take. "
            "A ponder cost penalises long computation and is sensitive to its weight.")
SOIL_TEXT = "Soil acidity changes how quickly nitrogen is taken up by roots in wet fields."
QUOTE = {"source": "S1", "quote": "looped models keep their accuracy when the number of loops"}


def _paper(pid: str, title: str, text: str, *, authors=("Ada Lovelace",), year=2024, source="") -> None:
    store.PaperMetadata(paper_id=pid, title=title, authors=list(authors), year=year,
                        added_at="2024-01-01T00:00:00Z", parse_source=source).save()
    store.save_text(pid, text)


@pytest.fixture
def lab(isolated_papergraph_dir):
    _paper("arxiv:1", "Looped Transformers", LOOP_TEXT)
    _paper("arxiv:2", "Adaptive Computation Time", ACT_TEXT, authors=("Alex Graves",), year=2016)
    _paper("arxiv:3", "Soil Chemistry of Wet Fields", SOIL_TEXT, authors=("B. Clay", "C. Dee"), year=2020)
    return isolated_papergraph_dir


@pytest.fixture
def proj(lab):
    p = project.new_project("Depth in Recurrent Models", "We test looped transformers and accuracy.")
    p["outline"] = outline.standard_outline()
    p["tables"] = [{"id": "tab-1", "caption": "Accuracy by loops", "source": "acc.csv",
                    "columns": ["loops", "accuracy", "F1"],
                    "rows": [["4", "84.25", "0.812"], ["8", "10.50", "0.433"]],
                    "n_rows_total": 2, "rows_dropped": 0, "columns_dropped": 0,
                    "include": True, "section": ""}]
    return p


def _llm(text: str, quotes: list | None = None):
    return lambda prompt: json.dumps({"text": text, "quotes": quotes or []})


def _sources():
    return [{"n": 1, "paper_id": "arxiv:1", "title": "Looped Transformers", "section": "Full Text",
             "text": LOOP_TEXT, "shortened": False}]


# -- papers chosen for a section -----------------------------------------------

def test_a_chosen_paper_gives_a_passage_even_when_the_search_would_not_find_it(lab):
    query = "looped transformers accuracy loops"
    assert [s["paper_id"] for s in write.retrieve_sources(query)] == ["arxiv:1"]
    sources = write.retrieve_sources(query, pinned=["arxiv:3", "arxiv:3", "arxiv:404"])
    assert [(s["n"], s["paper_id"], s["pinned"], s["matched"]) for s in sources] == [
        (1, "arxiv:3", True, False), (2, "arxiv:1", False, True)]
    # A chosen paper the search does find is marked as matched, and listed once.
    sources = write.retrieve_sources(query, pinned=["arxiv:1"])
    assert [(s["paper_id"], s["pinned"], s["matched"]) for s in sources] == [("arxiv:1", True, True)]


def test_the_draft_and_a_handed_over_paper_cannot_be_chosen_or_found(lab):
    _paper("paperwriter:pp-1", "My Own Paper", "Looped transformers accuracy loops, in my own words.",
           source=project.HANDOFF_SOURCE)
    store.set_draft_paper_id("arxiv:1")
    sources = write.retrieve_sources("looped transformers accuracy loops",
                                     pinned=["arxiv:1", "paperwriter:pp-1"])
    assert sources == []
    assert [p.paper_id for p in write.citable_papers()] == ["arxiv:2", "arxiv:3"]


def test_an_earlier_copy_of_the_draft_is_not_offered_and_the_lab_says_so(lab):
    """Seen on a real library: the draft's previous version was still there
    under the same title, and the writer listed it as a paper to cite."""
    _paper("local:old", "looped  transformers!", "Looped transformers accuracy loops, an earlier copy.")
    store.set_draft_paper_id("arxiv:1")
    assert [p.paper_id for p in write.earlier_draft_copies()] == ["local:old"]
    assert [p.paper_id for p in write.citable_papers()] == ["arxiv:2", "arxiv:3"]
    assert write.retrieve_sources("looped transformers accuracy loops", pinned=["local:old"]) == []
    client = TestClient(create_lab_app(Bus()))
    pid = client.post("/api/paper-projects", json={"title": "Depth"}).json()["id"]
    body = client.get(f"/api/paper-projects/{pid}/library").json()
    assert body["earlier_draft_copies"] == ["looped  transformers!"] and len(body["papers"]) == 2
    store.set_draft_paper_id(None)
    assert write.earlier_draft_copies() == []


def test_a_renamed_subtitle_or_a_former_draft_is_still_an_earlier_copy(lab):
    """The real case: the same main title under two subtitles."""
    from research_companion.journey import record_draft_version

    _paper("local:new", "Not All Recurrence Is Created Equal: Program-Like Depth", "x")
    _paper("local:old", "Not All Recurrence Is Created Equal: Depth Sensitivity Differs", "y")
    _paper("local:other", "Recurrence: A Survey", "z")
    _paper("local:short", "Depth Matters: Another Paper", "z")
    _paper("local:mine", "Depth Matters: My Draft", "z")
    store.set_draft_paper_id("local:new")
    assert [p.paper_id for p in write.earlier_draft_copies()] == ["local:old"]
    # A short main title is shared by unrelated papers, so it is not enough.
    store.set_draft_paper_id("local:mine")
    assert write.earlier_draft_copies() == []
    # A paper that was the draft before is one, whatever its title.
    record_draft_version("arxiv:2")
    record_draft_version("local:mine")
    assert [p.paper_id for p in write.earlier_draft_copies()] == ["arxiv:2"]


def test_writing_a_section_uses_the_papers_chosen_for_it(proj):
    proj["outline"][2]["papers"] = ["arxiv:3"]
    seen = []

    def llm(prompt):
        seen.append(prompt)
        return json.dumps({"text": "Soil matters [S1].", "quotes": []})

    section = write.write_section(proj, "sec-3", llm)
    assert section["sources"][0]["paper_id"] == "arxiv:3" and section["sources"][0]["pinned"]
    assert "[S1] Soil Chemistry of Wet Fields" in seen[0]


# -- where a number sits ---------------------------------------------------------

def test_a_number_from_a_table_says_its_column_and_row(proj):
    _, check = write.check_text(proj, "Accuracy fell to 10.50 with more loops.", [], [])
    number = check["numbers"][0]
    assert (number["status"], number["table"], number["column"], number["row"], number["wording"]) == (
        "in_results", "Accuracy by loops", "accuracy", "8", "ok")
    assert check["counts"]["numbers_wording_to_check"] == 0
    assert write.problems_of(check) == []


def test_a_sentence_that_does_not_name_the_column_is_flagged_to_read_not_called_wrong(proj):
    text = "Accuracy is high. The model stops after 10.50 layers on average."
    _, check = write.check_text(proj, text, [], [])
    number = check["numbers"][0]
    # Still found: the value is in the table. Only the wording is questioned.
    assert number["status"] == "in_results" and number["wording"] == "check"
    assert check["counts"]["numbers_not_found"] == 0
    assert check["counts"]["numbers_wording_to_check"] == 1
    assert write.problems_of(check) == [
        "The number 10.50 is in the column 'accuracy' of the table 'Accuracy by loops', but its "
        "sentence does not name that column. Say what the number measures, as the table does."]


def test_a_column_name_too_short_to_look_for_says_nothing_about_the_wording(proj):
    _, check = write.check_text(proj, "The score reaches 0.812 here.", [], [])
    number = check["numbers"][0]
    assert number["column"] == "F1" and number["wording"] == ""
    assert write.problems_of(check) == []


def test_a_number_found_only_in_a_log_has_no_column(proj, tmp_path):
    folder = tmp_path / "results"
    folder.mkdir()
    (folder / "train.log").write_text("final eval accuracy 0.71234", encoding="utf-8")
    proj["results_folder"] = str(folder)
    _, check = write.check_text(proj, "The model reaches 71.23% accuracy.", [], [])
    assert check["numbers"][0]["status"] == "in_results" and "column" not in check["numbers"][0]


# -- a fix kept only when it helps -----------------------------------------------

def test_a_revision_that_does_not_reduce_the_problems_is_not_kept(proj):
    write.write_section(proj, "sec-3", _llm("Looped models are robust [S1]. We saw 99.99.", [QUOTE]))
    worse = _llm("Looped models are robust [S1]. We saw 99.99 and 88.88.", [])
    section = write.revise_section(proj, "sec-3", "", worse, only_if_better=True)
    assert section["text"] == "Looped models are robust [S1]. We saw 99.99."
    assert section["status"] == "written"
    assert {k: section["last_fix"][k] for k in ("kept", "before", "after")} == {
        "kept": False, "before": 1, "after": 2}
    # The same number of problems is not an improvement either.
    same = _llm("Looped models are robust [S1]. We saw 77.77.", [])
    section = write.revise_section(proj, "sec-3", "", same, only_if_better=True)
    assert section["text"].endswith("99.99.") and section["last_fix"]["kept"] is False
    assert proj["sections"]["sec-3"] is section


def test_a_revision_that_reduces_the_problems_is_kept(proj):
    write.write_section(proj, "sec-3", _llm("Looped models are robust [S1]. We saw 99.99.", [QUOTE]))
    section = write.revise_section(proj, "sec-3", "", _llm("Looped models are robust [S1].", []),
                                   only_if_better=True)
    assert section["text"] == "Looped models are robust [S1]." and section["status"] == "revised"
    assert {k: section["last_fix"][k] for k in ("kept", "before", "after")} == {
        "kept": True, "before": 1, "after": 0}
    assert section["previous_text"].endswith("99.99.")


def test_an_ordinary_revision_is_kept_whatever_the_check_finds(proj):
    write.write_section(proj, "sec-3", _llm("Looped models are robust [S1].", [QUOTE]))
    section = write.revise_section(proj, "sec-3", "Add a number.", _llm("Robust [S1]. We saw 99.99.", []))
    assert section["text"].endswith("99.99.") and "last_fix" not in section


def test_only_ticked_written_sections_with_a_problem_are_listed_to_fix(proj):
    write.write_section(proj, "sec-2", _llm("Looped models are robust [S1].", [QUOTE]))
    write.write_section(proj, "sec-3", _llm("We saw 99.99.", []))
    write.write_section(proj, "sec-6", _llm("We saw 88.88.", []))
    proj["outline"][5]["include"] = False
    assert write.sections_to_fix(proj) == ["sec-3"]


# -- the hand-off to the Draft page ----------------------------------------------

def _written(proj):
    for sid, text, quotes in (("sec-1", "We study depth.", []),
                              ("sec-2", "Looped models are robust [S1].", [QUOTE]),
                              ("sec-6", "Accuracy fell to 10.50 ({{tab-1}}).", [])):
        cleaned, check = write.check_text(proj, text, _sources(), quotes)
        proj["sections"][sid] = {"text": cleaned, "sources": _sources(), "quotes": quotes, "check": check}
    for item in proj["outline"]:
        item["include"] = item["id"] in ("sec-1", "sec-2", "sec-6", "sec-9")
    proj["authors"] = "Grace Hopper, Alan Turing"
    return proj


def test_the_handed_over_text_reads_like_a_paper_and_its_sections_tile_it(proj):
    text, payload = handoff.draft_text(_written(proj))
    assert text.startswith("Depth in Recurrent Models\n\nGrace Hopper, Alan Turing\n\n")
    assert "\nAbstract\n\nWe study depth.\n" in text
    assert "\n1 Introduction\n\nLooped models are robust [1].\n" in text
    assert "\n2 Results\n\nAccuracy fell to 10.50 (Table 1).\n" in text
    assert "Table 1: Accuracy by loops\nloops  accuracy  F1\n4  84.25  0.812\n" in text
    assert text.rstrip().endswith("References\n\n[1] Ada Lovelace. Looped Transformers. 2024.")
    # The ticked section that is not written is left out, not filled in.
    assert "Conclusion" not in text and "not been written" not in text
    sections = payload["sections"]
    assert [s["title"] for s in sections] == [
        "Depth in Recurrent Models", "Abstract", "Introduction", "Results", "References"]
    assert sections[0]["char_start"] == 0 and sections[-1]["char_end"] == len(text)
    assert all(a["char_end"] == b["char_start"] for a, b in zip(sections, sections[1:], strict=False))
    assert payload["method"] == "paper-writer"


def test_the_reference_checker_reads_the_titles_out_of_the_handed_over_list(proj):
    """With the year before the title the checker took 'Alex Graves' for a
    title. This runs the real parser on the real hand-off text."""
    p = _written(proj)
    sources = [{"n": i, "paper_id": pid, "title": title, "section": "Full Text", "text": "x", "shortened": False}
               for i, (pid, title) in enumerate((("arxiv:1", "Looped Transformers"),
                                                 ("arxiv:2", "Adaptive Computation Time"),
                                                 ("arxiv:3", "Soil Chemistry of Wet Fields")), start=1)]
    cleaned, check = write.check_text(p, "Depth matters [S1][S2][S3].", sources, [])
    p["sections"]["sec-2"] = {"text": cleaned, "sources": sources, "quotes": [], "check": check}
    text, _ = handoff.draft_text(p)
    refs, unparsed, source = refparse.references_for_paper(text, None)
    assert source == "bibliography" and unparsed == []
    assert [refparse.cited_title(r) for r in refs] == [
        "Looped Transformers", "Adaptive Computation Time", "Soil Chemistry of Wet Fields"]


def test_handing_over_saves_one_record_marked_as_written_by_this_tool(proj):
    saved = handoff.save_as_draft(_written(proj))
    pid = f"paperwriter:{proj['id']}"
    assert saved["paper_id"] == pid and saved["sections_written"] == 3
    assert saved["sections_missing"] == ["Conclusion"]
    meta = store.PaperMetadata.load(pid)
    assert meta.parse_source == "paper-writer" and meta.authors == ["Grace Hopper", "Alan Turing"]
    assert meta.abstract == "We study depth." and meta.full_text_available
    assert store.load_text(pid).startswith("Depth in Recurrent Models")
    assert len(store.load_sections(pid)["sections"]) == 5
    # It is not set as the draft here, and handing over again keeps the record.
    assert store.get_draft_paper_id() is None
    added = meta.added_at
    proj["sections"]["sec-1"]["text"] = "We study depth again."
    handoff.save_as_draft(proj)
    assert store.PaperMetadata.load(pid).added_at == added
    assert "We study depth again." in store.load_text(pid)
    assert len([p for p in store.list_papers() if p.paper_id.startswith("paperwriter:")]) == 1


def test_a_paper_with_nothing_written_is_not_handed_over(proj):
    with pytest.raises(handoff.HandoffError, match="No ticked section is written"):
        handoff.save_as_draft(proj)
    assert store.PaperMetadata.load(f"paperwriter:{proj['id']}") is None


# -- authors and the LaTeX style -------------------------------------------------

def test_authors_and_a_named_style_reach_the_paper(proj):
    p = _written(proj)
    p["latex_style"] = "neurips_2026"
    paper = asm.assemble(p)
    assert paper["blocks"][1] == {"type": "byline", "text": "Grace Hopper, Alan Turing"}
    assert "\\author{Grace Hopper, Alan Turing}" in paper["latex"]
    assert "\\documentclass{article}\n\\usepackage{neurips_2026}\n" in paper["latex"]
    assert "# Depth in Recurrent Models\n\nGrace Hopper, Alan Turing\n\n" in paper["markdown"]
    assert paper["latex_style"] == "neurips_2026"


@pytest.mark.parametrize("style", ["../evil", "a b", "style.sty", "x}\\input{y"])
def test_a_style_that_is_not_a_plain_name_never_reaches_the_latex(proj, style):
    p = _written(proj)
    p["latex_style"] = style
    paper = asm.assemble(p)
    assert "\\usepackage{graphicx}" in paper["latex"] and paper["latex"].count("\\usepackage") == 1
    assert paper["latex_style"] == ""


def test_a_paper_without_authors_has_no_byline(proj):
    p = _written(proj)
    p["authors"] = ""
    paper = asm.assemble(p)
    assert [b["type"] for b in paper["blocks"]][:2] == ["title", "heading"]
    assert "\\author{}" in paper["latex"]


# -- the Lab's endpoints -----------------------------------------------------------

def _client(llm=None) -> TestClient:
    return TestClient(create_lab_app(Bus(), llm=llm))


def _new(client) -> str:
    r = client.post("/api/paper-projects", json={
        "title": "Depth", "idea": "We study looped transformers and their accuracy as loops grow."})
    assert r.status_code == 200, r.text
    return r.json()["id"]


def test_the_style_name_is_checked_and_the_zip_says_what_to_add(lab):
    client = _client()
    pid = _new(client)
    bad = client.post(f"/api/paper-projects/{pid}/update", json={"latex_style": "styles/acl.sty"})
    assert bad.status_code == 400 and "name only" in bad.json()["detail"]
    assert client.get(f"/api/paper-projects/{pid}").json().get("latex_style", "") == ""
    ok = client.post(f"/api/paper-projects/{pid}/update", json={"latex_style": "acl", "authors": " A. B. "})
    assert (ok.json()["latex_style"], ok.json()["authors"]) == ("acl", "A. B.")
    z = zipfile.ZipFile(io.BytesIO(client.get(f"/api/paper-projects/{pid}/paper.zip").content))
    readme = z.read("README.txt").decode()
    assert "put acl.sty beside paper.tex first" in readme and "not in this folder" in readme
    assert "\\usepackage{acl}" in z.read("paper.tex").decode()


def test_the_papers_chosen_for_a_section_are_saved_with_the_outline(lab):
    client = _client()
    pid = _new(client)
    rows = client.get(f"/api/paper-projects/{pid}").json()["outline"]
    rows[1]["papers"] = ["arxiv:2", "arxiv:2", " ", "arxiv:3"] + [f"arxiv:{n}" for n in range(10, 30)]
    saved = client.post(f"/api/paper-projects/{pid}/update", json={"outline": rows}).json()["outline"]
    assert saved[1]["papers"][:2] == ["arxiv:2", "arxiv:3"] and len(saved[1]["papers"]) == 8
    assert saved[0]["papers"] == []


def test_the_library_a_section_may_draw_on_leaves_out_the_draft(lab):
    client = _client()
    pid = _new(client)
    store.PaperMetadata(paper_id="doi:x", title="Details Only", authors=[], parse_source="bibtex").save()
    store.set_draft_paper_id("arxiv:2")
    papers = client.get(f"/api/paper-projects/{pid}/library").json()["papers"]
    assert [(p["paper_id"], p["has_text"]) for p in papers] == [
        ("arxiv:1", True), ("arxiv:3", True), ("doi:x", False)]
    assert client.get("/api/paper-projects/pp-0123456789/library").status_code == 404


def test_a_fix_through_the_lab_reports_whether_it_was_kept(lab):
    client = _client(_llm("Looped models are robust [S1]. We saw 99.99.", [QUOTE]))
    pid = _new(client)
    assert client.post(f"/api/paper-projects/{pid}/write", json={"section_id": "sec-3"}).status_code == 200
    r = client.post(f"/api/paper-projects/{pid}/revise", json={"section_id": "sec-3", "only_if_better": True})
    section = r.json()["sections"]["sec-3"]
    assert section["last_fix"]["kept"] is False and section["last_fix"]["before"] == 1
    assert section["status"] == "written"


def test_handing_over_makes_the_paper_the_draft_and_names_the_one_it_replaced(lab):
    client = _client(_llm("Looped models are robust [S1].", [QUOTE]))
    pid = _new(client)
    refused = client.post(f"/api/paper-projects/{pid}/make-draft")
    assert refused.status_code == 400 and "No ticked section is written" in refused.json()["detail"]
    assert store.get_draft_paper_id() is None

    store.set_draft_paper_id("arxiv:2")
    client.post(f"/api/paper-projects/{pid}/write", json={"section_id": "sec-2"})
    r = client.post(f"/api/paper-projects/{pid}/make-draft")
    assert r.status_code == 200, r.text
    body = r.json()
    draft_id = f"paperwriter:{pid}"
    assert body["paper_id"] == draft_id and store.get_draft_paper_id() == draft_id
    assert body["replaced"] == {"paper_id": "arxiv:2", "title": "Adaptive Computation Time"}
    assert body["sections_written"] == 1 and len(body["sections_missing"]) == 8
    assert body["project"]["handoff"]["paper_id"] == draft_id
    # The Library shows it as ready, not as waiting to be read.
    listed = {p["paper_id"]: p for p in client.get("/api/papers").json()}
    assert listed[draft_id]["status"] == "done" and listed[draft_id]["is_draft"]
    # Handing over again replaces nothing: it is already the draft.
    assert client.post(f"/api/paper-projects/{pid}/make-draft").json()["replaced"] is None


def test_handing_over_is_never_done_on_a_get(lab):
    client = _client()
    pid = _new(client)
    assert client.get(f"/api/paper-projects/{pid}/make-draft").status_code == 405


# -- the command line --------------------------------------------------------------

@pytest.fixture
def no_model(monkeypatch):
    def refuse(prompt):
        raise AssertionError("a model was called")
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", refuse)


def _cli_new(capsys, tmp_path, *extra) -> str:
    idea = tmp_path / "idea.txt"
    idea.write_text("We study looped transformers and their accuracy as loops grow.", encoding="utf-8")
    assert cli.main(["paper", "new", "Depth", "--idea-file", str(idea), *extra]) == 0
    out = capsys.readouterr().out
    assert "with the standard outline (9 sections)" in out
    return out.split("created ")[1].split()[0]


def test_the_command_line_starts_lists_and_shows_a_project(lab, capsys, tmp_path):
    assert cli.main(["paper", "list"]) == 0
    assert "No paper project yet" in capsys.readouterr().out
    pid = _cli_new(capsys, tmp_path, "--venue", "ACL")
    assert project.load_project(pid)["idea"].startswith("We study looped")
    assert cli.main(["paper", "list"]) == 0
    assert f"{pid}  0 of 9 sections written  Depth" in capsys.readouterr().out
    assert cli.main(["paper", "show", pid]) == 0
    assert "sec-2  Introduction: not written" in capsys.readouterr().out
    assert cli.main(["paper", "show", "pp-0123456789"]) == 1
    assert "there is no paper project" in capsys.readouterr().err
    assert cli.main(["paper", "new", "X", "--idea-file", str(tmp_path / "gone.txt")]) == 1


def test_the_command_line_reads_tables_and_says_what_it_did_not_use(lab, capsys, tmp_path):
    folder = tmp_path / "results"
    folder.mkdir()
    (folder / "accuracy.csv").write_text("loops,accuracy\n4,84.25\n8,10.50\n", encoding="utf-8")
    (folder / "notes.bin").write_bytes(b"\x00\x01")
    pid = _cli_new(capsys, tmp_path, "--results", str(folder))
    assert cli.main(["paper", "tables", pid]) == 0
    out = capsys.readouterr().out
    assert "1 tables from 1 files read." in out and "tab-1  2 rows" in out
    assert "not used: notes.bin" in out
    bare = _cli_new(capsys, tmp_path)
    assert cli.main(["paper", "tables", bare]) == 1
    assert "no results folder" in capsys.readouterr().err


def test_writing_from_the_command_line_spends_nothing_without_yes(lab, capsys, tmp_path, no_model):
    pid = _cli_new(capsys, tmp_path)
    assert cli.main(["paper", "write", pid]) == 0
    out = capsys.readouterr().out
    assert "9 sections to write, one model call each: 9 model calls." in out
    assert "Nothing was written and no model was called." in out
    assert cli.main(["paper", "write", pid, "--section", "sec-2"]) == 0
    assert "1 section to write, one model call each: 1 model call." in capsys.readouterr().out
    assert project.load_project(pid)["sections"] == {}
    assert cli.main(["paper", "write", pid, "--section", "sec-99", "--yes"]) == 1
    assert "has no section sec-99" in capsys.readouterr().err


def test_writing_from_the_command_line_checks_each_section_and_stops_at_a_failure(
        lab, capsys, tmp_path, monkeypatch):
    pid = _cli_new(capsys, tmp_path)
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm",
                        _llm("Looped models are robust [S1]. We saw 99.99.", [QUOTE]))
    assert cli.main(["paper", "write", pid, "--section", "sec-2", "--yes"]) == 0
    assert "Introduction: 1 of 1 citations verified, 1 of 1 numbers not found" in capsys.readouterr().out
    assert cli.main(["paper", "show", pid]) == 0
    assert "sec-2  Introduction: 1 of 1 citations verified" in capsys.readouterr().out

    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", lambda prompt: "not json")
    assert cli.main(["paper", "write", pid, "--yes"]) == 1
    err = capsys.readouterr().err
    assert "stopped at Abstract" in err and "0 of 8 were written" in err


def test_the_command_line_check_states_denominators_and_what_it_could_not_check(
        lab, capsys, tmp_path, monkeypatch):
    pid = _cli_new(capsys, tmp_path)
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm",
                        _llm("Looped models are robust [S1]. We saw 99.99.", [QUOTE]))
    cli.main(["paper", "write", pid, "--section", "sec-2", "--yes"])
    capsys.readouterr()
    assert cli.main(["paper", "check", pid]) == 0
    out = capsys.readouterr().out
    assert "Sections: 1 of 9 written." in out and "not written: Abstract" in out
    assert "Citations: 1 of 1 verified." in out
    assert "Numbers: 1 of 1 not found in your results." in out and "Introduction: 99.99" in out
    assert "Venue rules: not checked. No target venue is set." in out
    assert cli.main(["paper", "check", pid, "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["citations"]["total"] == 1


def test_the_command_line_export_writes_the_folder_and_does_not_replace_files(lab, capsys, tmp_path):
    pid = _cli_new(capsys, tmp_path)
    out_dir = tmp_path / "out"
    assert cli.main(["paper", "export", pid, "--out", str(out_dir)]) == 0
    assert "5 files written" in capsys.readouterr().out
    assert sorted(p.name for p in out_dir.iterdir()) == ["README.txt", "paper.html", "paper.md", "paper.tex", "refs.bib"]
    assert "\\documentclass{article}" in (out_dir / "paper.tex").read_text(encoding="utf-8")
    (out_dir / "paper.tex").write_text("mine", encoding="utf-8")
    assert cli.main(["paper", "export", pid, "--out", str(out_dir)]) == 1
    assert "Nothing was written" in capsys.readouterr().err
    assert (out_dir / "paper.tex").read_text(encoding="utf-8") == "mine"
    assert cli.main(["paper", "export", pid, "--out", str(out_dir), "--force"]) == 0
    assert (out_dir / "paper.tex").read_text(encoding="utf-8") != "mine"


# -- the unit put on a row's label -------------------------------------------

def test_a_sentence_that_puts_another_unit_on_the_rows_label_is_flagged_to_read(proj):
    # From the first live run: the draft said "at 8 layers"; the table says loops.
    _, check = write.check_text(proj, "Accuracy falls to 10.50 at 8 layers.", [], [])
    number = check["numbers"][0]
    assert (number["status"], number["wording"]) == ("in_results", "ok")
    assert (number["row"], number["row_column"], number["row_said"]) == ("8", "loops", "layers")
    assert check["counts"]["numbers_wording_to_check"] == 1
    assert ("The number 10.50 is in the row where 'loops' is 8, but its sentence says \"8 layers\". "
            "Use the table's word, 'loops', or correct the sentence.") in write.problems_of(check)


@pytest.mark.parametrize("sentence", [
    "Accuracy falls to 10.50 at 8 loops.",       # the table's own word
    "Accuracy falls to 10.50 with 8 loop iterations.",
    "Accuracy falls to 10.50, and 8 and 4 differ.",   # not a unit
    "Accuracy falls to 10.50 in the deeper setting.",  # the label is not used
    "Accuracy is 10.50 after 18 layers.",        # 18 is not the label 8
])
def test_the_tables_own_word_or_no_unit_at_all_is_not_flagged(proj, sentence):
    _, check = write.check_text(proj, sentence, [], [])
    assert "row_said" not in check["numbers"][0]
    assert not any("its sentence says" in p for p in write.problems_of(check))


# -- answering the reviewer --------------------------------------------------

from research_companion.paperwriter import reviewer  # noqa: E402


def _reviewed(proj):
    """A written results section and a review of it, as reviewer_read stores one."""
    text = "Accuracy reaches 84.25 at 4 loops. This proves looping always helps."
    write._save(proj, "sec-3", text, [], [], status="written")
    proj["sections"]["sec-3"]["updated_at"] = "2026-12-01T00:00:00Z"
    proj["review"] = {"at": "2026-12-02T00:00:00Z", "concerns": [
        {"section_id": "sec-3", "section": "x", "severity": "major", "concern": "Overclaims.",
         "suggestion": "Say what was measured.", "quote": "This proves looping always helps", "quote_found": True},
        {"section_id": "sec-3", "section": "x", "severity": "minor", "concern": "Vague.",
         "suggestion": "", "quote": "words that are not there", "quote_found": False},
        {"section_id": "", "section": "", "severity": "minor", "concern": "No section named.",
         "suggestion": "", "quote": "", "quote_found": False}]}
    return proj


def test_only_a_concern_quoted_from_the_paper_is_passed_on_and_the_rest_are_counted(proj):
    assert reviewer.to_address(_reviewed(proj)) == {
        "sections": [{"section_id": "sec-3", "concerns": 1}], "concerns": 1,
        "left_out_not_quoted": 2, "left_out_changed": 0}


def test_a_section_changed_since_the_review_is_not_revised_for_it(proj):
    _reviewed(proj)["sections"]["sec-3"]["updated_at"] = "2026-12-03T00:00:00Z"
    plan = reviewer.to_address(proj)
    assert plan["sections"] == [] and plan["left_out_changed"] == 1
    with pytest.raises(write.WriteError, match="no concern quoted from this section"):
        reviewer.address(proj, "sec-3", _llm("x"))


def test_the_model_is_given_the_quoted_concern_and_told_to_add_nothing(proj):
    seen = []

    def llm(prompt):
        seen.append(prompt)
        return json.dumps({"text": "Accuracy reaches 84.25 at 4 loops. Looping helped in this setting.", "quotes": []})
    section = reviewer.address(_reviewed(proj), "sec-3", llm)
    assert 'About the words "This proves looping always helps": Overclaims. Suggested: Say what was measured.' in seen[0]
    assert "Do not add results, numbers or citations." in seen[0]
    assert "words that are not there" not in seen[0]
    assert section["text"].endswith("Looping helped in this setting.")
    assert section["last_fix"] == {"kept": True, "before": 0, "after": 0, "at": section["last_fix"]["at"],
                                   "why": "reviewer:1"}


def test_an_answer_that_brings_in_a_number_not_in_the_results_is_not_kept(proj):
    before = _reviewed(proj)["sections"]["sec-3"]["text"]
    section = reviewer.address(proj, "sec-3", _llm("Accuracy reaches 84.25 at 4 loops and 99.99 elsewhere."))
    assert section["text"] == before
    assert (section["last_fix"]["kept"], section["last_fix"]["before"], section["last_fix"]["after"]) == (False, 0, 1)


def test_the_lab_answers_the_reviewer_on_a_post_and_reports_what_is_left(proj):
    project.save_project(_reviewed(proj))
    client = _client(_llm("Accuracy reaches 84.25 at 4 loops. Looping helped in this setting."))
    base = f"/api/paper-projects/{proj['id']}"
    assert client.get(base).json()["to_address"]["concerns"] == 1
    assert client.get(f"{base}/address").status_code == 405
    body = client.post(f"{base}/address", json={"section_id": "sec-3"}).json()
    assert body["sections"]["sec-3"]["last_fix"]["kept"] is True
    # The section changed, so the same concern is not passed on a second time.
    assert body["to_address"] == {"sections": [], "concerns": 0, "left_out_not_quoted": 2, "left_out_changed": 1}


# ---------------------------------------------------------------------------
# A model's reading of the handed-over paper: one call, only on a click
# ---------------------------------------------------------------------------

def _reader(calls: list):
    """Stands in for the extraction call: saves a reading as the real one does."""
    from research_companion.prompts import extraction_prompt_sha256

    def read(paper_id: str) -> dict:
        calls.append(paper_id)
        reading = {"concepts": [{"name": "looped transformers"}, {"name": "halting"}],
                   "claims": [{"text": "Loops keep accuracy."}]}
        store.save_extraction(paper_id, reading, prompt_sha=extraction_prompt_sha256())
        return reading
    return read


def _handed_over(client) -> str:
    pid = _new(client)
    client.post(f"/api/paper-projects/{pid}/write", json={"section_id": "sec-2"})
    assert client.post(f"/api/paper-projects/{pid}/make-draft").status_code == 200
    return pid


def test_a_paper_never_handed_over_has_no_reading_state_and_cannot_be_read(lab):
    client = _client()
    pid = _new(client)
    assert client.get(f"/api/paper-projects/{pid}").json()["handoff_read"] is None
    r = client.post(f"/api/paper-projects/{pid}/read-draft")
    assert r.status_code == 400 and "Hand the paper to the Agents page first" in r.json()["detail"]


def test_reading_is_one_call_on_a_post_and_a_second_click_calls_nothing(lab):
    client = _client(_llm("Looped models are robust [S1].", [QUOTE]))
    pid = _handed_over(client)
    calls: list = []
    client.app.state.read_paper_override = _reader(calls)
    assert client.get(f"/api/paper-projects/{pid}").json()["handoff_read"] is False
    assert client.get(f"/api/paper-projects/{pid}/read-draft").status_code == 405
    assert calls == []
    body = client.post(f"/api/paper-projects/{pid}/read-draft").json()
    assert (body["read"], body["model_calls"], body["concepts"], body["claims"]) == (True, 1, 2, 1)
    assert body["project"]["handoff_read"] is True
    again = client.post(f"/api/paper-projects/{pid}/read-draft").json()
    assert again["model_calls"] == 0 and calls == [f"paperwriter:{pid}"]


def test_reading_needs_a_model_and_says_so(lab, monkeypatch):
    client = _client(_llm("Looped models are robust [S1].", [QUOTE]))
    pid = _handed_over(client)
    monkeypatch.setattr("research_companion.lab_api._llm_provider_configured", lambda: False)
    client2 = _client(_llm("x", []))
    r = client2.post(f"/api/paper-projects/{pid}/read-draft")
    assert r.status_code == 409 and "No model is set up" in r.json()["detail"]


def test_a_reading_that_fails_or_saves_nothing_is_not_reported_as_read(lab):
    client = _client(_llm("Looped models are robust [S1].", [QUOTE]))
    pid = _handed_over(client)

    def broken(paper_id):
        raise ConnectionError("provider is down")

    client.app.state.read_paper_override = broken
    r = client.post(f"/api/paper-projects/{pid}/read-draft")
    assert r.status_code == 502 and "provider is down" in r.json()["detail"]
    client.app.state.read_paper_override = lambda paper_id: {"concepts": [{"name": "x"}]}   # saves nothing
    r = client.post(f"/api/paper-projects/{pid}/read-draft")
    assert r.status_code == 502 and "no reading was saved" in r.json()["detail"]
    assert client.get(f"/api/paper-projects/{pid}").json()["handoff_read"] is False


def test_handing_over_a_changed_paper_removes_the_reading_of_the_old_text(lab):
    client = _client(_llm("Looped models are robust [S1].", [QUOTE]))
    pid = _handed_over(client)
    client.app.state.read_paper_override = _reader([])
    client.post(f"/api/paper-projects/{pid}/read-draft")
    # Handed over again unchanged: the reading still belongs to this text.
    same = client.post(f"/api/paper-projects/{pid}/make-draft").json()
    assert same["reading_dropped"] is False and same["project"]["handoff_read"] is True
    client.post(f"/api/paper-projects/{pid}/section-text",
                json={"section_id": "sec-2", "text": "Looped models are robust [S1]. A new sentence."})
    changed = client.post(f"/api/paper-projects/{pid}/make-draft").json()
    assert changed["reading_dropped"] is True and changed["project"]["handoff_read"] is False


# -- the command line: fix, review, answer, make-draft -----------------------------

BAD = "Looped models are robust [S1]. We saw 99.99."
GOOD = "Looped models are robust to more loops at test time [S1]."


def _cli_written(capsys, tmp_path, monkeypatch, text=BAD) -> str:
    pid = _cli_new(capsys, tmp_path)
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", _llm(text, [QUOTE]))
    assert cli.main(["paper", "write", pid, "--section", "sec-2", "--yes"]) == 0
    capsys.readouterr()
    return pid


def _refuse(monkeypatch):
    def refuse(prompt):
        raise AssertionError("a model was called")
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", refuse)


def test_fix_from_the_command_line_spends_nothing_without_yes(lab, capsys, tmp_path, monkeypatch):
    pid = _cli_written(capsys, tmp_path, monkeypatch)
    _refuse(monkeypatch)
    assert cli.main(["paper", "fix", pid]) == 0
    out = capsys.readouterr().out
    assert "1 section has a problem the check found, one model call each: 1 model call." in out
    assert "sec-2  Introduction (1 problem)" in out
    assert "Nothing was changed and no model was called." in out
    assert cli.main(["paper", "fix", pid, "--section", "sec-1", "--yes"]) == 1
    assert "has no problem the check found" in capsys.readouterr().err


def test_fix_from_the_command_line_keeps_a_revision_only_when_it_has_fewer_problems(
        lab, capsys, tmp_path, monkeypatch):
    pid = _cli_written(capsys, tmp_path, monkeypatch)
    # A revision with as many problems is not kept, and the line says so.
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm",
                        _llm("Looped models are robust [S1]. We saw 77.77.", [QUOTE]))
    assert cli.main(["paper", "fix", pid, "--yes"]) == 0
    out = capsys.readouterr().out
    assert "Introduction: not kept. The revision had 1 problem, the text it would replace had 1." in out
    assert "0 of 1 revisions were kept." in out
    assert "99.99" in project.load_project(pid)["sections"]["sec-2"]["text"]

    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", _llm(GOOD, [QUOTE]))
    assert cli.main(["paper", "fix", pid, "--yes"]) == 0
    out = capsys.readouterr().out
    assert "Introduction: kept. Problems the check found: 1 before, 0 after." in out
    assert "1 of 1 revisions were kept." in out
    _refuse(monkeypatch)
    assert cli.main(["paper", "fix", pid, "--yes"]) == 0
    assert "No written section has a problem the check found." in capsys.readouterr().out


def _review_answer(*concerns):
    return lambda prompt: json.dumps({"concerns": list(concerns)})


CONCERN = {"section": "Introduction", "severity": "major", "concern": "Robust to what?",
           "suggestion": "Name the change.", "quote": "Looped models are robust to more loops"}
LOOSE = {"section": "Introduction", "severity": "minor", "concern": "No baseline is named.",
         "suggestion": "", "quote": "words that are not in the paper"}


def test_the_reviewers_read_from_the_command_line_checks_each_quote(lab, capsys, tmp_path, monkeypatch):
    pid = _cli_new(capsys, tmp_path)
    _refuse(monkeypatch)
    assert cli.main(["paper", "review", pid, "--yes"]) == 1
    assert "nothing to review" in capsys.readouterr().err

    pid = _cli_written(capsys, tmp_path, monkeypatch, GOOD)
    _refuse(monkeypatch)
    assert cli.main(["paper", "review", pid]) == 0
    out = capsys.readouterr().out
    assert "1 written section would be read with 1 model call." in out
    assert "No model was called." in out

    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", _review_answer(CONCERN, LOOSE))
    assert cli.main(["paper", "review", pid, "--yes"]) == 0
    out = capsys.readouterr().out
    assert "2 concerns from one model's read of 1 section." in out
    assert "The words quoted were found in the paper for 1 of 2." in out
    assert "[major] Introduction: Robust to what?" in out
    assert 'quoted: "Looped models are robust to more loops"' in out
    assert "quote not found in the paper" in out
    assert "A model's opinion, not a check." in out

    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", lambda prompt: "not json")
    assert cli.main(["paper", "review", pid, "--yes"]) == 1
    assert "could not be read as a review" in capsys.readouterr().err
    assert len(project.load_project(pid)["review"]["concerns"]) == 2


def test_answering_the_reviewer_from_the_command_line_counts_what_it_leaves_out(
        lab, capsys, tmp_path, monkeypatch):
    pid = _cli_written(capsys, tmp_path, monkeypatch, GOOD)
    _refuse(monkeypatch)
    assert cli.main(["paper", "answer", pid]) == 1
    assert "has not been read by a reviewer yet" in capsys.readouterr().err

    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", _review_answer(CONCERN, LOOSE))
    assert cli.main(["paper", "review", pid, "--yes"]) == 0
    capsys.readouterr()
    _refuse(monkeypatch)
    assert cli.main(["paper", "answer", pid]) == 0
    out = capsys.readouterr().out
    assert "1 of 2 concerns can be answered, in 1 section, one model call each: 1 model call." in out
    assert "sec-2  Introduction (1 concern)" in out
    assert "1 left out: the words quoted are not in a written, ticked section." in out
    assert "Nothing was changed and no model was called." in out

    # A revision that adds a problem the check can see is not kept.
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm", _llm(BAD, [QUOTE]))
    assert cli.main(["paper", "answer", pid, "--yes"]) == 0
    out = capsys.readouterr().out
    assert "Introduction: not kept. The revision had 1 problem, the text it would replace had 0." in out
    assert project.load_project(pid)["sections"]["sec-2"]["text"] == GOOD

    # The clock has one-second steps; a real model call takes longer than a test does.
    monkeypatch.setattr(write, "_now", lambda: "2999-01-01T00:00:00Z")
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "llm",
                        _llm("Looped models keep their accuracy when loops are doubled at test time [S1].", [QUOTE]))
    assert cli.main(["paper", "answer", pid, "--yes"]) == 0
    out = capsys.readouterr().out
    assert "Introduction: kept. Problems the check found: 0 before, 0 after." in out
    assert "Whether the concern is answered was not checked" in out
    # The section changed, so the concern is no longer about its words.
    _refuse(monkeypatch)
    assert cli.main(["paper", "answer", pid, "--yes"]) == 0
    assert "No concern can be answered" in capsys.readouterr().out


def test_make_draft_from_the_command_line_sets_the_draft_and_says_what_it_replaced(
        lab, capsys, tmp_path, monkeypatch):
    pid = _cli_new(capsys, tmp_path)
    assert cli.main(["paper", "make-draft", pid]) == 1
    assert "No ticked section is written yet" in capsys.readouterr().err
    assert store.get_draft_paper_id() is None

    pid = _cli_written(capsys, tmp_path, monkeypatch, GOOD)
    _refuse(monkeypatch)
    store.set_draft_paper_id("arxiv:2")
    assert cli.main(["paper", "make-draft", pid]) == 0
    out = capsys.readouterr().out
    assert store.get_draft_paper_id() == f"paperwriter:{pid}"
    assert "1 of 9 ticked sections written" in out
    assert "It replaces the draft that was set: Adaptive Computation Time." in out
    assert "No model has read it" in out
    assert project.load_project(pid)["handoff"]["replaced"]["paper_id"] == "arxiv:2"
