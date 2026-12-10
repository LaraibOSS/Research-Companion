"""Tests for CitationAgent — wraps the deterministic reference validator."""
from __future__ import annotations

import pytest

from research_companion.agents import events
from research_companion.agents.base import AgentContext
from research_companion.agents.bus import Bus
from research_companion.agents.citation import CitationAgent


def _ctx_with_extraction(related_work, lookup):
    ctx = AgentContext(paper_id="local:x", bus=Bus(), data={})
    ctx.data["_extraction"] = {"related_work": related_work}
    ctx.data["_lookup"] = lookup
    return ctx


def _known_title_lookup(known):
    def _lookup(ref):
        if known.lower() in ref.title.lower():
            return {"title": ref.title, "authors": [], "year": 2017,
                    "doi": None, "arxiv_id": None}
        return None
    return _lookup


@pytest.mark.asyncio
async def test_citation_agent_reports_counts_and_flags_bad_refs():
    ctx = _ctx_with_extraction(
        ["Attention Is All You Need", "A Totally Fabricated Paper"],
        _known_title_lookup("Attention Is All You Need"),
    )
    result = await CitationAgent().run(ctx)
    assert result.ok
    assert result.data["counts"] == {"verified": 1, "suspect": 0, "unverified": 1}
    bad = [e for e in ctx.bus.history
           if isinstance(e, events.Finding) and e.kind == "bad_reference"]
    assert len(bad) == 1
    assert "Fabricated" in bad[0].summary
    reports = [e for e in ctx.bus.history
               if isinstance(e, events.Finding) and e.kind == "citation_report"]
    assert len(reports) == 1


@pytest.mark.asyncio
async def test_citation_agent_empty_bibliography_is_ok():
    ctx = _ctx_with_extraction([], _known_title_lookup("x"))
    result = await CitationAgent().run(ctx)
    assert result.ok
    assert result.data["counts"] == {"verified": 0, "suspect": 0, "unverified": 0}


@pytest.mark.asyncio
async def test_citation_report_finding_carries_references():
    ctx = _ctx_with_extraction(["Attention Is All You Need"],
                               _known_title_lookup("Attention Is All You Need"))
    await CitationAgent().run(ctx)
    report = next(e for e in ctx.bus.history
                  if isinstance(e, events.Finding) and e.kind == "citation_report")
    assert report.data["references"][0]["status"] == "verified"


# -- which list is checked ----------------------------------------------------------
#
# The agent used to check the works named in the model's summary of the paper
# ("Geiping et al. 2025"), not the paper's reference list. On a real draft with
# 19 references it looked up 9, none with a title, and reported 6 as not found.

_PAPER_TEXT = """Introduction
We build on prior work (Graves 2016).

References
A. Graves. Adaptive Computation Time for Recurrent Neural Networks. arXiv:1603.08983 , 2016.
M. Dehghani, S. Gouws, O. Vinyals. Universal Transformers. ICLR , 2019.
P. Clark et al. Think You Have Solved Question Answering? Try ARC. arXiv:1803.05457 , 2018.
C. Clark et al. BoolQ: Exploring the Surprising Difficulty of Natural Yes/No Questions. NAACL , 2019.
7
"""


def _run_with_text(monkeypatch, text, related_work):
    import asyncio

    from research_companion import store

    monkeypatch.setattr(store, "load_text", lambda _pid: text)
    seen = []

    def _lookup(ref):
        seen.append(ref)
        return None

    ctx = _ctx_with_extraction(related_work, _lookup)
    result = asyncio.run(CitationAgent().run(ctx))
    assert result.ok
    return result.data, seen


def test_the_papers_own_reference_list_is_checked_not_the_summary(monkeypatch):
    data, seen = _run_with_text(monkeypatch, _PAPER_TEXT, ["Graves 2016", "Dehghani et al. 2019"])
    assert data["source"] == "bibliography"
    assert len(data["references"]) == 4
    assert [r.arxiv_id for r in seen] == ["1603.08983", None, "1803.05457", None]


def test_each_reference_is_listed_by_its_title_not_its_authors(monkeypatch):
    data, _seen = _run_with_text(monkeypatch, _PAPER_TEXT, [])
    assert [r["title"] for r in data["references"]] == [
        "Adaptive Computation Time for Recurrent Neural Networks",
        "Universal Transformers",
        "Think You Have Solved Question Answering? Try ARC",
        "BoolQ: Exploring the Surprising Difficulty of Natural Yes/No Questions",
    ]


def test_lines_that_could_not_be_read_are_counted(monkeypatch):
    data, _seen = _run_with_text(monkeypatch, _PAPER_TEXT, [])
    assert data["n_unparsed"] == 1


def test_the_summary_is_used_only_when_no_reference_list_can_be_read(monkeypatch):
    data, seen = _run_with_text(monkeypatch, "A paper with no bibliography heading.",
                                ["Attention Is All You Need"])
    assert data["source"] == "summary" and data["n_unparsed"] == 0
    assert [r.title for r in seen] == ["Attention Is All You Need"]


def test_no_text_and_no_summary_is_reported_as_nothing_to_check(monkeypatch):
    data, seen = _run_with_text(monkeypatch, "", [])
    assert data["source"] == "none" and data["references"] == [] and seen == []
