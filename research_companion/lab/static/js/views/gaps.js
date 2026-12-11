/**
 * views/gaps.js — Dedicated Gaps section (gap-analysis-section, Phase 1 of
 * Research Ideation).
 * Route: /gaps
 *
 * Renders the synthesized cross-corpus gap THEMES (GET /api/gaps `themes`)
 * as a readable, filterable, sortable bullet list — complementary to the
 * Timeline's diamond overlay, which is unchanged.
 *
 * Layout: header (count + Refresh button) -> filter chips (type, status) +
 * sort buttons (score/recency/frequency) -> bullet rows (type + fws badges,
 * citation chips, status pill, frequency) -> empty state.
 */

import * as store from '../store.js';
import * as api from '../api.js';
import { escapeHtml } from '../format.js';
import { costNoteHtml } from '../costNotes.js';
import { showToast } from '../components/toast.js';
import {
  gapThemeRowModel,
  sortGapThemes,
  filterGapThemes,
  resolutionCoverageLine,
  themeMembers,
} from '../gapHelpers.js';
import { buildNoteRecord } from '../noteRecord.js';
import { themeFromHash } from '../noteOriginHelpers.js';
import { loadErrorHtml } from '../loadStateHelpers.js';

// ---------------------------------------------------------------------------
// Module state
// ---------------------------------------------------------------------------

let _el = null;
let _unsubs = [];
let _gaps = null;          // last fetched GET /api/gaps payload
let _loadError = null;     // the error from the last failed fetch, else null
let _sortCol = 'score';
let _sortDir = 'desc';
let _typeFilter = 'all';
let _statusFilter = 'all';
let _rows = [];            // last rendered row models, keyed by theme id
let _noteFor = null;       // theme id whose inline note textarea is open
let _highlightTheme = null;  // theme id from #/gaps?theme=, consumed once

// ---------------------------------------------------------------------------
// Lifecycle
// ---------------------------------------------------------------------------

export function mount(el) {
  // The router skips unmount() when the route string is unchanged (e.g.
  // arriving at #/gaps?theme=x from a note's origin link, then clicking the
  // Gaps nav item takes the hash to #/gaps — same route, so unmount() is
  // skipped and mount() runs again). Drain any subscriptions from a previous
  // mount() first so they can't accumulate.
  for (const u of _unsubs) u();
  _unsubs = [];

  _el = el;
  _sortCol = 'score';
  _sortDir = 'desc';
  _typeFilter = 'all';
  _statusFilter = 'all';
  _rows = [];
  _noteFor = null;
  _highlightTheme = themeFromHash(window.location.hash);
  _gaps = null;
  _loadError = null;

  el.innerHTML = `<div class="gaps-view"><div class="gaps-loading muted">Loading gaps…</div></div>`;

  // Subscribe to gaps_updated SSE events (same 'gaps' topic the timeline uses)
  _unsubs.push(store.subscribe(['gaps'], _fetch));

  _fetch();
}

export function unmount() {
  for (const u of _unsubs) u();
  _unsubs = [];
  _el = null;
}

// ---------------------------------------------------------------------------
// Data fetching
// ---------------------------------------------------------------------------

// A failed fetch keeps whatever was loaded before and records the error, so
// the page can say "could not be loaded" instead of drawing "no gaps".
async function _fetch() {
  try {
    _gaps = await api.getGaps();
    _loadError = null;
  } catch (err) {
    _loadError = err;
    console.warn('[gaps] fetch failed:', err);
  }
  _render();
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

function _render() {
  if (!_el) return;

  const themes = (_gaps && Array.isArray(_gaps.themes)) ? _gaps.themes : [];
  const draftAddresses = (_gaps && Array.isArray(_gaps.draft_addresses)) ? _gaps.draft_addresses : [];

  const rows = themes.map(t => gapThemeRowModel(t, draftAddresses));
  _rows = rows;
  const filtered = filterGapThemes(rows, { type: _typeFilter, status: _statusFilter });
  const sorted = sortGapThemes(filtered, _sortCol, _sortDir);

  // Never loaded and the request failed: there is nothing to count or filter,
  // and the empty state ("Add papers, then Refresh") would be untrue.
  if (_loadError && !_gaps) {
    _el.innerHTML = `
      <div class="gaps-view">
        <div class="gaps-header"><div class="gaps-header-main"><h2>Gaps</h2></div></div>
        ${loadErrorHtml({ what: 'Your gaps', error: _loadError })}
      </div>`;
    _bindRetry();
    return;
  }

  _el.innerHTML = `
    <div class="gaps-view">
      ${loadErrorHtml({ what: 'Your gaps', error: _loadError, stale: true, failed: !!_loadError })}
      <div class="gaps-header">
        <div class="gaps-header-main">
          <h2>Gaps <span class="gaps-count">${escapeHtml(String(sorted.length))}</span></h2>
          <p class="muted">Research gaps synthesized across your library — what's missing, and whether it's still open.</p>
          ${_coverageHtml()}
          ${costNoteHtml('gaps')}
        </div>
        <button class="btn btn-secondary btn-sm gaps-refresh-btn">Refresh gaps</button>
      </div>
      ${themes.length > 0 ? _controlsHtml() : ''}
      <div class="gaps-body">
        ${sorted.length === 0 ? _emptyHtml(themes.length > 0) : sorted.map(_rowHtml).join('')}
      </div>
    </div>`;

  _bindEvents();

  // A theme handed over by a note's origin link. Consumed once: re-rendering
  // for a filter or sort change must not yank the reader back.
  if (_highlightTheme) {
    const row = _el.querySelector(`.gaps-row[data-theme-id="${CSS.escape(_highlightTheme)}"]`);
    _highlightTheme = null;
    if (row) {
      row.classList.add('gaps-row--highlight');
      row.scrollIntoView({ block: 'center', behavior: 'smooth' });
    }
    // No match is not an error. A theme_id is derived from its member
    // gap_ids, so re-clustering can retire one — the note's link still
    // opens Gaps, which is more useful than an error the reader cannot act on.
  }
}

function _coverageHtml() {
  const line = resolutionCoverageLine(_gaps && _gaps.resolution_checks);
  if (!line) return '';
  return `<p class="gaps-coverage gaps-coverage--${escapeHtml(line.tone)}">${escapeHtml(line.text)}</p>`;
}

function _controlsHtml() {
  return `
    <div class="gaps-controls">
      <div class="gaps-filter-chips filter-chips">
        <span class="muted gaps-chips-label">Type:</span>
        ${_chip('type', 'all', 'All', _typeFilter)}
        ${_chip('type', 'limitation', 'Limitation', _typeFilter)}
        ${_chip('type', 'future_work', 'Future work', _typeFilter)}
      </div>
      <div class="gaps-filter-chips filter-chips">
        <span class="muted gaps-chips-label">Status:</span>
        ${_chip('status', 'all', 'All', _statusFilter)}
        ${_chip('status', 'open', 'Open', _statusFilter)}
        ${_chip('status', 'partial', 'Partial', _statusFilter)}
        ${_chip('status', 'addressed', 'Addressed', _statusFilter)}
      </div>
      <div class="gaps-sort-seg" role="group" aria-label="Sort by">
        ${_sortBtn('score', 'Relevance')}
        ${_sortBtn('recency', 'Recency')}
        ${_sortBtn('frequency', 'Frequency')}
      </div>
    </div>`;
}

function _emptyHtml(hasAnyThemes) {
  const msg = hasAnyThemes
    ? 'No gaps match this filter.'
    : 'Add papers, then Refresh to surface research gaps.';
  return `<div class="gaps-empty muted">${escapeHtml(msg)}</div>`;
}

function _chip(dim, value, label, current) {
  const active = current === value ? ' chip-active' : '';
  return `<button class="chip${active}" data-${dim}-filter="${escapeHtml(value)}">${escapeHtml(label)}</button>`;
}

function _sortBtn(col, label) {
  const active = _sortCol === col;
  const arrow = active ? (_sortDir === 'asc' ? ' &#9650;' : ' &#9660;') : '';
  return `<button class="gaps-sort-btn${active ? ' gaps-sort-btn--active' : ''}" data-sort-col="${col}">${escapeHtml(label)}${arrow}</button>`;
}

function _rowHtml(r) {
  const citationChips = r.citations.map(c => `
    <button class="chip gaps-citation-chip" data-paper-id="${escapeHtml(c.paperId)}" title="${escapeHtml(c.title)}">
      ${escapeHtml(c.title)}${c.year != null ? ` (${escapeHtml(String(c.year))})` : ''}
    </button>`).join('');

  return `
    <div class="gaps-row" data-theme-id="${escapeHtml(r.id)}">
      <div class="gaps-row-top">
        <span class="chip gaps-type-chip gaps-type-${escapeHtml(r.typeKey)}">${escapeHtml(r.typeLabel)}</span>
        <span class="chip gaps-fws-chip">${escapeHtml(r.fwsLabel)}</span>
        <span class="gaps-status-pill gaps-status-${escapeHtml(r.statusKey)}">${escapeHtml(r.statusLabel)}</span>
        ${r.addressedByDraft ? '<span class="gaps-draft-badge" title="Your draft addresses this">&#9733; Your draft</span>' : ''}
        <span class="gaps-frequency muted" title="Papers raising this gap">${escapeHtml(String(r.frequency))} ${r.frequency === 1 ? 'paper' : 'papers'}</span>
      </div>
      <div class="gaps-bullet">${escapeHtml(r.bullet || r.title)}</div>
      <div class="gaps-citations">${citationChips}</div>
      ${_membersHtml(r.id)}
      <div class="gaps-row-actions">
        <button class="btn btn-secondary btn-sm gaps-save-note" data-theme-id="${escapeHtml(r.id)}">Save note</button>
      </div>
      ${_noteFor === r.id ? `
      <div class="gaps-note-editor">
        <textarea class="gaps-note-input" rows="2" placeholder="What do you want to remember about this gap&hellip;"></textarea>
        <div class="gaps-note-actions">
          <button class="btn btn-primary btn-sm gaps-note-save" data-theme-id="${escapeHtml(r.id)}">Save</button>
          <button class="btn btn-secondary btn-sm gaps-note-cancel">Cancel</button>
        </div>
      </div>` : ''}
    </div>`;
}

/** What each paper actually said, behind a theme. Closed until asked for. */
function _membersHtml(themeId) {
  const themes = (_gaps && Array.isArray(_gaps.themes)) ? _gaps.themes : [];
  const theme = themes.find(t => t && t.theme_id === themeId);
  const members = themeMembers(theme, _gaps && _gaps.papers);
  if (!members.length) return '';
  const items = members.map(m => {
    const quote = m.quote
      ? `<blockquote class="gaps-member-quote">&ldquo;${escapeHtml(m.quote)}&rdquo;
           <span class="gaps-member-quote-mark ${m.quoteVerified ? 'is-verified' : 'is-unverified'}">${
             m.quoteVerified ? 'found in the paper' : 'not found in the paper as quoted'}</span>
         </blockquote>`
      : '<div class="gaps-member-noquote muted">No quote was recorded for this.</div>';
    const resolved = m.resolvedByTitle
      ? `<div class="gaps-member-line"><span class="muted">Addressed by:</span> ${escapeHtml(m.resolvedByTitle)}</div>` : '';
    const rationale = m.rationale
      ? `<div class="gaps-member-line"><span class="muted">Why:</span> ${escapeHtml(m.rationale)}</div>` : '';
    const resQuote = m.resolutionQuote
      ? `<div class="gaps-member-line"><span class="muted">Their words:</span> &ldquo;${escapeHtml(m.resolutionQuote)}&rdquo;
           <span class="gaps-member-quote-mark ${m.resolutionQuoteVerified ? 'is-verified' : 'is-unverified'}">${
             m.resolutionQuoteVerified ? 'found in that paper' : 'not found in that paper as quoted'}</span></div>` : '';
    return `
      <li class="gaps-member">
        <div class="gaps-member-head">
          <button class="chip gaps-citation-chip" data-paper-id="${escapeHtml(m.paperId)}">${escapeHtml(m.paperTitle)}${m.year != null ? ` (${escapeHtml(String(m.year))})` : ''}</button>
          <span class="gaps-status-pill gaps-status-${escapeHtml(m.statusKey)}">${escapeHtml(m.statusLabel)}</span>
        </div>
        <div class="gaps-member-statement">${escapeHtml(m.statement)}</div>
        ${quote}
        <div class="gaps-member-line"><span class="muted">How this was decided:</span> ${escapeHtml(m.checkLabel)}</div>
        ${resolved}${rationale}${resQuote}
      </li>`;
  }).join('');
  const n = members.length;
  return `
    <details class="gaps-members">
      <summary>What ${n === 1 ? 'the paper' : `the ${escapeHtml(String(n))} statements`} said</summary>
      <ul class="gaps-member-list">${items}</ul>
    </details>`;
}

// ---------------------------------------------------------------------------
// Event binding
// ---------------------------------------------------------------------------

function _bindRetry() {
  const btn = _el && _el.querySelector('.load-retry-btn');
  if (btn) btn.addEventListener('click', _fetch);
}

function _bindEvents() {
  if (!_el) return;
  _bindRetry();

  _el.querySelectorAll('[data-type-filter]').forEach(btn => {
    btn.addEventListener('click', () => {
      _typeFilter = btn.dataset.typeFilter;
      _render();
    });
  });

  _el.querySelectorAll('[data-status-filter]').forEach(btn => {
    btn.addEventListener('click', () => {
      _statusFilter = btn.dataset.statusFilter;
      _render();
    });
  });

  _el.querySelectorAll('[data-sort-col]').forEach(btn => {
    btn.addEventListener('click', () => {
      const col = btn.dataset.sortCol;
      if (_sortCol === col) {
        _sortDir = _sortDir === 'asc' ? 'desc' : 'asc';
      } else {
        _sortCol = col;
        _sortDir = 'desc';
      }
      _render();
    });
  });

  _el.querySelectorAll('.gaps-citation-chip').forEach(btn => {
    btn.addEventListener('click', () => {
      const paperId = btn.dataset.paperId;
      if (!paperId) return;
      window.__rcPendingPaper = paperId;
      window.dispatchEvent(new CustomEvent('rc:open-paper', {
        detail: { paperId },
        bubbles: true,
      }));
      window.location.hash = '#/library';
    });
  });

  const refreshBtn = _el.querySelector('.gaps-refresh-btn');
  if (refreshBtn) {
    refreshBtn.addEventListener('click', async () => {
      try {
        showToast('Analyzing gaps…');
        await api.refreshGaps();
      } catch (err) {
        showToast('Failed to refresh gaps: ' + (err.message || 'error'), 'error');
      }
    });
  }

  _el.querySelectorAll('.gaps-save-note').forEach(btn => {
    btn.addEventListener('click', () => {
      _noteFor = btn.dataset.themeId;
      _render();
      const ta = _el.querySelector('.gaps-note-input');
      if (ta) ta.focus();
    });
  });

  _el.querySelectorAll('.gaps-note-cancel').forEach(btn => {
    btn.addEventListener('click', () => { _noteFor = null; _render(); });
  });

  _el.querySelectorAll('.gaps-note-save').forEach(btn => {
    btn.addEventListener('click', async () => {
      const themeId = btn.dataset.themeId;
      const ta = _el.querySelector('.gaps-note-input');
      const comment = ((ta && ta.value) || '').trim();
      // Empty is a cancel, matching views/brainstorm.js:936.
      if (!comment) { _noteFor = null; _render(); return; }
      // The row model, for the label the reader actually saw on screen.
      const row = _rows.find(r => r.id === themeId);
      const label = row ? (row.bullet || row.title) : '';
      try {
        // kind stays 'freeform' — lab_api.py:2874 validates `kind` against
        // six values and 'gap' is not one of them. 'gap' is the ORIGIN kind.
        await api.saveNote(buildNoteRecord('freeform', {
          comment,
          origin: { kind: 'gap', id: themeId, label },
        }));
        showToast('Saved to Notes', 'info');
      } catch (err) {
        showToast(`Failed to save note: ${err.message}`, 'error');
      }
      _noteFor = null;
      _render();
    });
  });
}
