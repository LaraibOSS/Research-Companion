/**
 * citeTexHelpers.js — what the LaTeX citation check found, as sentences.
 *
 * Pure: takes the answer of POST /api/cite-tex and returns text. Nothing here
 * touches the page, so it is tested in Node.
 */

const n = (v) => (Number.isFinite(Number(v)) ? Number(v) : 0);
const list = (v) => (Array.isArray(v) ? v.map(String) : []);
const keys = (k) => `${k} ${k === 1 ? 'key' : 'keys'}`;

/**
 * @returns {{tone: 'ok'|'fail'|'neutral', headline: string, lines: string[],
 *            missing: string[], unused: string[], duplicates: string[]}}
 * `tone` is 'ok' only when the keys were looked up and every one resolved.
 */
export function citeTexModel(result) {
  const r = result && typeof result === 'object' ? result : null;
  const empty = { tone: 'neutral', headline: '', lines: [], missing: [], unused: [], duplicates: [] };
  if (!r) return empty;
  const cited = n(r.cited);
  const missing = list(r.missing);
  const unused = list(r.unused);
  const duplicates = list(r.duplicates);
  if (!cited) {
    return { ...empty, headline: 'No \\cite was found in the .tex text.',
      lines: ['Nothing was looked up. Check that this is the file with your citations, not one that only \\inputs others.'] };
  }
  if (r.checked !== true) {
    // Not looked up: list what was found, and never call it a pass.
    return { ...empty, headline: `${keys(cited)} cited. Not looked up.`,
      lines: [String(r.reason || 'The keys were not looked up.')] };
  }
  const lines = [];
  const entries = n(r.bib_entries);
  if (r.nocite_all === true) {
    lines.push(`The draft has \\nocite{*}, so all ${entries} entries of the .bib are printed and none is counted as unused.`);
  } else if (unused.length) {
    lines.push(`${unused.length} of ${entries} .bib ${entries === 1 ? 'entry is' : 'entries are'} never cited.`);
  } else {
    lines.push(`All ${entries} .bib ${entries === 1 ? 'entry is' : 'entries are'} cited.`);
  }
  if (duplicates.length) {
    lines.push(`${keys(duplicates.length)} appear more than once in the .bib; LaTeX keeps one and warns.`);
  }
  lines.push('Only the keys were compared. Whether each entry is a real paper is the Reference checker\'s job.');
  return {
    tone: missing.length ? 'fail' : 'ok',
    headline: missing.length
      ? `${missing.length} of ${keys(cited)} cited ${missing.length === 1 ? 'has' : 'have'} no entry in the .bib.`
      : `All ${keys(cited)} cited ${cited === 1 ? 'has' : 'have'} an entry in the .bib.`,
    lines, missing, unused, duplicates,
  };
}
