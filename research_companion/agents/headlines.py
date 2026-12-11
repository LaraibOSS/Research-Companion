"""One plain line per agent result: what it found, with its denominator.

"Done" tells a researcher nothing. Each agent returns its own data shape; this
reads that shape and says what happened in words, including when there was
nothing to examine. It never interprets beyond the numbers the agent returned,
and an unknown or malformed shape yields None (the page then shows no line)
rather than a guess.
"""
from __future__ import annotations

from collections.abc import Callable


def _n(value) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _plural(n: int, one: str, many: str | None = None) -> str:
    return f"{n} {one if n == 1 else (many or one + 's')}"


def _ingest(d: dict) -> str:
    if d.get("not_read_by_model"):
        # Written by the paper writer: its text is there, a model's summary
        # of it is not. Saying "Read the paper" would claim a step not done.
        return ("Loaded the paper's text. No model has read it, so the checks that read the "
                "text can run, and the ones that search by its ideas use its title only.")
    return f"Read the paper. Your library graph now has {_plural(_n(d.get('graph_nodes')), 'node')}."


def _priorart(d: dict) -> str:
    n = _n(d.get("count"))
    line = f"Found {_plural(n, 'related paper')}." if n else "The search found no related papers."
    left_out = []
    if _n(d.get("excluded_self")):
        left_out.append(f"this paper itself ({_n(d.get('excluded_self'))})")
    if _n(d.get("excluded_later")):
        left_out.append(f"{_n(d.get('excluded_later'))} published after {d.get('cutoff_year')}")
    return f"{line} Left out: {', '.join(left_out)}." if left_out else line


def _citation(d: dict) -> str:
    c = d.get("counts") or {}
    total = _n(c.get("verified")) + _n(c.get("suspect")) + _n(c.get("unverified"))
    if not total:
        return "No references were found to check."
    # A reference no catalogue could be reached for is saved as "unverified"
    # too. It was not looked up, so it is not counted as not found.
    from research_companion.agents.findings import reference_was_checked

    refs = d.get("references")
    not_checked = sum(1 for r in refs if isinstance(r, dict) and r.get("status") == "unverified"
                      and not reference_was_checked(r)) if isinstance(refs, list) else 0
    not_checked = min(not_checked, _n(c.get("unverified")))
    unchecked = f"{not_checked} could not be checked, " if not_checked else ""
    return (f"{_n(c.get('verified'))} found, {_n(c.get('suspect'))} with mismatched details, "
            f"{_n(c.get('unverified')) - not_checked} not found, {unchecked}of {total} references.")


def _summary_text(d: dict) -> str | None:
    s = d.get("summary")
    if isinstance(s, dict) and isinstance(s.get("text"), str) and s["text"]:
        text = s["text"]
        return text[0].upper() + text[1:] + ("" if text.endswith(".") else ".")
    return None


def _results(d: dict) -> str | None:
    """The check's own one-line summary: it already states the denominator
    and, when nothing was checked, says so."""
    s = d.get("summary")
    return s if isinstance(s, str) and s else None


def _rebuttal(d: dict) -> str:
    drafts = [x for x in (d.get("drafts") or []) if isinstance(x, dict)]
    if not drafts:
        return "No reply was drafted."
    check = sum(1 for x in drafts if x.get("evidence_status") == "unverified")
    line = f"Drafted {_plural(len(drafts), 'reply', 'replies')}."
    if check:
        line += (f" {check} of {len(drafts)} quote words that are not in the paper: "
                 "check them before sending.")
    return line


def _compliance(d: dict) -> str:
    checks = d.get("checks") or []
    applied = [c for c in checks if c.get("status") in ("ok", "finding")]
    if not applied:
        return "No venue rule could be applied."
    findings = [c for c in applied if c.get("status") == "finding"]
    if not findings:
        return f"No problems in the {_plural(len(applied), 'rule')} that applied."
    return f"{_plural(len(findings), 'problem')} in {_plural(len(applied), 'rule')} checked."


def _reproducibility(d: dict) -> str:
    code, data = len(d.get("code_links") or []), len(d.get("data_links") or [])
    stmt = "an availability statement" if d.get("has_availability_statement") \
        else "no availability statement"
    return (f"{_plural(code, 'code link')}, {_plural(data, 'data link')}, {stmt}. "
            f"Level: {d.get('level') or 'unknown'}.")


def _ethics(d: dict) -> str:
    present = len(d.get("present") or [])
    missing = d.get("missing_expected") or []
    line = f"{_plural(present, 'declaration')} found."
    if missing:
        line += (" Expected but missing: "
                 f"{', '.join(str(m).replace('_', ' ') for m in missing)}.")
    withheld = d.get("withheld_for_review") or []
    if withheld:
        line += f" {len(withheld)} left out for anonymous review."
    return line


def _counts_line(d: dict, order: tuple[str, ...], nothing: str) -> str:
    c = d.get("counts") or {}
    parts = [f"{_n(c.get(k))} {k.replace('_', ' ')}" for k in order if _n(c.get(k))]
    return ", ".join(parts) + "." if parts else nothing


def _novelty(d: dict) -> str:
    return _counts_line(d, ("novel", "incremental", "overlaps", "anticipated", "unassessed"),
                        "No contribution could be assessed.")


def _severity(d: dict) -> str:
    return _counts_line(d, ("critical", "major", "minor"), "Nothing to rank.")


def _taxonomy(d: dict) -> str:
    n = _n(d.get("count"))
    return f"Grouped related work into {_plural(n, 'theme')}." if n else "No themes formed."


def _benchmark(d: dict) -> str:
    rows = [r for r in d.get("suggestions") or [] if isinstance(r, dict)]
    if not rows:
        return "No benchmarks to suggest."
    if not any("in_paper" in r for r in rows):
        # Saved before each row said whether the paper already uses it.
        return f"Listed {_plural(len(rows), 'dataset')} from your library's graph."
    new = [r for r in rows if not r.get("in_paper")
           and (_n(r.get("prior_art_mentions")) or _n(r.get("library_papers")))]
    if not new:
        return "Other papers use no benchmark that this paper does not already use."
    return (f"{_plural(len(new), 'benchmark')} used by other papers "
            f"{'is' if len(new) == 1 else 'are'} not in this paper.")


def _venuefit(d: dict) -> str | None:
    if d.get("skipped"):
        return f"Not assessed: {d.get('reason') or 'no venue'}."
    fit = d.get("fit")
    return f"Fit with the venue: {fit}." if fit else None


def _tracker(d: dict) -> str:
    n = _n(d.get("count"))
    return f"Found {_plural(n, 'recent paper')} on this topic." if n else "No recent papers found."


def _confidence(d: dict) -> str:
    n = len(d.get("claims") or [])
    return f"Scored {_plural(n, 'claim')}." if n else "No claims to score."


def _citation_polarity(d: dict) -> str:
    n = len(d.get("citations") or [])
    return f"Labelled {_plural(n, 'citation')}." if n else "No citations to label."


_HEADLINES: dict[str, Callable[[dict], str | None]] = {
    "ingest": _ingest,
    "priorart": _priorart,
    "citation": _citation,
    "statsoundness": _summary_text,
    "results": _results,
    "rebuttal": _rebuttal,
    "overlap": _summary_text,
    "compliance": _compliance,
    "reproducibility": _reproducibility,
    "ethics": _ethics,
    "novelty": _novelty,
    "severity": _severity,
    "taxonomy": _taxonomy,
    "benchmark": _benchmark,
    "venuefit": _venuefit,
    "tracker": _tracker,
    "confidence": _confidence,
    "citation_polarity": _citation_polarity,
}


def headline(agent: str, data: dict | None) -> str | None:
    """A plain sentence for one agent's successful result, or None."""
    fn = _HEADLINES.get(agent)
    if fn is None or not isinstance(data, dict):
        return None
    try:
        return fn(data)
    except Exception:  # noqa: BLE001 - a malformed result shows no line, never a wrong one
        return None
