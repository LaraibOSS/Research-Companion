// Dialogs marked aria-modal let Tab walk out into the page behind them.
// tabTarget is the decision that keeps focus inside; these tests pin it.
import { test } from 'node:test';
import assert from 'node:assert/strict';

const { tabTarget, focusableIn, trapFocus } = await import(
  '../../research_companion/lab/static/js/focusTrap.js');

test('Tab on the last control wraps to the first', () => {
  assert.equal(tabTarget(3, 2, false), 0);
});

test('Shift+Tab on the first control wraps to the last', () => {
  assert.equal(tabTarget(3, 0, true), 2);
});

test('in the middle the browser moves focus itself', () => {
  assert.equal(tabTarget(3, 1, false), null);
  assert.equal(tabTarget(3, 1, true), null);
  assert.equal(tabTarget(3, 0, false), null);
  assert.equal(tabTarget(3, 2, true), null);
});

test('focus outside the dialog is pulled back in', () => {
  assert.equal(tabTarget(3, -1, false), 0);
  assert.equal(tabTarget(3, -1, true), 2);
  assert.equal(tabTarget(3, 7, false), 0);
});

test('a single control keeps focus on itself', () => {
  assert.equal(tabTarget(1, 0, false), 0);
  assert.equal(tabTarget(1, 0, true), 0);
});

test('nothing focusable: stay on the dialog rather than leave it', () => {
  assert.equal(tabTarget(0, -1, false), -1);
  assert.equal(tabTarget(undefined, undefined, true), -1);
  assert.equal(tabTarget(-2, 0, false), -1);
});

test('bad input never throws and never returns a release that throws', () => {
  assert.deepEqual(focusableIn(null), []);
  assert.deepEqual(focusableIn({}), []);
  const release = trapFocus(null);
  assert.doesNotThrow(() => { release(); release(); });
});
