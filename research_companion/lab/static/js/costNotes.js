/**
 * costNotes.js — what a paid button costs, said before the click.
 *
 * Pure and DOM-free so it is node-testable. Each note was written from the
 * code that makes the calls, not from memory; if an action starts making more
 * calls, its note changes in the same commit.
 *
 *   ask, compare, converse       qa.answer / compare_papers / converse: one call
 *   directions, brief, scaffold  one call each
 *   novelty                      a catalogue search, then one call (none when
 *                                the search finds nothing)
 *   simplify                     the simplify job: one call
 *   gaps                         extract (one per paper without a cached
 *                                result), resolve (one per verified gap),
 *                                synthesize (one)
 */

const ONE = 'one call to your model provider.';

const _NOTES = {
  ask: `Each question uses ${ONE}`,
  compare: `Each comparison uses ${ONE}`,
  converse: `Each message uses ${ONE}`,
  directions: `Generating directions uses ${ONE}`,
  brief: `Generating a brief uses ${ONE}`,
  scaffold: `Uses ${ONE}`,
  novelty: `Searches public catalogues, then uses ${ONE}`,
  directionActions: `Check novelty and Draft this direction each use ${ONE}`,
  simplify: `Rewriting uses ${ONE}`,
  gaps: 'Refresh gaps uses your model provider: up to one call per paper, one per gap a '
    + 'paper states, and one to group them. Papers already analysed are not read again.',
};

/** Every action that has a note. */
export const COST_NOTE_KEYS = Object.freeze(Object.keys(_NOTES));

/** The note for an action. An unknown action is never described as free. */
export function costNote(key) {
  return Object.prototype.hasOwnProperty.call(_NOTES, key)
    ? _NOTES[key]
    : 'Cost unknown. This may use your model provider.';
}

/** The note as a muted line. The text is fixed copy, so it needs no escaping. */
export function costNoteHtml(key) {
  return `<p class="cost-note muted">${costNote(key)}</p>`;
}
