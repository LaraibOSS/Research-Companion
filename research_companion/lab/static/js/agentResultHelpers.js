/**
 * agentResultHelpers.js — pure, DOM-free HTML for the Agents results panel.
 *
 * The server (GET /api/agents/result) decides what goes in each group and
 * what the counts are; see research_companion/agents/findings.py. This file
 * only lays that out. It adds no judgement and hides nothing: a zero count is
 * printed, what could not be checked is its own group, and a check that failed
 * or never ran is said to have failed or not run, never shown as clean.
 *
 * Everything from the result is escaped: titles and passages come from papers.
 */
import { escapeHtml } from './format.js';

const TONES = new Set(['bad', 'warn', 'muted', 'ok']);

/** "1 found · 2 not found, of 3 references". Empty when there are no counts. */
export function countsLine(detail) {
  const counts = detail && Array.isArray(detail.counts) ? detail.counts : [];
  if (!counts.length) return '';
  const parts = counts.map((c) => `${Number(c.n) || 0} ${c.label}`).join(' · ');
  const total = detail.total;
  return total ? `${parts}, of ${Number(total.n) || 0} ${total.label}` : parts;
}

function _itemHtml(item) {
  const lines = (Array.isArray(item.lines) ? item.lines : [])
    .map((l) => `<div class="ar-line">${escapeHtml(l)}</div>`).join('');
  return `<li class="ar-item"><div class="ar-item-title">${escapeHtml(item.title)}</div>${lines}</li>`;
}

function _groupHtml(group) {
  const tone = TONES.has(group.tone) ? group.tone : 'muted';
  const items = Array.isArray(group.items) ? group.items : [];
  // Problems are open; what passed is one click away so it does not bury them.
  const open = tone === 'ok' ? '' : ' open';
  return `
    <details class="ar-group ar-tone-${tone}" data-group="${escapeHtml(group.key)}"${open}>
      <summary><span class="ar-group-title">${escapeHtml(group.title)}</span>
        <span class="ar-count">${items.length}</span></summary>
      <ul class="ar-items">${items.map(_itemHtml).join('')}</ul>
    </details>`;
}

function _notesHtml(notes) {
  const list = Array.isArray(notes) ? notes : [];
  if (!list.length) return '';
  return `<div class="ar-notes">${list.map((n) => `<p>${escapeHtml(n)}</p>`).join('')}</div>`;
}

/** The whole panel for one agent's last result. */
export function resultPanelHtml(detail) {
  if (!detail || typeof detail !== 'object') {
    return `<div class="drawer-header"><h3 class="drawer-title">Results</h3></div>
      <p class="ar-state" role="alert">The result could not be loaded.</p>`;
  }
  const head = `<div class="drawer-header"><h3 class="drawer-title">${escapeHtml(detail.title || 'Results')}</h3></div>`;
  if (detail.state === 'failed') {
    return `${head}<p class="ar-state ar-tone-bad" role="alert">This check failed, so it found nothing either way.</p>
      ${detail.error ? `<p class="ar-line">${escapeHtml(detail.error)}</p>` : ''}`;
  }
  if (detail.state !== 'done') {
    return `${head}<p class="ar-state">This check has not been run on this paper.</p>`;
  }
  const groups = Array.isArray(detail.groups) ? detail.groups : [];
  const counts = countsLine(detail);
  const body = groups.length
    ? groups.map(_groupHtml).join('')
    : (Array.isArray(detail.notes) && detail.notes.length ? '' : '<p class="ar-state">Nothing to list.</p>');
  return `${head}
    ${counts ? `<p class="ar-counts">${escapeHtml(counts)}</p>` : ''}
    ${body}
    ${_notesHtml(detail.notes)}`;
}
