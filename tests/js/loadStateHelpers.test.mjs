// A page whose data failed to load must say so. Before this, Gaps, Timeline,
// Graph and Report swallowed the error and drew their empty state, so a server
// fault read as "you have no gaps" or "no report yet".
import { test } from 'node:test';
import assert from 'node:assert/strict';

const { loadErrorText, loadErrorHtml } =
  await import('../../research_companion/lab/static/js/loadStateHelpers.js');

test('a failed first load says nothing is shown because the request failed', () => {
  const text = loadErrorText({ what: 'Your gaps', error: new Error('HTTP 500') });
  assert.equal(text,
    'Your gaps could not be loaded (HTTP 500). '
    + 'Nothing is shown because the request failed, not because there is nothing to show.');
});

test('a failed refresh over data already on screen says it may be out of date', () => {
  const text = loadErrorText({ what: 'Your gaps', error: new Error('HTTP 500'), stale: true });
  assert.equal(text,
    'Your gaps could not be refreshed (HTTP 500). What is shown may be out of date.');
});

test('a browser network failure is named in plain words', () => {
  const text = loadErrorText({ what: 'The report', error: new TypeError('Failed to fetch') });
  assert.ok(text.includes('the Lab server did not answer'), text);
  assert.ok(!text.includes('Failed to fetch'));
});

test('an error with no message still produces a full sentence', () => {
  assert.equal(loadErrorText({ what: 'The graph', error: null }),
    'The graph could not be loaded. '
    + 'Nothing is shown because the request failed, not because there is nothing to show.');
  assert.ok(loadErrorText({ what: 'The graph', error: {} }).startsWith('The graph could not be loaded.'));
});

test('the block is an alert with a retry button', () => {
  const html = loadErrorHtml({ what: 'Your gaps', error: new Error('boom') });
  assert.match(html, /<div class="load-error" role="alert">/);
  assert.match(html, /<button[^>]*class="[^"]*load-retry-btn[^"]*"[^>]*>Try again<\/button>/);
});

test('the stale block is marked so it can be styled as a notice', () => {
  const html = loadErrorHtml({ what: 'Your gaps', error: new Error('boom'), stale: true });
  assert.match(html, /<div class="load-error load-error--stale" role="alert">/);
});

test('an added note is shown after the message', () => {
  const html = loadErrorHtml({ what: 'Gaps', error: new Error('boom'),
    note: 'No gap markers are drawn.' });
  assert.ok(html.includes('No gap markers are drawn.'));
});

test('text from the server is escaped', () => {
  const html = loadErrorHtml({ what: 'Your <b>gaps</b>', error: new Error('<img src=x>'),
    note: '<i>n</i>' });
  assert.ok(!html.includes('<img'));
  assert.ok(!html.includes('<b>'));
  assert.ok(!html.includes('<i>'));
  assert.ok(html.includes('&lt;img src=x&gt;'));
});

test('no error means no block', () => {
  assert.equal(loadErrorHtml(null), '');
  assert.equal(loadErrorHtml({ what: 'x', error: undefined, failed: false }), '');
});
