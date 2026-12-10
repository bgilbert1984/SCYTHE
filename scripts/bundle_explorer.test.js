'use strict';
const test = require('node:test');
const assert = require('node:assert');
const X = require('./bundle_explorer.js');

const host = (id, extra = {}) => ({ id, kind: 'network_host', labels: { ip: id.replace('host:', '') }, ...extra });
const flow = (id, a, b, labels = {}, extra = {}) => ({ id, kind: 'network_flow', nodes: [a, b], labels: { proto: 'tcp', ...labels }, ...extra });
const nodes = [
  host('host:10.0.0.1', { enrichment: { network: { asn: 64500, organization: 'ExampleNet', prefix: '10.0.0.0/8' }, geo: { city: 'Seattle', region: 'Washington', country: 'United States' } }, observedAt: 1765000000 }),
  host('host:10.0.0.2', { evidenceClass: 'OBSERVED', observedAt: 1765100000 }), host('host:10.0.0.3'), host('host:10.0.0.4'), host('host:10.0.0.5'),
  { id: 'city:1', kind: 'geographic_city_context', evidenceClass: 'INFERRED', labels: { name: 'Seattle', city: 'Seattle' } },
];
const edges = [
  flow('f1', 'host:10.0.0.1', 'host:10.0.0.2', { dest_port: '443' }, { __style: { type: 'TLS_OR_QUIC', typeLabel: 'TLS / QUIC CANDIDATE', layer: 'unclassified' } }),
  flow('f2', 'host:10.0.0.2', 'host:10.0.0.3', { dest_port: '53', proto: 'udp' }, { __style: { type: 'DNS', typeLabel: 'DNS', layer: 'unclassified' } }),
  flow('f3', 'host:10.0.0.4', 'host:10.0.0.5', { dest_port: '80' }, { evidenceClass: 'OBSERVED' }),
  { id: 'h1', kind: 'network_flow', nodes: ['host:10.0.0.1', 'host:10.0.0.3', 'host:10.0.0.4'], labels: {} },
  { id: 'm1', kind: 'geoip_city_membership', nodes: ['city:1', 'host:10.0.0.1'], evidenceClass: 'INFERRED', labels: {} },
];
const ix = X.buildIndex(nodes, edges, { snapshotSha256: 'abc' });
const ids = r => r.items.map(i => i.id);

test('every result carries the snapshot-only scope statement and counts', () => {
  const r = X.search(ix, {});
  assert.match(r.scope.note, /limited to this exported snapshot \(6 nodes, 5 edges\)/);
  assert.match(r.scope.note, /say nothing about the rest of the SCYTHE instance/);
  assert.strictEqual(r.scope.snapshotSha256, 'abc');
  assert.match(X.neighborhood(ix, 'host:10.0.0.1', 1).scope.note, /exported snapshot/);
  assert.match(X.components(ix).scope.note, /exported snapshot/);
});

test('text, IP, ASN, organization, prefix and city searches; bare words are ANDed', () => {
  assert.deepStrictEqual(ids(X.search(ix, { text: 'asn:64500' })), ['host:10.0.0.1']);
  assert.deepStrictEqual(ids(X.search(ix, { text: 'AS64500' })), ['host:10.0.0.1']);
  assert.deepStrictEqual(ids(X.search(ix, { text: 'org:examplenet' })), ['host:10.0.0.1']);
  assert.deepStrictEqual(ids(X.search(ix, { text: 'prefix:10.0.0.0/8' })), ['host:10.0.0.1']);
  assert.deepStrictEqual(ids(X.search(ix, { text: 'city:seattle' })), ['host:10.0.0.1']);
  assert.deepStrictEqual(ids(X.search(ix, { text: 'ip:10.0.0.3' })), ['host:10.0.0.3']);
  assert.strictEqual(X.search(ix, { text: '10.0.0 examplenet' }).total, 1);
  assert.strictEqual(X.search(ix, { text: '10.0.0 nosuchword' }).total, 0);
});

test('protocol, port and flow-type filters on nodes mean "has an incident flow that matches"', () => {
  assert.deepStrictEqual(ids(X.search(ix, { ports: [443] })).sort(), ['host:10.0.0.1', 'host:10.0.0.2']);
  assert.deepStrictEqual(ids(X.search(ix, { text: 'port:53' })).sort(), ['host:10.0.0.2', 'host:10.0.0.3']);
  assert.deepStrictEqual(ids(X.search(ix, { protos: ['udp'] })).sort(), ['host:10.0.0.2', 'host:10.0.0.3']);
  assert.deepStrictEqual(ids(X.search(ix, { types: ['DNS'] })).sort(), ['host:10.0.0.2', 'host:10.0.0.3']);
});

test('evidence filter keeps UNCLASSIFIED distinct and never promotes it', () => {
  assert.deepStrictEqual(ids(X.search(ix, { evidence: 'OBSERVED' })), ['host:10.0.0.2']);
  assert.strictEqual(X.search(ix, { evidence: 'UNCLASSIFIED' }).total, 4);          // the four hosts with no class (city context hidden by default)
  assert.strictEqual(X.search(ix, { evidence: 'INFERRED' }).total, 0);               // the only INFERRED node is derived city context
  assert.strictEqual(X.search(ix, { evidence: 'INFERRED', includeDerived: true }).total, 1);
});

test('derived city context is hidden from node results, degree and components unless asked for', () => {
  assert.strictEqual(X.search(ix, {}).total, 5);
  assert.strictEqual(X.search(ix, { includeDerived: true }).total, 6);
  assert.strictEqual(ix.byId['host:10.0.0.1'].degree, 3);                            // f1 and the hyperedge (3 members: 2 neighbours counted once each), not the city
  assert.strictEqual(ix.byId['city:1'].degree, 0);
  assert.strictEqual(X.components(ix).byNode['city:1'], undefined);
});

test('observation-time range only matches nodes that have a timestamp', () => {
  assert.deepStrictEqual(ids(X.search(ix, { observedFrom: 1765050000 * 1000 })), ['host:10.0.0.2']);
  assert.deepStrictEqual(ids(X.search(ix, { observedTo: 1765050000 * 1000 })), ['host:10.0.0.1']);
  assert.strictEqual(X.search(ix, { observedFrom: 0 }).total, 2);                    // the three without a timestamp are not guessed into the range
  assert.strictEqual(ix.timeCoverage.nodesWithObservedAt, 2);
});

test('ranking, sort and pagination', () => {
  assert.strictEqual(X.ranking(ix, 1)[0].id, 'host:10.0.0.1');
  const all = X.search(ix, { pageSize: 2, page: 2 });
  assert.strictEqual(all.pages, 3); assert.strictEqual(all.items.length, 2); assert.strictEqual(all.allIds.length, 5);
  assert.strictEqual(X.search(ix, { pageSize: 2, page: 99 }).page, 3);               // page is clamped
  assert.strictEqual(X.search(ix, { sort: 'label' }).items[0].id, 'host:10.0.0.1');
});

test('edge mode filters by type, port, proto, layer and evidence', () => {
  assert.deepStrictEqual(X.search(ix, { mode: 'edges', types: ['DNS'] }).items.map(i => i.id), ['f2']);
  assert.deepStrictEqual(X.search(ix, { mode: 'edges', text: 'port:443' }).items.map(i => i.id), ['f1']);
  assert.deepStrictEqual(X.search(ix, { mode: 'edges', evidence: 'OBSERVED' }).items.map(i => i.id), ['f3']);
  assert.strictEqual(X.search(ix, { mode: 'edges' }).total, 4);                      // membership edge hidden by default
  assert.strictEqual(X.search(ix, { mode: 'edges', includeDerived: true }).total, 5);
});

test('neighbourhoods by hop depth, over observed links only, bounded', () => {
  const n1 = X.neighborhood(ix, ['host:10.0.0.2'], 1);
  assert.deepStrictEqual(n1.nodeIds.sort(), ['host:10.0.0.1', 'host:10.0.0.2', 'host:10.0.0.3']);
  assert.deepStrictEqual(n1.byHop.map(a => a.length), [1, 2]);
  const n2 = X.neighborhood(ix, ['host:10.0.0.2'], 2);
  assert.ok(n2.nodeIds.includes('host:10.0.0.4'));                                   // reached through the hyperedge
  assert.ok(!n2.nodeIds.includes('city:1'));                                         // city context is not an observed link
  assert.ok(X.neighborhood(ix, ['host:10.0.0.1'], 1, { includeDerived: true }).nodeIds.includes('city:1'));
  assert.deepStrictEqual(X.neighborhood(ix, ['nope'], 3).nodeIds, []);
  assert.strictEqual(X.neighborhood(ix, ['host:10.0.0.2'], 99).scope.hops, 6);
});

test('connected components and hyperedge membership', () => {
  const c = X.components(ix);
  assert.strictEqual(c.count, 1);                                                     // the hyperedge joins 4/5 to the rest
  assert.strictEqual(c.components[0].size, 5);
  const iso = X.buildIndex([host('a'), host('b'), host('c')], [flow('e', 'a', 'b')]);
  const ci = X.components(iso);
  assert.deepStrictEqual(ci.components.map(x => x.size), [2, 1]);
  assert.strictEqual(ci.byNode.a, ci.byNode.b); assert.notStrictEqual(ci.byNode.a, ci.byNode.c);
  assert.deepStrictEqual(X.hyperedgesOf(ix, 'host:10.0.0.1').map(h => h.id), ['h1']);
  assert.deepStrictEqual(X.hyperedgesOf(ix, 'host:10.0.0.2'), []);
});

test('subgraph export keeps only edges fully inside the selection, strips presentation records, keeps classes unchanged and states the scope', () => {
  const withPres = X.buildIndex(nodes.map(n => ({ ...n, __pos: { x: 1 }, __inspect: {}, __nstyle: {} })), edges, { snapshotSha256: 's', graphSha256: 'g' });
  const s = X.exportSubgraph(withPres, ['host:10.0.0.1', 'host:10.0.0.2', 'city:1', 'host:10.0.0.3'], { sessionId: 'sess', query: { text: 'x' } });
  assert.strictEqual(s.schema, 'scythe.bundle-subgraph.v1');
  assert.deepStrictEqual(s.edges.map(e => e.id).sort(), ['f1', 'f2', 'm1']);          // h1 has a member outside the set, f3 is outside
  assert.ok(s.nodes.every(n => !('__pos' in n) && !('__inspect' in n) && !('__nstyle' in n)));
  assert.ok(s.edges.every(e => !('__style' in e)));
  assert.strictEqual(s.nodes.find(n => n.id === 'host:10.0.0.1').evidenceClass, undefined);   // absent stays absent
  assert.strictEqual(s.exportedFrom.bundleSnapshotSha256, 's'); assert.strictEqual(s.selection.derivedNodes, 1);
  assert.match(s.note, /frozen snapshot/);
  assert.strictEqual(nodes[0].__pos, undefined);                                      // the input is untouched
});

test('parseQuery handles fields, quotes and unknown prefixes', () => {
  const q = X.parseQuery('port:443 "example net" foo:bar asn:AS1');
  assert.deepStrictEqual(q.fields.map(f => f.f + '=' + f.v), ['port=443', 'asn=as1']);
  assert.deepStrictEqual(q.words, ['example net', 'foo:bar']);
});
