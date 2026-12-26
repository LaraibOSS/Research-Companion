/**
 * views/paperBench.js — the Benchmark panel of the Paper page.
 *
 * Writes published papers of the library again with their own text withheld,
 * and counts what could be verified and how many of their references the
 * drafts also cite. Listing the papers is free; a run is one model call per
 * paper per section, and the panel states that number before the click.
 *
 * A run goes on in the Lab, not in this page: the panel starts it, then asks
 * how far it is every few seconds, and picks a running one up when the page
 * is opened again.
 *
 * The Paper page owns the element and the events; this module keeps the
 * panel's state, returns its HTML and handles its own controls.
 * Everything that reaches innerHTML goes through escapeHtml.
 */
import * as api from '../api.js';
import { escapeHtml } from '../format.js';
import { kindLabel } from '../paperHelpers.js';
import { caseRow, benchPlan, benchResult, benchProgress, RESULT_COLUMNS } from '../paperBenchHelpers.js';

const e = escapeHtml;

let _info = null;          // GET /api/paper-bench/cases; null until loaded
let _last = null;          // the last run, or { ran: false }
let _ticked = new Set();
let _sections = null;      // ticked section kinds; null until the defaults are known
let _find = 0;
let _running = false;
let _status = null;        // GET /api/paper-bench/status while a run is going or after it stopped
let _timer = null;
let _gen = 0;              // raised by reset(), so an answer for a page that was left is dropped
let _error = '';

const POLL_MS = 2500;

export function reset() {
  _info = null; _last = null; _ticked = new Set(); _sections = null; _find = 0; _running = false; _error = '';
  _status = null;
  _gen += 1;
  if (_timer) clearTimeout(_timer);
  _timer = null;
}

/** Ask how far the run is until it is no longer running. */
async function _poll(render) {
  _timer = null;
  const gen = _gen;
  const before = _status ? _status.done : -1;
  let status;
  try {
    status = await api.getPaperBenchStatus();
  } catch (err) {
    if (gen !== _gen) return;
    // The Lab did not answer. Whether the run is going is not known, so say that.
    _running = false;
    _error = `The Lab could not be asked how far the run is: ${err.message || 'unknown error'}. `
      + 'What it finished is saved; open this panel again to see it.';
    render();
    return;
  }
  if (gen !== _gen) return;
  _status = status;
  _running = _status.status === 'running';
  if (!_running || _status.done !== before) {
    try {
      const last = await api.getPaperBenchLast();
      if (gen !== _gen) return;
      _last = last;
    } catch (err) {
      if (gen !== _gen) return;
      // While running the next poll asks again; after the end there is no next poll.
      if (!_running) _error = `The run ended, but its result could not be loaded: ${err.message || 'unknown error'}. Open this panel again to see it.`;
    }
  }
  render();
  if (_running) _timer = setTimeout(() => _poll(render), POLL_MS);
}

/** Load the cases and the last run. Free. Calls `render` when each arrives. */
export async function load(render) {
  _error = '';
  try {
    [_info, _last, _status] = await Promise.all([api.getPaperBenchCases(), api.getPaperBenchLast(),
      api.getPaperBenchStatus()]);
    if (_sections === null) _sections = new Set(_info.default_sections || []);
    // A run started before this page was opened is still going in the Lab.
    _running = _status.status === 'running';
    if (_running && !_timer) _timer = setTimeout(() => _poll(render), POLL_MS);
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
    _status = await api.startPaperBench({ paper_ids: [..._ticked], sections: [..._sections], find: _find });
  } catch (err) {
    _error = err.message || 'The run could not be started.';
    _running = false;
    render();
    return true;
  }
  render();
  if (!_timer) _timer = setTimeout(() => _poll(render), POLL_MS);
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
  const m = benchResult(_last, _running);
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
  const progress = benchProgress(_status);
  const stopped = progress.failed && !_running ? `<p class="paper-error" role="alert">${e(progress.line)}</p>` : '';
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
      <p class="bench-plan" role="status">${e(_running ? (progress.line || 'Starting the run…') : plan.line)}</p>
      ${stopped}
<div class="bench-actions"><button class="btn btn-accent" data-bench="run"${plan.canRun && !_running ? '' : ' disabled'}>${e(_running ? 'Running…' : (plan.calls ? `Run the benchmark (${plan.calls} model ${plan.calls === 1 ? 'call' : 'calls'})` : 'Run the benchmark'))}</button></div>
      <h4>Last run</h4>
      ${_resultHtml()}
    </div>`;
}
