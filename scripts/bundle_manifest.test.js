'use strict';
const test = require('node:test');
const assert = require('node:assert');
const bm = require('./bundle_manifest.js');

const host = id => ({ id, kind: 'network_host', labels: {}, metadata: {} });

test('edgeMembers reads nodes, members, src/dst and source/target the same way', () => {
  assert.deepStrictEqual(bm.edgeMembers({ nodes: ['a', 'b'] }), ['a', 'b']);
  assert.deepStrictEqual(bm.edgeMembers({ members: ['a', 'b', 'c'] }), ['a', 'b', 'c']);
  assert.deepStrictEqual(bm.edgeMembers({ src: 'a', dst: 'b' }), ['a', 'b']);
  assert.deepStrictEqual(bm.edgeMembers({ source: 'a', target: 'b' }), ['a', 'b']);
  assert.deepStrictEqual(bm.edgeMembers({ nodes: ['a', '', 7, 'b'] }), ['a', 'b']);
  assert.deepStrictEqual(bm.edgeMembers(null), []);
});

test('normalizeEdges canonicalizes membership and omits (and reports) edges that cannot be drawn', () => {
  const nodes = [host('a'), host('b'), host('c')];
  const edges = [{ id: 'e1', kind: 'network_flow', src: 'a', dst: 'b' }, { id: 'e2', kind: 'network_flow', nodes: ['b', 'c'] },
    { id: 'e3', kind: 'network_flow', nodes: ['a', 'zzz'] }, { id: 'e4', kind: 'network_flow', nodes: ['a'] }];
  const { edges: kept, omitted } = bm.normalizeEdges(nodes, edges);
  assert.deepStrictEqual(kept.map(e => e.id), ['e1', 'e2']);
  assert.deepStrictEqual(kept[0].nodes, ['a', 'b']);
  assert.strictEqual(kept[1], edges[1]);                                   // an already-canonical edge is not copied
  assert.deepStrictEqual(omitted, [{ id: 'e3', reason: 'member_not_in_graph' }, { id: 'e4', reason: 'fewer_than_two_members' }]);
  assert.strictEqual(edges[0].nodes, undefined);                           // the input is not modified
});

test('graphStats separates observed flows, hyperedges and derived city context', () => {
  const nodes = [host('a'), host('b'), host('c'), { id: 'city:1', kind: 'geographic_city_context', evidenceClass: 'INFERRED' }];
  const edges = [{ id: 'f1', kind: 'network_flow', nodes: ['a', 'b'] }, { id: 'h1', kind: 'network_flow', nodes: ['a', 'b', 'c'] },
    { id: 'm1', kind: 'geoip_city_membership', nodes: ['city:1', 'a'] }];
  const s = bm.graphStats(nodes, edges);
  assert.strictEqual(s.node_count, 4); assert.strictEqual(s.edge_count, 3);
  assert.strictEqual(s.snapshot_node_count, 3); assert.strictEqual(s.derived_node_count, 1);
  assert.strictEqual(s.snapshot_edge_count, 2); assert.strictEqual(s.derived_relationship_count, 1);
  assert.strictEqual(s.flow_count, 2); assert.strictEqual(s.hyperedge_count, 1);
  assert.strictEqual(s.total_flows, 2);                                    // not the edge count
});

test('neighborhoods count direct, second and third-degree neighbours over observed links only', () => {
  const nodes = ['a', 'b', 'c', 'd', 'e'].map(host).concat([{ id: 'city:1', kind: 'geographic_city_context' }]);
  const edges = [['a', 'b'], ['b', 'c'], ['c', 'd']].map((n, i) => ({ id: 'f' + i, kind: 'network_flow', nodes: n }))
    .concat([{ id: 'm', kind: 'geoip_city_membership', nodes: ['city:1', 'a'] }, { id: 'm2', kind: 'geoip_city_membership', nodes: ['city:1', 'e'] }]);
  const h = bm.neighborhoods(nodes, edges);
  assert.deepStrictEqual(h.get('a'), { degree: 1, hop2: 1, hop3: 1 });
  assert.deepStrictEqual(h.get('b'), { degree: 2, hop2: 1, hop3: 0 });
  assert.deepStrictEqual(h.get('e'), { degree: 0, hop2: 0, hop3: 0 });      // joined to a only through derived city context
});

test('inspector record never invents an evidence class and withholds sensor location', () => {
  const seen = [];
  const tip = n => { seen.push(n); return 'tip'; };
  assert.strictEqual(bm.inspectorRecord(host('a'), { degree: 1, hop2: 0, hop3: 0 }, tip).evidence, null);
  assert.strictEqual(bm.inspectorRecord({ ...host('a'), evidenceClass: 'INFERRED' }, null, tip).evidence, 'INFERRED');
  const sensor = { id: 'rf', kind: 'rf_receiver_sensor', enrichment: { geo: { latitude: 47.1, longitude: -122.2 }, note: 'x' } };
  const rec = bm.inspectorRecord(sensor, null, tip);
  assert.strictEqual(rec.tooltip, 'tip');
  assert.strictEqual(seen[seen.length - 1].enrichment.geo, undefined);       // the tooltip function never saw the location
  assert.strictEqual(sensor.enrichment.geo.latitude, 47.1);                  // the input is untouched
  assert.strictEqual(bm.containsSensorLocation([sensor]), true);
  assert.strictEqual(bm.containsSensorLocation([host('a')]), false);
});

function sampleHtml(extraNodes = []) {
  const graph = { sessionId: 's', nodes: [host('a'), host('b'), ...extraNodes], edges: [{ id: 'f', kind: 'network_flow', nodes: ['a', 'b'] }], stats: {} };
  return `<html><head></head><body><div id="hdr"></div><script type="application/json" id="g-data">${JSON.stringify(graph)}</script></body></html>`;
}

function embedded(html, nodes = []) {
  const stats = bm.graphStats([host('a'), host('b'), ...nodes], [{ id: 'f', kind: 'network_flow', nodes: ['a', 'b'] }]);
  const manifest = bm.buildManifest({ sessionId: 's', exportedAt: '2026-12-09T00:00:00Z', snapshotNodes: [host('a'), host('b')], snapshotEdges: [],
    stats, omitted: [], cityContext: null, builder: { name: 't' }, nodes: [host('a'), host('b'), ...nodes] });
  return bm.embedManifest(html, manifest);
}

test('an embedded manifest verifies, and carries the digest of the exact graph text', () => {
  const out = embedded(sampleHtml());
  const v = bm.verifyBundleHtml(out.html);
  assert.strictEqual(v.ok, true, JSON.stringify(v.checks.filter(c => !c.ok)));
  assert.match(out.manifest.embedded.graphSha256, /^[0-9a-f]{64}$/);
  assert.ok(out.html.includes('crypto.subtle.digest'));                      // the in-page check
});

test('editing the graph after export fails verification', () => {
  const out = embedded(sampleHtml());
  const tampered = out.html.replace('"id":"b"', '"id":"B"');
  assert.strictEqual(bm.verifyBundleHtml(tampered).ok, false);
});

test('a missing manifest, a broken member reference and a sensor location are each reported', () => {
  assert.strictEqual(bm.verifyBundleHtml(sampleHtml()).ok, false);
  const bad = sampleHtml().replace('["a","b"]', '["a","ghost"]');
  const v = bm.verifyBundleHtml(embedded(bad).html);
  assert.ok(v.checks.some(c => c.name.includes('member references') && !c.ok));
  const sensor = { id: 'rf', kind: 'rf_receiver_sensor', enrichment: { geo: { latitude: 1, longitude: 2 } } };
  assert.ok(bm.verifyBundleHtml(embedded(sampleHtml([sensor]), [sensor]).html).checks.some(c => c.name.includes('sensor') && !c.ok));
});

test('derived city nodes that are not INFERRED fail verification', () => {
  const city = { id: 'city:1', kind: 'geographic_city_context', evidenceClass: 'OBSERVED' };
  const v = bm.verifyBundleHtml(embedded(sampleHtml([city]), [city]).html);
  assert.ok(v.checks.some(c => c.name.includes('INFERRED') && !c.ok));
});
