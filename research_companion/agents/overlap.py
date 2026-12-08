"""OverlapAgent: deterministic near-duplicate lane (local library only).

Thin blackboard wrapper around overlap.near_duplicate_passages — no LLM,
always-on in review. Compares the paper against the rest of the local library
and flags near-duplicate passages. An opt-in paraphrase (semantic) pass can
additionally run here, gated by the `semantic_overlap` setting: it uses local
embeddings by default and only reaches a remote embedding backend with the
user's explicit `semantic_overlap_allow_remote` consent. The opt-in,
consent-gated external similarity check is deliberately NOT run here (see the
`check-overlap --external` CLI): the always-on review never sends text off
the machine unless the user has turned semantic overlap on.
"""
from __future__ import annotations

from research_companion.agents import events
from research_companion.agents.base import Agent, AgentContext, AgentResult


class OverlapAgent(Agent):
    name = "overlap"
    role = "Flags passages that near-duplicate another paper in your local library."
    depends_on = ("ingest",)

    async def run(self, ctx: AgentContext) -> AgentResult:
        from research_companion.overlap import near_duplicate_passages
        from research_companion.store import list_papers, load_text

        target = load_text(ctx.paper_id) or ""
        corpus = [
            (p.paper_id, load_text(p.paper_id) or "")
            for p in list_papers()
            if p.paper_id != ctx.paper_id
        ]
        result = near_duplicate_passages(target, corpus)
        result = self._maybe_semantic(
            ctx.paper_id, [pid for pid, _ in corpus], result)

        data = {"n_passages": result["summary"]["n_passages"],
                "papers": result["summary"]["papers"]}
        if "n_semantic" in result["summary"]:
            data["n_semantic"] = result["summary"]["n_semantic"]

        await ctx.bus.publish(events.Finding(
            agent=self.name, kind="overlap",
            summary=result["summary"]["text"],
            data=data,
        ))
        return AgentResult(agent=self.name, ok=True, data=result)

    @staticmethod
    def _maybe_semantic(paper_id: str, corpus_ids: list[str], lexical: dict) -> dict:
        """Opt-in paraphrase pass.

        Off -> the lexical result returned untouched, so the default output
        is byte-identical to the lexical-only detector.

        On -> the result says what happened in ``summary["paraphrase"]``:
        ``{"state": "ran", "backend": ...}`` or ``{"state": "not_run",
        "reason": ...}``. A pass that was asked for and could not run used to
        leave a result identical to one that ran and found nothing. The lane
        still never crashes: the lexical findings are kept either way.
        """
        try:
            from research_companion import embed, semoverlap, settings

            s = settings.get_settings()
            if not s.get("semantic_overlap"):
                return lexical
        except Exception:
            # Cannot tell whether the pass was asked for; nothing to report.
            return lexical
        try:
            allow_remote = bool(s.get("semantic_overlap_allow_remote"))
            model = s.get("embed_model") or embed.DEFAULT_EMBED_MODEL
            resolved = embed.resolve_embedder(model=model, allow_remote=allow_remote)
            if resolved is None:
                return _paraphrase_not_run(
                    lexical,
                    "no embedding model is available on this machine, and "
                    + ("no token is set for the remote one" if allow_remote
                       else "using a remote one is not allowed"))
            embed_fn, label = resolved
            raw_threshold = s.get("semantic_overlap_threshold")
            threshold = float(raw_threshold if raw_threshold is not None
                              else semoverlap.DEFAULT_SEMANTIC_THRESHOLD)
            semantic = semoverlap.collect_semantic_findings(
                paper_id, corpus_ids, embed_fn=embed_fn, embed_model=model,
                threshold=threshold)
            merged = semoverlap.merge_overlap_results(lexical, semantic)
            merged["summary"]["paraphrase"] = {"state": "ran", "backend": label}
            return merged
        except Exception as exc:
            return _paraphrase_not_run(
                lexical, f"the embedding step failed ({type(exc).__name__})")


def _paraphrase_not_run(lexical: dict, reason: str) -> dict:
    """A copy of the lexical result that records the paraphrase pass was asked
    for and did not run. The summary line says so too, because that line is the
    card's headline."""
    summary = dict(lexical.get("summary") or {})
    summary["paraphrase"] = {"state": "not_run", "reason": reason}
    text = summary.get("text") or "no near-duplicate passages found"
    summary["text"] = f"{text}; the check for reworded passages did not run"
    return {**lexical, "summary": summary}
