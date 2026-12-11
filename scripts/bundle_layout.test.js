'use strict';
const test = require('node:test');
const assert = require('node:assert');
const fs = require('fs');
const os = require('os');
const path = require('path');
const L = require('./bundle_layout.js');

const members = e => e.nodes;
function makeGraph(n, deg, seed = 7) {
  let s = seed >>> 0; const r = () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; };
  const nodes = Array.from({ length: n }, (_, i) => ({ id: 'n' + i })), edges = [];
  // clustered: ten communities, mostly intra-community edges
  for (let i = 0; i < n; i++) for (let k = 0; k < deg; k++) { const same = r() < 0.9, j = same ? (i - (i % 10) + Math.floor(r() * 10)) % n : Math.floor(r() * n); if (j !== i) edges.push({ id: 'e' + edges.length, nodes: ['n' + i, 'n' + j] }); }
  return { nodes, edges };
}
const dist = (p, q) => Math.hypot(p.x - q.x, p.y - q.y, p.z - q.z);

test('deterministic: the same topology gives identical positions', () => {
  const g = makeGraph(1800, 3), a = L.computeLayout(g.nodes, g.edges, members), b = L.computeLayout(g.nodes, g.edges, members);
  assert.deepStrictEqual(a.positions, b.positions);
  assert.strictEqual(a.info.algorithm, L.ALGORITHM); assert.strictEqual(a.info.iterations, 80);
});

test('positions are finite, bounded, and connected nodes sit closer than unconnected ones', () => {
  const g = makeGraph(2000, 3), { positions } = L.computeLayout(g.nodes, g.edges, members), P = L.paramsFor(2000);
  for (const id in positions) { const p = positions[id]; for (const k of 'xyz') { assert.ok(Number.isFinite(p[k])); assert.ok(Math.abs(p[k]) <= P.posClamp + 1e-9); } }
  const linked = g.edges.map(e => dist(positions[e.nodes[0]], positions[e.nodes[1]])), avgLinked = linked.reduce((a, b) => a + b, 0) / linked.length;
  let rnd = 0, c = 0; for (let i = 0; i < 4000; i++, c++) rnd += dist(positions['n' + (i * 7) % 2000], positions['n' + (i * 13 + 5) % 2000]);
  assert.ok(avgLinked < (rnd / c) * 0.7, `linked ${avgLinked.toFixed(1)} vs random ${(rnd / c).toFixed(1)}`);
});

test('co-located nodes, isolated nodes, duplicate edges, self loops and edges to unknown nodes do not break it', () => {
  const nodes = Array.from({ length: 1600 }, (_, i) => ({ id: 'n' + i }));
  const edges = [{ nodes: ['n0', 'n0'] }, { nodes: ['n1', 'n2'] }, { nodes: ['n2', 'n1'] }, { nodes: ['n1', 'nope'] }, { nodes: ['n3', 'n4', 'n5'] }];
  const { positions, info } = L.computeLayout(nodes, edges, members);
  assert.strictEqual(Object.keys(positions).length, 1600); assert.strictEqual(info.pairs, 3);        // n1-n2 once, n3-n4, n3-n5
  for (const id in positions) assert.ok(Number.isFinite(positions[id].x));
  const { x, y, z } = L.simulate(2000, new Int32Array(0), { ...L.paramsFor(2000), spread: 0, posClamp: 0, iterations: 3 });   // every body forced onto one point
  assert.ok(x.every(Number.isFinite) && y.every(Number.isFinite) && z.every(Number.isFinite));
});

test('cache is keyed by topology only: metadata changes hit it, topology changes miss it, corrupt entries are recomputed', () => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'lay-')), g = makeGraph(1700, 2);
  const a = L.computeLayout(g.nodes, g.edges, members, { cacheDir: dir }); assert.strictEqual(a.info.cacheHit, false);
  const withMeta = g.nodes.map(n => ({ ...n, label: 'changed', evidenceClass: 'INFERRED' })), reordered = g.edges.slice().reverse();
  const b = L.computeLayout(withMeta, reordered, members, { cacheDir: dir }); assert.strictEqual(b.info.cacheHit, true); assert.deepStrictEqual(b.positions, a.positions);
  const c = L.computeLayout(g.nodes, g.edges.slice(300), members, { cacheDir: dir }); assert.strictEqual(c.info.cacheHit, false);
  fs.writeFileSync(path.join(dir, a.info.cacheKey + '.json'), '{broken');
  const d = L.computeLayout(g.nodes, g.edges, members, { cacheDir: dir }); assert.strictEqual(d.info.cacheHit, false); assert.deepStrictEqual(d.positions, a.positions);
  fs.rmSync(dir, { recursive: true, force: true });
});

test('scales: 10,000 nodes and 178,000 edges lay out in well under the exact solver\'s time', { timeout: 300000 }, () => {
  const g = makeGraph(10000, 18), t0 = Date.now(), r = L.computeLayout(g.nodes, g.edges, members);
  const seconds = (Date.now() - t0) / 1000;
  assert.strictEqual(Object.keys(r.positions).length, 10000);
  assert.ok(seconds < 120, `took ${seconds}s`);                                                // the exact solver needs roughly 40 minutes here (50M pairs x 80 iterations)
});
