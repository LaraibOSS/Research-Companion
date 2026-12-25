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
from research_companion.paperwriter.project import HANDOFF_SOURCE
from research_companion.paperwriter.tables import table_markdown, tables_text
from research_companion.prompts import format_paper_revise_prompt, format_paper_section_prompt
from research_companion.qa import _verify_quote

K_SOURCES = 8
#: A related-work section is about many papers, so it is shown more passages.
K_RELATED_WORK = 12
#: Sections about the literature: each paper gives one passage before any
#: paper gives a second. Seen on a real run: three of eight passages came
#: from one paper, and a paper the author had put in use was never shown.
SPREAD_KINDS = ("introduction", "related_work")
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


#: A main title (the part before a colon) this long is taken to name one
#: paper: "Not All Recurrence Is Created Equal: ..." under two subtitles.
MIN_MAIN_TITLE_WORDS = 4


def _fold_title(title: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (title or "").lower()).strip()


def _same_paper_title(a: str, b: str) -> bool:
    """Whether two titles name the same paper: the same title, or the same
    main title before a colon when that part is long enough to be distinctive."""
    if _fold_title(a) and _fold_title(a) == _fold_title(b):
        return True
    main_a, main_b = _fold_title(a.split(":")[0]), _fold_title(b.split(":")[0])
    return ":" in a and ":" in b and main_a == main_b and len(main_a.split()) >= MIN_MAIN_TITLE_WORDS


def earlier_draft_copies() -> list:
    """Library papers taken for earlier copies of the draft: one that was the
    draft before, or one that carries the draft's title."""
    draft_id = store.get_draft_paper_id()
    draft = store.PaperMetadata.load(draft_id) if draft_id else None
    if draft is None:
        return []
    try:
        from research_companion.journey import load_journey
        was_draft = {v.get("paper_id") for v in load_journey().get("draft_versions") or []}
    except Exception:  # noqa: BLE001 - the title rule still applies
        was_draft = set()
    return [p for p in store.list_papers()
            if p.paper_id != draft_id
            and (p.paper_id in was_draft or _same_paper_title(p.title or "", draft.title or ""))]


def citable_papers(withheld: list[str] | None = None) -> list:
    """The library papers a section may cite.

    Left out: the draft, an earlier copy of the draft kept in the library
    under the same title, and a paper this writer handed to the Draft page.
    A paper should not cite the manuscript it is replacing, or itself.
    Also left out: the papers in *withheld*, which a benchmark project names
    so that the paper being written again is never shown to the writer.
    """
    draft_id = store.get_draft_paper_id()
    copies = {p.paper_id for p in earlier_draft_copies()} | set(withheld or [])
    return [p for p in store.list_papers()
            if p.paper_id != draft_id and p.paper_id not in copies
            and getattr(p, "parse_source", "") != HANDOFF_SOURCE]


def retrieve_sources(query: str, *, k: int = K_SOURCES, pinned: list[str] | None = None,
                     extra_units: list[dict] | None = None,
                     withheld: list[str] | None = None, spread: bool = False) -> list[dict]:
    """The *k* library passages closest to *query*.

    Each paper in *pinned* (chosen by the researcher for this section) gives
    its best passage first, even when it shares no word with the query; that
    passage is marked ``matched: False`` so the page can say it was not found
    by the search. The rest are filled in by rank.

    *extra_units* are passages from outside the library: the abstracts of
    papers the author chose from a catalogue search. They compete by rank
    with the library's passages and keep their ``basis`` ("abstract"), so a
    citation to one is never shown as resting on the paper's text.

    With *spread*, every paper gives its best passage before any paper gives
    a second one, so the passages cover as many papers as there is room for.
    """
    from research_companion.qa import build_section_index
    from research_companion.rank import tokenize
    from research_companion.retrieve import rank_units

    ids = [p.paper_id for p in citable_papers(withheld)]
    extra = list(extra_units or [])
    if not ids and not extra:
        return []
    units = (build_section_index(ids) if ids else []) + [
        {**u, "tokens": tokenize(f"{u.get('paper_title', '')} {u.get('text', '')}")} for u in extra]
    from research_companion.embed import configured_model

    ranked = rank_units(query, tokenize(query), units, k=max(k, len(units)),
                        embed_model=configured_model())
    mode = ranked[0]["mode"] if ranked else "bm25"
    chosen: list[tuple[dict, bool, bool]] = []      # (unit, pinned, matched)
    taken: set[int] = set()
    for pid in dict.fromkeys(pinned or []):
        if pid not in ids or len(chosen) >= k:
            continue
        best = next((h["unit"] for h in ranked if h["unit"].get("paper_id") == pid), None)
        first = best or next((u for u in units if u.get("paper_id") == pid), None)
        if first is not None:
            chosen.append((first, True, best is not None))
            taken.add(id(first))
    papers = {unit.get("paper_id") for unit, _, _ in chosen}
    for first_of_each_paper in ((True, False) if spread else (False,)):
        for hit in ranked:
            if len(chosen) >= k:
                break
            unit = hit["unit"]
            if id(unit) in taken or (first_of_each_paper and unit.get("paper_id") in papers):
                continue
            chosen.append((unit, False, True))
            taken.add(id(unit))
            papers.add(unit.get("paper_id"))
    sources = []
    for n, (unit, is_pinned, matched) in enumerate(chosen, start=1):
        text = unit.get("text") or ""
        sources.append({
            "n": n,
            "paper_id": unit.get("paper_id", ""),
            "title": unit.get("paper_title", ""),
            "section": unit.get("section_title", ""),
            "text": text[:MAX_SOURCE_CHARS],
            "shortened": len(text) > MAX_SOURCE_CHARS,
            "pinned": is_pinned,
            "matched": matched,
            "mode": mode,
            "basis": unit.get("basis", "text"),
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


_WORD_RE = re.compile(r"[a-z]{3,}")


#: Words that follow a number without being its unit ("8 and", "8 with").
_NOT_UNITS = frozenset({"and", "the", "for", "with", "from", "than", "but", "are", "was", "were", "which",
                        "that", "this", "while", "when", "where", "has", "had", "have", "not", "our"})


def _table_cells(project: dict) -> list[tuple[results_check.SuppliedFiles, dict]]:
    """Each cell of each table as its own small index, with where it sits:
    the table's caption, the column's name and the row's first cell."""
    cells = []
    for table in project.get("tables") or []:
        columns = [str(c) for c in table.get("columns") or []]
        for row in table.get("rows") or []:
            label = str(row[0]) if row else ""
            for i, cell in enumerate(row):
                index = results_check.SuppliedFiles()
                results_check.index_text(index, "your tables", str(cell))
                if index.numbers:
                    cells.append((index, {
                        "table": table.get("caption", "") or table.get("id", ""),
                        "column": columns[i] if i < len(columns) else "",
                        "row": label if i else "",
                        "row_column": columns[0] if i and columns else ""}))
    return cells


def _sentence(text: str, number: str) -> str:
    """The sentence of *text* that *number* first appears in."""
    at = text.find(number)
    if at < 0:
        return ""
    start = max(text.rfind(". ", 0, at), text.rfind("\n", 0, at)) + 1
    ends = [e for e in (text.find(". ", at + len(number)), text.find("\n", at + len(number))) if e >= 0]
    return text[start:min(ends) if ends else len(text)]


def _names(column: str, sentence: str) -> bool | None:
    """Whether *sentence* uses a word of *column*'s name. None when the name
    has no word long enough to look for (``F1``, ``k``), so nothing is said."""
    wanted = _WORD_RE.findall(column.lower())
    if not wanted:
        return None
    words = _WORD_RE.findall(sentence.lower())
    return any(w.startswith(c) or c.startswith(w) for c in wanted for w in words)


def _row_said(place: dict, sentence: str) -> str:
    """The word the sentence puts after the row's label, when it is not the
    name the table gives that label. ``66.41 at 8 layers`` for a row whose
    first column is ``loops = 8`` gives ``layers``. '' when the sentence does
    not use the label that way, or uses the table's own word.

    Only a label that is a number is looked for: "8 layers" is a unit put on
    a setting, while a word label followed by a word ("baseline model") is
    ordinary prose.
    """
    row, name = place.get("row", ""), place.get("row_column", "")
    if not re.fullmatch(r"\d+(\.\d+)?", row) or not name:
        return ""
    for word in re.findall(rf"(?<![\w.]){re.escape(row)}[ -]([A-Za-z]{{3,}})", sentence):
        if word.lower() in _NOT_UNITS:
            continue
        if _names(name, word) is False:
            return word
    return ""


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
                    "section": source["section"], "status": status, "quote": quote,
                    "basis": source.get("basis", "text")}
        if found_in is not None:
            citation["found_in"] = found_in
            citation["found_in_title"] = by_n[found_in]["title"]
        citations.append(citation)

    index, note = _results_index(project)
    cited_index = results_check.SuppliedFiles()
    for c in citations:
        results_check.index_text(cited_index, c["title"], by_n[c["n"]]["text"])
    numbers = []
    cells = _table_cells(project)
    for reported in results_check.reported_numbers(text):
        hit = results_check.find_number(reported, index)
        entry = {"text": reported.text, "context": reported.context}
        if hit:
            entry.update(status="in_results", where=hit["file"])
            places = [place for cell, place in cells if results_check.find_number(reported, cell)]
            if places:
                # The number is in a table. Say which column and row, and
                # whether the sentence names that column: "at 8.5 layers" for
                # a value from the column "loops" is found, and still wrong.
                # This is a prompt to read the sentence, never a verdict.
                sentence = _sentence(text, reported.text) or reported.context
                named = [_names(p["column"], sentence) for p in places]
                entry.update(places[0])
                entry["wording"] = ("ok" if any(n for n in named)
                                    else "" if any(n is None for n in named) else "check")
                # The row is checked apart from the column: the sentence can
                # name the column and still put the wrong unit on the row.
                said = _row_said(places[0], sentence)
                if said:
                    entry["row_said"] = said
        else:
            hit = results_check.find_number(reported, cited_index)
            entry.update(status="in_cited_source" if hit else "not_found",
                         where=hit["file"] if hit else "")
        numbers.append(entry)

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
            "numbers_wording_to_check": sum(1 for x in numbers
                                            if x.get("wording") == "check" or x.get("row_said")),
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
        elif x.get("wording") == "check":
            out.append(f"The number {x['text']} is in the column {x['column']!r} of the table "
                       f"{x['table']!r}, but its sentence does not name that column. "
                       "Say what the number measures, as the table does.")
        if x["status"] != "not_found" and x.get("row_said"):
            out.append(f"The number {x['text']} is in the row where {x['row_column']!r} is {x['row']}, "
                       f"but its sentence says \"{x['row']} {x['row_said']}\". "
                       f"Use the table's word, {x['row_column']!r}, or correct the sentence.")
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
    from research_companion.paperwriter.literature import abstract_units
    kind = item.get("kind", "other")
    sources = retrieve_sources(query, k=max(k, K_RELATED_WORK) if kind == "related_work" else k,
                               pinned=item.get("papers") or [],
                               extra_units=abstract_units(project),
                               withheld=project.get("withheld") or [], spread=kind in SPREAD_KINDS)
    prompt = format_paper_section_prompt(
        title=project.get("title", ""), idea=project.get("idea", ""),
        section_title=item.get("title", ""), kind=item.get("kind", "other"),
        points="\n".join(f"- {p}" for p in item.get("points") or []),
        earlier=_earlier(project, section_id), tables=_tables_block(project),
        figures=_figures_block(project), sources=_sources_block(sources))
    text, quotes = _answer(llm(prompt))
    return _save(project, section_id, text, sources, quotes, status="written")


def revise_section(project: dict, section_id: str, instruction: str,
                   llm: Callable[[str], str], *, only_if_better: bool = False,
                   only_if_no_worse: bool = False, why: str = "") -> dict:
    """Revise a written section with one model call: fix what the check found
    and do what the author asked. The same passages are shown again, so a
    citation can only be to something already offered.

    With *only_if_better* the revision is kept only when the check finds
    fewer problems in it than in the text it replaces. Otherwise the earlier
    text stays, and ``last_fix`` on the section says the revision was not
    kept and how many problems each version had. Code decides; the model's
    own view of its revision is not asked.
    """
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
    before = len(problems_of(current.get("check") or {}))
    # Quotes given earlier still count for citations the revision kept.
    revised = _save(project, section_id, text, sources, quotes + (current.get("quotes") or []),
                    status="revised")
    if only_if_better or only_if_no_worse:
        # *only_if_no_worse* is for a change the check cannot score, such as
        # answering a reviewer's concern: the revision may not add a problem
        # the check can see, and need not remove one.
        after = len(problems_of(revised["check"]))
        kept = after < before if only_if_better else after <= before
        if not kept:
            revised = project["sections"][section_id] = dict(current)
        revised["last_fix"] = {"kept": kept, "before": before, "after": after, "at": _now()}
        if why:
            revised["last_fix"]["why"] = why
    return revised


def sections_to_fix(project: dict) -> list[str]:
    """Ids of the ticked, written sections whose check found a problem a
    revision could fix, in outline order."""
    out = []
    for item in project.get("outline") or []:
        section = (project.get("sections") or {}).get(item.get("id")) or {}
        if item.get("include", True) and section.get("text") and problems_of(section.get("check") or {}):
            out.append(item["id"])
    return out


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
