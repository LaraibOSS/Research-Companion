"""The literature step of the paper writer: several catalogue searches merged
into one list, and found papers cited from their abstracts only.

What is pinned here is the honesty of it: a failed search is listed as failed,
a found paper is never treated as read, and a citation to one says it rests on
an abstract everywhere it is shown.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from research_companion import store
from research_companion.agents.bus import Bus
from research_companion.discover import DiscoveredPaper
from research_companion.lab_api import create_lab_app
from research_companion.paperwriter import assemble as asm
from research_companion.paperwriter import literature, outline, project, review, write

ABSTRACT = ("We study weight tying across depth in transformers and show that a looped model "
            "matches a deeper untied model on algorithmic tasks while using a fraction of the "
            "parameters, and we characterise when the tied model fails to converge.")
QUOTE = "a looped model matches a deeper untied model on algorithmic tasks"


def _found(title, *, arxiv=None, doi=None, abstract=ABSTRACT, cites=5, year=2023, authors=("Grace Hopper",)):
    return DiscoveredPaper(title=title, authors=list(authors), year=year, citation_count=cites,
                           arxiv_id=arxiv, doi=doi, s2_id=None, url="https://example.org/p",
                           abstract=abstract, source="search", venue="NeurIPS")


@pytest.fixture
def lab(isolated_papergraph_dir):
    store.PaperMetadata(paper_id="arxiv:2301.00001", title="Looped Transformers", authors=["Ada Lovelace"],
                        year=2024, added_at="2024-01-01T00:00:00Z").save()
    store.save_text("arxiv:2301.00001", "Looped transformers reuse one block many times. "
                    "Accuracy rises with the number of loops until it saturates.")
    return isolated_papergraph_dir


@pytest.fixture
def proj(lab):
    p = project.new_project("Weight tying across depth", "We tie weights across depth and measure accuracy.")
    p["outline"] = outline.standard_outline()
    project.save_project(p)
    return p


def _catalogue(by_query: dict):
    def search(query, *, limit=15):
        hit = by_query[query]
        if isinstance(hit, Exception):
            raise hit
        return hit
    return search


# -- searches ---------------------------------------------------------------

def test_the_searches_are_read_off_the_title_and_the_outline_with_no_model(proj):
    proj["outline"][2]["kind"] = "related_work"
    proj["outline"][2]["points"] = ["universal transformers", "universal transformers", "  "]
    queries = literature.default_queries(proj)
    assert queries[0] == "Weight tying across depth"
    assert queries.count("universal transformers") == 1
    assert len(queries) <= literature.MAX_QUERIES


def test_a_paper_found_by_two_searches_is_listed_once_and_first(proj):
    both = _found("Universal Transformers", arxiv="1807.03819", cites=3)
    once = _found("Deep Equilibrium Models", arxiv="1909.01377", cites=900)
    lit = literature.search(proj, ["tying", "looping"], search_fn=_catalogue(
        {"tying": [both, once], "looping": [_found("Universal Transformers", arxiv="1807.03819", cites=3)]}))
    assert [c["title"] for c in lit["candidates"]] == ["Universal Transformers", "Deep Equilibrium Models"]
    assert lit["candidates"][0]["found_by"] == ["tying", "looping"]
    assert lit["found"] == 2


def test_a_search_that_failed_is_listed_as_failed_beside_the_one_that_worked(proj):
    lit = literature.search(proj, ["tying", "looping"], search_fn=_catalogue(
        {"tying": [_found("Universal Transformers", arxiv="1807.03819")],
         "looping": RuntimeError("429 too many requests")}))
    assert [(r["query"], r["ok"]) for r in lit["runs"]] == [("tying", True), ("looping", False)]
    assert "429" in lit["runs"][1]["reason"]
    assert review.check_paper(proj)["found_papers"]["searches_failed"] == 1


def test_when_every_search_fails_nothing_is_stored_and_the_reason_is_given(proj):
    with pytest.raises(literature.LiteratureError, match="None of the searches could be run"):
        literature.search(proj, ["tying"], search_fn=_catalogue({"tying": RuntimeError("offline")}))
    assert "literature" not in proj


def test_a_paper_already_in_the_library_is_marked_and_cannot_be_used_from_its_abstract(proj):
    lit = literature.search(proj, ["tying"], search_fn=_catalogue({"tying": [
        _found("Looped Transformers", arxiv="2301.00001"),
        _found("looped  transformers!", arxiv=None, doi="10.1/x")]}))
    assert [c["in_library"] for c in lit["candidates"]] == ["arxiv:2301.00001", "arxiv:2301.00001"]
    with pytest.raises(literature.LiteratureError, match="already in your library"):
        literature.set_used(proj, [lit["candidates"][0]["key"]])


def test_a_paper_with_no_abstract_cannot_be_used(proj):
    lit = literature.search(proj, ["tying"], search_fn=_catalogue(
        {"tying": [_found("Universal Transformers", arxiv="1807.03819", abstract="Short.")]}))
    assert lit["candidates"][0]["has_abstract"] is False
    with pytest.raises(literature.LiteratureError, match="no abstract"):
        literature.set_used(proj, [lit["candidates"][0]["key"]])


def test_searching_again_keeps_the_papers_already_chosen(proj):
    first = literature.search(proj, ["tying"], search_fn=_catalogue(
        {"tying": [_found("Universal Transformers", arxiv="1807.03819")]}))
    literature.set_used(proj, [first["candidates"][0]["key"]])
    again = literature.search(proj, ["other"], search_fn=_catalogue(
        {"other": [_found("Deep Equilibrium Models", arxiv="1909.01377")]}))
    kept = [c for c in again["candidates"] if c["use"]]
    assert [c["title"] for c in kept] == ["Universal Transformers"]
    assert kept[0]["found_by"] == []


# -- writing from an abstract -----------------------------------------------

def _use_one(proj):
    lit = literature.search(proj, ["tying"], search_fn=_catalogue(
        {"tying": [_found("Universal Transformers", arxiv="1807.03819")]}))
    literature.set_used(proj, [lit["candidates"][0]["key"]])
    return lit["candidates"][0]


def _write(proj, quote=QUOTE):
    sid = next(s["id"] for s in proj["outline"] if s["kind"] == "related_work")

    def llm(prompt):
        n = next(line for line in prompt.splitlines() if "Universal Transformers" in line and line.startswith("[S"))
        marker = n.split("]")[0] + "]"
        return json.dumps({"text": f"Weight tying across depth has been studied before {marker}.",
                           "quotes": [{"source": marker.strip("[]"), "quote": quote}]})
    write.write_section(proj, sid, llm)
    return sid


def test_a_found_paper_is_offered_as_its_abstract_and_labelled_so(proj):
    candidate = _use_one(proj)
    sources = write.retrieve_sources("weight tying looped transformers depth", k=5,
                                     extra_units=literature.abstract_units(proj))
    found = next(s for s in sources if s["paper_id"] == literature.found_id(candidate))
    assert found["basis"] == "abstract"
    assert found["section"] == literature.ABSTRACT_SECTION
    assert all(s["basis"] == "text" for s in sources if s is not found)


def test_a_quote_from_the_abstract_verifies_and_the_citation_says_abstract(proj):
    _use_one(proj)
    sid = _write(proj)
    citation = proj["sections"][sid]["check"]["citations"][0]
    assert (citation["status"], citation["basis"]) == ("verified", "abstract")


def test_a_quote_that_is_not_in_the_abstract_is_not_verified(proj):
    _use_one(proj)
    sid = _write(proj, quote="tied transformers always beat untied ones on every task we tried")
    assert proj["sections"][sid]["check"]["citations"][0]["status"] == "quote_not_found"


def test_the_reference_list_carries_the_catalogue_record_and_says_abstract_only(proj):
    _use_one(proj)
    _write(proj)
    paper = asm.assemble(proj)
    ref = paper["references"][0]
    assert ref["text"] == "Grace Hopper. Universal Transformers. 2023."
    assert (ref["basis"], ref["in_library"]) == ("abstract", False)
    assert "title = {Universal Transformers}" in paper["bibtex"]
    assert paper["stats"]["citations_abstract_only"] == 1
    assert "1 of the citations rest on an abstract only; those papers were not read." in paper["warning"]


def test_a_paper_citing_only_the_library_says_nothing_about_abstracts(proj):
    assert "abstract only" not in asm.assemble(proj)["warning"]


def test_the_check_counts_found_papers_in_use_and_names_the_ones_not_cited(proj):
    lit = literature.search(proj, ["tying"], search_fn=_catalogue({"tying": [
        _found("Universal Transformers", arxiv="1807.03819"),
        _found("Deep Equilibrium Models", arxiv="1909.01377")]}))
    literature.set_used(proj, [c["key"] for c in lit["candidates"]])
    _write(proj)
    found = review.check_paper(proj)
    assert found["found_papers"] == {"checked": True, "in_use": 2, "cited": 1,
                                     "not_cited": ["Deep Equilibrium Models"],
                                     "searches": 1, "searches_failed": 0}
    assert found["citations"]["abstract_only"] == 1
    assert found["citations"]["abstract_only_papers"] == ["Universal Transformers"]


def test_with_no_search_run_the_check_says_so_instead_of_reporting_none(proj):
    assert review.check_paper(proj)["found_papers"] == {
        "checked": False, "reason": "No literature search has been run for this paper."}


# -- the Lab ----------------------------------------------------------------

def _client() -> TestClient:
    return TestClient(create_lab_app(Bus()))


def test_reading_the_literature_sends_nothing_and_offers_the_searches(proj, monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a read must not search")
    monkeypatch.setattr("research_companion.discover.search_topic_with_fallback", boom)
    body = _client().get(f"/api/paper-projects/{proj['id']}/literature").json()
    assert body["searched"] is False and body["candidates"] == []
    assert body["queries"][0] == "Weight tying across depth"


def test_the_lab_searches_chooses_and_reports_the_count_in_use(proj, monkeypatch):
    monkeypatch.setattr("research_companion.discover.search_topic_with_fallback",
                        lambda query, *, limit=15: [_found("Universal Transformers", arxiv="1807.03819")])
    client = _client()
    base = f"/api/paper-projects/{proj['id']}/literature"
    found = client.post(f"{base}/search", json={"queries": ["weight tying"]}).json()
    key = found["literature"]["candidates"][0]["key"]
    assert found["project"]["found_in_use"] == 0 and "literature" not in found["project"]
    used = client.post(f"{base}/use", json={"keys": [key]}).json()
    assert used["project"]["found_in_use"] == 1
    assert client.post(f"{base}/use", json={"keys": ["nope"]}).status_code == 400
    assert client.post(f"{base}/search", json={"queries": ["  "]}).status_code == 400


def test_a_search_is_never_run_on_a_get(proj):
    client = _client()
    assert client.get(f"/api/paper-projects/{proj['id']}/literature/search").status_code == 405


def test_papers_keep_the_catalogues_order_not_the_order_of_their_citations(proj):
    lit = literature.search(proj, ["tying"], search_fn=_catalogue({"tying": [
        _found("Close To The Words", arxiv="2401.00001", cites=2),
        _found("Famous But Elsewhere", arxiv="2401.00002", cites=5000)]}))
    assert [c["title"] for c in lit["candidates"]] == ["Close To The Words", "Famous But Elsewhere"]


def test_a_paper_holding_more_of_the_searchs_words_comes_before_one_the_catalogue_put_first(proj):
    # Seen on a live search for looped transformers: a time-series survey came first.
    lit = literature.search(proj, ["looped transformers weight tying"], search_fn=_catalogue(
        {"looped transformers weight tying": [
            _found("Transformers in Time Series: A Survey", arxiv="2202.07125",
                   abstract="We review transformer models for forecasting and anomaly detection in "
                            "series data, covering architectures, applications and open problems in the field."),
            _found("On the Power of Looped Transformers", arxiv="2502.17416")]}))
    assert [c["title"] for c in lit["candidates"]] == [
        "On the Power of Looped Transformers", "Transformers in Time Series: A Survey"]
    assert lit["candidates"][0]["match"] > lit["candidates"][1]["match"]


def test_the_standard_outlines_stock_points_are_not_offered_as_searches(proj):
    # Seen in the browser: "The closest prior work and how this paper differs."
    # was offered as a search. It describes any paper's section, not this paper.
    assert literature.default_queries(proj) == ["Weight tying across depth"]


def test_the_command_line_check_also_says_which_citations_rest_on_an_abstract(proj, capsys):
    from research_companion import cli

    lit = literature.search(proj, ["tying"], search_fn=_catalogue({"tying": [
        _found("Universal Transformers", arxiv="1807.03819"),
        _found("Deep Equilibrium Models", arxiv="1909.01377")]}))
    literature.set_used(proj, [c["key"] for c in lit["candidates"]])
    _write(proj)
    project.save_project(proj)
    assert cli.main(["paper", "check", proj["id"]]) == 0
    out = capsys.readouterr().out
    assert "Citations: 1 of 1 verified." in out
    assert ("1 of the citations rest on an abstract only; those papers were not read: "
            "Universal Transformers") in out
    assert "Found papers: 1 of 2 in use are cited; 0 of 1 searches could not be run." in out
    assert "in use, not cited: Deep Equilibrium Models" in out


def test_the_command_line_check_says_nothing_about_found_papers_when_none_is_in_use(proj, capsys):
    from research_companion import cli

    project.save_project(proj)
    assert cli.main(["paper", "check", proj["id"]]) == 0
    out = capsys.readouterr().out
    assert "abstract only" not in out and "Found papers" not in out


# -- the command line ---------------------------------------------------------
from research_companion import cli  # noqa: E402
from research_companion.paperwriter import cli as paper_cli  # noqa: E402


def test_the_command_line_searches_says_what_failed_and_lists_keys(proj, capsys, monkeypatch):
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "search_fn", _catalogue({
        "weight tying": [_found("Tied Weights", arxiv="2302.00002"),
                         _found("No Abstract Here", arxiv="2302.00003", abstract=""),
                         _found("Looped Transformers", arxiv="2301.00001")],
        "depth": RuntimeError("catalogue down"),
    }))
    assert cli.main(["paper", "find", proj["id"], "--query", "weight tying", "--query", "depth"]) == 0
    out = capsys.readouterr().out
    assert "2 searches of the public catalogues. Free; only the words of each search are sent." in out
    assert "weight tying: 3 found" in out
    # A search that failed is not shown as one that found nothing.
    assert "depth: could not be run (RuntimeError: catalogue down)" in out
    assert "1 of 2 searches ran. 3 papers found, 3 kept." in out
    assert "Tied Weights (2023): not in use" in out
    assert "No Abstract Here (2023): no abstract in the catalogue, cannot be cited from it" in out
    assert "Looped Transformers (2023): already in your library" in out
    assert "0 of 3 found papers in use." in out
    # Saved to the same project the Lab reads.
    saved = project.load_project(proj["id"])["literature"]
    assert [r["ok"] for r in saved["runs"]] == [True, False]


def test_the_command_line_does_not_save_when_every_search_failed(proj, capsys, monkeypatch):
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "search_fn",
                        _catalogue({"depth": RuntimeError("catalogue down")}))
    assert cli.main(["paper", "find", proj["id"], "--query", "depth"]) == 1
    assert "None of the searches could be run" in capsys.readouterr().err
    assert "literature" not in project.load_project(proj["id"])
    assert cli.main(["paper", "found", proj["id"]]) == 0
    assert "No literature search has been run for this paper." in capsys.readouterr().out


def test_the_command_line_searches_from_the_title_when_no_search_is_given(proj, capsys, monkeypatch):
    asked = []

    def search(query, *, limit=15):
        asked.append(query)
        return []

    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "search_fn", search)
    assert cli.main(["paper", "find", proj["id"]]) == 0
    assert asked == literature.default_queries(proj) and asked[0] == "Weight tying across depth"


def test_the_command_line_chooses_found_papers_and_refuses_what_cannot_be_cited(proj, capsys, monkeypatch):
    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "search_fn", _catalogue({
        "weight tying": [_found("Tied Weights", arxiv="2302.00002"),
                         _found("No Abstract Here", arxiv="2302.00003", abstract="")]}))
    cli.main(["paper", "find", proj["id"], "--query", "weight tying"])
    capsys.readouterr()
    keys = {c["title"]: c["key"] for c in project.load_project(proj["id"])["literature"]["candidates"]}
    assert cli.main(["paper", "use", proj["id"], keys["No Abstract Here"]]) == 1
    assert "cannot be cited from an abstract" in capsys.readouterr().err
    assert cli.main(["paper", "use", proj["id"]]) == 1
    assert "or give --none" in capsys.readouterr().err
    assert cli.main(["paper", "use", proj["id"], keys["Tied Weights"]]) == 0
    out = capsys.readouterr().out
    assert "1 found paper in use. Each is cited from its abstract only; it was not read" in out
    assert [c["title"] for c in literature.used(project.load_project(proj["id"]))] == ["Tied Weights"]
    assert cli.main(["paper", "found", proj["id"]]) == 0
    out = capsys.readouterr().out
    assert "Tied Weights (2023): in use, cited from its abstract only" in out and "1 of 2 found papers in use." in out
    assert cli.main(["paper", "found", proj["id"], "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["queries"] == ["weight tying"]
    assert cli.main(["paper", "use", proj["id"], "--none"]) == 0
    assert "0 found papers in use." in capsys.readouterr().out


# -- what the library's own papers cite ---------------------------------------

REFS_A = ("Body of the paper.\n\nReferences\n"
          "[1] Alex Graves. Adaptive computation time for recurrent neural networks. arXiv preprint arXiv:1603.08983, 2016.\n"
          "[2] Shaojie Bai, J. Zico Kolter, and Vladlen Koltun. Deep equilibrium models. In Advances in Neural Information Processing Systems, 2019.\n"
          "[3] Ada Lovelace. Looped Transformers. In International Conference on Machine Learning, 2024.\n")
REFS_B = ("Another body.\n\nReferences\n"
          "[1] Alex Graves. Adaptive computation time for recurrent neural networks. arXiv preprint arXiv:1603.08983, 2016.\n"
          "[2] Mostafa Dehghani, Stephan Gouws, and Oriol Vinyals. Universal transformers for sequence modelling tasks. In ICLR, 2019.\n"
          "[3] Ada Lovelace. Looped Transformers. In International Conference on Machine Learning, 2024.\n")
ACT = "Adaptive computation time for recurrent neural networks"


def _citing(paper_id, title, text):
    store.PaperMetadata(paper_id=paper_id, title=title, authors=["A. Author"], year=2025,
                        added_at="2025-01-01T00:00:00Z").save()
    store.save_text(paper_id, text)


def test_the_papers_two_library_papers_both_cite_are_listed_with_how_many_cite_them(lab):
    _citing("arxiv:2501.00001", "First Citing Paper", REFS_A)
    _citing("arxiv:2501.00002", "Second Citing Paper", REFS_B)
    got = literature.cited_by_library()
    # Cited by both, and not in the library. "Looped Transformers" is cited by
    # both too, but it is in the library, so its own text is the one to cite.
    assert got["titles"] == [{"title": ACT, "papers": 2}]
    assert got["papers_read"] == 2 and got["papers_without_a_list"] == 1
    # One paper citing something is not a pattern: nothing is listed from it alone.
    assert literature.cited_by_library(withheld=["arxiv:2501.00002"])["titles"] == []


def test_a_cited_title_is_looked_up_and_only_the_paper_with_that_title_is_kept(proj):
    _citing("arxiv:2501.00001", "First Citing Paper", REFS_A)
    _citing("arxiv:2501.00002", "Second Citing Paper", REFS_B)
    cited = literature.cited_by_library()["titles"]
    lit = literature.search(proj, ["tying"], cited=cited, search_fn=_catalogue({
        "tying": [_found("Weight Tying Survey", arxiv="2201.00001")],
        ACT: [_found("Adaptive Computation in Vision", arxiv="2101.00001"),
              _found("Adaptive Computation Time for Recurrent Neural Networks", arxiv="1603.08983")]}))
    first = lit["candidates"][0]
    assert first["title"] == "Adaptive Computation Time for Recurrent Neural Networks"
    assert first["cited_by_library"] == 2 and first["found_by"] == []
    # The other paper the catalogue returned for that title was not asked for.
    assert [c["title"] for c in lit["candidates"]] == [first["title"], "Weight Tying Survey"]
    assert lit["candidates"][1]["cited_by_library"] == 0
    assert lit["lookups"] == {"asked": 1, "found": 1, "failed": 0, "not_found": []}
    # It is still a catalogue record: cited from its abstract only, like any found paper.
    literature.set_used(proj, [first["key"]])
    assert literature.abstract_units(proj)[0]["basis"] == "abstract"


def test_a_lookup_that_failed_or_found_no_such_title_is_said_not_hidden(proj):
    lit = literature.search(proj, ["tying"], cited=[{"title": ACT, "papers": 2}, {"title": "Deep equilibrium models", "papers": 2}],
                            search_fn=_catalogue({"tying": [_found("Weight Tying Survey", arxiv="2201.00001")],
                                                  ACT: RuntimeError("catalogue down"),
                                                  "Deep equilibrium models": [_found("Equilibrium Propagation", arxiv="1602.05179")]}))
    assert lit["lookups"] == {"asked": 2, "found": 0, "failed": 1, "not_found": ["Deep equilibrium models"]}
    assert [c["title"] for c in lit["candidates"]] == ["Weight Tying Survey"]


def test_lookups_alone_are_enough_to_search_and_all_failing_is_an_error(proj):
    cited = [{"title": ACT, "papers": 3}]
    lit = literature.search(proj, [], cited=cited, search_fn=_catalogue(
        {ACT: [_found("Adaptive Computation Time for Recurrent Neural Networks", arxiv="1603.08983")]}))
    assert lit["found"] == 1 and lit["runs"] == []
    with pytest.raises(literature.LiteratureError, match="could be run"):
        literature.search(proj, [], cited=cited, search_fn=_catalogue({ACT: RuntimeError("down")}))


def test_the_lab_offers_the_library_cited_titles_on_a_read_and_looks_them_up_only_when_asked(proj, monkeypatch):
    _citing("arxiv:2501.00001", "First Citing Paper", REFS_A)
    _citing("arxiv:2501.00002", "Second Citing Paper", REFS_B)
    asked = []

    def search(query, *, limit=15):
        asked.append(query)
        return [_found("Adaptive Computation Time for Recurrent Neural Networks", arxiv="1603.08983")]

    monkeypatch.setattr("research_companion.discover.search_topic_with_fallback", search)
    # Titles are asked of the quick catalogue first; it is stood in for too, so
    # the test never reaches a real catalogue.
    monkeypatch.setattr("research_companion.discover.search_topic_openalex", lambda query, *, limit=15, **_: [])
    client = _client()
    base = f"/api/paper-projects/{proj['id']}/literature"
    # Reading says which titles would be sent, and sends nothing.
    assert client.get(base).json()["library_cites"]["titles"] == [{"title": ACT, "papers": 2}]
    assert asked == []
    client.post(f"{base}/search", json={"queries": ["weight tying"]})
    assert asked == ["weight tying"], "not looked up unless the page asks"
    got = client.post(f"{base}/search", json={"queries": ["weight tying"], "cited": True}).json()["literature"]
    assert asked[1:] == ["weight tying", ACT]
    assert got["lookups"]["found"] == 1 and got["candidates"][0]["cited_by_library"] == 2


def test_the_find_command_looks_up_what_the_library_cites_and_says_so(proj, capsys, monkeypatch):
    _citing("arxiv:2501.00001", "First Citing Paper", REFS_A)
    _citing("arxiv:2501.00002", "Second Citing Paper", REFS_B)
    asked = []

    def search(query, *, limit=15):
        asked.append(query)
        return [_found("Adaptive Computation Time for Recurrent Neural Networks", arxiv="1603.08983")]

    monkeypatch.setitem(paper_cli.PAPER_CONTEXT_OVERRIDES, "search_fn", search)
    assert cli.main(["paper", "find", proj["id"], "--query", "depth"]) == 0
    out = capsys.readouterr().out
    assert "1 more looked up by title" in out and "Skip them with --no-cited." in out
    assert ("1 of 1 papers your library cites were found by their title; 0 not found under that title, "
            "0 could not be looked up.") in out
    assert "cited by 2 of your library's papers" in out
    assert asked == ["depth", ACT]
    asked.clear()
    assert cli.main(["paper", "find", proj["id"], "--query", "depth", "--no-cited"]) == 0
    assert asked == ["depth"] and "looked up by title" not in capsys.readouterr().out


def test_titles_are_looked_up_in_the_quick_catalogue_first_and_the_other_only_when_it_fails(proj, monkeypatch):
    # Twenty title lookups through the throttled catalogue first took over four
    # minutes in the Lab. A title is an exact thing to ask for, so the quick
    # catalogue is asked first; the usual search is the fallback.
    quick, usual = [], []

    def openalex(query, *, limit=15, **_):
        quick.append(query)
        if query == "Deep equilibrium models":
            raise RuntimeError("quick catalogue down")
        return [_found("Adaptive Computation Time for Recurrent Neural Networks", arxiv="1603.08983")]

    def fallback(query, *, limit=15, **_):
        usual.append(query)
        return [_found("Deep Equilibrium Models", arxiv="1909.01377")]

    monkeypatch.setattr("research_companion.discover.search_topic_openalex", openalex)
    monkeypatch.setattr("research_companion.discover.search_topic_with_fallback", fallback)
    lit = literature.search(proj, [], cited=[{"title": ACT, "papers": 3}, {"title": "Deep equilibrium models", "papers": 2}])
    assert sorted(quick) == sorted([ACT, "Deep equilibrium models"]) and usual == ["Deep equilibrium models"]
    assert lit["lookups"] == {"asked": 2, "found": 2, "failed": 0, "not_found": []}
    # Looked up several at a time, but listed in the order of how many papers cite them.
    assert [c["cited_by_library"] for c in lit["candidates"]] == [3, 2]


def test_when_the_catalogues_keep_refusing_the_remaining_lookups_are_not_sent(proj, monkeypatch):
    # A refused lookup takes many seconds of waiting and retrying. Twenty of
    # them in a row made the page wait minutes to learn nothing. After a few
    # refusals in a row the rest are counted as not looked up, without being sent.
    monkeypatch.setattr(literature, "LOOKUP_WORKERS", 1)
    sent = []

    def refuse(query, *, limit=15):
        sent.append(query)
        if query == "tying":
            return [_found("Weight Tying Survey", arxiv="2201.00001")]
        raise RuntimeError("429 Too Many Requests")

    cited = [{"title": f"A paper title number {i} about depth", "papers": 2} for i in range(10)]
    lit = literature.search(proj, ["tying"], cited=cited, search_fn=refuse)
    assert len(sent) == 1 + literature.LOOKUP_GIVE_UP_AFTER
    assert lit["lookups"] == {"asked": 10, "found": 0, "failed": 10, "not_found": []}
    assert [c["title"] for c in lit["candidates"]] == ["Weight Tying Survey"]
