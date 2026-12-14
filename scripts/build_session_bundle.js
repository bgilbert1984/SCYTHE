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
const bm = require('./bundle_manifest.js');
const bs = require('./bundle_style.js');

const CITY_PROJECTION = path.join(__dirname, '..', 'scythe-web', 'cityContextProjection.js');
const EVIDENCE_STYLES = path.join(__dirname, '..', 'scythe-web', 'evidenceStyles.js');
const VISUAL_SCALE = path.join(__dirname, '..', 'scythe-web', 'graphVisualScale.js');
const VISUALS_LIB = path.join(__dirname, 'bundle_visuals.js');
const EXPLORER_LIB = path.join(__dirname, 'bundle_explorer.js');
const INFRA_LIB = path.join(__dirname, 'bundle_infra.js');
const TIMELINE_LIB = path.join(__dirname, 'bundle_timeline.js');
const FINDINGS_LIB = path.join(__dirname, 'bundle_findings.js');
const layoutLib = require('./bundle_layout.js');
const EMBED_FACTOR = 1.05;   // measured: embedded graph data / raw (slimmed) entries = 1.02 on a 3,000-node, 30,000-edge export; the margin covers presentation records
const GEO_LIB = path.join(__dirname, 'bundle_geo.js');
const TOUCH_LIB = path.join(__dirname, 'bundle_touch.js');
const RENDER_LIB = path.join(__dirname, 'bundle_render.js');
const ENTITY_TOOLTIP = path.join(__dirname, '..', 'scythe-web', 'graphEntityTooltip.js');
const BUILDER = { name: 'scripts/build_session_bundle.js', schema: bm.SCHEMA };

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

function buildBundle({ snapshot, sessionId, threeJs, orbitJs, seed = 1234567, pageHtml, projectCityContext, cityContext, tooltip, styler, exportedAt, infrastructure, findings, layoutCacheDir, maxEmbeddedMb = 200 }) {
  const snapshotNodes = snapshot.nodes || [], snapshotEdges = snapshot.edges || [];
  let graph = { nodes: snapshotNodes, edges: snapshotEdges };
  if (projectCityContext) graph = projectCityContext(graph);
  // the embedded copy omits the write-provenance blocks (metadata.provenance_write: request ids, operator ids, write fingerprints), which are audit data, not evidence the
  // views use; they dominate entry size. The snapshot hash in the manifest still covers the ORIGINAL entries, and the omission is recorded there.
  const omit = { field: 'metadata.provenance_write', entries: 0, bytes: 0, duplicates: 0, duplicateBytes: 0 };
  const slim = x => {
    if (!x || !x.metadata || x.metadata.provenance_write === undefined) return x;
    const pw = JSON.stringify(x.metadata.provenance_write);
    omit.entries++; omit.bytes += Buffer.byteLength(pw, 'utf8');
    const { provenance_write, ...rest } = x.metadata;
    // metadata.provenance is dropped ONLY when it is identical to the write-provenance just omitted (the live graph stores the same audit block twice); a different one is kept
    if (rest.provenance !== undefined && JSON.stringify(rest.provenance) === pw) { omit.duplicates++; omit.duplicateBytes += Buffer.byteLength(pw, 'utf8'); delete rest.provenance; }
    return { ...x, metadata: rest };
  };
  graph = { ...graph, nodes: graph.nodes.map(slim), edges: graph.edges.map(slim) };
  // the sensor/operator location is never embedded: the geo block is dropped from sensor nodes (the snapshot hash below still covers the original)
  let sensorLocationsWithheld = 0;
  const nodes = graph.nodes.map(n => {
    if (n && n.kind === 'rf_receiver_sensor' && n.enrichment && n.enrichment.geo) { sensorLocationsWithheld++; return { ...n, enrichment: { ...n.enrichment, geo: undefined } }; }
    return n;
  });
  const normalized = bm.normalizeEdges(nodes, graph.edges);      // one membership reading; omitted edges are reported
  const omitted = normalized.omitted;
  // presentation records come from the shared Regional modules; the snapshot objects themselves are not touched
  const edges = styler ? normalized.edges.map(e => ({ ...e, __style: styler.edge(e) })) : normalized.edges;
  const math = Object.create(Math);
  math.random = seededRandom(seed);
  const ctx = { console, Math: math, JSON, Date,
    window: {}, document: { addEventListener() {}, getElementById() { return null; } } };
  vm.createContext(ctx);
  vm.runInContext(extractBuilderSource(pageHtml || fs.readFileSync(PAGE, 'utf8')) +
    '\n;this.pre=_precomputeGraphPositions;this.build=_buildSessionGraphBundle;', ctx);
  // refuse early, before any long computation, when the embedded graph could not be opened in a browser (the data is one string in one file)
  let estimated = 0; for (const n of nodes) estimated += JSON.stringify(n).length; for (const e of edges) estimated += JSON.stringify(e).length;
  estimated = Math.round(estimated * EMBED_FACTOR);
  if (estimated > maxEmbeddedMb * 1048576) {
    throw new Error(`the embedded graph would be about ${Math.round(estimated / 1048576)} MB (${nodes.length} nodes, ${edges.length} edges), over the ${maxEmbeddedMb} MB limit; reduce the scope (the viewport profile, or an investigation subgraph) or raise --max-embedded-mb knowingly`);
  }
  let layoutInfo;
  let pos;
  if (nodes.length > layoutLib.EXACT_LIMIT) {            // large graph: Barnes-Hut layout (the page's all-pairs solver would take tens of minutes), cached by topology
    const r = layoutLib.computeLayout(nodes, edges, bm.edgeMembers, { cacheDir: layoutCacheDir });
    pos = r.positions; layoutInfo = r.info;
  } else {
    const t0 = Date.now(); pos = ctx.pre(nodes, edges);
    layoutInfo = { algorithm: 'force-exact-pairs', nodes: nodes.length, pairs: null, iterations: nodes.length > 1000 ? 80 : nodes.length > 500 ? 120 : 160, cacheHit: false, seconds: (Date.now() - t0) / 1000 };
  }
  const hood = bm.neighborhoods(nodes, edges);
  const withPos = nodes.map(n => {
    const x = pos[n.id] ? { ...n, __pos: pos[n.id] } : { ...n };
    x.__inspect = bm.inspectorRecord(n, hood.get(n.id), tooltip);
    if (styler) x.__nstyle = styler.node(n);
    return x;
  });
  const stats = bm.graphStats(nodes, edges);
  const built = ctx.build(sessionId, withPos, edges, DEFAULT_KIND_COLORS, stats, threeJs, orbitJs);
  const manifest = bm.buildManifest({ sessionId: (sessionId || 'unknown').slice(0, 64), exportedAt: exportedAt || new Date().toISOString(), snapshotNodes, snapshotEdges,
    stats, omitted, cityContext: projectCityContext ? cityContext : null, builder: BUILDER, nodes });
  manifest.locationDisclosure.sensorLocationsWithheld = sensorLocationsWithheld;
  manifest.embeddedCopy = { omitted: [omit.field].concat(omit.duplicates ? ['metadata.provenance (identical duplicate)'] : []), entriesAffected: omit.entries, approxBytesOmitted: omit.bytes + omit.duplicateBytes, duplicateProvenanceEntries: omit.duplicates, estimatedEmbeddedBytes: estimated, note: 'audit data left out of the embedded copy; the snapshot sha256 covers the original entries' };
  manifest.layout = { ...layoutInfo, seconds: Math.round(layoutInfo.seconds * 10) / 10, topologyOnly: true, note: 'positions are a deterministic force layout; they carry no meaning beyond adjacency' };
  if (styler) { const TL = require('./bundle_timeline.js'); manifest.timeline = TL.coverage(TL.index(snapshotNodes, snapshotEdges)); }   // what the replay can say, from the snapshot's own recorded times
  if (styler) manifest.geography = require('./bundle_geo.js').coverage(snapshotNodes);   // coverage of the GeoIP estimates the map draws (host nodes of the snapshot only)
  let infraBlock = '';
  if (infrastructure && !styler) throw new Error('an infrastructure sidecar needs the shared styler (the Regional modules)');
  if (infrastructure) {   // offline sidecar: the Infrastructure Lens response exactly as captured, never rebuilt from GeoIP
    const cap = require('./capture_infrastructure_sidecar_check.js');
    const problems = cap.validateEnvelope(infrastructure);
    if (problems.length) throw new Error('infrastructure sidecar rejected: ' + problems.join('; '));
    const I = require('./bundle_infra.js'), body = JSON.parse(infrastructure.responseText);
    const src = I.sources(body), cc = I.crossCheck(snapshotNodes, body);
    manifest.infrastructure = { schema: infrastructure.schema, responseSha256: infrastructure.acquisition.responseSha256, responseBytes: infrastructure.acquisition.responseBytes,
      fetchedAtUtc: infrastructure.acquisition.fetchedAtUtc, graphRevision: body.graphRevision || null, lensCapturedAt: body.capturedAt || null,
      domains: (body.domains || []).length, observedFlows: (body.observedFlows || []).length, modeledPathCandidates: (body.modeledPathCandidates || []).length,
      sources: { peeringdb: { status: src.peeringdb.status, stale: src.peeringdb.stale, refreshError: src.peeringdb.refreshError, retrievedAt: src.peeringdb.retrievedAt },
        controlPlane: { status: src.controlPlane.status, collectors: src.controlPlane.collectors.length, paths: src.controlPlane.paths, lastError: src.controlPlane.lastError },
        contradictions: { status: src.contradictions.status, findings: src.contradictions.findings, withheldTests: src.contradictions.withheld.length } },
      crossCheck: { bundleHosts: cc.bundleHosts, sidecarListedHosts: cc.sidecarListedHosts, inBoth: cc.inBoth, compared: cc.compared, agree: cc.agree, disagree: cc.disagree.length },
      authority: body.authority || {}, note: 'embedded verbatim as captured; PeeringDB is self-reported, RIS is collector-vantage control-plane evidence, ASN ownership is inferred; no route or data-plane path is claimed' };
    infraBlock = `\n<script type="application/json" id="g-infra">${JSON.stringify(infrastructure).replace(/</g, '\\u003c').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029')}</script>`;
  }
  let findingsBlock = '';
  if (findings) {   // prior analyst findings travel with the bundle as a seed; they are bound to the graph digest and kept apart from the evidence
    if (!styler) throw new Error('findings need the shared styler');
    const FD = require('./bundle_findings.js'), graphSha = bm.sha256Hex(built.match(bm.G_DATA_RE)[2]);
    const imp = FD.importEnvelope(findings, graphSha);
    if (!imp.ok) throw new Error('findings rejected: ' + imp.problems.join('; '));
    if (!imp.bindingMatches) throw new Error('findings are bound to a different snapshot (' + (imp.boundTo || 'unbound').slice(0, 12) + ' vs ' + graphSha.slice(0, 12) + '); refusing to attach them');
    const env = FD.exportEnvelope(imp.findings, findings.binding), text = JSON.stringify(env);
    manifest.findings = { count: imp.findings.length, hypotheses: imp.findings.filter(f => f.kind === 'hypothesis').length, modelAuthored: imp.findings.filter(f => f.author === 'model').length,
      envelopeSha256: bm.sha256Hex(text), droppedOnImport: imp.problems.length, note: 'analyst statements about the snapshot; not evidence and not part of the hashed graph data' };
    findingsBlock = `\n<script type="application/json" id="g-findings">${text.replace(/</g, '\\u003c').replace(/\u2028/g, '\\u2028').replace(/\u2029/g, '\\u2029')}</script>`;
  }
  const out = bm.embedManifest(built, manifest);
  let html = out.html;
  if (styler) {   // the edge-geometry library is embedded so the bundle needs nothing else; older bundles simply lack it
    const lib = fs.readFileSync(VISUALS_LIB, 'utf8').replace(/<\/script/gi, '<\\/script');
    const geo = fs.readFileSync(GEO_LIB, 'utf8').replace(/<\/script/gi, '<\\/script');     // offline geography engine (GeoIP estimates only)
    const exp = fs.readFileSync(EXPLORER_LIB, 'utf8').replace(/<\/script/gi, '<\\/script');   // the offline Graph Explorer engine (snapshot-only queries)
    html = html.replace(/(<script[^>]*id="g-manifest"[^>]*>[\s\S]*?<\/script>)/, (all) => all + `\n<script id="g-visuals">${lib}</script>\n<script id="g-explorer">${exp}</script>\n<script id="g-geo">${geo}</script>\n<script id="g-render">${fs.readFileSync(RENDER_LIB, 'utf8').replace(/<\/script/gi, '<\\/script')}</script>\n<script id="g-touch">${fs.readFileSync(TOUCH_LIB, 'utf8').replace(/<\/script/gi, '<\\/script')}</script>\n<script id="g-timeline">${fs.readFileSync(TIMELINE_LIB, 'utf8').replace(/<\/script/gi, '<\\/script')}</script>\n<script id="g-findings-lib">${fs.readFileSync(FINDINGS_LIB, 'utf8').replace(/<\/script/gi, '<\\/script')}</script>${findingsBlock}\n<script id="g-infra-lib">${fs.readFileSync(INFRA_LIB, 'utf8').replace(/<\/script/gi, '<\\/script')}</script>${infraBlock}`);
  }
  return { html, manifest: out.manifest, omittedEdges: omitted, nodes: nodes.length, edges: edges.length };
}

async function main(argv) {
  const pos = [], opt = {};
  for (let i = 0; i < argv.length; i++) {
    if (argv[i] === '--city-context') {
      opt['city-context'] = /^\d+$/.test(argv[i + 1] || '') ? argv[++i] : '24';
    } else if (argv[i].startsWith('--')) opt[argv[i].slice(2)] = argv[++i]; else pos.push(argv[i]);
  }
  if (opt.verify) {
    const v = bm.verifyBundleHtml(fs.readFileSync(opt.verify, 'utf8'));
    for (const c of v.checks) console.log(`${c.ok ? 'PASS' : 'FAIL'}  ${c.name}${c.detail ? '  (' + c.detail + ')' : ''}`);
    console.log(v.ok ? 'bundle verified' : 'bundle FAILED verification');
    return v.ok ? 0 : 1;
  }
  if (pos.length !== 2 || !opt.three || !opt.orbit) {
    console.error('usage: build_session_bundle.js SNAPSHOT.json OUT.html --three three.min.js --orbit OrbitControls.js [--session-id ID] [--seed N]\n' +
      '                                [--city-context [LIMIT]] [--city-membership-limit N] [--infrastructure SIDECAR.json] [--findings FINDINGS.json] [--layout-cache DIR] [--max-embedded-mb N]   |   build_session_bundle.js --verify BUNDLE.html');
    return 2;
  }
  let projectCityContext, cityContext;
  if (opt['city-context']) {
    const { projectCityContext: project } = await import(pathToFileURL(CITY_PROJECTION).href);
    const cityLimit = Number(opt['city-context']);
    const membershipLimit = opt['city-membership-limit'] ? Number(opt['city-membership-limit']) : 5000;   // disclosed in the manifest
    cityContext = { cityLimit, membershipLimit };
    projectCityContext = graph => project(graph, { cityLimit, membershipLimit });
  }
  const { graphEntityTooltip } = await import(pathToFileURL(ENTITY_TOOLTIP).href);                          // the shared inspector text
  const styler = bs.makeStyler({ evidenceStyles: await import(pathToFileURL(EVIDENCE_STYLES).href),
    graphVisualScale: await import(pathToFileURL(VISUAL_SCALE).href) });
  const r = buildBundle({ projectCityContext, cityContext, tooltip: graphEntityTooltip, styler,
    snapshot: JSON.parse(fs.readFileSync(pos[0], 'utf8')),
    sessionId: opt['session-id'] || path.basename(path.dirname(path.resolve(pos[0]))),
    threeJs: fs.readFileSync(opt.three, 'utf8'), orbitJs: fs.readFileSync(opt.orbit, 'utf8'),
    seed: opt.seed ? Number(opt.seed) : undefined,
    layoutCacheDir: opt['layout-cache'], maxEmbeddedMb: opt['max-embedded-mb'] ? Number(opt['max-embedded-mb']) : undefined,
    findings: opt.findings ? JSON.parse(fs.readFileSync(opt.findings, 'utf8')) : undefined,
    infrastructure: opt.infrastructure ? JSON.parse(fs.readFileSync(opt.infrastructure, 'utf8')) : undefined,
  });
  fs.writeFileSync(pos[1], r.html);
  console.log(`wrote ${pos[1]}: ${r.nodes} nodes, ${r.edges} edges, ${r.html.length} bytes` +
    (r.omittedEdges.length ? `; ${r.omittedEdges.length} edges omitted (missing or unknown members)` : ''));
  return 0;
}

if (require.main === module) main(process.argv.slice(2)).then(code => process.exit(code));
module.exports = { buildBundle, EVIDENCE_STYLES, VISUAL_SCALE, CITY_PROJECTION, extractBuilderSource, DEFAULT_KIND_COLORS };
