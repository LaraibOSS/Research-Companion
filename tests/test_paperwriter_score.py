"""The paper in counts, and beside a real paper's reference list.

The reference lists here are produced by the paper writer's own hand-off
text and read back by the real reference parser, not written by hand.
"""
from __future__ import annotations

import json

import pytest

from research_companion import cli, store
from research_companion.paperwriter import handoff, outline, project, score, write

PAPERS = (("arxiv:1", "Looped Transformers Reuse One Block"), ("arxiv:2", "Adaptive Computation Time"),
          ("arxiv:3", "Soil Chemistry of Wet Fields"), ("arxiv:4", "Universal Transformers"))


@pytest.fixture
def lab(isolated_papergraph_dir):
    for pid, title in PAPERS:
        store.PaperMetadata(paper_id=pid, title=title, authors=["Ada Lovelace"], year=2020,
                            added_at="2024-01-01T00:00:00Z").save()
        store.save_text(pid, f"{title}. Depth matters a great deal for accuracy.")
    return isolated_papergraph_dir


def _project(title: str, cite: list[int], text: str | None = None) -> dict:
    """A project whose introduction cites the numbered PAPERS, checked by the real checker."""
    p = project.new_project(title, "An idea.")
    p["outline"] = outline.standard_outline()
    sid = next(s["id"] for s in p["outline"] if s["kind"] == "introduction")
    sources = [{"n": i, "paper_id": PAPERS[k][0], "title": PAPERS[k][1], "section": "Full Text",
                "text": "Depth matters a great deal for accuracy.", "shortened": False} for i, k in enumerate(cite, start=1)]
    body = text or ("Depth matters " + "".join(f"[S{i}]" for i in range(1, len(cite) + 1)) + ".")
    quotes = [{"source": "S1", "quote": "Depth matters a great deal for accuracy."}] if cite else []
    cleaned, check = write.check_text(p, body, sources, quotes)
    p["sections"][sid] = {"text": cleaned, "sources": sources, "quotes": quotes, "check": check}
    project.save_project(p)
    return p


def _as_library_paper(p: dict, paper_id: str) -> None:
    text, _ = handoff.draft_text(p)
    store.PaperMetadata(paper_id=paper_id, title=p["title"], authors=["R. Real"], year=2024,
                        added_at="2024-01-01T00:00:00Z").save()
    store.save_text(paper_id, text)


def test_the_counts_come_with_their_totals_and_nothing_of_nothing_has_no_share(lab):
    empty = score.scorecard(_project("Empty", [], text="No claims yet."))
    assert empty["citations"] == {"total": 0, "verified": 0, "verified_share": None, "abstract_only": 0}
    assert empty["numbers"]["found_share"] is None and empty["sections"] == {"written": 1, "included": 9}
    card = score.scorecard(_project("Mine", [0, 1]))
    assert card["citations"]["total"] == 2 and card["citations"]["verified"] == 1
    assert card["citations"]["verified_share"] == 0.5
    assert card["references"] == {"total": 2, "from_library": 2, "from_catalogue_abstracts": 0}
    assert card["cited_titles"] == ["Adaptive Computation Time", "Looped Transformers Reuse One Block"]
    assert card["words"] == 3 and "not a judgement of quality" in card["note"]


def test_a_draft_is_put_beside_a_real_papers_reference_list(lab):
    _as_library_paper(_project("The Real Paper", [0, 1, 3]), "arxiv:9")
    mine = _project("Mine", [0, 2])
    got = score.against(mine, "arxiv:9")
    assert got["checked"] is True and got["title"] == "The Real Paper"
    assert (got["their_references"], got["cited_here"], got["cited_share"]) == (3, 1, 0.333)
    assert got["not_cited"] == ["Adaptive Computation Time", "Universal Transformers"]
    assert got["their_references_in_library"] == 3 and got["cited_here_not_in_theirs"] == 1
    assert got["cites_the_paper_itself"] is False and got["their_entries_not_read"] == 0


def test_a_list_that_cannot_be_read_is_not_assessed_never_zero_overlap(lab):
    mine = _project("Mine", [0])
    assert score.against(mine, "arxiv:404") == {
        "checked": False, "reason": "There is no paper arxiv:404 in your library."}
    store.PaperMetadata(paper_id="arxiv:8", title="No Text", authors=[], year=2020,
                        added_at="2024-01-01T00:00:00Z").save()
    assert "has no text" in score.against(mine, "arxiv:8")["reason"]
    # arxiv:1 has text but no reference list.
    got = score.against(mine, "arxiv:1")
    assert got["checked"] is False and "No reference list could be read" in got["reason"]


def test_a_dropped_subtitle_still_matches_and_a_short_title_does_not_swallow_others():
    assert score._same("looped transformers reuse one block", "looped transformers reuse one block a study")
    assert not score._same("transformers", "transformers are universal")
    assert not score._same("", "anything") and score._same("a b", "a b")


def test_a_title_read_with_its_authors_in_front_still_matches():
    # As a real reference list was read: the authors were left in the title.
    theirs = score._fold("Graves, A. Adaptive computation time for recurrent neural networks")
    assert score._same(theirs, score._fold("Adaptive Computation Time for Recurrent Neural Networks"))
    # Whole words only, and a short title is not found inside a longer one.
    assert not score._same(theirs, score._fold("Daptive computation time for recurrent"))
    assert not score._same(theirs, score._fold("Neural Networks"))


@pytest.mark.parametrize("entry", ["ISSN 2835-8856.", "URL https://github.com/karpathy/ nanochat.",
                                   "doi 10.1000/182", "https://example.org/paper"])
def test_a_serial_number_or_a_link_is_not_a_title(entry):
    assert score._VENUE_RE.match(score._fold(entry))
    assert not score._VENUE_RE.match(score._fold("Urls as a signal of source quality"))


def test_the_command_line_prints_the_counts_and_fails_when_it_could_not_compare(lab, capsys):
    _as_library_paper(_project("The Real Paper", [0, 1, 3]), "arxiv:9")
    mine = _project("Mine", [0, 2])
    assert cli.main(["paper", "score", mine["id"]]) == 0
    out = capsys.readouterr().out
    assert "Sections: 1 of 9 written, 3 words." in out
    assert "Citations: 1 of 2 verified (50%); 0 rest on an abstract only." in out
    assert "Numbers: 0 of 0 found in your results; 0 to read for their wording." in out
    assert "These are counts, not a judgement of quality." in out
    assert cli.main(["paper", "score", mine["id"], "--against", "arxiv:9"]) == 0
    out = capsys.readouterr().out
    assert "1 of its 3 references are cited here (33%); 3 of them are in your library." in out
    assert "not cited here: Universal Transformers" in out and "1 papers cited here are not in its list." in out
    assert cli.main(["paper", "score", mine["id"], "--against", "arxiv:1"]) == 1
    assert "not compared: No reference list could be read" in capsys.readouterr().err
    assert cli.main(["paper", "score", mine["id"], "--against", "arxiv:9", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["against"]["cited_here"] == 1


def test_citing_the_real_paper_itself_is_said(lab):
    _as_library_paper(_project("Looped Transformers Reuse One Block", [1, 3]), "arxiv:1")
    assert score.against(_project("Mine", [0, 1]), "arxiv:1")["cites_the_paper_itself"] is True


def test_the_lab_gives_the_same_counts_on_a_read_only_address(lab):
    from fastapi.testclient import TestClient

    from research_companion.agents.bus import Bus
    from research_companion.lab_api import create_lab_app

    _as_library_paper(_project("The Real Paper", [0, 1, 3]), "arxiv:9")
    mine = _project("Mine", [0, 2])
    saved = project.load_project(mine["id"])["updated_at"]
    client = TestClient(create_lab_app(Bus(), llm=lambda prompt: "{}"))
    base = f"/api/paper-projects/{mine['id']}/score"
    plain = client.get(base).json()
    assert plain["against"] is None and plain["citations"]["verified_share"] == 0.5
    got = client.get(base, params={"against": "arxiv:9"}).json()["against"]
    assert got == score.against(mine, "arxiv:9")
    assert client.get(base, params={"against": "arxiv:404"}).json()["against"]["checked"] is False
    assert project.load_project(mine["id"])["updated_at"] == saved
    assert client.get("/api/paper-projects/pp-0123456789/score").status_code == 404


def test_a_word_broken_across_lines_still_matches():
    # Both were seen in titles read from real PDFs.
    assert score._fold("generalization perfor￾mance") == "generalization performance"
    assert score._fold("Adap­tivity and Modularity") == "adaptivity and modularity"


def test_an_entry_whose_title_is_a_venue_is_counted_as_not_read(lab, monkeypatch):
    from research_companion.refcheck import parse as refparse

    _as_library_paper(_project("The Real Paper", [0, 1, 3]), "arxiv:9")
    real = refparse.cited_title
    # What the parser gave for some entries of real lists: the venue, or nothing.
    bad = {"Adaptive Computation Time": "arXiv preprint arXiv:2006.05205, 2020.", "Universal Transformers": ""}
    monkeypatch.setattr(refparse, "cited_title", lambda r: bad.get(real(r), real(r)))
    got = score.against(_project("Mine", [0, 2]), "arxiv:9")
    assert (got["their_references"], got["their_entries_not_read"], got["cited_here"]) == (1, 2, 1)
    assert got["not_cited"] == []


def test_a_paper_whose_pdf_is_on_disk_but_not_yet_read_is_read_not_called_textless(lab, monkeypatch):
    # A paper added by its arXiv id has its PDF fetched but no stored text until
    # something parses it. The comparison said "has no text in your library" for
    # such a paper, although reading the PDF is free and done on this machine.
    real = _project("The Real Paper", [0, 1, 3])
    text, _ = handoff.draft_text(real)
    store.PaperMetadata(paper_id="arxiv:9", title="The Real Paper", authors=["R. Real"], year=2024,
                        added_at="2024-01-01T00:00:00Z").save()
    (store.paper_dir("arxiv:9") / "paper.pdf").write_bytes(b"%PDF-1.4 stand-in")
    parsed = type("Doc", (), {"text": text})()
    monkeypatch.setattr("research_companion.parsers.get_parser",
                        lambda: type("P", (), {"parse": lambda self, p: parsed})())
    assert store.load_text("arxiv:9") is None
    got = score.against(_project("Mine", [0, 2]), "arxiv:9")
    assert got["checked"] is True and got["their_references"] == 3
    assert store.load_text("arxiv:9") == text, "the text read from the PDF is kept"
