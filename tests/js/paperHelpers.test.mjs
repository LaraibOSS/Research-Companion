import { test } from 'node:test';
import assert from 'node:assert/strict';

const H = await import('../../research_companion/lab/static/js/paperHelpers.js');
const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

// Shapes below are what GET /api/paper-projects/{id} and /paper return.
const written = (counts, extra = {}) => ({ text: 'x', status: 'written', check: { counts, todos: 0, ...extra } });

test('a section with no text is "Not written", never anything else', () => {
  assert.deepEqual(H.sectionStatus(undefined), { label: 'Not written', tone: 'muted' });
  assert.deepEqual(H.sectionStatus({ text: '', status: 'written' }), { label: 'Not written', tone: 'muted' });
  assert.equal(H.sectionCountsLine({ text: '' }), '');
});

test('a section is green only when nothing in it is left unverified', () => {
  assert.deepEqual(H.sectionStatus(written({ citations: 2, citations_verified: 2, numbers: 1, numbers_not_found: 0 })),
    { label: 'Written by the model', tone: 'ok' });
  assert.equal(H.sectionStatus(written({ citations: 2, citations_verified: 1 })).tone, 'warn');
  assert.equal(H.sectionStatus(written({ numbers: 1, numbers_not_found: 1 })).tone, 'warn');
  assert.equal(H.sectionStatus(written({}, { todos: 1 })).tone, 'warn');
  assert.equal(H.sectionStatus({ text: 'x', status: 'edited', check: { counts: {} } }).label, 'Edited by you');
});

test('the counts line states its denominators', () => {
  assert.equal(
    H.sectionCountsLine(written({ citations: 4, citations_verified: 3, numbers: 2, numbers_not_found: 1 },
      { todos: 1, markers_removed: [7] })),
    '3 of 4 citations verified by a quote · 1 of 2 numbers not found in your results · 1 TODO for you'
    + ' · 1 citation to a source that was not given, removed');
  assert.equal(H.sectionCountsLine(written({ citations: 1, citations_verified: 1, numbers: 1, numbers_not_found: 0 })),
    '1 of 1 citation verified by a quote · 1 number found');
  assert.equal(H.sectionCountsLine(written({})), 'no citations');
});

test('an unknown status is "Not checked", not a pass', () => {
  assert.equal(H.citationStatus('verified').tone, 'ok');
  assert.equal(H.citationStatus('quote_not_found').tone, 'warn');
  assert.deepEqual(H.citationStatus('quote_in_other_source'),
    { label: 'Quote is in a different passage', tone: 'warn' });
  assert.deepEqual(H.citationStatus('something new'), { label: 'Not checked', tone: 'muted' });
  assert.deepEqual(H.numberStatus(undefined), { label: 'Not checked', tone: 'muted' });
  assert.equal(H.numberStatus('not_found').tone, 'warn');
});

test('"Write all" writes only ticked sections with no text and states the calls', () => {
  const project = {
    outline: [{ id: 'sec-1', include: true }, { id: 'sec-2', include: true },
              { id: 'sec-3', include: false }, { id: 'sec-4' }],
    sections: { 'sec-1': { text: 'done' }, 'sec-2': { text: '' } },
  };
  const plan = H.writeAllPlan(project);
  assert.deepEqual(plan.ids, ['sec-2', 'sec-4']);
  assert.equal(plan.line, '2 sections to write: 2 model calls, one per section.');
  assert.equal(H.writeAllPlan({ outline: [{ id: 'a' }], sections: { a: { text: 'x' } } }).n, 0);
  assert.match(H.writeAllPlan(null).line, /Every ticked section has text/);
});

test('a table says how big it is and what was left out', () => {
  assert.equal(H.tableSize({ columns: ['a', 'b'], rows: [[1, 2]], n_rows_total: 1 }), '1 row, 2 columns');
  assert.equal(H.tableSize({ columns: ['a', 'b'], rows: [[1, 2], [3, 4]], n_rows_total: 75, rows_dropped: 73, columns_dropped: 1 }),
    '75 rows, 3 columns; the first 2 rows are used; 1 column left out');
});

test('points are read one per line', () => {
  assert.deepEqual(H.pointsFromText('- first\n\n* second \nthird'), ['first', 'second', 'third']);
  assert.deepEqual(H.pointsFromText(null), []);
});

test('the paper line is a warning while anything is unverified or missing', () => {
  const line = H.paperStatsLine({ sections_included: 3, sections_written: 2, sections_missing: ['Conclusion'],
    citations: 5, citations_verified: 4, numbers: 2, numbers_not_found: 0, todos: 0 });
  assert.equal(line.text, '2 of 3 sections written · 4 of 5 citations verified by a quote · 2 numbers found in your results');
  assert.equal(line.tone, 'warn');
  assert.equal(H.paperStatsLine({ sections_included: 1, sections_written: 1, sections_missing: [],
    citations: 1, citations_verified: 1 }).tone, 'ok');
});

test('the preview escapes every string and shows a figure as an image', () => {
  const html = H.blocksHtml([
    { type: 'title', text: '<b>T</b>' },
    { type: 'heading', text: 'A & B' },
    { type: 'paragraph', text: '<script>x</script> [1]' },
    { type: 'missing', text: 'Conclusion has not been written yet.' },
    { type: 'table', number: 1, caption: '<i>c</i>', columns: ['<a>'], rows: [['<td>']], note: 'n', source: 'r.csv' },
    { type: 'figure', number: 2, caption: 'cap"', svg: '<svg onload="x"></svg>' },
    { type: 'references', items: [{ n: 1, text: '<u>Ref</u>' }] },
    null, 'x', { type: 'unknown' },
  ], esc);
  assert.ok(!html.includes('<script>') && !html.includes('<b>T</b>') && !html.includes('<i>c</i>'));
  assert.ok(!html.includes('<svg') && html.includes('src="data:image/svg+xml;charset=utf-8,%3Csvg'));
  assert.ok(html.includes('<b>Table 1.</b>') && html.includes('<b>Figure 2.</b>'));
  assert.ok(html.includes('&lt;td&gt;') && html.includes('From r.csv'));
  assert.ok(html.includes('[1] &lt;u&gt;Ref&lt;/u&gt;'));
  assert.equal(H.blocksHtml(null, esc), '');
});

test('the check shows a part that did not run as not checked', () => {
  const rows = H.checkRows({
    sections: { included: 3, written: 2, missing: ['Conclusion'] },
    citations: { total: 2, verified: 1, problems: [{ section: 'Intro', title: 'P', status: 'no_quote' }] },
    numbers: { total: 0, not_found: [], note: 'n' },
    library: { checked: false, reason: 'The library graph could not be read (OSError).' },
    overlap: { checked: false, reason: 'No section has been written yet.' },
    venue: { checked: false, reason: 'No target venue is set.' },
  });
  const by = Object.fromEntries(rows.map(r => [r.label, r]));
  assert.equal(by.Sections.tone, 'warn');
  assert.deepEqual(by.Sections.items, ['Conclusion: not written']);
  assert.equal(by.Citations.text, '1 of 2 citations are verified by a quote found in the cited passage.');
  assert.deepEqual(by.Citations.items, ['Intro: P — no quote was given']);
  assert.equal(by.Numbers.tone, 'muted');
  for (const label of ['Your library', 'Copied wording', 'Venue rules']) {
    assert.equal(by[label].tone, 'muted', label);
    assert.match(by[label].text, /^Not checked\./, label);
  }
});

test('the check states what it compared and lists what it found', () => {
  const rows = H.checkRows({
    sections: { included: 1, written: 1, missing: [] },
    citations: { total: 0, verified: 0, problems: [] },
    numbers: { total: 3, not_found: [{ section: 'Results', text: '99.99', context: 'we saw 99.99' }] },
    todos: 2, refers_to_excluded: ['tab-9'],
    library: { checked: true, papers: 15, cited: 4, missing: [{ title: 'ACT', cited_by: 3 }] },
    overlap: { checked: true, papers_compared: 15, findings: [] },
    venue: { checked: true, venue: 'ACL', disclaimer: 'd',
             checks: [{ status: 'finding', message: 'no limitations section detected', detail: 'ACL requires one' },
                      { status: 'ok', message: 'fine' }] },
  });
  const by = Object.fromEntries(rows.map(r => [r.label, r]));
  assert.equal(by.Citations.tone, 'muted');
  assert.equal(by.Numbers.text, '2 of 3 numbers were found in your results or a cited passage.');
  assert.equal(by.TODO.text, '2 [TODO] left for you to fill in.');
  assert.deepEqual(by['Tables and figures'].items, ['tab-9']);
  assert.match(by['Your library'].text, /^4 of 15 papers in your library are cited\./);
  assert.deepEqual(by['Your library'].items, ['ACT (cited by 3 of your papers)']);
  assert.equal(by['Copied wording'].tone, 'ok');
  assert.match(by['Copied wording'].text, /of 15 papers compared\. The web is not searched\.$/);
  assert.equal(by['Rules of ACL'].text, '1 rule not met.');
  assert.deepEqual(by['Rules of ACL'].items, ['no limitations section detected (ACL requires one)']);
});

test('a reviewer concern shows whether its quote is in the paper', () => {
  const project = {
    sections: { 'sec-2': { text: 'x', updated_at: '2026-12-11T02:00:00Z' },
                'sec-3': { text: 'y', updated_at: '2026-12-11T00:00:00Z' } },
    review: {
      at: '2026-12-11T01:00:00Z', sections_read: 2, sections_shortened: 1,
      counts: { concerns: 3, quote_found: 1, dropped: 2 },
      concerns: [
        { section_id: 'sec-2', section: 'Introduction', severity: 'major', concern: 'Too strong.',
          suggestion: 'Name the tasks.', quote: 'never fail', quote_found: true },
        { section_id: 'sec-3', section: 'Method', severity: 'minor', concern: 'Vague.', suggestion: '',
          quote: 'not there', quote_found: false },
        { section_id: '', section: '', severity: 'minor', concern: 'Lost.', suggestion: '', quote: '', quote_found: false },
      ],
    },
  };
  const m = H.reviewModel(project);
  assert.equal(m.summary, "3 concerns from one model's reading of 2 sections. 1 of 3 quote words that are in your paper."
    + ' 1 section shortened to fit, so the end of each was not read. 2 more concerns left out.');
  assert.deepEqual(m.concerns.map(c => [c.tone, c.severityLabel, c.quoteLabel, c.changedSince, c.canRevise]), [
    ['warn', 'Major', 'Quoted from your paper', true, true],
    ['muted', 'Minor', 'These words are not in that section', false, true],
    ['muted', 'Minor', 'No quote was given', false, false],
  ]);
  assert.equal(H.concernAsRequest(m.concerns[0]), 'Too strong. Name the tasks.');
  assert.equal(H.concernAsRequest(m.concerns[1]), 'Vague.');
  assert.equal(H.reviewModel({}), null);
});

test('no concern from the reviewer is not called a pass', () => {
  const m = H.reviewModel({ review: { at: 'x', sections_read: 9, counts: { concerns: 0 }, concerns: [] } });
  assert.equal(m.summary, "The reviewer raised no concern after reading 9 sections. That is one model's reading, not a pass.");
});

test('there are six steps, in order', () => {
  assert.deepEqual(H.TABS.map(t => t.key), ['idea', 'evidence', 'outline', 'write', 'check', 'paper']);
  assert.equal(H.kindLabel('related_work'), 'Related work');
  assert.equal(H.kindLabel('nope'), 'Other');
});
