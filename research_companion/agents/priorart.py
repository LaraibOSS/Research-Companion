"""PriorArtAgent: find and map related work for the paper."""
from __future__ import annotations

import asyncio
import re

from research_companion.agents import events
from research_companion.agents.base import Agent, AgentContext, AgentResult


def _title_key(title: str) -> str:
    return re.sub(r"[^a-z0-9]", "", (title or "").lower())


def _arxiv_key(value: str | None) -> str:
    """An arXiv id without its prefix or version, or "" when it is not one."""
    m = re.fullmatch(r"(?:arxiv:)?(\d{4}\.\d{4,5})(?:v\d+)?", (value or "").strip().lower())
    return m.group(1) if m else ""


def split_prior_art(found: list, *, title: str, paper_id: str, year: int | None):
    """Sort search results into prior art, the paper itself, and later work.

    A published paper is in the catalogues it is searched in, so the search
    returns it; left in, it "anticipates" its own contributions. A result is
    the paper when it carries the paper's arXiv id, or when the two titles are
    the same once case and punctuation are removed. A longer or shorter title
    is a different paper.

    Work dated after the paper's year did not come before it. Work from the
    same year is kept, because the year alone cannot say which came first,
    and so is undated work. Without the paper's year nothing is cut.

    Returns ``(kept, n_self, n_later)``.
    """
    own_title, own_arxiv = _title_key(title), _arxiv_key(paper_id)
    kept, n_self, n_later = [], 0, 0
    for p in found:
        p_arxiv = _arxiv_key(getattr(p, "arxiv_id", None))
        same_id = bool(own_arxiv) and p_arxiv == own_arxiv
        same_title = bool(own_title) and _title_key(getattr(p, "title", "")) == own_title
        # Two different arXiv ids are two papers, even under one title.
        if same_id or (same_title and not (own_arxiv and p_arxiv)):
            n_self += 1
            continue
        p_year = getattr(p, "year", None)
        if year is not None and isinstance(p_year, int) and p_year > year:
            n_later += 1
            continue
        kept.append(p)
    return kept, n_self, n_later


class PriorArtAgent(Agent):
    name = "priorart"
    role = "Searches scholarly databases for related work relevant to the paper."
    depends_on = ("ingest",)

    async def run(self, ctx: AgentContext) -> AgentResult:
        from research_companion.discover import search_topic_with_fallback
        from research_companion.store import PaperMetadata

        meta = PaperMetadata.load(ctx.paper_id)
        title = meta.title if meta else ""
        concepts = [c.get("name", "") for c in ctx.data["_extraction"].get("concepts", [])]
        query = " ".join([title] + [c for c in concepts[:3] if c]).strip()

        search = ctx.data.get("_search") or (lambda q: search_topic_with_fallback(q, limit=15))
        results = await asyncio.to_thread(search, query)
        year = meta.year if meta else None
        found, n_self, n_later = split_prior_art(
            results, title=title, paper_id=ctx.paper_id, year=year)
        ctx.data["_priorart_papers"] = found
        papers = [
            {"title": p.title, "year": p.year,
             "id": p.arxiv_id or p.doi or p.s2_id or ""}
            for p in found
        ]
        await ctx.bus.publish(events.Finding(
            agent=self.name, kind="prior_art",
            summary=f"{len(papers)} related papers found",
            data={"count": len(papers)},
        ))
        return AgentResult(agent=self.name, ok=True, data={
            "count": len(papers), "papers": papers,
            # The words that were searched for, so an off-topic list can be traced.
            "query": query,
            # What the search returned, and what was set aside from it.
            "found": len(results), "excluded_self": n_self,
            "excluded_later": n_later, "cutoff_year": year})
