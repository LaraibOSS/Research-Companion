// The top notices used to stack: with two applying, every page lost two rows.
// One row is shown now. These tests pin that a waiting notice is always
// counted, never silently dropped.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const { bannerStack, BANNER_ORDER } = await import(
  '../../research_companion/lab/static/js/bannerStack.js');

test('nothing applies: nothing is shown', () => {
  assert.deepEqual(bannerStack([]), { shown: null, others: 0, moreLabel: '' });
});

test('one notice: shown, with no "more" label', () => {
  const m = bannerStack(['metadata-banner']);
  assert.equal(m.shown, 'metadata-banner');
  assert.equal(m.others, 0);
  assert.equal(m.moreLabel, '');
});

test('two notices: the more urgent one is shown and the other is counted', () => {
  const m = bannerStack(['metadata-banner', 'citations-banner']);
  assert.equal(m.shown, 'citations-banner');
  assert.equal(m.others, 1);
  assert.equal(m.moreLabel, '1 more notice');
});

test('a missing model key is shown first', () => {
  const m = bannerStack(new Set(BANNER_ORDER));
  assert.equal(m.shown, 'no-key-banner');
  assert.equal(m.moreLabel, '2 more notices');
});

test('asking for the next one walks through every notice and wraps', () => {
  const all = BANNER_ORDER;
  const seen = [0, 1, 2, 3].map((c) => bannerStack(all, c).shown);
  assert.deepEqual(seen, [...BANNER_ORDER, BANNER_ORDER[0]]);
});

test('the cursor stays valid when a notice goes away', () => {
  // The reader stepped to the third notice, then one was dismissed.
  const m = bannerStack(['citations-banner', 'metadata-banner'], 2);
  assert.equal(m.shown, 'citations-banner');
  assert.equal(m.others, 1);
});

test('unknown ids and bad input are ignored, never thrown on', () => {
  assert.equal(bannerStack(['nope']).shown, null);
  assert.equal(bannerStack(null).shown, null);
  assert.equal(bannerStack(42).shown, null);
  assert.equal(bannerStack(['metadata-banner'], 'x').shown, 'metadata-banner');
});
