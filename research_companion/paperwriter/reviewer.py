"""A reviewer's read of the drafted paper: one model call, every concern quoted.

A model may judge; it may not be taken at its word. Each concern has to name
a section and quote the words it rests on, and code looks for those words in
that section. A concern whose quote is not there is kept and marked, so the
count the researcher sees is of everything the model said, not only of what
survived.
"""
from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

from research_companion.paperwriter.outline import parse_json_object
from research_companion.paperwriter.write import WriteError, quote_in
from research_companion.prompts import PAPER_REVIEW_SEVERITIES, format_paper_review_prompt

MAX_PAPER_CHARS = 28000
MAX_CONCERNS = 10
UNREADABLE = "The model's answer could not be read as a review. Nothing was changed."


def _paper_text(project: dict) -> tuple[list[dict], str, int]:
    """The ticked, written sections; their text as given to the model; and
    how many sections were shortened to fit."""
    sections = project.get("sections") or {}
    parts = [{"id": s["id"], "title": s.get("title", ""), "text": sections[s["id"]]["text"]}
             for s in project.get("outline") or []
             if s.get("include", True) and (sections.get(s["id"]) or {}).get("text")]
    if not parts:
        return [], "", 0
    each = max(1200, MAX_PAPER_CHARS // len(parts))
    shortened = sum(1 for p in parts if len(p["text"]) > each)
    text = "\n\n".join(f"## {p['title']}\n{p['text'][:each]}" for p in parts)
    return parts, text, shortened


def reviewer_read(project: dict, llm: Callable[[str], str]) -> dict:
    """Ask for a reviewer's concerns with ONE model call and check each quote.

    The review is stored in ``project["review"]`` (the caller saves it).
    Raises WriteError, leaving the project untouched, when no section is
    written or the answer is unusable.
    """
    parts, text, shortened = _paper_text(project)
    if not parts:
        raise WriteError("No section is written yet, so there is nothing to review.")
    data = parse_json_object(llm(format_paper_review_prompt(
        title=project.get("title", ""), venue=project.get("venue", ""), paper=text)))
    raw = (data or {}).get("concerns")
    if not isinstance(raw, list):
        raise WriteError(UNREADABLE)
    by_title = {p["title"].strip().lower(): p for p in parts}
    concerns = []
    for item in raw[:MAX_CONCERNS]:
        if not isinstance(item, dict):
            raise WriteError(UNREADABLE)
        severity = str(item.get("severity", "")).strip().lower()
        concern = str(item.get("concern", "")).strip()
        if severity not in PAPER_REVIEW_SEVERITIES or not concern:
            raise WriteError(UNREADABLE)
        part = by_title.get(str(item.get("section", "")).strip().lower())
        quote = str(item.get("quote", "")).strip()
        found = bool(part and quote and quote_in(quote, part["text"]))
        concerns.append({
            "section_id": part["id"] if part else "",
            "section": part["title"] if part else "",
            "severity": severity,
            "concern": concern,
            "suggestion": str(item.get("suggestion", "")).strip(),
            "quote": quote,
            "quote_found": found,
        })
    review = {
        "concerns": concerns,
        "counts": {"concerns": len(concerns),
                   "quote_found": sum(1 for c in concerns if c["quote_found"]),
                   "dropped": max(0, len(raw) - MAX_CONCERNS)},
        "sections_read": len(parts),
        "sections_shortened": shortened,
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    project["review"] = review
    return review
