"""With no prior art to compare against, a contribution is not assessed.

When the prior-art search found nothing, the model was still asked, and its
prompt says "if none is similar, verdict is novel": the emptiest search gave
the most flattering answer.
"""
from __future__ import annotations

import json

import pytest

from research_companion import store
from research_companion.agents.base import AgentContext
from research_companion.agents.bus import Bus
from research_companion.agents.novelty import NO_PRIOR_ART_RATIONALE, NoveltyAgent


@pytest.mark.asyncio
async def test_with_no_prior_art_a_contribution_is_unassessed_and_the_model_is_not_asked():
    pid = "local:cut5"
    store.PaperMetadata(paper_id=pid, title="T", authors=[]).save()
    store.save_text(pid, "We propose GraphNov, a graph novelty checker.")
    prompts = []

    def llm(prompt):
        prompts.append(prompt)
        if len(prompts) > 1:
            return json.dumps({"verdict": "novel", "confidence": 0.9})
        return json.dumps({"claims": [{"text": "GraphNov", "kind": "method",
                                       "evidence_quote": "We propose GraphNov"}]})

    ctx = AgentContext(paper_id=pid, bus=Bus(), data={})
    ctx.data["_priorart_papers"] = []
    ctx.data["_llm"] = llm
    result = await NoveltyAgent().run(ctx)

    assert result.ok
    (claim,) = result.data["claims"]
    assert claim["verdict"] == "unassessed"
    assert claim["confidence"] == 0.0
    assert claim["rationale"] == NO_PRIOR_ART_RATIONALE
    assert claim["evidence_verified"] is True
    assert result.data["counts"] == {"unassessed": 1}
    assert len(prompts) == 1  # the extraction only


def test_the_reason_says_an_empty_search_is_not_evidence():
    assert NO_PRIOR_ART_RATIONALE == (
        "The search found no earlier work to compare against, so this "
        "contribution was not assessed. That is not evidence it is new.")


def test_a_claim_with_no_verdict_is_not_treated_as_novel_by_severity():
    from research_companion.agents.severity import rank_findings

    (finding,) = rank_findings(novelty={"claims": [{"text": "c", "evidence_verified": False}]})
    assert finding["evidence"] == {"verdict": "unassessed"}
