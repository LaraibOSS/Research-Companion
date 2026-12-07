// The results panel on the Agents page. The fixture is what the server sends
// for a real reference check (scripts/generate_agent_result_fixture.py): one
// reference found, one mismatched, one not found, one that could not be looked
// up, and a title containing markup.
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const here = path.dirname(fileURLToPath(import.meta.url));
const { countsLine, resultPanelHtml } =
  await import('../../research_companion/lab/static/js/agentResultHelpers.js');

const FIX = JSON.parse(readFileSync(path.join(here, 'fixtures_agent_result.json'), 'utf8'));

test('the counts line states every count and the denominator', () => {
  assert.equal(countsLine(FIX.done),
    '1 found · 1 with mismatched details · 1 not found · 1 could not be checked, of 4 references');
});

test('the counts line keeps a zero count rather than hiding it', () => {
  const d = { counts: [{ label: 'found', n: 3 }, { label: 'not found', n: 0 }],
    total: { label: 'references', n: 3 } };
  assert.equal(countsLine(d), '3 found · 0 not found, of 3 references');
});

test('the counts line is empty when the result carries no counts', () => {
  assert.equal(countsLine({ counts: [], total: null }), '');
  assert.equal(countsLine(null), '');
});

test('every group is listed with its title and number of items', () => {
  const html = resultPanelHtml(FIX.done);
  for (const g of FIX.done.groups) {
    assert.ok(html.includes(`data-group="${g.key}"`), g.key);
    assert.ok(html.includes(`>${g.items.length}</span>`), g.key);
  }
  assert.ok(html.includes('Not found in any catalogue'));
  assert.ok(html.includes('Could not be checked'));
});

test('problem groups start open and the passed group starts closed', () => {
  const html = resultPanelHtml(FIX.done);
  assert.match(html, /<details class="ar-group ar-tone-warn" data-group="suspect" open>/);
  assert.match(html, /<details class="ar-group ar-tone-bad" data-group="not_found" open>/);
  assert.match(html, /<details class="ar-group ar-tone-ok" data-group="verified">/);
});

test('each flagged reference shows the reasons the check recorded', () => {
  const html = resultPanelHtml(FIX.done);
  const suspect = FIX.done.groups.find((g) => g.key === 'suspect');
  assert.ok(suspect.items[0].lines.length > 0);
  assert.ok(html.includes('Wrong Title For A Real Paper'));
});

test('text from a paper is escaped', () => {
  const html = resultPanelHtml(FIX.done);
  assert.ok(html.includes('A &lt;b&gt;Totally&lt;/b&gt; Fabricated Paper'));
  assert.ok(!html.includes('<b>Totally</b>'));
});

test('the notes are shown, including that not found does not mean invented', () => {
  const html = resultPanelHtml(FIX.done);
  assert.ok(FIX.done.notes.length > 0);
  assert.ok(html.includes('Not found does not mean invented'));
});

test('a failed check shows its error and no findings', () => {
  const html = resultPanelHtml(FIX.failed);
  assert.ok(html.includes('This check failed'));
  assert.ok(html.includes('boom &lt;x&gt;'));
  assert.ok(!html.includes('ar-group'));
});

test('a check that has not run says so and is not shown as clean', () => {
  const html = resultPanelHtml(FIX.not_run);
  assert.ok(html.includes('has not been run on this paper'));
  assert.ok(!html.includes('ar-group'));
});

test('a finished check with nothing to list says so', () => {
  const html = resultPanelHtml({ ...FIX.not_run, state: 'done', groups: [], notes: [] });
  assert.ok(html.includes('Nothing to list'));
});

test('a missing result does not throw', () => {
  assert.ok(resultPanelHtml(null).includes('could not be loaded'));
});
