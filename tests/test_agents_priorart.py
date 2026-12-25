"""Tests for PriorArtAgent — finds related work via scholarly search."""
from __future__ import annotations

import pytest

from research_companion import store
from research_companion.agents import events
from research_companion.agents.base import AgentContext
from research_companion.agents.bus import Bus
from research_companion.agents.priorart import PriorArtAgent
from research_companion.discover import DiscoveredPaper


def _paper(title, year=2024, arxiv_id="2401.00001"):
    return DiscoveredPaper(title=title, authors=["A"], year=year, citation_count=10,
                           arxiv_id=arxiv_id, doi=None, s2_id=None, url="")


@pytest.mark.asyncio
async def test_priorart_returns_related_papers_and_query_uses_concepts():
    store.PaperMetadata(paper_id="local:pa1", title="Graph RAG Survey", authors=[]).save()
    seen_queries = []

    def fake_search(query):
        seen_queries.append(query)
        return [_paper("GraphRAG"), _paper("LightRAG", arxiv_id=None)]

    ctx = AgentContext(paper_id="local:pa1", bus=Bus(), data={})
    ctx.data["_extraction"] = {"concepts": [{"name": "Knowledge graph"}, {"name": "RAG"}]}
    ctx.data["_search"] = fake_search
    result = await PriorArtAgent().run(ctx)

    assert result.ok
    assert result.data["count"] == 2
    # Each row now also says what it shares with the paper, so a reader can
    # see why it is listed; the three fields below are unchanged.
    first = result.data["papers"][0]
    assert {k: first[k] for k in ("title", "year", "id")} == {
        "title": "GraphRAG", "year": 2024, "id": "2401.00001"}
    assert first["shares"]["title_words_of"] == 3
    assert "Graph RAG Survey" in seen_queries[0]
    assert "Knowledge graph" in seen_queries[0]
    assert any(isinstance(e, events.Finding) and e.kind == "prior_art"
               for e in ctx.bus.history)


@pytest.mark.asyncio
async def test_priorart_empty_results_still_ok():
    store.PaperMetadata(paper_id="local:pa2", title="T", authors=[]).save()
    ctx = AgentContext(paper_id="local:pa2", bus=Bus(), data={})
    ctx.data["_extraction"] = {"concepts": []}
    ctx.data["_search"] = lambda q: []
    result = await PriorArtAgent().run(ctx)
    assert result.ok and result.data["count"] == 0


@pytest.mark.asyncio
async def test_priorart_stashes_full_papers_for_downstream():
    store.PaperMetadata(paper_id="local:pa3", title="T", authors=[]).save()
    ctx = AgentContext(paper_id="local:pa3", bus=Bus(), data={})
    ctx.data["_extraction"] = {"concepts": []}
    papers = [_paper("GraphRAG")]
    ctx.data["_search"] = lambda q: papers
    await PriorArtAgent().run(ctx)
    # Equal, no longer the same list: the agent now sets aside the paper
    # itself and later work before handing the rest on.
    assert ctx.data["_priorart_papers"] == papers
    assert ctx.data["_priorart_papers"][0] is papers[0]


# -- several short searches, limited to the paper's year, ranked by shared wording ------
#
# One long search of the title and three concepts, with no year limit, asked for
# 15 results. On a real 2025 paper 13 of the 14 returned were published later and
# were set aside, leaving 1 related paper; on two others, 0. What did come first
# were general surveys, which share only the commonest words.

def _found(title, abstract="", year=2020, arxiv_id=None):
    return DiscoveredPaper(title=title, authors=["A"], year=year, citation_count=1,
                           arxiv_id=arxiv_id, doi=None, s2_id=None, url="",
                           abstract=abstract)


def test_the_searches_are_the_title_and_then_each_main_concept():
    from research_companion.agents.priorart import searches_for

    got = searches_for("Looped Models at Scale",
                       ["looped language model", "adaptive computation", "entropy", "fourth idea"])
    assert got == ["Looped Models at Scale looped language model adaptive computation entropy",
                   "Looped Models at Scale", "looped language model", "adaptive computation"]


def test_a_search_is_not_sent_twice_and_a_one_word_concept_is_not_a_search():
    from research_companion.agents.priorart import searches_for

    assert searches_for("Looped Models", []) == ["Looped Models"]
    assert searches_for("Looped Models", ["looped models", "depth"]) == [
        "Looped Models looped models depth", "Looped Models"]
    assert searches_for("", []) == []


def test_a_result_that_touches_several_ideas_ranks_above_one_that_matches_a_single_concept():
    from research_companion.agents.priorart import rank_by_shared_terms

    survey = _found("A Survey of Large Language Models",
                    "We survey language models and their training.")
    one_concept = _found("Entropy-Regularized Objective for Graph Autoencoders",
                         "An entropy-regularized objective for graphs.")
    close = _found("Looped Transformers for Latent Reasoning",
                   "A looped language model with adaptive computation reasons in latent space.")
    filler = [_found(f"Language model study {i}", "A language model.") for i in range(4)]
    ranked = rank_by_shared_terms(
        [survey, one_concept, *filler, close],
        "Scaling Latent Reasoning via Looped Language Models",
        ["looped language model", "adaptive computation", "entropy-regularized objective"])
    titles = [p.title for _s, p in ranked]
    assert titles[0] == close.title
    assert titles.index(one_concept.title) < titles.index(survey.title)
    assert ranked[0][0] > ranked[1][0]


def test_equal_scores_keep_the_order_the_catalogue_gave():
    from research_companion.agents.priorart import rank_by_shared_terms

    a, b = _found("Unrelated work one"), _found("Unrelated work two")
    assert [p.title for _s, p in rank_by_shared_terms([a, b], "Looped models", [])] == [
        a.title, b.title]
    assert rank_by_shared_terms([], "Looped models", ["x y"]) == []


@pytest.mark.asyncio
async def test_results_of_all_searches_are_merged_ranked_and_cut_to_a_short_list():
    from research_companion.agents.priorart import KEEP

    store.PaperMetadata(paper_id="local:pa5", title="Looped Reasoning Models", authors=[],
                        year=2025).save()
    asked = []

    def fake_search(query):
        asked.append(query)
        if query == "Looped Reasoning Models":
            return [_found("Looped reasoning with shared weights", "looped reasoning models",
                           arxiv_id="2401.00009"),
                    _found("Later looped work", year=2026)]
        if query == "adaptive depth":
            # The first is the same paper the title search returned.
            return [_found("Looped reasoning with shared weights", arxiv_id="2401.00009")] + [
                _found(f"Adaptive depth study {i}", "adaptive depth") for i in range(20)]
        return []

    ctx = AgentContext(paper_id="local:pa5", bus=Bus(), data={})
    ctx.data["_extraction"] = {"concepts": [{"name": "adaptive depth"}]}
    ctx.data["_search"] = fake_search
    result = await PriorArtAgent().run(ctx)

    d = result.data
    assert asked == d["queries"] == ["Looped Reasoning Models adaptive depth",
                                     "Looped Reasoning Models", "adaptive depth"]
    assert d["found"] == 22                    # 2 + 20, the repeat counted once
    assert d["excluded_later"] == 1
    assert d["count"] == KEEP and d["not_shown"] == 21 - KEEP
    assert d["searches_failed"] == 0
    assert d["papers"][0]["title"] == "Looped reasoning with shared weights"
    assert len(ctx.data["_priorart_papers"]) == KEEP


@pytest.mark.asyncio
async def test_a_search_that_did_not_answer_is_counted_and_the_rest_are_used():
    store.PaperMetadata(paper_id="local:pa6", title="Looped Reasoning Models", authors=[]).save()

    def fake_search(query):
        if query == "Looped Reasoning Models":
            raise RuntimeError("429")
        return [_found("Adaptive depth study", "adaptive depth")]

    ctx = AgentContext(paper_id="local:pa6", bus=Bus(), data={})
    ctx.data["_extraction"] = {"concepts": [{"name": "adaptive depth"}]}
    ctx.data["_search"] = fake_search
    result = await PriorArtAgent().run(ctx)
    assert result.ok and result.data["count"] == 1
    assert result.data["searches_failed"] == 1


@pytest.mark.asyncio
async def test_when_no_search_answers_the_agent_fails_and_reports_nothing_found_as_nothing():
    store.PaperMetadata(paper_id="local:pa7", title="Looped Reasoning Models", authors=[]).save()

    def fake_search(query):
        raise RuntimeError("both catalogues are unavailable")

    ctx = AgentContext(paper_id="local:pa7", bus=Bus(), data={})
    ctx.data["_extraction"] = {"concepts": []}
    ctx.data["_search"] = fake_search
    with pytest.raises(RuntimeError, match="unavailable"):
        await PriorArtAgent().run(ctx)
    assert "_priorart_papers" not in ctx.data


def test_the_catalogue_is_asked_only_for_work_up_to_the_papers_year(monkeypatch):
    import asyncio

    from research_companion import discover

    store.PaperMetadata(paper_id="local:pa8", title="Looped Reasoning Models", authors=[],
                        year=2023).save()
    seen = []

    def fake(query, *, limit=20, year_min=None, year_max=None, **_kw):
        seen.append((limit, year_max))
        return []

    monkeypatch.setattr(discover, "search_topic_with_fallback", fake)
    ctx = AgentContext(paper_id="local:pa8", bus=Bus(), data={"_extraction": {"concepts": []}})
    asyncio.run(PriorArtAgent().run(ctx))
    assert seen == [(25, 2023)]


# ---------------------------------------------------------------------------
# Why a result is listed, and ranking by meaning when the owner switched it on
# ---------------------------------------------------------------------------

def _with_abstract(title, abstract, arxiv_id):
    return DiscoveredPaper(title=title, authors=["A"], year=2020, citation_count=1,
                           arxiv_id=arxiv_id, doi=None, s2_id=None, url="", abstract=abstract)


def test_what_is_shared_names_the_ideas_found_in_full_and_counts_title_words():
    from research_companion.agents.priorart import what_is_shared

    p = _with_abstract("Recursive pyramid network for medical image registration",
                       "A recursive transformers variant.", "1")
    got = what_is_shared(p, "Looped transformers for recursive depth",
                         ["recursive transformers", "adaptive halting", ""])
    assert got == {"concepts": ["recursive transformers"], "title_words": 2,
                   "title_words_of": 4, "has_abstract": True}
    bare = what_is_shared(_paper("Something else entirely"), "Looped transformers", ["halting"])
    assert bare["concepts"] == [] and bare["has_abstract"] is False


def test_the_result_row_says_what_is_shared_in_plain_words():
    from research_companion.agents.findings import _shares_line

    assert _shares_line({"concepts": ["recursive transformers"], "title_words": 2,
                         "title_words_of": 4, "has_abstract": True}) == (
        "In its title and abstract: recursive transformers; 2 of 4 title words.")
    assert _shares_line({"concepts": [], "title_words": 1, "title_words_of": 10,
                         "has_abstract": False}) == (
        "In its title (no abstract was given): 1 of 10 title words, and none of the "
        "paper's main ideas in full.")
    assert _shares_line(None) == ""


class _Model:
    """Stands in for a loaded model: only texts about loops point the same way."""
    def encode(self, texts):
        return [[1.0, 0.0] if "loop" in t.lower() else [0.0, 1.0] for t in texts]


@pytest.fixture
def scout_paper(isolated_papergraph_dir, monkeypatch):
    import research_companion.embed as embed_mod

    monkeypatch.delenv("HF_TOKEN", raising=False)
    embed_mod._LOCAL_MODELS.clear()
    store.PaperMetadata(paper_id="local:loop", title="Looped transformers", authors=[],
                        year=2024, abstract="We loop one block many times.").save()
    results = [_with_abstract("Recursive networks for medical images", "Image registration.", "1"),
               _with_abstract("Weight sharing across depth", "We loop the same layer.", "2")]
    ctx = AgentContext(paper_id="local:loop", bus=Bus(), data={
        "_extraction": {"concepts": [{"name": "recursive networks"}]},
        "_search": lambda q: list(results)})
    yield ctx, embed_mod
    embed_mod._LOCAL_MODELS.clear()


@pytest.mark.asyncio
async def test_results_are_listed_by_words_unless_meaning_is_switched_on(scout_paper):
    ctx, _embed = scout_paper
    data = (await PriorArtAgent().run(ctx)).data
    assert data["ranked_by"] == "shared_terms" and data["meaning_failed"] == ""
    assert data["papers"][0]["title"] == "Recursive networks for medical images"


@pytest.mark.asyncio
async def test_with_meaning_on_the_closest_work_comes_first(scout_paper, monkeypatch):
    from research_companion import settings

    ctx, embed_mod = scout_paper
    monkeypatch.setattr(embed_mod, "_load_local_model", lambda name: _Model())
    settings.update_settings({"local_embeddings": True})
    data = (await PriorArtAgent().run(ctx)).data
    assert data["ranked_by"] == "meaning"
    assert data["papers"][0]["title"] == "Weight sharing across depth"


@pytest.mark.asyncio
async def test_when_ranking_by_meaning_fails_the_list_is_by_words_and_says_so(scout_paper, monkeypatch):
    from research_companion import settings
    from research_companion.agents.findings import _priorart

    class _Broken:
        def encode(self, texts):
            raise RuntimeError("out of memory")

    ctx, embed_mod = scout_paper
    monkeypatch.setattr(embed_mod, "_load_local_model", lambda name: _Broken())
    settings.update_settings({"local_embeddings": True})
    data = (await PriorArtAgent().run(ctx)).data
    assert data["ranked_by"] == "shared_terms"
    assert data["meaning_failed"] == "RuntimeError: out of memory"
    notes = " ".join(_priorart(data, {})["notes"])
    assert "tried and failed" in notes and "out of memory" in notes


def test_the_notes_say_when_the_list_is_by_meaning():
    from research_companion.agents.findings import _priorart

    view = _priorart({"papers": [{"title": "T", "year": 2020, "id": "1"}], "ranked_by": "meaning",
                      "not_shown": 4, "found": 9}, {})
    notes = " ".join(view["notes"])
    assert "close each title and abstract is in meaning" in notes
    assert "4 more results were less close in meaning and are not listed." in notes
