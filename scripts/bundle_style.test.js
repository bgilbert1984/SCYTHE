'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { pathToFileURL } = require('url');
const { makeStyler, layerOf, NODE_SHAPES } = require('./bundle_style.js');
const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');

let styler;
test.before(async () => {
  styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href),
    graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
});

const flow = (labels, extra = {}) => ({ id: 'flow:x', kind: 'network_flow', nodes: ['host:1.1.1.1', 'host:2.2.2.2'],
  labels: { src_ip: '1.1.1.1', dest_ip: '2.2.2.2', proto: 'tcp', tuple_direction: 'SOURCE_TO_DESTINATION', operational_direction: 'UNRESOLVED', ...labels }, ...extra });

test('an edge with no evidenceClass stays UNCLASSIFIED and gets the unclassified pattern (not INFERRED, not solid)', () => {
  const s = styler.edge(flow({ src_port: '5000', dest_port: '9999' }));
  assert.strictEqual(s.evidence, null);
  assert.strictEqual(s.layer, 'unclassified');
  assert.strictEqual(s.pattern, 'unclassified');
  assert.ok(s.rows.some(r => r[0] === 'evidence class' && r[1].startsWith('UNCLASSIFIED')));
});

test('classified edges use the shared evidence line pattern and layer', () => {
  assert.deepStrictEqual([styler.edge(flow({}, { evidenceClass: 'OBSERVED' })).pattern, styler.edge(flow({}, { evidenceClass: 'OBSERVED' })).layer], ['solid', 'observed']);
  assert.deepStrictEqual([styler.edge(flow({}, { evidenceClass: 'INFERRED' })).pattern, styler.edge(flow({}, { evidenceClass: 'INFERRED' })).layer], ['dashed', 'inferred']);
  assert.strictEqual(styler.edge(flow({}, { evidenceClass: 'not-a-class' })).evidence, null);       // unknown strings are not promoted
});

test('port 443 alone is a TLS/QUIC candidate, never confirmed TLS; recorded TLS metadata is TLS', () => {
  const p = styler.edge(flow({ dest_port: '443' }));
  assert.strictEqual(p.type, 'TLS_OR_QUIC');
  assert.ok(p.rows.some(r => r[0] === 'flow type' && r[1].includes('not confirmed')));
  const t = styler.edge(flow({ dest_port: '443', tls_sni: 'example.org' }));
  assert.strictEqual(t.type, 'TLS');
  assert.notStrictEqual(p.color, t.color);
});

test('colour comes from the shared flow classifier (protocol), independent of evidence class', () => {
  const dns = styler.edge(flow({ dest_port: '53' })), http = styler.edge(flow({ http_hostname: 'a' }));
  assert.strictEqual(dns.type, 'DNS'); assert.strictEqual(http.type, 'HTTP');
  assert.notStrictEqual(dns.color, http.color);
  assert.strictEqual(styler.edge(flow({ dest_port: '53' }, { evidenceClass: 'OBSERVED' })).color, dns.color);
});

test('missing traffic counters are "not recorded" and draw at baseline width, never as measured zero', () => {
  const none = styler.edge(flow({ packets: '', bytes: '' }));
  assert.strictEqual(none.countersRecorded, false);
  assert.strictEqual(none.passes, 1);
  assert.deepStrictEqual(none.rows.find(r => r[0] === 'packets'), ['packets', 'not recorded']);
  assert.deepStrictEqual(none.rows.find(r => r[0] === 'bytes'), ['bytes', 'not recorded']);
  const zero = styler.edge(flow({ packets: '0', bytes: '0' }));
  assert.strictEqual(zero.countersRecorded, true);                                   // a recorded zero is a different statement
  assert.deepStrictEqual(zero.rows.find(r => r[0] === 'packets'), ['packets', '0']);
});

test('width passes are bounded and grow with recorded traffic only', () => {
  const small = styler.edge(flow({ packets: '2', bytes: '120' })).passes;
  const huge = styler.edge(flow({ packets: '900000000', bytes: '9000000000000' })).passes;
  assert.ok(small >= 1 && huge <= 3 && huge >= small);
  assert.strictEqual(huge, 3);
});

test('arrows follow the recorded tuple direction only, coloured by operational direction (white when unresolved)', () => {
  const a = styler.edge(flow({}));
  assert.deepStrictEqual([a.arrow.from, a.arrow.to, a.arrow.operational], ['host:1.1.1.1', 'host:2.2.2.2', 'UNRESOLVED']);
  assert.strictEqual(a.arrow.color, '#ffffff');
  const out = styler.edge(flow({ operational_direction: 'OUTBOUND', direction_basis: 'SENSOR_ZONES' }));
  assert.strictEqual(out.arrow.operational, 'OUTBOUND'); assert.notStrictEqual(out.arrow.color, '#ffffff');
  const swapped = styler.edge({ ...flow({}), nodes: ['host:2.2.2.2', 'host:1.1.1.1'] });          // member order differs from the tuple: arrow follows the tuple
  assert.deepStrictEqual([swapped.arrow.from, swapped.arrow.to], ['host:1.1.1.1', 'host:2.2.2.2']);
  assert.strictEqual(styler.edge(flow({ tuple_direction: '' })).arrow, null);                       // no recorded direction, no arrow
  assert.strictEqual(styler.edge(flow({ src_ip: '9.9.9.9' })).arrow, null);                         // tuple that does not match the endpoints
});

test('GeoIP city membership edges are INFERRED display context with no arrow and no protocol colour', () => {
  const m = { id: 'city-membership:1', kind: 'geoip_city_membership', nodes: ['city:1', 'host:1.1.1.1'], evidenceClass: 'INFERRED', labels: { relation: 'GEOIP_CITY_CONTEXT' } };
  const s = styler.edge(m);
  assert.strictEqual(s.layer, 'city'); assert.strictEqual(s.arrow, null); assert.strictEqual(s.type, null);
  assert.strictEqual(layerOf({ kind: 'geoip_city_membership' }), 'city');
  assert.ok(s.rows.some(r => r[1].includes('not a physical device location')));
});

test('node style: shape follows evidence class, UNCLASSIFIED has its own shape, size factor is bounded', () => {
  assert.strictEqual(styler.node({ id: 'a', kind: 'network_host' }).shape, NODE_SHAPES.UNCLASSIFIED);
  assert.strictEqual(styler.node({ id: 'a', evidenceClass: 'INFERRED' }).shape, 'octahedron');
  assert.notStrictEqual(NODE_SHAPES.UNCLASSIFIED, NODE_SHAPES.OBSERVED);
  const big = styler.node({ id: 'a', kind: 'network_host', display: { activityScore: 1e12 } }).factor;
  assert.ok(big > 1 && big <= 1.55);
  assert.strictEqual(styler.node({ id: 'a' }).factor, 1);
});

test('the styler does not modify the snapshot edge it reads', () => {
  const e = flow({ dest_port: '443' }); const before = JSON.stringify(e);
  styler.edge(e);
  assert.strictEqual(JSON.stringify(e), before);
});
