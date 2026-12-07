"""Write tests/js/fixtures_agent_result.json: the results panel's input, made
by running the real reference check and `lane_detail`, not written by hand.

    python scripts/generate_agent_result_fixture.py
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

from research_companion.agents.base import AgentContext
from research_companion.agents.bus import Bus
from research_companion.agents.citation import CitationAgent
from research_companion.agents.findings import lane_detail

TITLES = ["Attention Is All You Need", "Wrong Title For A Real Paper",
          "A <b>Totally</b> Fabricated Paper", "Lost In The Outage"]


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


def build() -> dict:
    ctx = AgentContext(paper_id="local:x", bus=Bus(), data={})
    ctx.data["_extraction"] = {"related_work": TITLES}
    ctx.data["_lookup"] = _lookup
    result = asyncio.run(CitationAgent().run(ctx))
    detail = lane_detail("citation", {"ok": True, "error": "", "data": result.data})
    detail["title"] = "Reference checker"
    detail["paper_id"] = "local:x"
    return {
        "done": detail,
        "failed": {**lane_detail("citation", {"ok": False, "error": "boom <x>"}),
                   "title": "Reference checker"},
        "not_run": {**lane_detail("citation", None), "title": "Reference checker"},
    }


if __name__ == "__main__":
    out = Path(__file__).resolve().parents[1] / "tests" / "js" / "fixtures_agent_result.json"
    out.write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {out}")
