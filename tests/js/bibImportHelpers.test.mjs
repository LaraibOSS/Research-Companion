// Wording and checks for importing a .bib file in the Lab. The counts must
// always come with their total, and "details only" must be said each time:
// an imported entry has no paper text.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const {
  MAX_BIB_CHARS, validateBibFile, bibReportSummary, canImportBib, bibSkippedRows,
} = await import('../../research_companion/lab/static/js/bibImportHelpers.js');

test('validateBibFile: accepts .bib and .bibtex in any case', () => {
  assert.deepEqual(validateBibFile({ name: 'refs.bib', size: 10 }), { ok: true, error: '' });
  assert.equal(validateBibFile({ name: 'REFS.BibTeX', size: 10 }).ok, true);
});

test('validateBibFile: refuses other files, empty files and oversized files', () => {
  assert.match(validateBibFile({ name: 'paper.pdf', size: 10 }).error, /not a \.bib file/);
  assert.match(validateBibFile({ name: 'refs.bib', size: 0 }).error, /empty/);
  assert.match(validateBibFile({ name: 'refs.bib', size: MAX_BIB_CHARS + 1 }).error, /too large/);
  assert.equal(validateBibFile(null).ok, false);
  assert.equal(validateBibFile('refs.bib').ok, false);
});

test('bibReportSummary: a preview says nothing was added', () => {
  const s = bibReportSummary({ dry_run: true, total: 12, would_add: 9,
    already_in_library: 2, skipped: 1 });
  assert.equal(s, 'Preview of 12 entries: 9 would be added as details only, '
    + '2 already in your library, 1 cannot be added. Nothing has been added yet.');
});

test('bibReportSummary: a finished import states every count and the total', () => {
  const s = bibReportSummary({ dry_run: false, total: 3, added: 1,
    already_in_library: 1, skipped: 1 });
  assert.equal(s, 'Of 3 entries: 1 added as details only, 1 already in your library, '
    + '1 could not be added.');
  assert.match(bibReportSummary({ dry_run: false, total: 1, added: 1 }), /^Of 1 entry:/);
});

test('bibReportSummary: no entries is said plainly, not shown as zeros', () => {
  for (const r of [null, {}, { total: 0 }, { total: 'x' }]) {
    assert.equal(bibReportSummary(r), 'No BibTeX entries were found in that file.');
  }
});

test('canImportBib: only after a preview that would add something', () => {
  assert.equal(canImportBib({ dry_run: true, would_add: 2 }), true);
  assert.equal(canImportBib({ dry_run: true, would_add: 0 }), false);
  assert.equal(canImportBib({ dry_run: false, added: 2 }), false);
  assert.equal(canImportBib(null), false);
});

test('bibSkippedRows: lists only what was not added, with the reason', () => {
  const rows = bibSkippedRows({ rows: [
    { key: 'a', outcome: 'added' },
    { key: '', title: '', outcome: 'skipped', reason: 'This entry has no citation key.' },
    { key: 'dup', outcome: 'skipped', reason: 'The same citation key appears earlier in this file.' },
    { key: 'b', outcome: 'already_in_library' },
    null,
  ] });
  assert.deepEqual(rows, [
    { label: '(no citation key)', text: 'This entry has no citation key.' },
    { label: 'dup', text: 'The same citation key appears earlier in this file.' },
  ]);
  assert.deepEqual(bibSkippedRows(null), []);
});
