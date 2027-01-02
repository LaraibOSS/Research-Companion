/**
 * views/agents.js — the Agents page (#/agents).
 *
 * Each agent does one job on a paper and reports back. This page lists them
 * by stage, says plainly what each costs, lets the person tick the ones they
 * want, says before the click what will run and whether it is paid, and shows
 * each agent's last result on the chosen paper.
 *
 * Truth lives on the server (GET /api/agents, POST /api/agents/run). The
 * pure helpers in agentsHelpers.js only decide presentation; a refused run
 * shows every reason the server gave.
 */

import * as api from '../api.js';
import * as store from '../store.js';
import { showToast } from '../components/toast.js';
import * as drawer from '../components/drawer.js';
import { resultPanelHtml } from '../agentResultHelpers.js';
import { escapeHtml } from '../format.js';
import { agentIcon } from '../agentIcons.js';
import {
  addConcernAfter,
  agentCost,
  concernsFromSplit,
  concernsLine,
  groupByStage,
  lastResultLabel,
  mergeConcernUp,
  refusalReasons,
  removeConcern,
  selectionSummary,
  sendableConcerns,
  setConcernText,
} from '../agentsHelpers.js';

let _el = null;
let _agents = [];
let _modelConfigured = null;
let _paperId = '';
let _selected = new Set();
let _inputs = { venue: '', problem_statement: '', results_folder: '', reviews_text: '' };
// The reviewer comments split into concerns and corrected here, or null when
// the split has not been asked for (the server then splits the pasted text).
let _concerns = null;
let _splitting = false;
let _splitError = '';
let _running = false;
let _refusal = [];
let _loadError = '';
let _unsub = null;
let _seq = 0;

export function mount(el) {
  _el = el;
  _selected = new Set();
  _refusal = [];
  _running = false;
  _loadError = '';
  _paperId = _defaultPaperId();
  _render();
  _load();
  // The library may still be loading on first visit: re-render the paper
  // picker when it arrives.
  _unsub = store.subscribe(['papers'], () => {
    if (!_paperId) _paperId = _defaultPaperId();
    if (!_running) _render();
  });
}

export function unmount() {
  if (_unsub) { _unsub(); _unsub = null; }
  // A result left open belongs to this page. Without this it stayed over
  // the next page (reached with Back, or a link inside the result).
  if (drawer.isOpen()) drawer.close();
  _el = null;
}

function _papers() {
  const { papers } = store.getState();
  const list = papers instanceof Map ? [...papers.values()] : (Array.isArray(papers) ? papers : []);
  return list.filter((p) => p && p.paper_id);
}

function _defaultPaperId() {
  const { draftId } = store.getState();
  if (draftId) return draftId;
  const first = _papers()[0];
  return first ? first.paper_id : '';
}

async function _load() {
  const seq = ++_seq;
  try {
    const data = await api.getAgents(_paperId || undefined);
    if (seq !== _seq || !_el) return;          // a newer load superseded this one
    _agents = Array.isArray(data.agents) ? data.agents : [];
    _modelConfigured = data.model_configured !== false;
    _loadError = '';
  } catch (err) {
    if (seq !== _seq || !_el) return;
    _loadError = 'The list of agents could not be loaded. Is the Lab server running?';
    console.error('[agents view] load error', err);
  }
  _render();
}

function _render() {
  if (!_el) return;
  const summary = _summary();
  _el.innerHTML = `
    <div class="agents-page">
      <header class="agents-header">
        <h2>Agents</h2>
        <p class="agents-intro">Each agent does one job on a paper and reports back.
          Free agents run on this machine. Agents marked
          <strong>Uses your model</strong> make paid calls to your provider.</p>
      </header>
      ${_loadError ? `<div class="agents-error" role="alert">${escapeHtml(_loadError)}</div>` : ''}
      ${_paperPickerHtml()}
      <div class="agents-groups">
        ${groupByStage(_agents).map(_groupHtml).join('')}
      </div>
      ${_footerHtml(summary)}
    </div>`;
  _bind();
}

function _paperPickerHtml() {
  const papers = _papers();
  if (!papers.length) {
    return `<div class="agents-empty">Add a paper to your library first. Agents work on one paper at a time.</div>`;
  }
  const options = papers.map((p) => {
    const label = p.title || p.paper_id;
    const sel = p.paper_id === _paperId ? ' selected' : '';
    return `<option value="${escapeHtml(p.paper_id)}"${sel}>${escapeHtml(label)}</option>`;
  }).join('');
  return `
    <label class="agents-paper">
      <span>Paper</span>
      <select id="agents-paper-select">${options}</select>
    </label>`;
}

function _groupHtml(group) {
  return `
    <section class="agents-group" aria-labelledby="agents-stage-${escapeHtml(group.stage)}">
      <div class="agents-group-head">
        <h3 id="agents-stage-${escapeHtml(group.stage)}">${escapeHtml(group.heading)}</h3>
        <span class="agents-group-count">${escapeHtml(_countLabel(group.agents.length))}</span>
      </div>
      <ul class="agents-list">${group.agents.map(_agentHtml).join('')}</ul>
    </section>`;
}

function _countLabel(n) {
  return n === 1 ? '1 agent' : n + ' agents';
}

function _agentHtml(a) {
  const cost = agentCost(a);
  const last = lastResultLabel(a.last);
  const disabled = a.runnable_here === false;
  const checked = _selected.has(a.name) ? ' checked' : '';
  const needs = (a.needs || []).length
    ? `<div class="agent-needs">Needs: ${escapeHtml(a.needs.join(', '))}</div>` : '';
  const onlyCli = disabled
    ? `<div class="agent-needs">Run from the command line: research-companion ${escapeHtml((a.reachable_from || [])[0] || 'review')}</div>`
    : '';
  const lastDetail = last.detail
    ? `<div class="agent-last-detail">${escapeHtml(last.detail)}</div>` : '';
  const view = a.last && a.last.state === 'done' && a.last.has_detail
    ? `<button type="button" class="btn btn-sm agent-view" data-agent="${escapeHtml(a.name)}">View results</button>`
    : '';
  return `
    <li class="agent-card${disabled ? ' agent-card-disabled' : ''}">
      <label class="agent-pick">
        <input type="checkbox" class="agent-check" data-agent="${escapeHtml(a.name)}"${checked}${disabled ? ' disabled' : ''}>
        <span class="agent-icon" aria-hidden="true">${agentIcon(a.name)}</span>
        <span class="agent-title">${escapeHtml(a.title)}</span>
      </label>
      <span class="agent-cost agent-tone-${cost.tone}" title="${escapeHtml(cost.hint)}">${escapeHtml(cost.text)}</span>
      <p class="agent-does">${escapeHtml(a.does)}</p>
      ${needs}${onlyCli}
      ${a.last ? `<div class="agent-last agent-tone-${last.tone}">Last run: ${escapeHtml(last.text)}</div>${lastDetail}` : ''}
      ${view}
    </li>`;
}

function _inputsHtml(summary) {
  const fields = [];
  if (summary.needs.includes('venue')) {
    fields.push(`
      <label class="agents-input">
        <span>Target venue</span>
        <input type="text" id="agents-venue" placeholder="for example neurips" value="${escapeHtml(_inputs.venue)}">
      </label>`);
  }
  if (summary.needs.includes('problem statement')) {
    fields.push(`
      <label class="agents-input">
        <span>Your problem statement</span>
        <textarea id="agents-problem" rows="3" placeholder="One or two sentences on the problem you are working on">${escapeHtml(_inputs.problem_statement)}</textarea>
      </label>`);
  }
  if (summary.needs.includes('reviewer comments')) {
    fields.push(`
      <label class="agents-input">
        <span>Reviewer comments</span>
        <textarea id="agents-reviews" rows="4" placeholder="Paste the reviews here">${escapeHtml(_inputs.reviews_text)}</textarea>
        <small class="agents-input-hint">The comments are split into separate concerns. Each concern costs two model calls: one to sort it, one to draft the reply. The comments and passages of your paper are sent to your model provider. Every quote in a reply is then checked against your paper on this machine.</small>
      </label>
      ${_concernsHtml()}`);
  }
  if (summary.needs.includes('results folder')) {
    fields.push(`
      <label class="agents-input">
        <span>Results folder</span>
        <input type="text" id="agents-results-folder" placeholder="for example C:\\experiments\\run-12" value="${escapeHtml(_inputs.results_folder)}">
        <small class="agents-input-hint">The full path of the folder your experiments wrote their logs and result files to. It is read on this machine only; nothing is uploaded and no file is changed.</small>
      </label>`);
  }
  return fields.length ? `<div class="agents-inputs">${fields.join('')}</div>` : '';
}

function _summary() {
  return selectionSummary(_agents, _selected, {
    paperId: _paperId, modelConfigured: _modelConfigured, inputs: _inputs,
  });
}

function _footerHtml(summary) {
  return `
    <footer class="agents-footer">
      ${_inputsHtml(summary)}
      <div class="agents-footer-state" id="agents-footer-state">${_footerStateHtml(summary)}</div>
    </footer>`;
}

/* What the fields above it decide: what is still missing, the cost, and
 * whether Run can be pressed. Rendered apart from the fields so it can be
 * redrawn on every keystroke without replacing the field being typed in. */
function _footerStateHtml(summary) {
  const count = summary.willRun.length;
  const added = summary.added.length
    ? `<div class="agents-added">Also runs, because the chosen agents need them: ${escapeHtml(summary.added.join(', '))}.</div>`
    : '';
  const blockers = (_refusal.length ? _refusal : summary.blockers)
    .filter((b) => b !== 'Choose at least one agent.' || _selected.size > 0 || _refusal.length);
  const blockerHtml = blockers.length
    ? `<ul class="agents-blockers" role="status">${blockers.map((b) => `<li>${escapeHtml(b)}</li>`).join('')}</ul>`
    : '';
  const label = _running ? 'Running…' : (count ? `Run ${count} agent${count === 1 ? '' : 's'}` : 'Run');
  const disabled = _running || !summary.canRun ? ' disabled' : '';
  return `
      ${added}
      ${count ? `<div class="agents-cost agent-tone-${summary.usesModel ? 'warn' : 'ok'}">${escapeHtml(summary.costLine)}</div>` : ''}
      ${blockerHtml}
      <button class="btn btn-accent" id="agents-run"${disabled}>${escapeHtml(label)}</button>`;
}

/* Typing in a field used to change nothing until the field was left: Run
 * stayed disabled and "needs a venue" stayed on screen with the venue typed. */
function _typed(key, value) {
  _inputs[key] = value;
  _refusal = [];
  const state = _el && _el.querySelector('#agents-footer-state');
  if (!state) return;
  state.innerHTML = _footerStateHtml(_summary());
  const run = state.querySelector('#agents-run');
  if (run) run.addEventListener('click', _run);
}

function _bind() {
  if (!_el) return;
  const paperSel = _el.querySelector('#agents-paper-select');
  if (paperSel) {
    paperSel.addEventListener('change', () => {
      _paperId = paperSel.value;
      _refusal = [];
      _load();
    });
  }
  _el.querySelectorAll('.agent-check').forEach((box) => {
    box.addEventListener('change', () => {
      const name = box.getAttribute('data-agent');
      if (box.checked) _selected.add(name); else _selected.delete(name);
      _refusal = [];
      _render();
    });
  });
  const venue = _el.querySelector('#agents-venue');
  if (venue) {
    venue.addEventListener('input', () => _typed('venue', venue.value));
    venue.addEventListener('change', () => { _inputs.venue = venue.value; _refusal = []; _render(); });
  }
  const reviews = _el.querySelector('#agents-reviews');
  // Changing the pasted text makes an earlier split out of date, so it is dropped.
  if (reviews) reviews.addEventListener('change', () => { _inputs.reviews_text = reviews.value; _concerns = null; _splitError = ''; _refusal = []; _render(); });
  const split = _el.querySelector('#agents-split');
  if (split) split.addEventListener('click', _split);
  const unsplit = _el.querySelector('#agents-unsplit');
  if (unsplit) unsplit.addEventListener('click', () => { _concerns = null; _refusal = []; _render(); });
  _el.querySelectorAll('.agents-concern').forEach((row) => {
    const i = Number(row.getAttribute('data-i'));
    const set = (next) => { _concerns = next; _refusal = []; _render(); };
    const text = row.querySelector('textarea');
    if (text) text.addEventListener('change', () => set(setConcernText(_concerns, i, text.value)));
    const on = (sel, fn) => { const b = row.querySelector(sel); if (b) b.addEventListener('click', () => set(fn(_concerns, i))); };
    on('.agents-concern-merge', mergeConcernUp);
    on('.agents-concern-add', addConcernAfter);
    on('.agents-concern-remove', removeConcern);
  });
  const folder = _el.querySelector('#agents-results-folder');
  if (folder) {
    folder.addEventListener('input', () => _typed('results_folder', folder.value));
    folder.addEventListener('change', () => { _inputs.results_folder = folder.value; _refusal = []; _render(); });
  }
  const problem = _el.querySelector('#agents-problem');
  if (problem) {
    problem.addEventListener('input', () => _typed('problem_statement', problem.value));
    problem.addEventListener('change', () => { _inputs.problem_statement = problem.value; _refusal = []; _render(); });
  }
  const run = _el.querySelector('#agents-run');
  if (run) run.addEventListener('click', _run);
  _el.querySelectorAll('.agent-view').forEach((btn) => {
    btn.addEventListener('click', () => _viewResult(btn.getAttribute('data-agent')));
  });
}

/** Open the full result of one finished check. Reads what was saved; runs nothing. */
async function _viewResult(agent) {
  const paperId = _paperId;
  drawer.open('<p class="ar-state">Loading the result…</p>');
  let detail = null;
  try {
    detail = await api.getAgentResult(paperId, agent);
  } catch (err) {
    console.error('[agents view] result load error', err);
  }
  // The person may have closed the panel or changed paper while it loaded.
  if (!_el || !drawer.isOpen() || paperId !== _paperId) return;
  drawer.open(resultPanelHtml(detail));
}

/** The split of the pasted comments: a free preview a person can correct. */
function _concernsHtml() {
  if (_concerns === null) {
    const has = String(_inputs.reviews_text || '').trim();
    return `
      <div class="agents-concerns">
        <button type="button" class="btn btn-sm" id="agents-split"${has && !_splitting ? '' : ' disabled'}>${_splitting ? 'Splitting…' : 'Check the split first'}</button>
        <small class="agents-input-hint">Free. Shows the concerns the comments are split into, so you can correct them before any reply is drafted.</small>
        ${_splitError ? `<ul class="agents-blockers" role="alert"><li>${escapeHtml(_splitError)}</li></ul>` : ''}
      </div>`;
  }
  const rows = _concerns.map((c, i) => `
    <li class="agents-concern" data-i="${i}">
      <span class="agents-concern-who">${escapeHtml(c.reviewer)}</span>
      <textarea rows="2" aria-label="Concern ${i + 1}, ${escapeHtml(c.reviewer)}">${escapeHtml(c.text)}</textarea>
      <span class="agents-concern-actions">
        ${i > 0 ? '<button type="button" class="btn btn-sm agents-concern-merge" title="Join this onto the concern above">Join with above</button>' : ''}
        <button type="button" class="btn btn-sm agents-concern-add" title="Add an empty concern below this one">Add below</button>
        <button type="button" class="btn btn-sm agents-concern-remove" title="This concern will get no reply">Remove</button>
      </span>
    </li>`).join('');
  return `
    <div class="agents-concerns">
      <div class="agents-concerns-head">
        <strong>${escapeHtml(concernsLine(_concerns))}</strong>
        <button type="button" class="btn btn-sm" id="agents-unsplit">Discard this split</button>
      </div>
      <small class="agents-input-hint">These are sent as they stand. Edit a concern, join two that belong together, or remove one that needs no reply.</small>
      <ol class="agents-concern-list">${rows}</ol>
    </div>`;
}

async function _split() {
  if (_splitting) return;
  // Read the box directly: a click can arrive before its change event.
  const box = _el && _el.querySelector('#agents-reviews');
  if (box) _inputs.reviews_text = box.value;
  _splitting = true;
  _splitError = '';
  _render();
  try {
    const res = await api.splitReviews(_inputs.reviews_text);
    _concerns = concernsFromSplit(res.concerns);
    if (!_concerns.length) {
      _concerns = null;
      _splitError = 'No separate concerns were found in this text.';
    }
  } catch (err) {
    // Kept as plain text here; it is escaped where it is drawn.
    _splitError = 'The split could not be made: ' + err.message;
  }
  _splitting = false;
  _render();
}

async function _run() {
  if (_running) return;
  _running = true;
  _refusal = [];
  _render();
  let res;
  try {
    // A corrected split is sent as it stands; the server does not split again.
    const inputs = _concerns === null
      ? _inputs : { ..._inputs, concerns: sendableConcerns(_concerns) };
    res = await api.runAgents(_paperId, [..._selected], inputs);
  } catch (err) {
    _running = false;
    _refusal = refusalReasons(err);
    _render();
    return;
  }
  showToast(`Started ${res.agents.length} agent${res.agents.length === 1 ? '' : 's'}`, 'info');
  // Poll the job rather than relying on the event stream, so a missed event
  // can never leave the button stuck on "Running…".
  const poll = async () => {
    if (!_el) return;                               // page left: stop
    let status = 'running';
    try {
      status = (await api.getJob(res.job_id)).status;
    } catch { status = 'unknown'; }
    if (status === 'running') { setTimeout(poll, 1500); return; }
    _running = false;
    if (status === 'failed') showToast('The agent run failed. See each agent’s result.', 'error');
    _load();
  };
  setTimeout(poll, 800);
}
