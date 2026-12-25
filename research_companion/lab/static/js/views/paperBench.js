/**
 * views/paperBench.js — the Benchmark panel of the Paper page.
 *
 * Writes published papers of the library again with their own text withheld,
 * and counts what could be verified and how many of their references the
 * drafts also cite. Listing the papers is free; a run is one model call per
 * paper per section, and the panel states that number before the click.
 *
 * The Paper page owns the element and the events; this module keeps the
 * panel's state, returns its HTML and handles its own controls.
 * Everything that reaches innerHTML goes through escapeHtml.
 */
import * as api from '../api.js';
import { escapeHtml } from '../format.js';
import { kindLabel } from '../paperHelpers.js';
import { caseRow, benchPlan, benchResult, RESULT_COLUMNS } from '../paperBenchHelpers.js';

const e = escapeHtml;

let _info = null;          // GET /api/paper-bench/cases; null until loaded
let _last = null;          // the last run, or { ran: false }
let _ticked = new Set();
let _sections = null;      // ticked section kinds; null until the defaults are known
let _find = 0;
let _running = false;
let _error = '';

export function reset() {
  _info = null; _last = null; _ticked = new Set(); _sections = null; _find = 0; _running = false; _error = '';
}

/** Load the cases and the last run. Free. Calls `render` when each arrives. */
export async function load(render) {
  _error = '';
  try {
    [_info, _last] = await Promise.all([api.getPaperBenchCases(), api.getPaperBenchLast()]);
    if (_sections === null) _sections = new Set(_info.default_sections || []);
  } catch (err) {
    _error = `The benchmark could not be loaded: ${err.message || 'unknown error'}`;
  }
  render();
}

function _plan() {
  return benchPlan(_info ? _info.cases : [], [..._ticked], _sections ? [..._sections] : [], _find,
    _info ? _info.max_cases : 0);
}

/** Handle a click inside the panel. Returns true when it was one of ours. */
export async function onClick(ev, render, openProject) {
  const btn = ev.target.closest('[data-bench]');
  if (!btn || btn.disabled) return false;
  const act = btn.dataset.bench;
  if (act === 'open' && btn.dataset.pid) { openProject(btn.dataset.pid); return true; }
  if (act !== 'run' || _running) return act === 'run';
  const plan = _plan();
  if (!plan.canRun) return true;
  _running = true; _error = '';
  render();
  try {
    _last = await api.runPaperBench({ paper_ids: [..._ticked], sections: [..._sections], find: _find });
  } catch (err) {
    _error = err.message || 'The run failed.';
  }
  _running = false;
  render();
  return true;
}

/** Handle a tick or the search box. Returns true when it was one of ours. */
export function onChange(ev, render) {
  const t = ev.target;
  if (!t.dataset || !t.dataset.benchField) return false;
  if (t.dataset.benchField === 'paper') { if (t.checked) _ticked.add(t.value); else _ticked.delete(t.value); }
  if (t.dataset.benchField === 'section' && _sections) {
    if (t.checked) _sections.add(t.value); else _sections.delete(t.value);
  }
  if (t.dataset.benchField === 'find') _find = Math.max(0, Math.min(40, Number(t.value) || 0));
  render();
  return true;
}

function _casesHtml() {
  const rows = (_info.cases || []).map(caseRow);
  if (!rows.length) return '<p class="muted">This research has no papers yet. Add some published papers first.</p>';
  return `<ul class="bench-cases">${rows.map(r => `
    <li class="bench-case${r.usable ? '' : ' bench-case--off'}">
      <label><input type="checkbox" data-bench-field="paper" value="${e(r.id)}"${_ticked.has(r.id) ? ' checked' : ''}${r.usable && !_running ? '' : ' disabled'}>
        <span class="bench-case-title">${e(r.title)}</span></label>
      <div class="muted bench-case-line">${e(r.line)}</div>
    </li>`).join('')}</ul>`;
}

function _resultHtml() {
  const m = benchResult(_last);
  if (!m.ran) return '<p class="muted">No run yet in this research.</p>';
  const rows = m.rows.map(r => `<tr>
      <td>${e(r.title)}${r.ran && r.projectId ? ` <button class="btn btn-secondary btn-sm" data-bench="open" data-pid="${e(r.projectId)}" title="Open the draft the writer produced">Read the draft</button>` : ''}
        ${r.line ? `<div class="muted">${e(r.line)}</div>` : ''}</td>
      ${r.ran ? r.cells.map(c => `<td>${e(c)}</td>`).join('') : `<td colspan="${RESULT_COLUMNS.length - 1}" class="muted">not run</td>`}
    </tr>`).join('');
  return `
    ${m.when ? `<p class="muted">Last run: ${e(m.when)}</p>` : ''}
    <ul class="bench-lines">${m.lines.map(l => `<li>${e(l)}</li>`).join('')}</ul>
    ${m.warnings.length ? `<ul class="bench-warnings">${m.warnings.map(w => `<li>${e(w)}</li>`).join('')}</ul>` : ''}
    <div class="bench-table-wrap"><table class="bench-table">
      <thead><tr>${RESULT_COLUMNS.map(c => `<th scope="col">${e(c)}</th>`).join('')}</tr></thead>
      <tbody>${rows}</tbody></table></div>
    ${m.note ? `<p class="muted">${e(m.note)}</p>` : ''}`;
}

export function html() {
  const error = _error ? `<p class="paper-error" role="alert">${e(_error)}</p>` : '';
  if (!_info) return `<div class="paper-card bench">${error || '<p class="muted" role="status">Loading the benchmark…</p>'}</div>`;
  const plan = _plan();
  const sections = (_info.sections || []).map(k => `
    <label class="bench-section"><input type="checkbox" data-bench-field="section" value="${e(k)}"${_sections && _sections.has(k) ? ' checked' : ''}${_running ? ' disabled' : ''}> ${e(kindLabel(k))}</label>`).join('');
  return `
    <div class="paper-card bench">
      <h3>Benchmark</h3>
      <p class="muted">Writes a published paper of your library again from its title and abstract, with its own
        text withheld, then counts what could be verified and how many of its references the draft also
        cites. Listing the papers is free. A run costs one model call for each paper and section.</p>
      ${error}
      <h4>Papers to write again</h4>
      ${_casesHtml()}
      <h4>Sections to write</h4>
      <div class="bench-sections">${sections}</div>
      <label class="bench-find">Papers to find in the public catalogues first, for each (0 to 40; free):
        <input type="number" min="0" max="40" class="add-input bench-find-input" data-bench-field="find" value="${e(String(_find))}"${_running ? ' disabled' : ''}></label>
      <p class="bench-plan" role="status">${e(_running ? 'Writing. This takes a minute or more for each paper; keep this page open.' : plan.line)}</p>
<div class="bench-actions"><button class="btn btn-accent" data-bench="run"${plan.canRun && !_running ? '' : ' disabled'}>${e(_running ? 'Running…' : (plan.calls ? `Run the benchmark (${plan.calls} model ${plan.calls === 1 ? 'call' : 'calls'})` : 'Run the benchmark'))}</button></div>
      <h4>Last run</h4>
      ${_resultHtml()}
    </div>`;
}
