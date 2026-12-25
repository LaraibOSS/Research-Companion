"""The full result of one check, arranged for the Lab's results panel.

`headlines.headline` reduces a result to one sentence. That is enough for a
card, and not enough to act on: "2 not found, of 12 references" does not say
which two. This module turns the same saved result into groups of items, each
with the reasons the check recorded.

The rules are the headline's rules. Nothing here judges anything: every item,
reason and count is copied from what the check saved. What could not be
checked is its own group and its own count, never folded into a pass or a
miss. A malformed result yields no groups rather than a guess, and an agent
with no arrangement here has no detail at all (`has_detail` is False), so the
page offers nothing instead of an empty panel.

Shape returned by :func:`lane_detail`::

    {"agent", "state": "done" | "failed" | "not_run", "error", "headline",
     "counts": [{"label", "n"}], "total": {"label", "n"} | None,
     "groups": [{"key", "title", "tone", "items": [{"title", "lines": [str]}]}],
     "notes": [str]}

``tone`` is one of ``bad``, ``warn``, ``muted``, ``ok``.
"""
from __future__ import annotations

from collections.abc import Callable

from research_companion.agents.headlines import headline

#: The opening of the reason given when no catalogue could be reached. A result
#: saved before references carried a ``checked`` flag is recognised by it.
_COULD_NOT_VERIFY = "Could not verify"


def _n(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _dicts(value) -> list[dict]:
    return [v for v in value if isinstance(v, dict)] if isinstance(value, list) else []


def _strings(value) -> list[str]:
    return [str(v) for v in value if v not in (None, "")] if isinstance(value, list) else []


def _group(key: str, title: str, tone: str, items: list[dict]) -> dict:
    return {"key": key, "title": title, "tone": tone, "items": items}


def _item(title, lines=()) -> dict:
    return {"title": str(title or "").strip() or "(no title)",
            "lines": [str(line) for line in lines if line]}


def _nonempty(groups: list[dict]) -> list[dict]:
    return [g for g in groups if g["items"]]


# -- references -----------------------------------------------------------------

def reference_was_checked(row: dict) -> bool:
    """False when no catalogue could be reached for this reference."""
    if "checked" in row:
        return bool(row["checked"])
    reasons = _strings(row.get("reasons"))
    return not (reasons and reasons[0].startswith(_COULD_NOT_VERIFY))


def reference_counts(rows: list[dict]) -> dict[str, int]:
    """Found, mismatched, not found and not checked, each counted once."""
    tally = {"verified": 0, "suspect": 0, "not_found": 0, "not_checked": 0}
    for row in rows:
        status = row.get("status")
        if status in ("verified", "suspect"):
            tally[status] += 1
        elif reference_was_checked(row):
            tally["not_found"] += 1
        else:
            tally["not_checked"] += 1
    return tally


def _citation(d: dict, _titles: dict) -> dict:
    rows = _dicts(d.get("references"))
    buckets: dict[str, list[dict]] = {"suspect": [], "not_found": [], "not_checked": [],
                                      "verified": []}
    for row in rows:
        lines = _strings(row.get("reasons"))
        lines += [f"Notice on the matched record: {n.replace('_', ' ')}"
                  for n in _strings(row.get("notices"))]
        status = row.get("status")
        if status in ("verified", "suspect"):
            key = status
        else:
            key = "not_found" if reference_was_checked(row) else "not_checked"
        buckets[key].append(_item(row.get("title") or "(untitled reference)", lines))
    tally = reference_counts(rows)
    notes = []
    if not rows:
        notes.append("No references were found in the paper, so nothing was checked.")
    elif d.get("source") == "summary":
        notes.append("The paper's reference list could not be read. Only the works named "
                     "in the model's summary of the paper were looked up, which is not "
                     "the full bibliography.")
    n_unparsed = d.get("n_unparsed")
    if isinstance(n_unparsed, int) and n_unparsed > 0:
        notes.append(f"{n_unparsed} {'line' if n_unparsed == 1 else 'lines'} of the "
                     "reference list could not be read as a reference and "
                     f"{'was' if n_unparsed == 1 else 'were'} not looked up.")
    if buckets["not_found"]:
        notes.append("Not found does not mean invented: a real work can be missing from "
                     "every catalogue, or cited in a form the lookup did not match.")
    if buckets["not_checked"]:
        notes.append("References that could not be checked were not looked up at all. "
                     "Run the check again later to cover them.")
    return {
        "counts": [{"label": "found", "n": tally["verified"]},
                   {"label": "with mismatched details", "n": tally["suspect"]},
                   {"label": "not found", "n": tally["not_found"]},
                   {"label": "could not be checked", "n": tally["not_checked"]}],
        "total": {"label": "references", "n": len(rows)},
        "groups": _nonempty([
            _group("suspect", "Found, with details that do not match", "warn", buckets["suspect"]),
            _group("not_found", "Not found in any catalogue", "bad", buckets["not_found"]),
            _group("not_checked", "Could not be checked", "muted", buckets["not_checked"]),
            _group("verified", "Found", "ok", buckets["verified"]),
        ]),
        "notes": notes,
    }


# -- statistics -------------------------------------------------------------------

def _stat_lines(f: dict) -> list[str]:
    lines = []
    if f.get("test_type") == "mean":
        if f.get("status") == "impossible_mean":
            lines.append(f"A mean of {f.get('mean')} cannot come from {f.get('n')} whole-number "
                         "responses.")
    elif "recomputed_p" in f:
        lines.append(f"Reported p {f.get('p_operator')} {f.get('p_reported')}; "
                     f"recomputed p = {f.get('recomputed_p')}.")
    lines += _strings(f.get("assumptions"))
    return lines


def _statsoundness(d: dict, _titles: dict) -> dict:
    findings = _dicts(d.get("findings"))
    s = d.get("summary") if isinstance(d.get("summary"), dict) else {}
    by: dict[str, list[dict]] = {"decision_inconsistent": [], "impossible_mean": [],
                                 "inconsistent": [], "consistent": []}
    for f in findings:
        if f.get("status") in by:
            by[f["status"]].append(_item(f.get("raw"), _stat_lines(f)))
    total = _n(s.get("n_tests")) + _n(s.get("n_means"))
    notes = []
    if not total:
        notes.append("No statistics were found in a form the checker reads. This is not a "
                     "pass: nothing was recomputed.")
    if isinstance(d.get("reporting"), dict):
        from research_companion.statcheck.spread import note as spread_note
        said = spread_note(d["reporting"])
        if said:
            notes.append(said)
    return {
        "counts": [{"label": "flip the significance decision",
                    "n": len(by["decision_inconsistent"])},
                   {"label": "impossible means", "n": len(by["impossible_mean"])},
                   {"label": "inconsistent p-values", "n": len(by["inconsistent"])},
                   {"label": "consistent", "n": len(by["consistent"])}],
        "total": {"label": "reported tests and means", "n": total},
        "groups": _nonempty([
            _group("decision_inconsistent",
                   "The recomputed p-value changes whether the result is significant", "bad",
                   by["decision_inconsistent"]),
            _group("impossible_mean", "Means that are arithmetically impossible", "bad",
                   by["impossible_mean"]),
            _group("inconsistent", "The recomputed p-value differs from the reported one",
                   "warn", by["inconsistent"]),
            _group("consistent", "Consistent", "ok", by["consistent"]),
        ]),
        "notes": notes,
    }


# -- overlap ------------------------------------------------------------------------

def _paraphrase_note(summary: dict) -> str:
    """What was and was not looked for. No reworded passages found is only a
    result when that pass actually ran."""
    p = summary.get("paraphrase") if isinstance(summary.get("paraphrase"), dict) else {}
    if p.get("state") == "ran":
        return f"Reworded passages were also looked for: {_n(summary.get('n_semantic'))} found."
    if p.get("state") == "not_run":
        reason = str(p.get("reason") or "the reason was not recorded")
        return ("The check for reworded passages is switched on but did not run: "
                f"{reason}. Only matching wording was checked.")
    return "Looks for matching wording only. Reworded passages are not looked for."


def _overlap(d: dict, titles: dict) -> dict:
    findings = _dicts(d.get("findings"))
    s = d.get("summary") if isinstance(d.get("summary"), dict) else {}
    by_paper: dict[str, list[dict]] = {}
    for f in findings:
        pid = str(f.get("matched_paper_id") or "")
        score = f.get("score")
        line = (f"{round(float(score) * 100)}% of this passage's wording is in that paper."
                if isinstance(score, (int, float)) else "")
        by_paper.setdefault(pid, []).append(_item(f.get("snippet"), [line]))
    compared = _n(s.get("n_compared"))
    # Results saved before the passage count was recorded have no such key.
    # For those nothing is claimed: no count, and no "clean" group.
    counted = "n_examined" in s
    examined = _n(s.get("n_examined"))
    too_short = _n(s.get("n_too_short"))
    groups = [_group(pid, str(titles.get(pid) or pid or "Unknown paper"), "warn", items)
              for pid, items in by_paper.items()]
    counts = [{"label": "passages flagged", "n": len(findings)}]
    notes = []
    if not compared:
        notes.append("There were no other papers in your library to compare with, so "
                     "nothing was checked.")
    else:
        notes.append("Compared with the papers in your library only, not with the web.")
        notes.append(_paraphrase_note(s))
        if counted:
            counts.append({"label": "passages compared", "n": examined})
            if not examined:
                notes.append("No passage of this paper was long enough to compare. This is "
                             "not a pass: nothing was checked.")
            elif not findings:
                groups.append(_group("clean", "No matching wording", "ok", [_item(
                    f"None of the {examined} passage{'' if examined == 1 else 's'} compared "
                    "repeats the wording of a paper in your library.")]))
            if too_short:
                notes.append(f"{too_short} short passage{'' if too_short == 1 else 's'} "
                             f"{'was' if too_short == 1 else 'were'} skipped: too short to "
                             "judge.")
        p = s.get("paraphrase") if isinstance(s.get("paraphrase"), dict) else {}
        if p.get("state") == "not_run":
            # Asked for and not done. Listed as its own group so the result is
            # never shown as a clean pass while part of it did not run.
            groups.append(_group("paraphrase_not_run", "Not checked", "muted", [_item(
                "Reworded passages",
                [str(p.get("reason") or "the reason was not recorded")])]))
    return {
        "counts": counts,
        "total": {"label": "papers compared", "n": compared},
        "groups": groups,
        "notes": notes,
    }


# -- venue rules ----------------------------------------------------------------------

def _compliance(d: dict, _titles: dict) -> dict:
    checks = _dicts(d.get("checks"))
    desk, warn, skipped, ok = [], [], [], []
    for c in checks:
        item = _item(c.get("message") or c.get("check"), [c.get("detail")])
        if c.get("status") == "finding":
            (desk if c.get("severity") == "desk_reject" else warn).append(item)
        elif c.get("status") == "skipped":
            skipped.append(item)
        else:
            ok.append(item)
    notes = _strings([d.get("disclaimer")])
    if not checks:
        notes.append("No venue rule could be applied, so nothing was checked. Name a target "
                     "venue the tool knows and run the check again.")
    return {
        "counts": [{"label": "likely desk rejections", "n": len(desk)},
                   {"label": "warnings", "n": len(warn)},
                   {"label": "passed", "n": len(ok)},
                   {"label": "could not be applied", "n": len(skipped)}],
        "total": {"label": "rules applied", "n": len(checks) - len(skipped)},
        "groups": _nonempty([
            _group("desk_reject", "Likely to cause a desk rejection", "bad", desk),
            _group("warning", "Warnings", "warn", warn),
            _group("skipped", "Rules that could not be applied", "muted", skipped),
            _group("ok", "Passed", "ok", ok),
        ]),
        "notes": notes,
    }


# -- declarations and reproducibility ---------------------------------------------------

def _label(name: str) -> str:
    return str(name).replace("_", " ").capitalize()


def _ethics(d: dict, _titles: dict) -> dict:
    present = _strings(d.get("present"))
    absent = _strings(d.get("absent"))
    expected = set(_strings(d.get("missing_expected")))
    withheld = [n for n in _strings(d.get("withheld_for_review")) if n in absent]
    missing = [n for n in absent if n in expected]
    other = [n for n in absent if n not in expected and n not in withheld]
    notes = ["Declarations are found by matching common wording. One phrased unusually "
             "can be missed, so check anything listed as not found."]
    counts = [{"label": "found", "n": len(present)},
              {"label": "expected but missing", "n": len(missing)}]
    if withheld:
        counts.append({"label": "left out for anonymous review", "n": len(withheld)})
        notes.insert(0, "The paper says it is anonymised for review. Statements that name "
                        "the authors or their funders are normally added after acceptance, "
                        "so they are not counted as missing. Add them to the final version.")
    counts.append({"label": "not found", "n": len(other)})
    return {
        "counts": counts,
        "total": {"label": "declarations looked for", "n": len(present) + len(absent)},
        "groups": _nonempty([
            _group("missing_expected", "Expected by most venues, and not found", "warn",
                   [_item(_label(n)) for n in missing]),
            _group("withheld", "Left out for anonymous review", "muted",
                   [_item(_label(n)) for n in withheld]),
            _group("absent", "Not found (not every paper needs these)", "muted",
                   [_item(_label(n)) for n in other]),
            _group("found", "Found", "ok", [_item(_label(n)) for n in present]),
        ]),
        "notes": notes,
    }


def _reproducibility(d: dict, _titles: dict) -> dict:
    code, data = _strings(d.get("code_links")), _strings(d.get("data_links"))
    missing = _strings(d.get("missing"))
    signals = d.get("signals") if isinstance(d.get("signals"), dict) else {}
    described = [_label(k) for k, v in signals.items() if v]
    return {
        "counts": [{"label": "code links", "n": len(code)},
                   {"label": "data links", "n": len(data)},
                   {"label": "things missing", "n": len(missing)}],
        "total": None,
        "groups": _nonempty([
            _group("missing", "Missing", "warn", [_item(m) for m in missing]),
            _group("code_links", "Code links found", "ok", [_item(u) for u in code]),
            _group("data_links", "Data links found", "ok", [_item(u) for u in data]),
            _group("described", "Described in the methods", "ok", [_item(s) for s in described]),
        ]),
        "notes": [f"Level: {d.get('level') or 'unknown'}. "
                  + ("An availability statement was found."
                     if d.get("has_availability_statement")
                     else "No availability statement was found."),
                  "Links are found by their address. Whether they work was not checked."],
    }


# -- reported numbers against the researcher's files -----------------------------

#: A long folder of checkpoints would bury the result under its skipped files.
_MAX_SKIPPED_FILES_LISTED = 20


def _results(d: dict, _titles: dict) -> dict:
    items = _dicts(d.get("items"))
    found, missing = [], []
    for it in items:
        lines = [f"...{it.get('context')}..."] if it.get("context") else []
        where = it.get("where") if isinstance(it.get("where"), dict) else None
        if it.get("status") == "found" and where:
            lines.append(f"{where.get('file')} line {where.get('line')}: {where.get('value')}")
            found.append(_item(it.get("number"), lines))
        else:
            missing.append(_item(it.get("number"), lines))

    skipped = _dicts(d.get("files_skipped"))
    skipped_items = [_item(s.get("file"), [s.get("reason")])
                     for s in skipped[:_MAX_SKIPPED_FILES_LISTED]]
    notes = []
    if not d.get("checked"):
        notes.append("Nothing was checked. This is not a pass and not a failure.")
    notes.append(f"Files read: {len(_strings(d.get('files_read')))}. "
                 f"Files not read: {len(skipped)}.")
    if len(skipped) > _MAX_SKIPPED_FILES_LISTED:
        notes.append(f"Only the first {_MAX_SKIPPED_FILES_LISTED} files that were not read "
                     "are listed.")
    notes += _strings(d.get("limits"))
    return {
        "counts": [{"label": "found in your files", "n": len(found)},
                   {"label": "not found", "n": len(missing)}],
        "total": {"label": "reported numbers", "n": len(items)},
        "groups": _nonempty([
            # Neutral on purpose: the run may simply not be in the folder.
            _group("not_found", "Not found in the files that were read", "muted", missing),
            _group("found", "Found in a supplied file", "ok", found),
            _group("files_skipped", "Files that were not read", "muted", skipped_items),
        ]),
        "notes": notes,
    }


# -- replies to reviewers ----------------------------------------------------------

def _rebuttal(d: dict, _titles: dict) -> dict:
    """Drafted replies, grouped by what the quote check found.

    The quote check is computed: every quoted span in a reply is looked for in
    the paper's text. A reply with a quote that is not there is listed first.
    A reply with no quotes was not checked, and is never shown as verified.
    """
    concerns = {c.get("concern_id"): c for c in _dicts(d.get("concerns"))}
    by: dict[str, list[dict]] = {"unverified": [], "no_quotes": [], "verified": []}
    drafts = _dicts(d.get("drafts"))
    for draft in drafts:
        concern = concerns.get(draft.get("concern_id")) or {}
        who = " ".join(str(x) for x in (concern.get("reviewer"), draft.get("concern_id")) if x)
        lines = []
        if concern.get("text"):
            lines.append(f"Concern: {concern['text']}")
        lines.append(f"Draft reply: {draft.get('reply') or '(the model returned no reply)'}")
        if draft.get("planned_revision"):
            lines.append(f"Planned revision: {draft['planned_revision']}")
        lines += [f"Quoted, but not found in the paper: \u201c{span}\u201d"
                  for span in _strings(draft.get("unverified_spans"))]
        status = draft.get("evidence_status")
        by[status if status in by else "no_quotes"].append(_item(who or "Concern", lines))
    notes = ["These are drafts written by a model. Read and edit each one before sending."]
    if by["no_quotes"]:
        notes.append("A reply that quotes nothing from the paper could not be checked "
                     "against it. That is not a pass.")
    changelog = _strings(d.get("changelog"))
    if changelog:
        notes.append("Revisions the replies promise: " + " | ".join(changelog))
    return {
        "counts": [{"label": "quote something not in the paper", "n": len(by["unverified"])},
                   {"label": "quote nothing, so were not checked", "n": len(by["no_quotes"])},
                   {"label": "quote the paper correctly", "n": len(by["verified"])}],
        "total": {"label": "drafted replies", "n": len(drafts)},
        "groups": _nonempty([
            _group("unverified", "Quotes words that are not in the paper", "warn",
                   by["unverified"]),
            _group("no_quotes", "Quotes nothing from the paper, so not checked", "muted",
                   by["no_quotes"]),
            _group("verified", "Every quote was found in the paper", "ok", by["verified"]),
        ]),
        "notes": notes,
    }


# -- papers found by a search --------------------------------------------------------

def _shares_line(shares) -> str:
    """Why a found paper is listed, in words: which of the paper's ideas its
    title and abstract contain in full, and how many of the title's words."""
    if not isinstance(shares, dict):
        return ""
    ideas = [str(c) for c in shares.get("concepts") or [] if c]
    k, of = _n(shares.get("title_words")), _n(shares.get("title_words_of"))
    title = f"{k} of {of} title words" if of else ""
    where = "its title and abstract" if shares.get("has_abstract") else "its title (no abstract was given)"
    if ideas:
        return (f"In {where}: " + "; ".join(ideas[:3])
                + (f" and {len(ideas) - 3} more" if len(ideas) > 3 else "")
                + (f"; {title}" if title else "") + ".")
    if title:
        return f"In {where}: {title}, and none of the paper's main ideas in full."
    return ""


def _found_paper(row: dict) -> dict:
    where = str(row.get("id") or "").strip()
    line = " · ".join(str(x) for x in (row.get("year"), where) if x)
    return _item(row.get("title"), [x for x in (line, _shares_line(row.get("shares"))) if x])


_NOT_CHECKED_FOR_RELEVANCE = ("These came from a catalogue search on the paper's title and "
                              "main concepts. None was checked for relevance.")


def _priorart(d: dict, _titles: dict) -> dict:
    rows = _dicts(d.get("papers"))
    notes = []
    if rows:
        notes.append(_NOT_CHECKED_FOR_RELEVANCE)
    else:
        notes.append("The search returned nothing, which does not show there is no related work.")
    by_meaning = d.get("ranked_by") == "meaning"
    if rows and by_meaning:
        notes.append("They are listed by how close each title and abstract is in meaning to the "
                     "paper's own, worked out on this machine. None was read.")
    elif rows and d.get("ranked_by") == "shared_terms":
        notes.append("They are listed by how much of the paper's own wording each title and "
                     "abstract shares. None was read.")
    if d.get("meaning_failed"):
        notes.append("Listing them by meaning was tried and failed, so they are listed by "
                     f"shared wording. The reason given: {d['meaning_failed']}")
    queries = [str(q) for q in d.get("queries") or [] if q]
    if len(queries) > 1:
        notes.append(f"{len(queries)} searches were run: " + "; ".join(queries))
    elif d.get("query"):
        notes.append(f"Searched for: {d['query']}")
    if _n(d.get("searches_failed")):
        notes.append(f"{_n(d.get('searches_failed'))} of {len(queries)} searches did not answer, "
                     "so their results are missing.")
    if _n(d.get("not_shown")):
        notes.append(f"{_n(d.get('not_shown'))} more results "
                     + ("were less close in meaning" if by_meaning
                        else "shared less of the paper's wording")
                     + " and are not listed.")
    if _n(d.get("excluded_self")):
        notes.append("The paper itself was among the results and was left out.")
    if _n(d.get("excluded_later")):
        notes.append(f"{_n(d.get('excluded_later'))} published after {d.get('cutoff_year')} "
                     "were left out: they are not prior work.")
    return {
        "counts": [{"label": "related papers found", "n": len(rows)}],
        "total": ({"label": "results from the search", "n": _n(d.get("found"))}
                  if d.get("found") is not None else None),
        "groups": _nonempty([_group("related", "Related papers found", "muted",
                                    [_found_paper(r) for r in rows])]),
        "notes": notes,
    }


def _tracker(d: dict, _titles: dict) -> dict:
    rows = _dicts(d.get("new_papers"))
    return {
        "counts": [{"label": "recent papers found", "n": len(rows)}],
        "total": None,
        "groups": _nonempty([_group("recent", "Recent papers on this topic", "muted",
                                    [_found_paper(r) for r in rows])]),
        "notes": ([_NOT_CHECKED_FOR_RELEVANCE] if rows else
                  ["The search returned nothing, which does not show nothing new was published."]),
    }


# -- benchmarks ----------------------------------------------------------------------

def _benchmark_lines(row: dict) -> list[str]:
    lines = []
    if _n(row.get("prior_art_mentions")):
        n = _n(row["prior_art_mentions"])
        lines.append(f"Named in {n} related {'paper' if n == 1 else 'papers'} found online")
    if _n(row.get("library_papers")):
        n = _n(row["library_papers"])
        lines.append(f"Used by {n} other {'paper' if n == 1 else 'papers'} in your library")
    return lines


def _benchmark(d: dict, _titles: dict) -> dict:
    rows = _dicts(d.get("suggestions"))
    if rows and not any("in_paper" in r for r in rows):
        # Saved before each row said whether the paper already uses it.
        return {
            "counts": [{"label": "datasets in your library's graph", "n": len(rows)}],
            "total": None,
            "groups": [_group("all", "Datasets in your library's graph", "muted",
                              [_item(r.get("name"), _benchmark_lines(r)) for r in rows])],
            "notes": ["This result does not say which of these the paper already uses. "
                      "Run the check again to see that."],
        }
    used_elsewhere = [r for r in rows if _n(r.get("prior_art_mentions"))
                      or _n(r.get("library_papers"))]
    new = [r for r in used_elsewhere if not r.get("in_paper")]
    already = [r for r in rows if r.get("in_paper")]
    unused = len(rows) - len(new) - len(already)
    notes = ["A benchmark is listed because other papers use it. Whether it suits this "
             "paper's question was not judged."]
    if unused > 0:
        notes.append(f"{unused} more {'dataset is' if unused == 1 else 'datasets are'} in "
                     "your library's graph but used by no other paper found, and "
                     f"{'is' if unused == 1 else 'are'} not listed.")
    return {
        "counts": [{"label": "used by other papers, not in this one", "n": len(new)},
                   {"label": "already in this paper", "n": len(already)}],
        "total": {"label": "datasets looked at", "n": len(rows)},
        "groups": _nonempty([
            _group("new", "Used by other papers, not in this one", "muted",
                   [_item(r.get("name"), _benchmark_lines(r)) for r in new]),
            _group("already", "Already in this paper", "muted",
                   [_item(r.get("name"), _benchmark_lines(r)) for r in already]),
        ]),
        "notes": notes,
    }


_DETAILS: dict[str, Callable[[dict, dict], dict]] = {
    "rebuttal": _rebuttal,
    "priorart": _priorart,
    "tracker": _tracker,
    "benchmark": _benchmark,
    "citation": _citation,
    "statsoundness": _statsoundness,
    "results": _results,
    "overlap": _overlap,
    "compliance": _compliance,
    "ethics": _ethics,
    "reproducibility": _reproducibility,
}


def has_detail(agent: str) -> bool:
    """Whether a finished run of this agent has more to show than its headline."""
    return agent in _DETAILS


def result_tone(agent: str, lane: dict | None) -> str:
    """How a finished result should be coloured in a list of agents: ``fail``,
    ``warn``, ``ok`` or ``info``.

    Read from the same groups the results panel lists, so the list and the
    panel cannot disagree. ``ok`` is returned only when something was examined
    and every group passed. Anything this cannot read, an agent with no
    pass-or-fail reading, a result with nothing examined, and a result where
    something could not be checked are all ``info``: neutral, never green.
    """
    detail = lane_detail(agent, lane)
    if not detail or detail.get("state") != "done":
        return "info"
    tones = {g.get("tone") for g in detail.get("groups") or []}
    if "bad" in tones:
        return "fail"
    if "warn" in tones:
        return "warn"
    return "ok" if tones == {"ok"} else "info"


def lane_detail(agent: str, lane: dict | None, *, titles: dict | None = None) -> dict | None:
    """Everything one agent's last run found, or None for an agent with no
    arrangement here. ``titles`` maps paper ids to titles, for results that
    name other papers."""
    fn = _DETAILS.get(agent)
    if fn is None:
        return None
    base = {"agent": agent, "state": "not_run", "error": "", "headline": None,
            "counts": [], "total": None, "groups": [], "notes": []}
    if not lane:
        return base
    if not lane.get("ok"):
        return {**base, "state": "failed", "error": str(lane.get("error") or "")}
    data = lane.get("data")
    base["state"] = "done"
    if not isinstance(data, dict):
        return base
    base["headline"] = headline(agent, data)
    try:
        base.update(fn(data, titles or {}))
    except Exception:  # noqa: BLE001 - a malformed result shows nothing, never a wrong list
        base.update({"counts": [], "total": None, "groups": [], "notes": []})
    return base
