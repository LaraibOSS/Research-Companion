"""BenchmarkAgent: suggest evaluation benchmarks by mining the knowledge graph
for dataset nodes and counting how many related (prior-art) papers mention each.
Fully deterministic - no LLM.
"""
from __future__ import annotations

import re

from research_companion.agents import events
from research_companion.agents.base import Agent, AgentContext, AgentResult


class BenchmarkAgent(Agent):
    name = "benchmark"
    role = "Suggests evaluation benchmarks used by related work, mined from the graph."
    depends_on = ("ingest", "priorart")

    async def run(self, ctx: AgentContext) -> AgentResult:
        graph = ctx.data["_graph"]
        prior = ctx.data.get("_priorart_papers") or []
        prior_texts = [f"{p.title} {p.abstract}".lower() for p in prior]

        suggestions = []
        for node, attrs in graph.nodes(data=True):
            if attrs.get("kind") != "dataset":
                continue
            label = str(attrs.get("label") or node)
            # A whole-word match. Matched anywhere in the text, "ARC" was
            # counted in every abstract containing "search" or "research".
            name_re = re.compile(r"(?<![a-z0-9])" + re.escape(label.lower()) + r"(?![a-z0-9])")
            mentions = sum(1 for t in prior_texts if name_re.search(t))
            others = [p for p in attrs.get("papers") or [] if p != ctx.paper_id]
            suggestions.append({
                "name": label,
                "graph_degree": graph.degree(node),
                "prior_art_mentions": mentions,
                # Whether the paper being checked already uses it, and how
                # many other papers in the library do.
                "in_paper": graph.has_edge(ctx.paper_id, node),
                "library_papers": len(others),
            })
        suggestions.sort(key=lambda s: (-s["prior_art_mentions"], -s["library_papers"],
                                        -s["graph_degree"], s["name"]))

        await ctx.bus.publish(events.Finding(
            agent=self.name, kind="benchmarks",
            summary=f"{len(suggestions)} benchmark(s) suggested",
            data={"count": len(suggestions)},
        ))
        return AgentResult(agent=self.name, ok=True, data={"suggestions": suggestions})
