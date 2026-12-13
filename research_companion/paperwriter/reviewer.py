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


def to_address(project: dict) -> dict:
    """Which sections a revision could answer the reviewer in, and which
    concerns are left out and why.

    A concern is passed on only when its quote was found in a section that is
    ticked, written and unchanged since the review. A concern with no quote
    in the paper is one model's unanchored remark; a section edited since may
    no longer say what was quoted. Both are counted, not silently dropped.
    """
    review = project.get("review") or {}
    sections = project.get("sections") or {}
    ticked = {s["id"] for s in project.get("outline") or [] if s.get("include", True)}
    by_section: dict[str, list[dict]] = {}
    not_quoted = changed = 0
    for c in review.get("concerns") or []:
        section = sections.get(c.get("section_id") or "") or {}
        if not c.get("quote_found") or c.get("section_id") not in ticked or not section.get("text"):
            not_quoted += 1
        elif (section.get("updated_at") or "") > (review.get("at") or ""):
            changed += 1
        else:
            by_section.setdefault(c["section_id"], []).append(c)
    order = [s["id"] for s in project.get("outline") or [] if s["id"] in by_section]
    return {"sections": [{"section_id": sid, "concerns": len(by_section[sid])} for sid in order],
            "concerns": sum(len(v) for v in by_section.values()),
            "left_out_not_quoted": not_quoted, "left_out_changed": changed}


def address(project: dict, section_id: str, llm: Callable[[str], str]) -> dict:
    """Revise one section to answer the reviewer's concerns about it, with
    ONE model call. The revision is kept only when the check finds no more
    problems in it than in the text it replaces."""
    from research_companion.paperwriter.write import revise_section

    review = project.get("review") or {}
    wanted = {s["section_id"] for s in to_address(project)["sections"]}
    if section_id not in wanted:
        raise WriteError("The reviewer raised no concern quoted from this section as it stands now.")
    concerns = [c for c in review.get("concerns") or []
                if c.get("section_id") == section_id and c.get("quote_found")]
    instruction = "Answer these concerns from a reviewer. Do not add results, numbers or citations.\n" + "\n".join(
        f"- ({c['severity']}) About the words \"{c['quote']}\": {c['concern']}"
        + (f" Suggested: {c['suggestion']}" if c.get("suggestion") else "") for c in concerns)
    return revise_section(project, section_id, instruction, llm, only_if_no_worse=True,
                          why=f"reviewer:{len(concerns)}")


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
