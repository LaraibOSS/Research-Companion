// The Gaps page mounted for real, with the request failing and then working.
// The source checks in tests/test_lab_static.py say the view uses the failure
// block; this says what a reader actually gets.
import { test } from 'node:test';
import assert from 'node:assert/strict';

// The least DOM the view touches: an element that records its innerHTML and
// hands back the retry button when one was rendered.
function fakeEl() {
  const retry = { handlers: [], addEventListener(_t, fn) { this.handlers.push(fn); } };
  return {
    innerHTML: '',
    retry,
    querySelector(sel) {
      return sel === '.load-retry-btn' && this.innerHTML.includes('load-retry-btn') ? retry : null;
    },
    querySelectorAll() { return []; },
  };
}

globalThis.window = globalThis.window || { location: { hash: '#/gaps' }, addEventListener() {} };
if (!globalThis.document) {
  globalThis.document = { addEventListener() {}, getElementById() { return null; },
    querySelector() { return null; }, createElement() { return fakeEl(); }, body: fakeEl() };
}

let respond;
globalThis.fetch = async () => respond();
const ok = (body) => ({ ok: true, status: 200, json: async () => body });
const settle = () => new Promise((r) => setTimeout(r, 0));

const gaps = await import('../../research_companion/lab/static/js/views/gaps.js');
const store = await import('../../research_companion/lab/static/js/store.js');

test('a failed request is shown as a failure, not as an empty library', async () => {
  respond = () => { throw new TypeError('Failed to fetch'); };
  const el = fakeEl();
  gaps.mount(el);
  await settle();
  assert.ok(el.innerHTML.includes('Your gaps could not be loaded'), el.innerHTML);
  assert.ok(el.innerHTML.includes('not because there is nothing to show'));
  assert.ok(!el.innerHTML.includes('Add papers, then Refresh'));
  assert.equal(el.retry.handlers.length, 1);
  gaps.unmount();
});

test('retrying after the server is back shows the real, empty result', async () => {
  respond = () => { throw new TypeError('Failed to fetch'); };
  const el = fakeEl();
  gaps.mount(el);
  await settle();
  respond = () => ok({ themes: [], draft_addresses: [] });
  await el.retry.handlers[0]();
  assert.ok(!el.innerHTML.includes('could not be loaded'));
  assert.ok(el.innerHTML.includes('Add papers, then Refresh'));
  gaps.unmount();
});

test('a failed refresh keeps the gaps on screen and says they may be out of date', async () => {
  respond = () => ok({
    themes: [{ theme_id: 't1', title: 'Scaling to long documents', bullet: 'Scaling to long documents',
      gap_type: 'limitation', status: 'open', members: [], paper_ids: [] }],
    draft_addresses: [],
  });
  const el = fakeEl();
  gaps.mount(el);
  await settle();
  assert.ok(el.innerHTML.includes('Scaling to long documents'), el.innerHTML);
  assert.ok(!el.innerHTML.includes('load-error'));

  respond = () => ({ ok: false, status: 500, json: async () => ({ detail: 'store unreadable' }) });
  // The path the page takes when the server announces new gaps.
  store.notify(['gaps']);
  await settle();
  assert.ok(el.innerHTML.includes('Your gaps could not be refreshed (store unreadable)'));
  assert.ok(el.innerHTML.includes('What is shown may be out of date'));
  assert.ok(el.innerHTML.includes('Scaling to long documents'));
  gaps.unmount();
});
