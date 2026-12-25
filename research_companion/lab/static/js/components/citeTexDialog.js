/**
 * components/citeTexDialog.js — check a LaTeX draft's \cite keys against a .bib.
 *
 * Free: the two files are read in the page and their text is sent to the Lab
 * on this machine. Nothing is saved, no catalogue and no model is called.
 *
 * API: openCiteTexDialog(), closeCiteTexDialog()
 */

import * as api from '../api.js';
import { escapeHtml } from '../format.js';
import { trapFocus } from '../focusTrap.js';
import { citeTexModel } from '../citeTexHelpers.js';

let _overlay = null;
let _modal = null;
let _releaseFocus = null;

function _ensureDOM() {
  if (_overlay) return;
  _overlay = document.createElement('div');
  _overlay.className = 'ingest-overlay';
  _overlay.addEventListener('click', (e) => { if (e.target === _overlay) closeCiteTexDialog(); });
  _modal = document.createElement('div');
  _modal.className = 'ingest-modal citetex-modal';
  _modal.setAttribute('role', 'dialog');
  _modal.setAttribute('aria-modal', 'true');
  _modal.setAttribute('aria-label', 'Check LaTeX citations');
  _overlay.appendChild(_modal);
  document.body.appendChild(_overlay);
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && _overlay.classList.contains('open')) closeCiteTexDialog();
  });
  // Going to another page (the Back button, a link) must not leave the dialog
  // open over it. Seen in a browser: it stayed open over the Library.
  window.addEventListener('hashchange', closeCiteTexDialog);
}

function _keyList(title, items) {
  if (!items.length) return '';
  return `<div class="citetex-group">
      <div class="citetex-group-title">${escapeHtml(title)} (${items.length})</div>
      <ul class="citetex-keys">${items.map((k) => `<li><code>${escapeHtml(k)}</code></li>`).join('')}</ul>
    </div>`;
}

function _resultHtml(result) {
  const m = citeTexModel(result);
  if (!m.headline) return '';
  return `<div class="citetex-headline citetex-${escapeHtml(m.tone)}">${escapeHtml(m.headline)}</div>
    ${m.lines.map((l) => `<div class="citetex-line muted">${escapeHtml(l)}</div>`).join('')}
    ${_keyList('Cited, with no entry in the .bib', m.missing)}
    ${_keyList('In the .bib more than once', m.duplicates)}
    ${_keyList('In the .bib, never cited', m.unused)}`;
}

function _render() {
  _modal.innerHTML = `
    <div class="ingest-modal-header">
      <span class="ingest-modal-title">Check LaTeX citations</span>
      <button class="ingest-close-btn" aria-label="Close">&times;</button>
    </div>
    <div class="ingest-form">
      <div class="muted">Free. Says which <code>\\cite</code> keys of your draft have no entry in your
        <code>.bib</code> file, and which entries are never cited. The files are read on this machine;
        nothing is saved and nothing is looked up online.</div>
      <label class="ingest-label" for="citetex-tex">Your .tex file</label>
      <input id="citetex-tex-file" type="file" accept=".tex,.ltx,text/plain" aria-label="Choose a .tex file">
      <textarea id="citetex-tex" class="add-input citetex-text" rows="4" spellcheck="false"
                placeholder="or paste the LaTeX here"></textarea>
      <label class="ingest-label" for="citetex-bib">Your .bib file</label>
      <input id="citetex-bib-file" type="file" accept=".bib,text/plain" aria-label="Choose a .bib file">
      <textarea id="citetex-bib" class="add-input citetex-text" rows="4" spellcheck="false"
                placeholder="or paste the BibTeX here"></textarea>
      <div class="ingest-error-line" id="citetex-error" role="alert" style="display:none"></div>
      <div class="ingest-form-actions">
        <button class="btn btn-secondary" id="citetex-close">Close</button>
        <button class="btn btn-accent" id="citetex-run">Check</button>
      </div>
      <div id="citetex-result" class="citetex-result" role="status" aria-live="polite"></div>
    </div>`;

  const tex = _modal.querySelector('#citetex-tex');
  const bib = _modal.querySelector('#citetex-bib');
  const err = _modal.querySelector('#citetex-error');
  const run = _modal.querySelector('#citetex-run');
  const out = _modal.querySelector('#citetex-result');
  const fail = (msg) => { err.textContent = msg; err.style.display = ''; };

  const fill = (input, area) => input.addEventListener('change', async () => {
    const file = input.files && input.files[0];
    if (!file) return;
    try {
      area.value = await file.text();
    } catch (e) {
      fail(`Could not read ${file.name}: ${e.message}`);
    }
  });
  fill(_modal.querySelector('#citetex-tex-file'), tex);
  fill(_modal.querySelector('#citetex-bib-file'), bib);

  _modal.querySelector('.ingest-close-btn').addEventListener('click', closeCiteTexDialog);
  _modal.querySelector('#citetex-close').addEventListener('click', closeCiteTexDialog);
  run.addEventListener('click', async () => {
    err.style.display = 'none';
    if (!tex.value.trim()) { fail('Choose or paste your .tex file first.'); return; }
    run.disabled = true;
    run.textContent = 'Checking…';
    try {
      out.innerHTML = _resultHtml(await api.checkCiteTex(tex.value, bib.value));
    } catch (e) {
      out.innerHTML = '';
      fail(e.message || 'The check failed.');
    } finally {
      run.disabled = false;
      run.textContent = 'Check';
    }
  });
}

export function openCiteTexDialog() {
  _ensureDOM();
  _render();
  _overlay.classList.add('open');
  document.body.style.overflow = 'hidden';
  if (!_releaseFocus) _releaseFocus = trapFocus(_modal);
}

export function closeCiteTexDialog() {
  if (!_overlay) return;
  _overlay.classList.remove('open');
  document.body.style.overflow = '';
  if (_releaseFocus) {
    _releaseFocus();
    _releaseFocus = null;
  }
}
