"""Hand the assembled paper to the Draft page, so the checking agents can read it.

The paper is saved as one library record with the text of what is ticked and
written, and its sections. No model, no network. The record is marked as
written by this tool (``parse_source`` is ``paper-writer``), so it is never
counted as a paper that was read, and the writer never cites it.
"""
from __future__ import annotations

import hashlib
from datetime import datetime, timezone

from research_companion import store
from research_companion.paperwriter.assemble import assemble
from research_companion.paperwriter.project import HANDOFF_SOURCE


class HandoffError(ValueError):
    """The paper could not be handed over, with a plain reason. Nothing was saved."""


def draft_paper_id(project: dict) -> str:
    """One record per paper project: handing over again replaces its text."""
    return f"paperwriter:{project['id']}"


def draft_text(project: dict) -> tuple[str, dict]:
    """The assembled paper as plain text, and the sections that tile it.

    Headings are numbered as in a typeset paper, tables are written out row
    by row and the reference list is included, so the checks that read a
    draft's text find what they look for. A section that is not written is
    left out; no placeholder text is put in its place.
    """
    paper = assemble(project)
    groups: list[dict] = [{"title": "", "lines": [paper["title"], ""], "numbered": False}]
    for block in paper["blocks"]:
        kind, lines = block["type"], groups[-1]["lines"]
        if kind == "heading":
            groups.append({"title": block["text"], "lines": [],
                           "numbered": block["text"].strip().lower() != "abstract"})
        elif kind == "missing":
            groups[-1]["missing"] = True
        elif kind in ("byline", "paragraph"):
            lines += [block["text"], ""]
        elif kind == "table":
            lines.append(f"Table {block['number']}: {block['caption']}")
            lines.append("  ".join(block["columns"]))
            lines += ["  ".join(str(c) for c in row) for row in block["rows"]]
            lines.append("")
        elif kind == "figure":
            lines += [f"Figure {block['number']}: {block['caption']}", ""]
        elif kind == "references":
            groups.append({"title": "References", "numbered": False,
                           "lines": [f"[{r['n']}] {r['text']}" for r in block["items"]]})

    parts: list[tuple[str, str]] = []            # (section title, text)
    number = 0
    for group in groups:
        if group.get("missing") and not group["lines"]:
            continue
        head = []
        if group["title"]:
            number += 1 if group["numbered"] else 0
            head = [f"{number} {group['title']}" if group["numbered"] else group["title"], ""]
        parts.append((group["title"], "\n".join(head + group["lines"]).rstrip() + "\n\n"))

    text = "".join(body for _, body in parts)
    records, pos = [], 0
    for i, (name, body) in enumerate(parts, start=1):
        records.append({"section_id": f"s{i}", "title": name or paper["title"], "level": 1,
                        "parent": None, "char_start": pos, "char_end": pos + len(body)})
        pos += len(body)
    payload = {"version": 1, "text_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
               "method": HANDOFF_SOURCE, "sections": records}
    return text, payload


def save_as_draft(project: dict) -> dict:
    """Save the assembled paper as a library record and return its id.

    Does not set the draft: the caller does, the same way every other draft
    is set, so the journey record is made in one place.
    """
    paper = assemble(project)
    if not paper["stats"]["sections_written"]:
        raise HandoffError("No ticked section is written yet, so there is no paper to check.")
    text, sections = draft_text(project)
    paper_id = draft_paper_id(project)
    existing = store.PaperMetadata.load(paper_id)
    abstract = next(((project.get("sections") or {}).get(s["id"], {}).get("text", "")
                     for s in project.get("outline") or []
                     if s.get("kind") == "abstract" and s.get("include", True)), "")
    store.PaperMetadata(
        paper_id=paper_id,
        title=project.get("title", ""),
        authors=[a.strip() for a in (project.get("authors") or "").split(",") if a.strip()],
        year=datetime.now(timezone.utc).year,
        abstract=abstract,
        source_url="",
        added_at=(existing.added_at if existing else "")
        or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        parse_source=HANDOFF_SOURCE,
        full_text_available=True,
    ).save()
    # A model's reading belongs to the text it read. When the paper changed,
    # the old reading would be offered to the checks as a reading of this one.
    reading_dropped = (store.load_text(paper_id) or "") != text and drop_reading(paper_id)
    store.save_text(paper_id, text)
    store.save_sections(paper_id, sections)
    stats = paper["stats"]
    return {"paper_id": paper_id, "words": len(text.split()),
            "sections_written": stats["sections_written"],
            "sections_missing": stats["sections_missing"],
            "reading_dropped": bool(reading_dropped)}


def drop_reading(paper_id: str) -> bool:
    """Remove the saved model reading of *paper_id*. True when there was one."""
    folder = store.paper_dir(paper_id)
    path = folder / "extraction.json" if folder is not None else None
    if path is None or not path.exists():
        return False
    path.unlink()
    return True


def was_read(paper_id: str) -> bool:
    """Whether a model's reading of the handed-over paper is saved."""
    from research_companion.prompts import extraction_prompt_sha256

    return store.load_extraction(paper_id, prompt_sha=extraction_prompt_sha256()) is not None
