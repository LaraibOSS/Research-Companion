"""Tests for IngestAgent — loads extraction and builds the knowledge graph."""
from __future__ import annotations

import pytest

from research_companion import store
from research_companion.agents import events
from research_companion.agents.base import AgentContext
from research_companion.agents.bus import Bus
from research_companion.agents.ingest import IngestAgent
from research_companion.prompts import extraction_prompt_sha256


def _seed(paper_id="local:ingest0001", extraction=None):
    store.PaperMetadata(paper_id=paper_id, title="Seed Paper", authors=["A"]).save()
    store.save_extraction(
        paper_id,
        extraction or {"concepts": [{"name": "RAG", "definition": "d"}],
                       "methods": [], "datasets": [], "claims": [], "results": [],
                       "related_work": []},
        prompt_sha=extraction_prompt_sha256(),
    )
    return paper_id


@pytest.mark.asyncio
async def test_ingest_builds_graph_and_publishes_finding():
    paper_id = _seed()
    ctx = AgentContext(paper_id=paper_id, bus=Bus(), data={})
    result = await IngestAgent().run(ctx)
    assert result.ok
    assert result.data["graph_nodes"] > 0
    assert result.data["graph_edges"] >= 0
    assert "_graph" in ctx.data and "_extraction" in ctx.data
    assert any(isinstance(e, events.Finding) and e.kind == "graph_built"
               for e in ctx.bus.history)


@pytest.mark.asyncio
async def test_ingest_fails_cleanly_without_extraction():
    ctx = AgentContext(paper_id="local:doesnotexist", bus=Bus(), data={})
    result = await IngestAgent().run(ctx)
    assert not result.ok
    assert "research-companion build" in result.error


@pytest.mark.asyncio
async def test_a_paper_the_writer_handed_over_is_loaded_and_reported_as_not_read():
    """Seen in the browser: the Reader refused such a paper for having no
    extraction, and every check that depends on the Reader was skipped."""
    from research_companion.agents.headlines import headline as headline_of

    store.PaperMetadata(paper_id="paperwriter:pp-1", title="Mine", authors=[],
                        parse_source="paper-writer").save()
    store.save_text("paperwriter:pp-1", "Mine\n\n1 Introduction\n\nSome text.\n")
    ctx = AgentContext(paper_id="paperwriter:pp-1", bus=Bus(), data={})
    result = await IngestAgent().run(ctx)
    assert result.ok and result.data["not_read_by_model"] is True
    assert ctx.data["_extraction"] == {}
    headline = headline_of("ingest", result.data)
    assert headline.startswith("Loaded the paper's text. No model has read it")
    assert "Read the paper" not in headline


@pytest.mark.asyncio
async def test_a_handed_over_record_with_no_text_and_any_other_unread_paper_still_fail():
    store.PaperMetadata(paper_id="paperwriter:pp-2", title="Empty", authors=[],
                        parse_source="paper-writer").save()
    store.PaperMetadata(paper_id="local:unread", title="A PDF", authors=[], parse_source="docling").save()
    store.save_text("local:unread", "Some text.")
    for paper_id in ("paperwriter:pp-2", "local:unread"):
        result = await IngestAgent().run(AgentContext(paper_id=paper_id, bus=Bus(), data={}))
        assert not result.ok and "research-companion build" in result.error
