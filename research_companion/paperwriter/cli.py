"""``research-companion paper``: the paper writer from the command line.

The same steps as the Lab's Paper page, on the same saved projects. The one
step that spends money, ``write``, prints how many model calls it will make
and makes none until it is run again with ``--yes``.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

#: Test seam: ``{"llm": callable}`` replaces the real model, and
#: ``{"search_fn": callable}`` the catalogue search.
PAPER_CONTEXT_OVERRIDES: dict = {}

_P = "research-companion:"


def _err(message: str) -> int:
    print(f"{_P} {message}", file=sys.stderr)
    return 1


def _load(project_id: str):
    from research_companion.paperwriter import project

    try:
        p = project.load_project(project_id)
    except project.ProjectError as exc:
        _err(str(exc))
        return None
    if p is None:
        _err(f"there is no paper project {project_id}. See them with: research-companion paper list")
    return p


def _llm(args: argparse.Namespace):
    if PAPER_CONTEXT_OVERRIDES.get("llm") is not None:
        return PAPER_CONTEXT_OVERRIDES["llm"]
    from research_companion import llm
    from research_companion.settings import get_settings

    settings = get_settings()
    return llm.text_callable(args.provider or settings.get("provider"),
                             args.model or settings.get("model"), json_mode=True)


def _cmd_list(args: argparse.Namespace) -> int:
    from research_companion.paperwriter import project

    projects = project.list_projects()
    if args.json:
        print(json.dumps(projects, indent=2, ensure_ascii=False))
        return 0
    if not projects:
        print('No paper project yet. Start one with: research-companion paper new "Working title"')
        return 0
    for p in projects:
        if p.get("unreadable"):
            print(f"{p['id']}  (could not be read)")
        else:
            print(f"{p['id']}  {p['n_written']} of {p['n_sections']} sections written  {p['title']}")
    return 0


def _cmd_new(args: argparse.Namespace) -> int:
    from research_companion.paperwriter import outline, project

    idea = ""
    if args.idea_file:
        path = Path(args.idea_file)
        if not path.is_file():
            return _err(f"idea file not found: {path}")
        idea = path.read_text(encoding="utf-8")
    try:
        p = project.new_project(args.title, idea, venue=args.venue or "",
                                results_folder=args.results or "")
    except project.ProjectError as exc:
        return _err(str(exc))
    p["outline"] = outline.standard_outline()
    project.save_project(p)
    print(f"{_P} created {p['id']} with the standard outline ({len(p['outline'])} sections).")
    return 0


def _cmd_tables(args: argparse.Namespace) -> int:
    from research_companion.paperwriter import project, tables

    p = _load(args.project_id)
    if p is None:
        return 1
    folder = (p.get("results_folder") or "").strip()
    if not folder:
        return _err("this project has no results folder. Start it with --results FOLDER.")
    try:
        found = tables.find_tables(folder)
    except FileNotFoundError:
        return _err(f"that results folder does not exist: {folder}")
    p["tables"] = tables.merge_found(p.get("tables") or [], found["tables"])
    p["tables_skipped"] = found["files_skipped"]
    p["tables_files_read"] = len(found["files_read"])
    project.save_project(p)
    print(f"{len(p['tables'])} tables from {len(found['files_read'])} files read.")
    for t in p["tables"]:
        print(f"  {t['id']}  {len(t.get('rows') or [])} rows  {t.get('caption', '')}  ({t.get('source', '')})")
    for name, reason in found["files_skipped"]:
        print(f"  not used: {name}: {reason}")
    return 0


def _counts_line(section: dict) -> str:
    c = (section.get("check") or {}).get("counts") or {}
    return (f"{c.get('citations_verified', 0)} of {c.get('citations', 0)} citations verified, "
            f"{c.get('numbers_not_found', 0)} of {c.get('numbers', 0)} numbers not found")


def _cmd_show(args: argparse.Namespace) -> int:
    p = _load(args.project_id)
    if p is None:
        return 1
    print(f"{p['id']}  {p['title']}")
    for item in p.get("outline") or []:
        section = (p.get("sections") or {}).get(item["id"]) or {}
        state = _counts_line(section) if section.get("text") else "not written"
        ticked = "" if item.get("include", True) else "  (left out of the paper)"
        print(f"  {item['id']}  {item['title']}: {state}{ticked}")
    return 0


def _cmd_write(args: argparse.Namespace) -> int:
    from research_companion.paperwriter import project, write

    p = _load(args.project_id)
    if p is None:
        return 1
    outline = p.get("outline") or []
    if args.section:
        ids = [s["id"] for s in outline if s["id"] == args.section]
        if not ids:
            return _err(f"the outline has no section {args.section}. See them with: "
                        f"research-companion paper show {p['id']}")
    else:
        ids = [s["id"] for s in outline if s.get("include", True)
               and not ((p.get("sections") or {}).get(s["id"]) or {}).get("text")]
    if not ids:
        print("Every ticked section is already written. Name one with --section to write it again.")
        return 0
    titles = {s["id"]: s["title"] for s in outline}
    calls = f"{len(ids)} model call" + ("" if len(ids) == 1 else "s")
    print(f"{len(ids)} section{'' if len(ids) == 1 else 's'} to write, one model call each: {calls}.")
    for sid in ids:
        print(f"  {sid}  {titles[sid]}")
    if not args.yes:
        print("Nothing was written and no model was called. Run again with --yes to write them.")
        return 0
    llm = _llm(args)
    for done, sid in enumerate(ids):
        try:
            section = write.write_section(p, sid, llm)
        except write.WriteError as exc:
            return _err(f"stopped at {titles[sid]}: {exc} {done} of {len(ids)} were written.")
        project.save_project(p)
        print(f"{titles[sid]}: {_counts_line(section)}")
    print(f"Written. Read what could not be verified with: research-companion paper check {p['id']}")
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    from research_companion.paperwriter import project, review, write

    p = _load(args.project_id)
    if p is None:
        return 1
    write.recheck_sections(p)
    project.save_project(p)
    found = review.check_paper(p)
    if args.json:
        print(json.dumps(found, indent=2, ensure_ascii=False))
        return 0
    s, c, n = found["sections"], found["citations"], found["numbers"]
    print(f"Sections: {s['written']} of {s['included']} written.")
    for title in s["missing"]:
        print(f"  not written: {title}")
    print(f"Citations: {c['verified']} of {c['total']} verified.")
    for item in c["problems"]:
        print(f"  {item['section']}: {item['title']} ({item['status'].replace('_', ' ')})")
    if c.get("abstract_only"):
        # Said here too: a project built in the Lab may cite papers found in a
        # catalogue, and those were not read.
        print(f"  {c['abstract_only']} of the citations rest on an abstract only; those papers "
              f"were not read: {'; '.join(c.get('abstract_only_papers') or [])}")
    fp = found["found_papers"]
    if fp.get("checked") and (fp["in_use"] or fp["searches_failed"]):
        print(f"Found papers: {fp['cited']} of {fp['in_use']} in use are cited; "
              f"{fp['searches_failed']} of {fp['searches']} searches could not be run.")
        for title in fp["not_cited"]:
            print(f"  in use, not cited: {title}")
    print(f"Numbers: {len(n['not_found'])} of {n['total']} not found in your results.")
    for item in n["not_found"]:
        print(f"  {item['section']}: {item['text']}  ...{item['context']}...")
    print(f"Note: {n['note']}")
    if found["todos"]:
        print(f"TODO left for you: {found['todos']}.")
    for name, label in (("library", "Often-cited papers"), ("overlap", "Matching wording"),
                        ("venue", "Venue rules")):
        part = found[name]
        if not part.get("checked"):
            print(f"{label}: not checked. {part.get('reason', '')}")
        elif name == "library":
            print(f"{label}: {len(part['missing'])} papers that at least {review.OFTEN_CITED} library "
                  f"papers cite are not cited here ({part['cited']} of {part['papers']} library "
                  "papers are cited).")
            for m in part["missing"][:10]:
                print(f"  {m['title']} (cited by {m['cited_by']} library papers)")
        elif name == "overlap":
            print(f"{label}: {len(part['findings'])} passages match a library paper "
                  f"({part['papers_compared']} papers compared).")
        else:
            counts = part.get("counts") or {}
            print(f"{label} ({part['venue']}): " + ", ".join(f"{v} {k}" for k, v in counts.items()))
    return 0


def _pct(share) -> str:
    return "" if share is None else f" ({round(share * 100)}%)"


def _cmd_score(args: argparse.Namespace) -> int:
    from research_companion.paperwriter import project, score, write

    p = _load(args.project_id)
    if p is None:
        return 1
    write.recheck_sections(p)
    project.save_project(p)
    card = score.scorecard(p)
    beside = score.against(p, args.against) if args.against else None
    if args.json:
        print(json.dumps({**card, "against": beside}, indent=2, ensure_ascii=False))
        return 0 if beside is None or beside["checked"] else 1
    s, c, r, n = card["sections"], card["citations"], card["references"], card["numbers"]
    print(f"Sections: {s['written']} of {s['included']} written, {card['words']} words.")
    print(f"Citations: {c['verified']} of {c['total']} verified{_pct(c['verified_share'])}; "
          f"{c['abstract_only']} rest on an abstract only.")
    print(f"References: {r['total']} papers cited: {r['from_library']} from your library, "
          f"{r['from_catalogue_abstracts']} from catalogue abstracts.")
    print(f"Numbers: {n['found']} of {n['total']} found in your results{_pct(n['found_share'])}; "
          f"{n['wording_to_check']} to read for their wording.")
    print(f"Tables: {card['tables']}. Figures: {card['figures']}. TODO left for you: {card['todos']}.")
    if beside is not None:
        if not beside["checked"]:
            print(card["note"])
            return _err(f"not compared: {beside['reason']}")
        print(f"Beside “{beside['title']}” ({beside['their_words']} words; this draft has {beside['words_here']}):")
        print(f"  {beside['cited_here']} of its {beside['their_references']} references are cited here"
              f"{_pct(beside['cited_share'])}; {beside['their_references_in_library']} of them are in your library.")
        if beside["their_entries_not_read"]:
            print(f"  {beside['their_entries_not_read']} entries of its reference list could not be read and are not counted.")
        print(f"  {beside['cited_here_not_in_theirs']} papers cited here are not in its list.")
        if beside["cites_the_paper_itself"]:
            print("  This draft cites that paper itself, so the comparison is not a fair test of the writer.")
        for title in beside["not_cited"][: None if args.all else 10]:
            print(f"  not cited here: {title}")
        if not args.all and len(beside["not_cited"]) > 10:
            print(f"  ... {len(beside['not_cited']) - 10} more. See them all with --all.")
    print(card["note"])
    return 0


def _cmd_bench(args: argparse.Namespace) -> int:
    from research_companion import store
    from research_companion.paperwriter import bench

    known = bench.kinds()
    asked = [k.strip() for k in (args.sections or ",".join(bench.DEFAULT_KINDS)).split(",") if k.strip()]
    unknown = [k for k in asked if k not in known]
    if unknown or not asked:
        return _err(f"unknown section {', '.join(unknown) or '(none given)'}. Choose from: {', '.join(known)}")
    ids = args.paper_ids or [p.paper_id for p in store.list_papers()]
    cases = [bench.case_for(pid) for pid in ids]
    usable = [c for c in cases if c["usable"]]
    if not args.yes:
        if args.json:
            print(json.dumps({"cases": cases, "model_calls_if_run": len(usable) * len(asked)},
                             indent=2, ensure_ascii=False))
            return 0
        for c in cases:
            if c["usable"]:
                print(f"  {c['paper_id']}  {c['title']}: {c['their_references_in_library']} of its "
                      f"{c['their_references']} references are in your library")
            else:
                print(f"  {c['paper_id']}  {c.get('title', '')}: cannot be used. {c['reason']}")
        calls = len(usable) * len(asked)
        print(f"{len(usable)} of {len(cases)} papers can be used. Writing {', '.join(asked)} for each "
              f"is {calls} model call{'' if calls == 1 else 's'}.")
        if args.find:
            print(f"With --find {args.find}: the public catalogues are searched by each paper's title first. "
                  "Free; only the words of the title are sent.")
        print("Nothing was written and no model was called. Name the papers and run again with --yes.")
        return 0
    if not args.paper_ids:
        return _err("name the papers to write again; --yes without them would spend on the whole library.")
    if args.find < 0 or args.find > 40:
        return _err("--find takes a number from 0 to 40.")
    if not usable:
        for c in cases:
            _err(f"{c['paper_id']}: {c['reason']}")
        return 1
    llm = _llm(args)
    results = []
    for c in cases:
        if not c["usable"]:
            results.append(c)
            continue
        print(f"Writing {c['title']} ...", file=sys.stderr)
        results.append(bench.run_case(c["paper_id"], llm, section_kinds=tuple(asked), find=args.find,
                                      search_fn=PAPER_CONTEXT_OVERRIDES.get("search_fn")))
    total = bench.summary(results)
    if args.json:
        print(json.dumps({"cases": results, "summary": total}, indent=2, ensure_ascii=False))
        return 0
    for r in results:
        if not r["usable"]:
            print(f"{r.get('title') or r['paper_id']}: not run. {r['reason']}")
            continue
        ci = r["citations"]
        print(f"{r['title']} ({r['project_id']}):")
        print(f"  {r['sections']['written']} of {r['sections']['included']} sections written, {r['words']} words, "
              f"{r['model_calls']} model calls.")
        for f in r["sections_failed"]:
            print(f"  not written: {f['section']}. {f['reason']}")
        se = r["search"]
        if se["asked"] and not se["ran"]:
            print(f"  Search: could not be run, so this was written from your library alone. {se['reason']}")
        elif se["asked"]:
            print(f"  Search: {se['searches'] - se['searches_failed']} of {se['searches']} searches ran, "
                  f"{se['found']} papers found, {se['in_use']} used from their abstracts.")
        print(f"  Citations: {ci['verified']} of {ci['total']} verified{_pct(ci['verified_share'])}; "
              f"{r['citations_from_abstracts']} rest on an abstract only.")
        print(f"  {r['cited_of_theirs']} of its {r['their_references']} references are cited; "
              f"the writer could cite {r['their_references_citable']} of them "
              f"({r['their_references_in_library']} in your library, "
              f"{r['their_references_in_use_from_catalogue']} found and used). "
              f"{r['cited_not_in_theirs']} papers cited are not in its list.")
        if r["own_passages_shown"]:
            print(f"  WARNING: {r['own_passages_shown']} passages of the paper itself were shown to the "
                  "writer. This case is not a fair test.")
    s, ci = total["sections"], total["citations"]
    print(f"Total: {total['ran']} of {total['cases']} papers written, {total['model_calls']} model calls.")
    print(f"  Sections: {s['written']} of {s['asked']} written.")
    print(f"  Citations: {ci['verified']} of {ci['total']} verified{_pct(ci['verified_share'])}.")
    print(f"  Their references cited: {total['cited_of_theirs']} of {total['their_references']}"
          f"{_pct(total['cited_share_of_all'])}; of the {total['their_references_citable']} the writer "
          f"could cite{_pct(total['cited_share_of_citable'])}.")
    if total["searches_not_run"]:
        print(f"  The search could not be run for {total['searches_not_run']} of {total['ran']} papers; "
              "those were written from your library alone.")
    if total["their_entries_not_read"]:
        print(f"  {total['their_entries_not_read']} entries of their reference lists could not be read "
              "and are not counted.")
    print(total["note"])
    return 0


def _found_line(c: dict) -> str:
    from research_companion.paperwriter import literature

    if c.get("use"):
        state = "in use, cited from its abstract only"
    elif c.get("in_library"):
        state = "already in your library"
    elif not literature.usable(c):
        state = "no abstract in the catalogue, cannot be cited from it"
    else:
        state = "not in use"
    year = f" ({c['year']})" if c.get("year") else ""
    cited = f", cited by {c['cited_by_library']} of your library's papers" if c.get("cited_by_library") else ""
    return f"  {c['key']}  {c['title']}{year}: {state}{cited}"


def _print_found(found: dict, *, limit: int) -> None:
    candidates = found.get("candidates") or []
    for c in candidates[:limit]:
        print(_found_line(c))
    if len(candidates) > limit:
        print(f"  ... {len(candidates) - limit} more not shown. See them all with --all.")
    in_use = sum(1 for c in candidates if c.get("use"))
    print(f"{in_use} of {len(candidates)} found papers in use. A paper in use is cited from its "
          "abstract only; it was not read.")


def _cmd_find(args: argparse.Namespace) -> int:
    from research_companion.paperwriter import literature, project

    p = _load(args.project_id)
    if p is None:
        return 1
    queries = args.query or literature.default_queries(p)
    cited = [] if args.no_cited else literature.cited_by_library(p.get("withheld") or [])["titles"]
    if not queries and not cited:
        return _err('there is nothing to search for. Give a search with --query "a few words".')
    print(f"{len(queries)} search{'' if len(queries) == 1 else 'es'} of the public catalogues. "
          "Free; only the words of each search are sent.")
    if cited:
        print(f"{len(cited)} more looked up by title: the papers that two or more of your library's "
              "papers cite and your library does not hold. Skip them with --no-cited.")
    try:
        found = literature.search(p, queries, cited=cited, search_fn=PAPER_CONTEXT_OVERRIDES.get("search_fn"))
    except literature.LiteratureError as exc:
        return _err(str(exc))
    project.save_project(p)
    for run in found["runs"]:
        # A search that failed is said as failed: it is not the same as "found nothing".
        print(f"  {run['query']}: " + (f"{run['found']} found" if run["ok"]
                                       else f"could not be run ({run['reason']})"))
    failed = sum(1 for r in found["runs"] if not r["ok"])
    print(f"{len(found['runs']) - failed} of {len(found['runs'])} searches ran. "
          f"{found['found']} papers found, {found['shown']} kept.")
    looked = found["lookups"]
    if looked["asked"]:
        # "Not found under that title" and "could not be looked up" are said apart.
        print(f"{looked['found']} of {looked['asked']} papers your library cites were found by their title; "
              f"{len(looked['not_found'])} not found under that title, {looked['failed']} could not be looked up.")
    _print_found(found, limit=len(found["candidates"]) if args.all else 15)
    print(f"Choose the ones to cite with: research-companion paper use {p['id']} KEY [KEY ...]")
    return 0


def _cmd_found(args: argparse.Namespace) -> int:
    p = _load(args.project_id)
    if p is None:
        return 1
    found = p.get("literature")
    if args.json:
        print(json.dumps(found or {}, indent=2, ensure_ascii=False))
        return 0
    if not found:
        print(f"No literature search has been run for this paper. Run: research-companion paper find {p['id']}")
        return 0
    _print_found(found, limit=len(found["candidates"]) if args.all else 15)
    return 0


def _cmd_use(args: argparse.Namespace) -> int:
    from research_companion.paperwriter import literature, project

    p = _load(args.project_id)
    if p is None:
        return 1
    if bool(args.keys) == bool(args.none):
        return _err("name the found papers to use by their keys, or give --none to use none.")
    try:
        literature.set_used(p, [] if args.none else args.keys)
    except literature.LiteratureError as exc:
        return _err(str(exc))
    project.save_project(p)
    chosen = literature.used(p)
    print(f"{len(chosen)} found paper{'' if len(chosen) == 1 else 's'} in use. Each is cited from its "
          "abstract only; it was not read, and the references and the check say so.")
    for c in chosen:
        print(f"  {c['title']}")
    return 0


def _n(count: int, word: str) -> str:
    return f"{count} {word}" + ("" if count == 1 else "s")


def _fix_line(title: str, fix: dict) -> str:
    if fix.get("kept"):
        return (f"{title}: kept. Problems the check found: {fix['before']} before, "
                f"{fix['after']} after.")
    return (f"{title}: not kept. The revision had {_n(fix['after'], 'problem')}, "
            f"the text it would replace had {fix['before']}.")


def _cmd_fix(args: argparse.Namespace) -> int:
    """Revise the sections whose check found a problem; a revision is kept
    only when the check finds fewer problems in it."""
    from research_companion.paperwriter import project, write

    p = _load(args.project_id)
    if p is None:
        return 1
    write.recheck_sections(p)
    project.save_project(p)
    titles = {s["id"]: s["title"] for s in p.get("outline") or []}
    ids = write.sections_to_fix(p)
    if args.section:
        if args.section not in titles:
            return _err(f"the outline has no section {args.section}. See them with: "
                        f"research-companion paper show {p['id']}")
        if args.section not in ids:
            return _err(f"{titles[args.section]} has no problem the check found, so there is nothing to fix.")
        ids = [args.section]
    if not ids:
        print("No written section has a problem the check found. No model was called.")
        return 0
    verb = "has" if len(ids) == 1 else "have"
    print(f"{_n(len(ids), 'section')} {verb} a problem the check found, one model call each: "
          f"{_n(len(ids), 'model call')}.")
    for sid in ids:
        found = len(write.problems_of(p["sections"][sid].get("check") or {}))
        print(f"  {sid}  {titles[sid]} ({_n(found, 'problem')})")
    if not args.yes:
        print("Nothing was changed and no model was called. Run again with --yes to revise them.")
        return 0
    llm = _llm(args)
    kept = 0
    for done, sid in enumerate(ids):
        try:
            section = write.revise_section(p, sid, "", llm, only_if_better=True)
        except write.WriteError as exc:
            return _err(f"stopped at {titles[sid]}: {exc} {done} of {len(ids)} were revised.")
        project.save_project(p)
        kept += bool(section["last_fix"]["kept"])
        print(_fix_line(titles[sid], section["last_fix"]))
    print(f"{kept} of {len(ids)} revisions were kept. A revision is kept only when the check "
          "finds fewer problems in it.")
    return 0


def _cmd_review(args: argparse.Namespace) -> int:
    """A reviewer's concerns from one model call, each quote checked."""
    from research_companion.paperwriter import project, reviewer, write

    p = _load(args.project_id)
    if p is None:
        return 1
    parts, _text, shortened = reviewer._paper_text(p)
    if not parts:
        return _err("no section is written yet, so there is nothing to review.")
    if not args.yes:
        print(f"{_n(len(parts), 'written section')} would be read with 1 model call.")
        if shortened:
            print(f"{shortened} of them would be shortened to fit.")
        print("No model was called. Run again with --yes to ask for the review.")
        return 0
    try:
        review = reviewer.reviewer_read(p, _llm(args))
    except write.WriteError as exc:
        return _err(str(exc))
    project.save_project(p)
    if args.json:
        print(json.dumps(review, indent=2, ensure_ascii=False))
        return 0
    counts = review["counts"]
    print(f"{_n(counts['concerns'], 'concern')} from one model's read of "
          f"{_n(review['sections_read'], 'section')}.")
    print(f"The words quoted were found in the paper for {counts['quote_found']} of {counts['concerns']}.")
    if review["sections_shortened"]:
        print(f"{review['sections_shortened']} of {review['sections_read']} sections were shortened "
              "to fit, so their ends were not read.")
    if counts["dropped"]:
        print(f"{counts['dropped']} more concerns were given and not kept.")
    for c in review["concerns"]:
        print(f"  [{c['severity']}] {c['section'] or 'no section named'}: {c['concern']}")
        if c["quote_found"]:
            print(f"      quoted: \"{c['quote']}\"")
        else:
            print("      quote not found in the paper, so this concern is not tied to its words")
        if c["suggestion"]:
            print(f"      suggested: {c['suggestion']}")
    print("A model's opinion, not a check. Answer the quoted ones with: "
          f"research-companion paper answer {p['id']}")
    return 0


def _cmd_answer(args: argparse.Namespace) -> int:
    """Revise sections to answer the reviewer's quoted concerns; a revision
    is kept only when the check finds no more problems in it."""
    from research_companion.paperwriter import project, reviewer, write

    p = _load(args.project_id)
    if p is None:
        return 1
    review = p.get("review") or {}
    if not review.get("concerns"):
        return _err("this paper has not been read by a reviewer yet. Ask for it with: "
                    f"research-companion paper review {p['id']} --yes")
    plan = reviewer.to_address(p)
    titles = {s["id"]: s["title"] for s in p.get("outline") or []}
    todo = plan["sections"]
    if args.section:
        todo = [s for s in todo if s["section_id"] == args.section]
        if not todo:
            return _err("the reviewer raised no concern quoted from that section as it stands now.")
    total = len(review["concerns"])
    left = []
    if plan["left_out_not_quoted"]:
        left.append(f"{plan['left_out_not_quoted']} left out: the words quoted are not in a "
                    "written, ticked section.")
    if plan["left_out_changed"]:
        left.append(f"{plan['left_out_changed']} left out: the section changed after the review.")
    if not todo:
        print(f"No concern can be answered: 0 of {total}. No model was called.")
        for line in left:
            print(line)
        return 0
    n = sum(s["concerns"] for s in todo)
    print(f"{n} of {_n(total, 'concern')} can be answered, in {_n(len(todo), 'section')}, "
          f"one model call each: {_n(len(todo), 'model call')}.")
    for s in todo:
        print(f"  {s['section_id']}  {titles.get(s['section_id'], '')} ({_n(s['concerns'], 'concern')})")
    for line in left:
        print(line)
    if not args.yes:
        print("Nothing was changed and no model was called. Run again with --yes to revise them.")
        return 0
    llm = _llm(args)
    kept = 0
    for done, s in enumerate(todo):
        sid = s["section_id"]
        try:
            section = reviewer.address(p, sid, llm)
        except write.WriteError as exc:
            return _err(f"stopped at {titles.get(sid, sid)}: {exc} {done} of {len(todo)} were revised.")
        project.save_project(p)
        kept += bool(section["last_fix"]["kept"])
        print(_fix_line(titles.get(sid, sid), section["last_fix"]))
    print(f"{kept} of {len(todo)} revisions were kept. Whether the concern is answered was not "
          "checked: only that the revision added no problem the check can see.")
    return 0


def _cmd_make_draft(args: argparse.Namespace) -> int:
    """Save the assembled paper to the library and make it the draft. Free."""
    from research_companion import cli as main_cli
    from research_companion import store
    from research_companion.paperwriter import handoff, project, write

    p = _load(args.project_id)
    if p is None:
        return 1
    before = store.get_draft_paper_id()
    try:
        saved = handoff.save_as_draft(p)
    except handoff.HandoffError as exc:
        return _err(str(exc))
    replaced = None
    if before and before != saved["paper_id"]:
        meta = store.PaperMetadata.load(before)
        replaced = {"paper_id": before, "title": meta.title if meta else before}
    # Set the same way every draft is set, so the journey record is made in one place.
    code = main_cli._cmd_set_draft(argparse.Namespace(paper_id=saved["paper_id"], show=False, clear=False))
    if code:
        return code
    p["handoff"] = {**saved, "at": write._now(), "replaced": replaced}
    project.save_project(p)
    total = saved["sections_written"] + len(saved["sections_missing"])
    print(f"The paper is now the draft: {saved['words']} words, {saved['sections_written']} of "
          f"{total} ticked sections written.")
    if replaced:
        print(f"It replaces the draft that was set: {replaced['title']}.")
    if saved["reading_dropped"]:
        print("The text changed, so the model's reading of the earlier text was removed.")
    if not handoff.was_read(saved["paper_id"]):
        print("No model has read it, so checks that search by the paper's ideas use its title only.")
    print("Check it with: research-companion agents")
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    from research_companion import store
    from research_companion.paperwriter import pdf
    from research_companion.paperwriter.api import export_files
    from research_companion.paperwriter.assemble import assemble

    p = _load(args.project_id)
    if p is None:
        return 1
    paper = assemble(p)
    out = Path(args.out)
    files = export_files(paper)
    if args.style_dir and not args.pdf:
        return _err("--style-dir is only used with --pdf.")
    existing = [name for name in files if (out / name).exists()]
    if existing and not args.force:
        return _err(f"{out} already holds {', '.join(existing[:4])}. "
                    "Nothing was written. Use --force to replace them.")
    for name, text in files.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        store.atomic_write_text(path, text)
    print(f"{len(files)} files written to {out}.")
    for missing in paper["stats"].get("figures_not_in_latex") or []:
        print(f"Not drawn in the LaTeX paper: {missing['id']} ({missing['reason']}). A box stands in for it.")
    print(paper["warning"])
    if not args.pdf:
        return 0
    # Asked for and not built is a failure, with the reason; never a quiet skip.
    try:
        if args.style_dir:
            copied = pdf.copy_style_files(args.style_dir, out)
            print(f"{len(copied)} style files copied from {args.style_dir}.")
        tool = pdf.find_tool()
        if tool is not None:
            print(f"Building paper.pdf with {tool['name']}. {tool['note']}".rstrip())
        done = pdf.build(out, tool=tool, style=paper.get("latex_style", ""))
    except pdf.PdfError as exc:
        return _err(str(exc))
    print(f"paper.pdf written ({done['bytes']} bytes, {done['seconds']} seconds, {done['tool']}).")
    return 0


def add_parser(sub, providers: list[str]) -> None:
    pp = sub.add_parser("paper", help="Write a draft paper from an idea, result files and the library")
    psub = pp.add_subparsers(dest="paper_cmd", required=True)

    one = psub.add_parser("list", help="List the paper projects of the open research")
    one.add_argument("--json", action="store_true", help="JSON output")
    one.set_defaults(func=_cmd_list)

    one = psub.add_parser("new", help="Start a paper project with the standard outline")
    one.add_argument("title", help="Working title")
    one.add_argument("--idea-file", help="A text file with your idea and findings, in your own words")
    one.add_argument("--venue", help="Target venue, for example ACL")
    one.add_argument("--results", help="Folder with your result files and logs")
    one.set_defaults(func=_cmd_new)

    one = psub.add_parser("tables", help="Read the tables in the results folder. Free.")
    one.add_argument("project_id")
    one.set_defaults(func=_cmd_tables)

    one = psub.add_parser("show", help="The outline, and what each written section's check found")
    one.add_argument("project_id")
    one.set_defaults(func=_cmd_show)

    one = psub.add_parser(
        "write", help="Write sections: one paid model call each. Prints the plan; spends only with --yes.")
    one.add_argument("project_id")
    one.add_argument("--section", help="Write (or write again) this one section, by id")
    one.add_argument("--yes", action="store_true", help="Make the model calls the plan lists")
    one.add_argument("--provider", choices=providers, default=None)
    one.add_argument("--model", default=None, help="Model override")
    one.set_defaults(func=_cmd_write)

    one = psub.add_parser(
        "find", help="Search the public catalogues for papers to cite. Free; sends only the words of each search.")
    one.add_argument("project_id")
    one.add_argument("--query", action="append",
                     help="A search of a few words. Repeat for more. Default: searches from the title and outline")
    one.add_argument("--all", action="store_true", help="List every paper kept, not the first 15")
    one.add_argument("--no-cited", action="store_true",
                     help="Do not also look up, by title, the papers your library's papers cite most")
    one.set_defaults(func=_cmd_find)

    one = psub.add_parser("found", help="The papers the last search found, and which are in use")
    one.add_argument("project_id")
    one.add_argument("--all", action="store_true", help="List every paper kept, not the first 15")
    one.add_argument("--json", action="store_true", help="JSON output")
    one.set_defaults(func=_cmd_found)

    one = psub.add_parser("use", help="Choose which found papers the writer may cite, from their abstracts only")
    one.add_argument("project_id")
    one.add_argument("keys", nargs="*", help="Keys of found papers, as 'paper find' lists them")
    one.add_argument("--none", action="store_true", help="Use none of the found papers")
    one.set_defaults(func=_cmd_use)

    one = psub.add_parser(
        "score", help="The paper in counts, optionally beside a real paper's reference list. Free: no model, no network.")
    one.add_argument("project_id")
    one.add_argument("--against", metavar="PAPER_ID",
                     help="A paper in your library: how many of its references this draft also cites")
    one.add_argument("--all", action="store_true", help="With --against: list every reference not cited here")
    one.add_argument("--json", action="store_true", help="JSON output")
    one.set_defaults(func=_cmd_score)

    one = psub.add_parser(
        "bench", help="Write library papers again from their abstracts, their own text withheld, and count "
                      "the result. Prints the plan; spends only with --yes.")
    one.add_argument("paper_ids", nargs="*", metavar="PAPER_ID",
                     help="Library papers to write again. With none, lists which can be used. Free.")
    one.add_argument("--sections", help="Section kinds to write, comma separated "
                                        "(default: introduction,related_work)")
    one.add_argument("--find", type=int, default=0, metavar="N",
                     help="Search the public catalogues by each paper's title first and cite the first N "
                          "usable papers from their abstracts. Free; only the title's words are sent.")
    one.add_argument("--yes", action="store_true", help="Make the model calls the plan lists")
    one.add_argument("--json", action="store_true", help="JSON output")
    one.add_argument("--provider", choices=providers, default=None)
    one.add_argument("--model", default=None, help="Model override")
    one.set_defaults(func=_cmd_bench)

    one = psub.add_parser(
        "fix", help="Revise the sections whose check found a problem; a revision is kept only when the "
                    "check finds fewer problems in it. Prints the plan; spends only with --yes.")
    one.add_argument("project_id")
    one.add_argument("--section", help="One section id (default: every section with a problem)")
    one.add_argument("--yes", action="store_true", help="Make the model calls the plan lists")
    one.add_argument("--provider", choices=providers, default=None)
    one.add_argument("--model", default=None, help="Model override")
    one.set_defaults(func=_cmd_fix)

    one = psub.add_parser(
        "review", help="A reviewer's concerns from one model call, each quote checked against the paper. "
                       "Prints the plan; spends only with --yes.")
    one.add_argument("project_id")
    one.add_argument("--yes", action="store_true", help="Make the one model call")
    one.add_argument("--json", action="store_true", help="JSON output")
    one.add_argument("--provider", choices=providers, default=None)
    one.add_argument("--model", default=None, help="Model override")
    one.set_defaults(func=_cmd_review)

    one = psub.add_parser(
        "answer", help="Revise sections to answer the reviewer's quoted concerns; a revision is kept only "
                       "when the check finds no more problems in it. Prints the plan; spends only with --yes.")
    one.add_argument("project_id")
    one.add_argument("--section", help="One section id (default: every section with a quoted concern)")
    one.add_argument("--yes", action="store_true", help="Make the model calls the plan lists")
    one.add_argument("--provider", choices=providers, default=None)
    one.add_argument("--model", default=None, help="Model override")
    one.set_defaults(func=_cmd_answer)

    one = psub.add_parser(
        "make-draft", help="Save the paper to the library and make it the draft, so the agents can "
                           "check it. Free: no model, no network.")
    one.add_argument("project_id")
    one.set_defaults(func=_cmd_make_draft)

    one = psub.add_parser("check", help="What could not be verified. Free: no model, no network.")
    one.add_argument("project_id")
    one.add_argument("--json", action="store_true", help="JSON output")
    one.set_defaults(func=_cmd_check)

    one = psub.add_parser("export", help="Write paper.html, paper.tex, paper.md, refs.bib and figures/ to a folder")
    one.add_argument("project_id")
    one.add_argument("--out", required=True, help="Folder to write to")
    one.add_argument("--force", action="store_true", help="Replace files already there")
    one.add_argument("--pdf", action="store_true",
                     help="Also build paper.pdf with the LaTeX tool on this computer (latexmk, pdflatex or tectonic)")
    one.add_argument("--style-dir", help="With --pdf: a folder with the venue's style files, copied beside paper.tex")
    one.set_defaults(func=_cmd_export)
