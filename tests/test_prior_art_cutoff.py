"""Prior art is work that came before the paper, and is not the paper.

The prior-art search used to hand everything it found to the novelty check.
A published paper is in the catalogues it is searched in, so the search
returned the paper itself and the novelty check found each contribution
"anticipated" by its own title. Papers published after it were offered as
prior work too.
"""
from __future__ import annotations

import pytest

from research_companion import store
from research_companion.agents import headlines
from research_companion.agents.base import AgentContext
from research_companion.agents.bus import Bus
from research_companion.agents.priorart import PriorArtAgent
from research_companion.discover import DiscoveredPaper


def _paper(title, year=2020, arxiv_id=None, doi=None):
    return DiscoveredPaper(title=title, authors=["A"], year=year, citation_count=1,
                           arxiv_id=arxiv_id, doi=doi, s2_id=None, url="")


async def _run_priorart(pid, found, **meta):
    store.PaperMetadata(paper_id=pid, title=meta.pop("title", "Graph RAG Survey"),
                        authors=[], **meta).save()
    ctx = AgentContext(paper_id=pid, bus=Bus(), data={})
    ctx.data["_extraction"] = {"concepts": []}
    ctx.data["_search"] = lambda q: found
    result = await PriorArtAgent().run(ctx)
    return result, ctx


# -- the paper itself -----------------------------------------------------------

@pytest.mark.asyncio
async def test_the_paper_itself_is_not_its_own_prior_art():
    found = [_paper("Graph-RAG Survey."), _paper("GraphRAG")]
    result, ctx = await _run_priorart("local:cut1", found)
    assert [p.title for p in ctx.data["_priorart_papers"]] == ["GraphRAG"]
    assert result.data["count"] == 1
    assert result.data["found"] == 2
    assert result.data["excluded_self"] == 1
    assert [p["title"] for p in result.data["papers"]] == ["GraphRAG"]


@pytest.mark.asyncio
async def test_a_result_with_the_papers_arxiv_id_is_the_paper_whatever_its_title():
    found = [_paper("An Earlier Title Of The Same Work", arxiv_id="2401.00001v2"),
             _paper("GraphRAG", arxiv_id="2301.99999")]
    result, ctx = await _run_priorart("2401.00001", found)
    assert [p.title for p in ctx.data["_priorart_papers"]] == ["GraphRAG"]
    assert result.data["excluded_self"] == 1


@pytest.mark.asyncio
async def test_a_different_paper_with_a_similar_title_is_kept():
    found = [_paper("Graph RAG Survey: A Second Look")]
    result, _ = await _run_priorart("local:cut2", found)
    assert result.data["count"] == 1 and result.data["excluded_self"] == 0


# -- the date cutoff -------------------------------------------------------------

@pytest.mark.asyncio
async def test_work_published_after_the_paper_is_not_prior_art():
    found = [_paper("Earlier", year=2021), _paper("Same Year", year=2022),
             _paper("Later", year=2023), _paper("Undated", year=None)]
    result, ctx = await _run_priorart("local:cut3", found, year=2022)
    # Same-year work is kept: the year alone cannot say which came first.
    # Undated work is kept: nothing shows it came later.
    assert [p.title for p in ctx.data["_priorart_papers"]] == ["Earlier", "Same Year", "Undated"]
    assert result.data["excluded_later"] == 1
    assert result.data["cutoff_year"] == 2022


@pytest.mark.asyncio
async def test_without_the_papers_year_nothing_is_cut_and_that_is_stated():
    found = [_paper("Later", year=2030)]
    result, _ = await _run_priorart("local:cut4", found)
    assert result.data["count"] == 1
    assert result.data["excluded_later"] == 0
    assert result.data["cutoff_year"] is None


def test_the_headline_gives_what_was_left_out():
    assert headlines._priorart({"count": 3, "found": 6, "excluded_self": 1,
                                "excluded_later": 2, "cutoff_year": 2022}) == (
        "Found 3 related papers. Left out: this paper itself (1), "
        "2 published after 2022.")
    assert headlines._priorart({"count": 2, "found": 2, "excluded_self": 0,
                                "excluded_later": 0, "cutoff_year": 2022}) == (
        "Found 2 related papers.")
    assert headlines._priorart({"count": 0, "found": 1, "excluded_self": 1,
                                "excluded_later": 0, "cutoff_year": None}) == (
        "The search found no related papers. Left out: this paper itself (1).")
    # Results written before this change carry only the count.
    assert headlines._priorart({"count": 4}) == "Found 4 related papers."
