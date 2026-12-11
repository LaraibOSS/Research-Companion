/**
 * views/paper.js — the Paper page: from an idea and result files to a draft
 * paper, in six steps. The server writes and checks (research_companion/
 * paperwriter); this page shows what it found and never rounds it up.
 *
 * Everything that reaches innerHTML goes through escapeHtml.
 */
import * as api from '../api.js';
import { escapeHtml } from '../format.js';
import { showToast } from '../components/toast.js';
import { ensureActiveResearch } from '../researchGuard.js';
import {
  TABS, ONE_CALL, kindLabel, sectionStatus, sectionCountsLine, citationStatus, numberStatus,
  writeAllPlan, tableSize, svgDataUri, pointsFromText, paperStatsLine, blocksHtml, checkRows,
  reviewModel, concernAsRequest,
} from '../paperHelpers.js';

const e = escapeHtml;
const LAST_KEY = 'rc.paperProject';

let _el = null;
let _projects = [];
let _project = null;     // the open project, as GET /api/paper-projects/{id} returns it
let _tab = 'idea';
let _busy = '';          // what is running, shown on the page; '' when idle
let _error = '';
let _drafts = {};        // text typed and not yet saved, by field
let _outline = null;     // the outline as edited, until saved
let _check = null;
let _paper = null;

export function mount(el) {
  _el = el;
  _el.onclick = _onClick;
  _el.oninput = _onInput;
  _el.onchange = _onChange;
  _render();
  _loadList();
}

export function unmount() {
  if (_el) { _el.onclick = null; _el.oninput = null; _el.onchange = null; }
  _el = null;
}

// ---------------------------------------------------------------------------
// Data
// ---------------------------------------------------------------------------

async function _loadList() {
  try {
    _projects = (await api.listPaperProjects()).projects || [];
  } catch (err) {
    _error = `Your paper projects could not be loaded: ${err.message}`;
    return _render();
  }
  let last = null;
  try { last = sessionStorage.getItem(LAST_KEY); } catch { /* noop */ }
  const pick = _projects.find(p => p.id === last && !p.unreadable) || _projects.find(p => !p.unreadable);
  if (pick && !_project) return _open(pick.id);
  return _render();
}

async function _open(id) {
  try {
    _setProject(await api.getPaperProject(id));
    _error = '';
  } catch (err) {
    _error = `That paper project could not be opened: ${err.message}`;
  }
  _render();
}

function _setProject(project) {
  _project = project;
  _outline = null;
  _check = null;
  _paper = null;
  try { sessionStorage.setItem(LAST_KEY, project.id); } catch { /* noop */ }
}

/** Run one server step: show what is running, then the new project or the reason it failed. */
async function _run(label, fn, { keepDrafts = false } = {}) {
  if (_busy) return false;
  _busy = label;
  _error = '';
  _render();
  let ok = true;
  try {
    const result = await fn();
    if (result && result.id && result.outline) _setProject(result);
    if (!keepDrafts) _drafts = {};
  } catch (err) {
    ok = false;
    _error = err.message || 'That did not work.';
  }
  _busy = '';
  _render();
  return ok;
}

const _d = (key, fallback) => (key in _drafts ? _drafts[key] : (fallback == null ? '' : fallback));
const _pid = () => _project.id;

// ---------------------------------------------------------------------------
// Events
// ---------------------------------------------------------------------------

function _onInput(ev) {
  const t = ev.target;
  if (t.dataset.draft) _drafts[t.dataset.draft] = t.value;
  if (t.dataset.of && t.dataset.of !== 'include' && _outline) {
    const row = _outline[Number(t.dataset.oi)];
    if (row) row[t.dataset.of] = t.dataset.of === 'points' ? pointsFromText(t.value) : t.value;
  }
}

function _onChange(ev) {
  const t = ev.target;
  if (t.id === 'paper-pick') return t.value ? _open(t.value) : null;
  if (t.dataset.of === 'include' && _outline) {
    const row = _outline[Number(t.dataset.oi)];
    if (row) row.include = t.checked;
    return null;
  }
  if (t.dataset.item) {
    // A tick, caption or placement of a table or figure: saved as it changes.
    const patch = { id: t.dataset.id };
    patch[t.dataset.field] = t.type === 'checkbox' ? t.checked : t.value;
    return _run('Saving', () => api.updatePaperProject(_pid(), { [t.dataset.item]: [patch] }), { keepDrafts: true });
  }
  if (t.id === 'chart-table') { _drafts.chartTable = t.value; delete _drafts.chartX; _render(); }
  return null;
}

async function _onClick(ev) {
  const btn = ev.target.closest('[data-act]');
  if (!btn || btn.disabled) return null;
  const act = btn.dataset.act;
  const sid = btn.dataset.sid;
  if (act === 'tab') {
    _tab = btn.dataset.tab;
    _render();
    return _tab === 'paper' ? _loadPaper() : null;
  }
  if (act === 'new') return ensureActiveResearch(() => _create());
  if (act === 'save-idea') return _saveIdea();
  if (act === 'tables') {
    if (!(await _saveIdea())) return null;
    return _run('Reading your result files', () => api.findPaperTables(_pid()));
  }
  if (act === 'chart') return _addChart();
  if (act === 'diagram') {
    return _run('Drawing', () => api.addPaperFigure(_pid(), {
      kind: 'diagram', text: _d('diagramText', ''), caption: _d('diagramCaption', '') }));
  }
  if (act === 'diagram-suggest') {
    return _run('Asking the model for a diagram', async () => {
      const r = await api.suggestPaperDiagram(_pid());
      _drafts.diagramText = r.text;
    }, { keepDrafts: true });
  }
  if (act === 'figure-remove') {
    return _run('Removing', () => api.removePaperFigure(_pid(), btn.dataset.id), { keepDrafts: true });
  }
  if (act === 'outline-add') {
    _editOutline().push({ kind: 'other', title: 'New section', points: [], include: true });
    return _render();
  }
  if (act === 'outline-del') { _editOutline().splice(Number(btn.dataset.oi), 1); return _render(); }
  if (act === 'outline-up' || act === 'outline-down') {
    const rows = _editOutline();
    const i = Number(btn.dataset.oi);
    const j = act === 'outline-up' ? i - 1 : i + 1;
    if (j >= 0 && j < rows.length) [rows[i], rows[j]] = [rows[j], rows[i]];
    return _render();
  }
  if (act === 'outline-save') {
    return _run('Saving the outline', () => api.updatePaperProject(_pid(), { outline: _editOutline() }));
  }
  if (act === 'outline-standard') {
    return _run('Setting the standard outline', () => api.setPaperOutline(_pid(), 'standard'));
  }
  if (act === 'outline-suggest') {
    if (!(await _saveIdea())) return null;
    return _run('Asking the model for an outline', () => api.setPaperOutline(_pid(), 'suggest'));
  }
  if (act === 'write') {
    return _run('Writing this section', () => api.writePaperSection(_pid(), sid), { keepDrafts: true });
  }
  if (act === 'write-all') return _writeAll();
  if (act === 'revise') {
    return _run('Revising this section',
      () => api.revisePaperSection(_pid(), sid, _d(`ask:${sid}`, '')), { keepDrafts: true });
  }
  if (act === 'save-text') {
    const ok = await _run('Checking your edit',
      () => api.setPaperSectionText(_pid(), sid, _d(`text:${sid}`, '')), { keepDrafts: true });
    if (ok) delete _drafts[`text:${sid}`];
    return _render();
  }
  if (act === 'undo') {
    delete _drafts[`text:${sid}`];
    return _run('Putting the earlier text back', () => api.undoPaperSection(_pid(), sid), { keepDrafts: true });
  }
  if (act === 'check') {
    return _run('Checking the paper', async () => {
      const found = await api.checkPaper(_pid());
      // Sections are checked again on the server; show those same checks.
      if (found.project) _setProject(found.project);
      _check = found;
    }, { keepDrafts: true });
  }
  if (act === 'reviewer') {
    const kept = _check;
    const ok = await _run('Asking for a reviewer\'s read', () => api.reviewPaper(_pid()), { keepDrafts: true });
    _check = kept;   // the free check is still what it was
    if (ok) _render();
    return null;
  }
  if (act === 'use-concern') {
    const model = reviewModel(_project);
    const concern = model && model.concerns[Number(btn.dataset.ci)];
    if (!concern || !concern.canRevise) return null;
    _drafts['ask:' + concern.section_id] = concernAsRequest(concern);
    _tab = 'write';
    _render();
    showToast(`The request is filled in under ${concern.section}. Choose Revise there to send it: one model call.`, 'info');
    return null;
  }
  if (act === 'download') return _download(btn.dataset.what, btn.dataset.id);
  return null;
}

async function _create() {
  const title = (_d('newTitle', '') || '').trim();
  if (!title) { _error = 'Give the paper a working title first.'; return _render(); }
  const ok = await _run('Creating', () => api.newPaperProject({ title }));
  if (ok) { _tab = 'idea'; _loadListQuiet(); }
  return ok;
}

async function _loadListQuiet() {
  try {
    _projects = (await api.listPaperProjects()).projects || [];
    _render();
  } catch { /* the page still works without the list */ }
}

async function _saveIdea() {
  const p = _project;
  const ok = await _run('Saving', () => api.updatePaperProject(_pid(), {
    title: _d('title', p.title), idea: _d('idea', p.idea),
    venue: _d('venue', p.venue), results_folder: _d('results_folder', p.results_folder),
  }), { keepDrafts: true });
  if (ok) for (const k of ['title', 'idea', 'venue', 'results_folder']) delete _drafts[k];
  return ok;
}

function _addChart() {
  const table = _chartTable();
  if (!table) return null;
  const ys = [..._el.querySelectorAll('[data-chart-y]:checked')].map(c => c.value);
  return _run('Drawing', () => api.addPaperFigure(_pid(), {
    kind: 'chart', table_id: table.id, x: _d('chartX', table.columns[0]), ys,
    chart_kind: _d('chartKind', 'bar'), caption: _d('chartCaption', '') }), { keepDrafts: true });
}

/** Write each unwritten ticked section in turn. Stops at the first failure. */
async function _writeAll() {
  const ids = writeAllPlan(_project).ids;
  const titles = Object.fromEntries(_project.outline.map(s => [s.id, s.title]));
  for (let i = 0; i < ids.length; i++) {
    const ok = await _run(`Writing ${titles[ids[i]]} (${i + 1} of ${ids.length})`,
      () => api.writePaperSection(_pid(), ids[i]), { keepDrafts: true });
    if (!_el) return;
    if (!ok) {
      _error = `Stopped at ${titles[ids[i]]}: ${_error} ${i} of ${ids.length} were written.`;
      _render();
      return;
    }
  }
  showToast(`${ids.length} section${ids.length === 1 ? '' : 's'} written. Read the checks on each.`, 'success');
}

async function _loadPaper() {
  if (!_project) return;
  try {
    _paper = await api.getAssembledPaper(_pid());
    _error = '';
  } catch (err) {
    _paper = null;
    _error = `The paper could not be put together: ${err.message}`;
  }
  _render();
}

function _download(what, id) {
  if (!_paper) return;
  const base = (_project.title || 'paper').replace(/[^A-Za-z0-9]+/g, '-')
    .replace(/^-|-$/g, '').toLowerCase() || 'paper';
  const file = {
    markdown: [_paper.markdown, `${base}.md`, 'text/markdown'],
    latex: [_paper.latex, `${base}.tex`, 'application/x-tex'],
    bibtex: [_paper.bibtex, 'refs.bib', 'application/x-bibtex'],
    figure: [(_paper.figures || {})[id] || '', `${id}.svg`, 'image/svg+xml'],
  }[what];
  if (!file || !file[0]) return;
  const url = URL.createObjectURL(new Blob([file[0]], { type: file[2] }));
  const a = document.createElement('a');
  a.href = url;
  a.download = file[1];
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function _editOutline() {
  if (!_outline) _outline = (_project.outline || []).map(s => ({ ...s, points: (s.points || []).slice() }));
  return _outline;
}

function _chartTable() {
  const tables = _project.tables || [];
  return tables.find(t => t.id === _d('chartTable', '')) || tables[0] || null;
}

// ---------------------------------------------------------------------------
// Rendering
// ---------------------------------------------------------------------------

const _free = (text) => `<span class="paper-cost paper-cost--free">Free. ${e(text)}</span>`;
const _paid = (text) => `<span class="paper-cost paper-cost--paid">${e(text)}</span>`;
const _dis = () => (_busy ? ' disabled' : '');
const _sel = (on) => (on ? ' selected' : '');
const _chk = (on) => (on ? ' checked' : '');

function _render() {
  if (!_el) return;
  const options = _projects.map(p => {
    const current = _sel(_project && p.id === _project.id);
    const off = p.unreadable ? ' disabled' : '';
    const note = p.unreadable ? ' (could not be read)' : '';
    return `<option value="${e(p.id)}"${current}${off}>${e(p.title)}${e(note)}</option>`;
  }).join('');
  const picker = _projects.length
    ? `<select id="paper-pick" class="paper-pick" aria-label="Paper project">${options}</select>` : '';
  const busy = _busy ? `<p class="paper-busy" role="status">${e(_busy)}…</p>` : '';
  const error = _error ? `<p class="paper-error" role="alert">${e(_error)}</p>` : '';
  const empty = '<div class="paper-empty muted">No paper project yet. Type a working title above and choose New paper.</div>';
  const body = _project ? _projectHtml() : empty;
  _el.innerHTML = `
    <div class="paper-view">
      <div class="paper-head">
        <div>
          <h2>Paper</h2>
          <p class="muted">Write a draft paper from your idea, your result files and your library. A model writes; this page checks every citation and number and shows what it could not verify.</p>
        </div>
        <div class="paper-head-actions">
          ${picker}
          <input class="add-input paper-new-title" data-draft="newTitle" placeholder="Working title of a new paper" aria-label="Working title of a new paper" value="${e(_d('newTitle', ''))}">
          <button class="btn btn-secondary btn-sm" data-act="new">New paper</button>
        </div>
      </div>
      ${busy}
      ${error}
      ${body}
    </div>`;
}

function _projectHtml() {
  const tabs = TABS.map(t => {
    const on = t.key === _tab;
    const cls = on ? ' paper-tab--active' : '';
    const cur = on ? ' aria-current="step"' : '';
    return `<button class="paper-tab${cls}" data-act="tab" data-tab="${e(t.key)}"${cur}>${e(t.label)}</button>`;
  }).join('');
  const panels = { idea: _ideaHtml, evidence: _evidenceHtml, outline: _outlineHtml,
                   write: _writeHtml, check: _checkHtml, paper: _paperHtml };
  const panel = panels[_tab]();
  return `<div class="paper-tabs" role="group" aria-label="Steps">${tabs}</div><div class="paper-body">${panel}</div>`;
}

function _ideaHtml() {
  const p = _project;
  return `
    <div class="paper-card">
      <label class="paper-label" for="paper-title">Working title</label>
      <input id="paper-title" class="add-input paper-wide" data-draft="title" value="${e(_d('title', p.title))}">
      <label class="paper-label" for="paper-idea">Your idea and findings, in your own words</label>
      <p class="muted paper-hint">What the problem is, what you did, and what you found. The writer is given only this, your tables and passages from your library. It is told not to add results you did not give it.</p>
      <textarea id="paper-idea" class="paper-textarea" rows="9" data-draft="idea">${e(_d('idea', p.idea))}</textarea>
      <label class="paper-label" for="paper-venue">Target venue (optional)</label>
      <input id="paper-venue" class="add-input paper-wide" data-draft="venue" placeholder="For example: ACL, NeurIPS, ICLR" value="${e(_d('venue', p.venue))}">
      <label class="paper-label" for="paper-results">Folder with your results (optional)</label>
      <p class="muted paper-hint">A folder on this computer with your result files (.csv, .tsv, .json, .jsonl, .md) and logs. Tables are read from it, and every number in the paper is looked up in it. Nothing in it is sent anywhere.</p>
      <input id="paper-results" class="add-input paper-wide" data-draft="results_folder" placeholder="The full path of the folder" value="${e(_d('results_folder', p.results_folder))}">
      <div class="paper-actions"><button class="btn btn-primary" data-act="save-idea"${_dis()}>Save</button></div>
    </div>`;
}

function _placeSelect(kind, item) {
  const rows = (_project.outline || []).map(s =>
    `<option value="${e(s.id)}"${_sel(item.section === s.id)}>After ${e(s.title)}</option>`).join('');
  return `<select class="paper-place" data-item="${e(kind)}" data-id="${e(item.id)}" data-field="section" aria-label="Where it goes"><option value="">Where it fits best</option>${rows}</select>`;
}

function _tablePreview(t) {
  const head = (t.columns || []).map(c => `<th>${e(c)}</th>`).join('');
  const all = t.rows || [];
  const rows = all.slice(0, 8).map(r => `<tr>${r.map(c => `<td>${e(c)}</td>`).join('')}</tr>`).join('');
  const more = all.length > 8 ? `<p class="muted paper-hint">${e(String(all.length - 8))} more rows are not shown here.</p>` : '';
  return `<div class="paper-table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${rows}</tbody></table></div>${more}`;
}

function _tableItemHtml(t) {
  return `
    <li class="paper-item">
      <div class="paper-item-head">
        <label><input type="checkbox" data-item="tables" data-id="${e(t.id)}" data-field="include"${_chk(t.include !== false)}> In the paper</label>
        <input class="add-input paper-caption" data-item="tables" data-id="${e(t.id)}" data-field="caption" value="${e(t.caption)}" aria-label="Caption">
        ${_placeSelect('tables', t)}
      </div>
      <p class="muted paper-hint">From ${e(t.source)} · ${e(tableSize(t))}</p>
      <details><summary>Show the table</summary>${_tablePreview(t)}</details>
    </li>`;
}

function _figureItemHtml(f) {
  const skipped = f.rows_skipped
    ? `<p class="muted paper-hint">${e(String(f.rows_skipped))} rows are not plotted: a chosen column is not a number there.</p>` : '';
  return `
    <li class="paper-item">
      <div class="paper-item-head">
        <label><input type="checkbox" data-item="figures" data-id="${e(f.id)}" data-field="include"${_chk(f.include !== false)}> In the paper</label>
        <input class="add-input paper-caption" data-item="figures" data-id="${e(f.id)}" data-field="caption" value="${e(f.caption)}" aria-label="Caption">
        ${_placeSelect('figures', f)}
        <button class="btn btn-secondary btn-sm" data-act="figure-remove" data-id="${e(f.id)}"${_dis()}>Remove</button>
      </div>
      ${skipped}
      <img class="paper-figure-img" alt="${e(f.caption)}" src="${e(svgDataUri(f.svg))}">
    </li>`;
}

function _chartFormHtml() {
  const tables = _project.tables || [];
  const ct = _chartTable();
  if (!ct) return '<p class="muted paper-hint">Read your tables first; a chart is drawn from a table.</p>';
  const tableOptions = tables.map(t => `<option value="${e(t.id)}"${_sel(t.id === ct.id)}>${e(t.caption)}</option>`).join('');
  const x = _d('chartX', ct.columns[0]);
  const xOptions = ct.columns.map(c => `<option${_sel(c === x)}>${e(c)}</option>`).join('');
  const kind = _d('chartKind', 'bar');
  const ys = ct.columns.slice(1).map(c => `<label><input type="checkbox" data-chart-y value="${e(c)}"> ${e(c)}</label>`).join('');
  return `
    <div class="paper-form">
      <label>Table <select id="chart-table">${tableOptions}</select></label>
      <label>Across <select data-draft="chartX">${xOptions}</select></label>
      <label>As <select data-draft="chartKind"><option value="bar"${_sel(kind === 'bar')}>Bars</option><option value="line"${_sel(kind === 'line')}>Lines</option></select></label>
      <fieldset class="paper-ys"><legend>Columns to plot</legend>${ys}</fieldset>
      <input class="add-input paper-caption" data-draft="chartCaption" placeholder="Caption (optional)" aria-label="Chart caption" value="${e(_d('chartCaption', ''))}">
      <button class="btn btn-secondary btn-sm" data-act="chart"${_dis()}>Draw chart</button>
    </div>`;
}

function _evidenceHtml() {
  const p = _project;
  const tables = p.tables || [];
  const skipped = p.tables_skipped || [];
  const none = p.tables_files_read != null ? 'No table was found in that folder.' : 'No tables read yet.';
  const tableList = tables.length
    ? `<ul class="paper-list">${tables.map(_tableItemHtml).join('')}</ul>`
    : `<p class="muted paper-hint">${e(none)}</p>`;
  const skippedHtml = skipped.length
    ? `<details><summary>${e(String(skipped.length))} file${skipped.length === 1 ? '' : 's'} not used</summary><ul class="paper-plain">${skipped.map(s => `<li>${e(s[0])}: ${e(s[1])}</li>`).join('')}</ul></details>` : '';
  const figures = (p.figures || []).map(_figureItemHtml).join('');
  const figureCard = figures ? `<div class="paper-card"><h3>Figures</h3><ul class="paper-list">${figures}</ul></div>` : '';
  return `
    <div class="paper-card">
      <h3>Tables from your results</h3>
      <div class="paper-actions"><button class="btn btn-primary" data-act="tables"${_dis()}>Read tables from the results folder</button>${_free('Reads files on this computer. Every cell is kept as written.')}</div>
      ${tableList}
      ${skippedHtml}
    </div>
    <div class="paper-card">
      <h3>Charts</h3>
      <p class="paper-hint">${_free('Drawn by code from the table, not by a model.')}</p>
      ${_chartFormHtml()}
    </div>
    <div class="paper-card">
      <h3>Method diagram</h3>
      <p class="muted paper-hint">Write boxes and arrows, one chain per line. Name an arrow after a colon.</p>
      <textarea class="paper-textarea paper-mono" rows="5" data-draft="diagramText" aria-label="Boxes and arrows" placeholder="Input tokens -> Encoder -> Recurrent block -> Output head&#10;Recurrent block -> Recurrent block: repeat k times">${e(_d('diagramText', ''))}</textarea>
      <input class="add-input paper-caption" data-draft="diagramCaption" placeholder="Caption (optional)" aria-label="Diagram caption" value="${e(_d('diagramCaption', ''))}">
      <div class="paper-actions">
        <button class="btn btn-secondary btn-sm" data-act="diagram"${_dis()}>Draw diagram</button>${_free('Drawn by code from your text.')}
      </div>
      <div class="paper-actions">
        <button class="btn btn-secondary btn-sm" data-act="diagram-suggest"${_dis()}>Suggest from my idea</button>${_paid(`Uses ${ONE_CALL}. It fills the box above for you to correct; nothing is drawn until you choose Draw diagram.`)}
      </div>
    </div>
    ${figureCard}`;
}

function _outlineRowHtml(s, i, n, kinds) {
  const kindOptions = kinds.map(k => `<option value="${e(k)}"${_sel(k === s.kind)}>${e(kindLabel(k))}</option>`).join('');
  return `
    <li class="paper-item">
      <div class="paper-item-head">
        <label><input type="checkbox" data-oi="${i}" data-of="include"${_chk(s.include !== false)}> In the paper</label>
        <input class="add-input paper-caption" data-oi="${i}" data-of="title" value="${e(s.title)}" aria-label="Section title">
        <select data-oi="${i}" data-of="kind" aria-label="Kind of section">${kindOptions}</select>
        <button class="btn btn-secondary btn-sm" data-act="outline-up" data-oi="${i}" aria-label="Move up"${i === 0 ? ' disabled' : ''}>&uarr;</button>
        <button class="btn btn-secondary btn-sm" data-act="outline-down" data-oi="${i}" aria-label="Move down"${i === n - 1 ? ' disabled' : ''}>&darr;</button>
        <button class="btn btn-secondary btn-sm" data-act="outline-del" data-oi="${i}">Remove</button>
      </div>
      <textarea class="paper-textarea" rows="3" data-oi="${i}" data-of="points" aria-label="What this section must cover, one point per line" placeholder="What this section must cover, one point per line">${e((s.points || []).join('\n'))}</textarea>
    </li>`;
}

function _outlineHtml() {
  const rows = _editOutline();
  const kinds = _project.section_kinds || [];
  const list = rows.map((s, i) => _outlineRowHtml(s, i, rows.length, kinds)).join('');
  return `
    <div class="paper-card">
      <p class="muted paper-hint">The writer follows these points. Untick a section to leave it out of the paper; its text is kept.</p>
      <ul class="paper-list">${list}</ul>
      <div class="paper-actions">
        <button class="btn btn-secondary btn-sm" data-act="outline-add">Add a section</button>
        <button class="btn btn-primary" data-act="outline-save"${_dis()}>Save outline</button>
      </div>
      <div class="paper-actions">
        <button class="btn btn-secondary btn-sm" data-act="outline-standard"${_dis()}>Replace with the standard outline</button>${_free('The usual nine sections.')}
      </div>
      <div class="paper-actions">
        <button class="btn btn-secondary btn-sm" data-act="outline-suggest"${_dis()}>Suggest an outline from my idea</button>${_paid(`Replaces the outline. Uses ${ONE_CALL}.`)}
      </div>
    </div>`;
}

function _sectionCheckHtml(section) {
  const check = section.check || {};
  const cites = (check.citations || []).map(c => {
    const st = citationStatus(c.status);
    const quote = c.quote ? `<blockquote>&ldquo;${e(c.quote)}&rdquo;</blockquote>` : '';
    const other = c.found_in ? `<p class="muted paper-hint">These words are in [S${e(String(c.found_in))}] ${e(c.found_in_title || '')}. Cite that passage, or change the sentence.</p>` : '';
    return `<li><span class="paper-pill paper-pill--${e(st.tone)}">${e(st.label)}</span> [S${e(String(c.n))}] ${e(c.title)}${quote}${other}</li>`;
  }).join('');
  const nums = (check.numbers || []).map(n => {
    const st = numberStatus(n.status);
    const where = n.where ? ` <span class="muted">(${e(n.where)})</span>` : '';
    return `<li><span class="paper-pill paper-pill--${e(st.tone)}">${e(st.label)}</span> ${e(n.text)}${where} <span class="muted">&ldquo;${e(n.context)}&rdquo;</span></li>`;
  }).join('');
  const offered = (section.sources || []).map(s => {
    const cut = s.shortened ? ' <span class="muted">(shortened to fit)</span>' : '';
    return `<li>[S${e(String(s.n))}] ${e(s.title)} · ${e(s.section)}${cut}</li>`;
  }).join('');
  const citesHtml = cites ? `<ul class="paper-plain">${cites}</ul>` : '<p class="muted paper-hint">This section cites nothing.</p>';
  const numsHtml = nums ? `<ul class="paper-plain">${nums}</ul>`
    : '<p class="muted paper-hint">No number here was long enough to look up (a decimal point or percent sign, and three digits).</p>';
  const offeredHtml = offered ? `<ul class="paper-plain">${offered}</ul>`
    : '<p class="muted paper-hint">No passage in your library matched this section, so it was written without sources.</p>';
  const note = check.note ? `<p class="paper-error">${e(check.note)}</p>` : '';
  return `
    <details class="paper-checks">
      <summary>What was checked</summary>
      <h4>Citations</h4>${citesHtml}
      <h4>Numbers</h4>${numsHtml}
      ${note}
      <h4>Passages the model was given</h4>${offeredHtml}
    </details>`;
}

function _sectionCardHtml(s) {
  const section = (_project.sections || {})[s.id] || {};
  const st = sectionStatus(section);
  const has = !!section.text;
  const textKey = 'text:' + s.id;
  const askKey = 'ask:' + s.id;
  const dirty = textKey in _drafts && _drafts[textKey] !== section.text;
  const sid = e(s.id);
  const head = has
    ? `<p class="paper-counts">${e(sectionCountsLine(section))}</p>`
    : `<p class="muted paper-hint">${e((s.points || []).join(' '))}</p>`;
  const rows = has ? Math.min(18, Math.max(6, Math.ceil(section.text.length / 110))) : 0;
  const area = has
    ? `<textarea class="paper-textarea" rows="${rows}" data-draft="${e(textKey)}" aria-label="Text of ${e(s.title)}">${e(_d(textKey, section.text))}</textarea>` : '';
  const saveBtn = has
    ? `<button class="btn btn-secondary btn-sm" data-act="save-text" data-sid="${sid}"${_busy || !dirty ? ' disabled' : ''}>Save my edit and check it</button>` : '';
  const undoBtn = has && section.previous_text
    ? `<button class="btn btn-secondary btn-sm" data-act="undo" data-sid="${sid}"${_dis()}>Put the earlier text back</button>` : '';
  const revise = has ? `
        <div class="paper-actions">
          <input class="add-input paper-caption" data-draft="${e(askKey)}" aria-label="What to change" placeholder="What to change (optional). The problems found are always passed on." value="${e(_d(askKey, ''))}">
          <button class="btn btn-secondary btn-sm" data-act="revise" data-sid="${sid}"${_dis()}>Revise</button>
        </div>${_sectionCheckHtml(section)}` : '';
  return `
      <li class="paper-item paper-section">
        <div class="paper-item-head">
          <h3>${e(s.title)}</h3>
          <span class="paper-pill paper-pill--${e(st.tone)}">${e(st.label)}</span>
        </div>
        ${head}
        ${area}
        <div class="paper-actions">
          <button class="btn ${has ? 'btn-secondary' : 'btn-primary'} btn-sm" data-act="write" data-sid="${sid}"${_dis()}>${has ? 'Write again' : 'Write this section'}</button>
          ${saveBtn}
          ${undoBtn}
        </div>${revise}
      </li>`;
}

function _writeHtml() {
  const plan = writeAllPlan(_project);
  const cards = (_project.outline || []).filter(s => s.include !== false).map(_sectionCardHtml).join('');
  return `
    <div class="paper-card">
      <p class="paper-hint">${_paid(`Write, Write again and Revise each use ${ONE_CALL}. Saving your own edit is free.`)}</p>
      <div class="paper-actions">
        <button class="btn btn-primary" data-act="write-all"${_busy || plan.n === 0 ? ' disabled' : ''}>Write all unwritten sections</button>
        <span class="muted">${e(plan.line)}</span>
      </div>
    </div>
    <ul class="paper-list">${cards}</ul>`;
}

function _checkHtml() {
  const rows = _check ? checkRows(_check).map(r => {
    const items = r.items.length ? `<ul class="paper-plain">${r.items.map(i => `<li>${e(i)}</li>`).join('')}</ul>` : '';
    const note = r.note ? `<p class="muted paper-hint">${e(r.note)}</p>` : '';
    return `
    <li class="paper-item paper-check paper-check--${e(r.tone)}">
      <h4>${e(r.label)}</h4>
      <p>${e(r.text)}</p>
      ${items}
      ${note}
    </li>`;
  }).join('') : '';
  const list = _check ? `<ul class="paper-list">${rows}</ul>` : '';
  const model = reviewModel(_project);
  const concerns = model ? model.concerns.map((c, i) => {
    const where = c.section ? e(c.section) : 'No section of the paper was named';
    const quote = c.quote ? `<blockquote>&ldquo;${e(c.quote)}&rdquo;</blockquote>` : '';
    const changed = c.changedSince ? '<p class="muted paper-hint">This section has changed since the review.</p>' : '';
    const suggestion = c.suggestion ? `<p class="paper-hint"><b>Suggestion:</b> ${e(c.suggestion)}</p>` : '';
    const use = c.canRevise ? `<button class="btn btn-secondary btn-sm" data-act="use-concern" data-ci="${i}">Use this in Revise</button>` : '';
    return `
    <li class="paper-item paper-check paper-check--${e(c.tone)}">
      <h4><span class="paper-pill paper-pill--${e(c.tone)}">${e(c.severityLabel)}</span> ${where}</h4>
      <p>${e(c.concern)}</p>
      ${quote}
      <p class="muted paper-hint">${e(c.quoteLabel)}</p>
      ${changed}
      ${suggestion}
      ${use}
    </li>`;
  }).join('') : '';
  const reviewList = model ? `<p class="paper-hint">${e(model.summary)}</p><ul class="paper-list">${concerns}</ul>` : '';
  return `
    <div class="paper-card">
      <div class="paper-actions"><button class="btn btn-primary" data-act="check"${_dis()}>Check the paper</button>${_free('Runs on this computer. No model, no network.')}</div>
      <p class="muted paper-hint">Looks at the ticked sections as they are now: citations, numbers, sections not written, papers your library cites often that this paper does not, wording that matches a library paper, and the venue's rules.</p>
    </div>
    ${list}
    <div class="paper-card">
      <h3>A reviewer's read</h3>
      <div class="paper-actions"><button class="btn btn-secondary" data-act="reviewer"${_dis()}>${model ? 'Ask again' : 'Ask for a reviewer\'s read'}</button>${_paid(`Uses ${ONE_CALL}.`)}</div>
      <p class="muted paper-hint">A model reads the written sections as a reviewer would and lists its concerns. It is a judgement, not a check: each concern must quote your paper, and this page looks the quote up.</p>
      ${reviewList}
    </div>`;
}

function _paperHtml() {
  if (!_paper) return '<div class="paper-card"><p class="muted">Putting the paper together…</p></div>';
  const line = paperStatsLine(_paper.stats);
  const figs = Object.keys(_paper.figures || {}).map(id =>
    `<button class="btn btn-secondary btn-sm" data-act="download" data-what="figure" data-id="${e(id)}">${e(id)}.svg</button>`).join('');
  return `
    <div class="paper-card">
      <p class="paper-stats paper-stats--${e(line.tone)}">${e(line.text)}</p>
      <p class="muted paper-hint">This is a draft for you to edit, built from the sections, tables and figures you ticked. Read and check every line before you submit it. The zip holds the LaTeX, the references, the Markdown and the figures; the LaTeX compiles as it is.</p>
      <div class="paper-actions">
        <a class="btn btn-primary btn-sm" href="${e(api.paperZipUrl(_pid()))}" download="paper.zip">Download everything (.zip)</a>
        <button class="btn btn-secondary btn-sm" data-act="download" data-what="markdown">Download Markdown</button>
        <button class="btn btn-secondary btn-sm" data-act="download" data-what="latex">Download LaTeX</button>
        <button class="btn btn-secondary btn-sm" data-act="download" data-what="bibtex"${_paper.bibtex ? '' : ' disabled'}>Download references (.bib)</button>
        ${figs}
      </div>
    </div>
    <article class="paper-preview">${blocksHtml(_paper.blocks, e)}</article>`;
}
