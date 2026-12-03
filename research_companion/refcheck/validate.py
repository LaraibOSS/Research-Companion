"""Validate a paper's bibliography entries against authoritative records.

The authoritative lookup is injected (a callable mapping a Reference to a record
dict or None), so this module is pure and fully testable without network access.
Retriever implementations that hit arXiv/CrossRef/OpenAlex/S2 live elsewhere;
PubMed, Europe PMC, and DBLP are opt-in domain connectors.
"""
from __future__ import annotations

import datetime
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal

from research_companion.refcheck import matching

Status = Literal["verified", "suspect", "unverified"]

# Thresholds for the deterministic reference-matching pre-filters.
TITLE_MATCH_THRESHOLD = 0.9
AUTHOR_OVERLAP_THRESHOLD = 0.6


@dataclass
class Reference:
    """A bibliography entry as the citing paper claims it."""

    title: str = ""
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    doi: str | None = None
    arxiv_id: str | None = None
    pmid: str | None = None
    pmcid: str | None = None
    url: str | None = None
    raw: str = ""


@dataclass
class RefVerdict:
    status: Status
    reasons: list[str] = field(default_factory=list)
    matched: dict | None = None
    #: Editorial notices on the MATCHED work: "retraction",
    #: "partial_retraction", "expression_of_concern". Separate from `status`
    #: on purpose: a retracted paper exists and may be cited correctly, so it
    #: is neither "suspect" nor "unverified". It is a different fact.
    notices: list[str] = field(default_factory=list)
    #: True only when the catalogue that matched this reference records
    #: retractions. False means nothing was established either way (arXiv,
    #: a domain connector, or no match), never "not retracted".
    retraction_checked: bool = False


@dataclass
class BibReport:
    """Result of validating a whole bibliography."""

    entries: list[tuple[Reference, RefVerdict]] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        tally = {"verified": 0, "suspect": 0, "unverified": 0}
        for _, verdict in self.entries:
            tally[verdict.status] += 1
        return tally

    def retraction_counts(self) -> dict[str, int]:
        """How many references carry a notice, and over what denominator.

        ``checked`` is the honest denominator: references whose matched
        catalogue records retractions at all. ``flagged`` of ``checked`` is the
        claim; the remainder of the bibliography was not checked for this.
        """
        checked = sum(1 for _, v in self.entries if v.retraction_checked)
        retracted = sum(1 for _, v in self.entries if "retraction" in v.notices)
        flagged = sum(1 for _, v in self.entries if v.notices)
        return {"checked": checked, "flagged": flagged, "retracted": retracted,
                "not_checked": len(self.entries) - checked}


# A lookup resolves a Reference to an authoritative record dict, or None if absent.
Lookup = Callable[[Reference], dict | None]


def _identifiers_conflict(claimed: str | None, authoritative: str | None) -> bool:
    """True only when both identifiers are present and differ (case-insensitive)."""
    if not claimed or not authoritative:
        return False
    return claimed.strip().lower() != authoritative.strip().lower()


def _doi_conflicts(cited_doi: str | None, record: dict) -> bool:
    """Whether the cited DOI disagrees with the matched record.

    An arXiv DOI names the preprint, and the record for the same paper often
    carries the published version's DOI: two DOIs, one work. That is not a
    conflict when the record's own arXiv id confirms the cited one. Without
    that confirmation the plain comparison stands, so an invented arXiv DOI
    on a real paper is still flagged.
    """
    cited_arxiv = matching.arxiv_id_from_doi(cited_doi)
    record_arxiv = str(record.get("arxiv_id") or "").strip().lower()
    if cited_arxiv and record_arxiv:
        return re.sub(r"v\d+$", "", record_arxiv) != cited_arxiv
    return _identifiers_conflict(cited_doi, record.get("doi"))


#: How far ahead of the calendar a cited year may be. Proceedings and journal
#: issues are routinely dated the following year, so one year is allowed.
YEARS_AHEAD_ALLOWED = 1

_YEAR_SHAPED = re.compile(r"\b(19\d{2}|20\d{2})\b")


def _today() -> datetime.date:
    return datetime.date.today()


def _future_year_reason(ref: Reference) -> str | None:
    """A reason when the cited year has not happened yet, else None.

    The year is checked against the calendar and not against the record: a
    preprint and its published version differ by a year or two honestly, so
    disagreeing with the record establishes nothing. A year parsed from a
    plain bibliography line is the first year-shaped number in it, which can
    be a page range; when the line holds another number that could be the
    year, nothing is said.
    """
    latest = _today().year + YEARS_AHEAD_ALLOWED
    if ref.year is None or ref.year <= latest:
        return None
    if any(int(y) <= latest for y in _YEAR_SHAPED.findall(ref.raw or "")):
        return None
    return f"Cited year {ref.year} is in the future"


def _could_not_verify(errors: list[str]) -> str:
    """The reason given when no source produced an answer.

    When OpenAlex refused because the day's allowance is spent, waiting a
    moment will not help, so the reason says what will: a key, or tomorrow.
    The opening sentence is the same in both cases; other code recognises a
    reference that could not be checked by it.
    """
    from research_companion import openalex
    from research_companion.refcheck.retrieval import OPENALEX_ALLOWANCE_SPENT

    opening = ("Could not verify — no bibliographic source could be reached. "
               "This is not evidence the reference is missing")
    if OPENALEX_ALLOWANCE_SPENT not in errors:
        return f"{opening}; try again shortly."
    if openalex.has_key():
        return (f"{opening}. OpenAlex refused the request because today's "
                "allowance for this API key is used up. It resets at midnight UTC.")
    return (f"{opening}. OpenAlex refused the request because today's allowance "
            "for requests without an API key is used up. Add a free OpenAlex key "
            "in Settings to raise it.")


def _title_and_author_reasons(ref: Reference, record: dict) -> list[str]:
    """Why the record's title or authors disagree with the citation; empty
    when they agree."""
    reasons: list[str] = []
    # Compare against the FULL cited line, not just the parsed title: a
    # reference read from a paper's bibliography carries authors and venue
    # around the title (see matching.title_is_cited).
    cited_text = ref.raw or ref.title
    # Imported here: parse imports Reference from this module.
    from research_companion.refcheck.parse import cited_title as _cited_title
    cited_title = _cited_title(ref)
    record_authors = record.get("authors") or []
    title_ok = matching.title_is_cited(cited_text, record.get("title", "")) or \
        matching.short_title_matches_exactly(cited_text, record.get("title", ""),
                                             cited_title, record_authors)
    if not title_ok:
        reasons.append("Title does not match the authoritative record")
    elif (matching.title_matched_by_containment(cited_text, record.get("title", ""),
                                                cited_title)
          and matching.authors_corroborate(cited_text, record.get("authors") or []) is False):
        # The record's title appears inside the cited line, but none of its
        # authors do. A short title is contained in many longer ones, so this
        # is a different work until something else agrees.
        reasons.append("The matched record's title appears in the citation, "
                       "but none of its authors do: it may be a different work")
    if ref.authors and (
        matching.author_overlap(ref.authors, record.get("authors", [])) < AUTHOR_OVERLAP_THRESHOLD
    ):
        reasons.append("Fewer than 60% of cited authors match the record")
    elif (not ref.authors and title_ok and record_authors
          and matching.names_people(cited_text, cited_title)
          and matching.authors_corroborate(cited_text, record_authors) is False
          and not any("none of its authors" in r for r in reasons)):
        # A plain bibliography line yields no parsed authors, so a real title
        # cited with invented authors used to verify. When the line names
        # people ahead of the title, at least one must be the record's.
        reasons.append("None of the matched record's authors appear in the citation")
    return reasons


def record_agrees(ref: Reference, record: dict) -> bool:
    """Whether a catalogue record matches the citation on title and authors.

    The lookup chain uses this to decide whether to stop at a record or ask
    the next catalogue. Identifiers are left out on purpose: a conflicting
    DOI on the right paper is a finding to report, not a reason to look for a
    different record.
    """
    return not _title_and_author_reasons(ref, record)


def _unregistered_doi_reason(ref: Reference, record: dict | None, lookup: Lookup) -> str | None:
    """A reason when the cited DOI is not registered at doi.org, else None.

    Asked only when the matched record cannot settle the DOI itself: there is
    no record, or the record carries no DOI. A record with a DOI has already
    confirmed the cited one or conflicted with it. Only doi.org's definite
    "no such DOI" is used; when it cannot be reached nothing is claimed, and
    the reference is judged as it was before this check existed.

    The lookup offers the check as its ``doi_exists`` attribute. A lookup
    without one (a fixture, a test) skips it, so nothing reaches the network
    unasked.
    """
    check = getattr(lookup, "doi_exists", None)
    if not ref.doi or check is None:
        return None
    if record is not None:
        if record.get("doi"):
            return None
        if matching.arxiv_id_from_doi(ref.doi) and record.get("arxiv_id"):
            return None
    try:
        exists = check(ref.doi)
    except Exception:  # noqa: BLE001 - an extra check must never break a verdict
        return None
    if exists is False:
        return f"Cited DOI {ref.doi} is not registered at doi.org"
    return None


def _venue_reason(ref: Reference, record: dict) -> str | None:
    """A reason when the citation names one conference and the record, for
    the same year, is at another; else None.

    Only conferences in refcheck/conferences.py are compared, so an unfamiliar
    venue name on either side is not judged. The years must agree: the same
    work is honestly published twice in different years (a sister-conference
    track, an extended version), and the record found may be the other
    publication. A line that mentions a workshop is not judged either, since
    a workshop paper is often the early version of the conference paper.
    """
    from research_companion.refcheck import conferences
    from research_companion.refcheck.parse import cited_title as _cited_title

    if not ref.raw or ref.year is None or ref.year != record.get("year"):
        return None
    # The venue is whatever the line says outside the title: a title can
    # itself name a conference.
    title = _cited_title(ref)
    around = ref.raw.replace(title, " ") if title else ref.raw
    if re.search(r"(?i)\bworkshop", around):
        return None
    cited = conferences.conferences_named(around)
    recorded = conferences.record_conferences(record)
    if not cited or not recorded or cited & recorded:
        return None
    return (f"Cited venue {' / '.join(sorted(cited))} differs from the matched record, "
            f"published at {' / '.join(sorted(recorded))} in the same year")


def _same_identifier(cited: str | None, recorded: object) -> bool:
    a, b = (cited or "").strip().lower(), str(recorded or "").strip().lower()
    return bool(a) and a == b


def record_settles_lookup(ref: Reference, record: dict) -> bool:
    """Whether the lookup chain should stop at this record.

    It stops when the record agrees with the citation, and also when the
    record carries an identifier the citation gives. That record is the work
    the citation points at, whatever its title: a citation of one paper under
    another paper's arXiv id must be judged against the paper the id names,
    not against a title match found further down the chain, which would hide
    the wrong identifier.
    """
    cited_arxiv = (ref.arxiv_id or matching.arxiv_id_from_doi(ref.doi) or "").strip().lower()
    record_arxiv = re.sub(r"v\d+$", "", str(record.get("arxiv_id") or "").strip().lower())
    if cited_arxiv and re.sub(r"v\d+$", "", cited_arxiv) == record_arxiv:
        return True
    if _same_identifier(ref.doi, record.get("doi")) or _same_identifier(ref.pmid, record.get("pmid")):
        return True
    return record_agrees(ref, record)


def validate_reference(ref: Reference, lookup: Lookup) -> RefVerdict:
    # Distinguish "the sources answered, and none of them has this" from "we
    # could not reach the sources". Both used to surface as the first message,
    # which states as fact something an outage cannot establish.
    from research_companion.refcheck.retrieval import lookup_with_outcome

    outcome = lookup_with_outcome(ref, lookup=lookup)
    record = outcome.record
    future_year = _future_year_reason(ref)
    unregistered_doi = _unregistered_doi_reason(ref, record, lookup)
    if record is None:
        # The status stays "unverified" even with an impossible year or a
        # DOI that does not exist: "suspect" says a record was found, and
        # none was.
        also = [r for r in (future_year, unregistered_doi) if r]
        if not outcome.any_reachable:
            return RefVerdict(status="unverified",
                              reasons=[_could_not_verify(outcome.errors), *also])
        return RefVerdict(
            status="unverified",
            reasons=["No matching record found in authoritative sources", *also],
        )

    reasons = _title_and_author_reasons(ref, record)
    # Asked only of a record that is the cited paper: another paper's venue
    # says nothing about this citation.
    venue = _venue_reason(ref, record) if not reasons else None
    if venue:
        reasons.append(venue)
    if _doi_conflicts(ref.doi, record):
        reasons.append("Cited DOI conflicts with the authoritative record")
    if _identifiers_conflict(ref.arxiv_id, record.get("arxiv_id")):
        reasons.append("Cited arXiv ID conflicts with the authoritative record")
    if _identifiers_conflict(ref.pmid, record.get("pmid")):
        reasons.append("Cited PMID conflicts with the authoritative record")
    if future_year:
        reasons.append(future_year)
    if unregistered_doi:
        reasons.append(unregistered_doi)

    status: Status = "verified" if not reasons else "suspect"
    return RefVerdict(
        status=status, reasons=reasons, matched=record,
        notices=[str(n) for n in (record.get("notices") or [])],
        retraction_checked=bool(record.get("retraction_checked")),
    )


def validate_bibliography(refs: list[Reference], lookup: Lookup) -> BibReport:
    """Validate every reference, preserving input order, into a BibReport."""
    return BibReport(entries=[(ref, validate_reference(ref, lookup)) for ref in refs])
