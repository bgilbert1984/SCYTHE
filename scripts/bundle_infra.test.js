'use strict';
const test = require('node:test');
const assert = require('node:assert');
const crypto = require('crypto');
const I = require('./bundle_infra.js');
const cap = require('./capture_infrastructure_sidecar_check.js');

const H = (id, asn, org, prefix) => ({ id, kind: 'network_host', enrichment: asn === undefined ? {} : { network: { asn, organization: org, prefix } } });
const NODES = [H('host:1.1.1.1', 13335, 'Cloudflare', '1.1.1.0/24'), H('host:1.1.1.2', 13335, 'Cloudflare', '1.1.1.0/24'), H('host:9.9.9.9', 19281, 'Quad9', '9.9.9.0/24'),
  H('host:8.8.8.8'), { id: 's', kind: 'rf_receiver_sensor', enrichment: { network: { asn: 1 } } }, { id: 'c', kind: 'geographic_city_context' }];
const BODY = { schemaVersion: 'graphops.infrastructure.v1', status: 'ok', graphRevision: 'graph-x', capturedAt: 5,
  domains: [{ id: 'asn:13335', asn: 13335, organization: 'Cloudflare', hostCount: 90, observedHostIds: ['host:1.1.1.1', 'host:1.1.1.2', 'host:9.9.9.9'], prefixes: ['1.1.1.0/24', '1.0.0.0/24'], evidenceClass: 'INFERRED', authority: 'HOST_PREFIX_ENRICHMENT' },
    { id: 'asn:19281', asn: 19281, organization: 'Quad9', hostCount: 1, observedHostIds: ['host:9.9.9.9'], prefixes: ['9.9.9.0/24'], evidenceClass: 'INFERRED', authority: 'HOST_PREFIX_ENRICHMENT' }],
  observedFlows: [{ id: 'f1', sourceDomain: 'asn:13335', targetDomain: 'asn:19281', protocol: 'tcp', flowCount: 7, bytes: 0, packets: 0, memberEdgeIds: ['a', 'b'], routeAuthority: 'UNOBSERVED', pathClaim: false }],
  peeringdbEvidence: { status: 'stale', cache: 'STALE_FALLBACK', refreshError: 'HTTPError', networks: [{}, {}], exchanges: [], facilities: [], ixMemberships: [] },
  controlPlaneEvidence: { status: 'ok', collectors: ['rrc01'], controlPlanePaths: [{}], lastError: null },
  infrastructureContradictions: { status: 'ok', findings: [], changes: [{ id: 'c1', kind: 'AS_PATH_CHANGE_OBSERVED', prefix: '1.0.0.0/24', collectorId: 'rrc01', variants: 2 }], withheld: [{ kind: 'ABSENCE_INFERENCE_WITHHELD', reason: 'r', needed: 'n' }] },
  declaredSharedIxCandidates: [{ id: 'x', sourceAsn: 1, targetAsn: 2, ixId: 3, adjacencyClaim: 'DECLARED_SHARED_PRESENCE', trafficObserved: false, routeObserved: false }], modeledPathCandidates: [] };
const envOf = body => { const text = JSON.stringify(body); return { schema: cap.SCHEMA, acquisition: { responseSha256: crypto.createHash('sha256').update(text).digest('hex'), responseBytes: Buffer.byteLength(text), fetchedAtUtc: 't' }, responseText: text }; };

test('snapshot host groups by ASN/org/prefix; hosts without enrichment are counted not guessed; sensor and city nodes are not hosts', () => {
  const a = I.hostGroups(NODES, 'asn');
  assert.deepStrictEqual(a.rows.map(r => [r.key, r.count]), [['AS13335', 2], ['AS19281', 1]]);
  assert.strictEqual(a.hosts, 4); assert.strictEqual(a.withNetwork, 3); assert.strictEqual(a.withoutNetwork, 1);
  assert.match(a.authority, /INFERRED/); assert.match(a.authority, /not the Infrastructure Lens/);
  assert.deepStrictEqual(I.hostGroups(NODES, 'org').rows.map(r => r.key), ['Cloudflare', 'Quad9']);
  assert.deepStrictEqual(I.hostGroups(NODES, 'prefix').rows[0].prefixes, ['1.1.1.0/24']);
});

test('sidecar groups keep the lens host counts, say when the host list is truncated, and report how many hosts the bundle can show', () => {
  const ids = { 'host:1.1.1.1': 1, 'host:9.9.9.9': 1 };
  const g = I.sidecarGroups(BODY, 'asn', ids);
  assert.strictEqual(g[0].hostCount, 90); assert.strictEqual(g[0].hostsTruncated, true);
  assert.deepStrictEqual(g[0].hostsInBundle, ['host:1.1.1.1', 'host:9.9.9.9']);
  assert.deepStrictEqual(g[0].evidence, ['INFERRED']);
  const o = I.sidecarGroups(BODY, 'org', ids); assert.deepStrictEqual(o.map(x => x.key), ['Cloudflare', 'Quad9']);
  const p = I.sidecarGroups(BODY, 'prefix', ids); assert.strictEqual(p.length, 3);
  assert.match(p.find(x => x.key === '1.1.1.0/24').note, /whole AS13335.*2 prefixes/);   // a prefix row must not pretend the AS-wide count is its own
});

test('flows are the lens observed aggregation: counts only, unrecorded bytes stay null-able, and no route is ever claimed', () => {
  const f = I.flowRows(BODY)[0];
  assert.strictEqual(f.flowCount, 7); assert.strictEqual(f.sourceLabel, 'AS13335 · Cloudflare'); assert.strictEqual(f.pathClaim, false); assert.strictEqual(f.routeAuthority, 'UNOBSERVED');
  const none = I.flowRows({ domains: [], observedFlows: [{ id: 'q', sourceDomain: 'a', targetDomain: 'b', flowCount: 1 }] })[0];
  assert.strictEqual(none.bytes, null); assert.strictEqual(none.packets, null);
});

test('source state: a stale PeeringDB cache and its refresh error stay visible; withheld contradiction tests are listed', () => {
  const s = I.sources(BODY);
  assert.strictEqual(s.peeringdb.stale, true); assert.strictEqual(s.peeringdb.refreshError, 'HTTPError');
  assert.strictEqual(s.controlPlane.paths, 1); assert.strictEqual(s.contradictions.findings, 0); assert.strictEqual(s.contradictions.withheld[0].kind, 'ABSENCE_INFERENCE_WITHHELD');
  assert.strictEqual(s.declaredSharedIx, 1); assert.strictEqual(I.declaredIxRows(BODY)[0].trafficObserved, false);
  assert.strictEqual(I.changeRows(BODY)[0].kind, 'AS_PATH_CHANGE_OBSERVED');
  assert.strictEqual(I.sources({}).peeringdb.stale, false);
});

test('cross-check compares only hosts present in both, and names disagreements', () => {
  const c = I.crossCheck(NODES, BODY);
  assert.strictEqual(c.inBoth, 3); assert.strictEqual(c.compared, 3); assert.strictEqual(c.agree, 3); assert.deepStrictEqual(c.disagree, []);
  const d = I.crossCheck([H('host:1.1.1.1', 64500, 'Other', 'p')], BODY);
  assert.deepStrictEqual(d.disagree, [{ id: 'host:1.1.1.1', snapshotAsn: 64500, sidecarAsn: 13335 }]);
  assert.strictEqual(c.sidecarListedNotInBundle, 0);
});

test('parseSidecar rejects other schemas; boundary text never claims a route', () => {
  assert.strictEqual(I.parseSidecar({ schema: 'x' }).ok, false);
  assert.strictEqual(I.parseSidecar(envOf(BODY)).ok, true);
  assert.strictEqual(I.parseSidecar({ schema: cap.SCHEMA, responseText: '{' }).ok, false);
  assert.match(I.boundary(), /NOT A ROUTE OR A LOCATION/);
});

test('node twin validator matches the python rules', () => {
  assert.deepStrictEqual(cap.validateEnvelope(envOf(BODY)), []);
  const bad = envOf(BODY); bad.responseText = bad.responseText.replace('graph-x', 'graph-y');
  assert.ok(cap.validateEnvelope(bad).some(p => /sha256/i.test(p)));
});
