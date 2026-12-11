import { test } from 'node:test';
import assert from 'node:assert/strict';
import {
  gapThemeRowModel,
  sortGapThemes,
  filterGapThemes,
} from '../../research_companion/lab/static/js/gapHelpers.js';

// ---------------------------------------------------------------------------
// gapThemeRowModel
// ---------------------------------------------------------------------------

test('gapThemeRowModel: maps a full theme to a display row', () => {
  const theme = {
    theme_id: 'theme_abc',
    title: 'Scaling limitations',
    bullet: 'Scaling to large datasets remains unaddressed.',
    fws_type: 'method',
    type: 'limitation',
    citations: [{ paper_id: 'arxiv:2001.00001', title: 'Paper A', year: 2020 }],
    status: 'open',
    frequency: 1,
    recency: 2020,
    score: 3.0,
    gap_ids: ['gap_x'],
  };
  const row = gapThemeRowModel(theme, []);
  assert.equal(row.id, 'theme_abc');
  assert.equal(row.title, 'Scaling limitations');
  assert.equal(row.bullet, 'Scaling to large datasets remains unaddressed.');
  assert.equal(row.typeLabel, 'Limitation');
  assert.equal(row.typeKey, 'limitation');
  assert.equal(row.fwsLabel, 'Method');
  assert.equal(row.fwsKey, 'method');
  assert.equal(row.statusLabel, 'Open');
  assert.equal(row.statusKey, 'open');
  assert.equal(row.citations.length, 1);
  assert.equal(row.citations[0].paperId, 'arxiv:2001.00001');
  assert.equal(row.citations[0].title, 'Paper A');
  assert.equal(row.citations[0].year, 2020);
  assert.equal(row.frequency, 1);
  assert.equal(row.recency, 2020);
  assert.equal(row.score, 3.0);
  assert.equal(row.addressedByDraft, false);
});

test('gapThemeRowModel: future_work type and partial/addressed status labels', () => {
  const base = {
    theme_id: 't', title: 'T', bullet: 'B', fws_type: 'evaluation',
    type: 'future_work', citations: [], frequency: 0, recency: null, score: 0, gap_ids: [],
  };
  assert.equal(gapThemeRowModel({ ...base, status: 'open' }, []).statusLabel, 'Open');
  assert.equal(gapThemeRowModel({ ...base, status: 'partial' }, []).statusLabel, 'Partially addressed');
  assert.equal(gapThemeRowModel({ ...base, status: 'addressed' }, []).statusLabel, 'Addressed');
  assert.equal(gapThemeRowModel(base, []).typeLabel, 'Future work');
  assert.equal(gapThemeRowModel(base, []).fwsLabel, 'Evaluation');
});

test('gapThemeRowModel: addressedByDraft true when a member gap_id is in draftAddresses', () => {
  const theme = {
    theme_id: 't', title: 'T', bullet: 'B', fws_type: 'other', type: 'limitation',
    citations: [], status: 'open', frequency: 1, recency: 2020, score: 1,
    gap_ids: ['gap_x', 'gap_y'],
  };
  assert.equal(gapThemeRowModel(theme, ['gap_y']).addressedByDraft, true);
  assert.equal(gapThemeRowModel(theme, ['gap_z']).addressedByDraft, false);
  assert.equal(gapThemeRowModel(theme, []).addressedByDraft, false);
  assert.equal(gapThemeRowModel(theme, null).addressedByDraft, false);
  assert.equal(gapThemeRowModel(theme, undefined).addressedByDraft, false);
});

test('gapThemeRowModel: never throws on missing/partial fields (safe defaults)', () => {
  assert.doesNotThrow(() => gapThemeRowModel({}, undefined));
  assert.doesNotThrow(() => gapThemeRowModel(null, undefined));
  assert.doesNotThrow(() => gapThemeRowModel(undefined, undefined));
  const row = gapThemeRowModel({}, undefined);
  assert.equal(row.id, '');
  assert.equal(row.title, 'Untitled theme');
  assert.equal(row.bullet, '');
  assert.deepEqual(row.citations, []);
  assert.equal(row.frequency, 0);
  assert.equal(row.recency, null);
  assert.equal(row.score, 0);
  assert.equal(row.addressedByDraft, false);
});

test('gapThemeRowModel: unknown status/fws_type/type default safely', () => {
  const row = gapThemeRowModel({
    theme_id: 't', title: 'T', bullet: 'B', fws_type: 'not_real',
    type: 'not_real', status: 'not_real', citations: [], frequency: 0,
    recency: null, score: 0, gap_ids: [],
  }, []);
  assert.equal(row.statusKey, 'open');
  assert.equal(row.statusLabel, 'Open');
  assert.equal(row.fwsKey, 'other');
  assert.equal(row.fwsLabel, 'Other');
  assert.equal(row.typeKey, 'limitation');
  assert.equal(row.typeLabel, 'Limitation');
});

test('gapThemeRowModel: derives frequency from citations length when frequency missing', () => {
  const row = gapThemeRowModel({
    theme_id: 't', title: 'T', bullet: 'B', fws_type: 'other', type: 'limitation',
    citations: [{ paper_id: 'a', title: 'A', year: 2020 }, { paper_id: 'b', title: 'B', year: 2021 }],
    status: 'open', recency: 2021, score: 1, gap_ids: [],
  }, []);
  assert.equal(row.frequency, 2);
});

// ---------------------------------------------------------------------------
// sortGapThemes
// ---------------------------------------------------------------------------

function _row(overrides) {
  return { id: 'x', title: 'X', bullet: '', typeLabel: 'Limitation', typeKey: 'limitation',
    fwsLabel: 'Other', fwsKey: 'other', statusLabel: 'Open', statusKey: 'open',
    citations: [], frequency: 1, recency: 2020, score: 1, addressedByDraft: false, ...overrides };
}

test('sortGapThemes: sorts by score descending by default direction', () => {
  const rows = [_row({ id: 'low', score: 1 }), _row({ id: 'high', score: 5 })];
  const sorted = sortGapThemes(rows, 'score', 'desc');
  assert.deepEqual(sorted.map(r => r.id), ['high', 'low']);
});

test('sortGapThemes: ascending direction reverses order', () => {
  const rows = [_row({ id: 'low', score: 1 }), _row({ id: 'high', score: 5 })];
  const sorted = sortGapThemes(rows, 'score', 'asc');
  assert.deepEqual(sorted.map(r => r.id), ['low', 'high']);
});

test('sortGapThemes: sorts by recency, nulls last regardless of direction', () => {
  const rows = [_row({ id: 'no_year', recency: null }), _row({ id: '2020', recency: 2020 }), _row({ id: '2023', recency: 2023 })];
  const desc = sortGapThemes(rows, 'recency', 'desc');
  assert.deepEqual(desc.map(r => r.id), ['2023', '2020', 'no_year']);
  const asc = sortGapThemes(rows, 'recency', 'asc');
  assert.deepEqual(asc.map(r => r.id), ['2020', '2023', 'no_year']);
});

test('sortGapThemes: sorts by frequency', () => {
  const rows = [_row({ id: 'a', frequency: 1 }), _row({ id: 'b', frequency: 3 })];
  assert.deepEqual(sortGapThemes(rows, 'frequency', 'desc').map(r => r.id), ['b', 'a']);
});

test('sortGapThemes: sorts by title case-insensitively', () => {
  const rows = [_row({ id: 'z', title: 'zebra' }), _row({ id: 'a', title: 'Apple' })];
  assert.deepEqual(sortGapThemes(rows, 'title', 'asc').map(r => r.id), ['a', 'z']);
});

test('sortGapThemes: stable for equal scores', () => {
  const rows = [_row({ id: 'a', score: 1 }), _row({ id: 'b', score: 1 }), _row({ id: 'c', score: 1 })];
  assert.deepEqual(sortGapThemes(rows, 'score', 'desc').map(r => r.id), ['a', 'b', 'c']);
});

test('sortGapThemes: never mutates input, handles non-array input', () => {
  const rows = [_row({ id: 'a' })];
  const copy = [...rows];
  sortGapThemes(rows, 'score', 'desc');
  assert.deepEqual(rows, copy);
  assert.deepEqual(sortGapThemes(null, 'score', 'desc'), []);
  assert.deepEqual(sortGapThemes(undefined, 'score', 'desc'), []);
});

// ---------------------------------------------------------------------------
// filterGapThemes
// ---------------------------------------------------------------------------

test('filterGapThemes: filters by type', () => {
  const rows = [_row({ id: 'lim', typeKey: 'limitation' }), _row({ id: 'fw', typeKey: 'future_work' })];
  assert.deepEqual(filterGapThemes(rows, { type: 'limitation' }).map(r => r.id), ['lim']);
});

test('filterGapThemes: filters by status', () => {
  const rows = [_row({ id: 'open', statusKey: 'open' }), _row({ id: 'closed', statusKey: 'addressed' })];
  assert.deepEqual(filterGapThemes(rows, { status: 'addressed' }).map(r => r.id), ['closed']);
});

test('filterGapThemes: combines type and status filters', () => {
  const rows = [
    _row({ id: 'a', typeKey: 'limitation', statusKey: 'open' }),
    _row({ id: 'b', typeKey: 'limitation', statusKey: 'addressed' }),
    _row({ id: 'c', typeKey: 'future_work', statusKey: 'open' }),
  ];
  assert.deepEqual(
    filterGapThemes(rows, { type: 'limitation', status: 'open' }).map(r => r.id),
    ['a'],
  );
});

test("filterGapThemes: 'all' or missing filter means no filtering on that dimension", () => {
  const rows = [_row({ id: 'a' }), _row({ id: 'b' })];
  assert.equal(filterGapThemes(rows, { type: 'all', status: 'all' }).length, 2);
  assert.equal(filterGapThemes(rows, {}).length, 2);
  assert.equal(filterGapThemes(rows, null).length, 2);
});

test('filterGapThemes: never mutates input, handles non-array input', () => {
  assert.deepEqual(filterGapThemes(null, {}), []);
  assert.deepEqual(filterGapThemes(undefined, {}), []);
});

// ---- resolutionCoverageLine ----

test('resolutionCoverageLine states how many gaps were really compared', async () => {
  const { resolutionCoverageLine } = await import(
    '../../research_companion/lab/static/js/gapHelpers.js');
  const line = resolutionCoverageLine({ judged: 3, no_candidates: 2, no_similar: 1, failed: 0 });
  assert.equal(line.text,
    '3 of 6 gaps were compared with later papers in your library; '
    + '2 had no later paper to compare with, 1 had no similar later work.');
  assert.equal(line.tone, 'muted');
});

test('resolutionCoverageLine flags failed checks and nothing-to-say cases', async () => {
  const { resolutionCoverageLine } = await import(
    '../../research_companion/lab/static/js/gapHelpers.js');
  const failed = resolutionCoverageLine({ judged: 0, failed: 2, not_run: 1, unknown: 1 });
  assert.equal(failed.tone, 'warn');
  assert.match(failed.text, /^0 of 4 gaps/);
  // "unknown" used to be added into "not compared". It is a result saved
  // before the reason was kept, so whether a comparison was made is not known.
  assert.match(failed.text, /1 were not compared/);
  assert.match(failed.text, /for 1 it was not recorded whether a comparison was made \(Refresh to recount\)/);
  assert.match(failed.text, /2 could not be checked \(try Refresh\)/);
  assert.equal(resolutionCoverageLine(null), null);
  assert.equal(resolutionCoverageLine({}), null);
  assert.equal(resolutionCoverageLine({ judged: 'x' }), null);
});

// --- what is behind a theme ---------------------------------------------------------
//
// Shapes are GET /api/gaps: `themes[].gap_ids` and `papers[].gaps[]`.

const _PAPERS = [
  { paper_id: 'arxiv:1', title: 'Looped Models', year: 2025, gaps: [
    { gap_id: 'g1', statement: 'Halting is not learned.', kind: 'limitation',
      evidence: { quote: 'we do not learn when to halt', verified: true },
      resolution: { status: 'partially', resolved_by: 'arxiv:2', rationale: 'A later paper adds a halting head.',
                    evidence: { quote: 'a learned halting head', verified: false }, check: 'judged' } },
    { gap_id: 'g2', statement: 'Only small models were tested.', kind: 'limitation',
      evidence: { quote: '', verified: false }, resolution: { status: 'open' } },
  ] },
  { paper_id: 'arxiv:2', title: 'Halting Heads', year: 2026, gaps: [
    { gap_id: 'g3', statement: 'No theory.', kind: 'future_work',
      evidence: { quote: 'theory is left to future work', verified: true },
      resolution: { status: 'open', rationale: 'Nothing later covers this.' } },
  ] },
];

test('themeMembers lists each paper statement with its quote and how it was decided', async () => {
  const { themeMembers } = await import('../../research_companion/lab/static/js/gapHelpers.js');
  const members = themeMembers({ gap_ids: ['g1', 'g2'] }, _PAPERS);
  assert.equal(members.length, 2);
  assert.deepEqual(members[0], {
    gapId: 'g1', paperId: 'arxiv:1', paperTitle: 'Looped Models', year: 2025,
    statement: 'Halting is not learned.', quote: 'we do not learn when to halt', quoteVerified: true,
    statusKey: 'partial', statusLabel: 'Partially addressed',
    checkLabel: 'Compared with later papers in your library',
    rationale: 'A later paper adds a halting head.', resolvedByTitle: 'Halting Heads',
    resolutionQuote: 'a learned halting head', resolutionQuoteVerified: false,
  });
});

test('themeMembers says a gap that was never compared was not compared', async () => {
  const { themeMembers } = await import('../../research_companion/lab/static/js/gapHelpers.js');
  const [, placeholder] = themeMembers({ gap_ids: ['g1', 'g2'] }, _PAPERS);
  assert.equal(placeholder.statusLabel, 'Open');
  assert.equal(placeholder.checkLabel, 'Not compared yet');
  assert.equal(placeholder.quote, '');
  assert.equal(placeholder.quoteVerified, false);
});

test('themeMembers does not claim a comparison for an old open result', async () => {
  const { themeMembers } = await import('../../research_companion/lab/static/js/gapHelpers.js');
  const [old] = themeMembers({ gap_ids: ['g3'] }, _PAPERS);
  assert.equal(old.checkLabel, 'Not recorded whether a comparison was made');
});

test('themeMembers words every reason the server can give', async () => {
  const { themeMembers } = await import('../../research_companion/lab/static/js/gapHelpers.js');
  const label = (check) => themeMembers({ gap_ids: ['x'] }, [{ paper_id: 'p', title: 'P', gaps: [
    { gap_id: 'x', statement: 's', resolution: { status: 'open', check, rationale: 'r' } }] }])[0].checkLabel;
  assert.equal(label('no_candidates'), 'No later paper in your library to compare with');
  assert.equal(label('no_similar'), 'Later papers exist, but none came close');
  assert.equal(label('failed'), 'The comparison failed (try Refresh)');
  assert.equal(label('not_run'), 'Not compared yet');
});

test('themeMembers skips ids it cannot find and survives missing input', async () => {
  const { themeMembers } = await import('../../research_companion/lab/static/js/gapHelpers.js');
  assert.equal(themeMembers({ gap_ids: ['gone', 'g3'] }, _PAPERS).length, 1);
  assert.deepEqual(themeMembers(null, null), []);
  assert.deepEqual(themeMembers({}, _PAPERS), []);
});
