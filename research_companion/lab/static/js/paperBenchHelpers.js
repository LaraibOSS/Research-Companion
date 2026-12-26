/**
 * paperBenchHelpers.js — the Benchmark panel of the Paper page, as text.
 *
 * Pure: takes what /api/paper-bench/* answers and returns sentences and
 * rows. Every count is written with its total, and a paper that was not
 * run is never counted in a share.
 */

const n = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
const plural = (k, one, many) => `${k} ${k === 1 ? one : many}`;
const of = (a, b) => `${n(a)} of ${n(b)}`;

/** Below this many papers the totals are an indication, not a result. */
export const FEW_PAPERS = 10;

/** One library paper as a row to tick: usable, or why not. */
export function caseRow(c) {
  const row = { id: String((c && c.paper_id) || ''), title: String((c && c.title) || (c && c.paper_id) || ''),
    usable: !!(c && c.usable), line: '' };
  if (!row.usable) {
    row.line = `Cannot be used. ${(c && c.reason) || ''}`.trim();
    return row;
  }
  row.line = `${of(c.their_references_in_library, c.their_references)} of its references are in your library.`;
  if (n(c.their_entries_not_read)) {
    row.line += ` ${plural(n(c.their_entries_not_read), 'entry', 'entries')} of its list could not be read.`;
  }
  return row;
}

/**
 * What a run would cost, said before the click.
 * @returns {{calls:number, line:string, canRun:boolean}}
 */
export function benchPlan(cases, ticked, sections, find, maxCases) {
  const usable = new Set((Array.isArray(cases) ? cases : []).filter(c => c && c.usable).map(c => c.paper_id));
  const papers = (Array.isArray(ticked) ? ticked : []).filter(id => usable.has(id));
  const kinds = Array.isArray(sections) ? sections.filter(Boolean) : [];
  const limit = n(maxCases) || FEW_PAPERS;
  if (!usable.size) {
    return { calls: 0, canRun: false, line: 'No paper in this research can be written again yet. Each row says why.' };
  }
  if (!papers.length) return { calls: 0, canRun: false, line: 'Tick the papers to write again.' };
  if (!kinds.length) return { calls: 0, canRun: false, line: 'Tick at least one section to write.' };
  if (papers.length > limit) {
    return { calls: 0, canRun: false, line: `At most ${limit} papers in one run; ${papers.length} are ticked.` };
  }
  const calls = papers.length * kinds.length;
  let line = `${plural(papers.length, 'paper', 'papers')} × ${plural(kinds.length, 'section', 'sections')} = `
    + `${plural(calls, 'model call', 'model calls')} on your provider.`;
  if (n(find) > 0) {
    line += ` The public catalogues are searched by each paper's title first: free, and only the words of the title are sent.`;
  }
  return { calls, canRun: true, line };
}

/**
 * How far a background run is, from GET /api/paper-bench/status.
 * @returns {{running:boolean, failed:boolean, line:string}}
 */
export function benchProgress(status) {
  const s = status && typeof status === 'object' ? status : {};
  const total = n(s.total);
  const done = Math.min(n(s.done), total);
  if (s.status === 'running') {
    let line = `Writing: ${of(done, total)} ${total === 1 ? 'paper' : 'papers'} done.`;
    if (s.current) line += ` Now: ${s.current}.`;
    line += ' The run goes on if you leave this page, for as long as the Lab is running. What is done is saved after every paper.';
    return { running: true, failed: false, line };
  }
  if (s.status === 'failed') {
    return { running: false, failed: true,
      line: `The run stopped after ${of(done, total)} ${total === 1 ? 'paper' : 'papers'}. ${s.detail || 'No reason was given.'}` };
  }
  return { running: false, failed: false, line: '' };
}

/**
 * The last run as headline sentences and one row per paper.
 * `running` says a run is going now, so an unfinished result is one still
 * being written, not one that was cut short.
 */
export function benchResult(result, running = false) {
  const r = result && typeof result === 'object' ? result : null;
  if (!r || r.ran === false || !r.summary) return { ran: false, lines: [], rows: [], warnings: [], note: '' };
  const s = r.summary;
  const lines = [];
  lines.push(`${of(s.ran, s.cases)} ${n(s.cases) === 1 ? 'paper was' : 'papers were'} written again, with `
    + `${plural(n(s.model_calls), 'model call', 'model calls')}.`);
  if (n(s.ran)) {
    const sec = s.sections || {};
    const cit = s.citations || {};
    lines.push(`Sections written: ${of(sec.written, sec.asked)}.`);
    lines.push(n(cit.total)
      ? `Citations whose quote was found in the source: ${of(cit.verified, cit.total)}.`
      : 'The drafts cited nothing, so there is no share of verified citations.');
    lines.push(`References of the real papers that the drafts also cite: ${of(s.cited_of_theirs, s.their_references)}. `
      + `The writer could cite ${n(s.their_references_citable)} of them (in your library, or found and used); `
      + `it cited ${of(s.cited_of_theirs, s.their_references_citable)} of those.`);
    if (n(s.cited_not_in_theirs)) {
      lines.push(`${plural(n(s.cited_not_in_theirs), 'paper', 'papers')} cited by the drafts ${n(s.cited_not_in_theirs) === 1 ? 'is' : 'are'} not in the real papers' lists.`);
    }
  }
  const warnings = [];
  if (r.finished === false) {
    const asked = n(r.papers_asked);
    warnings.push(running
      ? `This run is still going: ${of(s.cases, asked)} papers so far. The counts below will change.`
      : `This run did not finish: it stopped after ${of(s.cases, asked)} papers. The rest were not written, so the counts below cover ${of(s.cases, asked)} papers.`);
  }
  if (n(s.their_entries_not_read)) {
    warnings.push(`${plural(n(s.their_entries_not_read), 'reference entry', 'reference entries')} of the real papers could not be read and ${n(s.their_entries_not_read) === 1 ? 'is' : 'are'} not counted.`);
  }
  if (n(s.searches_not_run)) {
    warnings.push(`${plural(n(s.searches_not_run), 'catalogue search', 'catalogue searches')} could not be run; those papers were written from the library alone.`);
  }
  if (n(s.own_passages_shown)) {
    warnings.push(`${plural(n(s.own_passages_shown), 'passage', 'passages')} of a paper's own text reached the writer. That must be 0: do not use this run.`);
  }
  if (n(s.ran) && n(s.ran) < FEW_PAPERS) {
    warnings.push(`With ${plural(n(s.ran), 'paper', 'papers')} this is an indication, not a result.`);
  }
  const rows = (Array.isArray(r.cases) ? r.cases : []).map((c) => {
    const title = String(c.title || c.paper_id || '');
    if (!c.usable) return { title, ran: false, cells: [], line: `Not run. ${c.reason || ''}`.trim() };
    const sec = c.sections || {};
    const cit = c.citations || {};
    const failed = Array.isArray(c.sections_failed) ? c.sections_failed.length : 0;
    return {
      title, ran: true, projectId: String(c.project_id || ''),
      cells: [
        of(sec.written, sec.included),
        n(cit.total) ? of(cit.verified, cit.total) : 'none cited',
        `${of(c.cited_of_theirs, c.their_references_citable)} it could cite (${n(c.their_references)} in all)`,
      ],
      line: failed ? `${plural(failed, 'section', 'sections')} could not be written: ${c.sections_failed[0].reason || ''}`.trim() : '',
    };
  });
  return { ran: true, when: String(r.ran_at || ''), lines, rows, warnings, note: String(s.note || '') };
}

export const RESULT_COLUMNS = ['Paper', 'Sections written', 'Citations verified', 'Its references cited'];
