"""The full result of a check, as the Lab's results panel shows it.

The Agents page used to show one line per finished check ("9 found, 1 with
mismatched details, 2 not found, of 12 references") and nothing else: which
references, and why, was saved to disk but shown nowhere. `lane_detail` turns
a saved result into the groups the panel lists.

Every result below is produced by running the real check, not written by hand.
"""
from __future__ import annotations

import asyncio

import pytest

from research_companion.agents.base import AgentContext
from research_companion.agents.bus import Bus
from research_companion.agents.citation import CitationAgent
from research_companion.agents.findings import has_detail, lane_detail
from research_companion.agents.headlines import headline
from research_companion.agents.runner import lane_summary


def _lane(data: dict) -> dict:
    return {"ok": True, "error": "", "data": data}


def _group(detail: dict, key: str) -> dict:
    return next(g for g in detail["groups"] if g["key"] == key)


def _keys(detail: dict) -> list[str]:
    return [g["key"] for g in detail["groups"]]


# -- references -------------------------------------------------------------------

def _lookup(ref):
    title = ref.title.lower()
    if "attention" in title:
        return {"title": ref.title, "authors": [], "year": 2017, "doi": None, "arxiv_id": None}
    if "wrong title" in title:
        return {"title": "A Completely Different Paper About Protein Folding", "authors": [],
                "year": 2017, "doi": None, "arxiv_id": None}
    if "outage" in title:
        raise ConnectionError("catalogue unreachable")
    return None


def _citation_data(titles: list[str]) -> dict:
    ctx = AgentContext(paper_id="local:x", bus=Bus(), data={})
    ctx.data["_extraction"] = {"related_work": titles}
    ctx.data["_lookup"] = _lookup
    result = asyncio.run(CitationAgent().run(ctx))
    assert result.ok
    return result.data


_TITLES = ["Attention Is All You Need", "Wrong Title For A Real Paper",
           "A Totally Fabricated Paper", "Lost In The Outage"]


def test_each_reference_is_listed_under_what_happened_to_it():
    detail = lane_detail("citation", _lane(_citation_data(_TITLES)))
    assert _keys(detail) == ["suspect", "not_found", "not_checked", "verified"]
    assert [i["title"] for i in _group(detail, "suspect")["items"]] == [_TITLES[1]]
    assert [i["title"] for i in _group(detail, "not_found")["items"]] == [_TITLES[2]]
    assert [i["title"] for i in _group(detail, "not_checked")["items"]] == [_TITLES[3]]
    assert [i["title"] for i in _group(detail, "verified")["items"]] == [_TITLES[0]]


def test_a_flagged_reference_carries_its_reasons():
    detail = lane_detail("citation", _lane(_citation_data(_TITLES)))
    lines = _group(detail, "suspect")["items"][0]["lines"]
    assert lines and all(isinstance(line, str) and line for line in lines)


def test_a_reference_that_could_not_be_looked_up_is_not_counted_as_not_found():
    data = _citation_data(_TITLES)
    detail = lane_detail("citation", _lane(data))
    assert detail["counts"] == [
        {"label": "found", "n": 1},
        {"label": "with mismatched details", "n": 1},
        {"label": "not found", "n": 1},
        {"label": "could not be checked", "n": 1},
    ]
    assert detail["total"] == {"label": "references", "n": 4}
    assert headline("citation", data) == (
        "1 found, 1 with mismatched details, 1 not found, 1 could not be checked, "
        "of 4 references.")


def test_the_reference_headline_is_unchanged_when_every_lookup_answered():
    data = _citation_data(_TITLES[:3])
    assert headline("citation", data) == (
        "1 found, 1 with mismatched details, 1 not found, of 3 references.")


def test_not_found_is_never_called_fabricated():
    detail = lane_detail("citation", _lane(_citation_data(_TITLES)))
    assert "fabricated" not in _group(detail, "not_found")["title"].lower()
    assert any("does not mean" in n for n in detail["notes"])


def test_a_result_saved_before_the_checked_flag_still_lists_its_references():
    old = {"counts": {"verified": 0, "suspect": 0, "unverified": 1},
           "references": [{"title": "Old Row", "status": "unverified",
                           "reasons": ["No matching record found in authoritative sources"]}]}
    detail = lane_detail("citation", _lane(old))
    assert _keys(detail) == ["not_found"]


def test_a_paper_with_no_references_says_nothing_was_checked():
    detail = lane_detail("citation", _lane(_citation_data([])))
    assert detail["groups"] == []
    assert detail["total"] == {"label": "references", "n": 0}
    assert any("nothing was checked" in n.lower() for n in detail["notes"])


# -- statistics ---------------------------------------------------------------------

def test_statistics_findings_are_grouped_by_how_serious_they_are():
    from research_companion.statcheck.check import check_stats

    text = ("The effect was significant, t(28) = 1.20, p < .001. "
            "A second test agreed, t(28) = 2.20, p = .036.")
    data = check_stats(text)
    detail = lane_detail("statsoundness", _lane(data))
    assert "consistent" in _keys(detail)
    flagged = [g for g in detail["groups"] if g["key"] != "consistent"]
    assert len(flagged) == 1 and len(flagged[0]["items"]) == 1
    item = flagged[0]["items"][0]
    assert "t(28) = 1.20" in item["title"]
    assert any("recomputed" in line.lower() for line in item["lines"])
    assert detail["total"] == {"label": "reported tests and means", "n": 2}


def test_no_readable_statistics_is_not_shown_as_a_pass():
    from research_companion.statcheck.check import check_stats

    detail = lane_detail("statsoundness", _lane(check_stats("No numbers here.")))
    assert detail["groups"] == []
    assert detail["total"]["n"] == 0
    assert any("not a pass" in n.lower() for n in detail["notes"])


# -- overlap --------------------------------------------------------------------------

def test_overlap_passages_are_grouped_by_the_paper_they_repeat():
    from research_companion.overlap import near_duplicate_passages

    passage = ("We train a looped transformer with shared parameters across depth and "
               "measure accuracy as the number of recurrent steps grows at test time. ") * 6
    data = near_duplicate_passages(passage, [("arxiv:1", passage), ("arxiv:2", "unrelated text")])
    assert data["findings"], "the real detector must flag the copied passage"
    detail = lane_detail("overlap", _lane(data), titles={"arxiv:1": "The Earlier Paper"})
    assert [g["title"] for g in detail["groups"]] == ["The Earlier Paper"]
    assert detail["groups"][0]["items"][0]["title"].startswith("We train a looped transformer")
    assert detail["total"] == {"label": "papers compared", "n": 2}


def test_overlap_with_nothing_to_compare_says_nothing_was_checked():
    from research_companion.overlap import near_duplicate_passages

    detail = lane_detail("overlap", _lane(near_duplicate_passages("some text here", [])))
    assert detail["groups"] == []
    assert any("nothing was checked" in n.lower() for n in detail["notes"])


def _overlap_data_with_setting(monkeypatch, *, resolver, **settings_over):
    """The overlap result as the real agent hook produces it."""
    from research_companion.agents.overlap import OverlapAgent
    from research_companion.overlap import near_duplicate_passages
    from research_companion.settings import DEFAULTS

    monkeypatch.setattr("research_companion.settings.get_settings",
                        lambda: {**DEFAULTS, **settings_over})
    monkeypatch.setattr("research_companion.embed.resolve_embedder", resolver)
    lexical = near_duplicate_passages("some text here " * 40,
                                      [("arxiv:1", "other words entirely " * 40)])
    return OverlapAgent._maybe_semantic("p", ["arxiv:1"], lexical)


def test_overlap_says_reworded_passages_are_not_looked_for_by_default(monkeypatch):
    data = _overlap_data_with_setting(monkeypatch, resolver=lambda **kw: None)
    detail = lane_detail("overlap", _lane(data))
    assert ("Looks for matching wording only. Reworded passages are not looked for."
            in detail["notes"])


def test_overlap_says_when_the_reworded_passage_check_was_on_but_did_not_run(monkeypatch):
    data = _overlap_data_with_setting(monkeypatch, resolver=lambda **kw: None,
                                      semantic_overlap=True)
    detail = lane_detail("overlap", _lane(data))
    assert (
        "The check for reworded passages is switched on but did not run: no embedding "
        "model is available on this machine, and using a remote one is not allowed. "
        "Only matching wording was checked." in detail["notes"])
    assert not any("not looked for" in n for n in detail["notes"])
    assert detail["headline"].endswith("the check for reworded passages did not run.")


def test_overlap_says_when_the_reworded_passage_check_ran(monkeypatch):
    monkeypatch.setattr(
        "research_companion.semoverlap.collect_semantic_findings",
        lambda *a, **kw: {"findings": [], "summary": {"n_passages": 0, "papers": [],
                                                      "max_score": 0.0, "text": "none"}})
    data = _overlap_data_with_setting(
        monkeypatch, resolver=lambda **kw: (lambda texts: [], "local"),
        semantic_overlap=True)
    detail = lane_detail("overlap", _lane(data))
    assert "Reworded passages were also looked for: 0 found." in detail["notes"]


# -- venue rules ------------------------------------------------------------------------

def test_venue_rules_separate_problems_from_rules_that_could_not_be_applied():
    from research_companion.compliance import check_compliance
    from research_companion.venues import get_venue

    venue = get_venue("neurips")
    data = check_compliance(venue, fulltext="Jane Doe, University of Somewhere. Short text.",
                            sections=None, abstract=None, references=None, page_count=None)
    detail = lane_detail("compliance", _lane(data))
    by_status = {c["status"] for c in data["checks"]}
    assert ("skipped" in _keys(detail)) == ("skipped" in by_status)
    n_listed = sum(len(g["items"]) for g in detail["groups"])
    assert n_listed == len(data["checks"])
    skipped = sum(1 for c in data["checks"] if c["status"] == "skipped")
    assert detail["total"] == {"label": "rules applied", "n": len(data["checks"]) - skipped}
    assert data["disclaimer"] in detail["notes"]


# -- declarations and reproducibility ---------------------------------------------------

def test_declarations_list_what_was_found_and_what_is_expected_but_missing():
    from research_companion.ethics import detect_declarations

    data = detect_declarations("This work was supported by grant no. 12345.")
    detail = lane_detail("ethics", _lane(data))
    assert [i["title"] for i in _group(detail, "found")["items"]] == ["Funding"]
    missing = [i["title"] for i in _group(detail, "missing_expected")["items"]]
    assert "Conflict of interest" in missing and "Author contributions" in missing
    assert detail["total"] == {"label": "declarations looked for", "n": 5}


def test_reproducibility_lists_what_is_missing_and_the_links_found():
    from research_companion.reproducibility import assess_reproducibility

    data = assess_reproducibility("Code is available at https://github.com/example/repo .")
    detail = lane_detail("reproducibility", _lane(data))
    assert [i["title"] for i in _group(detail, "code_links")["items"]] == list(data["code_links"])
    assert len(_group(detail, "missing")["items"]) == len(data["missing"])


# -- the envelope -------------------------------------------------------------------------

def test_a_failed_run_reports_its_error_and_no_findings():
    detail = lane_detail("citation", {"ok": False, "error": "boom"})
    assert detail["state"] == "failed" and detail["error"] == "boom" and detail["groups"] == []


def test_an_agent_that_never_ran_says_so():
    assert lane_detail("citation", None)["state"] == "not_run"


def test_an_agent_without_a_results_view_has_no_detail():
    assert has_detail("citation") and not has_detail("novelty")
    assert lane_detail("novelty", _lane({"counts": {}})) is None


def test_a_malformed_result_gives_no_groups_rather_than_a_guess():
    detail = lane_detail("citation", _lane({"references": "not a list"}))
    assert detail["groups"] == [] and detail["state"] == "done"


@pytest.mark.parametrize("name,expected", [("citation", True), ("novelty", False)])
def test_the_card_knows_whether_there_is_more_to_show(name, expected):
    assert lane_summary(name, _lane({}))["has_detail"] is expected
    assert "has_detail" not in lane_summary(name, None)


# -- the colour of the "Last run" line ------------------------------------------------
#
# The Agents page drew every finished check in green, so "2 not found, of 4
# references" looked the same as a clean result. The colour is now decided
# here, from the same groups the results panel lists.

def test_a_finished_check_with_problems_is_not_marked_ok():
    lane = _lane(_citation_data(_TITLES))  # one not found, one mismatched
    assert lane_summary("citation", lane)["tone"] == "fail"


def test_a_finished_check_with_only_warnings_is_marked_warn():
    lane = _lane(_citation_data(["Attention Is All You Need", "Wrong Title For A Real Paper"]))
    assert lane_summary("citation", lane)["tone"] == "warn"


def test_a_finished_check_where_everything_passed_is_marked_ok():
    lane = _lane(_citation_data(["Attention Is All You Need"]))
    assert lane_summary("citation", lane)["tone"] == "ok"


def test_a_check_that_could_not_check_everything_is_not_marked_ok():
    lane = _lane(_citation_data(["Attention Is All You Need", "Lost In The Outage"]))
    assert lane_summary("citation", lane)["tone"] == "info"


def test_a_check_that_examined_nothing_is_not_marked_ok():
    assert lane_summary("citation", _lane(_citation_data([])))["tone"] == "info"


def test_an_agent_with_no_pass_or_fail_reading_is_not_marked_ok():
    # Prior art finds papers; finding some is neither good nor bad.
    assert lane_summary("priorart", _lane({"count": 3}))["tone"] == "info"


def test_a_result_that_cannot_be_read_is_not_marked_ok():
    assert lane_summary("citation", {"ok": True, "error": "", "data": "garbage"})["tone"] == "info"


# -- overlap: a clean result is only clean next to what was compared ---------------------

_ORIGINAL = ("Looped transformers reuse one block of weights at every depth step, and we "
             "study how their accuracy changes as the step count grows beyond training. ") * 8
_OTHER = ("Coral reef fish populations decline when sea surface temperature anomalies "
          "persist through consecutive summers in shallow lagoon habitats worldwide. ") * 8


def test_clean_overlap_result_says_how_many_passages_were_compared():
    from research_companion.agents.findings import result_tone
    from research_companion.overlap import near_duplicate_passages

    data = near_duplicate_passages(_ORIGINAL, [("arxiv:1", _OTHER)])
    assert data["findings"] == []
    n = data["summary"]["n_examined"]
    assert n > 0
    detail = lane_detail("overlap", _lane(data))
    assert {"label": "passages compared", "n": n} in detail["counts"]
    clean = _group(detail, "clean")
    assert clean["tone"] == "ok"
    assert clean["items"][0]["title"] == (
        f"None of the {n} passages compared repeats the wording of a paper in your library.")
    assert result_tone("overlap", _lane(data)) == "ok"


def test_overlap_with_only_short_passages_is_not_a_pass():
    from research_companion.agents.findings import result_tone
    from research_companion.overlap import near_duplicate_passages

    data = near_duplicate_passages("Too short to judge.", [("arxiv:1", _OTHER)])
    assert data["summary"]["n_examined"] == 0
    assert data["summary"]["n_too_short"] == 1
    detail = lane_detail("overlap", _lane(data))
    assert detail["groups"] == []
    assert ("No passage of this paper was long enough to compare. This is not a pass: "
            "nothing was checked." in detail["notes"])
    assert "1 short passage was skipped: too short to judge." in detail["notes"]
    assert result_tone("overlap", _lane(data)) == "info"


def test_overlap_result_saved_before_the_passage_count_claims_nothing():
    from research_companion.agents.findings import result_tone
    from research_companion.overlap import near_duplicate_passages

    data = near_duplicate_passages(_ORIGINAL, [("arxiv:1", _OTHER)])
    del data["summary"]["n_examined"], data["summary"]["n_too_short"]
    detail = lane_detail("overlap", _lane(data))
    assert detail["groups"] == []
    assert [c["label"] for c in detail["counts"]] == ["passages flagged"]
    assert result_tone("overlap", _lane(data)) == "info"


def test_overlap_is_not_green_when_the_reworded_passage_check_did_not_run(monkeypatch):
    from research_companion.agents.findings import result_tone
    from research_companion.agents.overlap import OverlapAgent
    from research_companion.overlap import near_duplicate_passages
    from research_companion.settings import DEFAULTS

    monkeypatch.setattr("research_companion.settings.get_settings",
                        lambda: {**DEFAULTS, "semantic_overlap": True})
    monkeypatch.setattr("research_companion.embed.resolve_embedder", lambda **kw: None)
    data = OverlapAgent._maybe_semantic(
        "p", ["arxiv:1"], near_duplicate_passages(_ORIGINAL, [("arxiv:1", _OTHER)]))
    detail = lane_detail("overlap", _lane(data))
    assert _group(detail, "clean")["tone"] == "ok"
    assert _group(detail, "paraphrase_not_run")["tone"] == "muted"
    assert result_tone("overlap", _lane(data)) == "info"


def test_merged_overlap_result_keeps_the_passage_count(monkeypatch):
    from research_companion import semoverlap
    from research_companion.overlap import near_duplicate_passages

    lexical = near_duplicate_passages(_ORIGINAL, [("arxiv:1", _OTHER)])
    merged = semoverlap.merge_overlap_results(lexical, {"findings": [], "summary": {}})
    assert merged["summary"]["n_examined"] == lexical["summary"]["n_examined"]
    assert merged["summary"]["n_too_short"] == lexical["summary"]["n_too_short"]


# -- references: which list was checked ---------------------------------------------

def test_a_check_of_the_summary_says_it_is_not_the_full_bibliography():
    data = dict(_citation_data(_TITLES), source="summary", n_unparsed=0)
    notes = lane_detail("citation", _lane(data))["notes"]
    assert any("not the full bibliography" in n for n in notes)


def test_a_check_of_the_reference_list_does_not_carry_that_warning():
    data = dict(_citation_data(_TITLES), source="bibliography", n_unparsed=0)
    notes = lane_detail("citation", _lane(data))["notes"]
    assert not any("full bibliography" in n for n in notes)
    assert not any("could not be read as a reference" in n for n in notes)


def test_unread_lines_of_the_reference_list_are_stated_with_their_count():
    data = dict(_citation_data(_TITLES), source="bibliography", n_unparsed=3)
    notes = lane_detail("citation", _lane(data))["notes"]
    assert ("3 lines of the reference list could not be read as a reference and "
            "were not looked up.") in notes
    one = dict(data, n_unparsed=1)
    assert ("1 line of the reference list could not be read as a reference and "
            "was not looked up.") in lane_detail("citation", _lane(one))["notes"]


def test_a_result_saved_before_the_source_was_recorded_claims_nothing_about_it():
    data = _citation_data(_TITLES)
    data.pop("source", None)
    data.pop("n_unparsed", None)
    notes = lane_detail("citation", _lane(data))["notes"]
    assert not any("bibliography" in n or "reference list" in n for n in notes)


# -- the three agents that had a headline and nothing behind it ----------------------
#
# "Found 15 related papers", "Found 10 recent papers" and "Suggested 44
# benchmarks" were shown with no way to see which. The rows below are the
# shapes the agents return.

def test_related_papers_are_listed_and_said_to_be_unchecked_for_relevance():
    data = {"count": 2, "found": 3, "excluded_self": 1, "excluded_later": 0,
            "cutoff_year": 2025, "query": "recurrent depth looped models",
            "papers": [{"title": "Universal Transformers", "year": 2019, "id": "1807.03819"},
                       {"title": "Looped Transformers", "year": 2023, "id": ""}]}
    detail = lane_detail("priorart", _lane(data))
    assert detail["counts"] == [{"label": "related papers found", "n": 2}]
    assert detail["total"] == {"label": "results from the search", "n": 3}
    items = detail["groups"][0]["items"]
    assert items[0] == {"title": "Universal Transformers", "lines": ["2019 · 1807.03819"]}
    assert items[1]["lines"] == ["2023"]
    assert detail["groups"][0]["tone"] == "muted"
    assert any("None was checked for relevance" in n for n in detail["notes"])
    assert "Searched for: recurrent depth looped models" in detail["notes"]
    assert any("paper itself" in n for n in detail["notes"])


def test_an_empty_search_is_not_read_as_no_related_work():
    detail = lane_detail("priorart", _lane({"count": 0, "papers": [], "found": 0}))
    assert detail["groups"] == []
    assert detail["notes"][0] == ("The search returned nothing, which does not show there "
                                  "is no related work.")


def test_recent_papers_are_listed():
    data = {"count": 1, "new_papers": [{"title": "A New Paper", "year": 2026, "id": "2601.00001"}]}
    detail = lane_detail("tracker", _lane(data))
    assert detail["groups"][0]["items"][0]["title"] == "A New Paper"
    assert detail["counts"] == [{"label": "recent papers found", "n": 1}]


def _benchmarks() -> dict:
    return {"suggestions": [
        {"name": "MMLU", "graph_degree": 3, "prior_art_mentions": 2, "in_paper": False,
         "library_papers": 4},
        {"name": "GSM8K", "graph_degree": 5, "prior_art_mentions": 1, "in_paper": True,
         "library_papers": 7},
        {"name": "Maze-Hard", "graph_degree": 1, "prior_art_mentions": 0, "in_paper": False,
         "library_papers": 1},
        {"name": "my private set", "graph_degree": 1, "prior_art_mentions": 0,
         "in_paper": False, "library_papers": 0},
    ]}


def test_benchmarks_separate_what_the_paper_lacks_from_what_it_already_uses():
    detail = lane_detail("benchmark", _lane(_benchmarks()))
    groups = {g["key"]: g for g in detail["groups"]}
    assert [i["title"] for i in groups["new"]["items"]] == ["MMLU", "Maze-Hard"]
    assert [i["title"] for i in groups["already"]["items"]] == ["GSM8K"]
    assert groups["new"]["items"][0]["lines"] == [
        "Named in 2 related papers found online", "Used by 4 other papers in your library"]
    assert detail["total"] == {"label": "datasets looked at", "n": 4}
    assert any(n.startswith("1 more dataset is in your library's graph") for n in detail["notes"])


def test_the_benchmark_headline_counts_only_what_the_paper_lacks():
    assert headline("benchmark", _benchmarks()) == (
        "2 benchmarks used by other papers are not in this paper.")
    only_own = {"suggestions": [{"name": "GSM8K", "prior_art_mentions": 3, "in_paper": True,
                                 "library_papers": 2}]}
    assert headline("benchmark", only_own) == (
        "Other papers use no benchmark that this paper does not already use.")


def test_a_benchmark_result_saved_before_it_named_the_papers_own_is_not_over_read():
    old = {"suggestions": [{"name": "ARC", "graph_degree": 2, "prior_art_mentions": 12}]}
    assert headline("benchmark", old) == "Listed 1 dataset from your library's graph."
    detail = lane_detail("benchmark", _lane(old))
    assert [g["key"] for g in detail["groups"]] == ["all"]
    assert any("Run the check again" in n for n in detail["notes"])


def test_lists_of_papers_and_benchmarks_are_never_coloured_as_a_pass():
    from research_companion.agents.findings import result_tone

    for agent, data in (("priorart", {"count": 1, "papers": [{"title": "X", "year": 2020}]}),
                        ("tracker", {"count": 1, "new_papers": [{"title": "X"}]}),
                        ("benchmark", _benchmarks())):
        assert result_tone(agent, _lane(data)) == "info", agent


# -- declarations on an anonymised submission ---------------------------------------

def _anon_declarations() -> dict:
    from research_companion.ethics import detect_declarations

    return detect_declarations("# Title\n\n## Anonymous submission\n\nWe study recurrence.\n")


def test_statements_left_out_for_anonymous_review_are_not_a_warning():
    detail = lane_detail("ethics", _lane(_anon_declarations()))
    groups = {g["key"]: g for g in detail["groups"]}
    assert "missing_expected" not in groups
    assert groups["withheld"]["tone"] == "muted"
    assert [i["title"] for i in groups["withheld"]["items"]] == [
        "Funding", "Conflict of interest", "Author contributions"]
    assert {"label": "left out for anonymous review", "n": 3} in detail["counts"]
    assert detail["notes"][0].startswith("The paper says it is anonymised for review.")


def test_the_declarations_headline_says_what_was_left_out_and_why():
    assert headline("ethics", _anon_declarations()) == (
        "0 declarations found. 3 left out for anonymous review.")


def test_a_declarations_result_saved_before_anonymity_was_read_is_unchanged():
    old = {"present": ["funding"], "absent": ["conflict_of_interest", "informed_consent"],
           "missing_expected": ["conflict_of_interest"]}
    detail = lane_detail("ethics", _lane(old))
    assert [g["key"] for g in detail["groups"]] == ["missing_expected", "absent", "found"]
    assert headline("ethics", old) == (
        "1 declaration found. Expected but missing: conflict of interest.")


def test_the_scouts_notes_say_how_the_list_was_made_and_what_is_missing():
    data = {"count": 1, "found": 40, "papers": [{"title": "Looped Transformers", "year": 2023}],
            "query": "a b", "queries": ["a b", "a", "b"], "searches_failed": 1,
            "not_shown": 24, "ranked_by": "shared_terms"}
    notes = lane_detail("priorart", _lane(data))["notes"]
    assert ("They are listed by how much of the paper's own wording each title and abstract "
            "shares. None was read.") in notes
    assert "3 searches were run: a b; a; b" in notes
    assert "1 of 3 searches did not answer, so their results are missing." in notes
    assert "24 more results shared less of the paper's wording and are not listed." in notes
    assert not any(n.startswith("Searched for:") for n in notes)
