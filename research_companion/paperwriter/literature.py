"""Find the literature for a paper: several searches of the public catalogues,
merged into one list the author picks from.

What a catalogue returns is a record that the paper exists, with its title,
authors, year and often its abstract. That is all that is known about it here:
the paper itself was not read. So a found paper the author chooses to use is
cited from its abstract only, a quote is still checked against that abstract,
and every place that shows the citation says it rests on an abstract.

A search that failed is reported as failed, next to the ones that worked. An
empty list after a failed search is never shown as "nothing found".
"""
from __future__ import annotations

import hashlib
import re
from collections.abc import Callable
from datetime import datetime, timezone

from research_companion import store

MAX_QUERIES = 6
MAX_QUERY_CHARS = 160
PER_QUERY = 15
MAX_CANDIDATES = 80
MAX_USED = 40
#: How many of the titles the library cites most are looked up in one search.
MAX_CITED = 20
#: A title is listed only when at least this many library papers cite it.
MIN_CITING_PAPERS = 2
MIN_TITLE_WORDS = 3
LOOKUP_RESULTS = 5
#: Title lookups sent at once. Small, so a public catalogue is not hammered.
LOOKUP_WORKERS = 4
#: After this many lookups in a row are refused, the rest are not sent.
LOOKUP_GIVE_UP_AFTER = 3
MIN_ABSTRACT_WORDS = 20
FOUND_PREFIX = "found:"
ABSTRACT_SECTION = "Abstract only (from a catalogue; the paper itself was not read)"

#: Outline sections whose points say what the paper must be placed against.
_QUERY_KINDS = ("related_work", "introduction", "method")


class LiteratureError(ValueError):
    """The literature step could not do what was asked; the message says why."""


def _fold(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def clean_queries(queries: list[str]) -> list[str]:
    """Searches as they will be sent: trimmed, without repeats, at most MAX_QUERIES."""
    out: list[str] = []
    seen: set[str] = set()
    for raw in queries or []:
        q = re.sub(r"\s+", " ", str(raw or "")).strip()[:MAX_QUERY_CHARS]
        if q and _fold(q) and _fold(q) not in seen:
            seen.add(_fold(q))
            out.append(q)
    return out[:MAX_QUERIES]


def default_queries(project: dict) -> list[str]:
    """Searches read off the project, with no model: the title, then the
    points the author (or a suggested outline) gave for related work, the
    introduction and the method. The author edits them before anything is sent."""
    from research_companion.paperwriter.outline import standard_outline

    # The standard outline's points say what any paper's section covers
    # ("The closest prior work and how this paper differs."). They are not
    # about this paper, so they are not searches.
    stock = {_fold(point) for item in standard_outline() for point in item.get("points") or []}
    queries = [project.get("title", "")]
    for kind in _QUERY_KINDS:
        for item in project.get("outline") or []:
            if item.get("kind") == kind and item.get("include", True):
                queries.extend(p for p in item.get("points") or [] if _fold(p) not in stock)
    return clean_queries(queries)


def _match(candidate: dict) -> float:
    """The largest share of one search's words found in the title or abstract."""
    have = set(_fold(f"{candidate['title']} {candidate['abstract']}").split())
    best = 0.0
    for query in candidate["found_by"]:
        words = {w for w in _fold(query).split() if len(w) > 2}
        if words:
            best = max(best, sum(1 for w in words if w in have or w.rstrip("s") in have
                                 or w + "s" in have) / len(words))
    return round(best, 3)


def _ids(rec: dict) -> set[str]:
    from research_companion.connectors.identity import alt_ids
    return alt_ids({"doi": rec.get("doi"), "arxiv_id": rec.get("arxiv_id"),
                    "pmid": rec.get("pmid"), "pmcid": rec.get("pmcid")})


def _key(rec: dict) -> str:
    ids = sorted(_ids(rec))
    basis = ids[0] if ids else f"title:{_fold(rec.get('title', ''))}|{rec.get('year') or ''}"
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:12]


def _library_index() -> tuple[dict[str, str], dict[str, str]]:
    """Library papers by identifier and by folded title."""
    by_id: dict[str, str] = {}
    by_title: dict[str, str] = {}
    for meta in store.list_papers():
        pid = meta.paper_id
        rec = {"doi": pid.removeprefix("doi:") if pid.startswith("doi:") else None,
               "arxiv_id": pid.removeprefix("arxiv:") if pid.startswith("arxiv:") else None,
               "pmid": meta.pmid, "pmcid": meta.pmcid}
        for i in _ids(rec):
            by_id.setdefault(i, pid)
        if _fold(meta.title):
            by_title.setdefault(_fold(meta.title), pid)
    return by_id, by_title


def cited_by_library(withheld: list[str] | None = None, *, limit: int = MAX_CITED) -> dict:
    """The papers that several of the library's papers cite and the library does not hold.

    Read from the reference lists of the library's papers on this machine:
    no model, no network. A paper that two or more of your papers cite is
    prior work your own paper will very likely need too, which a search by
    a few words often misses. Papers in *withheld* (a benchmark names the
    paper being written again) give nothing, so its own list never leaks in.
    Most cited first, at most *limit*.
    """
    from research_companion.paperwriter import score
    from research_companion.paperwriter.write import citable_papers
    from research_companion.refcheck import parse as refparse

    in_library = [score._fold(m.title or "") for m in store.list_papers()]
    citing: dict[str, set[str]] = {}
    shown: dict[str, str] = {}
    read = without = 0
    for meta in citable_papers(withheld):
        text = store.load_text(meta.paper_id)
        refs = refparse.references_for_paper(text, None)[0] if text else []
        if not refs:
            without += 1
            continue
        read += 1
        for ref in refs:
            title = re.sub(r"\s+", " ", refparse.cited_title(ref) or "").strip(" .,;")
            folded = score._fold(title)
            if len(folded.split()) < MIN_TITLE_WORDS:
                continue
            citing.setdefault(folded, set()).add(meta.paper_id)
            shown.setdefault(folded, title)
    common = [f for f, papers in citing.items() if len(papers) >= MIN_CITING_PAPERS
              and not any(score._same(f, mine) for mine in in_library)]
    common.sort(key=lambda f: (-len(citing[f]), f))
    return {"titles": [{"title": shown[f], "papers": len(citing[f])} for f in common[:max(0, limit)]],
            "in_common": len(common), "papers_read": read, "papers_without_a_list": without}


def _lookup_title(title: str, *, limit: int = LOOKUP_RESULTS) -> list:
    """The catalogue records for one title: the quick catalogue first.

    A title is an exact thing to ask for, and the usual search asks a
    catalogue that throttles bursts first, which made twenty lookups take
    minutes. So OpenAlex is asked first, and the usual search (with its own
    fallback) only when that fails or returns nothing.
    """
    from research_companion import discover

    try:
        found = discover.search_topic_openalex(title, limit=limit)
    except Exception:  # noqa: BLE001 - the usual search is tried next and reports its own failure
        found = []
    return found or discover.search_topic_with_fallback(title, limit=limit)


def search(project: dict, queries: list[str], *, per_query: int = PER_QUERY,
           cited: list[dict] | None = None,
           search_fn: Callable[..., list] | None = None) -> dict:
    """Run each search and store the merged list in ``project['literature']``.

    Only the words of each search leave the machine. Raises LiteratureError
    when there is nothing to search for, or when every search failed (the
    earlier list, if any, is then left as it was).

    *cited* are titles from :func:`cited_by_library`. Each is looked up by
    its title, and only the record with that title is kept: the other papers
    a catalogue returns for a title were not asked for. A title that was not
    found, or whose lookup failed, is counted in ``lookups``.
    """
    from research_companion.paperwriter import score

    queries = clean_queries(queries)
    cited = [c for c in cited or [] if _fold(c.get("title", ""))][:MAX_CITED]
    if not queries and not cited:
        raise LiteratureError("Give at least one search, a few words each.")
    # A search function handed in (a test, the command line's override) does the lookups too.
    lookup_fn = _lookup_title if search_fn is None else search_fn
    if search_fn is None:
        from research_companion.discover import search_topic_with_fallback as search_fn

    runs: list[dict] = []
    merged: dict[str, dict] = {}
    id_to_key: dict[str, str] = {}

    def add(paper, position: int) -> dict | None:
        rec = paper.to_dict() if hasattr(paper, "to_dict") else dict(paper)
        if not _fold(rec.get("title", "")):
            return None
        ids = _ids(rec)
        key = next((id_to_key[i] for i in ids if i in id_to_key), None) or _key(rec)
        for i in ids:
            id_to_key[i] = key
        entry = merged.get(key)
        if entry is None:
            merged[key] = entry = {
                "key": key, "title": str(rec.get("title", "")).strip(),
                "authors": [a for a in rec.get("authors") or [] if isinstance(a, str) and a],
                "year": rec.get("year"), "venue": rec.get("venue") or "",
                "abstract": (rec.get("abstract") or "").strip(),
                "doi": rec.get("doi"), "arxiv_id": rec.get("arxiv_id"),
                "pmid": rec.get("pmid"), "pmcid": rec.get("pmcid"),
                "s2_id": rec.get("s2_id"), "url": rec.get("url") or "",
                "citation_count": int(rec.get("citation_count") or 0), "found_by": [],
                "position": position, "cited_by_library": 0,
            }
        elif not entry["abstract"] and rec.get("abstract"):
            entry["abstract"] = str(rec["abstract"]).strip()
        entry["position"] = min(entry["position"], position)
        return entry

    last_reason = ""
    for query in queries:
        try:
            found = search_fn(query, limit=per_query)
        except Exception as exc:  # noqa: BLE001 - reported to the author, not hidden
            last_reason = f"{type(exc).__name__}: {str(exc)[:200]}"
            runs.append({"query": query, "ok": False, "found": 0, "reason": last_reason})
            continue
        runs.append({"query": query, "ok": True, "found": len(found)})
        for position, paper in enumerate(found):
            entry = add(paper, position)
            if entry is not None and query not in entry["found_by"]:
                entry["found_by"].append(query)

    import threading

    refused = {"in_a_row": 0}
    lock = threading.Lock()

    def look_up(item: dict):
        # A refused lookup costs many seconds of waiting and retrying. Once a
        # few in a row are refused, the rest are counted as not looked up
        # without being sent: still "could not be looked up", never "not found".
        with lock:
            if refused["in_a_row"] >= LOOKUP_GIVE_UP_AFTER:
                return RuntimeError("not sent: the catalogues refused the lookups before it")
        try:
            found = lookup_fn(item["title"], limit=LOOKUP_RESULTS)
        except Exception as exc:  # noqa: BLE001 - counted as failed, not as "no such paper"
            with lock:
                refused["in_a_row"] += 1
            return exc
        with lock:
            refused["in_a_row"] = 0
        return found

    lookups = {"asked": len(cited), "found": 0, "failed": 0, "not_found": []}
    if cited:
        from concurrent.futures import ThreadPoolExecutor

        with ThreadPoolExecutor(max_workers=LOOKUP_WORKERS) as pool:
            answers = list(pool.map(look_up, cited))     # in the order asked
    else:
        answers = []
    for item, found in zip(cited, answers, strict=True):
        wanted = score._fold(item["title"])
        if isinstance(found, Exception):
            last_reason = f"{type(found).__name__}: {str(found)[:200]}"
            lookups["failed"] += 1
            continue
        hit = next((paper for paper in found if score._same(score._fold(
            (paper.to_dict() if hasattr(paper, "to_dict") else dict(paper)).get("title", "")), wanted)), None)
        entry = add(hit, 0) if hit is not None else None
        if entry is None:
            lookups["not_found"].append(item["title"])
            continue
        entry["cited_by_library"] = max(entry["cited_by_library"], int(item.get("papers") or 0))
        lookups["found"] += 1

    if not any(r["ok"] for r in runs) and lookups["failed"] == lookups["asked"]:
        raise LiteratureError(
            "None of the searches could be run, so nothing is known about what exists. "
            f"Last reason: {last_reason}")

    earlier = {c["key"]: c for c in (project.get("literature") or {}).get("candidates") or []}
    by_id, by_title = _library_index()
    # Found by more of the searches first; then by how many of a search's
    # words the title and abstract actually contain; then in the order the
    # catalogue gave. Ordering by citations put well-known papers on other
    # topics at the top, and the catalogue's order alone put a survey that
    # shares one word with the search first. Both were seen on live searches.
    for c in merged.values():
        c["match"] = _match(c)
    # Ahead of all of those: a paper that several of the library's own papers
    # cite. That is evidence from the field's reference lists, not word overlap.
    candidates = sorted(merged.values(), key=lambda c: (-c["cited_by_library"], -len(c["found_by"]), -c["match"],
                                                        c["position"], -c["citation_count"], c["title"]))
    kept = candidates[:MAX_CANDIDATES]
    # A paper the author already chose stays, even when this search did not return it.
    for key, old in earlier.items():
        if old.get("use") and key not in {c["key"] for c in kept}:
            kept.append({**old, "found_by": [], "cited_by_library": old.get("cited_by_library", 0)})
    for c in kept:
        c["in_library"] = (next((by_id[i] for i in _ids(c) if i in by_id), None)
                           or by_title.get(_fold(c["title"])))
        c["has_abstract"] = len(c["abstract"].split()) >= MIN_ABSTRACT_WORDS
        c["use"] = bool(earlier.get(c["key"], {}).get("use")) and usable(c)
    project["literature"] = {
        "queries": queries, "runs": runs, "lookups": lookups, "candidates": kept,
        "found": len(merged), "shown": len(kept),
        "searched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    return project["literature"]


def usable(candidate: dict) -> bool:
    """Whether a found paper can be cited from its abstract: it has one long
    enough to quote, and it is not already in the library (the library copy,
    with its full text, is the one to cite then)."""
    return bool(candidate.get("has_abstract")) and not candidate.get("in_library")


def set_used(project: dict, keys: list[str]) -> dict:
    """Mark which found papers the writer may cite from their abstracts."""
    literature = project.get("literature") or {}
    candidates = literature.get("candidates") or []
    wanted = list(dict.fromkeys(str(k) for k in keys or []))
    known = {c["key"]: c for c in candidates}
    unknown = [k for k in wanted if k not in known]
    if unknown:
        raise LiteratureError("That paper is not in the list of found papers. Search again.")
    refused = [known[k]["title"] for k in wanted if not usable(known[k])]
    if refused:
        raise LiteratureError(
            f"“{refused[0]}” cannot be cited from an abstract: it has no abstract in the "
            "catalogue, or it is already in your library.")
    if len(wanted) > MAX_USED:
        raise LiteratureError(f"At most {MAX_USED} found papers can be used at once.")
    for c in candidates:
        c["use"] = c["key"] in wanted
    return literature


def used(project: dict) -> list[dict]:
    return [c for c in (project.get("literature") or {}).get("candidates") or []
            if c.get("use") and usable(c)]


def found_id(candidate: dict) -> str:
    return FOUND_PREFIX + candidate["key"]


def abstract_units(project: dict) -> list[dict]:
    """One passage per found paper in use: its abstract, labelled as such."""
    return [{"paper_id": found_id(c), "paper_title": c["title"],
             "section_title": ABSTRACT_SECTION, "text": c["abstract"], "basis": "abstract"}
            for c in used(project)]


def record_for(project: dict, paper_id: str) -> dict | None:
    """The catalogue record behind a ``found:`` id, for the reference list."""
    if not paper_id.startswith(FOUND_PREFIX):
        return None
    key = paper_id[len(FOUND_PREFIX):]
    for c in (project.get("literature") or {}).get("candidates") or []:
        if c["key"] == key:
            return {"paper_id": paper_id, "title": c["title"], "authors": c["authors"],
                    "year": c["year"], "doi": c.get("doi"),
                    "url": c.get("url") or (f"https://arxiv.org/abs/{c['arxiv_id']}"
                                            if c.get("arxiv_id") else "")}
    return None


def coverage(project: dict, cited: set[str]) -> dict:
    """Of the found papers in use, how many the written paper cites."""
    chosen = used(project)
    literature = project.get("literature")
    if not literature:
        return {"checked": False, "reason": "No literature search has been run for this paper."}
    not_cited = [c["title"] for c in chosen if found_id(c) not in cited]
    return {"checked": True, "in_use": len(chosen),
            "cited": len(chosen) - len(not_cited), "not_cited": not_cited,
            "searches": len(literature.get("runs") or []),
            "searches_failed": sum(1 for r in literature.get("runs") or [] if not r["ok"])}


def public(project: dict) -> dict:
    """The literature as the page needs it, with the searches it would run."""
    literature = project.get("literature") or {}
    return {"queries": literature.get("queries") or default_queries(project),
            "suggested": default_queries(project),
            "runs": literature.get("runs") or [], "candidates": literature.get("candidates") or [],
            "lookups": literature.get("lookups") or {"asked": 0, "found": 0, "failed": 0, "not_found": []},
            "found": literature.get("found", 0), "shown": literature.get("shown", 0),
            # Read from the library's reference lists on this machine; nothing is sent.
            "library_cites": cited_by_library(project.get("withheld") or []),
            "searched_at": literature.get("searched_at", ""), "max_used": MAX_USED,
            "searched": bool(literature)}
