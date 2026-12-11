/*
 * Offline Graph Explorer engine for the session bundle (Hypergraph Bundle V2, slice 3).
 * Plain ES5, no dependencies: the same source is embedded in the bundle and unit-tested under node.
 *
 * Everything here answers questions about the EXPORTED SNAPSHOT ONLY. Every result carries a scope record saying so; nothing
 * is fetched, nothing is added, no evidence class is assigned or promoted, and derived GeoIP city context is never treated as an
 * observed link (it is excluded from neighbourhoods, degree and components unless explicitly requested).
 */
(function (root) {
  var DERIVED_EDGE = { geoip_city_membership: 1 };
  var DERIVED_NODE = { geographic_city_context: 1 };
  var MAX_NEIGHBOURHOOD = 5000;

  function str(v) { return v === undefined || v === null ? '' : String(v); }
  function members(e) {
    var raw = Array.isArray(e.nodes) ? e.nodes : Array.isArray(e.members) ? e.members : [];
    return raw.filter(function (x) { return typeof x === 'string' && x; });
  }
  function toMs(v) {
    var n = Number(v); if (!isFinite(n) || n <= 0) return null;
    return n > 1e10 ? n : n * 1000;
  }
  function labelOf(n) {
    var l = n.labels || {};
    return str(l.ip || l.name || l.port || n.id);
  }

  function nodeHaystack(n) {
    var parts = [n.id, n.kind], l = n.labels || {}, k;
    for (k in l) parts.push(k + ':' + str(l[k]));
    var en = n.enrichment || {}, net = en.network, geo = en.geo;
    if (net) parts.push('asn:' + str(net.asn), 'as' + str(net.asn), 'org:' + str(net.organization), 'prefix:' + str(net.prefix));
    if (geo) parts.push('city:' + str(geo.city), 'region:' + str(geo.region), 'country:' + str(geo.country || geo.countryCode));
    return parts.join(' \n').toLowerCase();
  }
  function edgeHaystack(e) {
    var parts = [e.id, e.kind], l = e.labels || {}, k, st = e.__style;
    for (k in l) parts.push(k + ':' + str(l[k]));
    if (st) parts.push('type:' + str(st.typeLabel), 'type:' + str(st.type));
    return parts.join(' \n').toLowerCase();
  }
  function portsOf(e) {
    var l = e.labels || {}, out = [];
    ['src_port', 'dest_port', 'dst_port'].forEach(function (k) { var n = Number(l[k]); if (l[k] !== '' && l[k] != null && isFinite(n)) out.push(n); });
    return out;
  }
  function evidenceOf(x) { return typeof x.evidenceClass === 'string' && x.evidenceClass ? x.evidenceClass.toUpperCase() : 'UNCLASSIFIED'; }

  /** Build the index once; every query is a scan over compact per-node records (linear, adequate for tens of thousands of nodes). */
  function buildIndex(nodes, edges, meta) {
    var byId = {}, recs = [], i;
    for (i = 0; i < nodes.length; i++) {
      var n = nodes[i];
      var r = { id: n.id, node: n, kind: n.kind || '', label: labelOf(n), hay: nodeHaystack(n), evidence: evidenceOf(n), derived: !!DERIVED_NODE[n.kind],
        observedMs: toMs(n.observedAt), adj: {}, degree: 0, edgeIdx: [], hyper: [], ports: {}, protos: {}, types: {} };
      byId[n.id] = r; recs.push(r);
    }
    var erecs = [];
    for (i = 0; i < edges.length; i++) {
      var e = edges[i], m = members(e), l = e.labels || {};
      var er = { i: i, id: e.id, edge: e, kind: e.kind || '', members: m, hay: edgeHaystack(e), evidence: evidenceOf(e), derived: !!DERIVED_EDGE[e.kind],
        ports: portsOf(e), proto: str(l.proto).toLowerCase(), type: e.__style && e.__style.type ? e.__style.type : null, layer: e.__style ? e.__style.layer : null };
      erecs.push(er);
      var valid = m.filter(function (x) { return byId[x]; });
      for (var a = 0; a < valid.length; a++) {
        var ra = byId[valid[a]]; ra.edgeIdx.push(i);
        if (m.length > 2) ra.hyper.push(i);
        er.ports.forEach(function (p) { ra.ports[p] = 1; });
        if (er.proto) ra.protos[er.proto] = 1;
        if (er.type) ra.types[er.type] = 1;
      }
      if (er.derived) continue;                                  // derived context: not an observed link
      for (a = 1; a < valid.length; a++) {
        if (valid[0] === valid[a]) continue;
        var A = byId[valid[0]], B = byId[valid[a]];
        if (!A.adj[B.id]) { A.adj[B.id] = 1; A.degree++; }
        if (!B.adj[A.id]) { B.adj[A.id] = 1; B.degree++; }
      }
    }
    var withTime = recs.filter(function (r) { return r.observedMs !== null; }).length;
    return { byId: byId, nodes: recs, edges: erecs, meta: meta || {}, timeCoverage: { nodesWithObservedAt: withTime, nodes: recs.length } };
  }

  function scope(ix, extra) {
    var s = { nodes: ix.nodes.length, edges: ix.edges.length, derivedNodes: ix.nodes.filter(function (r) { return r.derived; }).length,
      note: 'Results are limited to this exported snapshot (' + ix.nodes.length + ' nodes, ' + ix.edges.length + ' edges); they say nothing about the rest of the SCYTHE instance or its current state.' };
    if (ix.meta && ix.meta.snapshotSha256) s.snapshotSha256 = ix.meta.snapshotSha256;
    for (var k in extra) s[k] = extra[k];
    return s;
  }

  /** Field operators: ip: asn: org: prefix: port: proto: kind: city: country: type: id: ; bare words must all match (AND). Quoted phrases supported. */
  function parseQuery(text) {
    var out = { words: [], fields: [] }, re = /(?:([a-z_]+):)?(?:"([^"]*)"|(\S+))/gi, m;
    text = str(text);
    while ((m = re.exec(text))) {
      var v = (m[2] !== undefined ? m[2] : m[3]).toLowerCase(); if (!v) continue;
      if (m[1] && /^(ip|asn|org|prefix|port|proto|kind|city|region|country|type|id|label)$/i.test(m[1])) out.fields.push({ f: m[1].toLowerCase(), v: v });
      else out.words.push((m[1] ? m[1] + ':' : '') + v);
    }
    return out;
  }

  function matchNodeFields(r, q) {
    for (var i = 0; i < q.fields.length; i++) {
      var f = q.fields[i], ok;
      if (f.f === 'port') ok = !!r.ports[Number(f.v)];
      else if (f.f === 'proto') ok = !!r.protos[f.v];
      else if (f.f === 'type') ok = Object.keys(r.types).some(function (t) { return t.toLowerCase().indexOf(f.v) >= 0; });
      else if (f.f === 'ip') ok = r.id.toLowerCase().indexOf(f.v) >= 0 || r.hay.indexOf('ip:' + f.v) >= 0;
      else if (f.f === 'asn') ok = r.hay.indexOf('asn:' + f.v.replace(/^as/, '')) >= 0 || r.hay.indexOf('as' + f.v.replace(/^as/, '')) >= 0;
      else if (f.f === 'label') ok = r.label.toLowerCase().indexOf(f.v) >= 0;
      else if (f.f === 'id') ok = r.id.toLowerCase().indexOf(f.v) >= 0;
      else if (f.f === 'kind') ok = r.kind.toLowerCase().indexOf(f.v) >= 0;
      else ok = r.hay.indexOf(f.f + ':' + f.v) >= 0;
      if (!ok) return false;
    }
    return true;
  }
  function matchEdgeFields(er, q) {
    for (var i = 0; i < q.fields.length; i++) {
      var f = q.fields[i], ok;
      if (f.f === 'port') ok = er.ports.indexOf(Number(f.v)) >= 0;
      else if (f.f === 'proto') ok = er.proto === f.v;
      else if (f.f === 'type') ok = er.hay.indexOf('type:' + f.v) >= 0;
      else if (f.f === 'kind') ok = er.kind.toLowerCase().indexOf(f.v) >= 0;
      else if (f.f === 'id') ok = str(er.id).toLowerCase().indexOf(f.v) >= 0;
      else ok = er.hay.indexOf(f.f + ':' + f.v) >= 0;
      if (!ok) return false;
    }
    return true;
  }
  function inSet(set, id) { return !set || set[id]; }

  /**
   * params: { mode:'nodes'|'edges', text, kinds:[], evidence:'any'|CLASS|'UNCLASSIFIED', types:[], ports:[], protos:[], layers:[],
   *           observedFrom, observedTo (ms), minDegree, includeDerived, nodeSet:{id:1}, sort:'degree'|'label', page, pageSize }
   * node filters on type/port/proto mean "has at least one incident observed flow that matches".
   */
  function search(ix, p) {
    p = p || {};
    var q = parseQuery(p.text), mode = p.mode === 'edges' ? 'edges' : 'nodes', items = [], i;
    var pageSize = Math.max(1, Math.min(200, Number(p.pageSize) || 25));
    if (mode === 'nodes') {
      for (i = 0; i < ix.nodes.length; i++) {
        var r = ix.nodes[i];
        if (r.derived && !p.includeDerived) continue;
        if (!inSet(p.nodeSet, r.id)) continue;
        if (p.kinds && p.kinds.length && p.kinds.indexOf(r.kind) < 0) continue;
        if (p.evidence && p.evidence !== 'any' && r.evidence !== p.evidence) continue;
        if (p.minDegree && r.degree < p.minDegree) continue;
        if (p.observedFrom != null || p.observedTo != null) {
          if (r.observedMs === null) continue;                                    // no timestamp: cannot be placed in a range
          if (p.observedFrom != null && r.observedMs < p.observedFrom) continue;
          if (p.observedTo != null && r.observedMs > p.observedTo) continue;
        }
        if (p.types && p.types.length && !p.types.some(function (t) { return r.types[t]; })) continue;
        if (p.ports && p.ports.length && !p.ports.some(function (t) { return r.ports[t]; })) continue;
        if (p.protos && p.protos.length && !p.protos.some(function (t) { return r.protos[t]; })) continue;
        if (!matchNodeFields(r, q)) continue;
        var okw = true; for (var w = 0; w < q.words.length; w++) if (r.hay.indexOf(q.words[w]) < 0) { okw = false; break; }
        if (!okw) continue;
        items.push({ id: r.id, kind: r.kind, label: r.label, degree: r.degree, evidence: r.evidence, hyperedges: r.hyper.length, derived: r.derived });
      }
      items.sort(p.sort === 'label' ? function (a, b) { return a.label < b.label ? -1 : a.label > b.label ? 1 : 0; }
        : function (a, b) { return b.degree - a.degree || (a.label < b.label ? -1 : a.label > b.label ? 1 : 0); });
    } else {
      for (i = 0; i < ix.edges.length; i++) {
        var er = ix.edges[i];
        if (er.derived && !p.includeDerived) continue;
        if (p.nodeSet && !er.members.every(function (m) { return p.nodeSet[m]; })) continue;
        if (p.kinds && p.kinds.length && p.kinds.indexOf(er.kind) < 0) continue;
        if (p.evidence && p.evidence !== 'any' && er.evidence !== p.evidence) continue;
        if (p.layers && p.layers.length && p.layers.indexOf(er.layer) < 0) continue;
        if (p.types && p.types.length && p.types.indexOf(er.type) < 0) continue;
        if (p.ports && p.ports.length && !p.ports.some(function (t) { return er.ports.indexOf(t) >= 0; })) continue;
        if (p.protos && p.protos.length && p.protos.indexOf(er.proto) < 0) continue;
        if (!matchEdgeFields(er, q)) continue;
        var ok2 = true; for (var w2 = 0; w2 < q.words.length; w2++) if (er.hay.indexOf(q.words[w2]) < 0) { ok2 = false; break; }
        if (!ok2) continue;
        items.push({ index: er.i, id: er.id, kind: er.kind, members: er.members, evidence: er.evidence, type: er.type, derived: er.derived });
      }
    }
    var pages = Math.max(1, Math.ceil(items.length / pageSize)), page = Math.min(pages, Math.max(1, Number(p.page) || 1));
    return { mode: mode, total: items.length, page: page, pages: pages, pageSize: pageSize, items: items.slice((page - 1) * pageSize, page * pageSize),
      allIds: items.map(function (x) { return mode === 'nodes' ? x.id : x.index; }), scope: scope(ix, {}) };
  }

  /** Breadth-first neighbourhood over observed links. Derived city context is excluded unless includeDerived. Bounded. */
  function neighborhood(ix, ids, hops, o) {
    o = o || {}; hops = Math.max(0, Math.min(6, Number(hops) || 0));
    var seen = {}, byHop = [], frontier = [], i, truncated = false, count = 0;
    (Array.isArray(ids) ? ids : [ids]).forEach(function (id) { if (ix.byId[id] && !seen[id]) { seen[id] = 0; frontier.push(id); count++; } });
    byHop.push(frontier.slice());
    for (var h = 1; h <= hops && frontier.length && !truncated; h++) {
      var next = [];
      for (i = 0; i < frontier.length && !truncated; i++) {
        var r = ix.byId[frontier[i]], nb = Object.keys(r.adj);
        if (o.includeDerived) r.edgeIdx.forEach(function (ei) { var er = ix.edges[ei]; if (er.derived) er.members.forEach(function (m) { if (ix.byId[m] && !r.adj[m]) nb.push(m); }); });
        for (var j = 0; j < nb.length; j++) {
          if (seen[nb[j]] === undefined) {
            if (count >= MAX_NEIGHBOURHOOD) { truncated = true; break; }
            seen[nb[j]] = h; next.push(nb[j]); count++;
          }
        }
      }
      byHop.push(next); frontier = next;
    }
    var edgeIds = [];
    ix.edges.forEach(function (er) {
      if (er.derived && !o.includeDerived) return;
      if (er.members.length >= 2 && er.members.every(function (m) { return seen[m] !== undefined; })) edgeIds.push(er.i);
    });
    return { nodeIds: Object.keys(seen), byHop: byHop, edgeIndexes: edgeIds, truncated: truncated, limit: MAX_NEIGHBOURHOOD, scope: scope(ix, { hops: hops }) };
  }

  /** Connected components over observed links. Sorted by size; each node's component number is returned too. */
  function components(ix) {
    var comp = {}, list = [], i;
    for (i = 0; i < ix.nodes.length; i++) {
      var r = ix.nodes[i];
      if (r.derived || comp[r.id] !== undefined) continue;
      var id = list.length, stack = [r.id], ids = []; comp[r.id] = id;
      while (stack.length) {
        var cur = stack.pop(); ids.push(cur);
        var nb = Object.keys(ix.byId[cur].adj);
        for (var j = 0; j < nb.length; j++) if (comp[nb[j]] === undefined && !ix.byId[nb[j]].derived) { comp[nb[j]] = id; stack.push(nb[j]); }
      }
      list.push(ids);
    }
    var order = list.map(function (ids, k) { return { k: k, size: ids.length }; }).sort(function (a, b) { return b.size - a.size || a.k - b.k; });
    var sorted = order.map(function (o) { return { size: o.size, ids: list[o.k] }; });
    var remap = {}; order.forEach(function (o, n) { remap[o.k] = n; });
    var byNode = {}; Object.keys(comp).forEach(function (k) { byNode[k] = remap[comp[k]]; });
    return { components: sorted, byNode: byNode, count: sorted.length, scope: scope(ix, {}) };
  }

  function ranking(ix, n) {
    return ix.nodes.filter(function (r) { return !r.derived; }).sort(function (a, b) { return b.degree - a.degree || (a.id < b.id ? -1 : 1); })
      .slice(0, Math.max(1, n || 10)).map(function (r) { return { id: r.id, label: r.label, degree: r.degree, kind: r.kind }; });
  }

  function hyperedgesOf(ix, id) {
    var r = ix.byId[id]; if (!r) return [];
    return r.hyper.map(function (i) { var er = ix.edges[i]; return { index: i, id: er.id, kind: er.kind, size: er.members.length, members: er.members }; });
  }

  var PRESENTATION = { __pos: 1, __inspect: 1, __style: 1, __nstyle: 1 };
  function clean(o) { var c = {}, k; for (k in o) if (!PRESENTATION[k]) c[k] = o[k]; return c; }

  /** A subgraph for export: the selected nodes and only the edges whose members are all selected, in original form, with the scope stated. */
  function exportSubgraph(ix, nodeIds, info) {
    var set = {}; nodeIds.forEach(function (id) { if (ix.byId[id]) set[id] = 1; });
    var nodes = ix.nodes.filter(function (r) { return set[r.id]; }).map(function (r) { return clean(r.node); });
    var edges = ix.edges.filter(function (er) { return er.members.length >= 2 && er.members.every(function (m) { return set[m]; }); }).map(function (er) { return clean(er.edge); });
    return { schema: 'scythe.bundle-subgraph.v1', exportedFrom: { sessionId: info && info.sessionId || null, bundleSnapshotSha256: ix.meta && ix.meta.snapshotSha256 || null,
        bundleGraphSha256: ix.meta && ix.meta.graphSha256 || null },
      selection: { query: info && info.query || null, nodeCount: nodes.length, edgeCount: edges.length, derivedNodes: nodes.filter(function (n) { return DERIVED_NODE[n.kind]; }).length },
      note: 'A subset of a frozen snapshot, selected offline. Evidence classes are unchanged (an absent class stays absent); derived GeoIP city nodes and membership edges, if present, are INFERRED display context, not observations or device locations.',
      nodes: nodes, edges: edges };
  }

  var api = { buildIndex: buildIndex, search: search, parseQuery: parseQuery, neighborhood: neighborhood, components: components, ranking: ranking,
    hyperedgesOf: hyperedgesOf, exportSubgraph: exportSubgraph, MAX_NEIGHBOURHOOD: MAX_NEIGHBOURHOOD };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.BundleExplorer = api;
})(typeof window !== 'undefined' ? window : this);
