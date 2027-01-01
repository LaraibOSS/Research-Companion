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

// -- papers chosen for a section, number places, fixes, the hand-off ----------------

test('a number from a table says its table, column and row; one from a file says the file', () => {
  assert.equal(H.numberPlace({ where: 'your tables', table: 'Accuracy by loops', column: 'accuracy', row: '8' }),
    'table “Accuracy by loops”, column “accuracy”, row “8”');
  assert.equal(H.numberPlace({ where: 'your tables', table: 'T', column: 'loops', row: '' }),
    'table “T”, column “loops”');
  assert.equal(H.numberPlace({ where: 'train.log' }), 'train.log');
  assert.equal(H.numberPlace({ where: '' }), '');
});

test('the wording note asks the reader to look and is silent otherwise', () => {
  const note = H.wordingNote({ wording: 'check', column: 'loops' });
  assert.match(note, /column “loops”/);
  assert.match(note, /Read the sentence again/);
  assert.doesNotMatch(note, /wrong|error|incorrect/i);
  assert.equal(H.wordingNote({ wording: 'ok', column: 'loops' }), '');
  assert.equal(H.wordingNote({ wording: '', column: 'F1' }), '');
  assert.equal(H.wordingNote(undefined), '');
});

test('a number whose sentence should be read again keeps the section from showing green', () => {
  const s = written({ numbers: 1, numbers_not_found: 0, numbers_wording_to_check: 1 });
  assert.equal(H.sectionStatus(s).tone, 'warn');
  assert.equal(H.sectionCountsLine(s), 'no citations · 1 number found · 1 number whose sentence to read again');
});

test('a chosen passage says so, and says when the search did not find it', () => {
  assert.equal(H.sourceNote({ pinned: true, matched: true }), 'chosen by you');
  assert.equal(H.sourceNote({ pinned: true, matched: false }), 'chosen by you; the search did not find it');
  assert.equal(H.sourceNote({ pinned: false, matched: true }), '');
  assert.equal(H.sourceNote({}), '');
});

test('the page says how passages were matched, and nothing when that was not recorded', () => {
  assert.match(H.retrievalLine([{ mode: 'hybrid' }]), /words and by their meaning/);
  assert.match(H.retrievalLine([{ mode: 'bm25' }]), /words only/);
  assert.equal(H.retrievalLine([{ n: 1 }]), '');
  assert.equal(H.retrievalLine(undefined), '');
});

test('a paper with no text cannot be ticked, and no more than eight can be', () => {
  const library = [
    { paper_id: 'a', title: 'Alpha', year: 2020, has_text: true },
    { paper_id: 'b', title: 'Beta', year: null, has_text: false },
  ];
  assert.deepEqual(H.pickerModel(library, ['a']), [
    { paper_id: 'a', label: 'Alpha (2020)', checked: true, disabled: false, note: '' },
    { paper_id: 'b', label: 'Beta', checked: false, disabled: true, note: 'details only: it has no text to quote' },
  ]);
  const eight = ['1', '2', '3', '4', '5', '6', '7', '8'];
  const full = H.pickerModel([{ paper_id: 'a', title: 'Alpha', has_text: true },
    { paper_id: '1', title: 'One', has_text: true }], eight);
  assert.deepEqual(full.map(r => [r.paper_id, r.checked, r.disabled]), [['a', false, true], ['1', true, false]]);
  assert.deepEqual(H.pickerModel(undefined, undefined), []);
});

test('ticking adds a paper once, unticking removes it, and the ninth is refused', () => {
  assert.deepEqual(H.togglePinned(['a'], 'b', true), ['a', 'b']);
  assert.deepEqual(H.togglePinned(['a', 'b'], 'a', true), ['b', 'a']);
  assert.deepEqual(H.togglePinned(['a', 'b'], 'a', false), ['b']);
  assert.deepEqual(H.togglePinned(undefined, 'a', true), ['a']);
  const eight = ['1', '2', '3', '4', '5', '6', '7', '8'];
  assert.deepEqual(H.togglePinned(eight, 'x', true), eight);
});

test('the fix plan states its cost and that a revision is kept only when it helps', () => {
  const plan = H.fixPlan({ to_fix: ['sec-2', 'sec-6'] });
  assert.deepEqual(plan.ids, ['sec-2', 'sec-6']);
  assert.equal(plan.line, '2 sections with a problem: 2 model calls, one per section. '
    + 'A revision is kept only when the check finds fewer problems in it.');
  assert.equal(H.fixPlan({ to_fix: ['sec-2'] }).line.startsWith('1 section with a problem: 1 model call,'), true);
  assert.deepEqual(H.fixPlan({}), { ids: [], n: 0, line: 'No written section has a problem the check found.' });
});

test('the last fix says whether it was kept, with both counts', () => {
  assert.equal(H.lastFixLine({ last_fix: { kept: true, before: 2, after: 0 } }),
    'The last fix was kept: 2 problems before, 0 after.');
  assert.equal(H.lastFixLine({ last_fix: { kept: false, before: 1, after: 1 } }),
    'The last fix was not kept: it had 1 problem and this text has 1. This is the earlier text.');
  assert.equal(H.lastFixLine({ text: 'x' }), '');
});

test('search results are plain text rows; one already in the library or just added has no Add', () => {
  const rows = H.foundModel([
    { title: '<b>Loops</b>', authors: ['A', 'B', 'C', 'D'], year: 2024, venue: 'ICLR', arxiv_id: '2401.00001' },
    { title: 'Known', authors: [], doi: '10.1/x', in_library: true },
    { title: 'Nothing to add by' },
    null,
  ], ['2401.00001']);
  assert.deepEqual(rows, [
    { title: '<b>Loops</b>', meta: 'A, B, C et al. · 2024 · ICLR', target: '2401.00001', inLibrary: false, added: true },
    { title: 'Known', meta: '', target: '10.1/x', inLibrary: true, added: false },
    { title: 'Nothing to add by', meta: '', target: '', inLibrary: false, added: false },
  ]);
  assert.deepEqual(H.foundModel(undefined), []);
});

test('the hand-off line says what was left out and what it replaced', () => {
  assert.equal(H.handoffLine({ paper_id: 'paperwriter:pp-1', sections_written: 3, words: 812,
    sections_missing: ['Conclusion'], replaced: { paper_id: 'arxiv:2', title: 'Old Draft' } }),
    'This paper is now your draft (3 sections, 812 words). 1 ticked section not written yet is left out. '
    + 'It replaced “Old Draft” as the draft; that paper is still in your library.');
  assert.equal(H.handoffLine({ paper_id: 'p', sections_written: 1, words: 1, sections_missing: [], replaced: null }),
    'This paper is now your draft (1 section, 1 word).');
  assert.equal(H.handoffLine(undefined), '');
});

test('the authors line is shown under the title, escaped', () => {
  const html = H.blocksHtml([{ type: 'title', text: 'T' }, { type: 'byline', text: 'A <b>' }], esc);
  assert.match(html, /<p class="paper-byline">A &lt;b&gt;<\/p>/);
});

test('the picker names the earlier copies of the draft it left out', () => {
  assert.equal(H.leftOutLine(['Old Title']),
    "Not listed: “Old Title”. It was your draft before, or has your draft's title, so the writer takes "
    + 'it for an earlier copy of your draft and does not cite it.');
  assert.match(H.leftOutLine(['A', 'B']), /^Not listed: “A”, “B”\. They were your draft before/);
  assert.equal(H.leftOutLine([]), '');
  assert.equal(H.leftOutLine(undefined), '');
});

// -- the literature step ------------------------------------------------------
// Shapes are what GET /api/paper-projects/{id}/literature returns.
const lit = (extra = {}) => ({
  searched: true, found: 2, max_used: 40,
  runs: [{ query: 'weight tying', ok: true, found: 2 }],
  candidates: [
    { key: 'a1', title: 'Universal Transformers', authors: ['M. Dehghani', 'S. Gouws', 'O. Vinyals', 'J. Uszkoreit'],
      year: 2019, venue: 'ICLR', arxiv_id: '1807.03819', has_abstract: true, in_library: null, use: true,
      found_by: ['weight tying', 'looping'] },
    { key: 'b2', title: 'Looped Transformers', authors: ['A. Lovelace'], year: 2024, venue: '',
      arxiv_id: '2301.00001', has_abstract: true, in_library: 'arxiv:2301.00001', use: false, found_by: ['weight tying'] },
    { key: 'c3', title: 'No Abstract Here', authors: [], year: null, venue: '', has_abstract: false,
      in_library: null, use: false, found_by: ['weight tying'] },
  ],
  ...extra,
});

test('searches are read one per line, without blanks or repeats', () => {
  assert.deepEqual(H.queriesFromText(' weight  tying \n\nWeight tying\nlooped models\n'), ['weight tying', 'looped models']);
  assert.deepEqual(H.queriesFromText(undefined), []);
});

test('a found paper in use says it is cited from its abstract and was not read', () => {
  const m = H.literatureModel(lit());
  assert.equal(m.inUse, 1);
  assert.equal(m.inUseLine, '1 found paper in use. It is cited from the abstract only: '
    + 'the paper itself was not read, and a quote is checked against the abstract.');
  assert.equal(m.rows[0].meta, 'M. Dehghani, S. Gouws, O. Vinyals et al. · 2019 · ICLR');
  assert.equal(m.rows[0].foundBy, 'found by 2 of your searches');
  assert.equal(m.runsLine, '1 of 1 search ran and returned 2 papers.');
});

test('a paper in the library, or with no abstract, cannot be ticked and says why', () => {
  const m = H.literatureModel(lit());
  assert.deepEqual([m.rows[1].canUse, m.rows[1].why], [false, 'In your library: it is cited from its full text.']);
  assert.deepEqual([m.rows[2].canUse, m.rows[2].why],
    [false, 'The catalogue has no abstract for it, so there is nothing to quote.']);
  // A stale tick on a paper that cannot be used is not shown as in use.
  const stale = lit(); stale.candidates[1].use = true;
  assert.equal(H.literatureModel(stale).inUse, 1);
});

test('a search that failed is named, and an empty list is not shown as searched-and-empty', () => {
  const m = H.literatureModel(lit({ found: 0, candidates: [], runs: [
    { query: 'a', ok: true, found: 0 }, { query: 'b', ok: false, found: 0, reason: 'HTTPStatusError: 429' }] }));
  assert.equal(m.runsLine, '1 of 2 searches ran and returned 0 papers.');
  assert.deepEqual(m.failed, ['“b” could not be searched: HTTPStatusError: 429']);
  assert.equal(H.literatureModel(undefined).searched, false);
  assert.deepEqual(H.literatureModel({ searched: false }).rows, []);
});

test('a passage that is an abstract says so, with or without being chosen', () => {
  assert.equal(H.sourceNote({ basis: 'abstract' }), 'abstract only; the paper was not read');
  assert.equal(H.sourceNote({ basis: 'abstract', pinned: true, matched: true }),
    'abstract only; the paper was not read; chosen by you');
  assert.equal(H.sourceNote({ basis: 'text' }), '');
});

test('the check says how many citations rest on an abstract, and which found papers go uncited', () => {
  const rows = H.checkRows({
    citations: { total: 3, verified: 3, problems: [], abstract_only: 1, abstract_only_papers: ['Universal Transformers'] },
    found_papers: { checked: true, in_use: 2, cited: 1, not_cited: ['Deep Equilibrium Models'], searches: 3, searches_failed: 1 },
  });
  const cit = rows.find(r => r.label === 'Citations');
  assert.equal(cit.note, '1 citation rests on an abstract only (Universal Transformers). '
    + 'Those papers were not read: read each before you rely on it.');
  const fp = rows.find(r => r.label === 'Found papers');
  assert.equal(fp.tone, 'warn');
  assert.equal(fp.text, '1 of 2 found papers in use is cited. 1 of 3 searches could not be run, so the list may be short.');
  assert.deepEqual(fp.items, ['Deep Equilibrium Models: in use, not cited']);
});

test('with no found paper in use the check has no row for them', () => {
  assert.equal(H.checkRows({ found_papers: { checked: false, reason: 'x' } }).some(r => r.label === 'Found papers'), false);
  assert.equal(H.checkRows({ found_papers: { checked: true, in_use: 0, cited: 0, not_cited: [], searches: 1, searches_failed: 0 } })
    .some(r => r.label === 'Found papers'), false);
});

test('a reference cited from an abstract is marked in the preview', () => {
  const html = H.blocksHtml([{ type: 'references', items: [
    { n: 1, text: 'A. One. 2020.', basis: 'abstract' }, { n: 2, text: 'B. Two. 2021.', basis: 'text' }] }], esc);
  assert.equal(html.split('Cited from its abstract only; not read.').length - 1, 1);
});

test('a unit put on a row that the table calls something else is said, beside the column note', () => {
  assert.equal(H.wordingNote({ wording: 'ok', row: '8', row_column: 'loops', row_said: 'layers' }),
    'The table calls this row “loops” = 8; the sentence says “8 layers”. '
    + 'Read the sentence again: it may name the wrong setting.');
  const both = H.wordingNote({ wording: 'check', column: 'accuracy', row: '8', row_column: 'loops', row_said: 'layers' });
  assert.ok(both.startsWith('This value is in the column “accuracy”') && both.includes('“8 layers”'));
  assert.equal(H.wordingNote({ wording: 'ok' }), '');
});

test('answering the reviewer states its cost and what is left out, and never claims the concern is answered', () => {
  const plan = H.addressPlan({ to_address: { sections: [{ section_id: 's1', concerns: 2 }, { section_id: 's2', concerns: 1 }],
    concerns: 3, left_out_not_quoted: 1, left_out_changed: 2 } });
  assert.deepEqual(plan.ids, ['s1', 's2']);
  assert.equal(plan.line, '3 concerns in 2 sections: 2 model calls, one per section. '
    + 'A revision is kept only when the check finds no more problems in it. '
    + 'Left out: 1 concern with no quote found in a written section; 2 concerns about a section changed since the review.');
  assert.equal(H.addressPlan({}).line, 'No concern is quoted from a section as it stands now.');
  assert.equal(H.addressPlan(undefined).n, 0);
  const kept = H.lastFixLine({ last_fix: { kept: true, before: 0, after: 0, why: 'reviewer:1' } });
  assert.equal(kept, 'Revised to answer the reviewer. The check finds 0 problems in it, 0 before. '
    + 'Whether it answers the concern is for you to read; the earlier text can be put back.');
  assert.ok(H.lastFixLine({ last_fix: { kept: false, before: 0, after: 1, why: 'reviewer:1' } })
    .startsWith('A revision to answer the reviewer was not kept: it had 1 problem and this text has 0.'));
});

test('suggested charts say they come from a rule, not from a model', () => {
  const s = H.chartSuggestions({ chart_suggestions: [
    { chart_kind: 'line', x: 'loops', ys: ['accuracy'], why: 'loops rises down the rows, so a line shows the trend.' },
    { chart_kind: 'bar', x: 'model', ys: ['train', 'test'], why: '' }] });
  assert.equal(s.n, 2);
  assert.deepEqual(s.items, ['Lines: accuracy by loops. loops rises down the rows, so a line shows the trend.',
    'Bars: train, test by model.']);
  assert.equal(s.line, '2 charts can be drawn from your tables as they are. Worked out by rule from the columns; no model looks at your results.');
  assert.deepEqual(H.chartSuggestions(undefined), { n: 0, items: [], line: '' });
});

// -- the next step -------------------------------------------------------------
const built = (extra = {}) => ({
  idea: 'An idea.', results_folder: '', tables: [], figures: [], chart_suggestions: [], to_fix: [],
  outline: [{ id: 's1', include: true }, { id: 's2', include: true }, { id: 's3', include: false }],
  sections: {}, ...extra,
});

test('the next step is the first thing not done, in the order a paper is built', () => {
  assert.equal(H.nextStep({}).tab, 'idea');
  assert.equal(H.nextStep(built({ results_folder: 'C:/runs' })).tab, 'evidence');
  assert.equal(H.nextStep(built({ results_folder: 'C:/runs', tables_files_read: 0 })).tab, 'write');
  const charts = H.nextStep(built({ tables: [{}], chart_suggestions: [{}, {}] }));
  assert.deepEqual(charts, { tab: 'evidence', text: '2 charts can be drawn from your tables in one click.' });
  assert.equal(H.nextStep(built({ tables: [{}], figures: [{}], chart_suggestions: [{}] })).tab, 'write');
  assert.equal(H.nextStep(built({ outline: [] })).tab, 'outline');
});

test('an unticked section is not counted as left to write', () => {
  const one = H.nextStep(built({ sections: { s1: { text: 'x' } } }));
  assert.deepEqual(one, { tab: 'write', text: '1 of 2 sections written. Write the rest.' });
  const all = built({ sections: { s1: { text: 'x' }, s2: { text: 'y' } } });
  assert.equal(H.nextStep(all).tab, 'check');
});

test('a flagged section comes before the check, and a reviewed paper points at the Paper step', () => {
  const all = { sections: { s1: { text: 'x' }, s2: { text: 'y' } } };
  assert.equal(H.nextStep(built({ ...all, to_fix: ['s1'] })).text,
    '1 section has a problem the check found. Read it, or use Fix flagged sections.');
  assert.equal(H.nextStep(built({ ...all, review: { concerns: [] } })).tab, 'paper');
});

// -- building the PDF ------------------------------------------------------------
test('the PDF card never offers a build that cannot run', () => {
  assert.equal(H.pdfBuildModel(null, '').canBuild, false);
  const none = H.pdfBuildModel({ found: false, reason: 'No LaTeX tool was found.' }, 'neurips_2026');
  assert.deepEqual(none, { canBuild: false, text: 'No LaTeX tool was found.', styleHint: '' });
});

test('the PDF card names the tool, what it will do, and the style it needs', () => {
  const plain = H.pdfBuildModel({ found: true, name: 'latexmk', note: '' }, '');
  assert.equal(plain.canBuild, true);
  assert.equal(plain.text, 'Builds the PDF with latexmk, which is installed on this computer. No model is called.');
  assert.match(plain.styleHint, /^Only needed if the paper uses a venue style/);
  const tect = H.pdfBuildModel({ found: true, name: 'tectonic', note: 'Tectonic downloads the LaTeX packages it needs the first time it runs.' }, 'acl');
  assert.match(tect.text, /No model is called\. Tectonic downloads/);
  assert.equal(tect.styleHint, 'This paper asks for the style acl. Give the folder that holds acl.sty; without it no PDF is built.');
});

test('a figure LaTeX cannot draw is said, and none is not', () => {
  assert.equal(H.figuresNotDrawnLine({ figures_not_in_latex: [] }), '');
  assert.equal(H.figuresNotDrawnLine(undefined), '');
  assert.equal(H.figuresNotDrawnLine({ figures_not_in_latex: [{ id: 'fig-2', reason: 'x' }] }),
    '1 figure could not be written for LaTeX (fig-2): the LaTeX paper and its PDF show a box in its place. The print page shows every figure.');
  assert.match(H.figuresNotDrawnLine({ figures_not_in_latex: [{ id: 'fig-2' }, { id: 'fig-3' }] }), /2 figures .*fig-2, fig-3.* in their place/);
});

// -- the paper in counts ---------------------------------------------------------
const SCORE = {
  sections: { written: 3, included: 9 }, words: 1200,
  citations: { total: 8, verified: 6, verified_share: 0.75, abstract_only: 2 },
  references: { total: 5, from_library: 3, from_catalogue_abstracts: 2 },
  numbers: { total: 0, found: 0, not_found: 0, found_share: null, wording_to_check: 0 },
  note: 'These are counts, not a judgement of quality.', against: null,
};

test('the counts are said with their totals, and none of none has no percentage', () => {
  assert.equal(H.scoreModel(null), null);
  const m = H.scoreModel(SCORE);
  assert.deepEqual(m.lines, [
    '3 of 9 sections written, 1200 words.',
    '6 of 8 citations verified (75%); 2 rest on an abstract only.',
    '5 papers cited: 3 from your library, 2 from catalogue abstracts.',
    '0 of 0 numbers found in your results; 0 to read for their wording.',
  ]);
  assert.equal(m.beside, null);
  assert.equal(m.note, 'These are counts, not a judgement of quality.');
});

test('a comparison that could not be made says why, never zero in common', () => {
  const m = H.scoreModel({ ...SCORE, against: { checked: false, reason: 'No reference list could be read from “X”.' } });
  assert.deepEqual(m.beside, { ok: false, lines: ['Not compared: No reference list could be read from “X”.'], notCited: [] });
});

test('beside a real paper: what is shared, what the library holds, and an unfair test is said', () => {
  const against = { checked: true, title: 'Real', their_references: 40, cited_here: 10, cited_share: 0.25,
    their_references_in_library: 12, cited_here_not_in_theirs: 1, their_words: 6000, words_here: 1200,
    their_entries_not_read: 1, cites_the_paper_itself: true, not_cited: ['A', 'B'] };
  const b = H.scoreModel({ ...SCORE, against }).beside;
  assert.equal(b.ok, true);
  assert.deepEqual(b.lines, [
    '10 of the 40 references in “Real” are cited here (25%).',
    '12 of its references are in your library; the writer reads only those in full.',
    '1 paper cited here is not in its list.',
    'It has 6000 words; this draft has 1200.',
    '1 entry of its reference list could not be read and is not counted.',
    'This draft cites that paper itself, so this is not a fair test of the writer.',
  ]);
  assert.deepEqual(b.notCited, ['A', 'B']);
});

test('readDraftModel: nothing to offer before the paper is handed over', () => {
  assert.deepEqual(H.readDraftModel({ handoff_read: null }, null), { show: false, line: '', button: '' });
  assert.deepEqual(H.readDraftModel(null, null), { show: false, line: '', button: '' });
});

test('readDraftModel: an unread paper says what that limits and states the cost on the button', () => {
  const m = H.readDraftModel({ handoff_read: false }, null);
  assert.equal(m.button, 'Read it with a model (1 model call)');
  assert.match(m.line, /No model has read this paper yet/);
  assert.match(m.line, /use its title only/);
});

test('readDraftModel: a read paper offers no button and says what the call found', () => {
  const m = H.readDraftModel({ handoff_read: true }, { model_calls: 1, concepts: 2, claims: 1 });
  assert.equal(m.button, '');
  assert.match(m.line, /It found 2 main ideas and 1 claim\./);
  assert.doesNotMatch(H.readDraftModel({ handoff_read: true }, { model_calls: 0 }).line, /It found/);
});

test('handoffLine says when the earlier reading was removed', () => {
  assert.match(H.handoffLine({ paper_id: 'p', sections_written: 1, words: 9, reading_dropped: true }),
    /reading of the earlier text was removed/);
  assert.doesNotMatch(H.handoffLine({ paper_id: 'p', sections_written: 1, words: 9 }), /reading/);
});

// -- what the library's own papers cite ----------------------------------------
// Shapes are what literature.cited_by_library() and literature.search(cited=...) return.
test('the tick box says how many titles would be sent and where they come from', () => {
  const m = H.libraryCitesModel(lit({ library_cites: {
    titles: [{ title: 'Attention is all you need', papers: 10 }, { title: 'Deep equilibrium models', papers: 3 }],
    in_common: 75, papers_read: 14, papers_without_a_list: 1 } }));
  assert.equal(m.n, 2);
  assert.equal(m.label, 'Also look up the 2 papers your library’s papers cite most');
  assert.equal(m.hint, '75 papers that are not in your library are cited by two or more of the 14 library papers '
    + 'whose reference lists could be read (1 could not). Free. Sends only their titles to the public catalogues.');
  assert.deepEqual(m.rows, ['Attention is all you need (cited by 10 of your papers)',
    'Deep equilibrium models (cited by 3 of your papers)']);
});

test('with nothing cited in common the tick box is not offered and the reason is given', () => {
  const few = H.libraryCitesModel(lit({ library_cites: { titles: [], in_common: 0, papers_read: 1, papers_without_a_list: 0 } }));
  assert.equal(few.n, 0);
  assert.equal(few.hint, 'Papers your library cites in common can be looked up too, once two or more library papers have a reference list that can be read.');
  const none = H.libraryCitesModel(lit({ library_cites: { titles: [], in_common: 0, papers_read: 5, papers_without_a_list: 0 } }));
  assert.equal(none.hint, 'Your library’s papers cite nothing in common that is not already in your library.');
  assert.equal(H.libraryCitesModel(undefined).n, 0);
});

test('a found paper that the library cites says so, and lookups that failed are not called not found', () => {
  const m = H.literatureModel(lit({
    lookups: { asked: 4, found: 2, failed: 1, not_found: ['DeepSeek-R1'] },
    candidates: [{ key: 'z9', title: 'Deep Equilibrium Models', authors: ['S. Bai'], year: 2019, venue: 'NeurIPS',
      has_abstract: true, in_library: null, use: false, found_by: [], cited_by_library: 3 }] }));
  assert.equal(m.rows[0].foundBy, 'cited by 3 of your library’s papers');
  assert.equal(m.lookupsLine, '2 of the 4 papers your library cites were found by their title. '
    + '1 was not found under that title. 1 could not be looked up, which is not the same as not existing: '
    + 'public catalogues limit how often they can be asked. Search again later, or add a free OpenAlex key in Settings.');
  assert.equal(H.literatureModel(lit()).lookupsLine, '');
});
