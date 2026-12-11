'use strict';
/*
 * Evidence contract helpers for the offline session-graph bundle (Hypergraph Bundle V2, slice 1).
 *
 *  - edgeMembers / normalizeEdges: one canonical reading of an edge's members (nodes | members | src,dst | source,target), and
 *    referential integrity: an edge with fewer than two members, or a member that is not in the graph, is omitted and reported
 *    (never silently drawn or dropped).
 *  - graphStats: separates observed snapshot content from derived display context (INFERRED city nodes and membership edges),
 *    and counts flows, hyperedges and derived relationships separately.
 *  - neighborhoods: direct / second / third-degree neighbour counts over the observed links only.
 *  - buildManifest / embedManifest / verifyBundleHtml: a versioned manifest with SHA-256 digests, embedded in the bundle, plus a
 *    verifier (CLI) and an in-page check (Web Crypto) so a bundle that was edited after export says so.
 *
 * Nothing here upgrades an evidence class: a node with no evidenceClass stays unclassified.
 */
const crypto = require('crypto');

const SCHEMA = 'scythe.session-bundle.v2';
const DERIVED_NODE_KINDS = new Set(['geographic_city_context']);
const DERIVED_EDGE_KINDS = new Set(['geoip_city_membership']);
const NEIGHBOURHOOD_NODE_LIMIT = 20000;           // beyond this the second/third-degree counts are not computed (reported as null)
const G_DATA_RE = /(<script[^>]*id="g-data"[^>]*>)([\s\S]*?)(<\/script>)/;
const G_MANIFEST_RE = /<script[^>]*id="g-manifest"[^>]*>([\s\S]*?)<\/script>/;

function sha256Hex(text) { return crypto.createHash('sha256').update(text, 'utf8').digest('hex'); }

function edgeMembers(e) {
  if (!e || typeof e !== 'object') return [];
  const raw = Array.isArray(e.nodes) ? e.nodes : Array.isArray(e.members) ? e.members
    : [e.src !== undefined && e.src !== null ? e.src : e.source, e.dst !== undefined && e.dst !== null ? e.dst : e.target];
  return raw.filter(x => typeof x === 'string' && x.length > 0);
}

function normalizeEdges(nodes, edges) {
  const ids = new Set(nodes.map(n => n.id));
  const kept = [], omitted = [];
  for (const e of edges) {
    const m = edgeMembers(e);
    if (m.length < 2) { omitted.push({ id: e && e.id, reason: 'fewer_than_two_members' }); continue; }
    if (!m.every(id => ids.has(id))) { omitted.push({ id: e.id, reason: 'member_not_in_graph' }); continue; }
    kept.push(Array.isArray(e.nodes) && e.nodes.length === m.length && e.nodes.every((x, i) => x === m[i]) ? e : { ...e, nodes: m });
  }
  return { edges: kept, omitted };
}

function graphStats(nodes, edges) {
  const kinds = {};
  for (const x of nodes.concat(edges)) kinds[x.kind || 'unknown'] = (kinds[x.kind || 'unknown'] || 0) + 1;
  const derivedNodes = nodes.filter(n => DERIVED_NODE_KINDS.has(n.kind));
  const derivedEdges = edges.filter(e => DERIVED_EDGE_KINDS.has(e.kind));
  const observed = edges.filter(e => !DERIVED_EDGE_KINDS.has(e.kind));
  const flows = observed.filter(e => e.kind === 'network_flow');
  const hyper = observed.filter(e => edgeMembers(e).length > 2);
  return {
    kinds, node_count: nodes.length, edge_count: edges.length,
    snapshot_node_count: nodes.length - derivedNodes.length, derived_node_count: derivedNodes.length,
    snapshot_edge_count: observed.length, derived_relationship_count: derivedEdges.length,
    flow_count: flows.length, hyperedge_count: hyper.length,
    total_flows: flows.length,                       // kept for older readers; it counts network_flow edges only
  };
}

function neighborhoods(nodes, edges) {
  const out = new Map();
  const adj = new Map(nodes.map(n => [n.id, new Set()]));
  for (const e of edges) {
    if (DERIVED_EDGE_KINDS.has(e.kind)) continue;     // derived city context is not an observed link
    const m = edgeMembers(e);
    for (let i = 1; i < m.length; i++) {
      if (adj.has(m[0]) && adj.has(m[i]) && m[0] !== m[i]) { adj.get(m[0]).add(m[i]); adj.get(m[i]).add(m[0]); }
    }
  }
  const deep = nodes.length <= NEIGHBOURHOOD_NODE_LIMIT;
  for (const n of nodes) {
    const a = adj.get(n.id);
    let hop2 = null, hop3 = null;
    if (deep) {
      const seen = new Set([n.id, ...a]);
      const second = new Set();
      for (const x of a) for (const y of adj.get(x)) if (!seen.has(y)) second.add(y);
      for (const y of second) seen.add(y);
      const third = new Set();
      for (const y of second) for (const z of adj.get(y)) if (!seen.has(z)) third.add(z);
      hop2 = second.size; hop3 = third.size;
    }
    out.set(n.id, { degree: a.size, hop2, hop3 });
  }
  return out;
}

const SENSOR_KINDS = new Set(['rf_receiver_sensor']);

/** The per-node inspector record. The sensor/operator location is withheld; nothing is classified that the snapshot did not classify. */
function inspectorRecord(node, hood, tooltipFn) {
  const safe = SENSOR_KINDS.has(node.kind)
    ? { ...node, enrichment: { ...(node.enrichment || {}), geo: undefined } } : node;
  return {
    evidence: typeof node.evidenceClass === 'string' && node.evidenceClass ? node.evidenceClass : null,
    degree: hood ? hood.degree : 0, hop2: hood ? hood.hop2 : null, hop3: hood ? hood.hop3 : null,
    tooltip: tooltipFn ? String(tooltipFn(safe) || '') : '',
  };
}

function containsSensorLocation(nodes) {
  return nodes.some(n => SENSOR_KINDS.has(n.kind) && n.enrichment && n.enrichment.geo && n.enrichment.geo.latitude != null);
}

function buildManifest({ sessionId, exportedAt, snapshotNodes, snapshotEdges, stats, omitted, cityContext, builder, nodes }) {
  const evidence = {};
  for (const n of nodes) { const c = n.evidenceClass || 'UNCLASSIFIED'; evidence[c] = (evidence[c] || 0) + 1; }
  return {
    schema: SCHEMA, exportedAt, builder, sessionId,
    snapshot: { nodeCount: snapshotNodes.length, edgeCount: snapshotEdges.length,
      sha256: sha256Hex(JSON.stringify({ nodes: snapshotNodes, edges: snapshotEdges })),
      note: 'sha256 of {"nodes":[...],"edges":[...]} exactly as the builder read them, before any derived context' },
    embedded: { nodeCount: stats.node_count, edgeCount: stats.edge_count, graphSha256: null,
      note: 'graphSha256 is the SHA-256 of the exact text of the g-data script element' },
    coverage: { observedNodes: stats.snapshot_node_count, observedEdges: stats.snapshot_edge_count,
      derivedNodes: stats.derived_node_count, derivedRelationships: stats.derived_relationship_count,
      flows: stats.flow_count, hyperedges: stats.hyperedge_count },
    derivedContext: cityContext ? { kind: 'INFERRED_GEOIP_CITY_CONTEXT', cityLimit: cityContext.cityLimit, membershipLimit: cityContext.membershipLimit,
      cityNodes: stats.derived_node_count, membershipEdges: stats.derived_relationship_count } : null,
    omittedEdges: { count: omitted.length, sample: omitted.slice(0, 20) },
    evidenceClasses: evidence,
    locationDisclosure: { sensorOrOperatorLocationIncluded: containsSensorLocation(nodes), geography: 'INFERRED GeoIP estimates; city nodes are centroids of host estimates, never device locations' },
    liveness: 'not captured: host liveness is never shown as current status',
  };
}

function escJson(obj) { return JSON.stringify(obj).replace(/</g, '\\u003c'); }

const VERIFIER = `(function(){
  function badge(text, ok){var h=document.getElementById('hdr');if(!h)return;var s=document.getElementById('hdr-integrity');
    if(!s){s=document.createElement('span');s.id='hdr-integrity';s.className='integrity';h.appendChild(s);}
    s.textContent=text;s.style.color=ok===true?'#2ecc71':ok===false?'#e74c3c':'#888';}
  function run(){
    var g=document.getElementById('g-data'),m=document.getElementById('g-manifest');
    if(!g||!m){badge('integrity: no manifest',null);return;}
    var man;try{man=JSON.parse(m.textContent);}catch(e){badge('integrity: manifest unreadable',false);return;}
    if(!window.crypto||!crypto.subtle){badge('integrity: not checked (no Web Crypto)',null);return;}
    crypto.subtle.digest('SHA-256',new TextEncoder().encode(g.textContent)).then(function(d){
      var hex=Array.prototype.map.call(new Uint8Array(d),function(b){return ('0'+b.toString(16)).slice(-2);}).join('');
      var ok=hex===(man.embedded&&man.embedded.graphSha256);
      badge(ok?'integrity: verified (SHA-256 '+hex.slice(0,12)+'…)':'integrity: FAILED - graph data differs from the manifest',ok);
    },function(){badge('integrity: not checked',null);});
  }
  if(document.readyState==='complete'||document.readyState==='interactive')setTimeout(run,0);else document.addEventListener('DOMContentLoaded',run);
})();`;

function embedManifest(html, manifest) {
  const m = html.match(G_DATA_RE);
  if (!m) throw new Error('g-data script element not found');
  const withHash = { ...manifest, embedded: { ...manifest.embedded, graphSha256: sha256Hex(m[2]) } };
  const inject = `\n<script type="application/json" id="g-manifest">${escJson(withHash)}</script>\n<script>${VERIFIER}</script>`;
  return { html: html.replace(G_DATA_RE, (all, a, b, c) => a + b + c + inject), manifest: withHash };
}

function memberRefsOk(graph) {
  const ids = new Set(graph.nodes.map(n => n.id));
  return graph.edges.every(e => { const m = edgeMembers(e); return m.length >= 2 && m.every(id => ids.has(id)); });
}

function verifyBundleHtml(html) {
  const checks = [];
  const add = (name, ok, detail) => checks.push({ name, ok: !!ok, detail });
  const g = html.match(G_DATA_RE), mm = html.match(G_MANIFEST_RE);
  add('graph data present', g, g ? '' : 'no g-data element');
  add('manifest present', mm, mm ? '' : 'no g-manifest element');
  if (!g || !mm) return { ok: false, checks };
  let man, graph;
  try { man = JSON.parse(mm[1]); } catch (e) { add('manifest parses', false, String(e)); return { ok: false, checks }; }
  try { graph = JSON.parse(g[2]); } catch (e) { add('graph data parses', false, String(e)); return { ok: false, checks }; }
  add('schema is ' + SCHEMA, man.schema === SCHEMA, String(man.schema));
  const digest = sha256Hex(g[2]);
  add('graph data SHA-256 matches the manifest', digest === (man.embedded || {}).graphSha256, digest);
  add('node and edge counts match the manifest', graph.nodes.length === man.embedded.nodeCount && graph.edges.length === man.embedded.edgeCount,
    `${graph.nodes.length}/${graph.edges.length} vs ${man.embedded.nodeCount}/${man.embedded.edgeCount}`);
  add('every edge has valid member references', memberRefsOk(graph), '');
  const derived = graph.nodes.filter(n => DERIVED_NODE_KINDS.has(n.kind));
  add('derived city nodes are all INFERRED', derived.every(n => n.evidenceClass === 'INFERRED'), `${derived.length} city nodes`);
  add('derived counts match the manifest', derived.length === man.coverage.derivedNodes, '');
  add('no sensor or operator location embedded', !containsSensorLocation(graph.nodes) && man.locationDisclosure.sensorOrOperatorLocationIncluded === false, '');
  const gi = html.match(/<script[^>]*id="g-infra"[^>]*>([\s\S]*?)<\/script>/);
  if (man.infrastructure || gi) {
    let env = null; try { env = gi ? JSON.parse(gi[1]) : null; } catch (e) { env = null; }
    add('infrastructure sidecar present and parses', env && man.infrastructure, '');
    if (env && man.infrastructure) {
      const d = sha256Hex(String(env.responseText));
      add('infrastructure sidecar SHA-256 matches the manifest and its own record', d === man.infrastructure.responseSha256 && d === (env.acquisition || {}).responseSha256, d);
    }
  }
  const gf = html.match(/<script[^>]*id="g-findings"[^>]*>([\s\S]*?)<\/script>/);
  if (man.findings || gf) {
    add('findings seed present and matches the manifest', gf && man.findings && sha256Hex(JSON.stringify(JSON.parse(gf[1]))) === man.findings.envelopeSha256, '');
  }
  add('no external URLs to load', html.match(/(?:src|href)=["']https?:\/\/[^"']+/g) === null, '');
  return { ok: checks.every(c => c.ok), checks };
}

module.exports = { SCHEMA, DERIVED_NODE_KINDS, DERIVED_EDGE_KINDS, sha256Hex, edgeMembers, normalizeEdges, graphStats, neighborhoods, inspectorRecord,
  containsSensorLocation, buildManifest, embedManifest, verifyBundleHtml, G_DATA_RE };
