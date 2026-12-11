"""IngestAgent: load the paper's cached extraction and build the knowledge graph."""
from __future__ import annotations

from research_companion.agents import events
from research_companion.agents.base import Agent, AgentContext, AgentResult


def _written_here(paper_id: str) -> bool:
    """Whether *paper_id* is text the paper writer handed over, with text to check."""
    from research_companion.paperwriter.project import HANDOFF_SOURCE
    from research_companion.store import PaperMetadata, load_text

    meta = PaperMetadata.load(paper_id)
    return bool(meta and meta.parse_source == HANDOFF_SOURCE and load_text(paper_id))


class IngestAgent(Agent):
    name = "ingest"
    role = "Loads the paper and builds the cross-paper knowledge graph."

    async def run(self, ctx: AgentContext) -> AgentResult:
        from research_companion.graph import build_graph
        from research_companion.prompts import extraction_prompt_sha256
        from research_companion.store import load_extraction

        ext = load_extraction(ctx.paper_id, prompt_sha=extraction_prompt_sha256())
        not_read = ext is None and _written_here(ctx.paper_id)
        if not_read:
            # A paper handed over by the paper writer has its text and no
            # model's summary of it. The checks that read the text can run;
            # the ones that start from its concepts get none, and say what
            # they searched with. It is reported as not read, never as read.
            ext = {}
        if ext is None:
            return AgentResult(
                agent=self.name, ok=False,
                error=f"no extraction for {ctx.paper_id}; run `research-companion build` first",
            )
        graph = build_graph()
        ctx.data["_graph"] = graph
        ctx.data["_extraction"] = ext
        data = {"graph_nodes": graph.number_of_nodes(), "graph_edges": graph.number_of_edges()}
        if not_read:
            data["not_read_by_model"] = True
        await ctx.bus.publish(events.Finding(
            agent=self.name, kind="graph_built",
            summary=f"graph: {data['graph_nodes']} nodes / {data['graph_edges']} edges",
            data=data,
        ))
        return AgentResult(agent=self.name, ok=True, data=data)
