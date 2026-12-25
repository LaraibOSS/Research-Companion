"""Research Companion REST + SSE server.

Single long-running server behind the Research Companion web UI.

Design rules (from the approved plan):
- SINGLE event loop: uvicorn runs foreground; POST handlers spawn asyncio.create_task;
  SSE subscribes to the same-loop Bus. No threads for the Bus.
- Lazy FastAPI imports: module import must not require fastapi. The ImportError is
  raised at serve time with a friendly message.
- SSE: subscribe-first -> replay history (with original seq) -> live stream (dedup).
  Heartbeat ': ping' every 15s while idle. Stream stays open.
- One ingest at a time: concurrent POST /api/ingest -> 409.
- CORS not needed (same origin).

Public API:
    create_lab_app(bus: Bus, *, llm=None) -> FastAPI
    serve_lab(port: int = 8765, *, open_browser: bool = True) -> None
"""
from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Any

from research_companion.acquire.policy import human_can_help, stored_acquisition
from research_companion.agents.bus import Bus
from research_companion.agents.events import event_to_dict


def _pipeline_provider_model() -> tuple[str, str | None]:
    """Resolve (provider, model) for pipeline LLM calls.

    Uses the SAME resolution as /api/settings (saved settings <- env <-
    default) so the pipeline can never disagree with what the Settings page
    shows. Previously this read the raw env var and defaulted to anthropic,
    so a server started without the env var failed extraction auth while the
    UI displayed the correct provider.
    """
    try:
        from research_companion.settings import get_settings
        s = get_settings()
        return s.get("provider") or "anthropic", s.get("model")
    except Exception:  # noqa: BLE001 — never let settings issues kill a job
        import os
        return (os.environ.get("RESEARCH_COMPANION_PROVIDER", "anthropic"),
                os.environ.get("RESEARCH_COMPANION_MODEL"))


def _llm_provider_configured() -> bool:
    """True iff the RESOLVED pipeline provider has what it needs to make a
    call: an API key for the hosted providers, a model name (and for
    openai_compatible a server URL) for the self-hosted ones.

    VERIFIED (Task 2 brief): _resolve_llm() below never fails at construction
    time for a missing key -- it only resolves (provider, model) and returns a
    closure; the SDK client (and the missing-key error) only appears inside
    _call_anthropic/_call_openai, which run when the closure is INVOKED. So
    `try: _resolve_llm(); except Exception: ...` would always report
    configured=True regardless of whether a key exists -- the wrong signal for
    GET /simplified, which must answer with no network call and without
    swallowing a genuine construction bug. Key PRESENCE via the settings
    module is the same source get_settings()["keys"] uses for the Settings
    page's masked key display, so this can never disagree with the UI.
    """
    from research_companion.llm import provider_ready

    # Not every provider needs a key: Ollama needs none, an OpenAI-compatible
    # server may not, and both need a model name instead. provider_ready is
    # the one rule; get_settings()["provider_ready"] uses it too, so the
    # Settings page and this answer cannot disagree.
    provider, model = _pipeline_provider_model()
    return provider_ready(provider, model)


def _simplify_char_budget() -> int:
    """Same settings["char_budget"] accessor qa.answer uses (research_companion/
    qa.py, near its k_sections/char_budget resolution) -- reused rather than a
    new constant so the reader's "Simplify further" job and Ask/QA agree on
    how much paper text an LLM call is allowed to see."""
    try:
        from research_companion.settings import get_settings
        return int(get_settings().get("char_budget", 8000))
    except Exception:  # noqa: BLE001 — never let settings issues kill a job
        return 8000


# Upload size cap for POST /api/papers/upload (module-level so tests can patch it)
_MAX_UPLOAD_BYTES = 50 * 1024 * 1024


class _FindPdfMiss(Exception):
    """Raised by _find_pdf_for_failure when acquire() found no downloadable
    PDF. Carries the candidate-link count so the job wrapper can record a
    distinct "done" (not "failed") outcome — a miss is a completed search,
    not an error."""

    def __init__(self, link_count: int) -> None:
        self.link_count = link_count
        super().__init__(f"no open-access PDF found ({link_count} links)")


# ---------------------------------------------------------------------------
# Request body models (module-level so annotations resolve correctly with
# `from __future__ import annotations` in effect).
# Pydantic is a fastapi dependency, so importing it here is safe if fastapi
# is installed; if not, the ImportError is deferred to create_lab_app / serve_lab.
# ---------------------------------------------------------------------------

try:
    from pydantic import BaseModel as _BaseModel

    # Module-level so the deferred (string) annotation on the upload endpoint
    # resolves against module globals; starlette ships with fastapi.
    from starlette.requests import Request

    class _DraftBody(_BaseModel):
        paper_id: str | None = None

    class _IngestBody(_BaseModel):
        folder: str = ""
        paths: list[str] | None = None

    class _AlignBody(_BaseModel):
        paper_id: str = ""
        against: str | None = None
        force: bool = False

    class _AnalyzeDraftBody(_BaseModel):
        force: bool = False

    class _ClaimAuditBody(_BaseModel):
        """POST /api/claim-audit body. `target` selects the artifact to audit."""
        target: str = "report"   # "report" | "draft"

    class _AskBody(_BaseModel):
        question: str = ""
        section_id: str | None = None

    class _CompareBody(_BaseModel):
        paper_a: str = ""
        paper_b: str = ""

    class _ConcernBody(_BaseModel):
        reviewer: str = ""
        text: str = ""

    class _RunAgentsBody(_BaseModel):
        paper_id: str
        agents: list[str]
        venue: str | None = None
        problem_statement: str | None = None
        results_folder: str | None = None
        reviews_text: str | None = None
        # The reviewer comments already split into concerns and corrected by
        # the researcher. When given, it is used in place of splitting
        # reviews_text again.
        concerns: list[_ConcernBody] | None = None

    class _SplitReviewsBody(_BaseModel):
        reviews_text: str = ""

    class _AddPaperBody(_BaseModel):
        target: str = ""

    class _BibImportBody(_BaseModel):
        """POST /api/library/import-bib. dry_run defaults to True, like the
        Zotero import: a request that forgets the flag previews."""
        content: str = ""
        dry_run: bool = True

    class _CiteTexBody(_BaseModel):
        """POST /api/cite-tex. Both are the text of a file, read in the page."""
        tex: str = ""
        bib: str = ""

    class _ZoteroImportBody(_BaseModel):
        """POST /api/zotero/import. dry_run defaults to True: a request that
        forgets the flag previews instead of importing a whole library."""
        collection_key: str | None = None
        dry_run: bool = True

    class _SettingsPatchBody(_BaseModel):
        """Arbitrary subset of settings fields for PUT /api/settings."""
        provider: str | None = None
        model: str | None = None
        theme: str | None = None
        accent: str | None = None
        density: str | None = None
        k_sections: int | None = None
        char_budget: int | None = None
        embed_model: str | None = None
        # EVERY field in settings.DEFAULTS must appear here. A setting missing
        # from this model is silently discarded by pydantic: it exists, is
        # documented, is validated by update_settings -- and cannot be changed.
        # That shipped for contact_email, claim_audit, and (worse) accent,
        # connectors and auto_add_citations, which the Settings UI actively
        # tries to set. Pinned by test_every_documented_setting_is_settable.
        accent: str | None = None
        auto_add_citations: bool | None = None
        connectors: list[str] | None = None
        local_embeddings: bool | None = None
        semantic_overlap: bool | None = None
        semantic_overlap_allow_remote: bool | None = None
        semantic_overlap_threshold: float | None = None
        readiness_narrative: bool | None = None
        mcp_costed_tools: bool | None = None
        mcp_cost_cap_usd: float | None = None
        contact_email: str | None = None
        claim_audit: bool | None = None
        downloads_dir: str | None = None
        base_url: str | None = None
        ollama_url: str | None = None
        ollama_num_ctx: int | None = None
        keys: dict[str, str | None] | None = None

    class _RegenerateBody(_BaseModel):
        include_llm: bool = False

    class _CreateViewBody(_BaseModel):
        name: str = ""
        source: dict = {}
        node_ids: list[str] = []
        pinned: bool = False

    class _PatchViewBody(_BaseModel):
        name: str | None = None
        pinned: bool | None = None

    class _PatchPaperBody(_BaseModel):
        """Manual metadata edit for PATCH /api/papers/{id}. All optional; only
        explicitly-sent fields (model_fields_set) are applied."""
        title: str | None = None
        authors: list[str] | None = None
        year: int | None = None

    class _LinkCitationBody(_BaseModel):
        """Manual assertion "cited reference N IS library paper X" for
        POST /api/draft/citations/link."""
        index: int
        paper_id: str

    class _UnlinkCitationBody(_BaseModel):
        """Undo a manual link for POST /api/draft/citations/unlink."""
        index: int

    class _ConverseBody(_BaseModel):
        context: dict = {}
        message: str = ""
        conversation_id: str | None = None

    class _WorkspaceCreateBody(_BaseModel):
        name: str = ""

    class _WorkspacePatchBody(_BaseModel):
        name: str | None = None
        archived: bool | None = None

    class _DirectionsBody(_BaseModel):
        """POST /api/directions body -- Research Directions (Brainstorm 2b).
        year_min/year_max are accepted for parity with GET /api/discover but
        are not yet used to filter (deferred; see the 2b design spec)."""
        topic: str = ""
        year_min: int | None = None
        year_max: int | None = None
        seeds: list[dict] = []

    class _NoveltyBody(_BaseModel):
        """POST /api/novelty body -- Novelty Gate (Brainstorm 2c). Checks one
        direction's title+rationale against real, freshly-searched prior work."""
        title: str = ""
        rationale: str = ""
        year_min: int | None = None
        year_max: int | None = None

    class _ScaffoldBody(_BaseModel):
        """POST /api/directions/draft body -- "Draft this direction"
        (Brainstorm 2d). The one chosen direction's full shape (2b's
        title/rationale/direction_type/citations), MUTATING -- unlike
        _DirectionsBody/_NoveltyBody, this creates a real draft."""
        title: str
        rationale: str = ""
        direction_type: str = ""
        citations: list[dict] = []

    class _BriefBody(_BaseModel):
        """POST /api/brief body -- Brainstorm Brief (grounded bullet outline).
        Read-only compute (like _DirectionsBody/_NoveltyBody): synthesizes a
        brief from the topic + the session's papers (+ an optional chosen
        direction). session_paper_ids scopes grounding to this session's papers
        when provided (falls back to the whole library on no match)."""
        topic: str = ""
        direction: dict | None = None
        session_paper_ids: list[str] = []

    class _BrainstormSessionBody(_BaseModel):
        """PUT /api/brainstorm/session body -- persists the Brainstorm tab's
        session blob (topic, discovered papers, directions, novelty verdicts,
        the brief, session paper ids) so the tab survives revisits/reloads.
        MUTATING (writes brainstorm_session.json) -- guarded. Shape is owned by
        the frontend; the server stores it as-is."""
        session: dict = {}

    class _ReportBody(_BaseModel):
        """POST /api/report/refresh body -- Deep-Research Report (2e-1).
        MUTATING (writes research_report.json) -- unlike _DirectionsBody/
        _NoveltyBody, guarded by require_active_workspace. `questions` is
        additive (Editable Research Plan, 2e-4): a non-empty list skips
        the server's own generate_questions call and answers exactly
        those questions; omitted/empty preserves the 2e-1 one-shot
        behavior unchanged."""
        topic: str = ""
        questions: list[str] | None = None

    class _ReportPlanBody(_BaseModel):
        """POST /api/report/plan body -- Editable Research Plan (2e-4).
        MUTATING (saves a draft plan to research_report.json) + guarded by
        require_active_workspace, like _ReportBody -- but the endpoint
        itself is SYNCHRONOUS (one LLM call), unlike refresh's background
        job."""
        topic: str = ""

    class _AcquireArmBody(_BaseModel):
        """POST /api/acquire/arm body. Arming is additive -- paper_ids union
        with whatever is already armed, and the window extends rather than
        replaces. `ttl` is clamped to an UPPER bound of 3600s server-side
        regardless of what a caller sends, so nothing can arm an unbounded
        watcher. No lower bound is enforced: a non-positive ttl arms a
        watcher that is already expired, and the response says so honestly
        (`armed` reflects real state, never a hardcoded True)."""
        paper_ids: list[str] = []
        ttl: int = 600

except ImportError:
    # fastapi/pydantic not installed — placeholders (create_lab_app will fail
    # with a friendly message before any endpoint tries to use these classes).
    _DraftBody = None  # type: ignore[assignment,misc]
    _IngestBody = None  # type: ignore[assignment,misc]
    _AlignBody = None  # type: ignore[assignment,misc]
    _AskBody = None  # type: ignore[assignment,misc]
    _CompareBody = None  # type: ignore[assignment,misc]
    _RunAgentsBody = None  # type: ignore[assignment,misc]
    _AddPaperBody = None  # type: ignore[assignment,misc]
    _SettingsPatchBody = None  # type: ignore[assignment,misc]
    _RegenerateBody = None  # type: ignore[assignment,misc]
    _CreateViewBody = None  # type: ignore[assignment,misc]
    _PatchViewBody = None  # type: ignore[assignment,misc]
    _PatchPaperBody = None  # type: ignore[assignment,misc]
    _LinkCitationBody = None  # type: ignore[assignment,misc]
    _UnlinkCitationBody = None  # type: ignore[assignment,misc]
    _ConverseBody = None  # type: ignore[assignment,misc]
    _WorkspaceCreateBody = None  # type: ignore[assignment,misc]
    _WorkspacePatchBody = None  # type: ignore[assignment,misc]
    _DirectionsBody = None  # type: ignore[assignment,misc]
    _NoveltyBody = None  # type: ignore[assignment,misc]
    _ScaffoldBody = None  # type: ignore[assignment,misc]
    _ReportBody = None  # type: ignore[assignment,misc]
    _ReportPlanBody = None  # type: ignore[assignment,misc]

# ---------------------------------------------------------------------------
# Static directory (always relative to this file)
# ---------------------------------------------------------------------------

_STATIC_DIR = Path(__file__).parent / "lab" / "static"
_INDEX_HTML = _STATIC_DIR / "index.html"

_PLACEHOLDER_HTML = """\
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Research Companion</title>
  <meta name="viewport" content="width=device-width, initial-scale=1">
</head>
<body>
  <h1>Research Companion</h1>
  <p>The Research Companion frontend is not yet installed.
     Run the Task F1 build to generate the static assets.</p>
  <script>
    // Placeholder EventSource for health check
    if (typeof EventSource !== 'undefined') {
      const es = new EventSource('/api/events');
      es.onerror = function() { es.close(); };
    }
  </script>
</body>
</html>
"""

# ---------------------------------------------------------------------------
# "Simplify further" (reader tab) prompt
# ---------------------------------------------------------------------------

_SIMPLIFY_PROMPT = """You are helping a non-expert understand a research paper.
Rewrite the paper's important points as short, simple-English bullet points.
Rules:
- Use ONLY facts stated in the paper text below. Never add outside knowledge.
- No jargon; explain any unavoidable technical term in plain words.
- Group bullets under EXACTLY these four headings (omit a heading only if the
  paper truly has nothing for it): "What this paper is about", "Key claims",
  "How they did it", "What they found".
- Where a bullet comes from a specific section, include that section's id.
Return JSON only: {"groups": [{"title": "...", "bullets": [{"text": "...",
"section_id": "s1" or null}]}]}

Paper title: {title}

Sections:
{sections_block}
"""


# ---------------------------------------------------------------------------
# Seq-recorder: wraps Bus with monotonic seq assignment
# ---------------------------------------------------------------------------

class _SeqRecorder:
    """Subscribes to a Bus at creation time and assigns monotonic seq numbers.

    Maintains a list of (seq, event) so SSE can replay them to reconnecting clients.
    Seq starts at 1.

    On construction, pre-assigns seq numbers to any events already in bus.history
    so reconnecting clients can replay pre-connect events.

    NOTE: _records grows unbounded for the lifetime of the server. In practice this
    is acceptable because event volume is bounded by the number of papers ingested
    per session. A production deployment with very long uptimes may want to cap this
    (e.g. keep only the last N records or flush after a JobDone).
    """

    def __init__(self, bus: Bus) -> None:
        self._bus = bus
        self._records: list[tuple[int, Any]] = []
        self._seq = 0
        self._stopping = False
        # Condition used to notify waiting SSE consumers when new events arrive.
        # Must be created lazily (inside the running event loop) — see _get_condition().
        self._condition: asyncio.Condition | None = None
        # Pre-assign seq for events already in history (before this recorder was created)
        pre_history = list(bus.history)
        self._seen_ids: set[int] = set()
        for event in pre_history:
            self._assign(event)
            self._seen_ids.add(id(event))
        # Subscribe AFTER snapshotting history to avoid duplicates
        self._q = bus.subscribe()

    def _get_condition(self) -> asyncio.Condition:
        """Return (lazily creating) the asyncio.Condition for this recorder.

        Creating the Condition inside __init__ would bind it to whatever event loop
        is current at import time.  Lazy creation ensures it is bound to the
        server's event loop.
        """
        if self._condition is None:
            self._condition = asyncio.Condition()
        return self._condition

    def _assign(self, event) -> int:
        self._seq += 1
        self._records.append((self._seq, event))
        return self._seq

    def reset(self) -> None:
        """Drop all recorded events and restart seq at 1 (workspace activation).

        The SSE replay must not leak the previous workspace's events to the
        client that reloads after switching researches.
        """
        self._records.clear()
        self._seen_ids.clear()
        self._seq = 0

    def stop(self) -> None:
        """Request drain() to exit at its next iteration.

        Cancellation alone is NOT reliable: Python 3.10's asyncio.wait_for can
        swallow a cancellation that races a ready queue item (bpo-42130),
        leaving drain alive after cancel() and wedging the lifespan shutdown
        forever on `await drain_task` — surfaced when job-lifecycle events are
        published right at shutdown time.
        """
        self._stopping = True

    async def drain(self) -> None:
        """Continuously drain the Bus queue, assigning seq numbers (skipping pre-history).

        Notifies all waiting SSE consumers (via the Condition) after each new event
        so that generators can serve the authoritative (seq, event) pair.
        """
        condition = self._get_condition()
        while not self._stopping:
            try:
                event = await asyncio.wait_for(self._q.get(), timeout=1.0)
                if id(event) not in self._seen_ids:
                    self._assign(event)
                    self._seen_ids.add(id(event))
                    async with condition:
                        condition.notify_all()
            except asyncio.TimeoutError:
                continue
            except asyncio.CancelledError:
                break

    def snapshot(self) -> list[tuple[int, Any]]:
        """Return a copy of all (seq, event) pairs recorded so far."""
        return list(self._records)

    def current_max_seq(self) -> int:
        return self._seq



def _discover_error_message(exc: Exception) -> str:
    """Turn a search failure into something a user can act on.

    A raw "Client error '429 Too Many Requests' for url ..." tells the reader
    nothing about what to do. Rate limiting is by far the most common failure
    (the catalogues are free, keyless and shared), and the answer is simply to
    wait or to set a contact email for the polite pool.
    """
    text = str(exc)
    if "429" in text or "Too Many Requests" in text:
        msg = ("Search is rate-limited right now — the paper catalogues are free "
               "and shared, so they throttle bursts. Wait a minute and try again.")
        try:
            from research_companion.settings import get_settings
            if not str(get_settings().get("contact_email", "") or "").strip():
                msg += (" Setting a contact email in Settings raises your limit "
                        "considerably (OpenAlex's \"polite pool\").")
        except Exception:  # noqa: BLE001
            pass
        return msg
    if "timed out" in text.lower() or "timeout" in text.lower():
        return "Search timed out. Check your connection and try again."
    return f"Discovery search failed: {exc}"


def _enrich_acquisition(acquisition: dict | None) -> dict | None:
    """Attach headline/detail (research_companion.acquire.copy) to a stored
    acquisition dict, EXTENDING it rather than replacing it -- 7B's
    "acquisition": info.get("acquisition") shape must keep working verbatim.

    The one place that decides what an enriched acquisition dict looks like:
    both _build_paper_summary (GET /api/papers, PATCH /api/papers/{id}) and
    GET /api/acquire/queue call this, so a consumer of either endpoint sees
    the identical shape rather than the queue re-deriving (or omitting) the
    copy that the summary already computes.
    """
    if acquisition is None:
        return None
    try:
        from research_companion.acquire import Acquisition
        from research_companion.acquire.copy import reason_detail, reason_headline

        acq_obj = Acquisition.from_dict(acquisition)
        return {
            **acquisition,
            "headline": reason_headline(acq_obj),
            "detail": reason_detail(acq_obj),
        }
    except (KeyError, ValueError, TypeError):
        return acquisition  # malformed stored acquisition -- serve it as-is rather than 500


def _alignment_note(alignment: dict | None) -> dict | None:
    """What the Lab must say about HOW an alignment was reached, or None when
    there is nothing to say (a full-text score, or no alignment at all).

    8.1's rule is that a paper scored on less evidence must not look like one
    scored on more. Alignment already refuses a paper it has not read
    (alignment.py) and records evidence_depth on the ones it does score --
    but the Lab consumed neither: a refusal published verdict="" score=0.0
    and rendered as a neutral score, and an abstract-only score was
    indistinguishable from a full-text one. Computed here, in Python, and
    consumed by the UI -- never re-derived in JS, the same rule
    signalHelpers.js follows.
    """
    if not isinstance(alignment, dict):
        return None
    depth = str(alignment.get("evidence_depth") or "")
    if alignment.get("skipped"):
        return {
            "kind": "refused",
            "reason": str(alignment.get("reason") or "no_text"),
            "evidence_depth": depth or "metadata",
            "headline": "Not scored — this paper has not been read.",
            "detail": ("Alignment needs the paper's text or its abstract; only "
                       "a title is on record. Add the PDF and it will be scored "
                       "like any other paper."),
        }
    if depth == "abstract":
        return {
            "kind": "abstract_only",
            "reason": "",
            "evidence_depth": depth,
            "headline": "Scored from the abstract.",
            "detail": ("No full text was available, so this score rests on the "
                       "authors' own summary rather than on the paper."),
        }
    return None


# What ``parse_source`` says for a paper saved from a reference file alone
# (interop/bibimport.py, interop/zotero.py). Reading a PDF replaces it with
# the parser's name.
_DETAILS_ONLY_SOURCES = frozenset({"bibtex", "zotero"})

# The most pasted reviewer text the free split will take in one request.
_MAX_REVIEWS_CHARS = 500_000


def _build_paper_summary(meta, *, failures: dict, draft_id, prompt_sha: str) -> dict:
    """Build the per-paper dict served by GET /api/papers (and returned by
    PATCH /api/papers/{id}). Factored so the two stay identical in shape."""
    from research_companion import store

    paper_id = meta.paper_id
    status = "pending"
    failure_reason = None
    oa_links: list[dict] = []
    acquisition: dict | None = None
    for key, info in failures.items():
        if key == paper_id or info.get("paper_id") == paper_id:
            status = "failed"
            failure_reason = info.get("error")
            oa_links = info.get("oa_links") or []
            # NOT info["acquisition"]: the failure that actually happens most
            # -- add_doi/add_s2/add_arxiv could not get the PDF, saved the
            # metadata and did NOT raise, so the failure is recorded three
            # stages later by research_companion/lab with no acquisition
            # attached -- only ever carries its outcome on the paper's own
            # last_acquisition. stored_acquisition is the ONE place that
            # rule lives; policy.human_can_help reads the same function, so
            # this summary and the queue cannot disagree about which
            # acquisition a record is about.
            acquisition = stored_acquisition(info, key)
            break

    acquisition = _enrich_acquisition(acquisition)
    # "no PDF on disk for doi:..." is the symptom, observed three steps
    # downstream of the cause, and it is what every one of the real recorded
    # failures says. When the acquisition above knows the actual cause, that
    # cause is what the user reads -- including in the card's full-reason
    # tooltip, which is otherwise the last place the stale sentence survives.
    if acquisition is not None and acquisition.get("headline"):
        failure_reason = " ".join(
            part for part in (acquisition.get("headline"),
                              acquisition.get("detail")) if part).strip()

    if status != "failed" and store.load_extraction(
            paper_id, prompt_sha=prompt_sha) is not None:
        status = "done"

    # A scaffolded draft ("Draft this direction") is a materialized outline with
    # text + sections but no extraction — it never runs the ingest pipeline, so
    # the extraction check above leaves it "pending" forever. It is nonetheless a
    # ready, usable draft: report it done. (Real papers are unaffected.)
    # The same holds for a paper handed over by the paper writer.
    if status == "pending" and getattr(meta, "parse_source", "") in ("scaffold", "paper-writer"):
        status = "done"

    strength_payload = store.load_strength(paper_id)
    if strength_payload is not None:
        strength = {
            "score": strength_payload.get("score"),
            "band": strength_payload.get("band", ""),
            "color": strength_payload.get("color", ""),
        }
    else:
        strength = None

    stance_counts = {"strengthens": 0, "challenges": 0, "alternative": 0}
    alignment_note = None
    if draft_id is not None:
        alignment = store.load_alignment(paper_id, draft_paper_id=draft_id)
        if alignment is not None:
            alignment_note = _alignment_note(alignment)
            for sec in alignment.get("sections", []):
                rel = sec.get("relation", "")
                if rel in stance_counts:
                    stance_counts[rel] += 1

    has_pdf = store.pdf_path(paper_id) is not None
    # Added from a reference file (.bib or Zotero) with no PDF: only the
    # title, authors and year are stored. Nothing is on its way, so "pending"
    # would keep a researcher waiting for an analysis that will never start.
    details_only = (status == "pending" and not has_pdf
                    and getattr(meta, "parse_source", "") in _DETAILS_ONLY_SOURCES)

    return {
        "paper_id": paper_id,
        "title": meta.title,
        "authors": meta.authors,
        "year": meta.year,
        "status": status,
        "details_only": details_only,
        "failure_reason": failure_reason,
        "strength": strength,
        "is_draft": paper_id == draft_id,
        "stance_counts": stance_counts,
        # None unless the alignment rests on less than a full text (see
        # _alignment_note). The UI reads it; it never re-derives it.
        "alignment_note": alignment_note,
        "added_at": meta.added_at,
        "parse_source": getattr(meta, "parse_source", "") or "",
        "ocr_used": bool(getattr(meta, "ocr_used", False)),
        "oa_links": oa_links,
        "acquisition": acquisition,
        # Whether a PDF actually exists on disk for this paper -- the JS
        # side's only source of truth for the no-acquisition Upload/Find-PDF
        # fallback (acquisitionAllowsHelp), so it never has to guess at
        # what's on disk the way the retired isMissingPdfFailure text-match
        # did.
        "has_pdf": has_pdf,
    }


# ---------------------------------------------------------------------------
# GET /api/discover helpers (feat/brainstorm-discover)
# ---------------------------------------------------------------------------

def _library_identity_ids() -> set[str]:
    """alt_ids-style identity strings for every paper currently in the store.

    Used to mark GET /api/discover results in_library. discover.py's own
    search_topic/search_topic_openalex already filter results against the
    local store, but search_topic_with_fallback's opt-in domain-connector
    merge is only deduped against the S2/OpenAlex batch, not against the
    local store — so a connector-only hit can still legitimately need
    in_library=True. Re-checking here (rather than trusting upstream
    filtering) keeps that flag honest regardless of which path a result
    came from.
    """
    from research_companion import store
    from research_companion.connectors.identity import alt_ids

    ids: set[str] = set()
    for meta in store.list_papers():
        doi = meta.paper_id.removeprefix("doi:") if meta.paper_id.startswith("doi:") else None
        arxiv_id = meta.paper_id.removeprefix("arxiv:") if meta.paper_id.startswith("arxiv:") else None
        rec = {"doi": doi, "arxiv_id": arxiv_id, "pmid": meta.pmid, "pmcid": meta.pmcid}
        ids |= alt_ids(rec)
    return ids


def _dedup_discovered(papers: list) -> list:
    """Merge discovery results across multiple expanded queries.

    Dedups by identity (connectors.identity.alt_ids over doi/arxiv_id/pmid/
    pmcid), falling back to a lowercased-title token for papers with no
    namespaced id. When two results share an identity, keeps whichever has
    the higher citation_count (the more complete/informative record).
    Order-preserving over first occurrence.
    """
    from research_companion.connectors.identity import alt_ids

    id_to_token: dict[str, str] = {}
    chosen: dict[str, object] = {}
    order: list[str] = []

    for p in papers:
        rec = {"doi": p.doi, "arxiv_id": p.arxiv_id, "pmid": p.pmid, "pmcid": p.pmcid}
        ids = alt_ids(rec)
        token = None
        for i in ids:
            if i in id_to_token:
                token = id_to_token[i]
                break
        if token is None:
            token = next(iter(ids)) if ids else f"title:{p.title.lower().strip()}"
        for i in ids:
            id_to_token[i] = token

        if token not in chosen:
            chosen[token] = p
            order.append(token)
        elif p.citation_count > chosen[token].citation_count:
            chosen[token] = p

    return [chosen[t] for t in order]


# ---------------------------------------------------------------------------
# create_lab_app
# ---------------------------------------------------------------------------

class NoActiveWorkspaceError(Exception):
    """Raised by require_active_workspace() when no research is active.

    A dedicated exception (rather than HTTPException) so the registered
    handler controls the exact response body — {"error": "no_active_workspace"}
    at the top level, not nested under FastAPI's default {"detail": ...}.
    """


def require_active_workspace() -> None:
    """FastAPI dependency: 409s mutating endpoints when no research is active.

    Read endpoints must NEVER depend on this — they degrade to an empty
    response instead (see store.py's None-tolerant read helpers, Task 1).
    """
    from research_companion import store
    if store.active_workspace_id() is None:
        raise NoActiveWorkspaceError()



#: Cited papers downloaded and analysed without being asked, per draft. Each
#: one is a paid extraction and a paid alignment, so "automatic" needs a
#: ceiling: a 60-reference draft used to start 45 of them at once with no
#: estimate shown. The rest stay listed with their Add button.
AUTO_ADD_LIMIT = 10

_DEFAULT_MAX_INGESTS = 2


def max_concurrent_ingests() -> int:
    """How many add-paper pipelines may run at once (1 to 8, default 2).

    Each pipeline parses a PDF, and with Docling installed each parse is its
    own model-loading subprocess. Nothing bounded them, so adding many papers
    exhausted memory and the papers failed with an error advising "fewer
    concurrent ingests" -- which no setting could provide. Override with
    RESEARCH_COMPANION_MAX_INGESTS.
    """
    import os
    raw = os.environ.get("RESEARCH_COMPANION_MAX_INGESTS", "").strip()
    try:
        value = int(raw) if raw else _DEFAULT_MAX_INGESTS
    except ValueError:
        value = _DEFAULT_MAX_INGESTS
    return max(1, min(8, value))


def cross_origin_rejection(*, path: str, host: str | None, origin: str | None,
                           sec_fetch_site: str | None) -> str | None:
    """Why an /api request from another web origin must be refused, else None.

    The Lab has no login: being reachable only from this machine is the whole
    access model. A browser will happily send a request from any page the user
    has open to http://127.0.0.1:<port>, so "local" has to mean "from the Lab's
    own page", not merely "arrived on loopback".

    Rule, for paths under /api/ only (the page itself must stay linkable):
      * an ``Origin`` header that is not this server's own origin is refused.
        Browsers attach Origin to every cross-origin POST/PUT/DELETE and to
        cross-origin fetch() GETs, and a page cannot forge or remove it.
      * ``Sec-Fetch-Site: cross-site`` is refused. This covers the requests
        that carry no Origin: an <img>, <script> or link pointing at a GET
        endpoint that has side effects.
    A request with neither header is not from a browser page (the CLI, curl,
    the test client, an MCP host) and is allowed, as before.
    """
    if not path.startswith("/api/"):
        return None
    if (sec_fetch_site or "").strip().lower() == "cross-site":
        return "request came from another site"
    if origin is None:
        return None
    origin = origin.strip().lower()
    if origin == "null":
        # Sandboxed iframes, file:// pages and some redirects send the literal
        # "null". None of those is the Lab's own page.
        return "request came from an opaque origin"
    own = (host or "").strip().lower()
    for scheme in ("http://", "https://"):
        if origin.startswith(scheme) and origin[len(scheme):] == own and own:
            return None
    return "request came from another origin"

def create_lab_app(bus: Bus, *, llm=None):  # -> FastAPI
    """Create and return the Lab FastAPI application.

    Args:
        bus:  Event bus (shared with background tasks).
        llm:  Optional LLM callable(prompt: str) -> str. When None, real provider
              is wired lazily per request.

    Returns:
        A FastAPI application instance.
    """
    try:
        from fastapi import Depends, FastAPI, HTTPException
        from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
        from fastapi.staticfiles import StaticFiles
    except ImportError as exc:
        raise ImportError(
            "research-companion lab server requires fastapi and uvicorn. "
            "Install with: pip install 'research-companion[server]'"
        ) from exc

    recorder = _SeqRecorder(bus)

    @asynccontextmanager
    async def lifespan(app):  # type: ignore[type-arg]
        # Start the recorder drain task so seq numbers are assigned centrally.
        drain_task = asyncio.create_task(recorder.drain())
        # One-shot: backfill weak metadata for the active workspace's existing
        # papers (non-fatal — must never block/crash startup).
        with suppress(Exception):
            asyncio.create_task(app.state._trigger_backfill())
        try:
            yield
        finally:
            recorder.stop()   # flag first — cancel alone can be swallowed (bpo-42130)
            drain_task.cancel()
            with suppress(asyncio.CancelledError):
                await drain_task

    app = FastAPI(title="Research Companion", lifespan=lifespan)

    @app.exception_handler(NoActiveWorkspaceError)
    async def _no_active_workspace_handler(request, exc):
        return JSONResponse(status_code=409, content={"error": "no_active_workspace"})

    # DNS-rebinding defense: the Lab is a local-only server (binds 127.0.0.1), but
    # without a Host allowlist a remote page could rebind a hostname to 127.0.0.1
    # and then issue same-origin requests to read/tamper the corpus. Reject any
    # Host that is not loopback. ("testserver" is the Starlette TestClient host.)
    from starlette.middleware.trustedhost import TrustedHostMiddleware
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost", "testserver"],
    )

    # Cross-site request defense. The Host allowlist above stops DNS rebinding,
    # but not a page on another origin simply POSTing to http://127.0.0.1:<port>:
    # the browser sends that request (the page just cannot read the reply), and
    # several endpoints here start paid model calls or change state with no body
    # at all. See cross_origin_rejection() for the rule.
    @app.middleware("http")
    async def _reject_cross_origin(request, call_next):
        reason = cross_origin_rejection(
            path=request.url.path,
            host=request.headers.get("host"),
            origin=request.headers.get("origin"),
            sec_fetch_site=request.headers.get("sec-fetch-site"),
        )
        if reason:
            return JSONResponse(status_code=403,
                                content={"error": "cross_origin_rejected", "detail": reason})
        return await call_next(request)

    app.state.recorder = recorder
    app.state.bus = bus
    app.state.llm = llm
    app.state.jobs: dict[str, dict] = {}
    app.state.job_counter = 0

    # Allow test overrides for the full task coroutine
    app.state.ingest_override = None
    app.state.add_paper_override = None
    app.state.upload_override = None
    app.state.citations_resolver_override = None
    # Serializes coverage compute/resolve read-modify-write cycles (prevents
    # a recompute racing the resolve job's save and re-triggering auto-resolve)
    app.state._coverage_lock = asyncio.Lock()
    # Session-scoped dedupe for citation auto-downloads (prevents retry storms)
    app.state.auto_added_targets: set = set()
    # Papers with an agent run in progress (one run per paper at a time).
    app.state.agent_runs: set = set()
    # Test seam: fake _lookup/_search for agent runs. None in production.
    app.state.agent_context_overrides = None
    # How many auto-downloads each draft has used of AUTO_ADD_LIMIT.
    app.state.auto_added_per_draft: dict = {}
    # Bounds concurrent add-paper pipelines (see max_concurrent_ingests).
    app.state.ingest_slots = asyncio.Semaphore(max_concurrent_ingests())
    app.state.retry_override = None
    # find-pdf (OA locator) seams: find_pdf_override mirrors retry_override for
    # tests; find_pdf_sweep_running guards the batch endpoint against overlapping
    # sweeps (single flag, reset in the sweep job's `finally`).
    app.state.find_pdf_override = None
    app.state.find_pdf_sweep_running = False
    # One-shot weak-metadata backfill (Task 5): test seam + per-session guard so
    # each workspace is scanned at most once. backfill_override lets tests inject
    # a fake in place of the real re-extraction pipeline.
    app.state.backfill_override = None
    app.state._backfilled_workspaces: set = set()
    # "Simplify further" (reader tab) job seam -- mirrors retry_override: a
    # full coroutine(paper_id) replacement so tests never hit a real LLM.
    app.state.simplify_override = None
    # "Analyze this draft" bulk-align seam: a callable(draft_id, candidate_id, *,
    # llm, force) -> alignment payload, injected in tests so the analyze job never
    # hits a real LLM. None ⇒ the real alignment.align_papers.
    app.state.aligner_override = None
    # Single-flight guard so overlapping Analyze clicks don't double-run.
    app.state.analyze_draft_running = False

    # Pipeline-stage seams for add/retry tasks — mirrors LAB_INGEST_OVERRIDES style.
    # Tests inject counting/spying fakes here; production code leaves these None
    # (real defaults are resolved inside _add_paper_task / _retry_paper_task).
    app.state.pipeline_overrides: dict = {}

    # Test hook: when set to True, SSE stream terminates after replaying history
    # (mirrors dashboard's done-state pattern; production code leaves this False).
    app.state._sse_done = False

    # The click-to-download watcher (Task 9): one instance per app, so
    # /api/acquire/arm, /disarm, /status and its own poll() all agree on the
    # same window. `downloads_dir` is "detect at use time" (settings.py), so
    # the directory is re-resolved on every arm rather than fixed at startup.
    def _resolve_downloads_dir() -> Path | None:
        """The directory the watcher may look at, or None when we do not know
        of one.

        There is deliberately NO fallback to Path("."): on a machine with no
        ~/Downloads and no configured directory that made an armed watcher
        read page one of every new PDF in the server's own working directory
        -- silently, and nowhere near anything the user pointed at. Not
        knowing is a state the watcher and the arm endpoint can both report
        honestly; guessing is not.
        """
        from research_companion.settings import default_downloads_dir, get_settings
        configured = str(get_settings().get("downloads_dir") or "").strip()
        resolved = configured or default_downloads_dir()
        return Path(resolved) if resolved else None

    from research_companion.watcher import ArmedWatcher
    app.state.watcher = ArmedWatcher(_resolve_downloads_dir())

    # -----------------------------------------------------------------
    # Mount static files (tolerates sparse/absent directory)
    # -----------------------------------------------------------------
    # Python's mimetypes DB is platform-dependent (on Windows it reads the
    # registry) and often lacks .mjs — StaticFiles then serves ES modules as
    # text/plain, which browsers refuse to execute, so the PDF.js viewer
    # never boots. Register the JavaScript types explicitly; .js included
    # because registry entries have been seen to override it too.
    import mimetypes

    mimetypes.add_type("text/javascript", ".mjs")
    mimetypes.add_type("text/javascript", ".js")

    _STATIC_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")

    # StaticFiles already sets ETag/Last-Modified, but neither header alone
    # stops a browser from heuristically caching JS/CSS with no explicit
    # freshness policy — that's exactly why users see a stale UI after an
    # upgrade. "no-cache" (NOT "no-store") forces revalidation on every
    # request; the existing ETag makes that a cheap 304 rather than a full
    # re-download, so this costs a round trip, not the asset itself.
    @app.middleware("http")
    async def _static_no_cache(request, call_next):
        # PDF.js vendor assets must never answer 304: Chromium does not apply
        # a 304's updated Content-Type to its module-script MIME check, so a
        # browser cache that stored .mjs as text/plain (from a server run
        # before the mimetypes registration above) is only repaired by a full
        # 200 replacing the entry. Stripping the conditional headers makes
        # StaticFiles serve the complete file every time (localhost-sized
        # cost; the viewer is ~3 MB and loads lazily).
        if request.url.path.startswith("/static/vendor/pdfjs/"):
            request.scope["headers"] = [
                (k, v)
                for (k, v) in request.scope["headers"]
                if k.lower() not in (b"if-none-match", b"if-modified-since")
            ]
        response = await call_next(request)
        if request.url.path.startswith("/static"):
            response.headers["Cache-Control"] = "no-cache"
            # StaticFiles omits Content-Type on 304s, but browsers update a
            # stored response's headers from the 304 (RFC 9111 §4.3.4) — so a
            # cache that stored a wrong MIME type (e.g. .mjs as text/plain
            # from a server run before the mimetypes registration above) can
            # only heal if the 304 restates the correct type.
            if response.status_code == 304 and "content-type" not in response.headers:
                guessed, _ = mimetypes.guess_type(request.url.path)
                if guessed:
                    response.headers["Content-Type"] = guessed
        return response

    # -----------------------------------------------------------------
    # GET /
    # -----------------------------------------------------------------
    @app.get("/", response_class=HTMLResponse)
    async def index() -> str:
        if _INDEX_HTML.exists():
            return _INDEX_HTML.read_text(encoding="utf-8")
        return _PLACEHOLDER_HTML

    # -----------------------------------------------------------------
    # GET /api/lab
    # -----------------------------------------------------------------
    @app.get("/api/lab")
    async def get_lab() -> dict:
        from research_companion import store
        from research_companion.graph import load_graph

        papers = store.list_papers()
        G = load_graph()
        active_jobs = [
            jid for jid, info in app.state.jobs.items()
            if info.get("status") == "running"
        ]
        return {
            "draft_id": store.get_draft_paper_id(),
            "paper_count": len(papers),
            "node_count": G.number_of_nodes(),
            "edge_count": G.number_of_edges(),
            "active_jobs": active_jobs,
        }

    # -----------------------------------------------------------------
    # GET /api/papers
    # -----------------------------------------------------------------
    @app.get("/api/library/export")
    async def export_library_endpoint(format: str = "bibtex") -> dict:
        """The library as a BibTeX or RIS file, for a reference manager.

        Read-only. The draft is left out, because a reference list should not
        cite the paper being written, and the response says whether it was.
        ``count`` is the number of entries written, so an empty file is never
        mistaken for a full one.
        """
        from research_companion import store
        from research_companion.interop import papers_to_bibtex, papers_to_ris

        if format not in ("bibtex", "ris"):
            raise HTTPException(status_code=400,
                                detail="format must be bibtex or ris")
        papers = await asyncio.to_thread(store.list_papers)
        draft_id = store.get_draft_paper_id()
        kept = [p for p in papers if p.paper_id != draft_id]
        content = papers_to_ris(kept) if format == "ris" else papers_to_bibtex(kept)
        return {"format": format,
                "filename": "library.ris" if format == "ris" else "library.bib",
                "count": len(kept),
                "draft_excluded": len(kept) != len(papers),
                "content": content}

    @app.post("/api/cite-tex")
    async def cite_tex_endpoint(body: _CiteTexBody) -> dict:
        """Which \\cite keys of a LaTeX draft have an entry in a .bib file.

        Free: no network, no model. Nothing is saved; the two texts are read
        and forgotten. POST because the texts are long, not because anything
        changes.
        """
        from research_companion.interop.latex import MAX_TEX_CHARS, check_tex

        if len(body.tex) > MAX_TEX_CHARS or len(body.bib) > MAX_TEX_CHARS:
            raise HTTPException(
                status_code=413,
                detail=f"That file is too large to check here (over {MAX_TEX_CHARS:,} "
                       "characters). Use research-companion cite-tex on the command line.")
        if not body.tex.strip():
            raise HTTPException(status_code=400, detail="Give the text of your .tex file first.")
        return await asyncio.to_thread(check_tex, body.tex, body.bib)

    @app.post("/api/library/import-bib",
              dependencies=[Depends(require_active_workspace)])
    async def import_bib_endpoint(body: _BibImportBody) -> dict:
        """Add the entries of a .bib file as details-only papers.

        No network and no model: the file's text is parsed on this machine.
        A preview (the default) writes nothing. Every entry is counted once:
        added or would be added, already in the library, or skipped with a
        reason.
        """
        from research_companion.interop.bibimport import MAX_BIB_CHARS, import_bibtex

        if len(body.content) > MAX_BIB_CHARS:
            raise HTTPException(
                status_code=413,
                detail=f"That file is too large to import here "
                       f"(over {MAX_BIB_CHARS:,} characters). Split it, or use "
                       f"research-companion import-bib on the command line.")
        return await asyncio.to_thread(import_bibtex, body.content,
                                       dry_run=bool(body.dry_run))

    @app.get("/api/papers")
    async def get_papers() -> list:
        from research_companion import store
        from research_companion.prompts import extraction_prompt_sha256

        papers = store.list_papers()
        failures = store.list_failures()
        draft_id = store.get_draft_paper_id()
        prompt_sha = extraction_prompt_sha256()

        return [
            _build_paper_summary(
                meta, failures=failures, draft_id=draft_id, prompt_sha=prompt_sha)
            for meta in papers
        ]

    # -----------------------------------------------------------------
    # GET /api/discover  (read-only topic search — feat/brainstorm-discover)
    # -----------------------------------------------------------------
    @app.get("/api/discover")
    async def get_discover(
        q: str = "",
        year_min: int | None = None,
        year_max: int | None = None,
        limit: int = 20,
        expand: int = 0,
        rank: str = "",
    ) -> dict:
        from research_companion import discover
        from research_companion.connectors.identity import alt_ids
        from research_companion.discover_rank import DEFAULT_RANK, rank_results

        query = (q or "").strip()
        limit = max(1, min(limit, 50))
        rank_mode = (rank or "").strip().lower() or DEFAULT_RANK
        expand_requested = bool(expand)

        if not query:
            return {"results": [], "queries_used": [], "expanded": expand_requested,
                    "rank": rank_mode}

        # `queries` is seeded before the try so the except handler can report
        # queries_used even if a failure happens before/during expansion.
        queries = [query]
        try:
            if expand_requested:
                resolved_llm = app.state.llm
                if resolved_llm is None:
                    resolved_llm = _resolve_llm(json_mode=True)
                queries = await asyncio.to_thread(discover.expand_query, query, llm=resolved_llm)

            all_results: list = []
            for one_query in queries:
                found = await asyncio.to_thread(
                    discover.search_topic_with_fallback,
                    one_query, limit=limit, year_min=year_min, year_max=year_max,
                )
                all_results.extend(found)

            # Dedup, the in-library check, and result-building all touch
            # fields (title/doi/arxiv_id/paper_id/...) coming straight from
            # third-party search results or on-disk metadata that was never
            # type-checked -- keep them inside the same never-500 guard as
            # the search/expand calls above.
            deduped = _dedup_discovered(all_results)
            library_ids = await asyncio.to_thread(_library_identity_ids)

            items = []
            for p in deduped:
                rec = {"doi": p.doi, "arxiv_id": p.arxiv_id, "pmid": p.pmid, "pmcid": p.pmcid}
                ids = alt_ids(rec)
                item = p.to_dict()
                item["in_library"] = bool(ids & library_ids)
                items.append(item)
            # Rank BEFORE truncating: the chosen ordering must decide which
            # papers survive the limit, not just how the first N are arranged.
            results = rank_results(items, rank_mode, queries=queries)[:limit]
        except Exception as exc:
            return {
                "results": [], "queries_used": queries, "expanded": expand_requested,
                "rank": rank_mode, "error": _discover_error_message(exc),
            }

        return {"results": results, "queries_used": queries,
                "expanded": expand_requested, "rank": rank_mode}

    # -----------------------------------------------------------------
    # POST /api/directions  (Research Directions -- Brainstorm 2b.
    # Synchronous/ephemeral like GET /api/discover, NOT a persisted job:
    # directions are a function of a free-text topic + transient 2a seeds,
    # which change every search, so there is no corpus-SHA cache to key on.)
    # -----------------------------------------------------------------
    @app.post("/api/directions")
    async def post_directions(body: _DirectionsBody) -> dict:
        from research_companion import directions as directions_mod
        from research_companion import store
        from research_companion.graph import load_graph
        from research_companion.prompts import extraction_prompt_sha256

        topic = (body.topic or "").strip()
        seeds = body.seeds if isinstance(body.seeds, list) else []

        def _library_papers() -> list:
            prompt_sha = extraction_prompt_sha256()
            out = []
            for meta in store.list_papers():
                ext = store.load_extraction(meta.paper_id, prompt_sha=prompt_sha)
                concepts = [c.get("name", "") for c in (ext or {}).get("concepts", []) if c.get("name")]
                out.append({
                    "paper_id": meta.paper_id, "title": meta.title, "year": meta.year,
                    "abstract": meta.abstract, "concepts": concepts,
                })
            return out

        try:
            resolved_llm = app.state.llm
            if resolved_llm is None:
                resolved_llm = _resolve_llm(json_mode=True)

            library_papers = await asyncio.to_thread(_library_papers)
            loaded_graph = await asyncio.to_thread(load_graph)
            gap_synthesis = await asyncio.to_thread(store.load_gap_synthesis)

            result = await asyncio.to_thread(
                directions_mod.synthesize_directions,
                topic, seeds,
                library_papers=library_papers,
                graph=loaded_graph,
                gap_synthesis=gap_synthesis,
                llm=resolved_llm,
            )
        except Exception as exc:
            return {"directions": [], "topic": topic, "grounding": None,
                    "error": f"Directions generation failed: {exc}"}

        # An LLM call/parse failure is swallowed inside synthesize_directions
        # (it never raises); surface it here as the same never-500 error shape
        # so a transient outage shows a retry banner, not a false "no ideas".
        llm_error = result.get("llm_error")
        if llm_error:
            return {"directions": [], "topic": result.get("topic", topic),
                    "grounding": result.get("grounding"),
                    "error": f"Directions generation failed: {llm_error}"}

        # `grounding` is what the suggestions were actually built from (real
        # counts from the prompt's own index) so the UI can show provenance
        # instead of presenting directions as if they came from nowhere.
        return {"directions": result.get("directions", []),
                "topic": result.get("topic", topic),
                "grounding": result.get("grounding")}

    # -----------------------------------------------------------------
    # POST /api/brief  (Brainstorm Brief -- grounded bullet outline. Read-only
    # compute like /api/directions: NOT guarded, NEVER 500. Returns
    # {ok, brief, error?}; the frontend persists the brief into the session.)
    # -----------------------------------------------------------------
    @app.post("/api/brief")
    async def post_brief(body: _BriefBody) -> dict:
        from research_companion import brief as brief_mod
        from research_companion import store
        from research_companion.prompts import extraction_prompt_sha256

        topic = (body.topic or "").strip()
        direction = body.direction if isinstance(body.direction, dict) else None
        wanted = {str(x) for x in (body.session_paper_ids or []) if x}

        def _session_papers() -> list:
            prompt_sha = extraction_prompt_sha256()
            draft_id = store.get_draft_paper_id()
            allp, scoped = [], []
            for meta in store.list_papers():
                if meta.paper_id == draft_id:
                    continue  # never ground the brief in the draft itself
                ext = store.load_extraction(meta.paper_id, prompt_sha=prompt_sha)
                concepts = [c.get("name", "") for c in (ext or {}).get("concepts", [])
                            if c.get("name")]
                rec = {"paper_id": meta.paper_id, "title": meta.title, "year": meta.year,
                       "abstract": meta.abstract, "concepts": concepts}
                allp.append(rec)
                if meta.paper_id in wanted:
                    scoped.append(rec)
            # Scope to this session's papers when the ids match; otherwise fall
            # back to the whole library (id-format drift must not empty the brief).
            return scoped if (wanted and scoped) else allp

        try:
            resolved_llm = app.state.llm
            if resolved_llm is None:
                resolved_llm = _resolve_llm(json_mode=True)
            session_papers = await asyncio.to_thread(_session_papers)
            result = await asyncio.to_thread(
                brief_mod.synthesize_brief,
                topic, session_papers,
                direction=direction,
                llm=resolved_llm,
            )
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "brief": None, "error": f"Brief generation failed: {exc}"}

        llm_error = result.get("llm_error")
        if llm_error:
            return {"ok": False, "brief": None,
                    "error": f"Brief generation failed: {llm_error}"}

        return {"ok": True, "brief": {
            "brief_id": result.get("brief_id"),
            "topic": result.get("topic", topic),
            "sections": result.get("sections", []),
        }}

    # -----------------------------------------------------------------
    # POST /api/novelty  (Novelty Gate -- Brainstorm 2c. Synchronous/ephemeral
    # like GET /api/discover and POST /api/directions: a novelty check is a
    # function of one direction's title+rationale, not a persisted job.)
    # -----------------------------------------------------------------
    @app.post("/api/novelty")
    async def post_novelty(body: _NoveltyBody) -> dict:
        from research_companion import novelty_check

        title = body.title or ""
        rationale = body.rationale or ""

        try:
            resolved_llm = app.state.llm
            if resolved_llm is None:
                resolved_llm = _resolve_llm(json_mode=True)

            result = await asyncio.to_thread(
                novelty_check.check_novelty,
                title, rationale,
                year_min=body.year_min, year_max=body.year_max,
                llm=resolved_llm,
            )
        except Exception as exc:
            return {"verdict": None, "prior_works": [], "error": f"Novelty check failed: {exc}"}

        # An LLM call/parse failure is swallowed inside check_novelty (it
        # never raises); surface it here as the same never-500 error shape
        # so a transient outage shows a retry banner, not a false verdict.
        llm_error = result.get("llm_error")
        if llm_error:
            return {"verdict": None, "prior_works": [], "error": f"Novelty check failed: {llm_error}"}

        return {
            "verdict": result.get("verdict"),
            "confidence": result.get("confidence", 0.0),
            "rationale": result.get("rationale", ""),
            "closest_prior": result.get("closest_prior", []),
            "prior_works": result.get("prior_works", []),
            "query": result.get("query", ""),
        }

    # -----------------------------------------------------------------
    # POST /api/directions/draft  ("Draft this direction" -- Brainstorm 2d.
    # MUTATING + guarded, unlike POST /api/directions/POST /api/novelty:
    # this creates a real draft in the active research. Atomic-on-success:
    # the draft is created ONLY after scaffold.generate_outline succeeds --
    # an LLM/parse failure returns a friendly 200 {"ok": False, "error"} and
    # creates NOTHING (never a raw 500, never a half-made draft).
    # -----------------------------------------------------------------
    @app.post("/api/directions/draft", dependencies=[Depends(require_active_workspace)])
    async def post_directions_draft(body: _ScaffoldBody) -> dict:
        from research_companion import scaffold, store

        direction = {
            "title": body.title or "",
            "rationale": body.rationale or "",
            "direction_type": body.direction_type or "",
            "citations": body.citations if isinstance(body.citations, list) else [],
        }

        try:
            resolved_llm = app.state.llm
            if resolved_llm is None:
                resolved_llm = _resolve_llm(json_mode=True)

            outline = await asyncio.to_thread(
                scaffold.generate_outline, direction, llm=resolved_llm,
            )

            if outline.get("llm_error") or not outline.get("sections"):
                error = outline.get("llm_error") or "The model returned an empty outline."
                return {"ok": False, "error": f"Draft scaffold failed: {error}"}

            paper_id = await asyncio.to_thread(
                scaffold.create_draft_from_direction, direction, outline,
            )

            replaced = store.get_draft_paper_id() not in (None, paper_id)
            await _apply_draft(paper_id)
        except Exception as exc:
            return {"ok": False, "error": f"Draft scaffold failed: {exc}"}

        return {
            "ok": True,
            "paper_id": paper_id,
            "draft_paper_id": paper_id,
            "section_count": len(outline.get("sections", [])),
            "replaced_draft": replaced,
        }

    # -----------------------------------------------------------------
    # GET/PUT /api/brainstorm/session — persist the Brainstorm tab per research
    # so it survives revisits/reloads (was in-memory only). GET is read-only
    # and unguarded (returns {session: null} when nothing saved / no research);
    # PUT is MUTATING and guarded. Both never-500.
    # -----------------------------------------------------------------
    @app.get("/api/brainstorm/session")
    async def get_brainstorm_session() -> dict:
        from research_companion import store
        try:
            session = await asyncio.to_thread(store.load_brainstorm_session)
        except Exception:  # noqa: BLE001
            session = None
        return {"session": session}

    @app.put("/api/brainstorm/session",
             dependencies=[Depends(require_active_workspace)])
    async def put_brainstorm_session(body: _BrainstormSessionBody) -> dict:
        from research_companion import store
        session = body.session if isinstance(body.session, dict) else {}
        try:
            saved = await asyncio.to_thread(store.save_brainstorm_session, session)
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"Could not save session: {exc}"}
        return {"ok": saved is not None}

    # -----------------------------------------------------------------
    # POST /api/papers  (add a paper)
    # -----------------------------------------------------------------
    async def _announce_start(job_id: str, kind: str, label: str, target: str = "") -> None:
        from research_companion.agents.events import JobStarted
        with suppress(Exception):
            await bus.publish(JobStarted(job_id=job_id, kind=kind, label=label, target=target))

    async def _announce_finish(job_id: str, kind: str) -> None:
        from research_companion.agents.events import JobFinished
        with suppress(Exception):
            status = app.state.jobs.get(job_id, {}).get("status", "done")
            await bus.publish(JobFinished(job_id=job_id, kind=kind, status=status))

    def _queue_add_paper(target: str) -> str:
        """Create an add-paper job — shared by the endpoint and citation auto-add."""
        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        label = f"Downloading {target}"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "add",
                                  "label": label, "target": target}

        # Built only once a slot is free: a coroutine created now and left
        # queued behind the limit would never be awaited if the server stops.
        def _make_coro():
            if app.state.add_paper_override is not None:
                return app.state.add_paper_override(target, bus)
            return _add_paper_task(
                target,
                bus,
                pipeline_overrides=app.state.pipeline_overrides,
            )

        async def _run():
            await _announce_start(job_id, "add", label, target)
            try:
                # Wait for a slot. The job is already announced, so it shows as
                # in progress while it queues behind the ones ahead of it.
                async with app.state.ingest_slots:
                    await _make_coro()
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "add",
                                          "label": label, "target": target}
            except Exception as exc:
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc), "kind": "add",
                                          "label": label, "target": target}
                # A failed add otherwise left no trace anywhere once the toast
                # faded: no library entry, no failure record, nothing to
                # retry. Record it. When the exception itself carries a real
                # Acquisition (an actual acquire() attempt was made), use it;
                # otherwise this add failed before any PDF acquisition was
                # ever attempted (bad id, no metadata) -- NOT_ATTEMPTED says
                # exactly that.
                from research_companion import store
                from research_companion.acquire import AcquireReason, Acquisition
                acq = getattr(exc, "acquisition", None)
                if acq is None:
                    acq = Acquisition(False, AcquireReason.NOT_ATTEMPTED)
                store.record_failure(target, {
                    "stage": "add", "error": str(exc), "acquisition": acq.to_dict(),
                })
            finally:
                await _announce_finish(job_id, "add")
                # add_paper stores metadata BEFORE the pipeline runs, so even a
                # failed pipeline can have changed the library — always refresh.
                _schedule_coverage_refresh()

        asyncio.create_task(_run())
        return job_id

    @app.post("/api/papers", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def add_paper(body: _AddPaperBody) -> dict:
        target = body.target.strip() if body.target else ""
        if not target:
            raise HTTPException(status_code=400, detail="target is required and must not be empty")
        return {"job_id": _queue_add_paper(target)}

    # -----------------------------------------------------------------
    # POST /api/papers/upload  (raw PDF body — the browser file-picker path)
    # Registered before the {paper_id:path} routes so "upload" is never
    # captured as a paper id.
    # -----------------------------------------------------------------
    @app.post("/api/papers/upload", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def upload_paper(request: Request, filename: str = "",
                           set_draft: bool = False) -> Any:
        from research_companion import fetch, store

        # CSRF defense: require a non-"simple" content type so a cross-origin POST
        # is forced through a CORS preflight (which this server does not answer),
        # blocking silent uploads from an arbitrary web page the user visits.
        ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if ctype not in ("application/pdf", "application/octet-stream"):
            raise HTTPException(status_code=415,
                                detail="upload must be application/pdf")

        # Cheap pre-check before buffering the body
        try:
            declared = int(request.headers.get("content-length", "0"))
        except ValueError:
            declared = 0
        if declared > _MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413,
                                detail="PDF exceeds the 50 MB upload limit")

        body = await request.body()
        if not body:
            raise HTTPException(status_code=400, detail="upload body is empty")
        if len(body) > _MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413,
                                detail="PDF exceeds the 50 MB upload limit")
        if not body.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=400,
                detail="file does not look like a PDF (missing %PDF- header)")

        # Title from the (sanitized) client filename; never trust directories
        safe = Path(filename).name if filename else ""
        stem = safe[:-4] if safe.lower().endswith(".pdf") else safe
        title = (stem.strip() or "Uploaded PDF")[:120]

        # Duplicate: same content OR same arXiv id/DOI already in the library
        # (across id namespaces — e.g. this PDF is a copy of an arXiv paper).
        existing_id = store.find_existing_paper_for(body, filename=safe)
        if existing_id is not None:
            if set_draft:
                await _apply_draft(existing_id)
            return JSONResponse(status_code=200, content={
                "job_id": None, "paper_id": existing_id,
                "duplicate": True, "draft_set": set_draft,
            })

        meta = await asyncio.to_thread(
            fetch.add_local_pdf_bytes, body,
            source=f"upload://{safe or store.make_local_id(body)}", title=title,
        )
        # Metadata exists on disk now, so the draft can be set before the
        # background pipeline runs — no race by construction.
        if set_draft:
            await _apply_draft(meta.paper_id)

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        up_label = f"Ingesting {safe or meta.paper_id}"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "add",
                                  "label": up_label, "target": ""}

        if app.state.upload_override is not None:
            coro = app.state.upload_override(meta, bus)
        else:
            coro = _upload_paper_task(
                meta,
                bus,
                pipeline_overrides=app.state.pipeline_overrides,
            )

        async def _run_upload():
            await _announce_start(job_id, "add", up_label)
            try:
                await coro
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "add",
                                          "label": up_label, "target": ""}
                _schedule_coverage_refresh()
            except Exception as exc:
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc), "kind": "add",
                                          "label": up_label, "target": ""}
            finally:
                await _announce_finish(job_id, "add")

        asyncio.create_task(_run_upload())
        return {"job_id": job_id, "paper_id": meta.paper_id,
                "duplicate": False, "draft_set": set_draft}

    # -----------------------------------------------------------------
    # POST /api/papers/{id}/retry
    # -----------------------------------------------------------------
    @app.post("/api/papers/{paper_id:path}/retry", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def retry_paper(paper_id: str) -> dict:
        from research_companion import store

        failures = store.list_failures()
        # Find a failure matching this paper_id
        matched_key = None
        for key, info in failures.items():
            if key == paper_id or info.get("paper_id") == paper_id:
                matched_key = key
                break

        if matched_key is None:
            raise HTTPException(status_code=404, detail=f"No failure record for {paper_id!r}")

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        retry_label = f"Retrying {paper_id}"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "retry",
                                  "label": retry_label, "target": ""}

        if app.state.retry_override is not None:
            coro = app.state.retry_override(matched_key, paper_id, bus)
        else:
            coro = _retry_paper_task(
                matched_key,
                paper_id,
                bus,
                pipeline_overrides=app.state.pipeline_overrides,
            )

        async def _run():
            await _announce_start(job_id, "retry", retry_label)
            try:
                await coro
                # clear_failure only on success — failure entry kept/updated on error.
                # Pass paper_id so stale entries recorded under a different key
                # (e.g. an earlier folder-path attempt) are cleared too.
                store.clear_failure(matched_key, paper_id=paper_id)
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "retry",
                                          "label": retry_label, "target": ""}
                _schedule_coverage_refresh()
            except Exception as exc:
                # Do NOT clear_failure — keep the failure record so the user can see it
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc), "kind": "retry",
                                          "label": retry_label, "target": ""}
            finally:
                await _announce_finish(job_id, "retry")

        asyncio.create_task(_run())
        return {"job_id": job_id}

    # -----------------------------------------------------------------
    # find-pdf: locate an open-access PDF for a paper whose ingest failed
    # because no PDF was available, via the same acquire() chain add_doi/
    # add_s2/add_arxiv use.
    #
    # A "miss" (acquire() found nothing usable) is a COMPLETED search, not a
    # failed job -- the candidate links (derived from the Acquisition's
    # attempted URLs) are persisted onto the failure record via
    # store.record_failure (a read-modify-write that preserves the original
    # error/stage/paper_id) and an IngestFailed event is published so the
    # Library card re-renders with them. A hit downloads the PDF, saves it,
    # and re-runs the SAME retry-flow job (_retry_paper_task) the /retry
    # endpoint uses -- no separate ingest pipeline is implemented here.
    # -----------------------------------------------------------------
    async def _find_pdf_for_failure(matched_key: str, paper_id: str) -> None:
        """Locate an OA PDF for one failed paper; on success save it and re-run
        the ingest pipeline (the retry task expects the PDF on disk); on miss
        persist the located links into the failure record and publish the
        failure event so the library card re-renders with them."""
        from research_companion import store
        from research_companion.acquire import acquire
        from research_companion.agents.events import IngestFailed

        meta = store.PaperMetadata.load(paper_id)
        if meta is None:
            raise RuntimeError(f"no metadata for {paper_id!r}")

        pdf_bytes, acq = await asyncio.to_thread(acquire, meta)

        if pdf_bytes is None:
            oa_links = [
                {"label": a.host_class.value.title(), "url": a.url}
                for a in acq.attempts if a.url
            ]
            # oa_locator.locate_pdf used to unconditionally append these two
            # fallback links (a DOI page and a Google Scholar search) after
            # whatever the providers found -- exactly the manual-search
            # escape hatch a user needs most on the misses with NO attempts
            # to derive links from (NO_LOCATION_FOUND, NOT_ATTEMPTED).
            # Restore them here, deduplicated by URL, appended after any
            # attempt-derived links.
            seen_urls = {link["url"] for link in oa_links}

            def _add_fallback_link(label: str, url: str | None) -> None:
                if url and url not in seen_urls:
                    oa_links.append({"label": label, "url": url})
                    seen_urls.add(url)

            if paper_id.startswith("doi:"):
                _add_fallback_link(
                    "DOI page", f"https://doi.org/{paper_id[len('doi:'):]}")
            title = (meta.title or "").strip()
            if title:
                from urllib.parse import quote_plus
                _add_fallback_link(
                    "Google Scholar",
                    f"https://scholar.google.com/scholar?q={quote_plus(title)}")

            failures = store.list_failures()
            info = dict(failures.get(matched_key) or {})
            info["oa_links"] = oa_links
            info["acquisition"] = acq.to_dict()
            info.setdefault("paper_id", paper_id)
            store.record_failure(matched_key, info)
            await bus.publish(IngestFailed(
                path=matched_key, stage="find-pdf",
                error=info.get("error") or "no open-access PDF found",
                paper_id=paper_id,
            ))
            raise _FindPdfMiss(len(oa_links))

        # _retry_paper_task's first arg is passed straight to
        # fetch.add_local_pdf, which requires an EXISTING filesystem path --
        # matched_key is the failure-record key (often a DOI/target string or
        # a stale path, exactly why the paper failed in the first place) and
        # must NOT be used here. Mirror upload_paper_pdf (~line 1015): save
        # the bytes first and pass the resulting on-disk path.
        pdf_path = await asyncio.to_thread(store.save_pdf, paper_id, pdf_bytes)
        await _retry_paper_task(str(pdf_path), paper_id, bus,
                                pipeline_overrides=app.state.pipeline_overrides)

    # -----------------------------------------------------------------
    # POST /api/papers/find-pdfs  (batch sweep — registered before the
    # {paper_id:path} routes so "find-pdfs" is never captured as a paper id,
    # mirroring how POST /api/papers/upload is registered before them)
    # -----------------------------------------------------------------
    @app.post("/api/papers/find-pdfs", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def find_all_pdfs() -> Any:
        from research_companion import store

        if app.state.find_pdf_sweep_running:
            raise HTTPException(status_code=409,
                                detail="a find-pdfs sweep is already running")

        failures = store.list_failures()
        targets: list[tuple[str, str]] = []
        for key, info in failures.items():
            if not human_can_help(info, key):
                continue
            targets.append((key, info.get("paper_id") or key))

        if not targets:
            return JSONResponse(status_code=200, content={"count": 0})

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        label = f"Finding PDFs for {len(targets)} papers"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "find-pdf",
                                  "label": label, "target": ""}
        # Set synchronously (before the background task starts) so an
        # immediate second POST is guaranteed to see it and 409.
        app.state.find_pdf_sweep_running = True

        async def _run() -> None:
            try:
                # Inside the try (unlike the pre-existing add/retry/upload
                # endpoints) so a raise here can't wedge the job at "running"
                # forever -- the finally below always clears
                # find_pdf_sweep_running and announces the finish either way.
                await _announce_start(job_id, "find-pdf", label)
                for idx, (key, pid) in enumerate(targets):
                    try:
                        if app.state.find_pdf_override is not None:
                            await app.state.find_pdf_override(key, pid, bus)
                        else:
                            await _find_pdf_for_failure(key, pid)
                        # Success (a PDF was found and re-ingested) -- clear
                        # the failure the same way the single-paper endpoint
                        # does. A miss raises (handled below) so this line
                        # only runs on an actual hit.
                        store.clear_failure(key, paper_id=pid)
                    except Exception:
                        # One paper's miss/error must not stop the sweep --
                        # _find_pdf_for_failure already persisted whatever
                        # there was to persist (oa_links on miss, or nothing
                        # further to do on a genuine error).
                        pass
                    if idx < len(targets) - 1:
                        await asyncio.sleep(1.0)
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "find-pdf",
                                          "label": label, "target": ""}
                _schedule_coverage_refresh()
            finally:
                # MUST run even if something above raises unexpectedly --
                # otherwise the sweep flag is stuck True forever and every
                # future batch request 409s.
                app.state.find_pdf_sweep_running = False
                await _announce_finish(job_id, "find-pdf")

        asyncio.create_task(_run())
        return {"job_id": job_id, "count": len(targets)}

    # -----------------------------------------------------------------
    # Zotero import (read-only, through Zotero's local API)
    #   GET  /api/zotero/status       is Zotero reachable, and is its API on?
    #   GET  /api/zotero/collections  the user's collections
    #   POST /api/zotero/import       background job; dry_run previews only
    # The GETs only read the user's own Zotero on this machine; nothing there
    # changes state or spends money, so they need no workspace.
    # -----------------------------------------------------------------
    @app.get("/api/zotero/status")
    async def zotero_status() -> dict:
        from research_companion.interop import zotero
        return await asyncio.to_thread(zotero.check)

    @app.get("/api/zotero/collections")
    async def zotero_collections() -> Any:
        from research_companion.interop import zotero
        try:
            cols = await asyncio.to_thread(zotero.list_collections)
        except zotero.ZoteroError as exc:
            return JSONResponse(status_code=503, content={"detail": str(exc)})
        return {"collections": cols}

    @app.post("/api/zotero/import", status_code=202,
              dependencies=[Depends(require_active_workspace)])
    async def zotero_import(body: _ZoteroImportBody) -> dict:
        from research_companion.interop import zotero

        if any(info.get("status") == "running" and info.get("kind") == "zotero-import"
               for info in app.state.jobs.values()):
            raise HTTPException(status_code=409,
                                detail="A Zotero import is already running")
        status = await asyncio.to_thread(zotero.check)
        if not status.get("ok"):
            raise HTTPException(status_code=503, detail=status.get("message"))
        collection = (body.collection_key or "").strip() or None
        dry_run = bool(body.dry_run)

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        label = "Previewing Zotero import" if dry_run else "Importing from Zotero"
        job = {"status": "running", "detail": None, "kind": "zotero-import",
               "label": label, "target": collection or "", "dry_run": dry_run,
               "progress": {"done": 0, "total": 0}, "report": None}
        app.state.jobs[job_id] = job

        def _progress(done: int, total: int, _row: dict) -> None:
            job["progress"] = {"done": done, "total": total}

        def _work() -> dict:
            items = zotero.list_items(collection)
            job["progress"] = {"done": 0, "total": len(items)}
            # Sequential: each DOI/arXiv add goes through the throttled
            # acquisition chain. Nothing is parsed or analysed here, so the
            # ingest slots (which bound parsing) are not held.
            return zotero.import_items(items, dry_run=dry_run, progress=_progress)

        async def _run() -> None:
            await _announce_start(job_id, "zotero-import", label, collection or "")
            try:
                report = await asyncio.to_thread(_work)
                job.update({"status": "done", "report": report})
            except Exception as exc:  # noqa: BLE001 -- reported on the job
                job.update({"status": "failed", "detail": str(exc)})
            finally:
                await _announce_finish(job_id, "zotero-import")
                if not dry_run:
                    # The refresh the other add paths trigger: new papers can
                    # change which of the draft's citations are in the library.
                    _schedule_coverage_refresh()

        asyncio.create_task(_run())
        return {"job_id": job_id, "dry_run": dry_run}

    # -----------------------------------------------------------------
    # POST /api/papers/{id}/find-pdf
    # -----------------------------------------------------------------
    @app.post("/api/papers/{paper_id:path}/find-pdf", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def find_pdf(paper_id: str) -> dict:
        from research_companion import store

        failures = store.list_failures()
        matched_key = None
        matched_info: dict = {}
        for key, info in failures.items():
            if key == paper_id or info.get("paper_id") == paper_id:
                matched_key = key
                matched_info = info
                break

        if matched_key is None:
            raise HTTPException(status_code=404, detail=f"No failure record for {paper_id!r}")

        if not human_can_help(matched_info, paper_id):
            raise HTTPException(status_code=409,
                                detail="failure is not a missing-PDF failure")

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        label = f"Finding PDF for {paper_id}"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "find-pdf",
                                  "label": label, "target": ""}

        if app.state.find_pdf_override is not None:
            coro = app.state.find_pdf_override(matched_key, paper_id, bus)
        else:
            coro = _find_pdf_for_failure(matched_key, paper_id)

        async def _run() -> None:
            try:
                # Inside the try (unlike the pre-existing add/retry/upload
                # endpoints) so a raise here can't wedge the job at "running"
                # forever -- it now falls through to the "except Exception"
                # below, which marks the job "failed", and the finally still
                # announces the finish either way.
                await _announce_start(job_id, "find-pdf", label)
                await coro
                # Success (a downloadable PDF was found and re-ingested) --
                # clear the failure the same way /retry does.
                store.clear_failure(matched_key, paper_id=paper_id)
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "find-pdf",
                                          "label": label, "target": ""}
                _schedule_coverage_refresh()
            except _FindPdfMiss as miss:
                # A miss is a completed search, not a failed job -- the
                # failure record (with oa_links) was already persisted by
                # _find_pdf_for_failure; do NOT clear it.
                app.state.jobs[job_id] = {
                    "status": "done",
                    "detail": f"no open-access PDF found ({miss.link_count} links)",
                    "kind": "find-pdf", "label": label, "target": "",
                }
            except Exception as exc:
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc), "kind": "find-pdf",
                                          "label": label, "target": ""}
            finally:
                await _announce_finish(job_id, "find-pdf")

        asyncio.create_task(_run())
        return {"job_id": job_id}

    # -----------------------------------------------------------------
    # POST /api/acquire/arm, /disarm, GET /status, GET /queue
    #
    # Arms/disarms/reads the click-to-download watcher (Task 9's ArmedWatcher)
    # for the case where a paper cannot be fetched automatically -- a bot
    # filter refuses even an open-access download, or the paper is paywalled
    # and only the user's own institutional access can get it. The user
    # clicks through to the publisher in their own browser; this watcher
    # catches the PDF they save and matches it to the right paper.
    # -----------------------------------------------------------------
    def _acquirable_failures() -> list[dict]:
        """Every recorded failure a person can help with, as
        {paper_id, title, acquisition}. `human_can_help` is computed once, in
        Python (Acquisition.human_can_help) -- this calls the SAME
        acquire.policy.human_can_help that find-pdf, the sweep and the CLI
        `acquire --list/--all` call, so there is exactly one rule for queue
        membership. Requiring a stored `acquisition` dict here instead was
        drift: it made this endpoint and the Needs-you chip stricter than
        every other surface claiming the same thing, and put every record
        written before acquisitions were attached on the wrong side of it.
        (The row itself still needs an acquisition to render -- queueRowModel
        demands one -- and `stored_acquisition` supplies it from the paper's
        own last_acquisition when the record has none.) The `acquisition`
        dict returned here is run through `_enrich_acquisition` -- the SAME
        helper _build_paper_summary uses -- so GET /api/acquire/queue carries
        headline/detail identically to GET /api/papers rather than a consumer
        having to recompute them. Doubles as the `queued` list the watcher
        matches a downloaded file against (extra keys are simply ignored by
        watcher._queued_id / _queued_title)."""
        from research_companion import store

        out: list[dict] = []
        for key, info in store.list_failures().items():
            if not isinstance(info, dict):
                continue
            if not human_can_help(info, key):
                continue
            acquisition = stored_acquisition(info, key)
            paper_id = info.get("paper_id") or key
            meta = store.PaperMetadata.load(paper_id)
            out.append({
                "paper_id": paper_id,
                "title": meta.title if meta is not None else "",
                "acquisition": _enrich_acquisition(acquisition),
            })
        return out

    @app.post("/api/acquire/arm")
    async def acquire_arm(body: _AcquireArmBody) -> dict:
        # Clamp the UPPER bound only -- a caller must not be able to arm an
        # unbounded watcher no matter what ttl it sends. A non-positive ttl
        # is deliberately NOT clamped to some minimum: it is passed straight
        # through to arm(), which makes the watcher expire immediately, and
        # the response below reports that honestly (armed reads real state,
        # never a literal) rather than claiming "armed: true" for a watcher
        # that is already expired.
        ttl = min(int(body.ttl), 3600)
        directory = _resolve_downloads_dir()
        if directory is None or not directory.is_dir():
            # 7.5: the watcher is an accelerant, never a dependency. Refusing
            # here costs the user the convenience and nothing else -- the
            # Upload PDF button on the card still does the job -- whereas
            # arming against a guessed directory reads files the user never
            # pointed us at.
            raise HTTPException(
                status_code=409,
                detail=("No downloads folder is set, so there is nowhere to "
                        "watch. Set one in Settings → Downloads folder, then "
                        "try again — or just use Upload PDF on the paper."))
        app.state.watcher.directory = directory
        app.state.watcher.arm(body.paper_ids, ttl=ttl, queued=_acquirable_failures())
        return {
            "armed": app.state.watcher.is_armed,
            "seconds_left": app.state.watcher.seconds_left,
            "paper_ids": sorted(app.state.watcher.armed_paper_ids),
        }

    @app.post("/api/acquire/disarm")
    async def acquire_disarm() -> dict:
        app.state.watcher.disarm()
        return {"armed": app.state.watcher.is_armed}

    async def _reingest_caught_pdf(pdf_path: str, paper_id: str) -> str:
        """Re-run the SAME retry-flow job POST /api/papers/{id}/retry (and
        upload_paper_pdf, and _find_pdf_for_failure) uses -- no second
        re-ingest path implemented here. Runs as its own background task
        (mirrors _run() in every other job-kicking endpoint in this file) so
        GET /api/acquire/status -- polled continuously to render the arming
        countdown -- returns immediately rather than blocking on a full
        pipeline run. Returns the job_id so the caller (and callers' tests)
        can track completion via GET /api/jobs/{id}."""
        from research_companion import store

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        retry_label = f"Retrying {paper_id}"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "retry",
                                  "label": retry_label, "target": ""}

        if app.state.retry_override is not None:
            coro = app.state.retry_override(pdf_path, paper_id, bus)
        else:
            coro = _retry_paper_task(
                pdf_path, paper_id, bus,
                pipeline_overrides=app.state.pipeline_overrides,
            )

        async def _run() -> None:
            await _announce_start(job_id, "retry", retry_label)
            try:
                await coro
                # clear_failure only on success -- failure entry kept/updated
                # on error, same care /retry and upload_paper_pdf take.
                store.clear_failure(pdf_path, paper_id=paper_id)
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "retry",
                                          "label": retry_label, "target": ""}
                _schedule_coverage_refresh()
            except Exception as exc:
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc), "kind": "retry",
                                          "label": retry_label, "target": ""}
            finally:
                await _announce_finish(job_id, "retry")

        asyncio.create_task(_run())
        return job_id

    @app.get("/api/acquire/status")
    async def acquire_status() -> dict:
        """Polls the click-to-download watcher before answering -- the UI
        already polls this endpoint to render the arming countdown, so it is
        the natural tick for ArmedWatcher.poll() (Task 9 built the watcher;
        nothing called poll() anywhere until this). A caught file that
        matched a queued paper is saved against it and re-ingested via the
        SAME retry-flow job every other "a PDF showed up for this paper"
        endpoint uses; a caught file that matched nothing is reported by
        filename ONLY -- per the watcher's own privacy invariant, it is never
        read again, moved, copied, or deleted by this handler.

        Per-file work is wrapped so one bad (vanished/unreadable) file is
        skipped, not fatal -- this endpoint is polled continuously and must
        never start throwing over a single stale catch. But "skipped" must
        not mean "lost": poll() already marked that path claimed before
        returning it, so without watcher.release() it would never be
        offered again for the rest of the arming window, silently -- the
        user would sit watching a countdown that never picks up the very
        download that triggered this. release() undoes the claim so the
        next tick retries it (self-limiting: it stops once the window
        expires), and the failure is reported in `unreadable` rather than
        going quiet -- ordinary, transient causes (still being flushed by
        the browser, momentarily locked by an antivirus scan on Windows,
        this project's primary platform) are exactly what a retry-next-tick
        recovers from.
        """
        from research_companion import store

        matched: list[dict] = []
        unmatched: list[str] = []
        unreadable: list[dict] = []
        for path, paper_id in app.state.watcher.poll():
            if paper_id is None:
                unmatched.append(path.name)
                continue
            try:
                pdf_bytes = await asyncio.to_thread(path.read_bytes)
                pdf_path = await asyncio.to_thread(store.save_pdf, paper_id, pdf_bytes)
            except OSError as exc:
                # Vanished or unreadable between the watcher confirming it and
                # this handler getting to it -- don't fail the request, and
                # don't let it block the other catches in this poll. Release
                # the claim so a later tick (still within the arming window)
                # gets a fresh look at it instead of losing it for good, and
                # say so in the response rather than going silent.
                app.state.watcher.release(path)
                unreadable.append({"filename": path.name, "error": type(exc).__name__})
                continue

            job_id = await _reingest_caught_pdf(str(pdf_path), paper_id)
            matched.append({"paper_id": paper_id, "filename": path.name, "job_id": job_id})

        return {
            "armed": app.state.watcher.is_armed,
            "seconds_left": app.state.watcher.seconds_left,
            "paper_ids": sorted(app.state.watcher.armed_paper_ids),
            "matched": matched,
            "unmatched": unmatched,
            "unreadable": unreadable,
        }

    @app.get("/api/acquire/queue")
    async def acquire_queue() -> dict:
        return {"papers": _acquirable_failures()}

    # -----------------------------------------------------------------
    # POST /api/papers/{id}/pdf
    # Upload a replacement PDF for an EXISTING paper (the "no PDF on disk" /
    # "PDF not found" Library hint) and kick the SAME retry-flow re-ingest as
    # POST /api/papers/{id}/retry — no separate pipeline is implemented here.
    #
    # Invariant enforced server-side (not just by the client UI): this only
    # ever replaces a PDF the paper NEEDS — i.e. it has no PDF on disk yet,
    # OR it has a failure record (a failed re-ingest, possibly from a corrupt
    # PDF, is always re-uploadable). A healthy paper that already has a PDF
    # and no failure record is rejected with 409 so a stray/careless request
    # can't silently overwrite good text/analysis.
    #
    # Raw-body upload, same CSRF/size/magic-byte checks as
    # POST /api/papers/upload (see there for the full rationale): a "simple"
    # cross-origin content type is rejected so a hostile page cannot silently
    # POST bytes to this endpoint without a CORS preflight this server never
    # answers.
    # -----------------------------------------------------------------
    @app.post("/api/papers/{paper_id:path}/pdf", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def upload_paper_pdf(paper_id: str, request: Request) -> dict:
        from research_companion import store

        meta = await asyncio.to_thread(store.PaperMetadata.load, paper_id)
        if meta is None:
            raise HTTPException(status_code=404, detail=f"Paper not found: {paper_id!r}")

        existing_pdf = await asyncio.to_thread(store.pdf_path, paper_id)
        if existing_pdf is not None:
            failures = await asyncio.to_thread(store.list_failures)
            has_failure = any(
                key == paper_id or info.get("paper_id") == paper_id
                for key, info in failures.items()
            )
            if not has_failure:
                raise HTTPException(
                    status_code=409,
                    detail="paper already has a PDF — remove it first or use retry")

        ctype = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if ctype not in ("application/pdf", "application/octet-stream"):
            raise HTTPException(status_code=415,
                                detail="upload must be application/pdf")

        try:
            declared = int(request.headers.get("content-length", "0"))
        except ValueError:
            declared = 0
        if declared > _MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413,
                                detail="PDF exceeds the 50 MB upload limit")

        body = await request.body()
        if not body:
            raise HTTPException(status_code=400, detail="upload body is empty")
        if len(body) > _MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413,
                                detail="PDF exceeds the 50 MB upload limit")
        if not body.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=400,
                detail="file does not look like a PDF (missing %PDF- header)")

        pdf_path = await asyncio.to_thread(store.save_pdf, paper_id, body)
        path_str = str(pdf_path)

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        retry_label = f"Retrying {paper_id}"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "retry",
                                  "label": retry_label, "target": ""}

        if app.state.retry_override is not None:
            coro = app.state.retry_override(path_str, paper_id, bus)
        else:
            coro = _retry_paper_task(
                path_str,
                paper_id,
                bus,
                pipeline_overrides=app.state.pipeline_overrides,
            )

        async def _run():
            await _announce_start(job_id, "retry", retry_label)
            try:
                await coro
                # Same clear_failure semantics as /retry: drop the entry keyed
                # by the just-saved pdf path AND any stale entry recorded
                # under a different key for this paper_id (e.g. the original
                # "no PDF on disk" record from the first ingest attempt).
                store.clear_failure(path_str, paper_id=paper_id)
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "retry",
                                          "label": retry_label, "target": ""}
                _schedule_coverage_refresh()
            except Exception as exc:
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc), "kind": "retry",
                                          "label": retry_label, "target": ""}
            finally:
                await _announce_finish(job_id, "retry")

        asyncio.create_task(_run())
        return {"job_id": job_id, "paper_id": paper_id}

    # -----------------------------------------------------------------
    # DELETE /api/papers/{id}
    # -----------------------------------------------------------------
    @app.delete("/api/papers/{paper_id:path}", dependencies=[Depends(require_active_workspace)])
    async def delete_paper(paper_id: str) -> dict:
        from research_companion import store
        from research_companion.graph import build_graph, save_graph

        removed = await asyncio.to_thread(store.remove_paper, paper_id)
        if not removed:
            raise HTTPException(status_code=404, detail=f"Paper not found: {paper_id!r}")

        # Clear a stale draft pointer before the coverage refresh reads it
        draft_cleared = False
        if store.get_draft_paper_id() == paper_id:
            await asyncio.to_thread(store.set_draft_paper_id, None)
            draft_cleared = True

        # Rebuild and save graph
        try:
            G = await asyncio.to_thread(build_graph)
            await asyncio.to_thread(save_graph, G)
        except Exception:
            pass  # Non-fatal; graph rebuild failure doesn't undo removal

        _schedule_coverage_refresh()
        return {"removed": True, "draft_cleared": draft_cleared}

    # -----------------------------------------------------------------
    # PATCH /api/papers/{id}  (manual title/authors/year edit)
    # -----------------------------------------------------------------
    @app.patch("/api/papers/{paper_id:path}", dependencies=[Depends(require_active_workspace)])
    async def patch_paper(paper_id: str, body: _PatchPaperBody) -> dict:
        from research_companion import store
        from research_companion.prompts import extraction_prompt_sha256

        # Load first so unknown ids 404 (mirrors DELETE + the view PATCH).
        existing = await asyncio.to_thread(store.PaperMetadata.load, paper_id)
        if existing is None:
            raise HTTPException(status_code=404, detail=f"Paper not found: {paper_id!r}")

        # Forward only fields the client actually sent (pydantic v2/v1 compat),
        # passing None through so a sent-but-null field clears (year). The store
        # sentinel distinguishes "omitted" from "explicit None".
        try:
            provided = body.model_fields_set
        except AttributeError:
            provided = body.__fields_set__  # type: ignore[attr-defined]

        kwargs: dict = {}
        if "title" in provided:
            kwargs["title"] = body.title
        if "authors" in provided:
            kwargs["authors"] = body.authors
        if "year" in provided:
            year = body.year
            if year is not None and not (1900 <= year <= 2100):
                raise HTTPException(
                    status_code=422, detail="year must be between 1900 and 2100")
            kwargs["year"] = year

        meta = await asyncio.to_thread(store.update_paper_metadata, paper_id, **kwargs)
        if meta is None:  # concurrent delete between the load and the write
            raise HTTPException(status_code=404, detail=f"Paper not found: {paper_id!r}")

        # Edited authors/year can flip citation-coverage matches; also nudges
        # clients to refresh the library (DELETE relies on the same refetch).
        _schedule_coverage_refresh()

        return _build_paper_summary(
            meta,
            failures=store.list_failures(),
            draft_id=store.get_draft_paper_id(),
            prompt_sha=extraction_prompt_sha256(),
        )

    # -----------------------------------------------------------------
    # GET /api/draft
    # -----------------------------------------------------------------
    @app.get("/api/draft")
    async def get_draft() -> dict:
        from research_companion import store
        return {"draft_paper_id": store.get_draft_paper_id()}

    # -----------------------------------------------------------------
    # POST /api/draft
    # -----------------------------------------------------------------
    async def _recompute_coverage_bg() -> None:
        """Refresh citation coverage after library/draft changes (non-fatal).

        With auto_add_citations on (the default), missing cited papers with a
        downloadable id are queued automatically, and title-only refs get one
        automatic resolution pass — what remains "unresolved" is exactly what
        the panel presents as not downloadable.
        """
        with suppress(Exception):
            from research_companion import store
            from research_companion.agents.events import CitationCoverageUpdated
            from research_companion.citations_coverage import (
                _recount,
                compute_coverage,
                find_library_duplicate,
                save_coverage,
            )
            from research_companion.refcheck.validate import Reference
            from research_companion.settings import get_settings

            draft_id = store.get_draft_paper_id()
            if draft_id is None:
                return
            auto_add = get_settings().get("auto_add_citations", True)
            async with app.state._coverage_lock:
                payload = await asyncio.to_thread(compute_coverage, draft_id)
                # Dedup-before-add: an "available" ref whose work is already in
                # the library (e.g. an uploaded local: PDF, or a resolved id we
                # already hold) is marked in_library instead of being downloaded
                # again. Mutation + persist stay inside the coverage lock so the
                # published counts reflect the dedup without a second race.
                if payload.get("source") != "none" and auto_add:
                    papers = await asyncio.to_thread(store.list_papers)
                    deduped = False
                    for rec in payload.get("references", []):
                        if rec.get("status") != "available" or not rec.get("add_target"):
                            continue
                        ref = Reference(
                            title=rec.get("title") or rec.get("raw") or "", authors=[],
                            year=rec.get("year"), doi=rec.get("doi"),
                            arxiv_id=rec.get("arxiv_id"), url=None, raw=rec.get("raw") or "")
                        dup = find_library_duplicate(ref, papers, resolved=rec)
                        if dup:
                            rec["status"] = "in_library"
                            rec["matched_paper_id"] = dup
                            rec["match_kind"] = "dedup"
                            rec["add_target"] = None
                            deduped = True
                    if deduped:
                        _recount(payload)
                        await asyncio.to_thread(save_coverage, payload)
            if payload.get("source") == "none":
                return
            await bus.publish(CitationCoverageUpdated(
                draft_paper_id=draft_id, **payload["counts"]))

            if not auto_add:
                return

            # Auto-queue downloads for available refs (session-deduped so a
            # failing add cannot retry-storm; the row keeps its manual button)
            used = app.state.auto_added_per_draft.get(draft_id, 0)
            for rec in payload.get("references", []):
                if used >= AUTO_ADD_LIMIT:
                    # The rest stay "available" with their Add button: the
                    # reader decides whether to pay for them.
                    break
                target = rec.get("add_target")
                if (rec.get("status") == "available" and target
                        and target not in app.state.auto_added_targets):
                    app.state.auto_added_targets.add(target)
                    used += 1
                    _queue_add_paper(target)
            app.state.auto_added_per_draft[draft_id] = used

            # One automatic resolution pass per draft text (resolved_at is the
            # marker); newly available refs auto-queue on the next refresh.
            if (payload["counts"].get("unchecked", 0) > 0
                    and payload.get("resolved_at") is None):
                _start_resolve_job(draft_id)

    def _schedule_coverage_refresh() -> None:
        with suppress(Exception):
            asyncio.get_running_loop()
            asyncio.create_task(_recompute_coverage_bg())

    # -----------------------------------------------------------------
    # One-shot weak-metadata backfill (Task 5)
    # -----------------------------------------------------------------
    def _queue_backfill(meta) -> str:
        """Enqueue a re-extraction job for an existing stored paper.

        Reuses the single-paper pipeline body (`_run_paper_pipeline`) so
        extraction/metadata-backfill, graph rebuild, alignment, activity
        announce and coverage refresh behave exactly like add/retry.
        """
        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        pid = meta.paper_id
        label = "Reading metadata…"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "backfill",
                                  "label": label, "target": pid}

        if app.state.backfill_override is not None:
            coro = app.state.backfill_override(meta, bus)
        else:
            coro = _run_paper_pipeline(
                meta, meta.source_url or pid, bus,
                pipeline_overrides=app.state.pipeline_overrides,
            )

        async def _run():
            await _announce_start(job_id, "backfill", label, pid)
            try:
                await coro
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "backfill",
                                          "label": label, "target": pid}
                _schedule_coverage_refresh()
            except Exception as exc:
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc), "kind": "backfill",
                                          "label": label, "target": pid}
            finally:
                await _announce_finish(job_id, "backfill")

        asyncio.create_task(_run())
        return job_id

    async def _backfill_weak_metadata_bg() -> None:
        """Re-run extraction for existing papers with weak metadata (non-fatal).

        Select a paper iff ALL hold:
          - meta.year is None (weak — the timeline blocker),
          - it has non-empty text (scanned/empty-text papers can't be
            backfilled and must never spin),
          - its extraction is stale/absent for the current prompt
            (`load_extraction(pid, prompt_sha=...) is None`).
        The last guard is the idempotency key: once a paper re-extracts with the
        current prompt, load_extraction returns non-None → it is never selected
        again, even if year stays None. Papers currently being processed (a
        running job targets them) are skipped to avoid double work.
        """
        with suppress(Exception):
            from research_companion import store
            from research_companion.prompts import extraction_prompt_sha256

            prompt_sha = extraction_prompt_sha256()
            running_targets = {
                info.get("target")
                for info in app.state.jobs.values()
                if info.get("status") == "running"
            }
            for meta in await asyncio.to_thread(store.list_papers):
                pid = meta.paper_id
                if meta.year is not None:
                    continue
                if pid in running_targets:
                    continue
                text = await asyncio.to_thread(store.load_text, pid)
                if not text:
                    continue
                stale = await asyncio.to_thread(
                    store.load_extraction, pid, prompt_sha=prompt_sha)
                if stale is not None:
                    continue
                _queue_backfill(meta)

    async def _maybe_backfill_active_workspace() -> None:
        """Trigger the one-shot backfill for the active workspace, at most once
        per workspace per session. Non-fatal."""
        with suppress(Exception):
            from research_companion import store
            ws = store.active_workspace_id()
            if ws in app.state._backfilled_workspaces:
                return
            app.state._backfilled_workspaces.add(ws)
            await _backfill_weak_metadata_bg()

    app.state._trigger_backfill = _maybe_backfill_active_workspace

    async def _apply_draft(paper_id: str | None) -> None:
        """Set the draft + journey record + suggestion auto-match.

        Shared by POST /api/draft and POST /api/papers/upload so the journey
        version record (and its suggestions-store migration) is never duplicated.
        Caller is responsible for validating that the paper exists.
        """
        from research_companion import store

        await asyncio.to_thread(store.set_draft_paper_id, paper_id)

        # Journey: record new draft version; spawn background suggestion matching
        if paper_id is not None:
            try:
                from research_companion.agents.events import DraftVersionAdded
                from research_companion.journey import match_open_suggestions, record_draft_version

                ver = await asyncio.to_thread(record_draft_version, paper_id)
                if ver is not None:
                    await bus.publish(DraftVersionAdded(
                        paper_id=paper_id,
                        version=ver["version"],
                    ))

                    async def _bg_match():
                        with suppress(Exception):
                            await asyncio.to_thread(
                                match_open_suggestions,
                                paper_id,
                                llm=app.state.llm,
                            )

                    asyncio.create_task(_bg_match())
            except Exception:  # noqa: BLE001
                pass

        _schedule_coverage_refresh()

    @app.post("/api/draft", dependencies=[Depends(require_active_workspace)])
    async def set_draft(body: _DraftBody) -> dict:
        from research_companion import store

        paper_id = body.paper_id

        if paper_id is not None:
            meta = store.PaperMetadata.load(paper_id)
            if meta is None:
                raise HTTPException(status_code=404, detail=f"Paper not found: {paper_id!r}")

        await _apply_draft(paper_id)

        return {"draft_paper_id": paper_id}

    # -----------------------------------------------------------------
    # GET /api/sections
    # -----------------------------------------------------------------
    @app.get("/api/sections")
    async def get_sections() -> list:
        from research_companion import store
        from research_companion.graph import load_graph, section_subgraph

        draft_id = store.get_draft_paper_id()
        if draft_id is None:
            return []

        sections_payload = store.load_sections(draft_id)
        if sections_payload is None:
            return []

        G = load_graph()
        result = []
        for sec in sections_payload.get("sections", []):
            sec_id = sec["section_id"]
            sub = section_subgraph(G, draft_id, sec_id)
            # node_count = number of non-paper nodes in subgraph
            node_count = sum(
                1 for _, d in sub.nodes(data=True) if d.get("kind") != "paper"
            )
            result.append({
                "section_id": sec_id,
                "index": sec.get("index", 0),
                "title": sec.get("title", ""),
                "level": sec.get("level", 1),
                "node_count": node_count,
            })

        return result

    # -----------------------------------------------------------------
    # Citation coverage — the draft's bibliography vs the library (W5-C2)
    # -----------------------------------------------------------------
    @app.get("/api/draft/citations")
    async def get_draft_citations() -> dict:
        from research_companion import store
        from research_companion.citations_coverage import (
            compute_coverage,
            empty_coverage,
            is_stale,
            load_coverage,
        )

        draft_id = store.get_draft_paper_id()
        if draft_id is None:
            return empty_coverage(None)

        payload = await asyncio.to_thread(load_coverage)
        if await asyncio.to_thread(is_stale, payload, draft_id):
            payload = await asyncio.to_thread(compute_coverage, draft_id)
        return payload

    def _start_resolve_job(draft_id: str) -> str | None:
        """Start the citation resolve job; None when one is already running."""
        from research_companion.agents.events import CitationCoverageUpdated
        from research_companion.citations_coverage import (
            compute_coverage,
            is_stale,
            load_coverage,
            resolve_missing,
        )

        if any(j.get("status") == "running" and j.get("kind") == "citations"
               for j in app.state.jobs.values()):
            return None

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        cite_label = "Checking references…"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "citations",
                                  "label": cite_label, "target": ""}

        async def _run_resolve():
            await _announce_start(job_id, "citations", cite_label)
            try:
                async with app.state._coverage_lock:
                    payload = await asyncio.to_thread(load_coverage)
                    if await asyncio.to_thread(is_stale, payload, draft_id):
                        payload = await asyncio.to_thread(compute_coverage, draft_id)
                    resolver = app.state.citations_resolver_override
                    if resolver is not None:
                        payload = await asyncio.to_thread(
                            resolve_missing, payload, resolver=resolver)
                    else:
                        payload = await asyncio.to_thread(resolve_missing, payload)
                await bus.publish(CitationCoverageUpdated(
                    draft_paper_id=draft_id, **payload["counts"]))
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "citations",
                                          "label": cite_label, "target": ""}
                # Newly resolved refs become available — the refresh auto-queues
                # their downloads when auto_add_citations is on.
                _schedule_coverage_refresh()
            except Exception as exc:  # noqa: BLE001
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc), "kind": "citations",
                                          "label": cite_label, "target": ""}
            finally:
                await _announce_finish(job_id, "citations")

        asyncio.create_task(_run_resolve())
        return job_id

    @app.post("/api/draft/citations/resolve", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def resolve_draft_citations() -> dict:
        from research_companion import store

        draft_id = store.get_draft_paper_id()
        if draft_id is None:
            raise HTTPException(status_code=400, detail="No draft configured.")
        job_id = _start_resolve_job(draft_id)
        if job_id is None:
            raise HTTPException(
                status_code=409,
                detail="A citation resolve job is already running")
        return {"job_id": job_id}

    @app.post("/api/draft/citations/link", dependencies=[Depends(require_active_workspace)])
    async def link_draft_citation(body: _LinkCitationBody) -> dict:
        """Assert that cited reference `index` IS library paper `paper_id`.

        Records a durable manual link (match_kind="manual") that survives
        coverage recompute and reverts if the paper is later deleted, and
        backfills the paper's YEAR (year-only) from the citation so it lands on
        the timeline. Returns the full updated coverage dict.
        """
        from research_companion import store
        from research_companion.agents.events import CitationCoverageUpdated
        from research_companion.citations_coverage import (
            _recount,
            compute_coverage,
            is_stale,
            load_coverage,
            save_coverage,
        )

        draft_id = store.get_draft_paper_id()
        if draft_id is None:
            raise HTTPException(status_code=400, detail="No draft set")

        meta = await asyncio.to_thread(store.PaperMetadata.load, body.paper_id)
        if meta is None:
            raise HTTPException(
                status_code=404, detail=f"Paper not found: {body.paper_id!r}")

        # Coverage read-modify-write stays inside the shared lock and persists
        # exactly once so concurrent refresh/resolve jobs cannot clobber it.
        async with app.state._coverage_lock:
            payload = await asyncio.to_thread(load_coverage)
            if await asyncio.to_thread(is_stale, payload, draft_id):
                payload = await asyncio.to_thread(compute_coverage, draft_id)
            refs = (payload or {}).get("references") or []
            if not refs:
                raise HTTPException(status_code=400, detail="No citations to link")
            if body.index < 0 or body.index >= len(refs):
                raise HTTPException(
                    status_code=400, detail="citation index out of range")
            rec = refs[body.index]
            ref_year = rec.get("year")
            rec["status"] = "in_library"
            rec["matched_paper_id"] = body.paper_id
            rec["match_kind"] = "manual"
            _recount(payload)
            await asyncio.to_thread(save_coverage, payload)

        # Year-only backfill: never touch title/authors, only fill a missing
        # year from a plausible citation year.
        if (meta.year is None and isinstance(ref_year, int)
                and 1900 <= ref_year <= 2100):
            await asyncio.to_thread(
                store.update_paper_metadata, body.paper_id, year=ref_year)

        await bus.publish(CitationCoverageUpdated(
            draft_paper_id=draft_id, **payload["counts"]))
        _schedule_coverage_refresh()
        return payload

    @app.post("/api/draft/citations/unlink", dependencies=[Depends(require_active_workspace)])
    async def unlink_draft_citation(body: _UnlinkCitationBody) -> dict:
        """Undo a manual link created by POST /api/draft/citations/link.

        Only a `match_kind == "manual"` ref can be unlinked (400 otherwise — a
        wrong manual link was previously permanent short of deleting the
        paper). Clears the manual mark and re-derives the natural status via
        `compute_coverage`: the carry-forward path in compute_coverage only
        resurrects a ref whose PERSISTED record still has match_kind=="manual"
        (or status=="in_library" for the dedup-carryover branch), so saving
        the cleared record first (match_kind=None, status="unchecked") before
        recomputing guarantees the link is not resurrected.
        """
        from research_companion import store
        from research_companion.agents.events import CitationCoverageUpdated
        from research_companion.citations_coverage import (
            compute_coverage,
            is_stale,
            load_coverage,
            save_coverage,
        )

        draft_id = store.get_draft_paper_id()
        if draft_id is None:
            raise HTTPException(status_code=400, detail="No draft set")

        # Coverage read-modify-write stays inside the shared lock and persists
        # exactly once so concurrent refresh/resolve jobs cannot clobber it.
        async with app.state._coverage_lock:
            payload = await asyncio.to_thread(load_coverage)
            if await asyncio.to_thread(is_stale, payload, draft_id):
                payload = await asyncio.to_thread(compute_coverage, draft_id)
            refs = (payload or {}).get("references") or []
            if not refs:
                raise HTTPException(status_code=400, detail="No citations to unlink")
            if body.index < 0 or body.index >= len(refs):
                raise HTTPException(
                    status_code=400, detail="citation index out of range")
            rec = refs[body.index]
            if rec.get("match_kind") != "manual":
                raise HTTPException(
                    status_code=400, detail="citation is not a manual link")
            rec["match_kind"] = None
            rec["matched_paper_id"] = None
            rec["status"] = "unchecked"
            await asyncio.to_thread(save_coverage, payload)
            # Re-derive the natural status now that the persisted record no
            # longer carries a manual mark for this raw entry.
            payload = await asyncio.to_thread(compute_coverage, draft_id)

        await bus.publish(CitationCoverageUpdated(
            draft_paper_id=draft_id, **payload["counts"]))
        _schedule_coverage_refresh()
        return payload

    # -----------------------------------------------------------------
    # GET /api/draft/alignment
    # -----------------------------------------------------------------
    @app.get("/api/draft/alignment")
    async def get_draft_alignment() -> dict:
        from research_companion import store

        draft_id = store.get_draft_paper_id()
        if draft_id is None:
            return {"draft_id": None, "sections": []}

        papers = store.list_papers()
        # Map section_id -> {title, alignments: [...]}
        sections_map: dict[str, dict] = {}

        for meta in papers:
            if meta.paper_id == draft_id:
                continue
            alignment = store.load_alignment(meta.paper_id, draft_paper_id=draft_id)
            if alignment is None:
                continue

            for sec in alignment.get("sections", []):
                sec_id = sec.get("section_id", "")
                sec_title = sec.get("section_title", sec_id)

                if sec_id not in sections_map:
                    sections_map[sec_id] = {
                        "section_id": sec_id,
                        "title": sec_title,
                        "alignments": [],
                    }

                sections_map[sec_id]["alignments"].append({
                    "paper_id": meta.paper_id,
                    "paper_title": meta.title,
                    "relation": sec.get("relation", ""),
                    "relevance": sec.get("relevance", 0.0),
                    "rationale": sec.get("rationale", ""),
                    "evidence": sec.get("evidence", []),
                    "score": alignment.get("score", 0.0),
                    "verdict": alignment.get("verdict", ""),
                })

        return {
            "draft_id": draft_id,
            "sections": list(sections_map.values()),
        }

    # -----------------------------------------------------------------
    # GET /api/draft/opportunities — uncited library papers that would
    # strengthen/challenge/offer alternatives to draft sections, assembled
    # strictly from stored analysis (no LLM, no network).
    # -----------------------------------------------------------------
    @app.get("/api/draft/opportunities")
    async def get_draft_opportunities() -> dict:
        from research_companion import store
        from research_companion.opportunities import build_opportunities

        draft_id = store.get_draft_paper_id()
        return await asyncio.to_thread(build_opportunities, draft_id)

    # -----------------------------------------------------------------
    # POST /api/draft/analyze  ("Analyze this draft") — bulk-align every
    # analyzable library paper against the CURRENT draft as a background job.
    # The ingest pipeline aligns papers against the draft that was active at
    # ingest time; a draft set/created later (e.g. "Draft this direction")
    # has no alignments, leaving the Draft tab empty. This is the one-click,
    # opt-in way to (re)run alignment against the current draft.
    #
    # never-500: friendly 200 {"ok": False, "error"} + NO job when there is no
    # draft, no LLM, or nothing to analyze; a per-paper failure never aborts the
    # job. Reuses the AlignmentReady event so the Draft view refreshes with no
    # new frontend plumbing.
    # -----------------------------------------------------------------
    @app.post("/api/draft/analyze",
              dependencies=[Depends(require_active_workspace)])
    async def analyze_draft(body: _AnalyzeDraftBody) -> dict:
        from research_companion import store

        draft_id = store.get_draft_paper_id()
        if draft_id is None:
            return {"ok": False, "error": "No draft set. Set a draft first."}

        resolved_llm = app.state.llm
        if resolved_llm is None:
            try:
                resolved_llm = _resolve_llm()
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": f"No model configured: {exc}"}
        if resolved_llm is None:
            return {"ok": False,
                    "error": "No model configured. Add an API key in Settings."}

        # Analyzable = every non-draft paper that finished ingest (has an
        # extraction). Pending/failed papers cannot be aligned.
        from research_companion.prompts import extraction_prompt_sha256
        papers = await asyncio.to_thread(store.list_papers)
        prompt_sha = extraction_prompt_sha256()
        candidates = []
        for meta in papers:
            if meta.paper_id == draft_id:
                continue
            if await asyncio.to_thread(
                    store.load_extraction, meta.paper_id, prompt_sha=prompt_sha
            ) is not None:
                candidates.append(meta.paper_id)

        if not candidates:
            return {"ok": False,
                    "error": "No analyzed papers to align. Add and analyze "
                             "papers first."}

        if app.state.analyze_draft_running:
            return {"ok": False, "error": "An analysis is already running."}

        force = bool(body.force)
        aligner = app.state.aligner_override
        if aligner is None:
            from research_companion.alignment import align_papers as aligner

        total = len(candidates)
        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        label = f"Analyzing draft (0/{total})"
        app.state.analyze_draft_running = True
        app.state.jobs[job_id] = {"status": "running", "detail": None,
                                  "kind": "analyze", "label": label, "target": ""}

        async def _run_analyze():
            from research_companion.agents.events import AlignmentReady
            await _announce_start(job_id, "analyze", label)
            done = 0
            failed = 0
            try:
                for cand_id in candidates:
                    detail = f"Analyzing draft ({done}/{total})"
                    app.state.jobs[job_id] = {
                        "status": "running", "detail": detail, "kind": "analyze",
                        "label": detail, "target": ""}
                    try:
                        payload = await asyncio.to_thread(
                            aligner, draft_id, cand_id,
                            llm=resolved_llm, force=force)
                        skipped = bool(payload.get("skipped"))
                        with suppress(Exception):
                            await bus.publish(AlignmentReady(
                                paper_id=cand_id,
                                draft_paper_id=draft_id,
                                verdict=str(payload.get("verdict", "")),
                                # `or 0.0` turned a refusal's None into a
                                # neutral-looking score. A refusal has none.
                                score=(None if skipped
                                       else float(payload.get("score", 0.0) or 0.0)),
                                skipped=skipped,
                                reason=str(payload.get("reason") or ""),
                                evidence_depth=str(payload.get("evidence_depth") or "")))
                    except Exception:  # noqa: BLE001 — one paper must not abort the run
                        failed += 1
                    done += 1
                final = f"Analyzed {done - failed}/{total} papers"
                app.state.jobs[job_id] = {
                    "status": "done", "detail": final, "kind": "analyze",
                    "label": final, "target": ""}
            except Exception as exc:  # noqa: BLE001
                app.state.jobs[job_id] = {
                    "status": "failed", "detail": str(exc), "kind": "analyze",
                    "label": label, "target": ""}
            finally:
                app.state.analyze_draft_running = False
                await _announce_finish(job_id, "analyze")

        asyncio.create_task(_run_analyze())
        return {"ok": True, "job_id": job_id, "total": total}


    # -----------------------------------------------------------------
    # POST /api/claim-audit — does each cited source actually support the
    # claim citing it? Opt-in (settings.claim_audit), advisory only: it never
    # blocks or rewrites output. Costs one model call per citation, so it runs
    # as a background job. NEVER 500s.
    # -----------------------------------------------------------------
    @app.post("/api/claim-audit", dependencies=[Depends(require_active_workspace)])
    async def post_claim_audit(body: _ClaimAuditBody) -> dict:
        from research_companion import claim_audit as ca
        from research_companion import store
        from research_companion.settings import get_settings

        target = (body.target or "report").strip().lower()
        if target not in ("report", "draft"):
            return {"ok": False, "error": "target must be 'report' or 'draft'."}

        try:
            enabled = bool(get_settings().get("claim_audit", False))
        except Exception:  # noqa: BLE001
            enabled = False
        if not enabled:
            return {"ok": False,
                    "error": "Claim auditing is off. Turn it on in Settings — "
                             "it costs one model call per citation."}

        resolved_llm = app.state.llm
        if resolved_llm is None:
            try:
                resolved_llm = _resolve_llm(json_mode=True)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": f"No model configured: {exc}"}
        if resolved_llm is None:
            return {"ok": False,
                    "error": "No model configured. Add an API key in Settings."}

        if target == "report":
            artifact = await asyncio.to_thread(store.load_report)
            if not (artifact or {}).get("sections"):
                return {"ok": False, "error": "No report to audit. Generate one first."}
        else:
            draft_id = store.get_draft_paper_id()
            if draft_id is None:
                return {"ok": False, "error": "No draft set."}
            artifact = await get_draft_alignment()
            if not artifact.get("sections"):
                return {"ok": False,
                        "error": "This draft has no alignment yet. "
                                 "Run 'Analyze this draft' first."}

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        label = f"Auditing citations ({target})"
        app.state.jobs[job_id] = {"status": "running", "detail": None,
                                  "kind": "claim-audit", "label": label, "target": target}

        def _load_text(paper_id: str) -> str | None:
            return store.load_text(paper_id)

        async def _run() -> None:
            await _announce_start(job_id, "claim-audit", label)
            try:
                # The draft view nests one level deeper than a per-paper
                # alignment (sections -> alignments -> evidence); audit_alignment
                # would silently audit nothing and report a total of 0.
                runner = ca.audit_report if target == "report" else ca.audit_draft_alignment
                result = await asyncio.to_thread(
                    runner, artifact, load_text=_load_text, llm=resolved_llm)
                await asyncio.to_thread(store.save_claim_audit, target, result)
                s = result["summary"]
                detail = (f"{s['checked']} of {s['total']} citations checked; "
                          f"{s['adverse']} unsupported, {s['inconclusive']} inconclusive")
                app.state.jobs[job_id] = {"status": "done", "detail": detail,
                                          "kind": "claim-audit", "label": detail,
                                          "target": target}
            except Exception as exc:  # noqa: BLE001
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc),
                                          "kind": "claim-audit", "label": label,
                                          "target": target}
            finally:
                await _announce_finish(job_id, "claim-audit")

        asyncio.create_task(_run())
        return {"ok": True, "job_id": job_id, "target": target}

    @app.get("/api/claim-audit")
    async def get_claim_audit(target: str = "report") -> dict:
        """Last stored audit for an artifact. Never 500s."""
        from research_companion import store
        try:
            data = await asyncio.to_thread(store.load_claim_audit, target)
        except Exception:  # noqa: BLE001
            data = None
        return {"target": target, "audit": data}

    # -----------------------------------------------------------------
    # Citation placement — is each cited paper in the right section?
    # (draft-quality check; separate from strength scoring)
    # -----------------------------------------------------------------
    @app.get("/api/draft/placement")
    async def get_draft_placement() -> dict:
        from research_companion import store
        from research_companion.citation_placement import (
            compute_placement,
            empty_placement,
            is_stale,
            load_placement,
        )

        draft_id = store.get_draft_paper_id()
        if draft_id is None:
            return empty_placement(None)

        payload = await asyncio.to_thread(load_placement)
        if await asyncio.to_thread(is_stale, payload, draft_id):
            payload = await asyncio.to_thread(compute_placement, draft_id)
        return payload

    # -----------------------------------------------------------------
    # Revision notes — workspace-scoped notes captured from opportunity
    # suggestions (research_companion.notes_store, papergraph_dir()/notes.json).
    #
    # GET /api/notes/export is registered BEFORE /api/notes/{note_id} so
    # "export" is never captured as a note_id, mirroring how POST
    # /api/papers/find-pdfs is registered before /api/papers/{paper_id:path}.
    # -----------------------------------------------------------------
    @app.get("/api/notes")
    async def list_notes_endpoint() -> dict:
        from research_companion.notes_store import list_notes
        return {"notes": await asyncio.to_thread(list_notes)}

    @app.post("/api/notes", dependencies=[Depends(require_active_workspace)])
    async def create_note_endpoint(body: dict) -> dict:
        from research_companion.notes_store import save_note
        kind = body.get("kind") or "freeform"
        if kind not in ("opportunity", "alignment", "reader", "paper", "ask", "freeform"):
            raise HTTPException(status_code=400, detail="invalid note kind")
        if not (body.get("comment") or body.get("paper_id")
                or body.get("source_excerpt") or body.get("evidence_quote")):
            raise HTTPException(status_code=400, detail="note is empty")
        body["kind"] = kind
        return await asyncio.to_thread(save_note, body)

    @app.get("/api/notes/export")
    async def export_notes_endpoint(group_by: str = "section") -> dict:
        from research_companion.notes_store import list_notes, notes_to_markdown
        if group_by not in ("section", "paper"):
            group_by = "section"
        notes = await asyncio.to_thread(list_notes)
        return {"markdown": notes_to_markdown(notes, group_by=group_by)}

    @app.patch("/api/notes/{note_id}", dependencies=[Depends(require_active_workspace)])
    async def patch_note_endpoint(note_id: str, body: dict) -> dict:
        from research_companion.notes_store import update_note
        status = body.get("status")
        if status is not None and status not in ("open", "done", "dismissed"):
            raise HTTPException(status_code=400, detail="invalid status")
        note = await asyncio.to_thread(update_note, note_id,
                                       status=status, comment=body.get("comment"))
        if note is None:
            raise HTTPException(status_code=404, detail="note not found")
        return note

    @app.delete("/api/notes/{note_id}", dependencies=[Depends(require_active_workspace)])
    async def delete_note_endpoint(note_id: str) -> dict:
        from research_companion.notes_store import delete_note
        ok = await asyncio.to_thread(delete_note, note_id)
        if not ok:
            raise HTTPException(status_code=404, detail="note not found")
        return {"deleted": note_id}

    # -----------------------------------------------------------------
    # GET /api/papers/{id}/alignment
    # -----------------------------------------------------------------
    @app.get("/api/papers/{paper_id:path}/alignment")
    async def get_paper_alignment(paper_id: str) -> dict:
        from research_companion import store

        draft_id = store.get_draft_paper_id()
        alignment = store.load_alignment(paper_id, draft_paper_id=draft_id)
        if alignment is None:
            raise HTTPException(status_code=404,
                                detail=f"No alignment for {paper_id!r}")
        return alignment

    # -----------------------------------------------------------------
    # GET /api/papers/{id}/text — reader full text + section offsets
    # (distinct suffix, so no collision with the DELETE {id} route)
    # -----------------------------------------------------------------
    @app.get("/api/papers/{paper_id:path}/text")
    async def get_paper_text(paper_id: str, q: str | None = None) -> dict:
        from research_companion import store
        from research_companion.rebuttal.verify import locate_quote

        text = await asyncio.to_thread(store.load_text, paper_id)
        if text is None:
            raise HTTPException(status_code=404, detail=f"No text for paper: {paper_id!r}")

        meta = await asyncio.to_thread(store.PaperMetadata.load, paper_id)
        title = meta.title if meta else paper_id

        payload = await asyncio.to_thread(store.load_sections, paper_id)
        stored = payload.get("sections", []) if payload else []
        if stored:
            sections = [
                {
                    "section_id": s["section_id"],
                    "title": s["title"],
                    "level": s["level"],
                    "char_start": s["char_start"],
                    "char_end": s["char_end"],
                }
                for s in stored
            ]
        else:
            # Mirror qa.py's whole-paper fallback when no sections exist.
            sections = [{"section_id": "s1", "title": "Full text", "level": 1,
                         "char_start": 0, "char_end": len(text)}]

        has_pdf = await asyncio.to_thread(store.pdf_path, paper_id) is not None

        quote_range = None
        if q:
            r = locate_quote(q, text)
            quote_range = [r[0], r[1]] if r else None

        return {
            "paper_id": paper_id,
            "title": title,
            "full_text": text,
            "has_pdf": has_pdf,
            "sections": sections,
            "quote_range": quote_range,
        }

    # -----------------------------------------------------------------
    # GET /api/papers/{id}/pdf — stream the stored PDF inline
    # Path is mapped through store.pdf_path (_id_to_dirname), never built
    # from the raw id, so it is safe against traversal.
    # -----------------------------------------------------------------
    @app.get("/api/papers/{paper_id:path}/pdf")
    async def get_paper_pdf(paper_id: str):
        from research_companion import store

        p = await asyncio.to_thread(store.pdf_path, paper_id)
        if p is None:
            raise HTTPException(status_code=404, detail=f"No PDF for paper: {paper_id!r}")
        return FileResponse(
            p,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{paper_id}.pdf"'},
        )

    # -----------------------------------------------------------------
    # GET /api/papers/{id}/simplified — reader "Simplified" tab payload
    # (distinct suffix from /text and /pdf above; no route collision)
    # -----------------------------------------------------------------
    @app.get("/api/papers/{paper_id:path}/simplified")
    async def get_simplified(paper_id: str) -> dict:
        from research_companion import store
        from research_companion.prompts import extraction_prompt_sha256

        meta = await asyncio.to_thread(store.PaperMetadata.load, paper_id)
        if meta is None:
            raise HTTPException(status_code=404, detail=f"Paper not found: {paper_id!r}")
        extraction = await asyncio.to_thread(
            store.load_extraction, paper_id, prompt_sha=extraction_prompt_sha256())
        rewrite = await asyncio.to_thread(store.load_simplified, paper_id)
        return {
            "extraction": extraction,
            "rewrite": rewrite,
            "has_extraction": extraction is not None,
            "provider_configured": _llm_provider_configured(),
        }

    # -----------------------------------------------------------------
    # POST /api/papers/{id}/simplify — on-demand LLM "Simplify further" job
    # -----------------------------------------------------------------
    @app.post("/api/papers/{paper_id:path}/simplify", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def simplify_paper(paper_id: str) -> dict:
        from datetime import datetime, timezone

        from research_companion import store

        text = await asyncio.to_thread(store.load_text, paper_id)
        if text is None:
            raise HTTPException(status_code=409,
                                detail="paper has no stored text to simplify")

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        label = f"Simplifying {paper_id}"
        app.state.jobs[job_id] = {"status": "running", "detail": None,
                                  "kind": "simplify", "label": label, "target": ""}

        async def _do_simplify() -> None:
            sections_payload = await asyncio.to_thread(store.load_sections, paper_id)
            meta = await asyncio.to_thread(store.PaperMetadata.load, paper_id)
            stored = (sections_payload or {}).get("sections", [])
            # Section blocks: id + title + text, respecting the char budget
            # convention (same settings["char_budget"] accessor qa.answer
            # uses). Full-paper simplify intentionally ignores k_sections
            # (that knob scopes RETRIEVAL to the top-k matching sections;
            # simplify has no query, it walks every section in document
            # order until the budget is spent) and uses char_budget alone.
            blocks, budget = [], _simplify_char_budget()
            used = 0
            for s in stored:
                seg = f"[{s['section_id']}] {s.get('title') or ''}\n{s.get('text') or ''}\n"
                if used + len(seg) > budget:
                    seg = seg[: max(0, budget - used)]
                blocks.append(seg)
                used += len(seg)
                if used >= budget:
                    break
            prompt = _SIMPLIFY_PROMPT.replace("{title}", (meta.title if meta else paper_id)) \
                                     .replace("{sections_block}", "".join(blocks) or text[:budget])
            # Honor the app-level LLM seam like every other endpoint does.
            # Resolving the module function directly made this background task
            # depend on monkeypatch timing (it could outlive a test's patch and
            # reach a real provider), which is what made this job flaky in CI.
            llm = app.state.llm
            if llm is None:
                llm = _resolve_llm(json_mode=True)
            raw = await asyncio.to_thread(llm, prompt)
            if isinstance(raw, str):
                from research_companion.extract import _strip_code_fences
                data = json.loads(_strip_code_fences(raw))
            else:
                data = raw
            groups = data.get("groups") if isinstance(data, dict) else None
            if not isinstance(groups, list):
                raise RuntimeError("simplify: LLM returned no groups")
            provider, model = _pipeline_provider_model()
            await asyncio.to_thread(store.save_simplified, paper_id, {
                "provider": provider, "model": model,
                "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                "groups": groups,
            })

        if app.state.simplify_override is not None:
            coro = app.state.simplify_override(paper_id)
        else:
            coro = _do_simplify()

        async def _run() -> None:
            try:
                await _announce_start(job_id, "simplify", label)
                await coro
                app.state.jobs[job_id] = {"status": "done", "detail": None,
                                          "kind": "simplify", "label": label, "target": ""}
            except Exception as exc:
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc),
                                          "kind": "simplify", "label": label, "target": ""}
            finally:
                await _announce_finish(job_id, "simplify")

        asyncio.create_task(_run())
        return {"job_id": job_id}

    # -----------------------------------------------------------------
    # GET /api/graph
    # -----------------------------------------------------------------
    @app.get("/api/graph")
    async def get_graph(section: str | None = None) -> dict:
        from research_companion import store
        from research_companion.graph import load_graph, section_subgraph, serialize_graph

        section_id = section
        G = load_graph()

        if section_id is not None:
            draft_id = store.get_draft_paper_id()
            if draft_id is None:
                raise HTTPException(status_code=400,
                                    detail="?section filter requires a configured draft paper")
            G = section_subgraph(G, draft_id, section_id)

        return serialize_graph(G, seq=recorder.current_max_seq())

    # -----------------------------------------------------------------
    # POST /api/ingest
    # -----------------------------------------------------------------
    @app.post("/api/ingest", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def ingest(body: _IngestBody) -> dict:
        from research_companion.lab import scan_pdfs

        folder = body.folder.strip() if body.folder else ""
        if not folder:
            raise HTTPException(status_code=400, detail="folder is required")

        # Validate folder
        try:
            pdfs = await asyncio.to_thread(scan_pdfs, folder)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        # One ingest at a time — narrow to INGEST jobs only (add/retry are not blocked)
        running_ingest_jobs = [
            jid for jid, info in app.state.jobs.items()
            if info.get("status") == "running" and info.get("kind") == "ingest"
        ]
        if running_ingest_jobs:
            raise HTTPException(status_code=409, detail="An ingest job is already running")

        # Optional caller-selected subset of the scanned folder. Security: only
        # paths that scan_pdfs(folder) actually returned are ingestable — this
        # mirrors the existing folder-trust boundary, so arbitrary client
        # paths outside the folder are silently dropped.
        ingest_paths = None
        if body.paths is not None:
            allowed = {str(p) for p in pdfs}
            selected = [p for p in body.paths if p in allowed]
            if not selected:
                raise HTTPException(status_code=400, detail="no valid files selected")
            ingest_paths = selected
        count = len(ingest_paths) if ingest_paths is not None else len(pdfs)

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        ingest_label = f"Ingesting folder ({count} PDFs)…"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "ingest",
                                  "label": ingest_label, "target": ""}

        ingest_fn = app.state.ingest_override
        if ingest_fn is None:
            from research_companion.lab import ingest_folder as _real_ingest
            ingest_fn = _real_ingest

        async def _run_ingest():
            await _announce_start(job_id, "ingest", ingest_label)
            try:
                await ingest_fn(folder, bus=bus, paths=ingest_paths)
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "ingest",
                                          "label": ingest_label, "target": ""}
                _schedule_coverage_refresh()
            except Exception as exc:
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc), "kind": "ingest"}
            finally:
                await _announce_finish(job_id, "ingest")

        asyncio.create_task(_run_ingest())

        return {
            "job_id": job_id,
            "discovered": count,
            "files": [Path(p).name for p in ingest_paths] if ingest_paths is not None else [p.name for p in pdfs],
        }

    # -----------------------------------------------------------------
    # POST /api/ingest/scan — folder preview (no job started, no ingest)
    # -----------------------------------------------------------------
    @app.post("/api/ingest/scan", dependencies=[Depends(require_active_workspace)])
    async def ingest_scan(body: _IngestBody) -> dict:
        from research_companion import store
        from research_companion.lab import scan_pdfs

        folder_str = body.folder.strip() if body.folder else ""
        if not folder_str:
            raise HTTPException(status_code=400, detail="folder is required")
        folder = Path(folder_str)
        try:
            pdfs = await asyncio.to_thread(scan_pdfs, folder)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        def _scan() -> list[dict]:
            out = []
            for p in pdfs:
                already = False
                try:
                    # Cross-namespace dedup: also flags a file already held as an
                    # arXiv/DOI paper, not just a byte-identical local copy.
                    already = store.find_existing_paper_for(
                        p.read_bytes(), filename=p.name) is not None
                except Exception:
                    already = False
                try:
                    rel = str(p.relative_to(folder))
                except ValueError:
                    rel = p.name
                out.append({"name": p.name, "path": str(p), "rel_path": rel,
                            "already_in_library": already})
            return out

        files = await asyncio.to_thread(_scan)
        return {"discovered": len(files), "already": sum(1 for f in files if f["already_in_library"]),
                "files": files}

    # -----------------------------------------------------------------
    # GET /api/jobs — active (running) jobs, for boot hydration of the
    # activity indicator (registered before the /{job_id} route)
    # -----------------------------------------------------------------
    @app.get("/api/jobs")
    async def list_jobs() -> dict:
        return {"jobs": [
            {"job_id": jid, "kind": info.get("kind", ""),
             "label": info.get("label", ""), "target": info.get("target", ""),
             "status": info.get("status", "")}
            for jid, info in app.state.jobs.items()
            if info.get("status") == "running"
        ]}

    # -----------------------------------------------------------------
    # GET /api/jobs/{id}
    # -----------------------------------------------------------------
    @app.get("/api/jobs/{job_id}")
    async def get_job(job_id: str) -> dict:
        info = app.state.jobs.get(job_id)
        if info is None:
            raise HTTPException(status_code=404, detail=f"Job not found: {job_id!r}")
        return info

    # -----------------------------------------------------------------
    # GET /api/failures
    # -----------------------------------------------------------------
    @app.get("/api/failures")
    async def get_failures() -> dict:
        from research_companion import store
        return store.list_failures()

    # -----------------------------------------------------------------
    # POST /api/align
    # -----------------------------------------------------------------
    @app.post("/api/align", dependencies=[Depends(require_active_workspace)])
    async def align(body: _AlignBody) -> dict:
        from research_companion import store
        from research_companion.alignment import AlignmentError, align_papers

        paper_id = body.paper_id.strip() if body.paper_id else ""
        against = body.against
        force = body.force

        if not paper_id:
            raise HTTPException(status_code=400, detail="paper_id required")

        meta = store.PaperMetadata.load(paper_id)
        if meta is None:
            raise HTTPException(status_code=404, detail=f"Paper not found: {paper_id!r}")

        draft_id = against or store.get_draft_paper_id()
        if not draft_id:
            raise HTTPException(
                status_code=400,
                detail="No draft configured. Provide against or run set-draft first."
            )

        resolved_llm = app.state.llm
        if resolved_llm is None:
            resolved_llm = _resolve_llm()

        try:
            payload = await asyncio.to_thread(
                align_papers,
                draft_id,
                paper_id,
                llm=resolved_llm,
                force=force,
            )
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except AlignmentError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            from research_companion.agents.events import SuggestionsUpdated
            from research_companion.suggestions import generate_suggestions

            report = store.load_review_report(draft_id)
            if report is not None:
                papers = store.list_papers()
                alignments = []
                for meta in papers:
                    if meta.paper_id == draft_id:
                        continue
                    al = store.load_alignment(meta.paper_id, draft_paper_id=draft_id)
                    if al is not None:
                        alignments.append(al)

                updated_payload = await asyncio.to_thread(
                    generate_suggestions,
                    draft_id=draft_id,
                    report=report,
                    alignments=alignments,
                )
                sugs = updated_payload.get("suggestions", [])
                await bus.publish(SuggestionsUpdated(
                    draft_paper_id=draft_id,
                    open=sum(1 for s in sugs if s.get("status") == "open"),
                    addressed=sum(1 for s in sugs if s.get("status") == "addressed"),
                    dismissed=sum(1 for s in sugs if s.get("status") == "dismissed"),
                ))
        except Exception:
            pass

        # Journey: log alignment_run event (non-fatal)
        try:
            from research_companion.journey import log_event as _log_journey_event
            _verdict = payload.get("verdict", "")
            await asyncio.to_thread(
                _log_journey_event,
                "alignment_run",
                {"paper_id": paper_id, "verdict": _verdict},
            )
        except Exception:  # noqa: BLE001
            pass

        return payload

    # -----------------------------------------------------------------
    # POST /api/ask
    # -----------------------------------------------------------------
    @app.post("/api/ask", dependencies=[Depends(require_active_workspace)])
    async def ask(body: _AskBody) -> dict:
        from research_companion.qa import answer

        question = body.question.strip() if body.question else ""
        section_id = body.section_id

        if not question:
            raise HTTPException(status_code=400, detail="question required")

        resolved_llm = app.state.llm
        if resolved_llm is None:
            # Prose answer -> json_mode=False. Uses the settings-aware provider
            # (OpenAI/Anthropic per Settings) instead of qa.answer's env-only
            # fallback, which defaults to anthropic and 500s when only OpenAI
            # is configured.
            resolved_llm = _resolve_llm(json_mode=False)

        result = await asyncio.to_thread(
            answer,
            question,
            llm=resolved_llm,
            section_id=section_id,
        )

        # Build citations list with n = source tag number
        cited_ids = {(s.paper_id, s.section_id) for s in result.cited}
        citations = [
            {
                "n": i + 1,
                "paper_id": s.paper_id,
                "title": s.paper_title,
                "section_id": s.section_id,
                "section_title": s.section_title,
                "cited": (s.paper_id, s.section_id) in cited_ids,
                # Absolute source offsets so the citation chip can open the
                # reader at the exact evidence span (Phase 3 Task B).
                "char_start": s.char_start,
                "char_end": s.char_end,
                "chunk_index": s.chunk_index,
            }
            for i, s in enumerate(result.sources)
        ]

        grounding_paper_ids = list({s.paper_id for s in result.cited})

        return {
            "answer": result.answer,
            "citations": citations,
            "unverified_quotes": result.unverified_quotes,
            "grounding": {
                "paper_ids": grounding_paper_ids,
                "node_ids": result.grounding_node_ids,
            },
        }

    # -----------------------------------------------------------------
    # /api/paper-projects -- the paper writer (research_companion/paperwriter)
    # -----------------------------------------------------------------
    from research_companion.paperwriter import api as _paper_api

    def _read_handed_over_paper(paper_id: str) -> dict:
        """One model call: the same reading every library paper gets at ingest."""
        override = getattr(app.state, "read_paper_override", None)
        if override is not None:
            return override(paper_id)
        from research_companion.extract import extract_paper
        from research_companion.store import PaperMetadata

        provider, model = _pipeline_provider_model()
        extraction, _usage = extract_paper(PaperMetadata.load(paper_id), provider=provider, model=model)
        return extraction

    _paper_api.register(app, resolve_llm=lambda: _resolve_llm(json_mode=True),
                        model_ready=_llm_provider_configured,
                        require_workspace=require_active_workspace,
                        apply_draft=_apply_draft,
                        read_paper=_read_handed_over_paper)

    # -----------------------------------------------------------------
    # POST /api/compare
    # -----------------------------------------------------------------
    @app.post("/api/compare")
    async def compare(body: _CompareBody) -> dict:
        from research_companion import store
        from research_companion.compare import compare_papers

        paper_a = body.paper_a.strip() if body.paper_a else ""
        paper_b = body.paper_b.strip() if body.paper_b else ""

        if not paper_a or not paper_b:
            raise HTTPException(status_code=400, detail="paper_a and paper_b required")

        if paper_a == paper_b:
            raise HTTPException(status_code=400, detail="Cannot compare a paper to itself")

        # Check existence
        for pid in (paper_a, paper_b):
            if store.PaperMetadata.load(pid) is None:
                raise HTTPException(status_code=404, detail=f"Paper not found: {pid!r}")

        resolved_llm = app.state.llm
        if resolved_llm is None:
            # Narrative summary is prose — never force JSON mode.
            resolved_llm = _resolve_llm(json_mode=False)

        try:
            result = await asyncio.to_thread(
                compare_papers, paper_a, paper_b, llm=resolved_llm
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        return result

    # -----------------------------------------------------------------
    # GET /api/settings
    # -----------------------------------------------------------------
    @app.get("/api/agents")
    async def list_agents_endpoint(paper_id: str | None = None) -> dict:
        """The agent catalogue: what each agent does, costs and hands on.

        Workspace-independent: it describes the product, so it is available
        before any research exists. With ``paper_id``, each agent also carries
        its last result on that paper (done / failed / not run).
        """
        from research_companion.agents.catalog import catalog, handoffs
        from research_companion.agents.runner import lane_summary

        rows = catalog()
        lanes: dict = {}
        if paper_id:
            from research_companion import store
            with suppress(Exception):
                lanes = (store.load_review_report(paper_id) or {}).get("lanes") or {}
        for row in rows:
            if paper_id:
                row["last"] = lane_summary(row["name"], lanes.get(row["name"]))
        return {"agents": rows, "handoffs": handoffs(),
                "model_configured": _llm_provider_configured()}

    @app.get("/api/agents/result", dependencies=[Depends(require_active_workspace)])
    async def agent_result_endpoint(paper_id: str, agent: str) -> dict:
        """Everything one agent's last run on a paper found.

        The listing carries one sentence per agent. This is the rest: each
        reference, test or rule with the reasons the check recorded, and what
        could not be checked counted apart. It reads the saved result; nothing
        is run.
        """
        from research_companion import store
        from research_companion.agents.catalog import catalog
        from research_companion.agents.findings import has_detail, lane_detail

        if not has_detail(agent):
            raise HTTPException(status_code=404,
                                detail="There is no detailed result for that agent.")
        if store.PaperMetadata.load(paper_id) is None:
            raise HTTPException(status_code=404, detail="That paper is not in this research.")
        report = await asyncio.to_thread(store.load_review_report, paper_id) or {}
        lane = (report.get("lanes") or {}).get(agent)
        titles: dict = {}
        if agent == "overlap" and lane:
            with suppress(Exception):
                titles = {p.paper_id: p.title for p in store.list_papers() if p.title}
        detail = lane_detail(agent, lane, titles=titles)
        detail["title"] = next((r["title"] for r in catalog() if r["name"] == agent), agent)
        detail["paper_id"] = paper_id
        return detail

    @app.post("/api/agents/split-reviews")
    async def split_reviews_endpoint(body: _SplitReviewsBody) -> dict:
        """Split pasted reviewer comments into separate concerns.

        Free: the split is done by fixed rules on this machine, no model is
        called and nothing is saved. It exists so the split can be read and
        corrected before a paid run replies to each concern.
        """
        from research_companion.rebuttal.segment import segment_reviews

        text = body.reviews_text or ""
        if len(text) > _MAX_REVIEWS_CHARS:
            raise HTTPException(
                status_code=413,
                detail=f"The reviews are longer than {_MAX_REVIEWS_CHARS:,} characters.")
        concerns = segment_reviews(text) if text.strip() else []
        return {"concerns": [{"reviewer": c.reviewer, "text": c.text} for c in concerns],
                "n": len(concerns)}

    @app.post("/api/agents/run", status_code=202,
              dependencies=[Depends(require_active_workspace)])
    async def run_agents_endpoint(body: _RunAgentsBody) -> dict:
        """Run the chosen agents (and what they depend on) on one paper.

        Refuses up front, with every reason at once, rather than starting a
        run that is bound to fail: unknown agents, missing inputs, a paid
        agent with no model configured, an unknown paper, or a run already in
        progress on the same paper.
        """
        from research_companion import store
        from research_companion.agents.runner import plan_run

        inputs = {"venue": body.venue, "problem_statement": body.problem_statement,
                  "results_folder": body.results_folder,
                  "reviews_text": body.reviews_text}
        if body.concerns is not None:
            inputs["concerns"] = [{"reviewer": c.reviewer, "text": c.text}
                                  for c in body.concerns]
        plan = plan_run(list(body.agents), inputs=inputs)
        problems = list(plan.problems)
        if store.PaperMetadata.load(body.paper_id) is None:
            problems.append("That paper is not in this research.")
        if plan.uses_model and app.state.llm is None and not _llm_provider_configured():
            problems.append("Some of these agents use a model, and no model is set up. "
                            "Add a key in Settings, or choose only free agents.")
        if body.paper_id in app.state.agent_runs:
            problems.append("Agents are already running on this paper.")
        if problems:
            raise HTTPException(status_code=400, detail={"problems": problems})

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        label = f"Running {len(plan.agents)} agent(s)"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "agents",
                                  "label": label, "target": body.paper_id}
        app.state.agent_runs.add(body.paper_id)

        async def _run():
            await _announce_start(job_id, "agents", label, body.paper_id)
            try:
                await _run_agent_plan(body.paper_id, plan, inputs)
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "agents",
                                          "label": label, "target": body.paper_id}
            except Exception as exc:  # noqa: BLE001 - a failed run is reported, not raised
                app.state.jobs[job_id] = {"status": "failed", "detail": str(exc),
                                          "kind": "agents", "label": label,
                                          "target": body.paper_id}
            finally:
                app.state.agent_runs.discard(body.paper_id)
                await _announce_finish(job_id, "agents")

        asyncio.create_task(_run())
        return {"job_id": job_id, "agents": plan.agents, "added": plan.added,
                "uses_model": plan.uses_model, "uses_network": plan.uses_network}

    async def _run_agent_plan(paper_id: str, plan, inputs: dict) -> None:
        """Execute a plan on the Lab's event bus and fold it into the saved review."""
        from research_companion import store
        from research_companion.agents.base import AgentContext
        from research_companion.agents.orchestrator import run_agents
        from research_companion.agents.runner import build_agents, context_data, merge_report
        from research_companion.report import build_report_json

        llm = None
        if plan.uses_model:
            llm = app.state.llm if app.state.llm is not None else _resolve_llm(json_mode=True)
        overrides = app.state.agent_context_overrides or {}
        data = context_data(plan, inputs=inputs, llm=llm,
                            lookup=overrides.get("_lookup"), search=overrides.get("_search"))
        # Agent events go to the same bus as everything else, so progress
        # reaches the browser through the existing event stream.
        ctx = AgentContext(paper_id=paper_id, bus=bus, data=data)
        results = await run_agents(build_agents(plan), ctx)

        meta = await asyncio.to_thread(store.PaperMetadata.load, paper_id)
        fresh = build_report_json(paper_id, meta.title if meta else "", results)
        previous = await asyncio.to_thread(store.load_review_report, paper_id)
        merged = merge_report(previous, fresh)
        await asyncio.to_thread(store.save_review_report, paper_id, merged)

    @app.get("/api/settings")
    async def get_settings_endpoint() -> dict:
        from research_companion.settings import default_downloads_dir, get_settings
        # downloads_dir is "detected, shown, editable" (7.6). The stored value
        # is empty by default precisely so a machine-specific path never ends
        # up in a settings file that gets copied between machines -- so the
        # DETECTED folder is reported alongside it (read-only; it is not a
        # setting) and the Settings field can show what is actually in use.
        return {**get_settings(), "downloads_dir_detected": default_downloads_dir()}

    # -----------------------------------------------------------------
    # PUT /api/settings
    # -----------------------------------------------------------------
    @app.put("/api/settings")
    async def put_settings_endpoint(body: _SettingsPatchBody) -> dict:
        from research_companion.settings import SettingsError, update_settings

        # Build a patch dict from only the explicitly provided (non-None) fields.
        # Note: model=None is a valid value (means "remove model override"), so we
        # use model_fields_set (pydantic v2) or __fields_set__ (pydantic v1) to
        # distinguish "not provided" from "set to None".
        try:
            # Pydantic v2
            provided = body.model_fields_set
        except AttributeError:
            # Pydantic v1
            provided = body.__fields_set__  # type: ignore[attr-defined]

        patch: dict = {}
        for field in provided:
            patch[field] = getattr(body, field)

        if not patch:
            # Nothing to update — return current settings
            from research_companion.settings import get_settings
            return get_settings()

        try:
            return update_settings(patch)
        except SettingsError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # -----------------------------------------------------------------
    # /api/meaning -- matching passages by meaning (research_companion/meaning.py)
    # -----------------------------------------------------------------
    @app.get("/api/meaning/status")
    async def meaning_status() -> dict:
        from research_companion import meaning

        return await asyncio.to_thread(meaning.status)

    @app.post("/api/meaning/prepare", dependencies=[Depends(require_active_workspace)])
    async def meaning_prepare() -> dict:
        """Embed the papers that have no vectors for the current model.

        Free: runs on this machine, or through the owner's own token when
        they set one and switched the local model off. Can take minutes.
        """
        from research_companion import meaning

        return await asyncio.to_thread(meaning.prepare)

    # -----------------------------------------------------------------
    # GET /api/suggestions[?status=]
    # -----------------------------------------------------------------
    @app.get("/api/suggestions")
    async def get_suggestions(status: str | None = None) -> dict:
        from research_companion import store
        from research_companion.suggestions import load_suggestions

        _empty_counts = {"open": 0, "addressed": 0, "dismissed": 0}

        draft_id = store.get_draft_paper_id()
        if draft_id is None:
            return {"draft_paper_id": None, "suggestions": [], "counts": _empty_counts}

        payload = await asyncio.to_thread(load_suggestions, draft_id)
        if payload is None:
            return {"draft_paper_id": draft_id, "suggestions": [], "counts": _empty_counts}

        sugs_all = payload.get("suggestions", [])
        counts = {
            "open": sum(1 for s in sugs_all if s.get("status") == "open"),
            "addressed": sum(1 for s in sugs_all if s.get("status") == "addressed"),
            "dismissed": sum(1 for s in sugs_all if s.get("status") == "dismissed"),
        }

        sugs = [s for s in sugs_all if s.get("status") == status] if status is not None else sugs_all

        return {"draft_paper_id": draft_id, "suggestions": sugs, "counts": counts}

    # -----------------------------------------------------------------
    # POST /api/suggestions/regenerate
    # -----------------------------------------------------------------
    @app.post("/api/suggestions/regenerate", dependencies=[Depends(require_active_workspace)])
    async def regenerate_suggestions(body: _RegenerateBody) -> dict:
        from research_companion import store
        from research_companion.agents.events import SuggestionsUpdated
        from research_companion.suggestions import generate_suggestions

        draft_id = store.get_draft_paper_id()
        if not draft_id:
            raise HTTPException(status_code=400, detail="No draft configured.")

        # A missing review report is fine: alignment- and gap-derived suggestions
        # are still valid (generate_suggestions tolerates report=None).
        report = store.load_review_report(draft_id)

        papers = store.list_papers()
        alignments = []
        for meta in papers:
            if meta.paper_id == draft_id:
                continue
            al = store.load_alignment(meta.paper_id, draft_paper_id=draft_id)
            if al is not None:
                alignments.append(al)

        if body.include_llm:
            resolved_llm = app.state.llm
            if resolved_llm is None:
                try:
                    resolved_llm = _resolve_llm(json_mode=True)
                except Exception:
                    resolved_llm = None
        else:
            resolved_llm = None

        payload = await asyncio.to_thread(
            generate_suggestions,
            draft_id=draft_id,
            report=report,
            alignments=alignments,
            llm=resolved_llm,
            include_llm=body.include_llm,
        )

        sugs = payload.get("suggestions", [])
        counts = {
            "open": sum(1 for s in sugs if s.get("status") == "open"),
            "addressed": sum(1 for s in sugs if s.get("status") == "addressed"),
            "dismissed": sum(1 for s in sugs if s.get("status") == "dismissed"),
        }
        await bus.publish(SuggestionsUpdated(
            draft_paper_id=draft_id,
            open=counts["open"],
            addressed=counts["addressed"],
            dismissed=counts["dismissed"],
        ))

        # Same contract as GET /api/suggestions: payload + counts.
        return {**payload, "counts": counts}

    # -----------------------------------------------------------------
    # POST /api/suggestions/{sug_id}/dismiss
    # -----------------------------------------------------------------
    @app.post("/api/suggestions/{sug_id}/dismiss", dependencies=[Depends(require_active_workspace)])
    async def dismiss_suggestion_endpoint(sug_id: str) -> dict:
        from research_companion import store
        from research_companion.agents.events import SuggestionsUpdated
        from research_companion.suggestions import dismiss_suggestion, load_suggestions

        try:
            updated = await asyncio.to_thread(dismiss_suggestion, sug_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"Suggestion not found: {sug_id!r}") from exc

        draft_id = store.get_draft_paper_id()
        if draft_id is not None:
            payload = await asyncio.to_thread(load_suggestions, draft_id)
            if payload is not None:
                sugs = payload.get("suggestions", [])
                await bus.publish(SuggestionsUpdated(
                    draft_paper_id=draft_id,
                    open=sum(1 for s in sugs if s.get("status") == "open"),
                    addressed=sum(1 for s in sugs if s.get("status") == "addressed"),
                    dismissed=sum(1 for s in sugs if s.get("status") == "dismissed"),
                ))

        # Journey: log suggestion_dismissed event (non-fatal)
        try:
            from research_companion.journey import log_event as _log_journey_event
            await asyncio.to_thread(
                _log_journey_event,
                "suggestion_dismissed",
                {
                    "suggestion_id": sug_id,
                    "suggestion_title": updated.get("title", ""),
                },
            )
        except Exception:  # noqa: BLE001
            pass

        return updated

    # -----------------------------------------------------------------
    # Workspaces — one isolated research per workspace (W4-B4)
    # -----------------------------------------------------------------
    def _ws_http(exc: Exception):
        status = getattr(exc, "status", 400)
        return HTTPException(status_code=status, detail=str(exc))

    @app.get("/api/workspaces")
    async def get_workspaces() -> dict:
        from research_companion import workspaces
        return await asyncio.to_thread(workspaces.list_workspaces)

    @app.post("/api/workspaces", status_code=201)
    async def create_workspace_ep(body: _WorkspaceCreateBody) -> dict:
        from research_companion import workspaces
        try:
            return await asyncio.to_thread(workspaces.create_workspace, body.name)
        except workspaces.WorkspaceError as exc:
            raise _ws_http(exc) from exc

    @app.patch("/api/workspaces/{ws_id}")
    async def patch_workspace_ep(ws_id: str, body: _WorkspacePatchBody) -> dict:
        from research_companion import workspaces
        try:
            return await asyncio.to_thread(
                workspaces.update_workspace, ws_id,
                name=body.name, archived=body.archived)
        except workspaces.WorkspaceError as exc:
            raise _ws_http(exc) from exc

    @app.post("/api/workspaces/{ws_id}/activate")
    async def activate_workspace_ep(ws_id: str) -> dict:
        from research_companion import store, workspaces
        from research_companion.agents.events import EventLog, WorkspaceChanged

        # Running pipelines write to the OLD workspace's paths — refuse to
        # switch under them.
        if any(j.get("status") == "running" for j in app.state.jobs.values()):
            raise HTTPException(
                status_code=409,
                detail="A job is still running — wait for it to finish "
                       "before switching research.")

        try:
            result = await asyncio.to_thread(workspaces.activate_workspace, ws_id)
        except workspaces.WorkspaceError as exc:
            raise _ws_http(exc) from exc

        # Repoint the persistent event log (skip for test buses without one)
        if bus._log is not None:
            bus.set_log(EventLog(store.papergraph_dir() / "lab_events.jsonl"))
        # The SSE stream must not replay the previous workspace's events
        bus.history.clear()
        app.state.recorder.reset()
        await bus.publish(WorkspaceChanged(workspace_id=ws_id))

        # Switching to a stale workspace backfills its weak-metadata papers
        # once (non-fatal — must never break activation).
        with suppress(Exception):
            asyncio.create_task(app.state._trigger_backfill())

        return {**result, "reload": True}

    @app.delete("/api/workspaces/{ws_id}")
    async def delete_workspace_ep(ws_id: str) -> dict:
        from research_companion import store, workspaces
        from research_companion.agents.events import EventLog, WorkspaceChanged

        # Running pipelines write to the OLD workspace's paths — refuse to
        # switch under them.
        if any(j.get("status") == "running" for j in app.state.jobs.values()):
            raise HTTPException(
                status_code=409,
                detail="A job is still running — wait for it to finish "
                       "before switching research.")

        try:
            result = await asyncio.to_thread(workspaces.delete_workspace, ws_id)
        except workspaces.WorkspaceError as exc:
            raise _ws_http(exc) from exc

        if result["switched"]:
            # Repoint the persistent event log (skip for test buses without one).
            # None active (last workspace just deleted) detaches the log entirely.
            if bus._log is not None:
                new_dir = store.papergraph_dir()
                bus.set_log(EventLog(new_dir / "lab_events.jsonl") if new_dir is not None else None)
            # The SSE stream must not replay the previous workspace's events
            bus.history.clear()
            app.state.recorder.reset()
            await bus.publish(WorkspaceChanged(workspace_id=result["active"]))

        return result

    # -----------------------------------------------------------------
    # GET /api/views
    # -----------------------------------------------------------------
    @app.get("/api/views")
    async def list_views_endpoint() -> dict:
        from research_companion.views import list_views

        return {"views": await asyncio.to_thread(list_views)}

    # -----------------------------------------------------------------
    # POST /api/views
    # -----------------------------------------------------------------
    @app.post("/api/views", status_code=201, dependencies=[Depends(require_active_workspace)])
    async def create_view_endpoint(body: _CreateViewBody) -> dict:
        from research_companion.views import ViewError, save_view

        try:
            return await asyncio.to_thread(
                save_view,
                body.name,
                source=body.source,
                node_ids=body.node_ids,
                pinned=body.pinned,
            )
        except ViewError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # -----------------------------------------------------------------
    # PATCH /api/views/{view_id}
    # -----------------------------------------------------------------
    @app.patch("/api/views/{view_id}", dependencies=[Depends(require_active_workspace)])
    async def update_view_endpoint(view_id: str, body: _PatchViewBody) -> dict:
        from research_companion.views import ViewError, get_view, update_view

        # Distinguish 404 (unknown) from 400 (validation) by checking existence first.
        existing = await asyncio.to_thread(get_view, view_id)
        if existing is None:
            raise HTTPException(status_code=404, detail=f"No view found with id {view_id!r}")

        try:
            # Extract only the explicitly provided fields (pydantic v2 / v1 compat)
            try:
                provided = body.model_fields_set
            except AttributeError:
                provided = body.__fields_set__  # type: ignore[attr-defined]

            kwargs: dict = {}
            if "name" in provided:
                kwargs["name"] = body.name
            if "pinned" in provided:
                kwargs["pinned"] = body.pinned

            return await asyncio.to_thread(update_view, view_id, **kwargs)
        except ViewError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    # -----------------------------------------------------------------
    # DELETE /api/views/{view_id}
    # -----------------------------------------------------------------
    @app.delete("/api/views/{view_id}", dependencies=[Depends(require_active_workspace)])
    async def delete_view_endpoint(view_id: str) -> dict:
        from research_companion.views import delete_view, get_view

        existing = await asyncio.to_thread(get_view, view_id)
        if existing is None:
            raise HTTPException(status_code=404, detail=f"No view found with id {view_id!r}")

        removed = await asyncio.to_thread(delete_view, view_id)
        return {"removed": removed}

    # -----------------------------------------------------------------
    # GET /api/views/{view_id}/graph
    # -----------------------------------------------------------------
    @app.get("/api/views/{view_id}/graph")
    async def get_view_graph_endpoint(view_id: str) -> dict:
        from research_companion.views import ViewError, view_graph

        try:
            return await asyncio.to_thread(view_graph, view_id)
        except ViewError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    def _cached_gap_themes() -> list[dict]:
        """Return the cached gap-theme synthesis' themes list, or [] when there is
        no cache or it is stale against the current gap/resolution/papers/
        synthesis-prompt shas. Additive: GET /api/gaps must never fail over this
        — an empty/stale cache degrades to a clean [] rather than raising."""
        from research_companion import store
        from research_companion.gaps import _papers_sha
        from research_companion.prompts import (
            gap_prompt_sha256,
            gap_resolution_prompt_sha256,
            gap_synthesis_prompt_sha256,
        )

        cached = store.load_gap_synthesis()
        if cached is None:
            return []
        all_papers = store.list_papers()
        p_sha = _papers_sha([m.paper_id for m in all_papers])
        fresh = (
            cached.get("gap_prompt_sha256") == gap_prompt_sha256()
            and cached.get("resolution_prompt_sha256") == gap_resolution_prompt_sha256()
            and cached.get("papers_sha256") == p_sha
            and cached.get("synthesis_prompt_sha256") == gap_synthesis_prompt_sha256()
        )
        return cached.get("themes", []) if fresh else []

    # -----------------------------------------------------------------
    # GET /api/gaps
    # -----------------------------------------------------------------
    @app.get("/api/gaps")
    async def get_gaps() -> dict:
        from research_companion.gaps import gaps_overview

        overview = await asyncio.to_thread(gaps_overview)
        overview["themes"] = await asyncio.to_thread(_cached_gap_themes)
        return overview

    # -----------------------------------------------------------------
    # POST /api/gaps/refresh  -> 202 {"job_id"}
    # -----------------------------------------------------------------
    @app.post("/api/gaps/refresh", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def refresh_gaps() -> dict:
        from research_companion.agents.events import GapsUpdated

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        gaps_label = "Analyzing gaps…"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "gaps",
                                  "label": gaps_label, "target": ""}

        async def _run_gaps():
            await _announce_start(job_id, "gaps", gaps_label)
            try:
                from datetime import datetime, timezone

                from research_companion import store
                from research_companion.gaps import (
                    _papers_sha,
                    extract_all_gaps,
                    gaps_overview,
                    resolve_gaps,
                    synthesize_gaps,
                )
                from research_companion.prompts import (
                    gap_prompt_sha256,
                    gap_resolution_prompt_sha256,
                    gap_synthesis_prompt_sha256,
                )

                resolved_llm = app.state.llm
                if resolved_llm is None:
                    resolved_llm = _resolve_llm(json_mode=True)

                await asyncio.to_thread(extract_all_gaps, llm=resolved_llm)
                await asyncio.to_thread(resolve_gaps, llm=resolved_llm)

                overview = await asyncio.to_thread(gaps_overview)
                n_gaps = sum(
                    len(p.get("gaps", [])) for p in overview.get("papers", [])
                )
                n_open = sum(
                    1
                    for p in overview.get("papers", [])
                    for g in p.get("gaps", [])
                    if g.get("resolution", {}).get("status") == "open"
                )

                synthesis = await asyncio.to_thread(synthesize_gaps, overview, llm=resolved_llm)
                all_papers = await asyncio.to_thread(store.list_papers)
                p_sha = _papers_sha([m.paper_id for m in all_papers])
                await asyncio.to_thread(store.save_gap_synthesis, {
                    "gap_prompt_sha256": gap_prompt_sha256(),
                    "resolution_prompt_sha256": gap_resolution_prompt_sha256(),
                    "papers_sha256": p_sha,
                    "synthesis_prompt_sha256": gap_synthesis_prompt_sha256(),
                    "computed_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
                    "themes": synthesis.get("themes", []),
                })
                n_themes = len(synthesis.get("themes", []))

                await bus.publish(GapsUpdated(n_gaps=n_gaps, n_open=n_open, n_themes=n_themes))
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "gaps",
                                          "label": gaps_label, "target": ""}
            except Exception as exc:  # noqa: BLE001
                app.state.jobs[job_id] = {
                    "status": "failed",
                    "detail": str(exc),
                    "kind": "gaps",
                    "label": gaps_label, "target": "",
                }
            finally:
                await _announce_finish(job_id, "gaps")

        asyncio.create_task(_run_gaps())
        return {"job_id": job_id}

    # -----------------------------------------------------------------
    # GET /api/report  (Deep-Research Report, 2e-1 -- read-only, never 500s)
    # -----------------------------------------------------------------
    @app.get("/api/report")
    async def get_report() -> dict:
        from research_companion import store

        try:
            cached = await asyncio.to_thread(store.load_report)
            if cached is None:
                return {"topic": "", "sections": [], "question_count": 0, "stale": False,
                        "coverage": None, "coverage_generated_from": None, "plan": None}

            from research_companion.gaps import _papers_sha
            from research_companion.prompts import report_questions_prompt_sha256

            all_papers = await asyncio.to_thread(store.list_papers)
            p_sha = _papers_sha([m.paper_id for m in all_papers])
            generated_from = cached.get("generated_from")
            generated_from = generated_from if isinstance(generated_from, dict) else {}
            stale = (
                generated_from.get("papers_sha256") != p_sha
                or generated_from.get("report_questions_prompt_sha256") != report_questions_prompt_sha256()
            )
            sections = cached.get("sections")
            coverage = cached.get("coverage")
            plan = cached.get("plan")
            return {
                "topic": cached.get("topic", "") or "",
                "sections": sections if isinstance(sections, list) else [],
                "question_count": cached.get("question_count", 0) or 0,
                "stale": stale,
                "coverage": coverage if isinstance(coverage, dict) else None,
                "coverage_generated_from": cached.get("coverage_generated_from") or None,
                "plan": plan if isinstance(plan, dict) else None,
            }
        except Exception:  # noqa: BLE001 — GET /api/report must never 500
            return {"topic": "", "sections": [], "question_count": 0, "stale": False,
                    "coverage": None, "coverage_generated_from": None, "plan": None}

    # -----------------------------------------------------------------
    # GET /api/report/export  (Deep-Research Report Export, 2e-5)
    # UNGUARDED, read-only, never-500 -- mirrors GET /api/notes/export.
    # No active workspace / no saved report both degrade to {"markdown": ""},
    # never a 409/500. Additive: no change to GET /api/report's own shape.
    # -----------------------------------------------------------------
    @app.get("/api/report/export")
    async def export_report_endpoint() -> dict:
        from research_companion import report_export, store
        try:
            report = await asyncio.to_thread(store.load_report)
            return {"markdown": report_export.report_to_markdown(report) if isinstance(report, dict) else ""}
        except Exception:  # noqa: BLE001 — read-only export must never 500
            return {"markdown": ""}

    # -----------------------------------------------------------------
    # POST /api/report/plan  (Editable Research Plan, 2e-4)
    # SYNCHRONOUS -- one LLM call, seconds, like /api/directions -- NOT a
    # background job. Guarded (MUTATING: saves a draft plan). Never 500s:
    # an LLM/parse failure or any internal exception returns 200
    # {"ok": False, "error": ...}. On success, saves a FRESH plan-only
    # artifact (deliberately no "sections" -- a new plan supersedes any
    # old answered report) and publishes ReportUpdated so other tabs/
    # sessions refetch.
    # -----------------------------------------------------------------
    @app.post("/api/report/plan", dependencies=[Depends(require_active_workspace)])
    async def post_report_plan(body: _ReportPlanBody) -> dict:
        topic = (body.topic or "").strip()

        try:
            from research_companion import deep_research, store
            from research_companion.agents.events import ReportUpdated
            from research_companion.graph import load_graph
            from research_companion.prompts import extraction_prompt_sha256

            def _library_papers() -> list:
                prompt_sha = extraction_prompt_sha256()
                out = []
                for meta in store.list_papers():
                    ext = store.load_extraction(meta.paper_id, prompt_sha=prompt_sha)
                    concepts = [c.get("name", "") for c in (ext or {}).get("concepts", []) if c.get("name")]
                    out.append({
                        "paper_id": meta.paper_id, "title": meta.title, "year": meta.year,
                        "abstract": meta.abstract, "concepts": concepts,
                    })
                return out

            resolved_llm = app.state.llm
            if resolved_llm is None:
                resolved_llm = _resolve_llm(json_mode=True)

            library_papers = await asyncio.to_thread(_library_papers)
            loaded_graph = await asyncio.to_thread(load_graph)

            q_result = await asyncio.to_thread(
                deep_research.generate_questions,
                topic, library_papers=library_papers, graph=loaded_graph, llm=resolved_llm,
            )
            questions = q_result.get("questions") or []
            if q_result.get("llm_error") or not questions:
                error = q_result.get("llm_error") or "No investigation questions could be generated."
                return {"ok": False, "error": f"Plan generation failed: {error}"}

            normalized = deep_research._normalize_plan_questions(questions)
            plan = {"topic": topic, "questions": normalized, "status": "draft"}
            await asyncio.to_thread(store.save_report, {"topic": topic, "plan": plan})

            await bus.publish(ReportUpdated(question_count=0, topic=topic))
        except Exception as exc:
            return {"ok": False, "error": f"Plan generation failed: {exc}"}

        return {"ok": True, "plan": plan}

    # -----------------------------------------------------------------
    # POST /api/report/refresh  -> 202 {"job_id"}  (Deep-Research Report, 2e-1)
    # -----------------------------------------------------------------
    @app.post("/api/report/refresh", status_code=202, dependencies=[Depends(require_active_workspace)])
    async def refresh_report(body: _ReportBody) -> dict:
        topic = (body.topic or "").strip()

        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        report_label = "Generating report…"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "report",
                                  "label": report_label, "target": ""}

        async def _run_report():
            await _announce_start(job_id, "report", report_label)
            try:
                import hashlib

                from research_companion import deep_research, store
                from research_companion.agents.events import ReportUpdated
                from research_companion.gaps import _papers_sha
                from research_companion.graph import load_graph
                from research_companion.prompts import (
                    extraction_prompt_sha256,
                    report_questions_prompt_sha256,
                )
                from research_companion.qa import answer as qa_answer_fn

                def _library_papers() -> list:
                    prompt_sha = extraction_prompt_sha256()
                    out = []
                    for meta in store.list_papers():
                        ext = store.load_extraction(meta.paper_id, prompt_sha=prompt_sha)
                        concepts = [c.get("name", "") for c in (ext or {}).get("concepts", []) if c.get("name")]
                        out.append({
                            "paper_id": meta.paper_id, "title": meta.title, "year": meta.year,
                            "abstract": meta.abstract, "concepts": concepts,
                        })
                    return out

                resolved_llm = app.state.llm
                if resolved_llm is None:
                    resolved_llm = _resolve_llm(json_mode=True)

                # Answering is PROSE (QA_PROMPT ends "Answer (cite [S#] ...)"),
                # so it must not run under a forced JSON response format:
                # OpenAI rejects json_object mode outright unless the message
                # contains the word "json", and even where it is accepted the
                # format mangles the cited free text. Question generation above
                # stays in JSON mode; only the answering path is prose.
                answer_llm = app.state.llm
                if answer_llm is None:
                    answer_llm = _resolve_llm(json_mode=False)

                library_papers = await asyncio.to_thread(_library_papers)
                loaded_graph = await asyncio.to_thread(load_graph)

                # Editable Research Plan (2e-4): a non-empty body.questions
                # means the user reviewed/edited a generated plan (or wrote
                # their own) -- skip generate_questions entirely (the
                # "cheaper: one LLM call to plan, answer only what you
                # approved" guarantee) and answer exactly those questions.
                # Omitted/empty preserves the 2e-1 one-shot behavior
                # UNCHANGED -- this is the backward-compatibility guarantee.
                if isinstance(body.questions, list) and len(body.questions) > 0:
                    questions = deep_research._normalize_plan_questions(body.questions)
                    if not questions:
                        app.state.jobs[job_id] = {
                            "status": "failed",
                            "detail": "No usable investigation questions were provided.",
                            "kind": "report", "label": report_label, "target": "",
                        }
                        return
                else:
                    q_result = await asyncio.to_thread(
                        deep_research.generate_questions,
                        topic, library_papers=library_papers, graph=loaded_graph, llm=resolved_llm,
                    )
                    questions = q_result.get("questions") or []
                    if q_result.get("llm_error") or not questions:
                        error = q_result.get("llm_error") or "No investigation questions could be generated."
                        app.state.jobs[job_id] = {
                            "status": "failed", "detail": error, "kind": "report",
                            "label": report_label, "target": "",
                        }
                        return

                n = len(questions)
                progress = {"i": 0}

                def _answer_fn(q: str):
                    progress["i"] += 1
                    app.state.jobs[job_id]["detail"] = f"Answering {progress['i']}/{n}"
                    return qa_answer_fn(q, llm=answer_llm, paper_ids=None)

                all_papers = await asyncio.to_thread(store.list_papers)
                p_sha = _papers_sha([m.paper_id for m in all_papers])
                generated_shas = {
                    "topic_sha256": hashlib.sha256(topic.encode("utf-8")).hexdigest(),
                    "papers_sha256": p_sha,
                    "report_questions_prompt_sha256": report_questions_prompt_sha256(),
                }

                report = await asyncio.to_thread(
                    deep_research.build_report, topic, questions,
                    answer_fn=_answer_fn, generated_shas=generated_shas,
                )

                # Editable Research Plan (2e-4): stamp the EXACT plan that
                # was answered (whether user-edited or freshly generated)
                # so the report always records what actually ran, distinct
                # from a not-yet-run "draft" saved by POST /api/report/plan.
                report["plan"] = {"topic": topic, "questions": questions, "status": "answered"}

                # Coverage / Saturation (2e-3) -- LLM-FREE, always-on: folded
                # directly into refresh (no new endpoint, no opt-in gate).
                # coverage.score_report NEVER raises on its own, but this is
                # wrapped defensively too -- a coverage failure must NEVER
                # fail the report job; the report simply saves without it.
                try:
                    from research_companion import coverage
                    report = await asyncio.to_thread(coverage.score_report, report)
                except Exception:  # noqa: BLE001
                    pass

                await asyncio.to_thread(store.save_report, report)

                await bus.publish(ReportUpdated(
                    question_count=report.get("question_count", 0), topic=topic,
                ))
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "report",
                                          "label": report_label, "target": ""}
            except Exception as exc:  # noqa: BLE001
                app.state.jobs[job_id] = {
                    "status": "failed", "detail": str(exc), "kind": "report",
                    "label": report_label, "target": "",
                }
            finally:
                await _announce_finish(job_id, "report")

        asyncio.create_task(_run_report())
        return {"job_id": job_id}

    # -----------------------------------------------------------------
    # POST /api/report/score-evidence -> 202 {"job_id"}
    # (Report Evidence Scoring / RCS, 2e-2 -- opt-in, guarded, never-crash)
    # -----------------------------------------------------------------
    @app.post("/api/report/score-evidence", status_code=202,
              dependencies=[Depends(require_active_workspace)])
    async def score_evidence() -> dict:
        app.state.job_counter += 1
        job_id = f"job-{app.state.job_counter}"
        score_label = "Scoring evidence…"
        app.state.jobs[job_id] = {"status": "running", "detail": None, "kind": "report_rcs",
                                  "label": score_label, "target": ""}

        async def _run_score_evidence():
            await _announce_start(job_id, "report_rcs", score_label)
            try:
                from research_companion import rcs, store
                from research_companion.agents.events import ReportUpdated

                report = await asyncio.to_thread(store.load_report)
                sections = report.get("sections") if isinstance(report, dict) else None
                if not isinstance(sections, list) or not sections:
                    app.state.jobs[job_id] = {
                        "status": "failed", "detail": "Generate a report first.",
                        "kind": "report_rcs", "label": score_label, "target": "",
                    }
                    return

                resolved_llm = app.state.llm
                if resolved_llm is None:
                    resolved_llm = _resolve_llm(json_mode=True)

                def _progress(j: int, m: int) -> None:
                    app.state.jobs[job_id]["detail"] = f"Scoring evidence {j}/{m}"

                scored = await asyncio.to_thread(
                    rcs.score_report, report, llm=resolved_llm, progress=_progress,
                )
                await asyncio.to_thread(store.save_report, scored)

                await bus.publish(ReportUpdated(
                    question_count=scored.get("question_count", 0) or 0,
                    topic=scored.get("topic", "") or "",
                ))
                app.state.jobs[job_id] = {"status": "done", "detail": None, "kind": "report_rcs",
                                          "label": score_label, "target": ""}
            except Exception as exc:  # noqa: BLE001 — this job must never crash the server
                app.state.jobs[job_id] = {
                    "status": "failed", "detail": str(exc), "kind": "report_rcs",
                    "label": score_label, "target": "",
                }
            finally:
                await _announce_finish(job_id, "report_rcs")

        asyncio.create_task(_run_score_evidence())
        return {"job_id": job_id}

    # -----------------------------------------------------------------
    # GET /api/temporal
    # -----------------------------------------------------------------
    @app.get("/api/temporal")
    async def get_temporal() -> dict:
        from research_companion.temporal import build_timeline

        return await asyncio.to_thread(build_timeline)

    # -----------------------------------------------------------------
    # GET /api/journey
    # -----------------------------------------------------------------
    @app.get("/api/journey")
    async def get_journey() -> dict:
        from research_companion.journey import journey_summary

        return await asyncio.to_thread(journey_summary)

    # -----------------------------------------------------------------
    # GET /api/search?q=...&k=6
    # -----------------------------------------------------------------
    @app.get("/api/search")
    async def get_search(q: str | None = None, k: int = 6) -> dict:
        from research_companion.qa import build_section_index
        from research_companion.rank import tokenize
        from research_companion.retrieve import rank_units

        if not q or not q.strip():
            raise HTTPException(status_code=400, detail="q is required and must not be empty")

        q = q.strip()
        units = await asyncio.to_thread(build_section_index)
        q_tokens = tokenize(q)
        ranked = await asyncio.to_thread(rank_units, q, q_tokens, units, k=k)

        mode = ranked[0]["mode"] if ranked else "bm25"
        results = [
            {
                "paper_id": r["unit"]["paper_id"],
                "paper_title": r["unit"]["paper_title"],
                "section_id": r["unit"]["section_id"],
                "section_title": r["unit"]["section_title"],
                "score": r["score"],
                "bm25": r["bm25"],
                "cosine": r["cosine"],
                "snippet": r["unit"]["text"][:200],
            }
            for r in ranked
        ]

        return {"query": q, "mode": mode, "results": results}

    # -----------------------------------------------------------------
    # POST /api/converse
    # -----------------------------------------------------------------
    @app.post("/api/converse", dependencies=[Depends(require_active_workspace)])
    async def converse_endpoint(body: _ConverseBody) -> dict:
        from research_companion.converse import ConverseError, converse

        message = body.message.strip() if body.message else ""
        context = body.context or {}
        conversation_id = body.conversation_id

        if not message:
            raise HTTPException(status_code=400, detail="message required")

        ctx_type = context.get("type", "")
        if not ctx_type:
            raise HTTPException(status_code=400, detail="context.type is required")

        resolved_llm = app.state.llm
        if resolved_llm is None:
            resolved_llm = _resolve_llm(json_mode=False)

        try:
            result = await asyncio.to_thread(
                converse,
                message,
                context=context,
                conversation_id=conversation_id,
                llm=resolved_llm,
            )
        except ConverseError as exc:
            raise HTTPException(status_code=exc.status, detail=str(exc)) from exc

        return {
            "answer": result.answer,
            "citations": result.citations,
            "unverified_quotes": result.unverified_quotes,
            "conversation_id": result.conversation_id,
        }

    # -----------------------------------------------------------------
    # GET /api/conversations/{id}
    # -----------------------------------------------------------------
    @app.get("/api/conversations/{conversation_id}")
    async def get_conversation(conversation_id: str) -> dict:
        from research_companion.converse import load_conversation

        data = await asyncio.to_thread(load_conversation, conversation_id)
        if data is None:
            raise HTTPException(
                status_code=404,
                detail=f"Conversation not found: {conversation_id!r}",
            )
        return data

    # -----------------------------------------------------------------
    # DELETE /api/conversations/{id}
    # -----------------------------------------------------------------
    @app.delete("/api/conversations/{conversation_id}", dependencies=[Depends(require_active_workspace)])
    async def delete_conversation_endpoint(conversation_id: str) -> dict:
        from research_companion.converse import delete_conversation

        removed = await asyncio.to_thread(delete_conversation, conversation_id)
        if not removed:
            raise HTTPException(
                status_code=404,
                detail=f"Conversation not found: {conversation_id!r}",
            )
        return {"removed": True}

    # -----------------------------------------------------------------
    # GET /api/events (SSE)
    # -----------------------------------------------------------------
    @app.get("/api/events")
    async def events_stream():
        from fastapi.responses import StreamingResponse

        # Capture done flag at connection time (for test mode)
        _done_flag = app.state._sse_done

        async def gen():
            # Subscribe FIRST so we don't miss events published after this point
            q = bus.subscribe()
            # Snapshot the already-recorded (seq, event) pairs for replay
            snapshot = recorder.snapshot()
            seen_event_ids = {id(e) for _, e in snapshot}
            # Cursor: the number of records we have already yielded (starts after replay)
            cursor = len(snapshot)
            try:
                # Replay pre-connect events with their original seq.
                # WorkspaceChanged is a transient live signal ("reload now"),
                # not state: replaying it to a fresh connection makes every
                # page load reload itself — an infinite flicker loop.
                for seq, event in snapshot:
                    if type(event).__name__ == "WorkspaceChanged":
                        continue
                    data = event_to_dict(event) | {"seq": seq}
                    yield f"data: {json.dumps(data)}\n\n"

                # If done flag is set (test mode), terminate after replaying history
                if _done_flag:
                    return

                # Live stream: serve (seq, event) pairs from the recorder's stream.
                # The recorder's drain() task is the sole seq authority; we wait on
                # its Condition to avoid busy-polling and to guarantee seq consistency
                # across concurrent connections.
                condition = recorder._get_condition()
                last_ping = asyncio.get_event_loop().time()
                while True:
                    # Wait for the recorder to notify us of new events (with timeout
                    # for heartbeat).
                    try:
                        async with condition:
                            await asyncio.wait_for(
                                condition.wait(),
                                timeout=1.0,
                            )
                    except asyncio.TimeoutError:
                        # Emit heartbeat if idle
                        now = asyncio.get_event_loop().time()
                        if now - last_ping >= 15.0:
                            yield ": ping\n\n"
                            last_ping = now
                        continue

                    # Drain any new records the recorder has added since our cursor
                    current_records = recorder.snapshot()
                    while cursor < len(current_records):
                        seq, event = current_records[cursor]
                        cursor += 1
                        if id(event) in seen_event_ids:
                            continue
                        seen_event_ids.add(id(event))
                        data = event_to_dict(event) | {"seq": seq}
                        yield f"data: {json.dumps(data)}\n\n"
                        last_ping = asyncio.get_event_loop().time()
            except asyncio.CancelledError:
                pass
            finally:
                bus.unsubscribe(q)

        return StreamingResponse(gen(), media_type="text/event-stream")

    return app


# ---------------------------------------------------------------------------
# Background task helpers
# ---------------------------------------------------------------------------

async def _run_paper_pipeline(meta, path_str: str, bus: Bus, *,
                              pipeline_overrides: dict | None = None) -> None:
    """Publish PaperAdded and run the full single-paper pipeline for a stored paper."""

    from research_companion.agents.events import JobDone, PaperAdded
    from research_companion.lab import _default_aligner, _default_strengther, ingest_one

    if pipeline_overrides is None:
        pipeline_overrides = {}

    await bus.publish(PaperAdded(
        paper_id=meta.paper_id,
        title=meta.title,
        source=meta.source_url,
    ))

    # Resolve pipeline seams — test overrides take priority
    extractor = pipeline_overrides.get("extractor")
    if extractor is None:
        from research_companion.extract import extract_paper
        extractor = extract_paper

    sectioner = pipeline_overrides.get("sectioner")
    if sectioner is None:
        from research_companion.sections import build_and_save_sections
        sectioner = build_and_save_sections

    aligner = pipeline_overrides.get("aligner", _default_aligner())
    strengther = pipeline_overrides.get("strengther", _default_strengther())

    provider, model = _pipeline_provider_model()

    await ingest_one(
        meta,
        path_str,
        bus=bus,
        provider=provider,
        model=model,
        align=True,
        aligner=aligner,
        strengther=strengther,
        extractor=extractor,
        sectioner=sectioner,
    )

    await bus.publish(JobDone(job="add"))


async def _add_paper_task(target: str, bus: Bus, *, pipeline_overrides: dict | None = None) -> None:
    """Add a paper to the store and run the full single-paper pipeline."""
    from research_companion.fetch import add_paper

    meta = await asyncio.to_thread(add_paper, target)
    # use the target URL/path as the failure key
    await _run_paper_pipeline(meta, target, bus, pipeline_overrides=pipeline_overrides)


async def _upload_paper_task(meta, bus: Bus, *, pipeline_overrides: dict | None = None) -> None:
    """Pipeline for a paper already stored by the upload endpoint."""
    path_str = meta.source_url or meta.paper_id  # upload://<filename> failure key
    await _run_paper_pipeline(meta, path_str, bus, pipeline_overrides=pipeline_overrides)


class _RetryFatalStageFailure(RuntimeError):
    """Raised by _retry_paper_task when ingest_one returns False (a fatal-stage
    failure: extract/sections/graph).

    ingest_one already called store.record_failure(...) and published its own
    IngestFailed for that stage before returning False, so this exception
    carries the already-recorded reason purely to propagate failure up to the
    /retry job wrapper (_run()) — it must NOT be treated as a new failure to
    record or announce again (no second record_failure, no second
    IngestFailed publish).
    """


async def _retry_paper_task(
    path: str,
    paper_id: str,
    bus: Bus,
    *,
    pipeline_overrides: dict | None = None,
) -> None:
    """Re-run the add + full pipeline for a failed paper.

    Raises on add failure so the caller's _run() records "failed" status and
    the failure entry is kept (not cleared). Also raises (as
    _RetryFatalStageFailure) when ingest_one signals a fatal-stage failure via
    its False return, so a fatal-stage retry failure doesn't get treated as
    success by _run() (which would otherwise clear_failure and erase the
    failure record ingest_one just wrote).
    """

    from research_companion import store
    from research_companion.agents.events import IngestFailed, JobDone, PaperAdded
    from research_companion.lab import _default_aligner, _default_strengther, ingest_one

    if pipeline_overrides is None:
        pipeline_overrides = {}

    # Re-attempt add_paper for the path — let errors propagate so the job is
    # recorded as "failed" and the failure entry is preserved.
    from research_companion.fetch import add_local_pdf
    try:
        meta = await asyncio.to_thread(add_local_pdf, path)
    except Exception as exc:
        # add_local_pdf failing again (e.g. "PDF not found: ...") raises before
        # ingest_one ever runs, so none of ingest_one's own IngestFailed
        # publishes fire. Without this, the SSE stream is silent on this path
        # and the Library row (which may show a transient "Retrying..." button
        # state) never re-renders — the failure is real but invisible. Publish
        # here so the frontend's 'papers' topic refreshes and the row reflects
        # the failed status again.
        #
        # Also persist the NEW error via record_failure: without this,
        # GET /api/papers (which reads store.list_failures()) would keep
        # showing whatever reason was recorded on the *previous* failed
        # attempt after a page reload, even though the live SSE event above
        # carries the current one.
        error_str = str(exc)
        store.record_failure(path, {"stage": "add", "error": error_str, "paper_id": paper_id})
        await bus.publish(IngestFailed(
            path=path, stage="add", error=error_str, paper_id=paper_id,
        ))
        raise

    await bus.publish(PaperAdded(
        paper_id=meta.paper_id,
        title=meta.title,
        source="",
    ))

    # Resolve pipeline seams
    extractor = pipeline_overrides.get("extractor")
    if extractor is None:
        from research_companion.extract import extract_paper
        extractor = extract_paper

    sectioner = pipeline_overrides.get("sectioner")
    if sectioner is None:
        from research_companion.sections import build_and_save_sections
        sectioner = build_and_save_sections

    aligner = pipeline_overrides.get("aligner", _default_aligner())
    strengther = pipeline_overrides.get("strengther", _default_strengther())

    provider, model = _pipeline_provider_model()

    ok = await ingest_one(
        meta,
        path,
        bus=bus,
        provider=provider,
        model=model,
        align=True,
        aligner=aligner,
        strengther=strengther,
        extractor=extractor,
        sectioner=sectioner,
    )

    if not ok:
        # Fatal stage (extract/sections/graph) failed. ingest_one already
        # recorded the failure and published its own IngestFailed for that
        # stage -- re-read the persisted reason (rather than fabricating a
        # new one) so the job's "detail" reflects the real cause, falling
        # back to a generic message if the record is somehow missing.
        failures = store.list_failures()
        info = failures.get(path)
        if info is None:
            info = next(
                (v for v in failures.values()
                 if isinstance(v, dict) and v.get("paper_id") == meta.paper_id),
                None,
            )
        reason = info.get("error") if isinstance(info, dict) else None
        raise _RetryFatalStageFailure(reason or "ingest failed")

    await bus.publish(JobDone(job="retry"))


# ---------------------------------------------------------------------------
# LLM resolver (mirrors cli.py / alignment.py pattern)
# ---------------------------------------------------------------------------

def _resolve_llm(*, json_mode: bool = True):
    """Return a real LLM callable using the default provider.

    json_mode=True for JSON-contract callers (alignment); prose callers
    (compare narrative) pass json_mode=False so OpenAI's forced JSON response
    format does not mangle free text.
    """

    from research_companion import llm

    provider, model = _pipeline_provider_model()
    return llm.text_callable(provider, model, json_mode=json_mode)


# ---------------------------------------------------------------------------
# serve_lab (foreground uvicorn)
# ---------------------------------------------------------------------------

def serve_lab(port: int = 8765, *, open_browser: bool = True) -> None:
    """Start the lab server on *port* and optionally open the browser.

    Imports fastapi/uvicorn lazily with a friendly error message.
    """
    try:
        import uvicorn
    except ImportError as exc:
        import sys
        print(
            "research-companion: lab server requires fastapi and uvicorn. "
            "Install with: pip install 'research-companion[server]'",
            file=sys.stderr,
        )
        raise SystemExit(1) from exc

    # Load .env files before starting the server: cwd convention + store .env.
    # Exception-safe: missing files are fine. (stdlib import first per ruff I001)
    try:
        import pathlib as _pathlib

        from research_companion import settings as _settings
        _settings.load_env_file(_pathlib.Path.cwd() / ".env")
        _settings.load_env_file()
    except Exception:  # noqa: BLE001
        pass

    from research_companion.agents.bus import Bus
    from research_companion.agents.events import EventLog
    from research_companion.store import papergraph_dir

    pg = papergraph_dir()
    bus = Bus(log=EventLog(pg / "lab_events.jsonl") if pg is not None else None)
    app = create_lab_app(bus)

    if open_browser:
        async def _open_browser_task():
            import webbrowser
            await asyncio.sleep(1.0)
            webbrowser.open(f"http://127.0.0.1:{port}")

        async def _schedule_open():
            asyncio.create_task(_open_browser_task())

        # Starlette's router.on_startup is a plain list, not a decorator
        app.router.on_startup.append(_schedule_open)

    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
