// Exporting the library as BibTeX or RIS was only possible from the command
// line. These are the words the Library page uses around that export.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const { EXPORT_FORMATS, exportMime, exportToast } =
  await import('../../research_companion/lab/static/js/exportHelpers.js');

test('the two formats on offer', () => {
  assert.deepEqual(EXPORT_FORMATS.map((f) => f.value), ['bibtex', 'ris']);
  assert.deepEqual(EXPORT_FORMATS.map((f) => f.label), ['BibTeX (.bib)', 'RIS (.ris)']);
});

test('each format has a mime type; an unknown one is plain text', () => {
  assert.equal(exportMime('bibtex'), 'application/x-bibtex');
  assert.equal(exportMime('ris'), 'application/x-research-info-systems');
  assert.equal(exportMime('other'), 'text/plain');
});

test('the message states how many papers were written', () => {
  assert.deepEqual(exportToast({ count: 12, filename: 'library.bib', draft_excluded: false }),
    { text: 'Exported 12 papers to library.bib.', kind: 'info', download: true });
  assert.equal(exportToast({ count: 1, filename: 'library.ris', draft_excluded: false }).text,
    'Exported 1 paper to library.ris.');
});

test('the message says when the draft was left out', () => {
  assert.equal(exportToast({ count: 3, filename: 'library.bib', draft_excluded: true }).text,
    'Exported 3 papers to library.bib. Your draft was left out.');
});

test('an empty library downloads nothing and says why', () => {
  assert.deepEqual(exportToast({ count: 0, filename: 'library.bib', draft_excluded: false }),
    { text: 'There are no papers to export.', kind: 'info', download: false });
  assert.deepEqual(exportToast({ count: 0, filename: 'library.bib', draft_excluded: true }),
    { text: 'There are no papers to export. Your draft is the only paper here, and it is left out.',
      kind: 'info', download: false });
});

test('a response that cannot be read is an error, not an empty export', () => {
  assert.deepEqual(exportToast(null),
    { text: 'The export could not be read.', kind: 'error', download: false });
  assert.equal(exportToast({ count: 2, filename: 'library.bib' , content: 5 }).kind, 'error');
});
