"""Write a paper that already exists, without reading it, and count the result.

A case is one paper in the library. The writer is given its title and its
abstract as the idea, and the paper's own text is withheld from the
passages it may cite. The sections asked for are written (one model call
each), and code then counts what the checks found and how many of the
real paper's references the draft also cites.

Everything reported is a count with its total. Nothing here says how good
the writing is, and no model is asked to judge it.
"""
from __future__ import annotations

from collections.abc import Callable

from research_companion import store
from research_companion.paperwriter import literature, outline, project, score, write

#: The sections that are about the literature, so the ones a reference
#: list can be compared on. Results sections need the author's own files.
DEFAULT_KINDS = ("introduction", "related_work")
MIN_QUERY_WORDS = 3
NOTE = ("Each paper was written from its title and abstract; its own text was withheld. "
        "The counts say what was cited and verified, not how good the writing is. "
        "Only a reference in your library, or one found in a catalogue and used, could be cited, "
        "so read the share of those the writer could cite beside the share of all.")


def queries_for(title: str) -> list[str]:
    """The searches for a case, read off the title with no model: the whole
    title, then each part around a colon that is long enough to be a search."""
    parts = [p.strip() for p in (title or "").split(":")]
    return literature.clean_queries(
        [title, *(p for p in parts if len(parts) > 1 and len(p.split()) >= MIN_QUERY_WORDS)])


def _find(p: dict, title: str, n: int, search_fn) -> dict:
    """Search the catalogues for the case and put the first *n* usable papers in use.

    The paper being written again is never put in use, even though a search
    by its own title finds it first. A search that could not be run is said
    so, and the case is then written from the library alone.

    The papers that the rest of the library cites most are looked up as
    well, by title. The paper being written again gives none of them: its
    own reference list is the answer the run is scored against.
    """
    cited = literature.cited_by_library(p.get("withheld") or [])["titles"]
    try:
        found = literature.search(p, queries_for(title), cited=cited, search_fn=search_fn)
    except literature.LiteratureError as exc:
        return {"asked": True, "ran": False, "reason": str(exc), "in_use": 0}
    own = [c for c in found["candidates"] if score._same(score._fold(c["title"]), score._fold(title))]
    keys = [c["key"] for c in found["candidates"] if literature.usable(c) and c not in own][:n]
    literature.set_used(p, keys)
    runs = found["runs"]
    return {"asked": True, "ran": True, "searches": len(runs),
            "searches_failed": sum(1 for r in runs if not r["ok"]),
            "found": found["found"], "in_use": len(keys), "own_paper_found_and_left_out": len(own),
            "cited_by_library": {k: found["lookups"][k] for k in ("asked", "found", "failed")}}


def kinds() -> list[str]:
    """The section kinds of the standard outline, in order."""
    return [item["kind"] for item in outline.standard_outline()]


def case_for(paper_id: str) -> dict:
    """Whether *paper_id* can be a case, decided before any money is spent.

    Not usable, with the reason, when the comparison could not be made or
    would be empty by construction: the result would say nothing.
    """
    meta = store.PaperMetadata.load(paper_id)
    if meta is None:
        return {"paper_id": paper_id, "usable": False,
                "reason": f"There is no paper {paper_id} in your library."}
    base = {"paper_id": paper_id, "title": meta.title or paper_id}
    if not (meta.abstract or "").strip():
        return {**base, "usable": False,
                "reason": "It has no abstract in your library, so there is no idea to write from."}
    probe = score.against({}, paper_id)
    if not probe["checked"]:
        return {**base, "usable": False, "reason": probe["reason"]}
    if not probe["their_references_in_library"]:
        return {**base, "usable": False, "their_references": probe["their_references"],
                "reason": f"None of its {probe['their_references']} references are in your library, "
                          "so the writer could cite none of them from their text."}
    return {**base, "usable": True, "their_references": probe["their_references"],
            "their_references_in_library": probe["their_references_in_library"],
            "their_entries_not_read": probe["their_entries_not_read"]}


def run_case(paper_id: str, llm: Callable[[str], str], *, section_kinds=DEFAULT_KINDS,
             find: int = 0, search_fn=None) -> dict:
    """Write the asked sections of *paper_id* without its text and count the result.

    The project is saved, marked as a benchmark, so the text can be read
    afterwards. A section whose answer could not be read is counted as not
    written; the case goes on. With *find*, the public catalogues are
    searched first (free; only the words of the title are sent) and the
    first *find* usable papers are cited from their abstracts.
    """
    case = case_for(paper_id)
    if not case["usable"]:
        return case
    meta = store.PaperMetadata.load(paper_id)
    p = project.new_project(meta.title, meta.abstract)
    p["outline"] = outline.standard_outline()
    for item in p["outline"]:
        item["include"] = item["kind"] in section_kinds
    p["withheld"] = [paper_id]
    p["benchmark"] = {"paper_id": paper_id}
    searched = _find(p, meta.title, find, search_fn) if find else {"asked": False, "in_use": 0}
    failed = []
    for item in p["outline"]:
        if not item["include"]:
            continue
        try:
            write.write_section(p, item["id"], llm)
        except write.WriteError as exc:
            failed.append({"section": item["title"], "reason": str(exc)})
        project.save_project(p)
    card = score.scorecard(p)
    beside = score.against(p, paper_id)
    shown_withheld = sum(1 for s in (p.get("sections") or {}).values()
                         for src in s.get("sources") or [] if src.get("paper_id") == paper_id)
    return {**case, "project_id": p["id"], "model_calls": sum(1 for i in p["outline"] if i["include"]),
            "sections": card["sections"], "sections_failed": failed, "words": card["words"],
            "citations": card["citations"], "references_cited": card["references"]["total"],
            "todos": card["todos"],
            "search": searched,
            "their_references_in_use_from_catalogue": beside["their_references_in_use_from_catalogue"],
            "their_references_citable": (beside["their_references_in_library"]
                                         + beside["their_references_in_use_from_catalogue"]),
            "citations_from_abstracts": card["citations"]["abstract_only"],
            "cited_of_theirs": beside["cited_here"],
            "cited_not_in_theirs": beside["cited_here_not_in_theirs"],
            # Must be 0: the paper's own text was to be withheld.
            "own_passages_shown": shown_withheld}


def summary(cases: list[dict]) -> dict:
    """Totals over the cases that ran, each with its denominator."""
    ran = [c for c in cases if c.get("usable")]

    def total(path: str) -> int:
        return sum(_get(c, path) for c in ran)

    citations, verified = total("citations.total"), total("citations.verified")
    theirs, citable, cited = (total("their_references"), total("their_references_citable"),
                              total("cited_of_theirs"))
    return {
        "cases": len(cases), "ran": len(ran), "not_run": len(cases) - len(ran),
        "model_calls": total("model_calls"),
        "sections": {"written": total("sections.written"), "asked": total("sections.included")},
        "citations": {"total": citations, "verified": verified,
                      "verified_share": score._share(verified, citations)},
        "their_references": theirs, "their_references_in_library": total("their_references_in_library"),
        "their_references_citable": citable,
        "cited_of_theirs": cited,
        "cited_share_of_all": score._share(cited, theirs),
        "cited_share_of_citable": score._share(cited, citable),
        "citations_from_abstracts": total("citations_from_abstracts"),
        "searches_not_run": sum(1 for c in ran if c["search"]["asked"] and not c["search"]["ran"]),
        "cited_not_in_theirs": total("cited_not_in_theirs"),
        "their_entries_not_read": total("their_entries_not_read"),
        "own_passages_shown": total("own_passages_shown"),
        "note": NOTE,
    }


def _get(case: dict, path: str) -> int:
    value = case
    for key in path.split("."):
        value = value[key]
    return value


# ---------------------------------------------------------------------------
# A whole run: the library's cases, running some of them, and the last run
# ---------------------------------------------------------------------------

#: The most papers one run from the Lab writes again. A run is one request,
#: and each paper is one model call per section asked for.
MAX_CASES = 10
LAST_FILE = "paper_bench_last.json"


class BenchError(ValueError):
    """Raised with a message a person can act on."""


def library_cases() -> list[dict]:
    """Every library paper as a possible case: usable, or why not. Free.

    The draft and papers handed over from the writer are left out: they are
    the owner's own work, not published papers to write again.
    """
    draft = store.get_draft_paper_id()
    out = []
    for meta in store.list_papers():
        if meta.paper_id == draft or meta.parse_source == project.HANDOFF_SOURCE:
            continue
        out.append(case_for(meta.paper_id))
    return out


def validate(paper_ids: list[str], section_kinds=DEFAULT_KINDS) -> tuple[list[str], list[str]]:
    """The papers and section kinds a run would use, or BenchError saying
    what is wrong. Called before anything is spent."""
    asked = [k for k in dict.fromkeys(section_kinds) if k]
    unknown = [k for k in asked if k not in kinds()]
    if unknown or not asked:
        raise BenchError(f"Not a section of the standard outline: {', '.join(unknown) or '(none given)'}.")
    ids = list(dict.fromkeys(pid for pid in paper_ids if pid))
    if not ids:
        raise BenchError("Tick at least one paper to write again.")
    if len(ids) > MAX_CASES:
        raise BenchError(f"At most {MAX_CASES} papers in one run; {len(ids)} were ticked.")
    return ids, asked


def _title(paper_id: str) -> str:
    meta = store.PaperMetadata.load(paper_id)
    return (meta.title if meta else "") or paper_id


def run(paper_ids: list[str], llm: Callable[[str], str], *, section_kinds=DEFAULT_KINDS,
        find: int = 0, search_fn=None, on_progress=None) -> dict:
    """Write each named paper again and count the result; save it as the last run.

    A paper whose model call fails outright is recorded as not run with the
    reason, and the rest go on: three finished cases are not thrown away
    because the fourth met a provider error.

    What is done so far is saved after every paper, marked ``finished:
    False`` until the last one, so a run that is cut short keeps the papers
    already paid for. *on_progress(done, total, next_title)* is called before
    the first paper and after each.

    The store follows the open research. If it changes while the run is
    going, the run stops with BenchError before the next paper is sent to
    the model, and nothing more is saved.
    """
    ids, asked = validate(paper_ids, section_kinds)
    titles = [_title(pid) for pid in ids]
    opened = store.active_workspace_id()

    def still_here(done: int) -> None:
        if store.active_workspace_id() != opened:
            raise BenchError(
                f"The research was switched while the run was going, so it stopped after {done} of "
                f"{len(ids)} papers. What was written before the switch is saved in the research "
                "the run started in.")

    def tell(done: int) -> None:
        if on_progress is not None:
            on_progress(done, len(ids), titles[done] if done < len(ids) else "")

    cases: list[dict] = []
    result: dict = {}
    tell(0)
    for i, pid in enumerate(ids):
        still_here(i)
        try:
            cases.append(run_case(pid, llm, section_kinds=tuple(asked), find=find, search_fn=search_fn))
        except Exception as exc:  # noqa: BLE001 - recorded with the reason; the run goes on
            cases.append({"paper_id": pid, "title": titles[i],
                          "usable": False, "failed": True,
                          "reason": f"The model call failed ({type(exc).__name__}: {exc})."})
        still_here(i)
        result = {"ran_at": project._now(), "sections_asked": asked, "find": find,
                  "papers_asked": len(ids), "finished": i == len(ids) - 1,
                  "cases": list(cases), "summary": summary(cases)}
        save_last(result)
        tell(i + 1)
    return result


def save_last(result: dict) -> None:
    import json

    path = store.workspace_path(LAST_FILE)
    if path is None:
        raise BenchError("No research is open, so there is nowhere to save the run.")
    path.parent.mkdir(parents=True, exist_ok=True)
    store.atomic_write_text(path, json.dumps(result, indent=2, ensure_ascii=False))


def load_last() -> dict | None:
    """The last run of the open research, or None when there is none or it
    cannot be read."""
    import json

    path = store.workspace_path(LAST_FILE)
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and "cases" in data else None
