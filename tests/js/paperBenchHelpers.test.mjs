import { test } from 'node:test';
import assert from 'node:assert/strict';
import { caseRow, benchPlan, benchResult, FEW_PAPERS } from '../../research_companion/lab/static/js/paperBenchHelpers.js';

const CASES = [
  { paper_id: 'a', title: 'A', usable: true, their_references: 62, their_references_in_library: 9, their_entries_not_read: 3 },
  { paper_id: 'b', title: 'B', usable: true, their_references: 40, their_references_in_library: 1, their_entries_not_read: 0 },
  { paper_id: 'c', title: 'C', usable: false, reason: 'It has no abstract in your library, so there is no idea to write from.' },
];

test('a usable paper says how many of its references are in the library, with the total', () => {
  const row = caseRow(CASES[0]);
  assert.equal(row.usable, true);
  assert.equal(row.line, '9 of 62 of its references are in your library. 3 entries of its list could not be read.');
});

test('a paper that cannot be used says why and is not tickable', () => {
  const row = caseRow(CASES[2]);
  assert.equal(row.usable, false);
  assert.match(row.line, /^Cannot be used\. It has no abstract/);
});

test('the plan states the number of model calls before the click', () => {
  const plan = benchPlan(CASES, ['a', 'b'], ['introduction', 'related_work'], 0, 10);
  assert.equal(plan.calls, 4);
  assert.equal(plan.canRun, true);
  assert.equal(plan.line, '2 papers × 2 sections = 4 model calls on your provider.');
  assert.equal(benchPlan(CASES, ['a'], ['introduction'], 0, 10).line, '1 paper × 1 section = 1 model call on your provider.');
});

test('a ticked paper that cannot be used is not counted in the cost', () => {
  assert.equal(benchPlan(CASES, ['a', 'c'], ['introduction'], 0, 10).calls, 1);
});

test('nothing ticked, no section, or too many papers cannot run', () => {
  assert.equal(benchPlan(CASES, [], ['introduction'], 0, 10).canRun, false);
  assert.equal(benchPlan(CASES, ['a'], [], 0, 10).canRun, false);
  const many = benchPlan(CASES, ['a', 'b'], ['introduction'], 0, 1);
  assert.equal(many.canRun, false);
  assert.match(many.line, /At most 1 papers in one run; 2 are ticked/);
  assert.match(benchPlan([CASES[2]], [], [], 0, 10).line, /No paper in this research can be written again/);
});

test('the plan says what a catalogue search sends', () => {
  assert.match(benchPlan(CASES, ['a'], ['introduction'], 5, 10).line, /only the words of the title are sent/);
});

test('no run gives nothing', () => {
  assert.deepEqual(benchResult({ ran: false }), { ran: false, lines: [], rows: [], warnings: [], note: '' });
});

const RUN = {
  ran: true, ran_at: '2026-12-25T10:00:00Z',
  summary: { cases: 3, ran: 2, not_run: 1, model_calls: 4, sections: { written: 3, asked: 4 },
    citations: { total: 12, verified: 10 }, their_references: 95, their_references_citable: 16,
    cited_of_theirs: 3, cited_not_in_theirs: 2, their_entries_not_read: 8, searches_not_run: 0,
    own_passages_shown: 0, note: 'Each paper was written from its title and abstract.' },
  cases: [
    { paper_id: 'a', title: 'A', usable: true, project_id: 'pp-1', sections: { written: 2, included: 2 },
      citations: { total: 8, verified: 7 }, cited_of_theirs: 2, their_references_citable: 9, their_references: 62,
      sections_failed: [] },
    { paper_id: 'b', title: 'B', usable: true, project_id: 'pp-2', sections: { written: 1, included: 2 },
      citations: { total: 0, verified: 0 }, cited_of_theirs: 1, their_references_citable: 7, their_references: 33,
      sections_failed: [{ section: 'Related Work', reason: 'The model\'s answer could not be read.' }] },
    { paper_id: 'c', title: 'C', usable: false, reason: 'The model call failed (ConnectionError: down).' },
  ],
};

test('the totals carry every denominator', () => {
  const m = benchResult(RUN);
  assert.equal(m.lines[0], '2 of 3 papers were written again, with 4 model calls.');
  assert.equal(m.lines[1], 'Sections written: 3 of 4.');
  assert.equal(m.lines[2], 'Citations whose quote was found in the source: 10 of 12.');
  assert.match(m.lines[3], /also cite: 3 of 95\. The writer could cite 16 of them .*; it cited 3 of 16 of those\./);
  assert.match(m.lines[4], /2 papers cited by the drafts are not in the real papers' lists/);
});

test('a small run is called an indication, and unread entries are said', () => {
  const m = benchResult(RUN);
  assert.ok(FEW_PAPERS > 2);
  assert.ok(m.warnings.includes('With 2 papers this is an indication, not a result.'));
  assert.ok(m.warnings.some(w => /8 reference entries of the real papers could not be read/.test(w)));
});

test('a paper that was not run has no cells; a failed section is said', () => {
  const m = benchResult(RUN);
  assert.deepEqual(m.rows[0].cells, ['2 of 2', '7 of 8', '2 of 9 it could cite (62 in all)']);
  assert.equal(m.rows[1].cells[1], 'none cited');
  assert.match(m.rows[1].line, /1 section could not be written: The model's answer could not be read/);
  assert.equal(m.rows[2].ran, false);
  assert.deepEqual(m.rows[2].cells, []);
  assert.match(m.rows[2].line, /^Not run\. The model call failed/);
});

test('a paper\'s own text reaching the writer voids the run', () => {
  const bad = { ...RUN, summary: { ...RUN.summary, own_passages_shown: 1 } };
  assert.ok(benchResult(bad).warnings.some(w => /must be 0: do not use this run/.test(w)));
});

test('drafts that cited nothing have no share of verified citations', () => {
  const none = { ...RUN, summary: { ...RUN.summary, citations: { total: 0, verified: 0 } } };
  assert.match(benchResult(none).lines[2], /cited nothing, so there is no share/);
});

// A run goes on in the Lab while the page is closed, so the panel has to say
// how far it is, and an unfinished result must never read as a whole one.
test('a running benchmark says how many papers are done, of how many, and which is being written', async () => {
  const { benchProgress } = await import('../../research_companion/lab/static/js/paperBenchHelpers.js');
  const p = benchProgress({ status: 'running', done: 1, total: 3, current: 'Looped Transformers' });
  assert.equal(p.running, true);
  assert.equal(p.failed, false);
  assert.ok(p.line.startsWith('Writing: 1 of 3 papers done. Now: Looped Transformers.'), p.line);
  assert.ok(p.line.includes('The run goes on if you leave this page, for as long as the Lab is running.'), p.line);
  assert.ok(benchProgress({ status: 'running', done: 0, total: 1 }).line.startsWith('Writing: 0 of 1 paper done.'));
});

test('a benchmark that stopped gives its reason and is not shown as running or done', async () => {
  const { benchProgress } = await import('../../research_companion/lab/static/js/paperBenchHelpers.js');
  const p = benchProgress({ status: 'failed', done: 1, total: 3, detail: 'The research was switched.' });
  assert.deepEqual([p.running, p.failed], [false, true]);
  assert.equal(p.line, 'The run stopped after 1 of 3 papers. The research was switched.');
  assert.equal(benchProgress({ status: 'failed', done: 0, total: 2 }).line,
    'The run stopped after 0 of 2 papers. No reason was given.');
  for (const quiet of [{ status: 'done', done: 2, total: 2 }, { status: 'none' }, null, undefined]) {
    assert.deepEqual(benchProgress(quiet), { running: false, failed: false, line: '' });
  }
});

test('an unfinished result says how many papers it covers, and whether it is still going', () => {
  const partial = { ran: true, finished: false, papers_asked: 3,
    summary: { cases: 1, ran: 1, not_run: 0, model_calls: 2, sections: { written: 2, asked: 2 }, citations: { verified: 1, total: 2 } },
    cases: [] };
  const cut = benchResult(partial).warnings[0];
  assert.equal(cut, 'This run did not finish: it stopped after 1 of 3 papers. The rest were not written, so the counts below cover 1 of 3 papers.');
  const going = benchResult(partial, true).warnings[0];
  assert.equal(going, 'This run is still going: 1 of 3 papers so far. The counts below will change.');
  // A finished run, and a run saved before runs were marked, carry no such line.
  for (const whole of [{ ...partial, finished: true }, { ran: true, summary: partial.summary, cases: [] }]) {
    assert.ok(!benchResult(whole).warnings.some(w => w.includes('did not finish') || w.includes('still going')));
  }
});
