/**
 * exportHelpers.js — the words around the library export (BibTeX / RIS).
 *
 * Pure and DOM-free so it is node-testable. The server (GET
 * /api/library/export) writes the file and counts the entries; this only says
 * what happened. An empty library and a response that cannot be read are
 * different things, and neither downloads a file.
 */

export const EXPORT_FORMATS = Object.freeze([
  { value: 'bibtex', label: 'BibTeX (.bib)' },
  { value: 'ris', label: 'RIS (.ris)' },
]);

const _MIME = {
  bibtex: 'application/x-bibtex',
  ris: 'application/x-research-info-systems',
};

export function exportMime(format) {
  return Object.prototype.hasOwnProperty.call(_MIME, format) ? _MIME[format] : 'text/plain';
}

/**
 * What to tell the researcher after an export, and whether to save a file.
 * @param {{count:number, filename:string, draft_excluded?:boolean, content?:string}|null} data
 * @returns {{text:string, kind:'info'|'error', download:boolean}}
 */
export function exportToast(data) {
  const ok = data && typeof data === 'object' && Number.isInteger(data.count)
    && typeof data.filename === 'string'
    && (data.content === undefined || typeof data.content === 'string');
  if (!ok) return { text: 'The export could not be read.', kind: 'error', download: false };
  if (data.count === 0) {
    return {
      text: data.draft_excluded
        ? 'There are no papers to export. Your draft is the only paper here, and it is left out.'
        : 'There are no papers to export.',
      kind: 'info',
      download: false,
    };
  }
  const papers = data.count === 1 ? '1 paper' : `${data.count} papers`;
  return {
    text: `Exported ${papers} to ${data.filename}.`
      + (data.draft_excluded ? ' Your draft was left out.' : ''),
    kind: 'info',
    download: true,
  };
}
