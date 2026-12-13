"""What in the assembled paper could not be verified. No model, no network.

Each part says how much was looked at as well as what was found, and a part
that could not run says so instead of reporting nothing found.
"""
from __future__ import annotations

from research_companion import store
from research_companion.paperwriter import literature
from research_companion.paperwriter.assemble import assemble

OFTEN_CITED = 2
NUMBERS_NOTE = ("Only numbers with a decimal point or a percent sign and at least three "
                "significant digits are looked up. A number that is not found may come from "
                "a run that is not in your results folder; it is not called wrong.")


def _often_cited_not_cited(cited: set[str]) -> dict:
    """Library papers that several other library papers cite, and this paper does not."""
    try:
        from research_companion.graph import load_graph
        graph = load_graph()
    except Exception as exc:  # noqa: BLE001 - reported, not hidden
        return {"checked": False, "reason": f"The library graph could not be read ({type(exc).__name__})."}
    draft_id = store.get_draft_paper_id()
    cited_by: dict[str, set[str]] = {}
    for a, b, data in graph.edges(data=True):
        if data.get("relation") != "cites":
            continue
        citing = data.get("citing")
        target = b if citing == a else a
        if citing and citing != draft_id:
            cited_by.setdefault(target, set()).add(citing)
    titles = {p.paper_id: p.title for p in store.list_papers()}
    missing = [{"paper_id": pid, "title": titles.get(pid, pid), "cited_by": len(who)}
               for pid, who in cited_by.items()
               if len(who) >= OFTEN_CITED and pid not in cited and pid != draft_id and pid in titles]
    missing.sort(key=lambda m: (-m["cited_by"], m["title"]))
    library = [pid for pid in titles if pid != draft_id]
    return {"checked": True, "papers": len(library),
            "cited": sum(1 for pid in library if pid in cited), "missing": missing}


def _overlap(text: str) -> dict:
    from research_companion.overlap import near_duplicate_passages

    draft_id = store.get_draft_paper_id()
    corpus = []
    for paper in store.list_papers():
        if paper.paper_id == draft_id:
            continue
        body = store.load_text(paper.paper_id)
        if body:
            corpus.append((paper.paper_id, body))
    if not corpus:
        return {"checked": False, "reason": "No library paper has text to compare with."}
    if not text.strip():
        return {"checked": False, "reason": "No section has been written yet."}
    result = near_duplicate_passages(text, corpus)
    titles = {p.paper_id: p.title for p in store.list_papers()}
    findings = [{"title": titles.get(f["matched_paper_id"], f["matched_paper_id"]),
                 "score": f["score"], "snippet": f["snippet"]} for f in result.get("findings") or []]
    return {"checked": True, "papers_compared": len(corpus), "findings": findings,
            "summary": result.get("summary")}


def _venue(project: dict, plain: str, abstract: str) -> dict:
    name = (project.get("venue") or "").strip()
    if not name:
        return {"checked": False, "reason": "No target venue is set."}
    from research_companion.compliance import check_compliance
    from research_companion.venues import get_venue

    venue = get_venue(name)
    if venue is None:
        return {"checked": False, "reason": f"No rules are on file for the venue {name!r}."}
    result = check_compliance(venue, fulltext=plain, abstract=abstract or None)
    return {"checked": True, "venue": venue.name, "checks": result["checks"],
            "counts": result["counts"], "disclaimer": result["disclaimer"]}


def check_paper(project: dict) -> dict:
    """Everything the paper's checks found, section by section and as a whole."""
    paper = assemble(project)
    outline = {s["id"]: s for s in project.get("outline") or []}
    citation_problems, numbers_not_found, written_text, abstract_only = [], [], [], []
    abstract = ""
    cited: set[str] = set()
    for sid, section in (project.get("sections") or {}).items():
        item = outline.get(sid)
        if item is None or not item.get("include", True) or not section.get("text"):
            continue
        written_text.append(f"{item.get('title', '')}\n\n{section['text']}")
        if item.get("kind") == "abstract":
            abstract = section["text"]
        check = section.get("check") or {}
        for c in check.get("citations") or []:
            cited.add(c["paper_id"])
            if c.get("basis") == "abstract" and c["title"] not in abstract_only:
                abstract_only.append(c["title"])
            if c["status"] != "verified":
                citation_problems.append({"section": item.get("title", ""), "title": c["title"],
                                          "status": c["status"], "quote": c.get("quote", "")})
        for x in check.get("numbers") or []:
            if x["status"] == "not_found":
                numbers_not_found.append({"section": item.get("title", ""), "text": x["text"],
                                          "context": x["context"]})
    stats = paper["stats"]
    plain = "\n\n".join(written_text)
    return {
        "sections": {"included": stats["sections_included"], "written": stats["sections_written"],
                     "missing": stats["sections_missing"]},
        "citations": {"total": stats["citations"], "verified": stats["citations_verified"],
                      "problems": citation_problems,
                      "abstract_only": stats["citations_abstract_only"],
                      "abstract_only_papers": abstract_only},
        "found_papers": literature.coverage(project, cited),
        "numbers": {"total": stats["numbers"], "not_found": numbers_not_found, "note": NUMBERS_NOTE},
        "todos": stats["todos"],
        "refers_to_excluded": stats["refers_to_excluded"],
        "library": _often_cited_not_cited(cited),
        "overlap": _overlap(plain),
        "venue": _venue(project, plain, abstract),
        "warning": paper["warning"],
    }
