// What a paid button costs, said before the click. Report and Agents already
// did this; Ask, Compare, Gaps, Brainstorm, the chat panel and the reader's
// Simplify did not, so the first sign of a paid call was the bill.
//
// The counts here were read from the code that makes the calls (qa.answer,
// compare_papers, converse, directions, brief, novelty_check, scaffold, the
// simplify job: one call each, outside any loop; the gaps refresh: one per paper not yet
// analysed, one per stated gap, one to group).
import { test } from 'node:test';
import assert from 'node:assert/strict';

const { COST_NOTE_KEYS, costNote, costNoteHtml } =
  await import('../../research_companion/lab/static/js/costNotes.js');

test('every paid action has a note', () => {
  assert.deepEqual([...COST_NOTE_KEYS].sort(), [
    'ask', 'brief', 'compare', 'converse', 'directions', 'directionActions',
    'gaps', 'novelty', 'scaffold', 'simplify',
  ].sort());
});

test('every note names the model provider, so none reads as free', () => {
  for (const key of COST_NOTE_KEYS) {
    assert.match(costNote(key), /model/, key);
    assert.doesNotMatch(costNote(key), /\bfree\b/i, key);
  }
});

test('single-call actions say one call', () => {
  assert.equal(costNote('ask'), 'Each question uses one call to your model provider.');
  assert.equal(costNote('compare'), 'Each comparison uses one call to your model provider.');
  assert.equal(costNote('converse'), 'Each message uses one call to your model provider.');
  assert.equal(costNote('directions'), 'Generating directions uses one call to your model provider.');
  assert.equal(costNote('brief'), 'Generating a brief uses one call to your model provider.');
  assert.equal(costNote('scaffold'), 'Uses one call to your model provider.');
});

test('the novelty note says it also searches public catalogues', () => {
  assert.equal(costNote('novelty'),
    'Searches public catalogues, then uses one call to your model provider.');
});

test('the gaps note states every kind of call a refresh can make', () => {
  assert.equal(costNote('gaps'),
    'Refresh gaps uses your model provider: up to one call per paper, one per gap a '
    + 'paper states, and one to group them. Papers already analysed are not read again.');
});

test('simplify says one call', () => {
  assert.equal(costNote('simplify'), 'Rewriting uses one call to your model provider.');
});

test('the line under the directions says what the two per-direction buttons cost', () => {
  assert.equal(costNote('directionActions'),
    'Check novelty and Draft this direction each use one call to your model provider.');
});

test('an unknown action is never described as free', () => {
  assert.equal(costNote('nope'), 'Cost unknown. This may use your model provider.');
  assert.equal(costNote(undefined), 'Cost unknown. This may use your model provider.');
});

test('the html form is a muted line carrying the note', () => {
  assert.equal(costNoteHtml('ask'),
    '<p class="cost-note muted">Each question uses one call to your model provider.</p>');
});
