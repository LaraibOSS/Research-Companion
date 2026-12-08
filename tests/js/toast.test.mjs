// A toast is the only sign that a background action finished or failed. It
// was a bare <div>, so a screen reader announced nothing.
import { test } from 'node:test';
import assert from 'node:assert/strict';

function el() {
  return {
    attrs: {}, children: [], className: '', textContent: '', parentNode: null,
    classList: { add() {}, remove() {} },
    setAttribute(k, v) { this.attrs[k] = v; },
    appendChild(c) { c.parentNode = this; this.children.push(c); },
    removeChild(c) { this.children = this.children.filter((x) => x !== c); },
    addEventListener() {},
  };
}
const body = el();
globalThis.document = { createElement: el, body };
globalThis.requestAnimationFrame = (fn) => fn();

const { showToast } = await import('../../research_companion/lab/static/js/components/toast.js');

test('the toast area is a polite live region', () => {
  showToast('Saved', 'info', 1);
  const container = body.children[0];
  assert.equal(container.attrs.role, 'status');
  assert.equal(container.attrs['aria-live'], 'polite');
});

test('an error toast is an alert, so it is announced at once', () => {
  showToast('Failed to save', 'error', 1);
  const toast = body.children[0].children.at(-1);
  assert.equal(toast.textContent, 'Failed to save');
  assert.equal(toast.attrs.role, 'alert');
});

test('an info toast is not an alert', () => {
  showToast('Saved', 'info', 1);
  const toast = body.children[0].children.at(-1);
  assert.equal(toast.attrs.role, undefined);
});
