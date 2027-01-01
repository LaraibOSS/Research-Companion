/**
 * paperHelpers.js — Pure, DOM-free helpers for the Paper page (the paper
 * writer). The server decides what is verified (research_companion/
 * paperwriter); this file only turns its answers into words and HTML.
 *
 * Testable with node --test (tests/js/paperHelpers.test.mjs).
 */

import { addTargetFor } from './discoverHelpers.js';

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
const searches = (n) => (n === 1 ? '1 search' : `${n} searches`);

/** Where a section stands. "Not written" is never shown as anything else. */
export function sectionStatus(section) {
  if (!section || !section.text) return { label: 'Not written', tone: 'muted' };
  const label = { written: 'Written by the model', revised: 'Revised by the model',
                  edited: 'Edited by you' }[section.status] || 'Written';
  const c = (section.check && section.check.counts) || {};
  const todos = (section.check && section.check.todos) || 0;
  const open = (c.citations || 0) - (c.citations_verified || 0) + (c.numbers_not_found || 0)
    + (c.numbers_wording_to_check || 0) + todos;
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
  if (c.numbers_wording_to_check) {
    parts.push(`${plural(c.numbers_wording_to_check, 'number')} whose sentence to read again`);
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
 * Where a number was found. For a number in one of the tables: the table,
 * the column and the row, so the reader can see what it measures.
 */
export function numberPlace(n) {
  const x = n || {};
  if (!x.table) return x.where || '';
  const parts = [`table “${x.table}”`];
  if (x.column) parts.push(`column “${x.column}”`);
  if (x.row) parts.push(`row “${x.row}”`);
  return parts.join(', ');
}

/**
 * A note for a number that is in a table while its sentence does not name
 * the table's column. It asks the reader to look; it does not say the
 * sentence is wrong. '' when there is nothing to say.
 */
export function wordingNote(n) {
  if (!n) return '';
  const notes = [];
  if (n.wording === 'check') {
    notes.push(`This value is in the column “${n.column}”, and the sentence does not use that word. `
      + 'Read the sentence again: it may describe a different quantity.');
  }
  if (n.row_said) {
    notes.push(`The table calls this row “${n.row_column}” = ${n.row}; the sentence says “${n.row} ${n.row_said}”. `
      + 'Read the sentence again: it may name the wrong setting.');
  }
  return notes.join(' ');
}

/** How a passage came to be offered to the model. '' for one the search found. */
export function sourceNote(source) {
  const s = source || {};
  const notes = [];
  // A paper found in a catalogue was not read: only its abstract was offered.
  if (s.basis === 'abstract') notes.push('abstract only; the paper was not read');
  if (s.pinned) notes.push(s.matched === false ? 'chosen by you; the search did not find it' : 'chosen by you');
  return notes.join('; ');
}

/** The searches typed one per line, as they will be sent. */
export function queriesFromText(text) {
  const seen = new Set();
  const out = [];
  for (const raw of String(text || '').split('\n')) {
    const q = raw.replace(/\s+/g, ' ').trim();
    if (q && !seen.has(q.toLowerCase())) { seen.add(q.toLowerCase()); out.push(q); }
  }
  return out;
}

/**
 * The found papers as the page shows them. A search that failed is counted
 * and named: an empty list after a failed search is not "nothing found".
 */
export function literatureModel(literature, added) {
  const lit = literature || {};
  const done = new Set(Array.isArray(added) ? added : []);
  const runs = Array.isArray(lit.runs) ? lit.runs : [];
  const failed = runs.filter(r => r && r.ok === false);
  const candidates = Array.isArray(lit.candidates) ? lit.candidates : [];
  const rows = candidates.filter(c => c && typeof c === 'object').map(c => {
    const authors = Array.isArray(c.authors) ? c.authors.filter(a => typeof a === 'string' && a) : [];
    const who = authors.length > 3 ? `${authors.slice(0, 3).join(', ')} et al.` : authors.join(', ');
    const by = Array.isArray(c.found_by) ? c.found_by.length : 0;
    const target = addTargetFor(c);
    let why = '';
    if (c.in_library) why = 'In your library: it is cited from its full text.';
    else if (!c.has_abstract) why = 'The catalogue has no abstract for it, so there is nothing to quote.';
    return {
      key: String(c.key || ''),
      title: String(c.title || 'Untitled'),
      meta: [who, c.year, c.venue].filter(Boolean).join(' · '),
      foundBy: c.cited_by_library > 0 ? `cited by ${c.cited_by_library} of your library’s papers`
        : (by > 1 ? `found by ${by} of your searches` : ''),
      inLibrary: Boolean(c.in_library),
      canUse: !why,
      use: c.use === true && !why,
      why,
      target,
      added: done.has(target),
    };
  });
  const inUse = rows.filter(r => r.use).length;
  let runsLine = '';
  if (runs.length) {
    runsLine = `${runs.length - failed.length} of ${searches(runs.length)} ran`
      + ` and returned ${plural(lit.found || 0, 'paper')}`
      + ((lit.found || 0) > rows.length ? `; the first ${rows.length} are shown.` : '.');
  }
  // Titles the library cites, looked up one by one. "Not found under that
  // title" and "could not be looked up" are different things and are said apart.
  const lk = lit.lookups && typeof lit.lookups === 'object' ? lit.lookups : {};
  const missing = Array.isArray(lk.not_found) ? lk.not_found.length : 0;
  let lookupsLine = '';
  if (lk.asked > 0) {
    lookupsLine = `${lk.found || 0} of the ${plural(lk.asked, 'paper')} your library cites `
      + `${lk.asked === 1 ? 'was' : 'were'} found by their title.`
      + (missing ? ` ${missing} ${missing === 1 ? 'was' : 'were'} not found under that title.` : '')
      + (lk.failed ? ` ${lk.failed} could not be looked up, which is not the same as not existing: `
        + 'public catalogues limit how often they can be asked. Search again later, or add a free OpenAlex key in Settings.' : '');
  }
  return {
    searched: lit.searched === true,
    rows,
    inUse,
    lookupsLine,
    max: lit.max_used || 40,
    runsLine,
    failed: failed.map(r => `“${r.query}” could not be searched: ${r.reason || 'no reason given'}`),
    inUseLine: inUse
      ? `${plural(inUse, 'found paper')} in use. ${inUse === 1 ? 'It is' : 'They are'} cited from the abstract only: `
        + 'the paper itself was not read, and a quote is checked against the abstract.'
      : '',
  };
}

/**
 * The papers that several of the library's papers cite and the library does
 * not hold, as the tick box on the search card offers them. n is how many
 * titles would be sent; 0 means there is nothing to offer, with the reason.
 */
export function libraryCitesModel(literature) {
  const lc = (literature && literature.library_cites) || {};
  const titles = (Array.isArray(lc.titles) ? lc.titles : []).filter(t => t && t.title);
  const n = titles.length;
  const read = lc.papers_read || 0;
  const unread = lc.papers_without_a_list || 0;
  let hint;
  if (n) {
    hint = `${plural(lc.in_common || n, 'paper')} that are not in your library are cited by two or more of the `
      + `${plural(read, 'library paper')} whose reference lists could be read`
      + (unread ? ` (${unread} could not)` : '')
      + '. Free. Sends only their titles to the public catalogues.';
  } else if (read < 2) {
    hint = 'Papers your library cites in common can be looked up too, once two or more library papers '
      + 'have a reference list that can be read.';
  } else {
    hint = 'Your library’s papers cite nothing in common that is not already in your library.';
  }
  return {
    n,
    label: n ? `Also look up the ${plural(n, 'paper')} your library’s papers cite most` : '',
    hint,
    rows: titles.map(t => `${t.title} (cited by ${t.papers} of your papers)`),
  };
}

/** How the passages of a section were matched. '' when it was not recorded. */
export function retrievalLine(sources) {
  const mode = ((Array.isArray(sources) ? sources : []).find(s => s && s.mode) || {}).mode;
  if (mode === 'hybrid') return 'Passages were matched by their words and by their meaning.';
  if (mode === 'bm25') {
    return 'Passages were matched by their words only, so a paper that says the same thing '
      + 'in other words can be missed. Choose it under "Papers to draw on" to include it, or switch on '
      + '"Match passages by meaning" in Settings.';
  }
  return '';
}

export const MAX_PINNED = 8;

/** The library as tick boxes for one section. A paper with no text cannot be cited. */
export function pickerModel(library, chosen) {
  const picked = new Set(Array.isArray(chosen) ? chosen : []);
  const full = picked.size >= MAX_PINNED;
  return (Array.isArray(library) ? library : []).filter(p => p && p.paper_id).map(p => {
    const checked = picked.has(p.paper_id);
    return {
      paper_id: p.paper_id,
      label: p.year ? `${p.title} (${p.year})` : String(p.title || p.paper_id),
      checked,
      disabled: !p.has_text || (full && !checked),
      note: !p.has_text ? 'details only: it has no text to quote' : '',
    };
  });
}

/** Why a paper of the library is missing from the tick boxes. '' when none is. */
export function leftOutLine(titles) {
  const list = (Array.isArray(titles) ? titles : []).filter(Boolean);
  if (!list.length) return '';
  return `Not listed: ${list.map(t => `“${t}”`).join(', ')}. `
    + `${list.length === 1 ? 'It was your draft before, or has' : 'They were your draft before, or have'} `
    + "your draft's title, so the writer takes "
    + `${list.length === 1 ? 'it for an earlier copy' : 'them for earlier copies'} of your draft and does not cite ${list.length === 1 ? 'it' : 'them'}.`;
}

/** The chosen papers after one box is ticked or unticked. Never more than MAX_PINNED. */
export function togglePinned(chosen, paperId, on) {
  const list = (Array.isArray(chosen) ? chosen : []).filter(id => id !== paperId);
  if (on && list.length < MAX_PINNED) list.push(paperId);
  return list;
}

/**
 * Which sections "Fix flagged sections" would revise, and what it costs. The
 * server lists them (project.to_fix): ticked, written, with a problem a
 * revision could fix.
 */
export function fixPlan(project) {
  const ids = (project && Array.isArray(project.to_fix)) ? project.to_fix : [];
  const n = ids.length;
  return {
    ids,
    n,
    line: n === 0
      ? 'No written section has a problem the check found.'
      : `${plural(n, 'section')} with a problem: ${plural(n, 'model call')}, one per section. `
        + 'A revision is kept only when the check finds fewer problems in it.',
  };
}

/**
 * The one thing to do next, read off the project. It points at a step; it
 * does nothing itself. The order is the order a paper is built in, and the
 * first thing not done wins.
 */
export function nextStep(project) {
  const p = project || {};
  const outline = Array.isArray(p.outline) ? p.outline.filter(s => s && s.include !== false) : [];
  const sections = p.sections || {};
  const written = outline.filter(s => sections[s.id] && sections[s.id].text).length;
  const tables = Array.isArray(p.tables) ? p.tables : [];
  const figures = Array.isArray(p.figures) ? p.figures : [];
  const suggested = Array.isArray(p.chart_suggestions) ? p.chart_suggestions.length : 0;
  const toFix = Array.isArray(p.to_fix) ? p.to_fix.length : 0;
  if (!String(p.idea || '').trim()) {
    return { tab: 'idea', text: 'Describe your idea and findings. Everything written is built from that, your tables and your library.' };
  }
  if (String(p.results_folder || '').trim() && p.tables_files_read == null) {
    return { tab: 'evidence', text: 'Read the tables from your results folder. They are the only source of the paper\'s own numbers.' };
  }
  if (tables.length && !figures.length && suggested) {
    return { tab: 'evidence', text: `${plural(suggested, 'chart')} can be drawn from your tables in one click.` };
  }
  if (!outline.length) return { tab: 'outline', text: 'Set the outline: the sections of the paper and what each must cover.' };
  if (!written) {
    return { tab: 'write', text: 'Find the literature, then have the sections written. Each section is one model call.' };
  }
  if (written < outline.length) {
    return { tab: 'write', text: `${written} of ${plural(outline.length, 'section')} written. Write the rest.` };
  }
  if (toFix) {
    return { tab: 'write', text: `${plural(toFix, 'section')} ha${toFix === 1 ? 's' : 've'} a problem the check found. Read ${toFix === 1 ? 'it' : 'them'}, or use Fix flagged sections.` };
  }
  if (!p.review) {
    return { tab: 'check', text: 'Every section is written. Check the whole paper, and ask for a reviewer\'s read if you want one.' };
  }
  return { tab: 'paper', text: 'Read the paper as a whole, then download it or make it your draft for the agents to check.' };
}

/** The charts the rules suggest from the tables, as lines the page can list. */
export function chartSuggestions(project) {
  const list = (project && Array.isArray(project.chart_suggestions)) ? project.chart_suggestions : [];
  return {
    n: list.length,
    items: list.map(s => `${s.chart_kind === 'line' ? 'Lines' : 'Bars'}: ${(s.ys || []).join(', ')} by ${s.x}. ${s.why || ''}`.trim()),
    line: list.length
      ? `${plural(list.length, 'chart')} can be drawn from your tables as they are. Worked out by rule from the columns; no model looks at your results.`
      : '',
  };
}

/** Which sections a revision could answer the reviewer in, and what it costs. */
export function addressPlan(project) {
  const t = (project && project.to_address) || {};
  const sections = Array.isArray(t.sections) ? t.sections : [];
  const n = sections.length;
  const left = [];
  if (t.left_out_not_quoted) left.push(`${plural(t.left_out_not_quoted, 'concern')} with no quote found in a written section`);
  if (t.left_out_changed) left.push(`${plural(t.left_out_changed, 'concern')} about a section changed since the review`);
  const leftOut = left.length ? ` Left out: ${left.join('; ')}.` : '';
  return {
    ids: sections.map(s => s.section_id),
    n,
    line: n === 0
      ? `No concern is quoted from a section as it stands now.${leftOut}`
      : `${plural(t.concerns || 0, 'concern')} in ${plural(n, 'section')}: ${plural(n, 'model call')}, one per section. `
        + `A revision is kept only when the check finds no more problems in it.${leftOut}`,
  };
}

/** What happened to the last automatic fix of a section. '' when there was none. */
export function lastFixLine(section) {
  const f = section && section.last_fix;
  if (!f) return '';
  if (typeof f.why === 'string' && f.why.startsWith('reviewer')) {
    // The check cannot score an answer to a reviewer. It only says the
    // revision added no problem it can see.
    return f.kept
      ? `Revised to answer the reviewer. The check finds ${plural(f.after, 'problem')} in it, ${f.before} before. `
        + 'Whether it answers the concern is for you to read; the earlier text can be put back.'
      : `A revision to answer the reviewer was not kept: it had ${plural(f.after, 'problem')} and this text has ${f.before}. `
        + 'This is the earlier text.';
  }
  return f.kept
    ? `The last fix was kept: ${plural(f.before, 'problem')} before, ${f.after} after.`
    : `The last fix was not kept: it had ${plural(f.after, 'problem')} and this text has ${f.before}. `
      + 'This is the earlier text.';
}

/**
 * Papers found in the public catalogues, as rows for the Paper page. Plain
 * text throughout: the page escapes it. A result with nothing to add it by
 * is still listed, without an Add button.
 */
export function foundModel(results, added) {
  const done = new Set(Array.isArray(added) ? added : []);
  return (Array.isArray(results) ? results : []).filter(r => r && typeof r === 'object').map(r => {
    const authors = Array.isArray(r.authors) ? r.authors.filter(a => typeof a === 'string' && a) : [];
    const who = authors.length > 3 ? `${authors.slice(0, 3).join(', ')} et al.` : authors.join(', ');
    const target = addTargetFor(r);
    return {
      title: String(r.title || 'Untitled'),
      meta: [who, r.year, r.venue].filter(Boolean).join(' · '),
      target,
      inLibrary: r.in_library === true,
      added: done.has(target),
    };
  });
}

const _pct = (share) => (share == null ? '' : ` (${Math.round(share * 100)}%)`);

/**
 * GET …/score in words. `lines` are the counts of this paper; `beside` is the
 * comparison with a real paper, or null when none was asked for. A comparison
 * that could not be made says why: it is never shown as "0 in common".
 */
export function scoreModel(score) {
  if (!score) return null;
  const s = score.sections || {}, c = score.citations || {}, r = score.references || {}, n = score.numbers || {};
  const lines = [
    `${s.written || 0} of ${s.included || 0} sections written, ${plural(score.words || 0, 'word')}.`,
    `${c.verified || 0} of ${c.total || 0} citations verified${_pct(c.verified_share)}; ${c.abstract_only || 0} rest on an abstract only.`,
    `${plural(r.total || 0, 'paper')} cited: ${r.from_library || 0} from your library, ${r.from_catalogue_abstracts || 0} from catalogue abstracts.`,
    `${n.found || 0} of ${n.total || 0} numbers found in your results${_pct(n.found_share)}; ${n.wording_to_check || 0} to read for their wording.`,
  ];
  const a = score.against;
  let beside = null;
  if (a && !a.checked) beside = { ok: false, lines: [`Not compared: ${a.reason}`], notCited: [] };
  else if (a) {
    const out = [
      `${a.cited_here} of the ${plural(a.their_references, 'reference')} in “${a.title}” are cited here${_pct(a.cited_share)}.`,
      `${a.their_references_in_library} of its references are in your library; the writer reads only those in full.`,
      `${plural(a.cited_here_not_in_theirs, 'paper')} cited here ${a.cited_here_not_in_theirs === 1 ? 'is' : 'are'} not in its list.`,
      `It has ${plural(a.their_words, 'word')}; this draft has ${a.words_here}.`,
    ];
    if (a.their_entries_not_read) out.push(a.their_entries_not_read === 1
      ? '1 entry of its reference list could not be read and is not counted.'
      : `${a.their_entries_not_read} entries of its reference list could not be read and are not counted.`);
    if (a.cites_the_paper_itself) out.push('This draft cites that paper itself, so this is not a fair test of the writer.');
    beside = { ok: true, lines: out, notCited: a.not_cited || [] };
  }
  return { lines, beside, note: score.note || '' };
}

/**
 * What the "Build the PDF" card says. `tool` is GET /api/paper-pdf-tool's answer,
 * or null while it is not known. Without a tool the button is off and the
 * reason is shown: a PDF is never promised that cannot be built.
 */
export function pdfBuildModel(tool, style) {
  if (!tool) return { canBuild: false, text: 'Looking for a LaTeX tool on this computer…', styleHint: '' };
  if (!tool.found) return { canBuild: false, text: tool.reason || 'No LaTeX tool was found on this computer.', styleHint: '' };
  const text = [`Builds the PDF with ${tool.name}, which is installed on this computer. No model is called.`, tool.note || '']
    .filter(Boolean).join(' ');
  const styleHint = style
    ? `This paper asks for the style ${style}. Give the folder that holds ${style}.sty; without it no PDF is built.`
    : 'Only needed if the paper uses a venue style. Style files in it are copied beside the paper.';
  return { canBuild: true, text, styleHint };
}

/** Figures the LaTeX paper shows as a box, said in words; '' when there are none. */
export function figuresNotDrawnLine(stats) {
  const missing = (stats && stats.figures_not_in_latex) || [];
  if (!missing.length) return '';
  return `${plural(missing.length, 'figure')} could not be written for LaTeX `
    + `(${missing.map(m => m.id).join(', ')}): the LaTeX paper and its PDF show a box in ${missing.length === 1 ? 'its' : 'their'} place. `
    + 'The print page shows every figure.';
}

/** What to say after the paper was handed to the Draft page. */
export function handoffLine(result) {
  const r = result || {};
  if (!r.paper_id) return '';
  const parts = [`This paper is now your draft (${plural(r.sections_written || 0, 'section')}, `
    + `${plural(r.words || 0, 'word')}).`];
  const missing = (r.sections_missing || []).length;
  if (missing) parts.push(`${plural(missing, 'ticked section')} not written yet ${missing === 1 ? 'is' : 'are'} left out.`);
  if (r.replaced && r.replaced.title) {
    parts.push(`It replaced “${r.replaced.title}” as the draft; that paper is still in your library.`);
  }
  if (r.reading_dropped) {
    parts.push('The paper changed, so the model\'s reading of the earlier text was removed.');
  }
  return parts.join(' ');
}

/**
 * Whether a model has read the handed-over paper, and what to offer.
 * `project.handoff_read` is null when the paper was never handed over.
 * @returns {{show:boolean, line:string, button:string}}
 */
export function readDraftModel(project, result) {
  const state = project ? project.handoff_read : null;
  if (state === null || state === undefined) return { show: false, line: '', button: '' };
  if (state === true) {
    const r = result || {};
    const found = r.model_calls === 1
      ? ` It found ${plural(r.concepts || 0, 'main idea')} and ${plural(r.claims || 0, 'claim')}.` : '';
    return { show: true, button: '',
      line: `A model has read this paper, so the checks that search by its ideas can use them.${found}` };
  }
  return { show: true, button: 'Read it with a model (1 model call)',
    line: 'No model has read this paper yet. The checks that read its text can run; the ones that search '
      + 'by its ideas, such as the Literature scout, use its title only.' };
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
    else if (b.type === 'byline') out.push(`<p class="paper-byline">${esc(b.text || '')}</p>`);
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
      const items = (b.items || []).map(r => `<li>[${esc(String(r.n))}] ${esc(r.text || '')}`
        + (r.basis === 'abstract' ? ' <span class="paper-note">Cited from its abstract only; not read.</span>' : '')
        + '</li>').join('');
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
    note: cit.abstract_only
      ? `${plural(cit.abstract_only, 'citation')} rest${cit.abstract_only === 1 ? 's' : ''} on an abstract only `
        + `(${(cit.abstract_only_papers || []).join('; ')}). Those papers were not read: read each before you rely on it.`
      : '',
  });
  const fp = c.found_papers || {};
  if (fp.checked && (fp.in_use || fp.searches_failed)) {
    rows.push({
      label: 'Found papers',
      tone: (fp.not_cited || []).length || fp.searches_failed ? 'warn' : 'ok',
      text: `${fp.cited} of ${plural(fp.in_use, 'found paper')} in use ${fp.cited === 1 ? 'is' : 'are'} cited.`
        + (fp.searches_failed ? ` ${fp.searches_failed} of ${searches(fp.searches)} could not be run, so the list may be short.` : ''),
      items: (fp.not_cited || []).map(t => `${t}: in use, not cited`),
    });
  }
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
