'use strict';
/*
 * Scalable 3D force layout for the session bundle (Hypergraph Bundle V2, slice 10).
 *
 * The page's own layout compares every pair of nodes on every iteration (quadratic); that is fine for the viewport but takes tens of minutes at 10,000
 * nodes. For larger graphs this uses a Barnes-Hut octree for the repulsion (about N log N per iteration) with the same constants, clamps and spring
 * model as the large-graph branch of the page's solver. Deterministic: the same ids, the same edge pairs and the same seed give the same positions.
 *
 * A layout depends only on topology (node ids and which pairs are connected), so it is cached by a digest of exactly that: changing labels, evidence
 * classes or times does not recompute it.
 */
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

const EXACT_LIMIT = 1500;                       // at or below this the page's exact solver is used, so existing bundles lay out as before
const ALGORITHM = 'force-barnes-hut-v1';

function seededRandom(seed) { let s = seed >>> 0; return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; }; }

/** Unique undirected connected pairs between known nodes (hyperedges connect their first member to the rest, as the page's solver does). */
function pairsOf(index, edges, members) {
  const seen = new Set(), out = [];
  for (const e of edges) {
    const m = members(e).filter(id => index.has(id));
    for (let i = 1; i < m.length; i++) {
      const a = index.get(m[0]), b = index.get(m[i]);
      if (a === b) continue;
      const k = a < b ? a * 4294967296 + b : b * 4294967296 + a;
      if (!seen.has(k)) { seen.add(k); out.push(a, b); }
    }
  }
  return Int32Array.from(out);
}

function cacheKey(ids, pairs, params) {
  const h = crypto.createHash('sha256');
  h.update(ALGORITHM + JSON.stringify(params) + '\n');
  for (let i = 0; i < ids.length; i++) h.update(ids[i] + '\n');
  const rows = [];
  for (let i = 0; i < pairs.length; i += 2) rows.push(pairs[i] < pairs[i + 1] ? pairs[i] + ',' + pairs[i + 1] : pairs[i + 1] + ',' + pairs[i]);
  rows.sort();
  h.update(rows.join(';'));
  return h.digest('hex').slice(0, 32);
}

function paramsFor(N) {
  const spread = Math.max(120, Math.sqrt(N) * 12);
  return { iterations: 80, repulsion: 600, attraction: 0.008, damping: 0.82, gravity: 0.015, theta: 0.9, spread, maxForce: spread * 0.5, maxVel: spread * 0.25, posClamp: spread * 8, seed: 1234567 };
}

function simulate(N, pairs, P) {
  const rnd = seededRandom(P.seed);
  const x = new Float64Array(N), y = new Float64Array(N), z = new Float64Array(N), vx = new Float64Array(N), vy = new Float64Array(N), vz = new Float64Array(N);
  for (let i = 0; i < N; i++) { x[i] = (rnd() - 0.5) * P.spread; y[i] = (rnd() - 0.5) * P.spread; z[i] = (rnd() - 0.5) * P.spread; }
  const cap = 4 * N + 64;                                         // octree cells: at most about 2N interior cells in practice; 4N is a safe bound with the depth limit
  const ccx = new Float64Array(cap), ccy = new Float64Array(cap), ccz = new Float64Array(cap), chalf = new Float64Array(cap);
  const cm = new Float64Array(cap), mx = new Float64Array(cap), my = new Float64Array(cap), mz = new Float64Array(cap);
  const kids = new Int32Array(cap * 8), head = new Int32Array(cap), isLeaf = new Uint8Array(cap), next = new Int32Array(N);
  const stack = new Int32Array(256 + 64);
  const MAXD = 40;

  function newCell(cx, cy, cz, half, cells) {
    const c = cells.n++; ccx[c] = cx; ccy[c] = cy; ccz[c] = cz; chalf[c] = half; cm[c] = 0; mx[c] = my[c] = mz[c] = 0; head[c] = -1; isLeaf[c] = 1;
    for (let k = 0; k < 8; k++) kids[c * 8 + k] = -1;
    return c;
  }
  function octant(c, bx, by, bz) { return (bx > ccx[c] ? 1 : 0) | (by > ccy[c] ? 2 : 0) | (bz > ccz[c] ? 4 : 0); }
  function insert(root, b, cells) {
    let c = root, depth = 0;
    for (;;) {
      cm[c] += 1; mx[c] += x[b]; my[c] += y[b]; mz[c] += z[b];
      if (isLeaf[c]) {
        if (head[c] === -1 || depth >= MAXD) { next[b] = head[c]; head[c] = b; return; }
        // split: push the resident bodies down, then continue inserting b
        const resident = head[c]; head[c] = -1; isLeaf[c] = 0;
        let r = resident;
        while (r !== -1) {
          const nx = next[r]; const o = octant(c, x[r], y[r], z[r]);
          let k = kids[c * 8 + o];
          if (k === -1) { const h = chalf[c] / 2; k = kids[c * 8 + o] = newCell(ccx[c] + (o & 1 ? h : -h), ccy[c] + (o & 2 ? h : -h), ccz[c] + (o & 4 ? h : -h), h, cells); }
          next[r] = head[k]; head[k] = r; cm[k] += 1; mx[k] += x[r]; my[k] += y[r]; mz[k] += z[r];
          r = nx;
        }
        // the children of c hold the old residents as leaves; fall through to descend with b
        // (a child that received several residents is itself a leaf holding a list; the loop below splits it lazily on the next insert)
      }
      const o = octant(c, x[b], y[b], z[b]);
      let k = kids[c * 8 + o];
      if (k === -1) { const h = chalf[c] / 2; k = kids[c * 8 + o] = newCell(ccx[c] + (o & 1 ? h : -h), ccy[c] + (o & 2 ? h : -h), ccz[c] + (o & 4 ? h : -h), h, cells); }
      c = k; depth++;
    }
  }

  const theta2 = P.theta * P.theta;
  for (let iter = 0; iter < P.iterations; iter++) {
    let minx = Infinity, miny = Infinity, minz = Infinity, maxx = -Infinity, maxy = -Infinity, maxz = -Infinity;
    for (let i = 0; i < N; i++) { if (x[i] < minx) minx = x[i]; if (x[i] > maxx) maxx = x[i]; if (y[i] < miny) miny = y[i]; if (y[i] > maxy) maxy = y[i]; if (z[i] < minz) minz = z[i]; if (z[i] > maxz) maxz = z[i]; }
    const half = Math.max(maxx - minx, maxy - miny, maxz - minz) / 2 + 1e-6, cells = { n: 0 };
    const root = newCell((minx + maxx) / 2, (miny + maxy) / 2, (minz + maxz) / 2, half, cells);
    for (let i = 0; i < N; i++) insert(root, i, cells);

    for (let i = 0; i < N; i++) {
      let fxs = 0, fys = 0, fzs = 0, sp = 0;
      stack[sp++] = root;
      while (sp > 0) {
        const c = stack[--sp];
        if (isLeaf[c]) {
          for (let b = head[c]; b !== -1; b = next[b]) {
            if (b === i) continue;
            let dx = x[i] - x[b], dy = y[i] - y[b], dz = z[i] - z[b];
            const dist = Math.sqrt(dx * dx + dy * dy + dz * dz) || 1, d = Math.max(dist, 2);
            let f = P.repulsion / (d * d); if (f > P.maxForce) f = P.maxForce;
            fxs += dx / dist * f; fys += dy / dist * f; fzs += dz / dist * f;
          }
          continue;
        }
        const m = cm[c], dx = x[i] - mx[c] / m, dy = y[i] - my[c] / m, dz = z[i] - mz[c] / m, d2 = dx * dx + dy * dy + dz * dz, size = chalf[c] * 2;
        if (size * size < theta2 * d2) {                         // far enough: the cell acts as one body of mass m
          const dist = Math.sqrt(d2) || 1, d = Math.max(dist, 2);
          let f = P.repulsion / (d * d) * m; if (f > P.maxForce) f = P.maxForce;
          fxs += dx / dist * f; fys += dy / dist * f; fzs += dz / dist * f;
        } else {
          for (let k = 0; k < 8; k++) { const ch = kids[c * 8 + k]; if (ch !== -1) { if (sp >= stack.length) throw new Error('layout stack overflow'); stack[sp++] = ch; } }
        }
      }
      vx[i] += fxs; vy[i] += fys; vz[i] += fzs;
    }
    for (let p = 0; p < pairs.length; p += 2) {
      const a = pairs[p], b = pairs[p + 1];
      const dx = x[b] - x[a], dy = y[b] - y[a], dz = z[b] - z[a], dist = Math.sqrt(dx * dx + dy * dy + dz * dz) || 1;
      let f = (dist - 50) * P.attraction; if (Math.abs(f) > P.maxForce) f = Math.sign(f) * P.maxForce;
      const fx = dx / dist * f, fy = dy / dist * f, fz = dz / dist * f;
      vx[a] += fx; vy[a] += fy; vz[a] += fz; vx[b] -= fx; vy[b] -= fy; vz[b] -= fz;
    }
    for (let i = 0; i < N; i++) {
      vx[i] -= x[i] * P.gravity; vy[i] -= y[i] * P.gravity; vz[i] -= z[i] * P.gravity;
      vx[i] = Math.max(-P.maxVel, Math.min(P.maxVel, vx[i] * P.damping)); vy[i] = Math.max(-P.maxVel, Math.min(P.maxVel, vy[i] * P.damping)); vz[i] = Math.max(-P.maxVel, Math.min(P.maxVel, vz[i] * P.damping));
      x[i] = Math.max(-P.posClamp, Math.min(P.posClamp, x[i] + vx[i])); y[i] = Math.max(-P.posClamp, Math.min(P.posClamp, y[i] + vy[i])); z[i] = Math.max(-P.posClamp, Math.min(P.posClamp, z[i] + vz[i]));
    }
  }
  return { x, y, z };
}

/**
 * nodes: [{id}], edges: any, members(e) -> ids. opts: {cacheDir}. Returns { positions: {id:{x,y,z}}, info }.
 * info: { algorithm, nodes, pairs, iterations, cacheHit, cacheKey, seconds }.
 */
function computeLayout(nodes, edges, members, opts) {
  opts = opts || {};
  const t0 = Date.now(), index = new Map();
  nodes.forEach((n, i) => index.set(n.id, i));
  const pairs = pairsOf(index, edges, members), P = paramsFor(nodes.length), ids = nodes.map(n => n.id);
  const key = cacheKey(ids, pairs, P), file = opts.cacheDir ? path.join(opts.cacheDir, key + '.json') : null;
  const info = { algorithm: ALGORITHM, nodes: nodes.length, pairs: pairs.length / 2, iterations: P.iterations, cacheHit: false, cacheKey: key };
  if (file && fs.existsSync(file)) {
    try {
      const c = JSON.parse(fs.readFileSync(file, 'utf8')), positions = {};
      if (c.key === key && c.algorithm === ALGORITHM && c.coords.length === ids.length * 3) {
        ids.forEach((id, i) => { positions[id] = { x: c.coords[3 * i], y: c.coords[3 * i + 1], z: c.coords[3 * i + 2] }; });
        return { positions, info: { ...info, cacheHit: true, seconds: (Date.now() - t0) / 1000 } };
      }
    } catch (e) { /* an unreadable cache entry is recomputed */ }
  }
  const s = simulate(nodes.length, pairs, P), positions = {}, coords = [];
  ids.forEach((id, i) => {
    const px = isFinite(s.x[i]) ? s.x[i] : 0, py = isFinite(s.y[i]) ? s.y[i] : 0, pz = isFinite(s.z[i]) ? s.z[i] : 0;
    positions[id] = { x: px, y: py, z: pz }; coords.push(px, py, pz);
  });
  if (file) {
    fs.mkdirSync(opts.cacheDir, { recursive: true });
    const tmp = file + '.' + process.pid + '.tmp';
    fs.writeFileSync(tmp, JSON.stringify({ key, algorithm: ALGORITHM, params: P, coords }));
    fs.renameSync(tmp, file);
  }
  return { positions, info: { ...info, seconds: (Date.now() - t0) / 1000 } };
}

module.exports = { EXACT_LIMIT, ALGORITHM, computeLayout, pairsOf, cacheKey, paramsFor, simulate };
