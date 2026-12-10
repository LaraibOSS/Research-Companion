"""Citation coverage — the draft's bibliography as ground truth for the library.

Parses the draft's References section (offline), matches every cited paper
against the library, and records which missing ones are downloadable. The
result drives the Citations panel, the "Add missing cited papers" action, and
the holistic-analysis disclaimer banner.

Pipeline (all offline unless noted):
    find_references_block -> split_bibliography -> parse_reference_string
    -> match_reference_to_library -> compute_coverage (persisted)
    -> resolve_missing (NETWORK, explicit job only)

Statuses:
    in_library  — matched a library paper (id first, then title containment)
    available   — not in library, but has a downloadable id (parsed or resolved)
    unchecked   — title-only; network resolution has not run
    unresolved  — resolution ran and found no confident match
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path

from research_companion.refcheck.matching import _last_name, normalize_title, title_similarity
from research_companion.refcheck.parse import parse_reference_string
from research_companion.refcheck.retrieval import (
    _crossref_search,
    _openalex_search,
    parse_crossref_item,
    parse_openalex_item,
)
from research_companion.refcheck.validate import Reference
from research_companion.store import (
    PaperMetadata,
    make_arxiv_id,
    make_doi_id,
    make_pmcid_id,
    make_pmid_id,
    workspace_path,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

_REFS_HEADING_RE = re.compile(
    r"^\s*(?:\d+\.?\s+)?(references|bibliography)\s*(?:\d{1,4})?\s*$", re.IGNORECASE)
_SECTION_TITLE_RE = re.compile(r"references|bibliograph", re.IGNORECASE)
_AFTER_REFS_HEADING_RE = re.compile(
    r"^\s*(?:\d+\.?\s+)?(appendix|appendices|acknowledg\w*|supplementary)\b",
    re.IGNORECASE)

_MIN_ENTRIES = 3
_MIN_ENTRY_LEN = 20
_MAX_ENTRY_LEN = 1000
_MAX_ENTRIES = 300
_MIN_CONTAINMENT_TITLE = 15   # normalized chars; shorter titles risk false hits
_TITLE_SIM_THRESHOLD = 0.9
_RESOLVE_SIM_THRESHOLD = 0.75

_now = lambda: datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")  # noqa: E731


# ---------------------------------------------------------------------------
# 1. Locate the References block
# ---------------------------------------------------------------------------

def find_references_block(text: str, sections_payload: dict | None = None) -> str | None:
    """Slice the References/Bibliography block out of the draft text.

    Prefers the sections payload (char offsets into the same text); falls back
    to scanning for a bare heading line. Returns None when no block is found.
    """
    if sections_payload and isinstance(sections_payload.get("sections"), list):
        candidates = [
            s for s in sections_payload["sections"]
            if isinstance(s, dict) and _SECTION_TITLE_RE.search(str(s.get("title", "")))
        ]
        if candidates:
            sec = candidates[-1]  # LAST refs-like section
            try:
                block = text[int(sec["char_start"]):int(sec["char_end"])]
            except (KeyError, ValueError, TypeError):
                block = ""
            if block.strip():
                # Drop the heading line itself if present
                lines = block.splitlines()
                if lines and _REFS_HEADING_RE.match(lines[0]):
                    lines = lines[1:]
                return "\n".join(_before_first_float(lines)).strip() or None

    # Raw-text fallback: LAST short line that is exactly a refs heading
    lines = text.splitlines()
    heading_idx = None
    for i, line in enumerate(lines):
        if len(line) < 40 and _REFS_HEADING_RE.match(line):
            heading_idx = i
    if heading_idx is None:
        return None
    end_idx = len(lines)
    for j in range(heading_idx + 1, len(lines)):
        if len(lines[j]) < 40 and _AFTER_REFS_HEADING_RE.match(lines[j]):
            end_idx = j
            break
    block = "\n".join(_before_first_float(lines[heading_idx + 1:end_idx])).strip()
    return block or None


def _before_first_float(lines: list[str]) -> list[str]:
    """The lines up to the first table or figure caption.

    A reference list holds no tables. When the appendix that follows it has no
    heading, its first caption ("Table 5: ...") was counted as a reference.
    """
    from research_companion.refcheck.parse import _FLOAT_START_RE

    for i, line in enumerate(lines):
        if _FLOAT_START_RE.match(line):
            return lines[:i]
    return lines


# ---------------------------------------------------------------------------
# 2. Split the block into entries
# ---------------------------------------------------------------------------

def _roughly_ascending(nums: list[int]) -> bool:
    """True when the marker numbers look like entry numbers, not page noise."""
    if not nums:
        return False
    if nums[0] > 5:  # bibliographies start at 1 (tolerate a couple of misses)
        return False
    increasing = sum(1 for a, b in zip(nums, nums[1:], strict=False) if b > a)
    return len(nums) == 1 or increasing >= (len(nums) - 1) * 0.7


def _finish(parts: list[str]) -> list[str]:
    out = []
    for p in parts:
        entry = " ".join(line.strip() for line in p.splitlines() if line.strip())
        if _MIN_ENTRY_LEN <= len(entry) <= _MAX_ENTRY_LEN:
            out.append(entry)
    return out[:_MAX_ENTRIES]


# Line-numbered / double-spaced author-year references (e.g. ACL/arXiv
# preprints) defeat the generic strategies below: margin line-numbers pollute
# every line and the blank-line strategy over-splits. This gated strategy
# handles that ONE signature and returns None otherwise (so normal
# bibliographies are untouched — no regression).
_TRAIL_NUM_RE = re.compile(r"\s+(\d{1,4})\s*$")
_LEAD_NUM_RE = re.compile(r"^\s*(\d{1,4})\s+")
_PURE_NUM_RE = re.compile(r"^\s*(\d{1,4})\s*$")
_ARXIV_ID_RE = re.compile(r"[Aa]r[Xx]iv:\s*\d{4}\.\d{4,5}")
_TAIL_SECTION_RE = re.compile(
    r"\b(?:ethics statement|acknowledge?ments?|appendix|appendices|"
    r"limitations|impact statement|supplementary)\b", re.IGNORECASE)


def _is_year(n: int) -> bool:
    return 1900 <= n <= 2099


def _margin_match(regex, line):
    """Return a regex match for a margin line-number, but NOT when the number is
    a 19xx/20xx publication year (so real years are never treated as noise)."""
    m = regex.search(line) if regex is _TRAIL_NUM_RE else regex.match(line)
    return m if (m and not _is_year(int(m.group(1)))) else None


def _looks_line_numbered(block: str) -> bool:
    """True when a large fraction of lines carry margin line-numbers — the
    signature of a line-numbered preprint whose references need special handling.
    Publication years at a line end do NOT count, so normal bibliographies whose
    entries end in a year are not misclassified."""
    lines = [ln for ln in block.splitlines() if ln.strip()]
    if len(lines) < 6:
        return False
    if re.search(r"(?m)^\s*\[\d{1,3}\]\s", block):  # bracket-numbered — not this
        return False
    marg = sum(
        1 for ln in lines
        if _margin_match(_TRAIL_NUM_RE, ln) or _margin_match(_LEAD_NUM_RE, ln)
        or (_PURE_NUM_RE.match(ln) and not _is_year(int(_PURE_NUM_RE.match(ln).group(1))))
    )
    return marg >= 0.3 * len(lines)


def _split_line_numbered_author_year(block: str) -> list[str] | None:
    """Split a line-numbered, double-spaced author-year reference block.

    Returns None unless the block matches the line-numbered signature, so the
    generic strategies handle everything else. Strips margin line-numbers (never
    touching 19xx/20xx years), de-hyphenates wrapped words, drops trailing
    non-reference matter, then splits entries at their arXiv-id terminators (the
    reliable boundary in these arXiv-heavy bibliographies)."""
    if not _looks_line_numbered(block):
        return None
    cleaned = []
    for ln in block.splitlines():
        pm = _PURE_NUM_RE.match(ln)
        if pm and not _is_year(int(pm.group(1))):
            continue  # a bare margin-number line
        lead = _margin_match(_LEAD_NUM_RE, ln)
        if lead:
            ln = ln[lead.end():]
        trail = _margin_match(_TRAIL_NUM_RE, ln)
        if trail:
            ln = ln[:trail.start()]
        if ln.strip():
            cleaned.append(ln.strip())
    joined = " ".join(cleaned)
    joined = re.sub(r"(\w)-\s+(\w)", r"\1\2", joined)  # rejoin hyphenated line wraps
    tail = _TAIL_SECTION_RE.search(joined)
    if tail and tail.start() > 200:
        joined = joined[:tail.start()].strip()
    parts, last = [], 0
    for m in _ARXIV_ID_RE.finditer(joined):
        end = m.end() + (1 if joined[m.end():m.end() + 1] == "." else 0)
        parts.append(joined[last:end].strip())
        last = end
    if last < len(joined):
        parts.append(joined[last:].strip())
    entries = [p for p in parts if _MIN_ENTRY_LEN <= len(p) <= _MAX_ENTRY_LEN]
    return entries[:_MAX_ENTRIES] if len(entries) >= _MIN_ENTRIES else None


def split_bibliography(block: str) -> list[str]:
    """Split a References block into individual entries.

    Strategies in order (each must yield >= 3 plausible entries):
    line-numbered author-year (gated) -> bracket-numbered [n] -> dot-numbered n.
    -> blank-line blocks -> year-anchored accumulation. Returns [] when nothing
    works.
    """
    if not block or not block.strip():
        return []

    # Gated: line-numbered / double-spaced author-year preprints. Returns None
    # (defers to the generic strategies) for every other bibliography shape.
    special = _split_line_numbered_author_year(block)
    if special is not None:
        return special

    # A: bracket-numbered
    marks = list(re.finditer(r"(?m)^\s*\[(\d{1,3})\]", block))
    if len(marks) >= _MIN_ENTRIES and _roughly_ascending([int(m.group(1)) for m in marks]):
        parts = [block[m.start():marks[i + 1].start() if i + 1 < len(marks) else len(block)]
                 for i, m in enumerate(marks)]
        entries = _finish(parts)
        if len(entries) >= _MIN_ENTRIES:
            return entries

    # B: dot-numbered
    marks = list(re.finditer(r"(?m)^\s*(\d{1,3})\.\s+\S", block))
    if len(marks) >= _MIN_ENTRIES and _roughly_ascending([int(m.group(1)) for m in marks]):
        parts = [block[m.start():marks[i + 1].start() if i + 1 < len(marks) else len(block)]
                 for i, m in enumerate(marks)]
        entries = _finish(parts)
        if len(entries) >= _MIN_ENTRIES:
            return entries

    # C: blank-line blocks
    parts = re.split(r"\n\s*\n", block)
    if len(parts) >= _MIN_ENTRIES:
        entries = _finish(parts)
        if len(entries) >= _MIN_ENTRIES:
            return entries

    # D: year-anchored accumulation — break after a line that ends an entry
    # containing a 19xx/20xx year and terminating punctuation.
    parts, current = [], []
    for line in block.splitlines():
        if not line.strip():
            continue
        current.append(line)
        joined = " ".join(current)
        if re.search(r"\b(19|20)\d{2}\b", joined) and line.rstrip().endswith("."):
            parts.append(joined)
            current = []
    if current:
        parts.append(" ".join(current))
    entries = _finish(parts)
    return entries if len(entries) >= _MIN_ENTRIES else []


# ---------------------------------------------------------------------------
# 3. Bibliography entries for a draft (with related-work fallback)
# ---------------------------------------------------------------------------

def extract_bibliography_entries(draft_id: str) -> tuple[list[str], str]:
    """Return (entries, source) for the draft: bibliography | related_work | none."""
    from research_companion.store import load_extraction, load_sections, load_text

    text = load_text(draft_id)
    if text:
        block = find_references_block(text, load_sections(draft_id))
        if block:
            entries = split_bibliography(block)
            if len(entries) >= _MIN_ENTRIES:
                return entries, "bibliography"

    # Fallback: the LLM extraction's related_work strings
    try:
        from research_companion.prompts import extraction_prompt_sha256
        ext = load_extraction(draft_id, prompt_sha=extraction_prompt_sha256())
    except Exception:  # noqa: BLE001
        ext = None
    if ext:
        rw = [str(x).strip() for x in ext.get("related_work", []) if str(x).strip()]
        if rw:
            return rw[:_MAX_ENTRIES], "related_work"

    return [], "none"


# ---------------------------------------------------------------------------
# 4. Library matching
# ---------------------------------------------------------------------------

_ENUM_PREFIX_RE = re.compile(r"^\s*(?:\[\d{1,3}\]|\(\d{1,3}\)|\d{1,3}\.)\s*")
_YEAR_RE = re.compile(r"\b(?:19|20)\d{2}\b")
_ETAL_RE = re.compile(r"\bet\s+al\b", re.IGNORECASE)


def _ref_first_surname(ref: Reference) -> str | None:
    """First-author surname from a reference's raw label, normalized.

    These refs are author+year labels ("Neumann et al. 2019") with no real
    title/id. Strip leading enumeration, then take the head before "et al",
    the first comma, or the year, and normalize its first token via
    `_last_name`. Hyphenated names ("Segura-Bedmar") stay whole; org names
    yield a non-person token that simply won't equal any library surname.
    """
    raw = _ENUM_PREFIX_RE.sub("", ref.raw or "").strip()
    if not raw:
        return None
    cut = len(raw)
    for m in (_YEAR_RE.search(raw), _ETAL_RE.search(raw)):
        if m:
            cut = min(cut, m.start())
    comma = raw.find(",")
    if comma != -1:
        cut = min(cut, comma)
    head = raw[:cut].split()
    if not head:
        return None
    return _last_name(head[0]) or None


def match_reference_to_library(
    ref: Reference, papers: list[PaperMetadata],
) -> tuple[str, str] | None:
    """Match a parsed reference against library papers.

    Order matters: parsed ids are authoritative; then CONTAINMENT of the clean
    library title in the raw entry (parse leaves authors/venue in ref.title, so
    naive similarity against clean titles rarely fires); similarity last.
    """
    if ref.arxiv_id:
        want = make_arxiv_id(ref.arxiv_id).lower()
        for p in papers:
            if p.paper_id.lower() == want:
                return p.paper_id, "arxiv_id"
    if ref.doi:
        want = f"doi:{ref.doi}".lower()
        for p in papers:
            if p.paper_id.lower() == want:
                return p.paper_id, "doi"
    if ref.pmid:
        want = make_pmid_id(ref.pmid).lower()
        for p in papers:
            if p.paper_id.lower() == want:
                return p.paper_id, "pmid"
    if ref.pmcid:
        want = make_pmcid_id(ref.pmcid).lower()
        for p in papers:
            if p.paper_id.lower() == want:
                return p.paper_id, "pmcid"

    norm_raw = normalize_title(ref.raw)
    for p in papers:
        norm_lib = normalize_title(p.title)
        if len(norm_lib) >= _MIN_CONTAINMENT_TITLE and norm_lib in norm_raw:
            return p.paper_id, "title_containment"

    for p in papers:
        if title_similarity(ref.title, p.title) >= _TITLE_SIM_THRESHOLD:
            return p.paper_id, "title_similarity"

    # Author+year: conservative last resort for bare "Surname et al. YEAR"
    # labels. Requires BOTH exact year equality AND normalized first-author
    # surname equality; never loosen.
    if ref.year is not None:
        ref_sn = _ref_first_surname(ref)
        if ref_sn:
            for p in papers:
                if p.year == ref.year and p.authors:
                    lib_sn = _last_name(p.authors[0])
                    if lib_sn and lib_sn == ref_sn:
                        return p.paper_id, "author_year"

    return None


def find_library_duplicate(
    ref: Reference, papers: list[PaperMetadata], *, resolved: dict | None = None,
) -> str | None:
    """Return a library paper_id that already holds this reference's work, else None.

    Conservative dedup for the auto-download loop ("don't add it again"): reuse
    `match_reference_to_library` on the parsed reference (id / title / author+year),
    then, when a network resolution has enriched the coverage record with an
    arxiv_id/doi or a clean title/year, check those too. `resolved` is the coverage
    record dict — enriched values are read from its top level and its `resolved`
    sub-dict (`resolve_missing` leaves the top-level parse fields stale). Thresholds
    never loosen beyond what the matcher already encodes.
    """
    m = match_reference_to_library(ref, papers)
    if m:
        return m[0]

    if not resolved:
        return None
    sub = resolved.get("resolved") if isinstance(resolved.get("resolved"), dict) else {}
    sub = sub or {}
    arxiv_id = resolved.get("arxiv_id") or sub.get("arxiv_id")
    doi = resolved.get("doi") or sub.get("doi")
    title = resolved.get("title") or sub.get("title")
    year = resolved.get("year") or sub.get("year")

    if arxiv_id:
        want = make_arxiv_id(arxiv_id).lower()
        for p in papers:
            if p.paper_id.lower() == want:
                return p.paper_id
    if doi:
        want = make_doi_id(doi).lower()
        for p in papers:
            if p.paper_id.lower() == want:
                return p.paper_id
    if title or year:
        synth = Reference(
            title=title or ref.title, authors=[], year=year,
            doi=doi, arxiv_id=arxiv_id, url=None, raw=title or ref.raw)
        m2 = match_reference_to_library(synth, papers)
        if m2:
            return m2[0]
    return None


# ---------------------------------------------------------------------------
# 5. Persistence
# ---------------------------------------------------------------------------

def coverage_path() -> Path | None:
    """Return papergraph_dir()/citations_coverage.json, or None when none is active."""
    return workspace_path("citations_coverage.json")


def load_coverage() -> dict | None:
    """Load the saved coverage report. Returns None if missing, corrupt, or
    no active workspace."""
    p = coverage_path()
    if p is None or not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (json.JSONDecodeError, OSError):
        return None


def save_coverage(payload: dict) -> Path:
    p = coverage_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, p)
    return p


def empty_coverage(draft_paper_id: str | None) -> dict:
    return {
        "version": 1,
        "draft_paper_id": draft_paper_id,
        "draft_text_sha256": None,
        "source": "none",
        "computed_at": _now(),
        "resolved_at": None,
        "references": [],
        "counts": {"total": 0, "in_library": 0, "available": 0,
                   "unchecked": 0, "unresolved": 0, "usable": 0},
    }


def _paper_ingest_failed(paper_id: str | None, failures: dict) -> bool:
    """True when the matched library paper's ingest failed — reuses the exact
    signal `lab_api._build_paper_summary` uses to derive a paper's
    `status: "failed"` in the library list: a `failed.json` entry keyed by the
    paper_id, or recorded under a different key with this paper_id inside its
    body (e.g. an earlier folder-path attempt)."""
    if not paper_id:
        return False
    for key, info in failures.items():
        if key == paper_id or (isinstance(info, dict) and info.get("paper_id") == paper_id):
            return True
    return False


def _recount(payload: dict) -> None:
    from research_companion.store import list_failures

    # Recomputed fresh every time: a failed paper can be retried/fixed later,
    # and a manual link can point straight at a paper that is currently failed.
    failures = list_failures()
    counts = {"total": 0, "in_library": 0, "available": 0,
              "unchecked": 0, "unresolved": 0, "usable": 0}
    for r in payload["references"]:
        counts["total"] += 1
        counts[r["status"]] = counts.get(r["status"], 0) + 1
        if r["status"] == "in_library":
            r["ingest_failed"] = _paper_ingest_failed(r.get("matched_paper_id"), failures)
            if not r["ingest_failed"]:
                counts["usable"] += 1
    payload["counts"] = counts


# ---------------------------------------------------------------------------
# 6. compute_coverage (offline)
# ---------------------------------------------------------------------------

def compute_coverage(draft_id: str, *, persist: bool = True) -> dict:
    """Parse + library-match the draft's bibliography; persist and return.

    ``persist=False`` computes and returns WITHOUT writing. There is one
    coverage file per workspace, belonging to the current draft, so a
    read-only caller (the MCP tool) computing coverage for some other paper
    must not save: doing so replaced the draft's stored coverage, discarding
    its manual citation links and its resolution timestamp.

    Never hits the network. Resolution results from a previous run are carried
    over by exact raw-string match so paid lookups are never discarded.
    A draft with no text yet returns source:"none" WITHOUT caching.
    """
    from research_companion.store import list_papers, load_text

    text = load_text(draft_id)
    entries, source = extract_bibliography_entries(draft_id)
    if source == "none":
        return empty_coverage(draft_id)

    prev = load_coverage()
    prev_by_raw: dict[str, dict] = {}
    if prev and prev.get("draft_paper_id") == draft_id:
        prev_by_raw = {r["raw"]: r for r in prev.get("references", [])
                       if isinstance(r, dict) and "raw" in r}

    papers = list_papers()
    refs_out = []
    for idx, raw in enumerate(entries):
        ref = parse_reference_string(raw)
        rec = {
            "index": idx,
            "raw": raw,
            "title": ref.title,
            "year": ref.year,
            "doi": ref.doi,
            "arxiv_id": ref.arxiv_id,
            "pmid": ref.pmid,
            "pmcid": ref.pmcid,
            "status": "unchecked",
            "matched_paper_id": None,
            "match_kind": None,
            "resolved": None,
            "add_target": None,
        }
        # Manual link wins over every heuristic and survives recompute: the
        # user asserted this ref IS a specific library paper. Kept only while
        # that paper still exists — if it was deleted, fall through to normal
        # matching so a missing paper is never masked (auto-revert).
        old = prev_by_raw.get(raw)
        if (old and old.get("match_kind") == "manual" and old.get("matched_paper_id")
                and any(p.paper_id == old["matched_paper_id"] for p in papers)):
            rec["status"] = "in_library"
            rec["matched_paper_id"] = old["matched_paper_id"]
            rec["match_kind"] = "manual"
            rec["resolved"] = old.get("resolved")
            refs_out.append(rec)
            continue
        m = match_reference_to_library(ref, papers)
        if m:
            rec["status"] = "in_library"
            rec["matched_paper_id"], rec["match_kind"] = m
        elif ref.arxiv_id or ref.doi or ref.pmid or ref.pmcid:
            rec["status"] = "available"
            rec["add_target"] = (
                ref.arxiv_id or ref.doi
                or (f"pmid:{ref.pmid}" if ref.pmid else None)
                or (f"pmcid:{ref.pmcid}" if ref.pmcid else None)
            )
        else:
            # Carry over a previous network resolution for this exact entry
            old = prev_by_raw.get(raw)
            if (old and old.get("status") == "in_library" and old.get("matched_paper_id")
                    and any(p.paper_id == old["matched_paper_id"] for p in papers)):
                # A prior run deduped this ref onto a library paper (via a
                # resolved id/title); keep it in_library while that paper exists.
                rec["status"] = "in_library"
                rec["matched_paper_id"] = old["matched_paper_id"]
                rec["match_kind"] = old.get("match_kind")
                rec["resolved"] = old.get("resolved")
            elif old and old.get("resolved"):
                rec["resolved"] = old["resolved"]
                rec["add_target"] = old.get("add_target")
                rec["status"] = "available" if rec["add_target"] else "unresolved"
            elif old and old.get("status") == "unresolved":
                rec["status"] = "unresolved"
        refs_out.append(rec)

    payload = {
        "version": 1,
        "draft_paper_id": draft_id,
        "draft_text_sha256": hashlib.sha256((text or "").encode()).hexdigest(),
        "source": source,
        "computed_at": _now(),
        "resolved_at": (prev or {}).get("resolved_at")
        if prev and prev.get("draft_paper_id") == draft_id else None,
        "references": refs_out,
    }
    _recount(payload)
    if persist:
        save_coverage(payload)
    return payload


def is_stale(payload: dict | None, draft_id: str | None) -> bool:
    """True when the cached coverage no longer describes the current draft text."""
    if payload is None or draft_id is None:
        return True
    if payload.get("draft_paper_id") != draft_id:
        return True
    from research_companion.store import load_text
    text = load_text(draft_id) or ""
    return payload.get("draft_text_sha256") != hashlib.sha256(text.encode()).hexdigest()


# ---------------------------------------------------------------------------
# 7. Network resolution (explicit job only)
# ---------------------------------------------------------------------------

def resolve_reference(
    ref: Reference,
    *,
    crossref_search: Callable = _crossref_search,
    openalex_search: Callable = _openalex_search,
    parse_cr: Callable = parse_crossref_item,
    parse_oa: Callable = parse_openalex_item,
) -> dict | None:
    """Resolve a title-only reference to an authoritative record — CONSERVATIVE.

    A false positive downloads the wrong paper, so acceptance requires either
    the candidate title contained in the raw entry with the year within ±1,
    or high title similarity with exact year agreement.
    """
    def _accept(cand: dict) -> bool:
        title = cand.get("title") or ""
        norm_cand = normalize_title(title)
        if len(norm_cand) >= _MIN_CONTAINMENT_TITLE and norm_cand in normalize_title(ref.raw):
            cy, ry = cand.get("year"), ref.year
            return cy is None or ry is None or abs(cy - ry) <= 1
        if title_similarity(title, ref.title) >= _RESOLVE_SIM_THRESHOLD:
            return cand.get("year") is not None and cand.get("year") == ref.year
        return False

    try:
        for item in crossref_search(ref.raw):
            cand = parse_cr(item)
            if _accept(cand):
                return cand
    except Exception:  # noqa: BLE001 — network errors must not kill the job
        pass
    try:
        for item in openalex_search(ref.raw):
            cand = parse_oa(item)
            if _accept(cand):
                return cand
    except Exception:  # noqa: BLE001
        pass
    return None


def resolve_missing(payload: dict, *, resolver: Callable = resolve_reference) -> dict:
    """Resolve every 'unchecked' entry; flip to available/unresolved; persist."""
    for rec in payload["references"]:
        if rec["status"] != "unchecked":
            continue
        ref = Reference(
            title=rec.get("title") or rec["raw"], authors=[],
            year=rec.get("year"), doi=rec.get("doi"),
            arxiv_id=rec.get("arxiv_id"),
            pmid=rec.get("pmid"), pmcid=rec.get("pmcid"),
            url=None, raw=rec["raw"])
        record = resolver(ref)
        if record and (record.get("arxiv_id") or record.get("doi")
                       or record.get("pmid") or record.get("pmcid")):
            rec["resolved"] = {
                "title": record.get("title"), "year": record.get("year"),
                "doi": record.get("doi"), "arxiv_id": record.get("arxiv_id"),
                "pmid": record.get("pmid"), "pmcid": record.get("pmcid"),
            }
            rec["add_target"] = (record.get("arxiv_id") or record.get("doi")
                                 or (f"pmid:{record['pmid']}" if record.get("pmid") else None)
                                 or (f"pmcid:{record['pmcid']}" if record.get("pmcid") else None))
            rec["status"] = "available"
        else:
            rec["status"] = "unresolved"
    payload["resolved_at"] = _now()
    _recount(payload)
    save_coverage(payload)
    return payload
