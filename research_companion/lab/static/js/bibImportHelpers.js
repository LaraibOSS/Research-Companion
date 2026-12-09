/**
 * bibImportHelpers.js — wording and checks for importing a .bib file.
 *
 * Pure: no DOM, no network. The view escapes every string before it reaches
 * innerHTML.
 *
 * An imported entry is details only: title, authors and year, no paper text.
 * The wording says so each time, because such a paper cannot be searched or
 * analysed and a reader would otherwise expect it to be.
 */

/** Must match MAX_BIB_CHARS in research_companion/interop/bibimport.py. */
export const MAX_BIB_CHARS = 2_000_000;

const _n = (v) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Math.trunc(Number(v)) : 0);
const _entries = (n) => `${n} ${n === 1 ? 'entry' : 'entries'}`;

/**
 * Check a chosen file before it is read.
 * @param {{name?:string, size?:number}|null} file
 * @returns {{ok:boolean, error:string}}
 */
export function validateBibFile(file) {
  if (!file || typeof file !== 'object') {
    return { ok: false, error: 'Choose a .bib file.' };
  }
  const name = String(file.name || '');
  if (!/\.(bib|bibtex)$/i.test(name)) {
    return { ok: false, error: 'That is not a .bib file. Export BibTeX from your reference manager and choose that file.' };
  }
  if (_n(file.size) > MAX_BIB_CHARS) {
    return { ok: false, error: 'That file is too large to import here. Split it, or use research-companion import-bib on the command line.' };
  }
  if (_n(file.size) === 0) {
    return { ok: false, error: 'That file is empty.' };
  }
  return { ok: true, error: '' };
}

/**
 * One sentence for a preview or a finished import. States the total, so a
 * count is never read without what it is out of.
 * @param {object|null} report — POST /api/library/import-bib response
 * @returns {string}
 */
export function bibReportSummary(report) {
  const r = (report && typeof report === 'object') ? report : {};
  const total = _n(r.total);
  if (total === 0) return 'No BibTeX entries were found in that file.';
  const already = _n(r.already_in_library);
  const skipped = _n(r.skipped);
  if (r.dry_run) {
    return `Preview of ${_entries(total)}: ${_n(r.would_add)} would be added as details only, `
      + `${already} already in your library, ${skipped} cannot be added. `
      + 'Nothing has been added yet.';
  }
  return `Of ${_entries(total)}: ${_n(r.added)} added as details only, `
    + `${already} already in your library, ${skipped} could not be added.`;
}

/** True when an import would add at least one entry. */
export function canImportBib(report) {
  return !!(report && report.dry_run && _n(report.would_add) > 0);
}

/**
 * The entries that were not added, with the reason, for a list under the
 * summary. Entries that went in are not listed: the count covers them.
 * @returns {Array<{label:string, text:string}>} plain strings
 */
export function bibSkippedRows(report) {
  const rows = (report && Array.isArray(report.rows)) ? report.rows : [];
  return rows
    .filter((row) => row && row.outcome === 'skipped')
    .map((row) => ({
      label: String(row.key || row.title || '(no citation key)'),
      text: String(row.reason || 'Could not be added.'),
    }));
}
