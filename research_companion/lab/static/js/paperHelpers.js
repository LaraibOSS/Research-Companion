/**
 * paperHelpers.js — Pure, DOM-free helpers for the Paper page (the paper
 * writer). The server decides what is verified (research_companion/
 * paperwriter); this file only turns its answers into words and HTML.
 *
 * Testable with node --test (tests/js/paperHelpers.test.mjs).
 */

export const TABS = Object.freeze([
  { key: 'idea', label: '1. Idea' },
  { key: 'evidence', label: '2. Tables and figures' },
  { key: 'outline', label: '3. Outline' },
  { key: 'write', label: '4. Write' },
  { key: 'check', label: '5. Check' },
  { key: 'paper', label: '6. Paper' },
]);

export const ONE_CALL = 'one call to your model provider';

const KIND_LABELS = {
  abstract: 'Abstract', introduction: 'Introduction', related_work: 'Related work',
  method: 'Method', experiments: 'Experiments', results: 'Results', discussion: 'Discussion',
  limitations: 'Limitations', conclusion: 'Conclusion', other: 'Other',
};

export function kindLabel(kind) {
  return KIND_LABELS[kind] || 'Other';
}

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;

/** Where a section stands. "Not written" is never shown as anything else. */
export function sectionStatus(section) {
  if (!section || !section.text) return { label: 'Not written', tone: 'muted' };
  const label = { written: 'Written by the model', revised: 'Revised by the model',
                  edited: 'Edited by you' }[section.status] || 'Written';
  const c = (section.check && section.check.counts) || {};
  const todos = (section.check && section.check.todos) || 0;
  const open = (c.citations || 0) - (c.citations_verified || 0) + (c.numbers_not_found || 0) + todos;
  return { label, tone: open > 0 ? 'warn' : 'ok' };
}

/**
 * One line on what the check of a section found, with its denominators.
 * Returns '' for a section with no text.
 */
export function sectionCountsLine(section) {
  if (!section || !section.text) return '';
  const check = section.check || {};
  const c = check.counts || {};
  const parts = [];
  parts.push(c.citations
    ? `${c.citations_verified || 0} of ${plural(c.citations, 'citation')} verified by a quote`
    : 'no citations');
  if (c.numbers) {
    parts.push(c.numbers_not_found
      ? `${c.numbers_not_found} of ${plural(c.numbers, 'number')} not found in your results`
      : `${plural(c.numbers, 'number')} found`);
  }
  if (check.todos) parts.push(`${check.todos} TODO for you`);
  if (check.markers_removed && check.markers_removed.length) {
    parts.push(`${plural(check.markers_removed.length, 'citation')} to a source that was not given, removed`);
  }
  return parts.join(' · ');
}

const CITATION_STATUS = {
  verified: { label: 'Quote found in the passage', tone: 'ok' },
  quote_not_found: { label: 'Quote not found in the passage', tone: 'warn' },
  quote_in_other_source: { label: 'Quote is in a different passage', tone: 'warn' },
  no_quote: { label: 'No quote was given', tone: 'warn' },
};

export function citationStatus(status) {
  return CITATION_STATUS[status] || { label: 'Not checked', tone: 'muted' };
}

const NUMBER_STATUS = {
  in_results: { label: 'In your results', tone: 'ok' },
  in_cited_source: { label: 'In a cited passage', tone: 'ok' },
  not_found: { label: 'Not found in your results or a cited passage', tone: 'warn' },
};

export function numberStatus(status) {
  return NUMBER_STATUS[status] || { label: 'Not checked', tone: 'muted' };
}

/**
 * Which sections "Write all" would write, and what it costs. Only ticked
 * sections with no text are written, so nothing already written is replaced.
 */
export function writeAllPlan(project) {
  const outline = (project && Array.isArray(project.outline)) ? project.outline : [];
  const sections = (project && project.sections) || {};
  const ids = outline
    .filter(s => s && s.include !== false && !(sections[s.id] && sections[s.id].text))
    .map(s => s.id);
  const n = ids.length;
  return {
    ids,
    n,
    line: n === 0
      ? 'Every ticked section has text. Use "Write again" on a section to replace it.'
      : `${plural(n, 'section')} to write: ${plural(n, 'model call')}, one per section.`,
  };
}

export function tableSize(table) {
  const rows = (table && table.n_rows_total) || ((table && table.rows) || []).length;
  const cols = ((table && table.columns) || []).length + ((table && table.columns_dropped) || 0);
  let text = `${plural(rows, 'row')}, ${plural(cols, 'column')}`;
  if (table && table.rows_dropped) text += `; the first ${(table.rows || []).length} rows are used`;
  if (table && table.columns_dropped) text += `; ${plural(table.columns_dropped, 'column')} left out`;
  return text;
}

/** An SVG as an image address. An <img> never runs script inside an SVG. */
export function svgDataUri(svg) {
  return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(String(svg || ''));
}

/** Text of the points box (one per line) to a list, and back. */
export function pointsFromText(text) {
  return String(text || '').split('\n').map(s => s.replace(/^[-*]\s*/, '').trim()).filter(Boolean);
}

/** The line above the preview: what is still unverified in the paper. */
export function paperStatsLine(stats) {
  const s = stats || {};
  const parts = [`${s.sections_written || 0} of ${plural(s.sections_included || 0, 'section')} written`];
  if (s.citations) {
    parts.push(`${s.citations_verified || 0} of ${plural(s.citations, 'citation')} verified by a quote`);
  }
  if (s.numbers) {
    parts.push(s.numbers_not_found
      ? `${s.numbers_not_found} of ${plural(s.numbers, 'number')} not found in your results`
      : `${plural(s.numbers, 'number')} found in your results`);
  }
  if (s.todos) parts.push(`${s.todos} TODO for you`);
  const open = (s.citations || 0) - (s.citations_verified || 0) + (s.numbers_not_found || 0)
    + (s.todos || 0) + ((s.sections_missing || []).length);
  return { text: parts.join(' · '), tone: open > 0 ? 'warn' : 'ok' };
}

/**
 * The assembled paper as HTML. Every string from the server goes through
 * `esc`; a figure is shown as an <img> with a data address.
 */
export function blocksHtml(blocks, esc) {
  const out = [];
  for (const b of (Array.isArray(blocks) ? blocks : [])) {
    if (!b || typeof b !== 'object') continue;
    if (b.type === 'title') out.push(`<h1 class="paper-title">${esc(b.text || '')}</h1>`);
    else if (b.type === 'heading') out.push(`<h2 class="paper-heading">${esc(b.text || '')}</h2>`);
    else if (b.type === 'paragraph') out.push(`<p class="paper-para">${esc(b.text || '')}</p>`);
    else if (b.type === 'missing') out.push(`<p class="paper-missing">${esc(b.text || '')}</p>`);
    else if (b.type === 'table') {
      const head = (b.columns || []).map(c => `<th>${esc(c)}</th>`).join('');
      const body = (b.rows || []).map(r => `<tr>${(r || []).map(c => `<td>${esc(c)}</td>`).join('')}</tr>`).join('');
      out.push(`<figure class="paper-table"><figcaption><b>Table ${esc(String(b.number))}.</b> ${esc(b.caption || '')}</figcaption>`
        + `<div class="paper-table-wrap"><table><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`
        + (b.note ? `<p class="paper-note">${esc(b.note)}</p>` : '')
        + (b.source ? `<p class="paper-note">From ${esc(b.source)}</p>` : '') + '</figure>');
    } else if (b.type === 'figure') {
      out.push(`<figure class="paper-figure"><img alt="${esc(b.caption || '')}" src="${esc(svgDataUri(b.svg))}">`
        + `<figcaption><b>Figure ${esc(String(b.number))}.</b> ${esc(b.caption || '')}</figcaption></figure>`);
    } else if (b.type === 'references') {
      const items = (b.items || []).map(r => `<li>[${esc(String(r.n))}] ${esc(r.text || '')}</li>`).join('');
      out.push(`<h2 class="paper-heading">References</h2><ol class="paper-refs">${items}</ol>`);
    }
  }
  return out.join('\n');
}

/**
 * The reviewer's read as the page shows it. The model judges; the server
 * looked each quote up. A concern whose quote is not in the paper is shown
 * as that, and a concern about a section that changed since is marked.
 */
export function reviewModel(project) {
  const review = project && project.review;
  if (!review) return null;
  const sections = (project && project.sections) || {};
  const counts = review.counts || {};
  const concerns = (review.concerns || []).map(c => {
    const section = sections[c.section_id];
    return {
      ...c,
      tone: c.severity === 'major' ? 'warn' : 'muted',
      severityLabel: c.severity === 'major' ? 'Major' : 'Minor',
      quoteLabel: c.quote_found ? 'Quoted from your paper'
        : (c.quote ? 'These words are not in that section' : 'No quote was given'),
      changedSince: !!(section && section.updated_at && review.at && section.updated_at > review.at),
      canRevise: !!(c.section_id && section && section.text),
    };
  });
  const n = counts.concerns || 0;
  const parts = [n === 0
    ? `The reviewer raised no concern after reading ${plural(review.sections_read || 0, 'section')}. That is one model's reading, not a pass.`
    : `${plural(n, 'concern')} from one model's reading of ${plural(review.sections_read || 0, 'section')}. `
      + `${counts.quote_found || 0} of ${n} quote words that are in your paper.`];
  if (review.sections_shortened) {
    parts.push(`${plural(review.sections_shortened, 'section')} shortened to fit, so the end of each was not read.`);
  }
  if (counts.dropped) parts.push(`${plural(counts.dropped, 'more concern')} left out.`);
  return { concerns, summary: parts.join(' '), at: review.at || '' };
}

/** What Revise is asked when a concern is sent to it. */
export function concernAsRequest(concern) {
  const c = concern || {};
  return [c.concern, c.suggestion].filter(Boolean).join(' ').trim();
}

/**
 * The paper check as rows a reader can scan: what was looked at, what was
 * found, and what could not be checked (shown as that, never as a pass).
 */
export function checkRows(check) {
  const c = check || {};
  const rows = [];
  const sec = c.sections || {};
  rows.push({
    label: 'Sections',
    tone: (sec.missing || []).length ? 'warn' : 'ok',
    text: `${sec.written || 0} of ${sec.included || 0} ticked sections are written.`,
    items: (sec.missing || []).map(t => `${t}: not written`),
  });
  const cit = c.citations || {};
  rows.push({
    label: 'Citations',
    tone: (cit.problems || []).length ? 'warn' : (cit.total ? 'ok' : 'muted'),
    text: cit.total
      ? `${cit.verified || 0} of ${cit.total} citations are verified by a quote found in the cited passage.`
      : 'The paper cites nothing yet.',
    items: (cit.problems || []).map(p => `${p.section}: ${p.title} — ${citationStatus(p.status).label.toLowerCase()}`),
  });
  const num = c.numbers || {};
  rows.push({
    label: 'Numbers',
    tone: (num.not_found || []).length ? 'warn' : (num.total ? 'ok' : 'muted'),
    text: num.total
      ? `${num.total - (num.not_found || []).length} of ${num.total} numbers were found in your results or a cited passage.`
      : 'No number in the paper was long enough to look up.',
    items: (num.not_found || []).map(n => `${n.section}: ${n.text} — “${n.context}”`),
    note: num.note || '',
  });
  if (c.todos) rows.push({ label: 'TODO', tone: 'warn', text: `${c.todos} [TODO] left for you to fill in.`, items: [] });
  if ((c.refers_to_excluded || []).length) {
    rows.push({ label: 'Tables and figures', tone: 'warn',
      text: 'The text refers to a table or figure that is not in the paper.',
      items: c.refers_to_excluded.slice() });
  }
  const lib = c.library || {};
  rows.push(lib.checked
    ? { label: 'Your library', tone: (lib.missing || []).length ? 'warn' : 'ok',
        text: `${lib.cited} of ${lib.papers} papers in your library are cited.`
          + ((lib.missing || []).length ? ' These are cited by several of your papers but not by this one:' : ''),
        items: (lib.missing || []).map(m => `${m.title} (cited by ${m.cited_by} of your papers)`) }
    : { label: 'Your library', tone: 'muted', text: `Not checked. ${lib.reason || ''}`.trim(), items: [] });
  const ov = c.overlap || {};
  rows.push(ov.checked
    ? { label: 'Copied wording', tone: (ov.findings || []).length ? 'warn' : 'ok',
        text: `${(ov.findings || []).length} passages match the wording of a paper in your library, `
          + `of ${ov.papers_compared} papers compared. The web is not searched.`,
        items: (ov.findings || []).map(f => `${f.title}: “${f.snippet}”`) }
    : { label: 'Copied wording', tone: 'muted', text: `Not checked. ${ov.reason || ''}`.trim(), items: [] });
  const ven = c.venue || {};
  if (ven.checked) {
    const found = (ven.checks || []).filter(k => k.status === 'finding');
    rows.push({ label: `Rules of ${ven.venue}`, tone: found.length ? 'warn' : 'ok',
      text: found.length ? `${found.length} rule${found.length === 1 ? '' : 's'} not met.` : 'No rule that could be applied is broken.',
      items: found.map(k => `${k.message}${k.detail ? ` (${k.detail})` : ''}`),
      note: ven.disclaimer || '' });
  } else {
    rows.push({ label: 'Venue rules', tone: 'muted', text: `Not checked. ${ven.reason || ''}`.trim(), items: [] });
  }
  return rows;
}
