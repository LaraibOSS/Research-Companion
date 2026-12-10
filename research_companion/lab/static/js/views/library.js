/**
 * views/library.js — Library view: card grid + list toggle, filters, drawer details.
 */

import * as api from '../api.js';
import * as store from '../store.js';
import { renderPaperCard } from '../components/paperCard.js';
import { open as drawerOpen, close as drawerClose } from '../components/drawer.js';
import { showToast } from '../components/toast.js';
import { strengthColor, stanceIcon, escapeHtml, authorsLine, timeAgo } from '../format.js';
import { openModal } from '../components/ingestModal.js';
import { confirmDialog } from '../components/confirmDialog.js';
import { buildRows, sortRows, draftActionFor, formatFailureReason, alignmentNoteModel, DETAILS_ONLY_HINT } from '../libraryHelpers.js';
import { findPdfAffordance, oaLinksLine, pollDecision, acquisitionAllowsHelp } from '../oaLinkHelpers.js';
import { queueRowModel, queueAfterMatches, nextMatchedIds, statusBannerModel, createAcquirePoller } from '../acquireHelpers.js';
import { buildPaperPatch } from '../metadataForm.js';
import { unlinkedCitationOptions } from '../citationsHelpers.js';
import { paperIdsFromDetail } from '../handoffHelpers.js';
import { EXPORT_FORMATS, exportMime, exportToast } from '../exportHelpers.js';

let _el = null;
let _unsubscribe = null;
let _filter = 'all';
let _sort = 'added';
let _openPaperHandler = null; // rc:open-paper listener (kept for unmount cleanup)

// List-view state
let _viewMode   = localStorage.getItem('rc.libraryView') || 'grid'; // 'grid' | 'list'
let _listCol    = 'added';
let _listDir    = 'desc';

// Browser-handoff acquisition state (arm/disarm/poll the click-to-download
// watcher — see acquireHelpers.js and api.js's arm/getAcquireStatus/disarm).
// The poll loop itself (start/stop/give-up bookkeeping) lives in
// acquireHelpers.js's createAcquirePoller — a DOM-free, node-testable
// factory — so this view only wires it to the real fetch + real timers and
// reacts to its callbacks. _acquirePoller is created lazily (see
// _getAcquirePoller) and reused for the life of this module.
let _acquirePoller = null;
let _showNeedsYouHandler = null;  // window listener, removed on unmount
let _acquireMatchedIds = new Set(); // paper_ids the watcher already caught this
                                     // session — hidden from "Needs you" even
                                     // before the eventual papers refresh lands.
                                     // Bounded by acquireHelpers.js's
                                     // nextMatchedIds -- see _renderGrid.
let _acquireLastModel = { armed: false, countdownText: '0:00' }; // survives a _render() rebuild
const _ACQUIRE_POLL_MS = 5000; // modest — this is a countdown display, not a race

export function mount(el) {
  _el = el;
  _render();
  _unsubscribe = store.subscribe(['papers', 'draft'], () => _renderGrid());

  // Listen for paper-source link clicks from the suggestions panel / view.
  // The panel also sets window.__rcPendingPaper before dispatching the event
  // as a fallback in case the event fires before this listener is registered.
  _openPaperHandler = (e) => {
    // Either spelling: five dispatchers sent paper_id against a listener that
    // read paperId, and the mismatch stayed invisible because each of them also
    // wrote the __rcPendingPaper fallback below.
    for (const paperId of paperIdsFromDetail(e && e.detail)) _openDrawer(paperId);
    _drainPendingPaper();
  };
  window.addEventListener('rc:open-paper', _openPaperHandler);

  // The library-gaps notice sends the reader here to act on what is missing.
  _showNeedsYouHandler = () => _selectFilter('needs-you');
  window.addEventListener('rc:show-needs-you', _showNeedsYouHandler);
  // Same arrive-before-mount race as the paper handoff above: the notice
  // changes the hash and then dispatches, so the event can land before this
  // view exists.
  if (window.__rcPendingFilter) {
    const pending = window.__rcPendingFilter;
    window.__rcPendingFilter = null;
    Promise.resolve().then(() => _selectFilter(pending));
  }

  _drainPendingPaper();
}

/**
 * Open whatever a caller left in the module-level handoff.
 *
 * Two races, not one. A caller navigating in from another surface sets this
 * and changes the hash, so the value must survive until this view mounts. A
 * caller already ON this route changes nothing — no hashchange, no remount —
 * so the same value has to be picked up without one. Called from both mount
 * and the event listener for that reason; before, only mount drained it, and
 * from Library itself the click did nothing at all.
 *
 * Accepts a bare id or a list, so Compare can hand over both its papers.
 */
function _drainPendingPaper() {
  const pending = window.__rcPendingPaper;
  if (!pending) return;
  window.__rcPendingPaper = null;
  // Defer until after first render so the papers grid is in the DOM.
  Promise.resolve().then(() => {
    const detail = Array.isArray(pending) ? { paperIds: pending } : { paperId: pending };
    for (const paperId of paperIdsFromDetail(detail)) _openDrawer(paperId);
  });
}

export function unmount() {
  if (_unsubscribe) { _unsubscribe(); _unsubscribe = null; }
  if (_openPaperHandler) {
    window.removeEventListener('rc:open-paper', _openPaperHandler);
    _openPaperHandler = null;
  }
  if (_showNeedsYouHandler) {
    window.removeEventListener('rc:show-needs-you', _showNeedsYouHandler);
    _showNeedsYouHandler = null;
  }
  // Stop polling — the watcher itself keeps running server-side (arming is
  // not tied to this view being mounted), only OUR poll loop tears down.
  // Guarded (not _getAcquirePoller()) so unmounting never CREATES a poller
  // that was never started in the first place.
  if (_acquirePoller) _acquirePoller.stop();
  drawerClose();
  _el = null;
}

// ---------------------------------------------------------------------------
// Full render (called once on mount)
// ---------------------------------------------------------------------------

function _render() {
  if (!_el) return;
  _el.innerHTML = `
    <div class="library-header">
      <div class="library-add-row">
        <input id="lib-add-input" class="add-input" type="text"
               placeholder="arXiv ID, URL, or PDF path..." autocomplete="off">
        <button id="lib-add-btn" class="btn btn-accent">Add</button>
        <button id="lib-ingest-btn" class="btn btn-secondary">Ingest folder...</button>
        <button id="btn-find-all-pdfs" class="btn btn-secondary btn-sm" style="display:none"></button>
        <select id="lib-export" class="lib-export" aria-label="Export the library"
                title="Save the papers in this research as a reference file. Your draft is left out. Every entry is written as a journal article, so check the entry type of preprints and books.">
          <option value="">Export…</option>
          ${EXPORT_FORMATS.map((f) => `<option value="${escapeHtml(f.value)}">${escapeHtml(f.label)}</option>`).join('')}
        </select>
        <div class="lib-view-toggle" role="group" aria-label="View mode">
          <button class="lib-view-btn${_viewMode === 'grid' ? ' lib-view-btn-active' : ''}"
                  id="lib-view-grid" title="Grid view" aria-pressed="${_viewMode === 'grid'}">⊞</button>
          <button class="lib-view-btn${_viewMode === 'list' ? ' lib-view-btn-active' : ''}"
                  id="lib-view-list" title="List view" aria-pressed="${_viewMode === 'list'}">☰</button>
        </div>
        <span id="lib-count" class="lib-count muted" title="Papers in this research (incl. your draft)"></span>
      </div>
      <div class="filter-chips" id="lib-filters">
        <button class="chip chip-active" data-filter="all">All</button>
        <button class="chip" data-filter="strong">Strong</button>
        <button class="chip" data-filter="moderate">Moderate</button>
        <button class="chip" data-filter="weak">Weak</button>
        <button class="chip" data-filter="unscored">Unscored</button>
        <button class="chip" data-filter="failed">Failed</button>
        <button class="chip" data-filter="needs-you">Needs you</button>
      </div>
      <div class="sort-row">
        <label for="lib-sort" class="muted">Sort by:</label>
        <select id="lib-sort">
          <option value="added">Added</option>
          <option value="strength">Strength</option>
          <option value="title">Title</option>
        </select>
      </div>
    </div>
    <div id="lib-grid" class="paper-grid"></div>
  `;

  // Wire filter chips
  _el.querySelector('#lib-filters').addEventListener('click', (e) => {
    const chip = e.target.closest('[data-filter]');
    if (!chip) return;
    _selectFilter(chip.dataset.filter);
  });

  // Wire sort
  _el.querySelector('#lib-sort').addEventListener('change', (e) => {
    _sort = e.target.value;
    _renderGrid();
  });

  // Wire view toggle buttons
  _el.querySelector('#lib-view-grid').addEventListener('click', () => {
    _viewMode = 'grid';
    localStorage.setItem('rc.libraryView', 'grid');
    _render();
  });
  _el.querySelector('#lib-view-list').addEventListener('click', () => {
    _viewMode = 'list';
    localStorage.setItem('rc.libraryView', 'list');
    _render();
  });

  // Wire add button
  _el.querySelector('#lib-add-btn').addEventListener('click', _handleAdd);
  _el.querySelector('#lib-add-input').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') _handleAdd();
  });

  // Export the library as BibTeX / RIS. The select is a menu: it returns to
  // "Export…" whatever happens.
  const exportSel = _el.querySelector('#lib-export');
  if (exportSel) {
    exportSel.addEventListener('change', async () => {
      const format = exportSel.value;
      exportSel.value = '';
      if (!format) return;
      exportSel.disabled = true;
      try {
        const data = await api.exportLibrary(format);
        const msg = exportToast(data);
        if (msg.download) _downloadText(data.content, data.filename, exportMime(format));
        showToast(msg.text, msg.kind);
      } catch (err) {
        showToast(`The library could not be exported: ${err.message || err}`, 'error');
      } finally {
        exportSel.disabled = false;
      }
    });
  }

  // Wire ingest button -> modal
  _el.querySelector('#lib-ingest-btn').addEventListener('click', () => {
    openModal('folder');
  });

  // Wire the "Find PDFs for all missing" sweep button (visibility/label/
  // disabled state are kept in sync by _renderGrid on every papers refresh).
  _wireFindAllPdfsButton(_el.querySelector('#btn-find-all-pdfs'));

  _renderGrid();
}

// ---------------------------------------------------------------------------
// Add handler
// ---------------------------------------------------------------------------

async function _handleAdd() {
  if (!_el) return;
  const input = _el.querySelector('#lib-add-input');
  const target = (input.value || '').trim();
  if (!target) return;

  try {
    const res = await api.addPaper(target);
    input.value = '';
    showToast(`Adding paper — job ${res.job_id}`, 'info');
  } catch (err) {
    showToast(`Failed to add paper: ${err.message}`, 'error');
  }
}

// ---------------------------------------------------------------------------
// Shared remove flow (grid cards, list rows, drawer)
// ---------------------------------------------------------------------------

/**
 * Confirm + delete a paper, update the store, and toast the outcome.
 * @param {string} paperId
 * @param {{ onSuccess?: () => void }} [opts] — e.g. close the drawer
 */
async function removePaperFlow(paperId, { onSuccess } = {}) {
  const ok = await confirmDialog({
    title: `Remove paper ${paperId}?`,
    confirmLabel: 'Remove',
    cancelLabel: 'Cancel',
  });
  if (!ok) return;
  try {
    const res = await api.deletePaper(paperId);
    const s = store.getState();
    s.papers.delete(paperId);
    if (res && res.draft_cleared === true) store.setDraft(null);
    store.notify(['papers']);
    if (onSuccess) onSuccess();
    showToast('Paper removed', 'info');
  } catch (err) {
    showToast(`Remove failed: ${err.message}`, 'error');
  }
}

// ---------------------------------------------------------------------------
// Upload PDF button (shared by grid cards + list rows)
// ---------------------------------------------------------------------------

/**
 * Wire an "Upload PDF" button: click -> hidden file input -> POST the chosen
 * file via api.uploadPaperPdf. Success relies on the same SSE-driven re-render
 * Retry uses (a fresh 'papers' notification replaces this whole card/row), so
 * only the FAILURE path here restores the button — mirrors the Retry wiring
 * above/below.
 * @param {HTMLElement|null} btn
 */
function _wireUploadPdfButton(btn) {
  if (!btn) return;
  btn.addEventListener('click', (e) => {
    e.stopPropagation();
    const pid = btn.dataset.paperId;

    const input = document.createElement('input');
    input.type = 'file';
    input.accept = 'application/pdf,.pdf';
    input.style.display = 'none';

    input.addEventListener('change', async () => {
      const file = input.files && input.files[0];
      input.remove();
      if (!file) return;

      const originalText = btn.textContent;
      btn.disabled = true;
      btn.textContent = 'Uploading…';
      try {
        const res = await api.uploadPaperPdf(pid, file);
        showToast('PDF uploaded. Reading it now.', 'info');
        void res; // job_id not needed here — the 'papers' topic re-render handles the row
      } catch (err) {
        // Upload itself failed (e.g. 400/404/network) — no job was queued,
        // so no re-render is coming. Restore the button.
        btn.disabled = false;
        btn.textContent = originalText;
        showToast(`Upload failed: ${err.message}`, 'error');
      }
    });

    document.body.appendChild(input);
    input.click();
  });
}

// ---------------------------------------------------------------------------
// Find PDF (open-access locator) — single paper + header sweep
// ---------------------------------------------------------------------------

/**
 * Wire a single-paper "Find PDF" button: click -> POST find-pdf, in-flight
 * disabled/relabeled state mirrors the Retry wiring above. Unlike Retry, a
 * search MISS does not emit an ingest_failed/paper_added SSE event (nothing
 * about the paper's pipeline status changed), so the eventual re-render that
 * would show the resulting oa_links never arrives on its own. _watchFindPdfJob
 * below polls the job and explicitly re-fetches /api/papers once it's done,
 * which is what actually makes a miss's oa_links show up in the card.
 * @param {HTMLElement|null} btn
 */
function _wireFindPdfButton(btn) {
  if (!btn) return;
  const originalText = btn.textContent;
  btn.addEventListener('click', async (e) => {
    e.stopPropagation();
    const pid = btn.dataset.paperId;
    btn.disabled = true;
    btn.textContent = 'Finding…';
    try {
      const res = await api.findPdf(pid);
      showToast(`Looking for a PDF — job ${res.job_id}`, 'info');
      _watchFindPdfJob(res.job_id, () => {
        btn.disabled = false;
        btn.textContent = originalText;
      });
    } catch (err) {
      // The request itself failed (e.g. 404/409/network) — no job was
      // queued, so no re-render is coming. Restore the button.
      btn.disabled = false;
      btn.textContent = originalText;
      showToast(`Find PDF failed: ${err.message}`, 'error');
    }
  });
}

const _FIND_PDF_POLL_MS = 1000;

/**
 * Poll GET /api/jobs/{id} until the find-pdf job reaches a terminal status
 * (or the poll loop itself gives up), then refresh the library snapshot so
 * a miss's oa_links (or a hit's new status) show up. A hit re-ingests
 * through the normal pipeline and gets its own SSE-driven re-render too, but
 * polling here is what covers the miss case and keeps this button's success
 * path independent of that pipeline.
 *
 * The per-attempt continue/stop/retry/give-up decision is delegated to the
 * pure `pollDecision` (oaLinkHelpers.js) so it's node-testable; this loop
 * just tracks the two counters it needs (consecutiveFailures, elapsedPolls)
 * and acts on the verdict. Bounded so a job that never reaches a terminal
 * status (e.g. the server-side task wedged) can't poll forever — see
 * pollDecision's docstring for the caps.
 *
 * @param {string} jobId
 * @param {() => void} [onGiveUp] - called (before the final refresh) when
 *   polling stops without ever seeing a terminal status via a normal
 *   success/404 path — i.e. only on the 'give-up' outcome. Lets the caller
 *   restore its OWN button (label included) independently of whether the
 *   final refresh manages to re-render it. Grid cards get replaced wholesale
 *   by the next papers refresh anyway; this is the fallback for when that
 *   refresh itself fails, or for the header sweep button which isn't
 *   replaced (only its disabled/label state is recomputed on refresh).
 */
function _watchFindPdfJob(jobId, onGiveUp) {
  let consecutiveFailures = 0;
  let elapsedPolls = 0;

  const finalRefresh = async () => {
    try {
      const fresh = await api.getPapers();
      _refreshPapers(fresh);
    } catch (err) {
      console.warn('[library] papers refresh after find-pdf failed', err);
    }
  };

  const poll = async () => {
    elapsedPolls += 1;
    let job = null;
    let err = null;
    try {
      job = await api.getJob(jobId);
    } catch (e) {
      err = e;
    }

    if (!err) {
      consecutiveFailures = 0; // any successful poll resets the failure streak
      if (job && job.status !== 'running') {
        // Normal completion (done/failed/etc.) -- not a pollDecision case;
        // see its docstring.
        await finalRefresh();
        return;
      }
    }

    const decision = pollDecision({
      status: job ? job.status : undefined,
      error: err,
      consecutiveFailures,
      elapsedPolls,
    });

    switch (decision) {
      case 'continue':
        setTimeout(poll, _FIND_PDF_POLL_MS);
        return;
      case 'retry-transient':
        consecutiveFailures += 1;
        setTimeout(poll, _FIND_PDF_POLL_MS);
        return;
      case 'stop-404':
        // Job record is genuinely gone (e.g. server restarted mid-poll) --
        // stop and refresh so the button doesn't stay stuck disabled, but no
        // "taking too long" toast: this isn't that case.
        if (onGiveUp) onGiveUp();
        await finalRefresh();
        return;
      case 'give-up':
      default:
        if (onGiveUp) onGiveUp();
        await finalRefresh();
        showToast('Find PDF is taking unusually long — refresh to check its status.', 'info');
        return;
    }
  };

  poll();
}

/**
 * Wire the header "Find PDFs for all missing (n)" sweep button: click ->
 * POST find-pdfs. Disables immediately; re-enabling is handled by
 * _renderGrid (called on every 'papers' notify) recomputing the missing-PDF
 * count and un-disabling the button each time it runs — the same
 * "papers refresh" the single-button watcher triggers once its sweep job
 * finishes (or gives up — see _watchFindPdfJob's onGiveUp, which also
 * re-enables this button directly as a fallback since it isn't replaced by
 * _renderGrid the way a grid card is).
 * @param {HTMLElement|null} btn
 */
function _wireFindAllPdfsButton(btn) {
  if (!btn) return;
  btn.addEventListener('click', async () => {
    btn.disabled = true;
    try {
      const res = await api.findAllPdfs();
      if (res && res.count === 0) {
        showToast('No missing-PDF papers to search', 'info');
        btn.disabled = false; // no job queued — nothing else will re-enable it
      } else {
        showToast(`Finding PDFs for ${res.count} paper(s) — job ${res.job_id}`, 'info');
        _watchFindPdfJob(res.job_id, () => { btn.disabled = false; });
      }
    } catch (err) {
      btn.disabled = false;
      showToast(`Find PDFs failed: ${err.message}`, 'error');
    }
  });
}

// ---------------------------------------------------------------------------
// Browser handoff — "Open at publisher" (Task 10D)
//
// A paper in the "Needs you" queue can't be fetched automatically (a bot
// filter refused an otherwise-open-access download, or the paper is
// paywalled and only the user's own institutional access can get it). The
// button opens the publisher page in the user's OWN browser/tab — their own
// access, their own click — and arms the click-to-download watcher so a PDF
// saved to the downloads folder gets caught and attached to this paper.
// ---------------------------------------------------------------------------

/**
 * Wire an "Open at publisher" button: click -> open its data-url in a new
 * tab, then POST /api/acquire/arm for that one paper. Arming is additive
 * server-side (see api.armAcquire), so clicking several of these in a row
 * accumulates papers in one arming window rather than replacing it.
 * @param {HTMLElement|null} btn
 */
function _wireOpenPublisherButton(btn) {
  if (!btn) return;
  btn.addEventListener('click', async (e) => {
    e.stopPropagation();
    const pid = btn.dataset.paperId;
    const url = btn.dataset.url;
    if (url) window.open(url, '_blank', 'noopener');
    try {
      const res = await api.armAcquire([pid]);
      _acquireLastModel = statusBannerModel(res);
      // One sentence, then silence until something actually happens. The
      // watcher used to render a countdown, a disarm control and a running
      // event log; that was a dashboard for a background errand.
      showToast("Watching your downloads — save the PDF and it'll be added.", 'info');
      _getAcquirePoller().start();
    } catch (err) {
      showToast(`Couldn't start watching for the download: ${err.message}`, 'error');
    }
  });
}

/**
 * Lazily build the shared poller (acquireHelpers.js's createAcquirePoller --
 * the DOM-free loop; see there for start/stop/give-up bookkeeping), wired to
 * the real api.getAcquireStatus and real timers, and built once for the life
 * of this module. Everything DOM/store-shaped that follows a poll -- toasting,
 * updating the banner, bounding _acquireMatchedIds, re-rendering the grid --
 * lives here in onUpdate/onGiveUp; the poller itself knows none of it.
 * @returns {ReturnType<typeof createAcquirePoller>}
 */
function _getAcquirePoller() {
  if (_acquirePoller) return _acquirePoller;
  _acquirePoller = createAcquirePoller({
    fetchStatus: () => api.getAcquireStatus(),
    intervalMs: _ACQUIRE_POLL_MS,
    onUpdate: (model) => {
      _acquireLastModel = model;
      for (const pid of model.matchedPaperIds) _acquireMatchedIds.add(pid);
      for (const msg of model.messages) {
        showToast(msg.text, msg.type === 'success' ? 'info' : 'error');
      }
      // A match (or the window closing, which re-bounds _acquireMatchedIds
      // -- see nextMatchedIds in _renderGrid) can change queue membership --
      // reflect it right away rather than waiting on the retry job's own
      // SSE-driven refresh.
      if (model.matchedPaperIds.length > 0 || !model.armed) _renderGrid();
    },
    onGiveUp: () => {
      // Repeated fetch failures, not a normal expiry/disarm -- stop
      // pretending anything is still armed, and forget every optimistically
      // hidden match rather than let one survive with no signal telling the
      // user why (see nextMatchedIds' docstring for the reasoning).
      _acquireLastModel = { armed: false, countdownText: '0:00' };
      _acquireMatchedIds = new Set();
      _renderGrid();
      showToast('Lost track of the download watcher — reopen "Open at publisher" to re-arm it.', 'error');
    },
  });
  return _acquirePoller;
}

/**
 * Make one filter chip the active one and re-render.
 *
 * Shared by the chip click handler and the library-gaps notice, so both
 * routes leave the view in the same state -- a second implementation would
 * let the notice select a filter the chips did not visibly agree with.
 * @param {string} name — a chip's data-filter value
 */
function _selectFilter(name) {
  if (!_el || !name) return;
  const chip = _el.querySelector(`[data-filter="${name}"]`);
  if (!chip) return;
  _filter = name;
  _el.querySelectorAll('.chip').forEach(c => c.classList.remove('chip-active'));
  chip.classList.add('chip-active');
  _renderGrid();
}

// ---------------------------------------------------------------------------
// Grid render
// ---------------------------------------------------------------------------

function _renderGrid() {
  if (!_el) return;
  const grid = _el.querySelector('#lib-grid');
  if (!grid) return;

  const state = store.getState();
  // Authoritative library total (all papers in this research, any status,
  // including the draft) — the reference count for the whole tool.
  const totalCount = state.papers.size;
  const countEl = _el.querySelector('#lib-count');
  if (countEl) countEl.textContent = `${totalCount} paper${totalCount === 1 ? '' : 's'}`;

  // Bound the optimistic "just matched" set via acquireHelpers.js's
  // nextMatchedIds: drop an id the moment a refresh shows that paper is
  // genuinely no longer a queue member (queueRowModel(p).show === false --
  // the ordinary re-ingest-succeeded case), and forget EVERY id once the
  // arming window itself is over (_acquireLastModel.armed false). That
  // second rule is what actually bounds this -- a paper can be hidden past
  // the point its re-ingest resolves only until the current, user-visible
  // countdown ends, never indefinitely.
  _acquireMatchedIds = nextMatchedIds(_acquireMatchedIds, _acquireLastModel, (pid) => {
    const p = state.papers.get(pid);
    return p ? queueRowModel(p).show : false;
  });

  // "Find PDFs for all missing (n)" — visible only when there's work to do.
  // Counted against ALL papers (not the active filter) so the count always
  // matches what a sweep would actually target. Re-enabling on every refresh
  // here (rather than in the click handler) is what makes the button usable
  // again once a sweep's papers-refresh lands — see _watchFindPdfJob.
  const findAllBtn = _el.querySelector('#btn-find-all-pdfs');
  if (findAllBtn) {
    const missingCount = [...state.papers.values()]
      .filter(p => p.status === 'failed' && acquisitionAllowsHelp(p.acquisition, p.has_pdf)).length;
    if (missingCount > 0) {
      findAllBtn.style.display = '';
      findAllBtn.textContent = `Find PDFs for all missing (${missingCount})`;
      findAllBtn.disabled = false;
    } else {
      findAllBtn.style.display = 'none';
    }
  }

  // "Needs you" chip label — shows the count of papers actually queued for
  // a person to help with (queueAfterMatches, the SAME membership rule —
  // queueRowModel(p).show, minus anything the watcher already caught this
  // session — the filter below applies), so the chip's own count never
  // drifts from what clicking it reveals.
  const needsYouChip = _el.querySelector('[data-filter="needs-you"]');
  if (needsYouChip) {
    const n = queueAfterMatches([...state.papers.values()], _acquireMatchedIds).length;
    needsYouChip.textContent = n > 0 ? `Needs you (${n})` : 'Needs you';
  }

  let papers = [...state.papers.values()];

  // Filter
  if (_filter !== 'all') {
    papers = papers.filter(p => {
      if (_filter === 'failed') return p.status === 'failed';
      if (_filter === 'needs-you') return queueRowModel(p).show && !_acquireMatchedIds.has(p.paper_id);
      const band = p.strength ? p.strength.band : null;
      if (_filter === 'unscored') return !band || p.status === 'processing';
      return band === _filter;
    });
  }

  if (papers.length === 0) {
    grid.className = 'paper-grid';
    grid.innerHTML = `
      <div class="empty-state">
        <div class="empty-icon">📚</div>
        <div class="empty-title">Drop your research into the lab</div>
        <div class="empty-sub muted">Add a paper with an arXiv ID, URL, or PDF path to get started.</div>
        <div class="empty-actions">
          <button class="btn btn-accent" id="empty-add-btn">+ Add paper</button>
          <button class="btn btn-secondary" id="empty-ingest-btn">Ingest folder...</button>
        </div>
      </div>
    `;
    grid.querySelector('#empty-add-btn').addEventListener('click', () => {
      _el && _el.querySelector('#lib-add-input').focus();
    });
    grid.querySelector('#empty-ingest-btn').addEventListener('click', () => {
      openModal('folder');
    });
    return;
  }

  if (_viewMode === 'list') {
    _renderList(grid, papers, state.draftId);
  } else {
    _renderGridCards(grid, papers);
  }
}

// ---------------------------------------------------------------------------
// Grid cards (original view)
// ---------------------------------------------------------------------------

function _renderGridCards(grid, papers) {
  grid.className = 'paper-grid';

  // Sort
  papers.sort((a, b) => {
    if (_sort === 'strength') {
      const ORDER = { strong: 0, moderate: 1, weak: 2, unscored: 3, failed: 4 };
      const aBand = a.strength ? a.strength.band : 'unscored';
      const bBand = b.strength ? b.strength.band : 'unscored';
      return (ORDER[aBand] ?? 99) - (ORDER[bBand] ?? 99);
    }
    if (_sort === 'title') {
      return (a.title || '').localeCompare(b.title || '');
    }
    // default: added order (Map insertion order preserved)
    return 0;
  });

  grid.innerHTML = '';

  for (const paper of papers) {
    const card = renderPaperCard(paper);

    // Retry button
    const retryBtn = card.querySelector('.btn-retry');
    if (retryBtn) {
      retryBtn.addEventListener('click', async (e) => {
        e.stopPropagation();
        const pid = retryBtn.dataset.paperId;
        // Immediate feedback: the click did something, even before the
        // background job (or its failure) comes back over SSE. If the retry
        // succeeds server-side, the eventual re-render (paper_added /
        // alignment_ready / strength_updated / ingest_failed all notify the
        // 'papers' topic this view subscribes to) replaces this whole card,
        // so the disabled/relabeled state here is only ever transient.
        retryBtn.disabled = true;
        retryBtn.textContent = 'Retrying…';
        try {
          const res = await api.retryPaper(pid);
          showToast(`Retrying — job ${res.job_id}`, 'info');
        } catch (err) {
          // The retry request itself failed (e.g. 404/network) — no job was
          // even queued, so no re-render is coming. Restore the button.
          retryBtn.disabled = false;
          retryBtn.textContent = 'Retry';
          showToast(`Retry failed: ${err.message}`, 'error');
        }
      });
    }

    // Upload PDF button (only rendered by paperCard.js for a missing-PDF failure)
    _wireUploadPdfButton(card.querySelector('.btn-upload-pdf'));

    // Find PDF button (only rendered by paperCard.js for a missing-PDF failure)
    _wireFindPdfButton(card.querySelector('.btn-find-pdf'));

    // Open at publisher (only rendered by paperCard.js for a "Needs you"
    // queue row with a URL to send the user to)
    _wireOpenPublisherButton(card.querySelector('.btn-open-publisher'));

    // Read button -> open the paper in the reader.
    const readBtn = card.querySelector('.btn-read');
    if (readBtn) {
      readBtn.addEventListener('click', (e) => {
        e.stopPropagation();  // don't open the drawer
        window.dispatchEvent(new CustomEvent('rc:open-reader', {
          detail: { paperId: paper.paper_id, title: paper.title },
        }));
      });
    }

    // Remove button (on all cards)
    const removeBtn = card.querySelector('.btn-remove');
    if (removeBtn) {
      removeBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        removePaperFlow(removeBtn.dataset.paperId);
      });
    }

    // Click card -> drawer (not for the "Find PDF" links line — those are
    // external anchors meant to navigate, not open the drawer).
    card.addEventListener('click', (e) => {
      if (e.target.closest('button') || e.target.closest('.oa-links')) return;
      _openDrawer(paper.paper_id);
    });
    card.addEventListener('keydown', (e) => {
      if (e.target.closest('button')) return;
      if (e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        _openDrawer(paper.paper_id);
      }
    });

    grid.appendChild(card);
  }
}

// ---------------------------------------------------------------------------
// List table view
// ---------------------------------------------------------------------------

const _LIST_COLS = [
  { key: 'title',    label: 'Title' },
  { key: 'year',     label: 'Year' },
  { key: 'status',   label: 'Status' },
  { key: 'strength', label: 'Strength' },
  { key: 'relation', label: 'Relation' },
  { key: 'added',    label: 'Added' },
];

const STANCE_ICONS = { strengthens: '▲', challenges: '⚡', alternative: '◆' };

function _statusPillHtml(status, failureReason, detailsOnly = false) {
  if (detailsOnly) {
    return `<span class="lib-status-pill lib-status-pill-details" title="${escapeHtml(DETAILS_ONLY_HINT)}">details only</span>`;
  }
  const cls = `lib-status-pill lib-status-pill-${escapeHtml(status)}`;
  // Full (untruncated) reason as a hover tooltip directly on the chip that
  // says "failed" — this is the most discoverable spot for "why".
  const titleAttr = status === 'failed' && failureReason
    ? ` title="${escapeHtml(failureReason)}"`
    : '';
  return `<span class="${cls}"${titleAttr}>${escapeHtml(status)}</span>`;
}

function _renderList(grid, papers, draftId) {
  grid.className = 'lib-table-wrap';

  const rows = sortRows(buildRows(papers, draftId), _listCol, _listDir);

  const headerCells = _LIST_COLS.map(({ key, label }) => {
    const isActive = key === _listCol;
    const arrow = isActive ? ((_listDir === 'asc') ? ' ▲' : ' ▼') : '';
    return `<th class="lib-th${isActive ? ' lib-th-active' : ''}" data-col="${escapeHtml(key)}" role="columnheader" aria-sort="${isActive ? (_listDir === 'asc' ? 'ascending' : 'descending') : 'none'}">${escapeHtml(label)}${arrow}</th>`;
  }).join('') + '<th class="lib-th lib-th-actions" role="columnheader" aria-label="Actions"></th>';

  const rowsHtml = rows.map(row => {
    const draftBadge = row.isDraft ? '<span class="badge badge-draft">★ DRAFT</span> ' : '';
    const strengthTxt = row.strengthBand
      ? escapeHtml(row.strengthBand) + (row.strengthScore != null ? ` (${row.strengthScore.toFixed(2)})` : '')
      : '<span class="muted">—</span>';
    const relationIcon = row.relation ? (STANCE_ICONS[row.relation] || '') : '';
    const relationTxt  = row.relation
      ? `${escapeHtml(relationIcon)} ${escapeHtml(row.relation)}`
      : '<span class="muted">—</span>';
    const addedTxt = row.addedAt ? escapeHtml(timeAgo(row.addedAt)) : '<span class="muted">—</span>';
    const yearTxt  = row.year ? escapeHtml(String(row.year)) : '<span class="muted">—</span>';

    // Failure indicator — short truncated reason under the title, full
    // reason as a tooltip on the row and (mainly) on the status chip itself.
    const failureAttr  = row.failureReason ? ` title="${escapeHtml(row.failureReason)}"` : '';
    const retryBtnHtml = row.status === 'failed'
      ? `<button class="btn btn-sm btn-retry lib-retry-btn" data-paper-id="${escapeHtml(row.paperId)}">Retry</button>`
      : '';
    const uploadPdfBtnHtml = row.detailsOnly
      ? `<button class="btn btn-sm btn-upload-pdf lib-upload-pdf-btn" data-paper-id="${escapeHtml(row.paperId)}" title="${escapeHtml(DETAILS_ONLY_HINT)}">Add PDF</button>`
      : (row.status === 'failed' && acquisitionAllowsHelp(row.acquisition, row.hasPdf)
        ? `<button class="btn btn-sm btn-upload-pdf lib-upload-pdf-btn" data-paper-id="${escapeHtml(row.paperId)}">Upload PDF</button>`
        : '');
    const failureReasonHtml = row.status === 'failed' && row.failureReason
      ? `<div class="lib-failure-reason muted" title="${escapeHtml(row.failureReason)}">${escapeHtml(formatFailureReason(row.failureReason, row.acquisition))}</div>`
      : '';

    // "Needs you" queue row — same rule as paperCard.js's grid version:
    // queueRowModel decides membership from the backend-computed
    // human_can_help flag, never re-derived here. Replaces the generic
    // failure-reason line above when it applies.
    const queueRow = queueRowModel({ acquisition: row.acquisition });
    const queueInfoHtml = queueRow.show
      ? `<div class="acquire-queue-info">
          <div class="acquire-headline">${escapeHtml(queueRow.headline)}</div>
          ${queueRow.detail ? `<div class="acquire-detail muted">${escapeHtml(queueRow.detail)}</div>` : ''}
        </div>`
      : '';
    const openPublisherBtnHtml = queueRow.canOpen
      ? `<button class="btn btn-sm btn-open-publisher lib-open-publisher-btn" data-paper-id="${escapeHtml(row.paperId)}" data-url="${escapeHtml(queueRow.openUrl)}">Open at publisher ↗</button>`
      : '';

    // "Find PDF" affordance — mirrors paperCard.js so a failed, missing-PDF
    // row offers the same open-access search + links as the grid card.
    // findPdfAffordance/oaLinksLine take a paper-shaped object; the row uses
    // camelCase (failureReason/oaLinks/acquisition) so it's adapted here
    // rather than renaming the row's own fields.
    const findPdfState = findPdfAffordance({ status: row.status, failure_reason: row.failureReason, oa_links: row.oaLinks, acquisition: row.acquisition, has_pdf: row.hasPdf });
    const findPdfBtnHtml = findPdfState !== 'hidden'
      ? `<button class="btn btn-sm btn-find-pdf lib-find-pdf-btn" data-paper-id="${escapeHtml(row.paperId)}">Find PDF</button>`
      : '';
    const oaLine = findPdfState === 'button-with-links' ? oaLinksLine(row.oaLinks) : { show: false, items: [] };
    const oaLinksHtml = oaLine.show
      ? `<div class="oa-links muted">Not freely available — try: ${oaLine.items
          .map(l => `<a href="${escapeHtml(l.url)}" target="_blank" rel="noopener">${escapeHtml(l.label)}</a>`)
          .join(', ')}</div>`
      : '';

    // Missing-metadata pill — opens the drawer straight into edit mode.
    const metadataPillHtml = row.needsMetadata
      ? ` <button class="lib-status-pill lib-status-pill-metadata lib-meta-btn" data-paper-id="${escapeHtml(row.paperId)}" title="Missing authors/year — click to add">Needs metadata</button>`
      : '';

    const ocrPillHtml = row.ocrUsed
      ? ` <span class="lib-status-pill lib-status-pill-ocr" title="Read via OCR — scanned PDF${row.parseSource ? ' (' + escapeHtml(row.parseSource) + ')' : ''}">OCR</span>`
      : '';

    // Same marking as the grid card: a refused alignment is not a neutral
    // score, and an abstract-only score is not a full-text one.
    const alignNote = alignmentNoteModel(row.alignmentNote);
    const alignPillHtml = alignNote.show
      ? ` <span class="lib-status-pill lib-status-pill-align ${escapeHtml(alignNote.cls)}" title="${escapeHtml(alignNote.title)}">${escapeHtml(alignNote.label)}</span>`
      : '';

    return `<tr class="lib-row lib-row-${escapeHtml(row.status)}" data-paper-id="${escapeHtml(row.paperId)}"${failureAttr}>
      <td class="lib-td lib-td-title">${draftBadge}${escapeHtml(row.title)}${metadataPillHtml}${ocrPillHtml}${alignPillHtml}${retryBtnHtml}${uploadPdfBtnHtml}${findPdfBtnHtml}${openPublisherBtnHtml}${queueRow.show ? queueInfoHtml : failureReasonHtml}${oaLinksHtml}</td>
      <td class="lib-td lib-td-year">${yearTxt}</td>
      <td class="lib-td lib-td-status">${_statusPillHtml(row.status, row.failureReason, row.detailsOnly)}</td>
      <td class="lib-td lib-td-strength">${strengthTxt}</td>
      <td class="lib-td lib-td-relation">${relationTxt}</td>
      <td class="lib-td lib-td-added">${addedTxt}</td>
      <td class="lib-td lib-td-actions"><button class="btn btn-sm btn-row-read" data-paper-id="${escapeHtml(row.paperId)}" data-title="${escapeHtml(row.title || '')}" title="Read" aria-label="Read paper">Read</button><button class="btn-icon btn-row-remove" data-paper-id="${escapeHtml(row.paperId)}" title="Remove" aria-label="Remove paper">&#128465;</button></td>
    </tr>`;
  }).join('');

  grid.innerHTML = `
    <table class="lib-table" role="grid">
      <thead>
        <tr>${headerCells}</tr>
      </thead>
      <tbody>
        ${rowsHtml}
      </tbody>
    </table>
  `;

  // Wire sortable headers
  grid.querySelectorAll('.lib-th[data-col]').forEach(th => {
    th.addEventListener('click', () => {
      const col = th.dataset.col;
      if (col === _listCol) {
        _listDir = _listDir === 'asc' ? 'desc' : 'asc';
      } else {
        _listCol = col;
        _listDir = 'asc';
      }
      _renderGrid();
    });
  });

  // Wire row clicks -> drawer (not for the "Find PDF" links line — those are
  // external anchors meant to navigate, not open the drawer; see grid guard).
  grid.querySelectorAll('.lib-row').forEach(row => {
    row.addEventListener('click', (e) => {
      if (e.target.closest('button') || e.target.closest('.oa-links')) return;
      _openDrawer(row.dataset.paperId);
    });
  });

  // Wire retry buttons in list
  grid.querySelectorAll('.lib-retry-btn').forEach(btn => {
    btn.addEventListener('click', async (e) => {
      e.stopPropagation();
      const pid = btn.dataset.paperId;
      // Same immediate-feedback + rely-on-re-render pattern as the card
      // variant above (see comment there).
      btn.disabled = true;
      btn.textContent = 'Retrying…';
      try {
        const res = await api.retryPaper(pid);
        showToast(`Retrying — job ${res.job_id}`, 'info');
      } catch (err) {
        btn.disabled = false;
        btn.textContent = 'Retry';
        showToast(`Retry failed: ${err.message}`, 'error');
      }
    });
  });

  // Wire upload-PDF buttons in list
  grid.querySelectorAll('.lib-upload-pdf-btn').forEach(btn => _wireUploadPdfButton(btn));

  // Wire find-PDF buttons in list (same handler + job-polling as the grid)
  grid.querySelectorAll('.lib-find-pdf-btn').forEach(btn => _wireFindPdfButton(btn));

  // Wire open-at-publisher buttons in list (same handler as the grid)
  grid.querySelectorAll('.lib-open-publisher-btn').forEach(btn => _wireOpenPublisherButton(btn));

  // Wire per-row read buttons -> open the paper in the reader.
  grid.querySelectorAll('.btn-row-read').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();  // don't open the drawer
      window.dispatchEvent(new CustomEvent('rc:open-reader', {
        detail: { paperId: btn.dataset.paperId, title: btn.dataset.title || undefined },
      }));
    });
  });

  // Wire per-row remove buttons
  grid.querySelectorAll('.btn-row-remove').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      removePaperFlow(btn.dataset.paperId);
    });
  });

  // Wire "Needs metadata" pills -> open drawer straight into edit mode
  grid.querySelectorAll('.lib-meta-btn').forEach(btn => {
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      _openDrawer(btn.dataset.paperId, { edit: true });
    });
  });
}

// ---------------------------------------------------------------------------
// Drawer
// ---------------------------------------------------------------------------

async function _openDrawer(paperId, { edit = false } = {}) {
  const state = store.getState();
  const paper = state.papers.get(paperId);
  if (!paper) return;

  // Fresh drawer render clears any prior in-progress edit (prevents a stuck
  // guard if the drawer was closed mid-edit via the overlay/close button).
  _metaEditing = false;

  const draftAction = draftActionFor(paperId, state.draftId);

  const bandColor = paper.strength ? strengthColor(paper.strength.band) : strengthColor('unscored');
  const bandLabel = paper.strength ? paper.strength.band : 'unscored';
  const scoreText = paper.strength && paper.strength.score != null
    ? ` · score ${paper.strength.score.toFixed(2)}`
    : '';

  let alignHtml = '';
  let evidenceHtml = '';

  // Try to load alignment
  try {
    const alignment = await api.getPaperAlignment(paperId);
    const sections = alignment.sections || [];
    if (sections.length > 0) {
      alignHtml = `
        <div class="drawer-section">
          <div class="drawer-section-title">Section Alignment</div>
          ${sections.map(sec => `
            <div class="align-chip">
              <span class="stance-icon">${escapeHtml(stanceIcon(sec.relation))}</span>
              <span>${escapeHtml(sec.section_title || sec.section_id || '')}</span>
              <span class="muted">${sec.relevance != null ? (sec.relevance * 100).toFixed(0) + '%' : ''}</span>
            </div>
          `).join('')}
        </div>
      `;

      // Top 3 evidence quotes
      const allEvidence = [];
      for (const sec of sections) {
        for (const ev of (sec.evidence || [])) {
          allEvidence.push({ ...ev, section_title: sec.section_title });
        }
      }
      const top3 = allEvidence.slice(0, 3);
      if (top3.length > 0) {
        evidenceHtml = `
          <div class="drawer-section">
            <div class="drawer-section-title">Evidence</div>
            ${top3.map(ev => `
              <blockquote class="evidence-quote">
                <p>${escapeHtml(ev.quote || ev.text || '')}</p>
                <footer>
                  ${ev.verified
                    ? '<span class="badge badge-ok">✓ verified</span>'
                    : '<span class="badge badge-warn">unverified</span>'}
                  ${ev.section_title ? `<span class="muted">${escapeHtml(ev.section_title)}</span>` : ''}
                </footer>
              </blockquote>
            `).join('')}
          </div>
        `;
      }
    }
  } catch {
    // Alignment not available — no-op
  }

  const html = `
    <div class="drawer-header" id="drawer-meta-header">
      <h2 class="drawer-title">${escapeHtml(paper.title || 'Untitled')}</h2>
      <div class="muted">${escapeHtml(authorsLine(paper.authors || [], paper.year))}</div>
    </div>

    <div class="strength-banner" style="border-left:4px solid ${bandColor}">
      <span class="strength-label" style="color:${bandColor}">${escapeHtml(bandLabel)}</span>
      <span class="muted">${escapeHtml(scoreText)}</span>
    </div>

    ${alignHtml}
    ${evidenceHtml}

    <div class="drawer-section drawer-actions">
      <div class="drawer-section-title">Actions</div>
      <button class="btn btn-secondary btn-full" id="drawer-edit-meta">Edit metadata</button>
      <button class="btn btn-secondary btn-full" id="drawer-link-citation">This is a cited reference…</button>
      <button class="btn btn-secondary btn-full" id="drawer-set-draft">${escapeHtml(draftAction.label)}</button>
      <button class="btn btn-secondary btn-full" id="drawer-read">Read</button>
      <button class="btn btn-secondary btn-full" id="drawer-compare">Compare with...</button>
      <button class="btn btn-secondary btn-full" id="drawer-show-graph">Show in graph</button>
      <button class="btn btn-danger btn-full" id="drawer-remove">Remove</button>
    </div>
  `;

  drawerOpen(html);

  // Wire drawer actions (they attach to #drawer-content)
  const content = document.getElementById('drawer-content');
  if (!content) return;

  content.querySelector('#drawer-set-draft').addEventListener('click', async () => {
    try {
      await api.setDraft(draftAction.next);
      store.setDraft(draftAction.next);
      showToast(draftAction.toast, 'info');
      drawerClose();
    } catch (err) {
      showToast(`Failed: ${err.message}`, 'error');
    }
  });

  content.querySelector('#drawer-read').addEventListener('click', () => {
    window.dispatchEvent(new CustomEvent('rc:open-reader', {
      detail: { paperId, title: paper.title },
    }));
    drawerClose();
  });

  content.querySelector('#drawer-compare').addEventListener('click', () => {
    drawerClose();
    window.location.hash = `#/compare?a=${encodeURIComponent(paperId)}`;
  });

  content.querySelector('#drawer-show-graph').addEventListener('click', () => {
    drawerClose();
    window.location.hash = '#/graph';
  });

  content.querySelector('#drawer-remove').addEventListener('click', () => {
    removePaperFlow(paperId, { onSuccess: drawerClose });
  });

  const editBtn = content.querySelector('#drawer-edit-meta');
  if (editBtn) {
    editBtn.addEventListener('click', () => _startMetadataEdit(paperId));
  }

  const linkBtn = content.querySelector('#drawer-link-citation');
  if (linkBtn) {
    _setupCitationLinkControl(linkBtn, paperId);
  }

  // Optionally open straight into edit mode (from the "Needs metadata" pill).
  if (edit) _startMetadataEdit(paperId);
}

// ---------------------------------------------------------------------------
// Drawer "This is a cited reference…" reverse-link picker (v0.5.8 Task 3)
// ---------------------------------------------------------------------------

/**
 * Prepare the "This is a cited reference…" button: ensure citation coverage is
 * loaded (lazy-fetch if absent), then either disable the button when there are
 * no unlinked citations / no draft, or wire it to toggle the inline picker.
 * @param {HTMLElement} btn
 * @param {string} paperId — the paper the drawer is showing
 */
async function _setupCitationLinkControl(btn, paperId) {
  let coverage = store.getState().citationCoverage;
  if (!coverage) {
    try {
      const data = await api.getDraftCitations();
      if (data) store.setCitationCoverage(data);
    } catch {
      // Leave coverage null — the disabled branch below handles it.
    }
    coverage = store.getState().citationCoverage;
  }

  const hasDraft = !!(coverage && coverage.draft_paper_id);
  const options = unlinkedCitationOptions(coverage);
  if (!hasDraft || options.length === 0) {
    btn.disabled = true;
    btn.title = hasDraft ? 'No unlinked citations' : 'No draft is set';
    return;
  }

  btn.addEventListener('click', () => _toggleCitationLinkPicker(btn, paperId));
}

/**
 * Toggle the inline picker directly under the button. Mirrors the citationsPanel
 * "Link…" picker markup/classes.
 * @param {HTMLElement} btn
 * @param {string} paperId
 */
function _toggleCitationLinkPicker(btn, paperId) {
  const content = document.getElementById('drawer-content');
  if (!content) return;
  const existing = content.querySelector('.citations-link-picker');
  if (existing) {            // toggle off
    existing.remove();
    return;
  }
  const options = unlinkedCitationOptions(store.getState().citationCoverage);
  btn.insertAdjacentElement('afterend', _buildCitationLinkPicker(options, paperId));
}

/**
 * Build the disclaimer + <select> picker of unlinked cited references. On
 * `change`, assert this paper IS the selected reference via api.linkCitation,
 * refresh coverage + the library snapshot (backfilled year), then re-render the
 * drawer. Option text uses textContent, so no manual escaping is required.
 * @param {Array<{ index: number, label: string }>} options
 * @param {string} paperId
 * @returns {HTMLElement}
 */
function _buildCitationLinkPicker(options, paperId) {
  const wrap = document.createElement('div');
  wrap.className = 'citations-link-picker';

  const disclaimer = document.createElement('div');
  disclaimer.className = 'citations-link-disclaimer';
  disclaimer.textContent =
    "Titles & years here come from your draft's citations, not the papers themselves.";
  wrap.appendChild(disclaimer);

  const select = document.createElement('select');
  select.className = 'citations-link-select';
  const placeholder = document.createElement('option');
  placeholder.value = '';
  placeholder.textContent = 'Pick the cited reference…';
  select.appendChild(placeholder);
  for (const opt of options) {
    const o = document.createElement('option');
    o.value = String(opt.index);
    o.textContent = opt.label;
    select.appendChild(o);
  }

  select.addEventListener('change', async () => {
    if (!select.value) return;             // ignore the placeholder
    const index = Number(select.value);
    select.disabled = true;
    try {
      const payload = await api.linkCitation(index, paperId);
      store.setCitationCoverage(payload);
      // Refresh the library snapshot so any server-side year backfill shows.
      try {
        const fresh = await api.getPapers();
        _refreshPapers(fresh);
      } catch (e) {
        console.warn('[library] papers refresh failed', e);
      }
      showToast('Linked to citation', 'info');
      // Re-render the drawer so the new year / removed "Needs metadata" reflect.
      _openDrawer(paperId);
    } catch (err) {
      showToast(err.message || 'Link failed', 'error');
      select.disabled = false;
    }
  });

  wrap.appendChild(select);
  return wrap;
}

/**
 * Merge a fresh GET /api/papers array into the store's papers Map and notify.
 * Mirrors the merge-and-notify pattern used by the metadata save + citationsPanel.
 * @param {Array} papers
 */
function _refreshPapers(papers) {
  if (!Array.isArray(papers)) return;
  const s = store.getState();
  for (const p of papers) {
    if (!p || !p.paper_id) continue;
    s.papers.set(p.paper_id, { ...s.papers.get(p.paper_id), ...p });
  }
  store.notify(['papers']);
}

// ---------------------------------------------------------------------------
// Drawer inline metadata edit form
// ---------------------------------------------------------------------------

let _metaEditing = false; // one edit at a time; guards re-entry

/**
 * Swap the drawer header into an inline Title / Authors / Year form.
 * Save calls PATCH /api/papers/{id}; Cancel/Escape restore the header.
 */
function _startMetadataEdit(paperId) {
  if (_metaEditing) return;
  const state = store.getState();
  const paper = state.papers.get(paperId);
  if (!paper) return;

  const header = document.getElementById('drawer-meta-header');
  if (!header) return;
  _metaEditing = true;

  const originalHtml = header.innerHTML;
  const authorsStr = (paper.authors || []).join(', ');
  const yearVal = paper.year != null ? String(paper.year) : '';

  header.innerHTML = `
    <form class="drawer-meta-form" novalidate>
      <label class="drawer-meta-field">
        <span class="drawer-meta-label">Title</span>
        <input type="text" id="meta-title" class="drawer-meta-input"
               value="${escapeHtml(paper.title || '')}" autocomplete="off">
      </label>
      <label class="drawer-meta-field">
        <span class="drawer-meta-label">Authors <span class="muted">(comma-separated)</span></span>
        <input type="text" id="meta-authors" class="drawer-meta-input"
               value="${escapeHtml(authorsStr)}" autocomplete="off">
      </label>
      <label class="drawer-meta-field">
        <span class="drawer-meta-label">Year</span>
        <input type="number" id="meta-year" class="drawer-meta-input"
               min="1900" max="2100" step="1" value="${escapeHtml(yearVal)}" autocomplete="off">
      </label>
      <div class="drawer-meta-error" id="meta-error" role="alert"></div>
      <div class="drawer-meta-actions">
        <button type="submit" class="btn btn-accent btn-sm" id="meta-save">Save</button>
        <button type="button" class="btn btn-secondary btn-sm" id="meta-cancel">Cancel</button>
      </div>
    </form>
  `;

  const form      = header.querySelector('.drawer-meta-form');
  const titleEl   = header.querySelector('#meta-title');
  const authorsEl = header.querySelector('#meta-authors');
  const yearEl    = header.querySelector('#meta-year');
  const errorEl   = header.querySelector('#meta-error');
  if (titleEl) { titleEl.focus(); titleEl.select(); }

  let done = false; // guard: submit + async can race
  const restore = () => {
    _metaEditing = false;
    if (header) header.innerHTML = originalHtml;
  };
  const cancel = () => {
    if (done) return;
    done = true;
    restore();
  };

  const save = async () => {
    if (done) return;
    const result = buildPaperPatch({
      title:      titleEl ? titleEl.value : '',
      authorsStr: authorsEl ? authorsEl.value : '',
      yearStr:    yearEl ? yearEl.value : '',
    });
    if (result.error) {
      if (errorEl) errorEl.textContent = result.error;
      showToast(result.error, 'error');
      return; // keep the form open
    }
    done = true;
    try {
      const updated = await api.patchPaper(paperId, result.body);
      // Splice the returned full dict back into the store and re-render.
      const s = store.getState();
      s.papers.set(updated.paper_id, { ...s.papers.get(updated.paper_id), ...updated });
      store.notify(['papers']);
      showToast('Metadata updated', 'info');
      _metaEditing = false;
      // Re-open the drawer to reflect fresh values (header + banners refresh).
      _openDrawer(updated.paper_id);
    } catch (err) {
      done = false; // allow retry
      if (errorEl) errorEl.textContent = err.message;
      showToast(err.message, 'error');
    }
  };

  if (form) {
    form.addEventListener('submit', (e) => { e.preventDefault(); save(); });
  }
  header.querySelector('#meta-cancel').addEventListener('click', cancel);

  // Escape cancels the edit without closing the whole drawer. Bound to the
  // FORM (not the persistent header) so the listener is discarded along
  // with it when cancel()/save()/restore() replace header.innerHTML — a
  // listener on the header itself would outlive the edit and keep calling
  // stopPropagation() on every later Escape, permanently blocking the
  // drawer's document-level Escape-to-close (and stacking on repeat edits).
  if (form) {
    form.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        cancel();
      }
    });
  }
}

/** Hand a text file to the browser's download. */
function _downloadText(text, filename, mime) {
  const blob = new Blob([text], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}
