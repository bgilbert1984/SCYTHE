'use strict';
const test = require('node:test');
const assert = require('node:assert');
const T = require('./bundle_timeline.js');

const N = (id, created, extra = {}) => ({ id, kind: 'network_host', created_at: created, ...extra });
const E = (id, a, b, ts, extra = {}) => ({ id, kind: 'network_flow', nodes: [a, b], timestamp: ts, ...extra });
const nodes = [N('a', 100), N('b', 100), N('c', 200), N('d', 300), N('u', undefined), { id: 'city:x', kind: 'geographic_city_context' }];
const edges = [E('e1', 'a', 'b', 110), E('e2', 'b', 'c', 210), E('e3', 'c', 'd', 310), E('e4', 'a', 'u', undefined),
  { id: 'm1', kind: 'geoip_city_membership', nodes: ['a', 'city:x'] }, { id: 'm2', kind: 'geoip_city_membership', nodes: ['d', 'city:x'] }];

test('times: seconds and milliseconds both read; zero, text, booleans and absent are "no time", never zero', () => {
  assert.strictEqual(T.toMs(1796804219.5), 1796804219500); assert.strictEqual(T.toMs(1796804219500), 1796804219500);
  for (const v of [0, -1, '', 'x', null, undefined, true, NaN]) assert.strictEqual(T.toMs(v), null);
  assert.deepStrictEqual(T.edgeTime({ metadata: { observed_at: 5 } }), { t: 5000, basis: 'metadata.observed_at' });
  assert.deepStrictEqual(T.nodeTime({ created_at: 7 }), { t: 7000, basis: 'created_at' });
});

test('cumulative replay: an edge appears at its recorded time and never before; endpoints come with it', () => {
  const idx = T.index(nodes, edges);
  const s = (t, o) => T.stateAt(idx, t * 1000, o);
  let st = s(50, { includeUntimed: false });
  assert.deepStrictEqual(Object.keys(st.nodeSet), []); assert.strictEqual(st.counts.edgesVisible, 0);
  st = s(150, { includeUntimed: false });
  assert.deepStrictEqual(Object.keys(st.nodeSet).sort(), ['a', 'b', 'city:x']);          // a, b recorded at 100; city follows host a
  assert.strictEqual(st.counts.edgesVisible, 1); assert.ok(st.edgeHidden.e2 && st.edgeHidden.e3 && st.edgeHidden.m2 && !st.edgeHidden.m1);
  st = s(250, { includeUntimed: false }); assert.deepStrictEqual(Object.keys(st.nodeSet).sort(), ['a', 'b', 'c', 'city:x']); assert.strictEqual(st.counts.edgesVisible, 2);
  st = s(1000, { includeUntimed: false }); assert.strictEqual(st.counts.edgesVisible, 3); assert.ok(!st.edgeHidden.m2); assert.strictEqual(st.counts.derivedVisible, 1);
});

test('untimed entries are counted and shown or hidden as a whole, never given a time', () => {
  const idx = T.index(nodes, edges);
  const on = T.stateAt(idx, 50000, { includeUntimed: true }), off = T.stateAt(idx, 50000, { includeUntimed: false });
  assert.strictEqual(on.counts.untimedEdges, 1); assert.strictEqual(on.counts.untimedNodes, 1);
  assert.ok(on.nodeSet.u && on.nodeSet.a);                           // e4 is untimed and included, so its endpoint a is drawn too
  assert.ok(!off.nodeSet.u && !off.edgeHidden.e4 === false);
  assert.strictEqual(T.coverage(idx).untimedEdges, 1);
});

test('a node recorded later than the edge that references it is drawn (the edge is the evidence) and counted as an anomaly', () => {
  const idx = T.index([N('a', 500), N('b', 500)], [E('e', 'a', 'b', 100)]);
  const st = T.stateAt(idx, 150000, { includeUntimed: false });
  assert.deepStrictEqual(Object.keys(st.nodeSet).sort(), ['a', 'b']); assert.strictEqual(st.counts.viaEdgeOnly, 2); assert.strictEqual(st.counts.nodeRecordedAfterEdge, 2);
});

test('trailing window drops edges older than the window', () => {
  const idx = T.index(nodes, edges);
  const st = T.stateAt(idx, 260000, { mode: 'window', windowMs: 100000, includeUntimed: false });   // (160, 260]
  assert.ok(st.edgeHidden.e1 && !st.edgeHidden.e2 && st.edgeHidden.e3);
  assert.deepStrictEqual(Object.keys(st.nodeSet).filter(k => !k.includes(':')).sort(), ['b', 'c']);
});

test('histogram and delta count only timed, observed edges; derived city edges never contribute', () => {
  const idx = T.index(nodes, edges);
  const h = T.histogram(idx, 4); assert.strictEqual(h.reduce((a, b) => a + b, 0), 3); assert.strictEqual(h[0], 1); assert.strictEqual(h[3], 1);
  assert.deepStrictEqual(T.delta(idx, 100000, 220000), { edgesRecorded: 2, nodesRecorded: 1 });
  assert.deepStrictEqual(T.histogram(T.index([], []), 3), [0, 0, 0]);
});

test('coverage: span, bases, and no replay for a snapshot without usable times', () => {
  const c = T.coverage(T.index(nodes, edges));
  assert.strictEqual(c.timedEdges, 3); assert.strictEqual(c.replayable, true); assert.strictEqual(c.spanMs, 210000);
  assert.strictEqual(c.firstRecordedUtc, '1970-01-01T00:01:40.000Z'); assert.deepStrictEqual(c.timeBasis.edges, { timestamp: 3 });
  const none = T.coverage(T.index([{ id: 'a' }, { id: 'b' }], [{ id: 'e', nodes: ['a', 'b'] }]));
  assert.strictEqual(none.replayable, false); assert.strictEqual(none.firstRecordedUtc, null);
  const one = T.coverage(T.index([N('a', 5), N('b', 5)], [E('e', 'a', 'b', 5)])); assert.strictEqual(one.replayable, false);   // a single instant has nothing to replay
  assert.match(T.boundary(), /NOT THE LIVE NETWORK STATE/);
  assert.strictEqual(T.fmtUtc(null), 'not recorded'); assert.strictEqual(T.fmtSpan(null), 'not recorded');
  assert.strictEqual(T.fmtUtc(1796804219500), '2026-12-09 08:16:59Z'); assert.strictEqual(T.fmtSpan(417000), '7 min');
});

test('hyperedges are not time-filtered per member and the replay says so', () => {
  const idx = T.index([N('a', 1), N('b', 1), N('c', 1)], [{ id: 'h', kind: 'x', nodes: ['a', 'b', 'c'], timestamp: 5 }, E('f', 'a', 'b', 9)]);
  assert.strictEqual(T.stateAt(idx, 6000, { includeUntimed: false }).counts.hyperedgesNotFiltered, 1);
  assert.strictEqual(T.coverage(idx).hyperedges, 1);
});
