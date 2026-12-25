import { test } from 'node:test';
import assert from 'node:assert/strict';
import { citeTexModel } from '../../research_companion/lab/static/js/citeTexHelpers.js';

test('nothing given gives nothing', () => {
  assert.equal(citeTexModel(null).headline, '');
});

test('no \\cite found is neutral and says nothing was looked up', () => {
  const m = citeTexModel({ cited: 0, checked: false, bib_given: true });
  assert.equal(m.tone, 'neutral');
  assert.match(m.headline, /No \\cite was found/);
  assert.match(m.lines[0], /Nothing was looked up/);
});

test('keys that were not looked up are never shown as a pass', () => {
  const m = citeTexModel({ cited: 3, checked: false, bib_given: false,
    reason: 'No .bib text was given, so the keys were listed but not looked up.' });
  assert.equal(m.tone, 'neutral');
  assert.equal(m.headline, '3 keys cited. Not looked up.');
  assert.match(m.lines[0], /No \.bib text was given/);
});

test('every key resolved is ok, with both denominators', () => {
  const m = citeTexModel({ cited: 2, checked: true, resolved: 2, missing: [], bib_entries: 5,
    unused: ['a', 'b', 'c'], duplicates: [] });
  assert.equal(m.tone, 'ok');
  assert.equal(m.headline, 'All 2 keys cited have an entry in the .bib.');
  assert.equal(m.lines[0], '3 of 5 .bib entries are never cited.');
  assert.match(m.lines.at(-1), /Only the keys were compared/);
});

test('a missing key fails and is listed', () => {
  const m = citeTexModel({ cited: 4, checked: true, resolved: 3, missing: ['smith2020'], bib_entries: 3,
    unused: [], duplicates: ['dup'] });
  assert.equal(m.tone, 'fail');
  assert.equal(m.headline, '1 of 4 keys cited has no entry in the .bib.');
  assert.deepEqual(m.missing, ['smith2020']);
  assert.equal(m.lines[0], 'All 3 .bib entries are cited.');
  assert.match(m.lines[1], /1 key appear more than once/);
});

test('\\nocite{*} means no entry is called unused', () => {
  const m = citeTexModel({ cited: 1, checked: true, resolved: 1, missing: [], bib_entries: 9,
    unused: [], nocite_all: true });
  assert.match(m.lines[0], /\\nocite\{\*\}, so all 9 entries/);
});
