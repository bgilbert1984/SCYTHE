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
