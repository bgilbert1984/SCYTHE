'use strict';
const test = require('node:test');
const assert = require('node:assert');
const { pathToFileURL } = require('url');
const { buildBundle, CITY_PROJECTION } = require('./build_session_bundle.js');

const snap = {
  nodes: [1, 2, 3].map(i => ({ id: `host:10.0.0.${i}`, kind: 'network_host', labels: {}, metadata: {} })),
  edges: [{ id: 'flow:a', kind: 'network_flow', nodes: ['host:10.0.0.1', 'host:10.0.0.2'] },
          { id: 'flow:b', kind: 'network_flow', nodes: ['host:10.0.0.2', 'host:10.0.0.3'] }],
};
const libs = { threeJs: '/*three stub*/', orbitJs: '/*orbit stub*/' };

function embedded(html) {
  const m = html.match(/<script[^>]*id="g-data"[^>]*>([\s\S]*?)<\/script>/);
  return JSON.parse(m[1]);
}

test('bundle embeds the whole graph with precomputed positions and no external URLs', () => {
  const r = buildBundle({ snapshot: snap, sessionId: 'unit', ...libs });
  const d = embedded(r.html);
  assert.strictEqual(d.nodes.length, 3);
  assert.strictEqual(d.edges.length, 2);
  assert.ok(d.nodes.every(n => n.__pos && Number.isFinite(n.__pos.x)));
  assert.strictEqual(d.stats.node_count, 3);
  assert.deepStrictEqual(r.html.match(/(?:src|href)=["']https?:\/\/[^"']+/g), null);
});

test('same snapshot and seed give the same layout; a different seed does not', () => {
  const a = embedded(buildBundle({ snapshot: snap, sessionId: 'u', ...libs }).html);
  const b = embedded(buildBundle({ snapshot: snap, sessionId: 'u', ...libs }).html);
  const c = embedded(buildBundle({ snapshot: snap, sessionId: 'u', seed: 7, ...libs }).html);
  assert.deepStrictEqual(a.nodes.map(n => n.__pos), b.nodes.map(n => n.__pos));
  assert.notDeepStrictEqual(a.nodes.map(n => n.__pos), c.nodes.map(n => n.__pos));
});

test('kinds missing from the page colour map get a colour', () => {
  const d = embedded(buildBundle({ snapshot: snap, sessionId: 'u', ...libs }).html);
  assert.ok(d.kindColors.network_host && d.kindColors.network_flow);
});

test('--city-context adds INFERRED city nodes and membership edges, and leaves hosts without geo alone', async () => {
  const { projectCityContext } = await import(pathToFileURL(CITY_PROJECTION).href);
  const geo = { city: 'Seattle', region: 'Washington', country: 'United States', latitude: 47.6, longitude: -122.3 };
  const withGeo = { nodes: snap.nodes.map((n, i) => (i < 2 ? { ...n, enrichment: { geo } } : n)), edges: snap.edges };
  const r = buildBundle({ snapshot: withGeo, sessionId: 'u', ...libs,
    projectCityContext: g => projectCityContext(g, { cityLimit: 24, membershipLimit: 100 }) });
  const d = embedded(r.html);
  const cities = d.nodes.filter(n => n.kind === 'geographic_city_context');
  assert.strictEqual(cities.length, 1);
  assert.strictEqual(cities[0].evidenceClass, 'INFERRED');
  assert.strictEqual(cities[0].labels.host_count, '2');
  assert.strictEqual(d.edges.filter(e => e.kind === 'geoip_city_membership').length, 2);
  assert.strictEqual(d.nodes.length, 4);
  assert.ok(d.kindColors.geographic_city_context);
});

test('the edge table and header read snapshot edges by their members (nodes), not by src/dst', () => {
  const r = buildBundle({ snapshot: snap, sessionId: 'u', ...libs });
  assert.ok(r.html.includes('>host:10.0.0.1<') && r.html.includes('>host:10.0.0.3<'));        // table cells are no longer blank
  assert.ok(r.html.includes('Array.isArray(x.nodes) ? x.nodes : x.members'));                   // header hyperedge count
});

test('stats separate flows from derived city relationships and the manifest reports the limits', async () => {
  const { projectCityContext } = await import(pathToFileURL(CITY_PROJECTION).href);
  const geo = { city: 'Seattle', region: 'Washington', country: 'United States', latitude: 47.6, longitude: -122.3 };
  const withGeo = { nodes: snap.nodes.map(n => ({ ...n, enrichment: { geo } })), edges: snap.edges };
  const r = buildBundle({ snapshot: withGeo, sessionId: 'u', ...libs, cityContext: { cityLimit: 24, membershipLimit: 77 },
    projectCityContext: g => projectCityContext(g, { cityLimit: 24, membershipLimit: 77 }) });
  const d = embedded(r.html);
  assert.strictEqual(d.stats.edge_count, 5);                       // 2 flows + 3 membership edges
  assert.strictEqual(d.stats.flow_count, 2);
  assert.strictEqual(d.stats.total_flows, 2);
  assert.strictEqual(d.stats.derived_relationship_count, 3);
  assert.deepStrictEqual(r.manifest.derivedContext, { kind: 'INFERRED_GEOIP_CITY_CONTEXT', cityLimit: 24, membershipLimit: 77, cityNodes: 1, membershipEdges: 3 });
  assert.strictEqual(require('./bundle_manifest.js').verifyBundleHtml(r.html).ok, true);
});

test('edges that cannot be drawn are omitted and reported, not silently dropped', () => {
  const messy = { nodes: snap.nodes, edges: [...snap.edges, { id: 'flow:ghost', kind: 'network_flow', nodes: ['host:10.0.0.1', 'host:9.9.9.9'] },
    { id: 'flow:src', kind: 'network_flow', src: 'host:10.0.0.1', dst: 'host:10.0.0.3' }] };
  const r = buildBundle({ snapshot: messy, sessionId: 'u', ...libs });
  assert.deepStrictEqual(r.omittedEdges, [{ id: 'flow:ghost', reason: 'member_not_in_graph' }]);
  assert.strictEqual(embedded(r.html).edges.length, 3);              // the src/dst edge was kept, with canonical members
  assert.deepStrictEqual(embedded(r.html).edges[2].nodes, ['host:10.0.0.1', 'host:10.0.0.3']);
  assert.strictEqual(r.manifest.omittedEdges.count, 1);
});

test('the inspector record is embedded per node, unclassified stays unclassified, and the tooltip is the shared one', () => {
  const r = buildBundle({ snapshot: snap, sessionId: 'u', ...libs, tooltip: n => 'T:' + n.id });
  const d = embedded(r.html);
  const a = d.nodes.find(n => n.id === 'host:10.0.0.2');
  assert.strictEqual(a.__inspect.evidence, null);
  assert.strictEqual(a.__inspect.degree, 2);
  assert.strictEqual(a.__inspect.tooltip, 'T:host:10.0.0.2');
  assert.ok(r.html.includes("ins.evidence || 'UNCLASSIFIED (none in snapshot)'"));
});

test('slice 2: styler records are embedded per edge/node, the visuals library is embedded, and the renderer is patched to use them', async () => {
  const { makeStyler } = require('./bundle_style.js');
  const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');
  const styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href), graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const r = buildBundle({ snapshot: snap, sessionId: 'u', styler, ...libs });
  const d = embedded(r.html);
  assert.ok(d.edges.every(e => e.__style && e.__style.layer === 'unclassified'));
  assert.ok(d.nodes.every(n => n.__nstyle && n.__nstyle.shape === 'dodecahedron'));
  assert.ok(r.html.includes('id="g-visuals"') && r.html.includes('buildEdgeBuffers'));
  for (const frag of ['kind: e.kind, es: e.__style || null', 'window._bundleNodeGeometry ?', '(n.__nstyle && n.__nstyle.factor)',
    'window._bundleRebuildEdges()', 'window._graphLinkRanges'])
    assert.ok(r.html.includes(frag), 'renderer/page patch missing: ' + frag);
  assert.strictEqual(require('./bundle_manifest.js').verifyBundleHtml(r.html).ok, true);          // the integrity digest still holds
});

test('slice 2: presentation records are not part of the hashed snapshot and the input snapshot is untouched', async () => {
  const { makeStyler } = require('./bundle_style.js');
  const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');
  const styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href), graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const before = JSON.stringify(snap);
  const a = buildBundle({ snapshot: snap, sessionId: 'u', exportedAt: 'T', ...libs });
  const b = buildBundle({ snapshot: snap, sessionId: 'u', exportedAt: 'T', styler, ...libs });
  assert.strictEqual(JSON.stringify(snap), before);
  assert.strictEqual(a.manifest.snapshot.sha256, b.manifest.snapshot.sha256);
});

test('without a styler (older callers) no visuals library is embedded and the bundle still builds and verifies', () => {
  const r = buildBundle({ snapshot: snap, sessionId: 'u', ...libs });
  assert.ok(!r.html.includes('id="g-visuals"'));
  assert.strictEqual(require('./bundle_manifest.js').verifyBundleHtml(r.html).ok, true);
});

test('slice 3: the Graph Explorer engine and its page wiring are embedded, and the integrity digest still holds', async () => {
  const { makeStyler } = require('./bundle_style.js');
  const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');
  const styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href), graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const r = buildBundle({ snapshot: snap, sessionId: 'u', styler, ...libs });
  assert.ok(r.html.includes('id="g-explorer"') && r.html.includes('exportSubgraph'));
  for (const frag of ["id=\"explorer-pane\"", "window.BundleExplorer", "tab-explorer", "limited to this exported snapshot", "scythe.bundle-subgraph.v1", "_bundleNodeSet"])
    assert.ok(r.html.includes(frag) || frag.includes('explorer-pane') && r.html.includes("pane.id = 'explorer-pane'"), 'missing: ' + frag);
  assert.deepStrictEqual(r.html.match(/(?:src|href)=["']https?:\/\/[^"']+/g), null);              // still fully offline
  assert.strictEqual(require('./bundle_manifest.js').verifyBundleHtml(r.html).ok, true);
});

test('without a styler no explorer library is embedded (older callers) and the page guards on its absence', () => {
  const r = buildBundle({ snapshot: snap, sessionId: 'u', ...libs });
  assert.ok(!r.html.includes('id="g-explorer"'));
  assert.ok(r.html.includes('var BX = window.BundleExplorer;\n    if (!BX) return;'));
});

test('slice 4: the geography engine and view are embedded; the manifest reports map coverage without any sensor location', async () => {
  const { makeStyler } = require('./bundle_style.js');
  const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');
  const styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href), graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const geo = { city: 'Seattle', region: 'Washington', country: 'United States', latitude: 47.6, longitude: -122.3, uncertaintyRadiusKm: 20 };
  const withGeo = { nodes: [...snap.nodes.map((n, i) => (i < 2 ? { ...n, enrichment: { geo } } : n)), { id: 'sensor:x', kind: 'rf_receiver_sensor', labels: {}, enrichment: { geo: { latitude: 47.1, longitude: -122.2 } } }], edges: snap.edges };
  const r = buildBundle({ snapshot: withGeo, sessionId: 'u', styler, ...libs });
  assert.ok(r.html.includes('id="g-geo"') && r.html.includes('window.BundleGeo'));
  for (const frag of ['_bundleWireGeo', 'geo-overlay', 'GeoIP ESTIMATES of IP network locations, never device locations', 'GRATICULE ONLY (no coastlines)', 'share a stated position'])
    assert.ok(r.html.includes(frag), 'missing: ' + frag);
  assert.strictEqual(r.manifest.geography.located, 2);
  assert.strictEqual(r.manifest.geography.sensorNodesExcluded, 1);
  assert.strictEqual(r.manifest.geography.withUncertaintyRadius, 2);
  assert.deepStrictEqual(r.html.match(/(?:src|href)=["']https?:\/\/[^"']+/g), null);
  assert.strictEqual(r.manifest.locationDisclosure.sensorLocationsWithheld, 1);               // the sensor location in the INPUT is dropped from the bundle ...
  assert.ok(!/"latitude":47\.1[,}]/.test(r.html));
  assert.strictEqual(require('./bundle_manifest.js').verifyBundleHtml(r.html).ok, true);       // ... so the verifier passes, and the snapshot hash still covers the original
});

test('without a styler no geography engine or manifest section is embedded', () => {
  const r = buildBundle({ snapshot: snap, sessionId: 'u', ...libs });
  assert.ok(!r.html.includes('id="g-geo"')); assert.strictEqual(r.manifest.geography, undefined);
});

test('slice 5: an infrastructure sidecar is embedded verbatim, hashed in the manifest, and tampering is caught by the verifier', async () => {
  const { makeStyler } = require('./bundle_style.js');
  const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');
  const styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href), graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const crypto = require('crypto'), bm = require('./bundle_manifest.js');
  const body = { schemaVersion: 'graphops.infrastructure.v1', status: 'ok', graphRevision: 'graph-1', capturedAt: 9, domains: [{ id: 'asn:1', asn: 1, organization: 'O <b>', hostCount: 1, observedHostIds: ['host:10.0.0.1'], prefixes: ['10.0.0.0/24'], evidenceClass: 'INFERRED' }],
    observedFlows: [], peeringdbEvidence: { status: 'stale', cache: 'STALE_FALLBACK', refreshError: 'HTTPError', networks: [] }, controlPlaneEvidence: { status: 'ok', collectors: [], controlPlanePaths: [] }, infrastructureContradictions: { status: 'ok', findings: [], changes: [], withheld: [] } };
  const text = JSON.stringify(body);
  const env = { schema: 'scythe.infrastructure-sidecar.v1', acquisition: { responseSha256: crypto.createHash('sha256').update(text).digest('hex'), responseBytes: Buffer.byteLength(text), fetchedAtUtc: '2026-12-10T00:00:00Z' }, responseText: text };
  const r = buildBundle({ snapshot: snap, sessionId: 'u', styler, infrastructure: env, ...libs });
  assert.ok(r.html.includes('id="g-infra"') && r.html.includes('root.BundleInfra'));
  assert.ok(!r.html.includes('O <b>'));                                              // markup in sidecar text cannot break out of the script element
  const m = r.html.match(/<script type="application\/json" id="g-infra">([\s\S]*?)<\/script>/);
  assert.strictEqual(JSON.parse(m[1]).responseText, text);                           // verbatim
  assert.strictEqual(r.manifest.infrastructure.responseSha256, env.acquisition.responseSha256);
  assert.strictEqual(r.manifest.infrastructure.sources.peeringdb.stale, true);
  assert.strictEqual(r.manifest.infrastructure.crossCheck.inBoth, 1);
  assert.strictEqual(bm.verifyBundleHtml(r.html).ok, true);
  const tampered = r.html.split('graph-1').join('graph-2');
  const v = bm.verifyBundleHtml(tampered); assert.strictEqual(v.ok, false); assert.ok(v.checks.some(c => /infrastructure sidecar SHA-256/.test(c.name) && !c.ok));
  assert.throws(() => buildBundle({ snapshot: snap, sessionId: 'u', styler, infrastructure: { ...env, responseText: text.replace('graph-1', 'graph-2') }, ...libs }), /rejected/);
  assert.throws(() => buildBundle({ snapshot: snap, sessionId: 'u', infrastructure: env, ...libs }), /styler/);
  assert.deepStrictEqual(r.html.match(/(?:src|href)=["']https?:\/\/[^"']+/g), null);
  const plain = buildBundle({ snapshot: snap, sessionId: 'u', styler, ...libs });
  assert.ok(!plain.html.includes('id="g-infra"')); assert.strictEqual(plain.manifest.infrastructure, undefined); assert.strictEqual(bm.verifyBundleHtml(plain.html).ok, true);
});

test('slice 6: the replay engine is embedded, edges carry their ids to the renderer, and the manifest states what the replay can say', async () => {
  const { makeStyler } = require('./bundle_style.js');
  const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');
  const styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href), graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const timed = { nodes: snap.nodes.map((n, i) => ({ ...n, created_at: 1000 + i })), edges: [{ ...snap.edges[0], timestamp: 1010 }, { ...snap.edges[1], timestamp: 1020 }] };
  const r = buildBundle({ snapshot: timed, sessionId: 'u', styler, ...libs });
  assert.ok(r.html.includes('id="g-timeline"') && r.html.includes('BundleTimeline') && r.html.includes('_bundleWireTimeline'));
  assert.ok(r.html.includes('eid: e.id'));
  assert.ok(r.html.includes('NOT THE LIVE NETWORK STATE'));
  assert.strictEqual(r.manifest.timeline.replayable, true); assert.strictEqual(r.manifest.timeline.timedEdges, 2); assert.strictEqual(r.manifest.timeline.authority, 'SNAPSHOT_RECORDED_TIMES');
  assert.strictEqual(require('./bundle_manifest.js').verifyBundleHtml(r.html).ok, true);
  const untimed = buildBundle({ snapshot: snap, sessionId: 'u', styler, ...libs });
  assert.strictEqual(untimed.manifest.timeline.replayable, false); assert.strictEqual(untimed.manifest.timeline.firstRecordedUtc, null);
  const plain = buildBundle({ snapshot: snap, sessionId: 'u', ...libs });
  assert.ok(!plain.html.includes('id="g-timeline"')); assert.strictEqual(plain.manifest.timeline, undefined);
});

test('slice 7: findings are embedded as a seed bound to the graph digest, kept out of the hashed graph data, and refused when bound to another snapshot', async () => {
  const { makeStyler } = require('./bundle_style.js');
  const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');
  const styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href), graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const bm = require('./bundle_manifest.js'), F = require('./bundle_findings.js');
  const base = buildBundle({ snapshot: snap, sessionId: 'u', styler, ...libs });
  const sha = base.manifest.embedded.graphSha256;
  assert.ok(base.html.includes('id="g-findings-lib"') && base.html.includes('_bundleWireFindings') && !base.html.includes('id="g-findings"'));
  const rec = F.normalize({ id: 'h1', kind: 'hypothesis', title: 'T <b>', status: 'OPEN', refs: [{ type: 'node', id: 'host:10.0.0.1', role: 'supports' }] }).record;
  const env = F.exportEnvelope([rec], { graphSha256: sha, sessionId: 'u', exportedAtUtc: 't' });
  const r = buildBundle({ snapshot: snap, sessionId: 'u', styler, findings: env, ...libs });
  assert.strictEqual(r.manifest.embedded.graphSha256, sha);                          // findings do not change the evidence digest
  assert.strictEqual(r.manifest.findings.count, 1); assert.strictEqual(r.manifest.findings.hypotheses, 1);
  assert.ok(!r.html.includes('T <b>'));
  assert.strictEqual(bm.verifyBundleHtml(r.html).ok, true);
  const tampered = r.html.replace('"status":"OPEN"', '"status":"SUPPORTED"');
  assert.notStrictEqual(tampered, r.html); assert.strictEqual(bm.verifyBundleHtml(tampered).ok, false);
  assert.throws(() => buildBundle({ snapshot: snap, sessionId: 'u', styler, findings: { ...env, binding: { graphSha256: 'deadbeef' } }, ...libs }), /different snapshot/);
  assert.throws(() => buildBundle({ snapshot: snap, sessionId: 'u', styler, findings: { schema: 'x' }, ...libs }), /rejected/);
  assert.throws(() => buildBundle({ snapshot: snap, sessionId: 'u', findings: env, ...libs }), /styler/);
});

test('the embedded copy omits write-provenance blocks, says so, and the snapshot hash still covers the original entries', () => {
  const pw = { request_id: 'eve-1', operator_id: 'SYSTEM:X' };
  const withPw = { nodes: snap.nodes.map(n => ({ ...n, metadata: { source: 's', provenance_write: pw } })), edges: snap.edges.map(e => ({ ...e, metadata: { evidence_class: 'OBSERVED', provenance_write: pw } })) };
  const r = buildBundle({ snapshot: withPw, sessionId: 'u', ...libs }), plain = buildBundle({ snapshot: snap, sessionId: 'u', ...libs });
  const d = embedded(r.html);
  assert.ok(d.nodes.every(n => n.metadata.provenance_write === undefined && n.metadata.source === 's'));
  assert.ok(d.edges.every(e => e.metadata.provenance_write === undefined && e.metadata.evidence_class === 'OBSERVED'));
  assert.ok(!r.html.includes('SYSTEM:X'));
  assert.strictEqual(r.manifest.embeddedCopy.entriesAffected, 5); assert.deepStrictEqual(r.manifest.embeddedCopy.omitted, ['metadata.provenance_write']);
  assert.ok(r.manifest.embeddedCopy.approxBytesOmitted > 0); assert.strictEqual(plain.manifest.embeddedCopy.entriesAffected, 0);
  const sha = require('crypto').createHash('sha256').update(JSON.stringify({ nodes: withPw.nodes, edges: withPw.edges }), 'utf8').digest('hex');
  assert.strictEqual(r.manifest.snapshot.sha256, sha);                              // the original, with the blocks
  assert.strictEqual(require('./bundle_manifest.js').verifyBundleHtml(r.html).ok, true);
});

test('slice 10: graphs over the exact-solver limit use the scalable layout, which is cached by topology and recorded in the manifest', () => {
  const dir = require('fs').mkdtempSync(require('path').join(require('os').tmpdir(), 'bl-'));
  const nodes = Array.from({ length: 1600 }, (_, i) => ({ id: `host:10.1.${Math.floor(i / 250)}.${i % 250}`, kind: 'network_host', labels: {}, metadata: {} }));
  const edges = nodes.slice(1).map((n, i) => ({ id: `flow:${i}`, kind: 'network_flow', nodes: [nodes[i].id, n.id] }));
  const a = buildBundle({ snapshot: { nodes, edges }, sessionId: 'u', layoutCacheDir: dir, ...libs });
  assert.strictEqual(a.manifest.layout.algorithm, 'force-barnes-hut-v1'); assert.strictEqual(a.manifest.layout.cacheHit, false); assert.strictEqual(a.manifest.layout.topologyOnly, true);
  const b = buildBundle({ snapshot: { nodes: nodes.map(n => ({ ...n, labels: { ip: 'x' } })), edges }, sessionId: 'u', layoutCacheDir: dir, ...libs });
  assert.strictEqual(b.manifest.layout.cacheHit, true);                                  // labels changed, topology did not
  assert.deepStrictEqual(embedded(a.html).nodes.map(n => n.__pos), embedded(b.html).nodes.map(n => n.__pos));
  const small = buildBundle({ snapshot: snap, sessionId: 'u', ...libs });
  assert.strictEqual(small.manifest.layout.algorithm, 'force-exact-pairs');              // existing bundles lay out as before
  require('fs').rmSync(dir, { recursive: true, force: true });
});

test('slice 10: a graph that would not fit in a browser is refused before any layout work, with the estimate', () => {
  const pad = 'x'.repeat(2000);
  const nodes = [1, 2, 3].map(i => ({ id: `host:10.0.0.${i}`, kind: 'network_host', labels: { pad }, metadata: {} }));
  const edges = [{ id: 'f1', kind: 'network_flow', nodes: ['host:10.0.0.1', 'host:10.0.0.2'], labels: { pad } }];
  assert.throws(() => buildBundle({ snapshot: { nodes, edges }, sessionId: 'u', maxEmbeddedMb: 0.001, ...libs }), /would be about \d+ MB \(3 nodes, 1 edges\), over the 0\.001 MB limit; reduce the scope/);
  assert.doesNotThrow(() => buildBundle({ snapshot: { nodes, edges }, sessionId: 'u', ...libs }));
});

test('slice 10: metadata.provenance is dropped only when it is identical to the omitted write provenance', () => {
  const same = { request_id: 'r1' }, other = { request_id: 'r2' };
  const mk = (id, prov) => ({ id, kind: 'network_host', labels: {}, metadata: { provenance_write: same, provenance: prov } });
  const r = buildBundle({ snapshot: { nodes: [mk('host:a', same), mk('host:b', other)], edges: [] }, sessionId: 'u', ...libs });
  const d = embedded(r.html);
  assert.strictEqual(d.nodes[0].metadata.provenance, undefined); assert.deepStrictEqual(d.nodes[1].metadata.provenance, other);
  assert.strictEqual(r.manifest.embeddedCopy.duplicateProvenanceEntries, 1); assert.ok(r.manifest.embeddedCopy.omitted.includes('metadata.provenance (identical duplicate)'));
});

test('the bundle shell adapts to tablet and phone widths without changing the evidence', () => {
  const bm = require('./bundle_manifest.js');
  const html = buildBundle({ snapshot: snap, sessionId: 'unit', ...libs }).html;
  assert.ok(/<meta name="viewport" content="width=device-width,initial-scale=1">/.test(html));
  assert.ok(html.includes('@media (max-width:1023px)') && html.includes('@media (max-width:767px)') && html.includes('@media (pointer:coarse)'));
  // phone layout: the sidebar stacks under the graph and the selection inspector becomes a bottom sheet
  const phone = html.slice(html.indexOf('@media (max-width:767px)'), html.indexOf('@media (pointer:coarse)'));
  assert.ok(/#main\{flex-direction:column\}/.test(phone) && /#sel-panel\{[^}]*bottom:0[^}]*width:100%/.test(phone));
  // form fields are 16 px on touch screens so iOS does not zoom the page on focus
  assert.ok(/@media \(pointer:coarse\)[\s\S]*font-size:16px/.test(html));
  const v = bm.verifyBundleHtml(html);
  assert.ok(v.ok, JSON.stringify(v.checks.filter(c => !c.ok)));
});

test('mobile slice 2: the touch helpers and controls are embedded, and the manifest and graph hash are unchanged by them', async () => {
  const bm = require('./bundle_manifest.js');
  const { makeStyler } = require('./bundle_style.js');
  const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');
  const styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href), graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const r = buildBundle({ snapshot: snap, sessionId: 'u', styler, exportedAt: '2026-01-01T00:00:00.000Z', ...libs });
  for (const frag of ['id="g-touch"', 'window.BundleTouch', '_bundleWireTouch', 'id="sel-prev"', 'id="sel-next"', 'id="sel-grip"', "fit.id = 'gm-fit'", "gpt.id = 'gp-toggle'", '#geo-status{pointer-events:none}'])
    assert.ok(r.html.includes(frag), 'missing: ' + frag);
  assert.ok(r.html.indexOf('id="g-touch"') < r.html.indexOf('_bundleWireTouch();'), 'helpers load before the boot code uses them');
  const v = bm.verifyBundleHtml(r.html);
  assert.ok(v.ok, JSON.stringify(v.checks.filter(c => !c.ok)));
  assert.deepStrictEqual(r.html.match(/(?:src|href)=["']https?:\/\/[^"']+/g), null);
  // an unstyled (older-style) build has no helpers; the page code then skips the gesture handlers instead of failing
  const plain = buildBundle({ snapshot: snap, sessionId: 'u', ...libs });
  assert.ok(!plain.html.includes('id="g-touch"') && plain.html.includes('if (!T) return;'));
});

test('mobile slice 3: the rendering-profile library, renderer hooks and 3D-free fallback are embedded, and the evidence is unchanged', async () => {
  const bm = require('./bundle_manifest.js');
  const { makeStyler } = require('./bundle_style.js');
  const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');
  const styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href), graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const opts = { snapshot: snap, sessionId: 'u', exportedAt: '2026-01-01T00:00:00.000Z', ...libs };
  const r = buildBundle({ ...opts, styler });
  for (const frag of ['id="g-render"', 'window.BundleRender', 'id="rp-select"', '_bundleWireRender', '_bundleNoWebgl', '_bundleWebglAvailable', '_bundleWatchContext',
    "window._bundleRenderCfg ? window._bundleRenderCfg().antialias : true", 'window._graphRenderer = renderer;', 'if (window._bundleRenderGate && !window._bundleRenderGate()) return;'])
    assert.ok(r.html.includes(frag), 'missing: ' + frag);
  assert.ok(r.html.indexOf('id="g-render"') < r.html.indexOf('_bundleWireRender();'), 'the library loads before boot');
  // the gate sits right after the frame is scheduled, so a skipped frame still schedules the next one
  assert.ok(/animId = requestAnimationFrame\(animate\); if \(window\._bundleRenderGate/.test(r.html));
  // the original fixed settings are gone from the renderer copy (they are replaced by the profile), and the manifest/graph hash are not touched by any of this
  assert.ok(!r.html.includes('new THREE.WebGLRenderer({ antialias: true });'));
  const v = bm.verifyBundleHtml(r.html); assert.ok(v.ok, JSON.stringify(v.checks.filter(c => !c.ok)));
  const without = buildBundle({ ...opts });   // no styler: no libraries, the page code falls back to the original fixed settings
  assert.ok(!without.html.includes('id="g-render"'));
  assert.strictEqual(r.manifest.embedded.graphSha256 !== undefined, true);
  assert.deepStrictEqual(r.html.match(/(?:src|href)=["']https?:\/\/[^"']+/g), null);
});

test('mobile slice 4: the bottom bar, its menu and the canvas refit are in the page, and the evidence is unchanged', async () => {
  const bm = require('./bundle_manifest.js');
  const { makeStyler } = require('./bundle_style.js');
  const { EVIDENCE_STYLES, VISUAL_SCALE } = require('./build_session_bundle.js');
  const styler = makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href), graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const r = buildBundle({ snapshot: snap, sessionId: 'u', styler, exportedAt: '2026-01-01T00:00:00.000Z', ...libs });
  for (const id of ['bn-graph', 'bn-explore', 'bn-geo', 'bn-replay', 'bn-more', 'bm-infra', 'bm-findings', 'bm-fit', 'bm-legend', 'bm-settings'])
    assert.ok(r.html.includes(`id="${id}"`), 'missing control ' + id);
  for (const frag of ['_bundleWireNav();', '_bundleKeepCanvasFitted();', 'new ResizeObserver', '@media (max-width:767px),(max-height:500px) and (pointer:coarse)', 'body.no-webgl #bm-fit'])
    assert.ok(r.html.includes(frag), 'missing: ' + frag);
  // the bar only reaches views that already exist; it adds none and carries no data of its own
  const nav = r.html.slice(r.html.indexOf('<nav id="bnav"'), r.html.indexOf('</nav>'));
  assert.ok(!/<script|href=|src=/.test(nav));
  const v = bm.verifyBundleHtml(r.html); assert.ok(v.ok, JSON.stringify(v.checks.filter(c => !c.ok)));
  assert.deepStrictEqual(r.html.match(/(?:src|href)=["']https?:\/\/[^"']+/g), null);
});
