"""Write one section with a model, then check it with code.

A model call returns prose with source markers and one quote per cited
source. Nothing in the answer is taken on trust:

* a marker that points at no source given is removed and counted;
* a citation is ``verified`` only when its quote is found, word for word, in
  the passage that was shown to the model;
* every number in the text is looked up in the researcher's result tables and
  files, then in the cited passages. One found in neither is reported as
  ``not_found``. It is never called wrong: the run may not be in the folder.

The text is kept as written. The check sits beside it.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from research_companion import results_check, store
from research_companion.paperwriter.outline import parse_json_object
from research_companion.paperwriter.tables import table_markdown, tables_text
from research_companion.prompts import format_paper_revise_prompt, format_paper_section_prompt
from research_companion.qa import _verify_quote

K_SOURCES = 8
MAX_SOURCE_CHARS = 2400
MIN_QUOTE_WORDS = 5
EARLIER_CHARS = 500
_MARKER_RE = re.compile(r"\[S(\d+)\]")
_GROUP_RE = re.compile(r"\[(S\d+(?:\s*[,;]\s*S\d+)+)\]")
_REF_RE = re.compile(r"\{\{((?:tab|fig)-\d+)\}\}")


class WriteError(RuntimeError):
    """A section could not be written, with a plain reason. Nothing was saved."""


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def find_section(project: dict, section_id: str) -> dict:
    for item in project.get("outline") or []:
        if item.get("id") == section_id:
            return item
    raise WriteError(f"The outline has no section {section_id!r}.")


def retrieve_sources(query: str, *, k: int = K_SOURCES) -> list[dict]:
    """The *k* library passages closest to *query*. The draft is left out:
    a paper should not cite the manuscript it is replacing."""
    from research_companion.qa import build_section_index
    from research_companion.rank import tokenize
    from research_companion.retrieve import rank_units

    draft_id = store.get_draft_paper_id()
    ids = [p.paper_id for p in store.list_papers() if p.paper_id != draft_id]
    if not ids:
        return []
    units = build_section_index(ids)
    ranked = rank_units(query, tokenize(query), units, k=k)
    sources = []
    for n, hit in enumerate(ranked, start=1):
        unit = hit["unit"]
        text = unit.get("text") or ""
        sources.append({
            "n": n,
            "paper_id": unit.get("paper_id", ""),
            "title": unit.get("paper_title", ""),
            "section": unit.get("section_title", ""),
            "text": text[:MAX_SOURCE_CHARS],
            "shortened": len(text) > MAX_SOURCE_CHARS,
        })
    return sources


def _sources_block(sources: list[dict]) -> str:
    return "\n\n".join(f"[S{s['n']}] {s['title']} -- {s['section']}\n{s['text']}" for s in sources)


def _tables_block(project: dict) -> str:
    return "\n\n".join(f"{{{{{t['id']}}}}} {t.get('caption', '')}\n{table_markdown(t)}"
                       for t in project.get("tables") or [] if t.get("include", True))


def _figures_block(project: dict) -> str:
    return "\n".join(f"{{{{{f['id']}}}}} {f.get('caption', '')}"
                     for f in project.get("figures") or [] if f.get("include", True))


def _earlier(project: dict, section_id: str) -> str:
    parts = []
    for item in project.get("outline") or []:
        if item.get("id") == section_id:
            continue
        text = ((project.get("sections") or {}).get(item.get("id")) or {}).get("text", "")
        if text:
            parts.append(f"{item.get('title', '')}: {text[:EARLIER_CHARS]}")
    return "\n".join(parts)


def _results_index(project: dict) -> tuple[results_check.SuppliedFiles, str]:
    """Every number in the tables and the results folder, and a note when the
    folder could not be read."""
    index = results_check.SuppliedFiles()
    results_check.index_text(index, "your tables", tables_text(project.get("tables") or []))
    note = ""
    folder = (project.get("results_folder") or "").strip()
    if folder:
        try:
            files = results_check.read_supplied_files(Path(folder))
            index.numbers.extend(files.numbers)
        except (FileNotFoundError, OSError):
            note = "The results folder could not be read, so numbers were looked up in the tables only."
    return index, note


_TYPOGRAPHY = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"',
                             "\u2013": "-", "\u2014": "-", "\u00a0": " "})
_QUOTE_MARKS = "\"'` "
_INNER_QUOTE_RE = re.compile(r'"([^"]+)"')


_BROKEN_WORD_RE = re.compile(r"(?<=\w)[\ufffe\uffff\u00ad]\s*(?=\w)|(?<=[a-z])-\n\s*(?=[a-z])")


def _plain(s: str) -> str:
    """Curly quotes and long dashes as their plain forms: a PDF and a model
    often differ on these and nothing else."""
    return s.translate(_TYPOGRAPHY)


def _fold(s: str) -> str:
    """*s* as compared: typography made plain, a word that a PDF split at a
    line end joined again, and every quotation mark read as the same mark.
    The words and their order are untouched."""
    return _BROKEN_WORD_RE.sub("", _plain(s)).replace('"', "'")


def quote_in(quote: str, passage: str) -> str:
    """The part of *quote* that is word for word in *passage*, or ''.

    A model often wraps its quote in quotation marks, or follows the quoted
    words with its own ("\"shared across depth\" to save parameters"). The
    words inside the marks are the claim, so they are what is looked up. A
    match must still be at least MIN_QUOTE_WORDS long: shorter is no evidence.
    """
    whole = _plain(quote).strip()
    tries = [whole.strip(_QUOTE_MARKS)] + _INNER_QUOTE_RE.findall(whole)
    target = _fold(passage)
    for q in tries:
        q = q.strip()
        if len(q.split()) >= MIN_QUOTE_WORDS and _verify_quote(_fold(q), target):
            return q
    return ""


def check_text(project: dict, text: str, sources: list[dict], quotes: list[dict]) -> tuple[str, dict]:
    """*text* with markers that point nowhere removed, and what could be verified.

    Returns the cleaned text and a check with ``citations`` (one per cited
    source), ``numbers`` (one per reported number), ``references`` to tables
    and figures, and ``counts``.
    """
    text = _GROUP_RE.sub(lambda m: "".join(f"[{p.strip()}]" for p in re.split(r"[,;]", m.group(1))), text)
    by_n = {s["n"]: s for s in sources}
    unknown = sorted({int(n) for n in _MARKER_RE.findall(text) if int(n) not in by_n})
    for n in unknown:
        text = text.replace(f"[S{n}]", "")
    text = re.sub(r"[ \t]+([.,;:])", r"\1", text)

    given: dict[int, list[str]] = {}
    for q in quotes or []:
        if not isinstance(q, dict):
            continue
        m = re.match(r"^S?(\d+)$", str(q.get("source", "")).strip().strip("[]"))
        quote = str(q.get("quote", "")).strip()
        if m and quote:
            given.setdefault(int(m.group(1)), []).append(quote)

    citations = []
    for n in sorted({int(x) for x in _MARKER_RE.findall(text)}):
        source = by_n[n]
        candidates = given.get(n, [])
        good = next((hit for hit in (quote_in(q, source["text"]) for q in candidates) if hit), "")
        found_in = None
        if good:
            status, quote = "verified", good
        elif candidates:
            status, quote = "quote_not_found", candidates[0]
            # The words may be real but belong to another passage. That is a
            # different mistake from an invented quote, so it is said apart.
            # It is still not verified: the marker points at the wrong paper.
            for other in sources:
                hit = next((h for h in (quote_in(q, other["text"]) for q in candidates) if h), "")
                if other["n"] != n and hit:
                    status, quote, found_in = "quote_in_other_source", hit, other["n"]
                    break
        else:
            status, quote = "no_quote", ""
        citation = {"n": n, "paper_id": source["paper_id"], "title": source["title"],
                    "section": source["section"], "status": status, "quote": quote}
        if found_in is not None:
            citation["found_in"] = found_in
            citation["found_in_title"] = by_n[found_in]["title"]
        citations.append(citation)

    index, note = _results_index(project)
    cited_index = results_check.SuppliedFiles()
    for c in citations:
        results_check.index_text(cited_index, c["title"], by_n[c["n"]]["text"])
    numbers = []
    for reported in results_check.reported_numbers(text):
        hit = results_check.find_number(reported, index)
        if hit:
            status, where = "in_results", hit["file"]
        else:
            hit = results_check.find_number(reported, cited_index)
            status, where = ("in_cited_source", hit["file"]) if hit else ("not_found", "")
        numbers.append({"text": reported.text, "context": reported.context,
                        "status": status, "where": where})

    known = {t["id"] for t in project.get("tables") or []} | {f["id"] for f in project.get("figures") or []}
    refs = sorted(set(_REF_RE.findall(text)))
    check = {
        "citations": citations,
        "numbers": numbers,
        "references_unknown": [r for r in refs if r not in known],
        "markers_removed": unknown,
        "todos": text.count("[TODO"),
        "note": note,
        "counts": {
            "citations": len(citations),
            "citations_verified": sum(1 for c in citations if c["status"] == "verified"),
            "numbers": len(numbers),
            "numbers_in_results": sum(1 for x in numbers if x["status"] == "in_results"),
            "numbers_in_cited_source": sum(1 for x in numbers if x["status"] == "in_cited_source"),
            "numbers_not_found": sum(1 for x in numbers if x["status"] == "not_found"),
        },
    }
    return text.strip(), check


def problems_of(check: dict) -> list[str]:
    """What the check found, as sentences a person or a model can act on."""
    out = []
    for c in check.get("citations") or []:
        if c["status"] == "quote_not_found":
            out.append(f"[S{c['n']}] is cited, but the quote given for it is not in that source.")
        elif c["status"] == "quote_in_other_source":
            out.append(f"[S{c['n']}] is cited, but the quote given for it is in [S{c['found_in']}], "
                       f"not in [S{c['n']}]. Cite the source the words come from.")
        elif c["status"] == "no_quote":
            out.append(f"[S{c['n']}] is cited without a quote from that source.")
    for x in check.get("numbers") or []:
        if x["status"] == "not_found":
            out.append(f"The number {x['text']} is not in the result tables or in a cited source.")
    for r in check.get("references_unknown") or []:
        out.append(f"{{{{{r}}}}} refers to a table or figure that does not exist.")
    if check.get("todos"):
        out.append(f"{check['todos']} [TODO] left for the author to fill in.")
    return out


def _answer(raw: str) -> tuple[str, list]:
    data = parse_json_object(raw)
    text = str((data or {}).get("text", "")).strip() if data else ""
    if not text:
        raise WriteError("The model's answer could not be read, so this section was not written. "
                         "Nothing was changed.")
    quotes = data.get("quotes") if isinstance(data.get("quotes"), list) else []
    return text, quotes


def _save(project: dict, section_id: str, text: str, sources: list[dict], quotes: list,
          *, status: str) -> dict:
    cleaned, check = check_text(project, text, sources, quotes)
    previous = (project.setdefault("sections", {}).get(section_id) or {}).get("text", "")
    section = {
        "text": cleaned,
        "previous_text": previous,
        "sources": sources,
        "quotes": [q for q in quotes if isinstance(q, dict)],
        "check": check,
        "status": status,
        "updated_at": _now(),
        "sources_shortened": sum(1 for s in sources if s.get("shortened")),
    }
    project["sections"][section_id] = section
    return section


def recheck_sections(project: dict) -> int:
    """Check every written section again, as the results folder is now.

    A number flagged yesterday may be in a file added today, and the reverse.
    The text is not changed. Returns how many sections were checked.
    """
    n = 0
    for section in (project.get("sections") or {}).values():
        if not section.get("text"):
            continue
        _, section["check"] = check_text(project, section["text"], section.get("sources") or [],
                                         section.get("quotes") or [])
        n += 1
    return n


def write_section(project: dict, section_id: str, llm: Callable[[str], str], *,
                  k: int = K_SOURCES) -> dict:
    """Write section *section_id* with one model call and check it.

    The section is stored in *project* (the caller saves it). Raises
    WriteError, leaving the project untouched, when the answer is unusable.
    """
    item = find_section(project, section_id)
    query = " ".join([project.get("title", ""), item.get("title", ""), *item.get("points", []),
                      project.get("idea", "")[:600]])
    sources = retrieve_sources(query, k=k)
    prompt = format_paper_section_prompt(
        title=project.get("title", ""), idea=project.get("idea", ""),
        section_title=item.get("title", ""), kind=item.get("kind", "other"),
        points="\n".join(f"- {p}" for p in item.get("points") or []),
        earlier=_earlier(project, section_id), tables=_tables_block(project),
        figures=_figures_block(project), sources=_sources_block(sources))
    text, quotes = _answer(llm(prompt))
    return _save(project, section_id, text, sources, quotes, status="written")


def revise_section(project: dict, section_id: str, instruction: str,
                   llm: Callable[[str], str]) -> dict:
    """Revise a written section with one model call: fix what the check found
    and do what the author asked. The same passages are shown again, so a
    citation can only be to something already offered."""
    item = find_section(project, section_id)
    current = (project.get("sections") or {}).get(section_id) or {}
    if not current.get("text"):
        raise WriteError("This section has no text yet. Write it first.")
    sources = current.get("sources") or []
    prompt = format_paper_revise_prompt(
        title=project.get("title", ""), section_title=item.get("title", ""),
        kind=item.get("kind", "other"), text=current["text"],
        problems="\n".join(f"- {p}" for p in problems_of(current.get("check") or {})),
        instruction=(instruction or "").strip(), tables=_tables_block(project),
        sources=_sources_block(sources))
    text, quotes = _answer(llm(prompt))
    # Quotes given earlier still count for citations the revision kept.
    return _save(project, section_id, text, sources, quotes + (current.get("quotes") or []),
                 status="revised")


def set_section_text(project: dict, section_id: str, text: str) -> dict:
    """Store the author's own edit and check it again. No model is called."""
    find_section(project, section_id)
    current = (project.get("sections") or {}).get(section_id) or {}
    return _save(project, section_id, text or "", current.get("sources") or [],
                 current.get("quotes") or [], status="edited")


def undo_section(project: dict, section_id: str) -> dict:
    """Put back the text from before the last change."""
    current = (project.get("sections") or {}).get(section_id) or {}
    if not current.get("previous_text"):
        raise WriteError("There is no earlier version of this section to go back to.")
    return _save(project, section_id, current["previous_text"], current.get("sources") or [],
                 current.get("quotes") or [], status="edited")
