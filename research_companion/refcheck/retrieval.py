"""Authoritative-record retrievers for reference validation.

Each retriever resolves a Reference to a record dict
``{title, authors, year, doi, arxiv_id}`` (or None), suitable as the `lookup`
argument to :func:`research_companion.refcheck.validate.validate_reference`.

Network access is confined to small ``_*_search`` functions so tests can
monkeypatch them; the response parsers are pure.
"""
from __future__ import annotations

from collections.abc import Callable
from contextvars import ContextVar

import httpx

from research_companion.refcheck import matching
from research_companion.refcheck.parse import cited_title
from research_companion.refcheck.validate import Reference, record_settles_lookup

USER_AGENT = "research-companion/0.1 (https://github.com/LaraibOSS/Research-Companion)"
CROSSREF_SEARCH_API = "https://api.crossref.org/works"
OPENALEX_SEARCH_API = "https://api.openalex.org/works"

# Below this title-similarity, even the best candidate is not a plausible match.
MATCH_FLOOR = 0.7


def _year_from_date_parts(*candidates: dict) -> int | None:
    """Pull the year out of the first CrossRef-style date object that has one."""
    for date_obj in candidates:
        parts = (date_obj or {}).get("date-parts") or [[]]
        if parts and parts[0]:
            return parts[0][0]
    return None


#: Crossref ``updated-by[].type`` values that mean a reader should not rely on
#: the work as published. Crossref carries the Retraction Watch database, so
#: these arrive on the ordinary work record. A plain correction or erratum is
#: deliberately not listed: it amends a paper, it does not withdraw it.
_NOTICE_TYPES = {
    "retraction": "retraction",
    "withdrawal": "retraction",
    "removal": "retraction",
    "partial_retraction": "partial_retraction",
    "expression_of_concern": "expression_of_concern",
}


def _crossref_notices(item: dict) -> list[str]:
    """Editorial notices recorded against a Crossref work, most serious first."""
    found: set[str] = set()
    for update in item.get("updated-by") or []:
        kind = str((update or {}).get("type", "")).strip().lower().replace("-", "_").replace(" ", "_")
        if kind in _NOTICE_TYPES:
            found.add(_NOTICE_TYPES[kind])
    order = ["retraction", "partial_retraction", "expression_of_concern"]
    return [n for n in order if n in found]


def parse_crossref_item(item: dict) -> dict:
    """Map a CrossRef work item to a record dict. Pure; tolerant of missing keys."""
    title_list = item.get("title") or []
    title = title_list[0].strip() if title_list else ""

    authors = []
    for a in item.get("author", []):
        name = " ".join(p for p in (a.get("given", ""), a.get("family", "")) if p).strip()
        if name:
            authors.append(name)

    year = _year_from_date_parts(
        item.get("issued", {}),
        item.get("published", {}),
        item.get("published-print", {}),
        item.get("published-online", {}),
    )

    return {
        "title": title,
        "authors": authors,
        "year": year,
        "doi": item.get("DOI"),
        "arxiv_id": None,
        # Proceedings or journal name, then the event name when it has one.
        "venues": [str(v) for v in [*(item.get("container-title") or []),
                                    (item.get("event") or {}).get("name")] if v],
        # This catalogue records retractions, so an empty list here is a real
        # "none recorded" and not merely "nobody looked".
        "notices": _crossref_notices(item),
        "retraction_checked": True,
    }


def _bare_doi(doi: str | None) -> str | None:
    """Strip a doi.org URL prefix, leaving the bare ``10.xxxx/...`` form."""
    if not doi:
        return None
    return doi.strip().replace("https://doi.org/", "").replace("http://doi.org/", "")


def parse_openalex_item(item: dict) -> dict:
    """Map an OpenAlex work to a record dict. Pure; tolerant of missing keys."""
    title = (item.get("title") or item.get("display_name") or "").strip()
    authors = [
        name
        for a in item.get("authorships", [])
        if (name := (a.get("author") or {}).get("display_name", "").strip())
    ]
    return {
        "title": title,
        "authors": authors,
        "year": item.get("publication_year"),
        "doi": _bare_doi(item.get("doi")),
        "arxiv_id": None,
        "venues": [str(name)] if (name := ((item.get("primary_location") or {})
                                           .get("source") or {}).get("display_name")) else [],
        # OpenAlex exposes one flag, retraction only (no expressions of
        # concern). Absent on a partial record means it could not be told.
        "notices": ["retraction"] if item.get("is_retracted") is True else [],
        "retraction_checked": isinstance(item.get("is_retracted"), bool),
    }


def _best_match(
    ref: Reference,
    items: list[dict],
    parser: Callable[[dict], dict],
    *,
    floor: float = MATCH_FLOOR,
) -> dict | None:
    """Parse candidates and return the record whose title best matches `ref`.

    Returns None if there are no candidates or the best title similarity is
    below `floor` (no plausible match).
    """
    # Compare against the WHOLE cited line, not ref.title: a line read from a
    # bibliography carries authors and venue around the title, and scoring that
    # against a clean catalogue title rejects correct matches.
    cited = ref.raw or ref.title
    best_record: dict | None = None
    best_score = -1.0
    for item in items:
        record = parser(item)
        score = matching.title_similarity(ref.title, record["title"])
        if not matching.title_is_cited(cited, record["title"]) and \
                matching.short_title_matches_exactly(
                    cited, record["title"], cited_title(ref), record.get("authors") or []):
            score = max(score, floor)
        elif matching.title_is_cited(cited, record["title"]):
            # A short catalogue title contained in a longer cited title passes
            # the title test on its own. Without an author in common it is a
            # different work, and accepting it would report a reference that
            # may not exist as found.
            contained_only = matching.title_matched_by_containment(
                cited, record["title"], cited_title(ref))
            if not (contained_only and matching.authors_corroborate(
                    cited, record.get("authors") or []) is False):
                score = max(score, floor)
        if score > best_score:
            best_score, best_record = score, record
    if best_record is None or best_score < floor:
        return None
    return best_record


# ---------------------------------------------------------------------------
# Transport-failure recording
#
# Every retriever below swallows network errors and returns None/[] so a lookup
# never explodes. That is the right behaviour, but it erases a distinction that
# matters: a resolver that ANSWERED "no record" is evidence, while one that was
# never reached is the absence of evidence. Callers that need to tell them apart
# activate this recorder; everything else is unaffected.
# ---------------------------------------------------------------------------

#: Recorded in place of the usual failure line when OpenAlex answers 429.
#: OpenAlex uses 429 for a spent daily allowance (and for bursts, which this
#: code does not produce: its requests are sequential). A caller that sees
#: this line can tell the user what to do about it instead of "try again
#: shortly".
OPENALEX_ALLOWANCE_SPENT = "openalex: refused, the daily allowance is used up (429)"

_transport_failures: ContextVar[list[str] | None] = ContextVar(
    "refcheck_transport_failures", default=None,
)


def _record_transport_failure(resolver: str, exc: BaseException) -> None:
    """Note that `resolver` could not be reached, when a caller is listening."""
    sink = _transport_failures.get()
    if sink is not None:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        if resolver == "openalex" and status == 429:
            sink.append(OPENALEX_ALLOWANCE_SPENT)
        else:
            sink.append(f"{resolver}: {type(exc).__name__}: {exc}")


def transport_failures_recorded() -> int | None:
    """How many transport failures the active lookup has recorded so far.

    None outside :func:`lookup_with_outcome`, where nothing is listening and
    a failure cannot be told apart from an empty answer. A caller that caches
    catalogue responses compares this before and after a call, so it never
    stores an outage as if the catalogue had answered "nothing found".
    """
    sink = _transport_failures.get()
    return None if sink is None else len(sink)


def _crossref_search(query: str, *, rows: int = 5, timeout: float = 30.0) -> list[dict]:
    """Query the CrossRef bibliographic search endpoint. Returns [] on failure."""
    params = {"query.bibliographic": query, "rows": rows}
    headers = {"User-Agent": USER_AGENT}
    try:
        with httpx.Client(timeout=timeout, headers=headers) as client:
            resp = client.get(CROSSREF_SEARCH_API, params=params)
            resp.raise_for_status()
        return resp.json().get("message", {}).get("items", [])
    except (httpx.HTTPStatusError, httpx.TimeoutException, httpx.HTTPError) as exc:
        _record_transport_failure("crossref", exc)
        return []


def crossref_lookup(
    ref: Reference,
    *,
    search: Callable[..., list[dict]] = _crossref_search,
) -> dict | None:
    """Resolve a Reference to an authoritative CrossRef record, or None."""
    # Search with the title alone; the full line finds nothing (see
    # parse.cited_title).
    items = search(cited_title(ref))
    return _best_match(ref, items, parse_crossref_item)


def _openalex_search(query: str, *, rows: int = 5, timeout: float = 30.0) -> list[dict]:
    """Query the OpenAlex search endpoint. Returns [] on failure."""
    from research_companion.openalex import auth_headers

    params = {"search": query, "per-page": rows}
    headers = {"User-Agent": USER_AGENT, **auth_headers()}
    try:
        with httpx.Client(timeout=timeout, headers=headers) as client:
            resp = client.get(OPENALEX_SEARCH_API, params=params)
            resp.raise_for_status()
        return resp.json().get("results", [])
    except (httpx.HTTPStatusError, httpx.TimeoutException, httpx.HTTPError) as exc:
        _record_transport_failure("openalex", exc)
        return []


def openalex_lookup(
    ref: Reference,
    *,
    search: Callable[..., list[dict]] = _openalex_search,
) -> dict | None:
    """Resolve a Reference to an authoritative OpenAlex record, or None."""
    # Search with the title alone; the full line finds nothing (see
    # parse.cited_title).
    items = search(cited_title(ref))
    return _best_match(ref, items, parse_openalex_item)


DOI_HANDLE_API = "https://doi.org/api/handles/{doi}"


def doi_exists(doi: str, *, timeout: float = 20.0) -> bool | None:
    """Whether a DOI is registered, as doi.org reports it.

    True or False only on doi.org's own answer (its ``responseCode`` 1 for a
    registered handle, 100 for "handle not found"). None for anything else: an
    outage, a refusal, or a page that is not its answer. None is never read
    as "does not exist".
    """
    url = DOI_HANDLE_API.format(doi=_bare_doi(doi) or "")
    try:
        with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(url, params={"type": "URL"})
        code = resp.json().get("responseCode")
    except (httpx.HTTPError, ValueError, AttributeError):
        return None
    if resp.status_code == 200 and code == 1:
        return True
    if resp.status_code == 404 and code == 100:
        return False
    return None


S2_MATCH_API = "https://api.semanticscholar.org/graph/v1/paper/search/match"
S2_MATCH_FIELDS = "title,authors,year,externalIds"
#: Requests without a key share one pool and are refused in bursts; a second
#: or third try a few seconds later usually gets through.
S2_ATTEMPTS = 3


def parse_s2_item(item: dict) -> dict:
    """Map a Semantic Scholar paper to a record dict. Pure; tolerant of
    missing keys."""
    ids = item.get("externalIds") or {}
    doi = _bare_doi(ids.get("DOI"))
    return {
        "title": (item.get("title") or "").strip(),
        "authors": [a.get("name", "").strip() for a in item.get("authors") or []
                    if (a.get("name") or "").strip()],
        "year": item.get("year"),
        "doi": doi.lower() if doi else None,
        "arxiv_id": ids.get("ArXiv") or None,
        # "conf/icml/..." names the venue; "journals/corr/..." is a preprint.
        "dblp_key": ids.get("DBLP") or None,
        "source": "semanticscholar",
        # Semantic Scholar says nothing here about retractions.
        "notices": [],
        "retraction_checked": False,
    }


def _s2_match(query: str, *, timeout: float = 30.0) -> list[dict]:
    """Ask Semantic Scholar for the one paper whose title best matches.

    Returns [] when it has no match (it answers 404 for that) and on failure;
    a failure is recorded, an empty answer is not.
    """
    import time

    from research_companion.discover import _s2_headers

    params = {"query": query, "fields": S2_MATCH_FIELDS}
    try:
        with httpx.Client(timeout=timeout, headers=_s2_headers()) as client:
            for attempt in range(S2_ATTEMPTS):
                resp = client.get(S2_MATCH_API, params=params)
                if resp.status_code == 404:
                    return []
                if resp.status_code in (429, 503) and attempt < S2_ATTEMPTS - 1:
                    time.sleep(3.0 * (attempt + 1))
                    continue
                resp.raise_for_status()
                return resp.json().get("data") or []
    except (httpx.HTTPError, ValueError) as exc:
        _record_transport_failure("semanticscholar", exc)
    return []


def semanticscholar_lookup(
    ref: Reference,
    *,
    search: Callable[..., list[dict]] = _s2_match,
) -> dict | None:
    """Resolve a Reference to a Semantic Scholar record, or None."""
    return _best_match(ref, search(cited_title(ref)), parse_s2_item)


ARXIV_API = "https://export.arxiv.org/api/query"


def _arxiv_fetch(arxiv_id: str, *, timeout: float = 30.0) -> dict | None:
    """Fetch title/authors/year for an arXiv id. Returns None on any failure."""
    import feedparser

    try:
        with httpx.Client(timeout=timeout, headers={"User-Agent": USER_AGENT}) as client:
            resp = client.get(ARXIV_API, params={"id_list": arxiv_id, "max_results": 1})
            resp.raise_for_status()
    except httpx.HTTPError as exc:
        _record_transport_failure("arxiv", exc)
        return None
    feed = feedparser.parse(resp.text)
    if not feed.entries:
        return None
    e = feed.entries[0]
    title = (e.get("title", "") or "").strip().replace("\n", " ")
    if not title:
        return None
    year = None
    published = e.get("published", "")
    if len(published) >= 4 and published[:4].isdigit():
        year = int(published[:4])
    return {"title": title,
            "authors": [a.get("name", "") for a in getattr(e, "authors", [])],
            "year": year}


def arxiv_lookup(
    ref: Reference,
    *,
    fetch: Callable[[str], dict | None] | None = None,
) -> dict | None:
    """Resolve a Reference by its arXiv id (identifier-based, no title search)."""
    # A reference cited by its arXiv DOI names an arXiv paper just as surely
    # as one cited by arXiv id, and no other catalogue here knows that DOI.
    arxiv_id = ref.arxiv_id or matching.arxiv_id_from_doi(ref.doi)
    if not arxiv_id:
        return None
    record = (fetch or _arxiv_fetch)(arxiv_id)
    if not record:
        return None
    return {"title": record.get("title", ""),
            "authors": record.get("authors", []),
            "year": record.get("year"),
            "doi": record.get("doi"),
            "arxiv_id": arxiv_id}


def chained_lookup(
    *retrievers: Callable[[Reference], dict | None],
    agrees: Callable[[Reference, dict], bool] | None = None,
) -> Callable[[Reference], dict | None]:
    """Combine retrievers into one lookup.

    Without `agrees`, the first record any retriever offers is returned.

    With it, a record that does not agree with the citation is kept aside
    and the next retriever is asked; the first record that agrees is
    returned. A catalogue asked for a paper it does not hold answers with
    its closest title, which is another paper, and stopping there reports a
    correct citation as wrong. When no record agrees, the first one offered
    is returned, so a citation that is wrong is still shown against the
    record it came closest to.
    """
    def _lookup(ref: Reference) -> dict | None:
        first: dict | None = None
        for retriever in retrievers:
            record = retriever(ref)
            if record is None:
                continue
            if agrees is None or agrees(ref, record):
                return record
            if first is None:
                first = record
        return first
    return _lookup


def _settings_connectors() -> list[str]:
    """Enabled connector names from global settings; [] on any error (safe default)."""
    try:
        from research_companion.settings import get_settings
        val = get_settings().get("connectors", [])
        return list(val) if isinstance(val, list) else []
    except Exception:
        return []


def default_lookup(*, connectors=None) -> Callable[[Reference], dict | None]:
    """The standard lookup: arXiv → CrossRef → OpenAlex → Semantic Scholar,
    then any enabled domain connectors. A catalogue is asked only when none
    before it returned a record that agrees with the citation, so Semantic
    Scholar, which refuses bursts from requests without a key, is asked for
    the references the others could not settle. `connectors=None` reads the enabled list from settings;
    pass an explicit list (incl. []) to override (tests / CLI flag)."""
    names = _settings_connectors() if connectors is None else list(connectors)
    retrievers: list[Callable[[Reference], dict | None]] = [
        arxiv_lookup, crossref_lookup, openalex_lookup, semanticscholar_lookup,
    ]
    if names:
        from research_companion.connectors import enabled_connectors
        retrievers.extend(conn.resolve for conn in enabled_connectors(names))
    lookup = chained_lookup(*retrievers, agrees=record_settles_lookup)
    # Offered to the validator, which asks only when a matched record cannot
    # settle a cited DOI (validate._unregistered_doi_reason).
    lookup.doi_exists = doi_exists
    return lookup


# ---------------------------------------------------------------------------
# Reachability-aware lookup
# ---------------------------------------------------------------------------

class LookupOutcome:
    """A lookup result that also says whether anything actually answered.

    ``any_reachable`` is False only when every resolver failed to complete —
    the case that must never be reported to a user as "no matching record
    found", because nothing was found *out*.
    """

    __slots__ = ("record", "any_reachable", "errors")

    def __init__(self, record: dict | None, any_reachable: bool,
                 errors: list[str] | None = None) -> None:
        self.record = record
        self.any_reachable = any_reachable
        self.errors = errors or []


def lookup_with_outcome(ref: Reference, *, lookup=None, connectors=None) -> LookupOutcome:
    """Run a lookup while recording whether any resolver was reachable.

    Existing callers of :func:`default_lookup` are untouched; this is the entry
    point for code that must distinguish "not found" from "could not check".
    """
    fn = lookup or default_lookup(connectors=connectors)
    sink: list[str] = []
    token = _transport_failures.set(sink)
    try:
        record = fn(ref)
    except Exception as exc:  # noqa: BLE001 — a lookup must never explode a caller
        _record_transport_failure("lookup", exc)
        record = None
    finally:
        _transport_failures.reset(token)

    if record is not None:
        return LookupOutcome(record, True, sink)
    # No record. Only call it authoritative if at least one resolver answered.
    return LookupOutcome(None, not sink, sink)
