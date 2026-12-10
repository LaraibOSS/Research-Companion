/**
 * mapping.test.mjs — Table-driven tests for graph/mapping.js.
 * Run from repo root: node --test tests/js/
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import path from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const repoRoot = path.resolve(__dirname, '..', '..');
const { KIND_COLORS, KIND_SHAPES, KIND_SIZES, nodeToVis, edgeToVis, entityProvenanceLabel } = await import(
  pathToFileURL(path.join(repoRoot, 'research_companion', 'lab', 'static', 'js', 'graph', 'mapping.js')).href
);

// --- KIND_COLORS (premium desaturated palette) ---
const expectedColors = {
  paper:   '#6c8cff',
  concept: '#3fb6a8',
  method:  '#d9a13d',
  dataset: '#a78bfa',
  claim:   '#7d8590',
  result:  '#e5697f',
};

for (const [kind, color] of Object.entries(expectedColors)) {
  test(`KIND_COLORS.${kind} === ${color}`, () => {
    assert.equal(KIND_COLORS[kind], color);
  });
}

// --- KIND_SHAPES: papers are cards, all entities are dots ---
test('KIND_SHAPES.paper === box', () => {
  assert.equal(KIND_SHAPES.paper, 'box');
});

for (const kind of ['concept', 'method', 'dataset', 'claim', 'result']) {
  test(`KIND_SHAPES.${kind} === dot`, () => {
    assert.equal(KIND_SHAPES[kind], 'dot');
  });
}

// --- KIND_SIZES: entities differentiated by size ---
test('KIND_SIZES orders concept >= method/dataset > result > claim', () => {
  assert.ok(KIND_SIZES.concept >= KIND_SIZES.method);
  assert.ok(KIND_SIZES.method > KIND_SIZES.claim);
  assert.ok(KIND_SIZES.result > KIND_SIZES.claim);
});

// --- nodeToVis ---
test('nodeToVis maps paper node correctly', () => {
  const node = { id: 'p1', kind: 'paper', label: 'My Paper', attrs: {} };
  const vis = nodeToVis(node);
  assert.equal(vis.id, 'p1');
  assert.equal(vis.label, 'My Paper');
  assert.equal(vis.color, '#6c8cff');
  assert.equal(vis.shape, 'box');
  assert.equal(vis.font.color, '#e6edf3');
});

test('nodeToVis paper with strength gets a band-colored border', () => {
  const node = { id: 'p2', kind: 'paper', label: 'Strong Paper', attrs: {},
                 strength: { band: 'strong', color: '#3fb950' } };
  const vis = nodeToVis(node);
  assert.equal(vis.color.background, '#6c8cff');
  assert.equal(vis.color.border, '#3fb950');
  assert.equal(vis.borderWidth, 2);
});

test('nodeToVis maps concept node correctly', () => {
  const node = { id: 'c1', kind: 'concept', label: 'Neural Network', attrs: {} };
  const vis = nodeToVis(node);
  assert.equal(vis.color, '#3fb6a8');
  assert.equal(vis.shape, 'dot');
  assert.equal(vis.size, KIND_SIZES.concept);
  assert.equal(vis.font.color, '#9aa4b2');
});

test('nodeToVis truncates long entity labels but keeps full text in title', () => {
  const long = 'A very long claim label that keeps going well past the truncation threshold for dots';
  const vis = nodeToVis({ id: 'cl1', kind: 'claim', label: long, attrs: {} });
  assert.ok(vis.label.length <= 42);
  assert.ok(vis.label.endsWith('…'));
  assert.equal(vis.title, long);
});

test('nodeToVis uses fallback for unknown kind', () => {
  const node = { id: 'x1', kind: 'unknown_kind', label: 'X', attrs: {} };
  const vis = nodeToVis(node);
  assert.ok(vis.color, 'should have a color fallback');
  assert.ok(vis.shape, 'should have a shape fallback');
});

test('nodeToVis preserves id and label', () => {
  const node = { id: 'my-id', kind: 'result', label: 'My Result', attrs: {} };
  const vis = nodeToVis(node);
  assert.equal(vis.id, 'my-id');
  assert.equal(vis.label, 'My Result');
});

// --- entityProvenanceLabel ---
test('entityProvenanceLabel resolves titles from the papers map, ids otherwise', () => {
  const papersMap = new Map([['p1', { title: 'First Paper' }]]);
  const node = { kind: 'concept', paper_count: 2, papers: ['p1', 'p2'] };
  const prov = entityProvenanceLabel(node, papersMap);
  assert.equal(prov.count, 2);
  assert.equal(prov.label, 'Appears in 2 papers');
  assert.deepEqual(prov.items, ['First Paper', 'p2']);
});

test('entityProvenanceLabel uses singular for one paper', () => {
  const node = { kind: 'method', paper_count: 1, papers: ['p1'] };
  const prov = entityProvenanceLabel(node, new Map());
  assert.equal(prov.label, 'Appears in 1 paper');
  assert.deepEqual(prov.items, ['p1']);
});

test('entityProvenanceLabel returns null for paper nodes and missing provenance', () => {
  assert.equal(entityProvenanceLabel({ kind: 'paper', paper_count: 3, papers: ['a'] }), null);
  assert.equal(entityProvenanceLabel({ kind: 'concept' }), null);
  assert.equal(entityProvenanceLabel(null), null);
});

test('entityProvenanceLabel tolerates a missing/invalid papers map', () => {
  const node = { kind: 'dataset', paper_count: 1, papers: ['p9'] };
  assert.deepEqual(entityProvenanceLabel(node).items, ['p9']);
  assert.deepEqual(entityProvenanceLabel(node, {}).items, ['p9']);
});

// --- edgeToVis: quiet edges, no always-on labels ---
test('edgeToVis maps edge with relation on title, never a text label', () => {
  const edge = { from: 'p1', to: 'c1', relation: 'contains', weight: 2 };
  const vis = edgeToVis(edge);
  assert.equal(vis.from, 'p1');
  assert.equal(vis.to, 'c1');
  // The hover text is in plain words; the raw relation stays on the edge.
  assert.equal(vis.title, 'mentions');
  assert.equal(vis.relation, 'contains');
  assert.equal(vis.label, undefined);
});

test('edgeToVis dashes co_mentioned edges only', () => {
  assert.deepEqual(edgeToVis({ from: 'a', to: 'b', relation: 'co_mentioned' }).dashes, [4, 4]);
  assert.equal(edgeToVis({ from: 'a', to: 'b', relation: 'contains' }).dashes, false);
});

test('edgeToVis handles missing relation gracefully', () => {
  const edge = { from: 'a', to: 'b' };
  const vis = edgeToVis(edge);
  assert.equal(vis.from, 'a');
  assert.equal(vis.to, 'b');
  assert.equal(vis.title, '');
});

// --- links between papers, and near-duplicate names ---------------------------------
//
// These shapes are what graph.serialize_graph sends for the three link types.

const { LINK_STYLES, LINK_LEGEND, edgeDetail, relationWords } = await import(
  '../../research_companion/lab/static/js/graph/mapping.js'
);

test('a citation is drawn from the citing paper, whichever way round it was stored', () => {
  const stored = { from: 'arxiv:cited', to: 'local:draft', relation: 'cites', citing: 'local:draft' };
  const vis = edgeToVis(stored);
  assert.equal(vis.from, 'local:draft');
  assert.equal(vis.to, 'arxiv:cited');
  assert.equal(vis.arrows.to.enabled, true);
  const asIs = edgeToVis({ from: 'local:draft', to: 'arxiv:cited', relation: 'cites', citing: 'local:draft' });
  assert.equal(asIs.from, 'local:draft');
});

test('a citation with no stance is drawn in the citation colour, not the grey of a mention', () => {
  const vis = edgeToVis({ from: 'a', to: 'b', relation: 'cites', citing: 'a' });
  assert.equal(vis.color.color, LINK_STYLES.cites.color);
  const mention = edgeToVis({ from: 'a', to: 'concept::x', relation: 'contains' });
  assert.notEqual(mention.color.color, LINK_STYLES.cites.color);
});

test('a link with no direction has no arrowhead', () => {
  for (const relation of ['shares', 'similar_name', 'co_mentioned']) {
    assert.equal(edgeToVis({ from: 'a', to: 'b', relation }).arrows.to.enabled, false, relation);
  }
  assert.equal(edgeToVis({ from: 'a', to: 'b', relation: 'contains' }).arrows.to.enabled, true);
});

test('a shared-entity link is dashed, carries the names, and says how many on hover', () => {
  const vis = edgeToVis({ from: 'a', to: 'b', relation: 'shares', weight: 3,
                          shared: ['GSM8K', 'MMLU'], shared_count: 3 });
  assert.deepEqual(vis.dashes, LINK_STYLES.shares.dashes);
  assert.deepEqual(vis.shared, ['GSM8K', 'MMLU']);
  assert.equal(vis.sharedCount, 3);
  assert.equal(vis.title, '2 in common');
});

test('a similarity score does not thicken the line', () => {
  const vis = edgeToVis({ from: 'a', to: 'b', relation: 'similar_name', weight: 0.67 });
  assert.equal(vis.width, LINK_STYLES.similar_name.width);
});

test('every legend row has a style to draw it with', () => {
  for (const row of LINK_LEGEND) assert.ok(LINK_STYLES[row.relation], row.relation);
});

test('a clicked citation is described with names, not ids', () => {
  const vis = edgeToVis({ from: 'local:draft', to: 'arxiv:1603.08983', relation: 'cites',
                          citing: 'local:draft', matched_by: 'arxiv_id', polarity: 'based_on' });
  const names = { 'local:draft': 'My Draft', 'arxiv:1603.08983': 'Adaptive Computation Time' };
  const d = edgeDetail(vis, (id) => names[id]);
  assert.equal(d.sentence, 'My Draft cites Adaptive Computation Time');
  assert.deepEqual(d.rows, [
    { key: 'stance', val: 'based on' },
    { key: 'found by', val: 'the arXiv id in its reference list' },
  ]);
  assert.equal(d.note, '');
});

test('a clicked shared-entity link lists what is shared and says it is not a citation', () => {
  const vis = edgeToVis({ from: 'a', to: 'b', relation: 'shares',
                          shared: ['GSM8K', 'MMLU'], shared_count: 5 });
  const d = edgeDetail(vis, () => '');
  assert.deepEqual(d.shared, ['GSM8K', 'MMLU']);
  assert.equal(d.sharedMore, 3);
  assert.match(d.note, /does not mean either paper cites the other/);
  assert.equal(d.sentence, 'a shares entities with b');
});

test('a clicked similar-name link says the two were not merged', () => {
  const d = edgeDetail(edgeToVis({ from: 'concept::x', to: 'method::x', relation: 'similar_name' }),
                       (id) => (id === 'concept::x' ? 'CoTFormer' : 'cotformer'));
  assert.equal(d.sentence, 'CoTFormer has a similar name to cotformer');
  assert.match(d.note, /not merged/);
});

test('a relation with no wording of its own is shown without underscores', () => {
  assert.equal(relationWords('contains'), 'mentions');
  assert.equal(relationWords('some_new_relation'), 'some new relation');
  assert.equal(edgeDetail(null, null).badge, 'link');
});
