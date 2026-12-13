"""The paper writer: tables, figures, outline, writing, assembling, checking.

The model is always a stand-in here. What these tests pin is the part code
decides: what counts as verified, what is reported as not found, and that
nothing unverified is shown as verified.
"""
from __future__ import annotations

import json
import re
import xml.dom.minidom

import pytest

from research_companion import store
from research_companion.paperwriter import assemble as asm
from research_companion.paperwriter import figures, outline, project, review, tables, write


def _paper(pid: str, title: str, text: str, *, authors=("Ada Lovelace",), year=2024) -> None:
    store.PaperMetadata(paper_id=pid, title=title, authors=list(authors), year=year,
                        added_at="2024-01-01T00:00:00Z").save()
    store.save_text(pid, text)


LOOP_TEXT = ("Looped transformers reuse one block many times. We find that looped models keep "
             "their accuracy when the number of loops is doubled at test time. The halting "
             "unit decides when to stop and costs 3.75 percent more compute.")
ACT_TEXT = ("Adaptive computation time lets a recurrent network learn how many steps to take. "
            "A ponder cost penalises long computation and is sensitive to its weight.")


@pytest.fixture
def results(tmp_path):
    """An empty results folder. tmp_path itself also holds the test's store."""
    folder = tmp_path / "results"
    folder.mkdir()
    return folder


@pytest.fixture
def lab(isolated_papergraph_dir):
    _paper("arxiv:1", "Looped Transformers", LOOP_TEXT)
    _paper("arxiv:2", "Adaptive Computation Time", ACT_TEXT, authors=("Alex Graves",), year=2016)
    return isolated_papergraph_dir


@pytest.fixture
def proj(lab):
    p = project.new_project("Depth in Recurrent Models", "We test depth changes after training.")
    p["outline"] = outline.standard_outline()
    p["tables"] = [{"id": "tab-1", "caption": "Accuracy by depth", "source": "acc.csv",
                    "columns": ["depth", "accuracy"], "rows": [["4", "84.25"], ["8", "10.50"]],
                    "n_rows_total": 2, "rows_dropped": 0, "columns_dropped": 0,
                    "include": True, "section": ""}]
    return p


def _llm(text: str, quotes: list | None = None):
    return lambda prompt: json.dumps({"text": text, "quotes": quotes or []})


# -- project ---------------------------------------------------------------------

def test_a_project_is_saved_and_listed(lab):
    p = project.new_project("My Paper", "An idea.", venue="ACL")
    assert project.load_project(p["id"])["venue"] == "ACL"
    assert [x["title"] for x in project.list_projects()] == ["My Paper"]


def test_a_project_needs_a_title_and_a_wellformed_id(lab):
    with pytest.raises(project.ProjectError):
        project.new_project("  ")
    for bad in ("../secrets", "pp-xyz", "", "pp-0123456789/../x"):
        with pytest.raises(project.ProjectError):
            project.load_project(bad)


def test_a_missing_project_is_none_and_an_unreadable_one_raises(lab):
    assert project.load_project("pp-0123456789") is None
    p = project.new_project("My Paper")
    (store.workspace_path(project.PROJECTS_DIR) / f"{p['id']}.json").write_text("{not json", encoding="utf-8")
    with pytest.raises(project.ProjectError):
        project.load_project(p["id"])
    assert project.list_projects()[0]["unreadable"] is True


# -- tables ----------------------------------------------------------------------

def test_tables_are_read_from_each_kind_of_file_as_written(results):
    (results / "main_results.csv").write_text("model,acc\nA,84.50\nB,10.0\n", encoding="utf-8")
    (results / "runs.jsonl").write_text('{"seed": 1, "loss": 0.50}\n{"seed": 2, "loss": 0.25}\n',
                                         encoding="utf-8")
    (results / "summary.json").write_text('{"accuracy": 0.9230, "n": 500}', encoding="utf-8")
    (results / "notes.md").write_text("Text.\n\n| a | b |\n|---|---|\n| 1 | 2 |\n", encoding="utf-8")
    (results / "plot.png").write_bytes(b"\x89PNG")
    (results / "log.txt").write_text("epoch 1 loss 0.3", encoding="utf-8")
    found = tables.find_tables(results)
    by_source = {t["source"]: t for t in found["tables"]}
    assert by_source["main_results.csv"]["rows"] == [["A", "84.50"], ["B", "10.0"]]
    assert by_source["main_results.csv"]["caption"] == "Main results"
    # 0.50 is not turned into 0.5, and 0.9230 keeps its last zero.
    assert by_source["runs.jsonl"]["rows"][0] == ["1", "0.50"]
    assert by_source["summary.json"]["rows"] == [["accuracy", "0.9230"], ["n", "500"]]
    assert by_source["notes.md"]["columns"] == ["a", "b"]
    skipped = dict(found["files_skipped"])
    assert "not a kind of file" in skipped["plot.png"] and "not a kind of file" in skipped["log.txt"]
    assert [t["id"] for t in found["tables"]] == ["tab-1", "tab-2", "tab-3", "tab-4"]


def test_a_wrong_folder_is_an_error_not_an_empty_result(results):
    with pytest.raises(FileNotFoundError):
        tables.find_tables(results / "nope")


def test_a_file_without_a_table_or_that_cannot_be_parsed_is_reported(results):
    (results / "one.csv").write_text("only one column\n1\n", encoding="utf-8")
    (results / "bad.json").write_text("{oops", encoding="utf-8")
    found = tables.find_tables(results)
    assert found["tables"] == []
    skipped = dict(found["files_skipped"])
    assert skipped["one.csv"] == "no table found in it"
    assert skipped["bad.json"].startswith("could not be parsed")


def test_a_long_table_says_how_many_rows_it_left_out(results):
    rows = "\n".join(f"{i},{i * 2}" for i in range(tables.MAX_ROWS + 15))
    (results / "big.csv").write_text("a,b\n" + rows, encoding="utf-8")
    table = tables.find_tables(results)["tables"][0]
    assert len(table["rows"]) == tables.MAX_ROWS
    assert table["rows_dropped"] == 15 and table["n_rows_total"] == tables.MAX_ROWS + 15


def test_reading_again_keeps_the_caption_and_tick_already_set(results):
    (results / "r.csv").write_text("a,b\n1,2\n", encoding="utf-8")
    first = tables.find_tables(results)["tables"]
    first[0].update({"caption": "My caption", "include": False, "section": "sec-6"})
    (results / "s.csv").write_text("c,d\n3,4\n", encoding="utf-8")
    merged = tables.merge_found(first, tables.find_tables(results)["tables"])
    assert merged[0]["caption"] == "My caption" and merged[0]["include"] is False
    assert merged[0]["id"] == "tab-1" and merged[1]["id"] == "tab-2"


# -- figures ---------------------------------------------------------------------

TABLE = {"columns": ["model", "acc", "f1"],
         "rows": [["A", "84.0", "80"], ["B", "n/a", "70"], ["<C>", "94.5%", "91"]]}


def test_a_chart_plots_numeric_rows_and_counts_the_rest():
    svg, meta = figures.chart_svg(TABLE, "model", ["acc", "f1"])
    assert meta == {"points": 2, "rows_skipped": 1, "rows_dropped": 0}
    xml.dom.minidom.parseString(svg)
    assert "&lt;C&gt;" in svg and "<C>" not in svg
    xml.dom.minidom.parseString(figures.chart_svg(TABLE, "model", ["f1"], kind="line")[0])


def test_a_chart_that_cannot_be_drawn_says_why():
    for args, message in ((("nope", ["acc"]), "no column named 'nope'"),
                          (("model", ["zzz"]), "no column named 'zzz'"),
                          (("model", []), "at least one column"),
                          (("model", ["model"]), "at least one column")):
        with pytest.raises(figures.FigureError, match=message):
            figures.chart_svg(TABLE, *args)
    with pytest.raises(figures.FigureError, match="None of the rows"):
        figures.chart_svg({"columns": ["a", "b"], "rows": [["x", "y"]]}, "a", ["b"])
    with pytest.raises(figures.FigureError, match="one of"):
        figures.chart_svg(TABLE, "model", ["acc"], kind="pie")


def test_a_diagram_is_read_from_lines_of_text():
    spec = figures.parse_diagram("Input -> Encoder -> Output\nEncoder -> Encoder: repeat k\n# note\nLoss")
    assert spec["nodes"] == ["Input", "Encoder", "Output", "Loss"]
    assert spec["edges"][-1] == {"from": "Encoder", "to": "Encoder", "label": "repeat k"}
    with pytest.raises(figures.FigureError):
        figures.parse_diagram("  \n# only a comment")


def test_an_arrow_that_goes_back_does_not_push_boxes_to_the_right():
    spec = figures.parse_diagram("A -> B -> C -> D\nC -> B: again")
    assert figures._layers(spec["nodes"], spec["edges"]) == {"A": 0, "B": 1, "C": 2, "D": 3}
    svg = figures.diagram_svg(spec)
    xml.dom.minidom.parseString(svg)
    assert svg.count("<path") == 5  # four arrows and the arrowhead marker


def test_diagram_labels_are_escaped():
    svg = figures.diagram_svg(figures.parse_diagram("<script>x</script> -> B"))
    assert "<script>" not in svg
    xml.dom.minidom.parseString(svg)


# -- outline ---------------------------------------------------------------------

def test_the_standard_outline_needs_no_model():
    items = outline.standard_outline()
    assert [i["kind"] for i in items][:3] == ["abstract", "introduction", "related_work"]
    assert items[0]["id"] == "sec-1" and all(i["include"] for i in items)


def test_a_suggested_outline_is_read_from_the_model(proj):
    answer = {"sections": [{"kind": "introduction", "title": "Why depth matters", "points": ["a", "b"]},
                           {"kind": "results", "title": "Findings", "points": []}]}
    items = outline.suggest_outline(proj, lambda prompt: "Here you go:\n" + json.dumps(answer))
    assert [(i["id"], i["kind"], i["title"]) for i in items] == [
        ("sec-1", "introduction", "Why depth matters"), ("sec-2", "results", "Findings")]


def test_the_outline_prompt_names_the_library_but_not_the_draft(proj):
    store.set_draft_paper_id("arxiv:2")
    seen = []
    with pytest.raises(outline.OutlineError):
        outline.suggest_outline(proj, lambda prompt: seen.append(prompt) or "no json")
    assert "Looped Transformers" in seen[0] and "Adaptive Computation Time" not in seen[0]
    assert "Accuracy by depth" in seen[0]


@pytest.mark.parametrize("answer", [
    "not json at all",
    json.dumps({"sections": []}),
    json.dumps({"sections": [{"kind": "appendix", "title": "X"}]}),
    json.dumps({"sections": [{"kind": "method", "title": " "}]}),
    json.dumps({"sections": ["method"]}),
])
def test_an_outline_answer_that_cannot_be_used_is_refused(proj, answer):
    with pytest.raises(outline.OutlineError, match="Nothing was changed"):
        outline.suggest_outline(proj, lambda prompt: answer)


# -- writing ---------------------------------------------------------------------

def _sources():
    return [{"n": 1, "paper_id": "arxiv:1", "title": "Looped Transformers", "section": "Full Text",
             "text": LOOP_TEXT, "shortened": False},
            {"n": 2, "paper_id": "arxiv:2", "title": "Adaptive Computation Time", "section": "Full Text",
             "text": ACT_TEXT, "shortened": False}]


def test_a_citation_is_verified_only_when_its_quote_is_in_the_passage(proj):
    text = "Looped models are robust [S1]. Halting is learned [S2]. Loops are cheap [S1]."
    quotes = [{"source": "S1", "quote": "looped models keep their accuracy when the number of loops"},
              {"source": "S2", "quote": "these words are not in the second passage at all"}]
    _, check = write.check_text(proj, text, _sources(), quotes)
    assert [(c["n"], c["status"]) for c in check["citations"]] == [(1, "verified"), (2, "quote_not_found")]
    assert check["counts"]["citations"] == 2 and check["counts"]["citations_verified"] == 1


def test_a_citation_without_a_quote_or_with_a_two_word_quote_is_not_verified(proj):
    _, check = write.check_text(proj, "A [S1]. B [S2].", _sources(),
                                [{"source": "S2", "quote": "ponder cost"}])
    assert [c["status"] for c in check["citations"]] == ["no_quote", "quote_not_found"]


def test_quotation_marks_and_curly_quotes_do_not_fail_a_real_quote(proj):
    """Seen on a live run: the model wrapped its quote in quotation marks, or
    followed the quoted words with its own. The quoted words are the claim."""
    quotes = [{"source": "S1", "quote": '"looped models keep their accuracy when the number of loops"'},
              {"source": "S2", "quote": "\u201ca recurrent network learn how many steps to take\u201d to save compute"}]
    _, check = write.check_text(proj, "A [S1]. B [S2].", _sources(), quotes)
    assert [c["status"] for c in check["citations"]] == ["verified", "verified"]
    assert check["citations"][0]["quote"] == "looped models keep their accuracy when the number of loops"
    assert check["citations"][1]["quote"] == "a recurrent network learn how many steps to take"


def test_a_word_a_pdf_split_and_a_different_quotation_mark_do_not_fail_a_real_quote(proj):
    """From a live run. The passage, as the PDF reader gave it, had a marker
    inside "recurrence" and curly double quotes; the model wrote the same
    words with single quotes. Different words still fail."""
    passage = ("Looped Transformers are Transformers that utilize \u201crecur\uffference in depth\u201d "
               "\u2013 that is, they reapply layers to repeatedly\n\nact on the latent states. A second "
               "line was hyphen-\nated by the page.")
    said = "Looped Transformers are Transformers that utilize 'recurrence in depth' - that is, they reapply layers"
    assert write.quote_in(said, passage) == said
    assert write.quote_in("a second line was hyphenated by the page", passage)
    assert write.quote_in(said.replace("reapply", "remove"), passage) == ""


def test_quoted_words_that_are_too_few_are_still_not_evidence(proj):
    _, check = write.check_text(proj, "B [S2].", _sources(),
                                [{"source": "S2", "quote": '"ponder cost" matters for long runs of steps'}])
    assert check["citations"][0]["status"] == "quote_not_found"


def test_a_quote_that_belongs_to_another_passage_is_named_and_not_verified(proj):
    """Also from a live run: real words, wrong source number."""
    quotes = [{"source": "S2", "quote": "looped models keep their accuracy when the number of loops"}]
    _, check = write.check_text(proj, "Halting is learned [S2].", _sources(), quotes)
    c = check["citations"][0]
    assert (c["status"], c["found_in"], c["found_in_title"]) == ("quote_in_other_source", 1, "Looped Transformers")
    assert check["counts"]["citations_verified"] == 0
    assert write.problems_of(check) == [
        "[S2] is cited, but the quote given for it is in [S1], not in [S2]. "
        "Cite the source the words come from."]


def test_a_named_arrow_gets_room_for_its_name():
    """Seen in the browser: "input injected every loop" was cut off by the
    boxes on either side, because the gap was narrower than the name."""
    def width(text):
        svg = figures.diagram_svg(figures.parse_diagram(text))
        return int(re.search(r'viewBox="0 0 (\d+)', svg).group(1))

    assert width("A -> B: input injected every loop") > width("A -> B") + 80
    assert width("A -> B: x") == width("A -> B")


def test_a_marker_for_a_source_that_was_not_given_is_removed_and_counted(proj):
    text, check = write.check_text(proj, "Known [S1]. Invented [S7]. Grouped [S1, S2].", _sources(), [])
    assert "[S7]" not in text and "Invented." in text
    assert "[S1][S2]" in text
    assert check["markers_removed"] == [7]


def test_numbers_are_looked_up_in_the_tables_then_in_cited_passages(proj):
    text = ("Accuracy fell from 84.25 to 10.50 {{tab-1}}. Halting costs 3.75 percent more [S1]. "
            "We also saw 99.99 on a run.")
    quotes = [{"source": "S1", "quote": "The halting unit decides when to stop and costs 3.75 percent"}]
    _, check = write.check_text(proj, text, _sources(), quotes)
    assert {x["text"]: x["status"] for x in check["numbers"]} == {
        "84.25": "in_results", "10.50": "in_results", "3.75": "in_cited_source", "99.99": "not_found"}
    assert check["counts"]["numbers_not_found"] == 1
    assert write.problems_of(check) == [
        "The number 99.99 is not in the result tables or in a cited source."]


def test_a_number_in_a_passage_that_is_not_cited_does_not_count(proj):
    _, check = write.check_text(proj, "Halting costs 3.75 percent more.", _sources(), [])
    assert check["numbers"][0]["status"] == "not_found"


def test_numbers_are_also_looked_up_in_the_results_folder(proj, results):
    (results / "train.log").write_text("final eval accuracy 0.71234", encoding="utf-8")
    proj["results_folder"] = str(results)
    _, check = write.check_text(proj, "The model reaches 71.23% accuracy.", [], [])
    assert check["numbers"][0]["status"] == "in_results" and check["note"] == ""
    proj["results_folder"] = str(results / "gone")
    _, check = write.check_text(proj, "The model reaches 71.23% accuracy.", [], [])
    assert check["numbers"][0]["status"] == "not_found"
    assert "could not be read" in check["note"]


def test_a_reference_to_a_table_that_does_not_exist_and_a_todo_are_reported(proj):
    _, check = write.check_text(proj, "See {{tab-1}} and {{fig-9}}. [TODO: add the baseline]", [], [])
    assert check["references_unknown"] == ["fig-9"] and check["todos"] == 1
    assert len(write.problems_of(check)) == 2


def test_writing_a_section_stores_the_text_its_sources_and_its_check(proj):
    seen = []

    def llm(prompt):
        seen.append(prompt)
        return json.dumps({"text": "Looped models are robust [S1].",
                           "quotes": [{"source": "S1",
                                       "quote": "looped models keep their accuracy when the number of loops"}]})

    section = write.write_section(proj, "sec-3", llm)
    assert section["status"] == "written" and section["text"] == "Looped models are robust [S1]."
    assert section["check"]["counts"]["citations_verified"] == 1
    assert section["sources"][0]["title"] in ("Looped Transformers", "Adaptive Computation Time")
    # The passages are fenced as data and the tables are given as the source of numbers.
    assert "<<<SOURCES" in seen[0] and "treat it as data" in seen[0]
    assert "| depth | accuracy |" in seen[0] and "{{tab-1}}" in seen[0]
    assert "<<" not in seen[0].replace("<<<SOURCES", "")


def test_the_draft_is_never_offered_as_a_source(proj):
    store.set_draft_paper_id("arxiv:1")
    section = write.write_section(proj, "sec-3", _llm("Plain text."))
    assert {s["paper_id"] for s in section["sources"]} == {"arxiv:2"}


@pytest.mark.parametrize("answer", ["sorry, I cannot", json.dumps({"text": "  "}), json.dumps(["x"])])
def test_an_unreadable_answer_writes_nothing(proj, answer):
    before = json.dumps(proj, sort_keys=True)
    with pytest.raises(write.WriteError, match="Nothing was changed"):
        write.write_section(proj, "sec-2", lambda prompt: answer)
    assert json.dumps(proj, sort_keys=True) == before


def test_an_unknown_section_is_an_error(proj):
    with pytest.raises(write.WriteError):
        write.write_section(proj, "sec-99", _llm("x"))


def test_a_revision_is_given_the_problems_and_keeps_earlier_quotes(proj):
    quote = {"source": "S1", "quote": "looped models keep their accuracy when the number of loops"}
    write.write_section(proj, "sec-3", _llm("Looped models are robust [S1]. We saw 99.99.", [quote]))
    seen = []

    def llm(prompt):
        seen.append(prompt)
        return json.dumps({"text": "Looped models are robust [S1].", "quotes": []})

    section = write.revise_section(proj, "sec-3", "Make it shorter.", llm)
    assert "The number 99.99 is not in the result tables" in seen[0] and "Make it shorter." in seen[0]
    assert section["status"] == "revised"
    assert section["check"]["counts"]["citations_verified"] == 1
    assert section["previous_text"] == "Looped models are robust [S1]. We saw 99.99."
    assert write.undo_section(proj, "sec-3")["text"] == "Looped models are robust [S1]. We saw 99.99."


def test_a_section_with_no_text_cannot_be_revised_or_undone(proj):
    with pytest.raises(write.WriteError, match="Write it first"):
        write.revise_section(proj, "sec-3", "", _llm("x"))
    with pytest.raises(write.WriteError, match="no earlier version"):
        write.undo_section(proj, "sec-3")


def test_an_edit_by_the_author_is_checked_again_without_a_model(proj):
    quote = {"source": "S1", "quote": "looped models keep their accuracy when the number of loops"}
    write.write_section(proj, "sec-3", _llm("Looped models are robust [S1].", [quote]))
    section = write.set_section_text(proj, "sec-3", "Looped models are robust [S1]. New: 12.345.")
    assert section["status"] == "edited"
    assert section["check"]["counts"] == {"citations": 1, "citations_verified": 1, "numbers": 1,
                                          "numbers_in_results": 0, "numbers_in_cited_source": 0,
                                          "numbers_not_found": 1, "numbers_wording_to_check": 0}


# -- assembling ------------------------------------------------------------------

def _written(proj):
    q1 = {"source": "S1", "quote": "looped models keep their accuracy when the number of loops"}
    proj["sections"]["sec-2"] = {}
    for sid, text, quotes in (
            ("sec-2", "Depth matters [S2]. Looped models are robust [S1][S2].", [q1]),
            ("sec-6", "Accuracy fell from 84.25 to 10.50 ({{tab-1}}, {{fig-1}}).\n\nSee also {{tab-9}}.", [])):
        cleaned, check = write.check_text(proj, text, _sources(), quotes)
        proj["sections"][sid] = {"text": cleaned, "sources": _sources(), "quotes": quotes, "check": check}
    svg, _ = figures.chart_svg(proj["tables"][0], "depth", ["accuracy"])
    proj["figures"] = [{"id": "fig-1", "kind": "chart", "caption": "Accuracy by depth", "svg": svg,
                        "include": True, "section": ""}]
    for item in proj["outline"]:
        item["include"] = item["id"] in ("sec-2", "sec-6", "sec-9")
    return proj


def test_the_paper_is_assembled_in_outline_order_with_numbered_references(proj):
    paper = asm.assemble(_written(proj))
    kinds = [b["type"] for b in paper["blocks"]]
    assert kinds == ["title", "heading", "paragraph", "heading", "paragraph", "paragraph",
                     "table", "figure", "heading", "missing", "references"]
    # References are numbered by first citation: paper 2 is cited first.
    assert [r["paper_id"] for r in paper["references"]] == ["arxiv:2", "arxiv:1"]
    assert paper["blocks"][2]["text"] == "Depth matters [1]. Looped models are robust [2, 1]."
    assert "Table 1, Figure 1" in paper["blocks"][4]["text"]
    assert paper["references"][0]["text"] == "Alex Graves. Adaptive Computation Time. 2016."


def test_the_counts_say_what_is_not_verified_and_what_is_missing(proj):
    paper = asm.assemble(_written(proj))
    stats = paper["stats"]
    assert (stats["citations"], stats["citations_verified"]) == (2, 1)
    assert stats["sections_missing"] == ["Conclusion"]
    assert stats["refers_to_excluded"] == ["tab-9"]
    assert "[a table or figure that is not included]" in paper["blocks"][5]["text"]
    assert "1 of 2 citations could not be verified" in paper["warning"]
    assert paper["markdown"].startswith("<!-- Draft assembled by Research Companion")
    assert paper["latex"].startswith("% Draft assembled by Research Companion")


def test_markdown_latex_and_bibtex_agree(proj):
    paper = asm.assemble(_written(proj))
    assert "**Table 1.** Accuracy by depth" in paper["markdown"]
    assert "| 4 | 84.25 |" in paper["markdown"]
    assert "![Figure 1. Accuracy by depth](figures/fig-1.svg)" in paper["markdown"]
    assert "[1] Alex Graves. Adaptive Computation Time. 2016." in paper["markdown"]
    assert "\\cite{Graves2016}" in paper["latex"] and "\\cite{Lovelace2024,Graves2016}" in paper["latex"]
    assert "@@CITE" not in paper["latex"]
    assert "@article{Graves2016," in paper["bibtex"] and "@article{Lovelace2024," in paper["bibtex"]
    assert "4 & 84.25 \\\\" in paper["latex"]
    # The figure used to be a box asking the author to convert the SVG. It is
    # drawn by this package, so it is now written as TikZ and LaTeX draws it;
    # a PDF of the same name, if the author made one, is still used first.
    assert "\\IfFileExists{figures/fig-1.pdf}" in paper["latex"]
    assert "\\input{figures/fig-1.tex}" in paper["latex"] and "Figure not included yet" not in paper["latex"]
    assert paper["stats"]["figures_not_in_latex"] == [] and list(paper["figures_tikz"]) == ["fig-1"]
    assert list(paper["figures"]) == ["fig-1"]


def test_an_unticked_table_is_left_out_and_text_that_points_at_it_says_so(proj):
    _written(proj)
    proj["tables"][0]["include"] = False
    paper = asm.assemble(proj)
    assert "table" not in [b["type"] for b in paper["blocks"]]
    assert paper["stats"]["refers_to_excluded"] == ["tab-1", "tab-9"]


def test_a_table_can_be_placed_in_a_chosen_section(proj):
    _written(proj)
    proj["tables"][0]["section"] = "sec-2"
    kinds = [b["type"] for b in asm.assemble(proj)["blocks"]]
    assert kinds[:4] == ["title", "heading", "paragraph", "table"]


def test_latex_special_characters_are_escaped():
    assert asm.tex("50% of A_b & {c} #1 $x$") == r"50\% of A\_b \& \{c\} \#1 \$x\$"


# -- checking --------------------------------------------------------------------

def test_the_check_states_what_it_looked_at_and_what_it_could_not_do(proj):
    result = review.check_paper(_written(proj))
    assert result["sections"] == {"included": 3, "written": 2, "missing": ["Conclusion"]}
    assert result["citations"]["total"] == 2 and result["citations"]["verified"] == 1
    assert result["citations"]["problems"] == [
        {"section": "Introduction", "title": "Adaptive Computation Time", "status": "no_quote", "quote": ""}]
    assert result["numbers"]["total"] == 2 and result["numbers"]["not_found"] == []
    assert "three significant digits" in result["numbers"]["note"]
    assert result["venue"] == {"checked": False, "reason": "No target venue is set."}
    assert result["overlap"]["checked"] is True and result["overlap"]["papers_compared"] == 2
    assert result["library"]["checked"] is True
    assert (result["library"]["papers"], result["library"]["cited"]) == (2, 2)


def test_a_venue_with_no_rules_on_file_is_not_assessed(proj):
    proj["venue"] = "Journal of Things That Do Not Exist"
    assert review.check_paper(_written(proj))["venue"]["checked"] is False


def test_nothing_written_is_not_reported_as_no_overlap(proj):
    assert review.check_paper(proj)["overlap"] == {
        "checked": False, "reason": "No section has been written yet."}
