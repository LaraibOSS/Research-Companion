"""ResultsCheckAgent: reported numbers looked up in the researcher's own files.

Thin wrapper around results_check.check_results. No model and no network: the
paper's text is compared with the logs and result files in a folder the
researcher names.

When it cannot run (no folder, the folder is missing, the paper has no text)
the result is "not checked" with the reason and an empty list. It is never a
list of every number marked as missing.
"""
from __future__ import annotations

import asyncio

from research_companion.agents import events
from research_companion.agents.base import Agent, AgentContext, AgentResult


def _not_checked(reason: str) -> dict:
    from research_companion.results_check import LIMITS

    return {"checked": False, "items": [],
            "counts": {"reported": 0, "found": 0, "not_found": 0},
            "files_read": [], "files_skipped": [], "limits": list(LIMITS),
            "summary": f"Not checked: {reason}"}


class ResultsCheckAgent(Agent):
    name = "results"
    role = "Looks for each number the paper reports in the logs and result files you supply."
    depends_on = ("ingest",)

    async def run(self, ctx: AgentContext) -> AgentResult:
        from research_companion.results_check import check_results
        from research_companion.store import load_text

        folder = str(ctx.data.get("_results_folder") or "").strip()
        text = load_text(ctx.paper_id)
        if not folder:
            report = _not_checked("no results folder was given.")
        elif not text:
            report = _not_checked("this paper has no text to read.")
        else:
            try:
                # Up to a few thousand files are read; keep that off the event loop.
                report = await asyncio.to_thread(check_results, text, folder)
            except FileNotFoundError:
                report = _not_checked(f"{folder} is not a folder.")
            except OSError as exc:
                report = _not_checked(f"{folder} could not be read ({exc.__class__.__name__}).")
        report = {**report, "folder": folder}

        await ctx.bus.publish(events.Finding(
            agent=self.name, kind="results",
            summary=report["summary"],
            data={"checked": report["checked"], **report["counts"]},
        ))
        return AgentResult(agent=self.name, ok=True, data=report)
