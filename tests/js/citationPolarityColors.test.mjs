// tests/js/citationPolarityColors.test.mjs
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { edgeToVis, CITATION_POLARITY_COLORS, LINK_STYLES } from '../../research_companion/lab/static/js/graph/mapping.js';

test('cites edge colored by polarity', () => {
  const vis = edgeToVis({ from: 'a', to: 'b', relation: 'cites', polarity: 'contrast' });
  assert.equal(vis.color.color, CITATION_POLARITY_COLORS.contrast);
});

// This used to pin the faint grey of a paper-to-entity line. Citations are now
// read from reference lists, so most have no stance, and in that grey the
// links between papers could not be told from the hundreds of mention lines.
test('untyped cites uses the citation color, not a stance color', () => {
  const vis = edgeToVis({ from: 'a', to: 'b', relation: 'cites' });
  assert.equal(vis.color.color, LINK_STYLES.cites.color);
  assert.ok(!Object.values(CITATION_POLARITY_COLORS).includes(vis.color.color));
});

test('all five polarities have colors', () => {
  for (const p of ['based_on', 'support', 'contrast', 'refutation', 'mention']) {
    assert.ok(CITATION_POLARITY_COLORS[p]);
  }
});
