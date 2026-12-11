"""Deterministic desk-reject compliance linter.

Checks a paper against a venue's structured submission rules (page/length,
required sections, anonymization, citation completeness). Pure: no LLM, no
network. Each check self-skips when its venue field or input is absent, so a
partially-populated venue KB is fine. Rules are KB approximations — every
result carries a disclaimer to verify against the venue's current CFP.
"""
from __future__ import annotations

import re

PAGE_SLACK = 4  # PDF page count includes refs/appendix; limits are main-text only.
CITATION_INCOMPLETE_THRESHOLD = 0.5  # flag when >half of refs lack year AND any id.
DISCLAIMER = ("Rules are KB approximations — always verify against the venue's "
              "current call for papers.")


def _finding(check: str, severity: str, message: str, detail: str = "") -> dict:
    return {"check": check, "status": "finding", "severity": severity,
            "message": message, "detail": detail}


def _ok(check: str, message: str) -> dict:
    return {"check": check, "status": "ok", "severity": None, "message": message, "detail": ""}


def _skipped(check: str, message: str) -> dict:
    return {"check": check, "status": "skipped", "severity": None, "message": message, "detail": ""}


def _check_page_limit(venue, page_count) -> dict:
    if venue.page_limit is None:
        return _skipped("page_limit", "no page limit configured for this venue")
    if page_count is None:
        return _skipped("page_limit", "no PDF on disk — page limit not checked")
    if page_count > venue.page_limit + PAGE_SLACK:
        return _finding("page_limit", "warning",
                        f"PDF is {page_count} pages, well over {venue.name}'s "
                        f"{venue.page_limit}-page main-text limit — verify your main text fits",
                        f"Counts all PDF pages (incl. references/appendix, which are often "
                        f"unlimited) with a {PAGE_SLACK}-page allowance, so it cannot isolate "
                        f"main-text length; the limit is {venue.page_limit} main-text pages.")
    return _ok("page_limit", f"{page_count} pages within the {venue.page_limit}-page limit (+slack)")


def _check_abstract_words(venue, abstract) -> dict:
    if venue.abstract_word_limit is None:
        return _skipped("abstract_word_limit", "no abstract word limit for this venue")
    if not abstract:
        return _skipped("abstract_word_limit", "no abstract found")
    n = len(abstract.split())
    if n > venue.abstract_word_limit:
        return _finding("abstract_word_limit", "warning",
                        f"Abstract is {n} words; limit is {venue.abstract_word_limit}")
    return _ok("abstract_word_limit", f"abstract {n} words within {venue.abstract_word_limit}")


_SECTION_NUM_RE = re.compile(r"^\s*\d+(?:\.\d+)*\.?\s*")


def _norm_title(title: str) -> str:
    return _SECTION_NUM_RE.sub("", (title or "")).strip().casefold()


def _group_satisfied(group, sections, fulltext) -> str:
    """How a required section is present: "section", "paragraph", or "" (absent).

    "paragraph" is a run-in heading: a paragraph that opens "Limitations. Our
    conclusions rest on ...". Many papers give limitations that way inside the
    discussion. Missing it, the check told the author of such a paper that a
    desk rejection was likely.
    """
    norms = [_norm_title(s.title) for s in (sections or [])]
    for syn in group:
        s = syn.casefold()
        if any(n == s or n.startswith(s) for n in norms):
            return "section"
    lines = (fulltext or "").splitlines()
    # Fallback: a short heading-like line in the fulltext.
    for line in lines:
        if len(line) <= 60:
            n = _norm_title(line).rstrip(":. ")
            if any(n == syn.casefold() for syn in group):
                return "section"
    for line in lines:
        if any(_opens_with_heading(line, syn) for syn in group):
            return "paragraph"
    return ""


#: What closes a run-in heading: a full stop or colon, then the sentence.
#: The heading may run on ("Limitations and future work.").
_RUN_IN_CLOSE_RE = re.compile(
    r"^(?:\s+(?:and|&)\s+[A-Za-z ]{1,30})?\s*[*_]{0,2}\s*[.:]\s*[*_]{0,2}\s+\S")


def _opens_with_heading(line: str, name: str) -> bool:
    """True when *line* is a paragraph opening with *name* as its heading.

    "Limitations. Our conclusions rest on ..." counts. The name must start the
    line, be capitalised, and be closed by a full stop or colon before the
    sentence begins, so "limitations of prior work are ..." in running prose
    does not.
    """
    body = line.lstrip().lstrip("*_")
    if not body[:1].isupper() or not body.casefold().startswith(name.casefold()):
        return False
    return bool(_RUN_IN_CLOSE_RE.match(body[len(name):]))


def _check_required_sections(venue, sections, fulltext) -> list[dict]:
    if not venue.required_sections:
        return [_skipped("required_sections", "no required sections configured for this venue")]
    out = []
    for group in venue.required_sections:
        name = f"section:{group[0]}"
        how = _group_satisfied(group, sections, fulltext)
        if how == "section":
            out.append(_ok(name, f"'{group[0]}' section present"))
        elif how == "paragraph":
            out.append(_ok(name, f"'{group[0]}' given as a paragraph with that heading, "
                                 "not as a section of its own"))
        else:
            alts = " / ".join(group)
            out.append(_finding(name, "desk_reject",
                                 f"no {group[0]} section detected",
                                 f"{venue.name} requires one of: {alts}"))
    return out


ANON_EMAIL_WINDOW = 6000  # ~first 2 pages of chars; emails later (refs) are ignored.

_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_SELF_REF_RE = re.compile(
    r"\bour (?:previous|prior|earlier) work\b|"
    r"\bwe (?:previously|earlier) (?:showed|proposed|introduced|developed)\b|"
    r"\bin our (?:previous|prior|earlier) (?:paper|work|study)\b",
    re.IGNORECASE,
)
_ACK_RE = re.compile(r"\s*\d*\.?\s*(acknowledg|funding)", re.IGNORECASE)


def _check_anonymization(venue, fulltext) -> list[dict]:
    if not venue.anonymized:
        return [_skipped("anonymization", "venue is not double-blind")]
    text = fulltext or ""
    hits = []
    m = _EMAIL_RE.search(text[:ANON_EMAIL_WINDOW])
    if m:
        hits.append(_finding("anonymization", "warning",
                             "email address near the top of the paper",
                             m.group(0)))
    if any(_ACK_RE.match(line) for line in text.splitlines()):
        hits.append(_finding("anonymization", "warning",
                             "acknowledgements/funding section present",
                             "double-blind venues require removing it before review"))
    m = _SELF_REF_RE.search(text)
    if m:
        hits.append(_finding("anonymization", "warning",
                             "self-identifying reference to prior work", m.group(0)))
    return hits or [_ok("anonymization", "no anonymization leaks detected")]


def _ref_incomplete(ref) -> bool:
    has_id = bool(getattr(ref, "doi", None) or getattr(ref, "arxiv_id", None)
                  or getattr(ref, "pmid", None))
    return not getattr(ref, "year", None) and not has_id


def _check_citation_completeness(references) -> dict:
    if references is None:
        return _skipped("citation_completeness", "no extraction — run `research-companion build` first")
    if not references:
        return _skipped("citation_completeness", "no references parsed")
    total = len(references)
    incomplete = sum(1 for r in references if _ref_incomplete(r))
    if incomplete / total > CITATION_INCOMPLETE_THRESHOLD:
        return _finding("citation_completeness", "warning",
                        f"{incomplete} of {total} references lack a year or identifier",
                        "check the bibliography formatting / completeness")
    return _ok("citation_completeness", f"{total - incomplete}/{total} references have a year or id")


def check_compliance(venue, *, fulltext, sections=None, abstract=None,
                     references=None, page_count=None) -> dict:
    checks = [
        _check_page_limit(venue, page_count),
        _check_abstract_words(venue, abstract),
    ]
    checks += _check_required_sections(venue, sections, fulltext)
    checks += _check_anonymization(venue, fulltext)
    checks.append(_check_citation_completeness(references))
    counts = {"desk_reject": 0, "warning": 0}
    for c in checks:
        if c["status"] == "finding":
            counts[c["severity"]] = counts.get(c["severity"], 0) + 1
    return {"venue": venue.slug, "checks": checks, "counts": counts, "disclaimer": DISCLAIMER}
