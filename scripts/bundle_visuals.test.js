'use strict';
const test = require('node:test');
const assert = require('node:assert');
const BV = require('./bundle_visuals.js');

const P = (id, x) => ({ id, x, y: 0, z: 0 });
const link = (es, extra = {}) => ({ source: P('a', 0), target: P('b', 60), kind: 'network_flow', es, ...extra });
const segs = r => r.colors.length / 6;

test('pattern encodes evidence class: unclassified/dashed/dotted draw several short segments, solid draws one', () => {
  const n = p => segs(BV.buildEdgeBuffers([link({ layer: 'observed', pattern: p, color: '#ff0000' })], {}));
  assert.strictEqual(n('solid'), 1);
  assert.ok(n('dashed') > 1 && n('dotted') > n('dashed') && n('unclassified') > 1);
  assert.notDeepStrictEqual(BV.PATTERNS.unclassified, BV.PATTERNS.dashed);                    // unclassified is not drawn like any classified pattern
  for (const k of ['solid', 'dashed', 'dotted', 'hashed']) assert.notDeepStrictEqual(BV.PATTERNS.unclassified, BV.PATTERNS[k]);
});

test('colour channel: protocol colour is used, and turning protocol colours off falls back to the kind colour', () => {
  const l = link({ layer: 'observed', pattern: 'solid', color: '#ff0000' });
  assert.deepStrictEqual(BV.buildEdgeBuffers([l], { network_flow: '#0000ff' }).colors.slice(0, 3), [1, 0, 0]);
  assert.deepStrictEqual(BV.buildEdgeBuffers([l], { network_flow: '#0000ff' }, { protocolColours: false }).colors.slice(0, 3), [0, 0, 1]);
});

test('width channel: more passes draw more segments; magnitude off draws one pass', () => {
  const wide = link({ layer: 'observed', pattern: 'solid', color: '#fff', passes: 3 });
  assert.strictEqual(segs(BV.buildEdgeBuffers([wide], {})), 3);
  assert.strictEqual(segs(BV.buildEdgeBuffers([wide], {}, { magnitude: false })), 1);
});

test('arrows: drawn only with a recorded arrow, in the operational-direction colour, and toggled by the layer', () => {
  const es = { layer: 'unclassified', pattern: 'solid', color: '#00ff00', arrow: { from: 'a', to: 'b', color: '#ff0000', scale: 1 } };
  const withArrow = BV.buildEdgeBuffers([link(es)], {});
  assert.strictEqual(segs(withArrow), 3);                                             // 1 line + 2 arrowhead wings
  assert.deepStrictEqual(withArrow.colors.slice(-3), [1, 0, 0]);                     // arrow colour is not the protocol colour
  assert.deepStrictEqual(withArrow.colors.slice(0, 3), [0, 1, 0]);
  assert.strictEqual(segs(BV.buildEdgeBuffers([link(es)], {}, { arrows: false })), 1);
  const city = { layer: 'city', pattern: 'dashed', color: null, arrow: null };
  assert.strictEqual(segs(BV.buildEdgeBuffers([link(city)], {}, { arrows: true })), BV.PATTERNS.dashed.length);
});

test('arrowhead points from the recorded source to the destination regardless of link order', () => {
  const es = { layer: 'observed', pattern: 'solid', color: '#fff', arrow: { from: 'b', to: 'a', color: '#fff', scale: 1 } };
  const r = BV.buildEdgeBuffers([link(es)], {});
  const tipX = r.positions[6];                                                          // first arrow segment starts at the tip
  assert.ok(tipX < 30, 'tip should sit nearer a (x=0) when the arrow runs b → a, got ' + tipX);
});

test('layer toggles hide edges by layer, keep ranges aligned with links, and a hidden edge has an empty range', () => {
  const links = [link({ layer: 'observed', pattern: 'solid' }), link({ layer: 'unclassified', pattern: 'solid' }), link({ layer: 'city', pattern: 'solid' }), link({ layer: 'inferred', pattern: 'solid' })];
  const r = BV.buildEdgeBuffers(links, {}, { unclassified: false, city: false });
  assert.deepStrictEqual(r.ranges.map(x => x.count > 0), [true, false, false, true]);
  assert.strictEqual(r.ranges.length, links.length);
  assert.strictEqual(r.ranges.reduce((s, x) => s + x.count, 0), r.colors.length);
  r.ranges.forEach((x, i) => { if (i) assert.strictEqual(x.start, r.ranges[i - 1].start + r.ranges[i - 1].count); });
});

test('links with non-finite coordinates are skipped without shifting later ranges', () => {
  const bad = { source: { id: 'a', x: NaN, y: 0, z: 0 }, target: P('b', 1), kind: 'k', es: { layer: 'observed', pattern: 'solid' } };
  const r = BV.buildEdgeBuffers([bad, link({ layer: 'observed', pattern: 'solid' })], {});
  assert.strictEqual(r.ranges[0].count, 0); assert.strictEqual(r.ranges[1].count, 6);
});

test('a link with no style record (older bundle data) is drawn as one solid observed-layer line in its kind colour', () => {
  const r = BV.buildEdgeBuffers([{ source: P('a', 0), target: P('b', 9), kind: 'k' }], { k: '#00ff00' });
  assert.strictEqual(segs(r), 1); assert.deepStrictEqual(r.colors.slice(0, 3), [0, 1, 0]);
});

test('explorer isolation: only links with both endpoints in the node set are drawn; ranges stay aligned', () => {
  const links = [link({ layer: 'observed', pattern: 'solid' }), { source: P('a', 0), target: P('c', 9), kind: 'k', es: { layer: 'observed', pattern: 'solid' } }];
  const r = BV.buildEdgeBuffers(links, {}, { nodeSet: { a: 1, b: 1 } });
  assert.deepStrictEqual(r.ranges.map(x => x.count > 0), [true, false]);
  assert.strictEqual(r.ranges.length, 2);
  assert.deepStrictEqual(BV.buildEdgeBuffers(links, {}, { nodeSet: null }).ranges.map(x => x.count > 0), [true, true]);
});

test('replay: edges listed as hidden by id are not drawn, others are; links without an id are never hidden', () => {
  const es = { layer: 'observed', pattern: 'solid', color: '#fff' };
  const links = [link(es, { eid: 'e1' }), link(es, { eid: 'e2' }), link(es)];
  assert.deepStrictEqual(BV.buildEdgeBuffers(links, {}, { edgeHidden: { e1: 1 } }).ranges.map(x => x.count > 0), [false, true, true]);
  assert.deepStrictEqual(BV.buildEdgeBuffers(links, {}, { edgeHidden: null }).ranges.map(x => x.count > 0), [true, true, true]);
});
