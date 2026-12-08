#!/usr/bin/env node
'use strict';
/*
 * Build the "Session Hypergraph Offline Bundle" (self-contained HTML, three.js + embedded
 * graph JSON) from a hypergraph snapshot file, without a running server or a browser.
 *
 * It does NOT reimplement the bundle: it extracts _precomputeGraphPositions,
 * _buildSessionGraphBundle and renderSession3DGraph from command-ops-visualization.html at
 * run time and runs them in a vm sandbox, so the output tracks the page's own builder.
 *
 *   node scripts/build_session_bundle.js SNAPSHOT.json OUT.html \
 *        --three three.min.js --orbit OrbitControls.js [--session-id ID] [--seed N] \
 *        [--city-context [LIMIT]]
 *
 * The page inlines three@0.125.2 and its examples/js OrbitControls (UMD); pass those files.
 * Layout is seeded (default 1234567) so the same snapshot builds the same picture; the page
 * itself uses Math.random. --city-context adds the demo page's display-only INFERRED GeoIP
 * city nodes (scythe-web/cityContextProjection.js) for hosts whose nodes carry
 * enrichment.geo; produce that with scripts/enrich_snapshot_geo.py. City nodes are
 * estimates, never device locations. Kinds absent from the page's colour map get DEFAULT_KIND_COLORS.
 */
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const { pathToFileURL } = require('url');

const CITY_PROJECTION = path.join(__dirname, '..', 'scythe-web', 'cityContextProjection.js');

const PAGE = path.join(__dirname, '..', 'command-ops-visualization.html');
const START_MARK = '// Pre-compute force-directed 3D positions for bundle export.';
const END_FN = 'function renderSession3DGraph(';

const DEFAULT_KIND_COLORS = {
  network_host: '#2ecc71', network_multicast_group: '#9b59b6', recon_entity: '#f39c12',
  network_unspecified_address: '#636e72', network_flow: '#74b9ff',
  geographic_city_context: '#5de1c5', geoip_city_membership: '#2d6f63',
};

function extractBuilderSource(html) {
  const lines = html.split('\n');
  const start = lines.findIndex(l => l.includes(START_MARK));
  const fn = lines.findIndex(l => l.includes(END_FN));
  if (start < 0 || fn < start) throw new Error('bundle builder markers not found in command-ops-visualization.html');
  let end = -1;
  for (let i = fn + 1; i < lines.length; i++) if (lines[i] === '    }') { end = i; break; }
  if (end < 0) throw new Error('end of renderSession3DGraph not found');
  return lines.slice(start, end + 1).join('\n');
}

function seededRandom(seed) {
  let s = seed >>> 0;
  return () => { s = (Math.imul(s, 1664525) + 1013904223) >>> 0; return s / 4294967296; };
}

function buildBundle({ snapshot, sessionId, threeJs, orbitJs, seed = 1234567, pageHtml, projectCityContext }) {
  let graph = { nodes: snapshot.nodes || [], edges: snapshot.edges || [] };
  if (projectCityContext) graph = projectCityContext(graph);
  const nodes = graph.nodes, edges = graph.edges;
  const math = Object.create(Math);
  math.random = seededRandom(seed);
  const ctx = { console, Math: math, JSON, Date,
    window: {}, document: { addEventListener() {}, getElementById() { return null; } } };
  vm.createContext(ctx);
  vm.runInContext(extractBuilderSource(pageHtml || fs.readFileSync(PAGE, 'utf8')) +
    '\n;this.pre=_precomputeGraphPositions;this.build=_buildSessionGraphBundle;', ctx);
  const pos = ctx.pre(nodes, edges);
  const withPos = nodes.map(n => (pos[n.id] ? { ...n, __pos: pos[n.id] } : n));
  const kinds = {};
  for (const x of nodes.concat(edges)) kinds[x.kind || 'unknown'] = (kinds[x.kind || 'unknown'] || 0) + 1;
  const stats = { kinds, node_count: nodes.length, edge_count: edges.length, total_flows: edges.length };
  return { html: ctx.build(sessionId, withPos, edges, DEFAULT_KIND_COLORS, stats, threeJs, orbitJs),
    nodes: nodes.length, edges: edges.length };
}

async function main(argv) {
  const pos = [], opt = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--city-context') {
      opt['city-context'] = /^\d+$/.test(argv[i + 1] || '') ? argv[++i] : '24';
    } else if (argv[i].startsWith('--')) opt[argv[i].slice(2)] = argv[++i]; else pos.push(argv[i]);
  }
  if (pos.length !== 2 || !opt.three || !opt.orbit) {
    console.error('usage: build_session_bundle.js SNAPSHOT.json OUT.html --three three.min.js --orbit OrbitControls.js [--session-id ID] [--seed N]');
    return 2;
  }
  let projectCityContext;
  if (opt['city-context']) {
    const { projectCityContext: project } = await import(pathToFileURL(CITY_PROJECTION).href);
    const cityLimit = Number(opt['city-context']);
    projectCityContext = graph => project(graph, { cityLimit, membershipLimit: 5000 });
  }
  const r = buildBundle({ projectCityContext,
    snapshot: JSON.parse(fs.readFileSync(pos[0], 'utf8')),
    sessionId: opt['session-id'] || path.basename(path.dirname(path.resolve(pos[0]))),
    threeJs: fs.readFileSync(opt.three, 'utf8'), orbitJs: fs.readFileSync(opt.orbit, 'utf8'),
    seed: opt.seed ? Number(opt.seed) : undefined,
  });
  fs.writeFileSync(pos[1], r.html);
  console.log(`wrote ${pos[1]}: ${r.nodes} nodes, ${r.edges} edges, ${r.html.length} bytes`);
  return 0;
}

if (require.main === module) main(process.argv.slice(2)).then(code => process.exit(code));
module.exports = { buildBundle, CITY_PROJECTION, extractBuilderSource, DEFAULT_KIND_COLORS };
