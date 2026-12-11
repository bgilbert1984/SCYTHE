/*
 * Temporal replay for the session bundle (Hypergraph Bundle V2, slice 6). Plain ES5; embedded in the bundle and unit-tested under node.
 *
 * What this is: a replay of WHEN ENTRIES WERE RECORDED, using the timestamps the snapshot carries. At time T it shows the entries whose recorded
 * time is at or before T (cumulative), or inside a trailing window. What it is NOT: the graph's state at T. Entries that were merged, updated in
 * place, expired or removed before the export cannot be reconstructed, and an edge carries ONE recorded time (the snapshot does not say whether it
 * is the first or the latest observation of that flow). Entries without a usable time are never given one: they are counted, and shown or hidden
 * as a whole by an explicit switch. Derived city context follows its members; it has no time of its own.
 */
(function (root) {
  var DERIVED_NODE = 'geographic_city_context', DERIVED_EDGE = 'geoip_city_membership';

  function toMs(v) {
    if (v === null || v === undefined || v === '' || typeof v === 'boolean') return null;
    var n = Number(v); if (!isFinite(n) || n <= 0) return null;
    return n > 1e10 ? n : n * 1000;                                  // seconds or milliseconds since the epoch
  }
  function members(e) {
    var raw = Array.isArray(e.nodes) ? e.nodes : Array.isArray(e.members) ? e.members : [e.src != null ? e.src : e.source, e.dst != null ? e.dst : e.target];
    return raw.filter(function (x) { return x !== undefined && x !== null && x !== ''; }).map(String);
  }
  function edgeTime(e) {
    var t = toMs(e.timestamp); if (t !== null) return { t: t, basis: 'timestamp' };
    t = toMs(e.metadata && e.metadata.observed_at); return t !== null ? { t: t, basis: 'metadata.observed_at' } : { t: null, basis: null };
  }
  function nodeTime(n) {
    var t = toMs(n.created_at); if (t !== null) return { t: t, basis: 'created_at' };
    t = toMs(n.metadata && n.metadata.observed_at); return t !== null ? { t: t, basis: 'metadata.observed_at' } : { t: null, basis: null };
  }

  /** Index the snapshot once. Nothing is modified. */
  function index(nodes, edges) {
    var byId = {}, ns = [], es = [], i, min = Infinity, max = -Infinity, basis = { nodes: {}, edges: {} };
    for (i = 0; i < nodes.length; i++) {
      var n = nodes[i], nt = nodeTime(n), r = { id: n.id, t: nt.t, derived: n.kind === DERIVED_NODE, edges: [] };
      if (nt.t !== null && !r.derived) { basis.nodes[nt.basis] = (basis.nodes[nt.basis] || 0) + 1; }
      byId[n.id] = r; ns.push(r);
    }
    for (i = 0; i < edges.length; i++) {
      var e = edges[i], et = edgeTime(e), m = members(e).filter(function (x) { return byId[x]; });
      var er = { i: i, id: e.id, t: et.t, derived: e.kind === DERIVED_EDGE, members: m, hyper: m.length > 2 };
      if (et.t !== null && !er.derived) { basis.edges[et.basis] = (basis.edges[et.basis] || 0) + 1; if (et.t < min) min = et.t; if (et.t > max) max = et.t; }
      m.forEach(function (x) { byId[x].edges.push(er); });
      es.push(er);
    }
    ns.forEach(function (r) { if (r.t !== null && !r.derived) { if (r.t < min) min = r.t; if (r.t > max) max = r.t; } });
    return { nodes: ns, edges: es, byId: byId, min: isFinite(min) ? min : null, max: isFinite(max) ? max : null, basis: basis };
  }

  /**
   * The entries recorded at or before T (mode 'cumulative') or inside (T - windowMs, T] (mode 'window').
   * opts: { mode, windowMs, includeUntimed (default true) }
   * Returns { nodeSet: {id:1}, edgeHidden: {edgeId:1}, counts }.
   */
  function stateAt(idx, T, opts) {
    opts = opts || {};
    var win = opts.mode === 'window' && opts.windowMs > 0, inc = opts.includeUntimed !== false;
    function inTime(t) { return win ? (t <= T && t > T - opts.windowMs) : t <= T; }
    var nodeSet = {}, edgeHidden = {}, c = { edgesTotal: 0, edgesVisible: 0, nodesTotal: 0, nodesVisible: 0, untimedEdges: 0, untimedNodes: 0, viaEdgeOnly: 0, derivedVisible: 0, hyperedgesNotFiltered: 0, nodeRecordedAfterEdge: 0 };
    var visEdge = new Array(idx.edges.length), i;
    idx.edges.forEach(function (e, k) {
      if (e.derived) { visEdge[k] = null; return; }
      c.edgesTotal++; var v;
      if (e.t === null) { c.untimedEdges++; v = inc; } else v = inTime(e.t);
      if (e.hyper) c.hyperedgesNotFiltered++;
      visEdge[k] = v; if (v) c.edgesVisible++; else if (e.id !== undefined) edgeHidden[e.id] = 1;
    });
    var own = {};
    idx.nodes.forEach(function (n) {
      if (n.derived) return; c.nodesTotal++;
      var v;
      if (n.t === null) { c.untimedNodes++; v = inc; } else v = inTime(n.t);
      own[n.id] = v;
      if (v) nodeSet[n.id] = 1;
    });
    idx.edges.forEach(function (e, k) {          // an entry on a recorded edge must be drawn, whatever its own time says
      if (e.derived || !visEdge[k]) return;
      e.members.forEach(function (m) {
        var n = idx.byId[m]; if (n.derived) return;
        if (!nodeSet[m]) { nodeSet[m] = 1; c.viaEdgeOnly++; if (n.t !== null && n.t > T) c.nodeRecordedAfterEdge++; }
      });
    });
    idx.nodes.forEach(function (n) { if (!n.derived && nodeSet[n.id]) c.nodesVisible++; });
    idx.edges.forEach(function (e, k) {          // derived city context: visible iff a member it describes is visible; it has no time of its own
      if (!e.derived) return;
      var host = e.members.filter(function (m) { return !idx.byId[m].derived; }), city = e.members.filter(function (m) { return idx.byId[m].derived; });
      var v = host.some(function (m) { return nodeSet[m]; });
      if (v) { city.forEach(function (m) { if (!nodeSet[m]) { nodeSet[m] = 1; c.derivedVisible++; } }); } else if (e.id !== undefined) edgeHidden[e.id] = 1;
    });
    return { nodeSet: nodeSet, edgeHidden: edgeHidden, counts: c };
  }

  /** Counts of timed, non-derived edges per bin across the recorded span, for the scrubber. */
  function histogram(idx, bins) {
    var out = [], i; bins = Math.max(1, bins | 0);
    for (i = 0; i < bins; i++) out.push(0);
    if (idx.min === null || idx.max === idx.min) { if (idx.min !== null) idx.edges.forEach(function (e) { if (!e.derived && e.t !== null) out[0]++; }); return out; }
    var span = idx.max - idx.min;
    idx.edges.forEach(function (e) { if (e.derived || e.t === null) return; var b = Math.min(bins - 1, Math.floor((e.t - idx.min) / span * bins)); out[b]++; });
    return out;
  }

  /** What changed going from t0 to t1 (cumulative semantics): edges and nodes whose recorded time falls in (t0, t1]. */
  function delta(idx, t0, t1) {
    var a = 0, nn = 0;
    idx.edges.forEach(function (e) { if (!e.derived && e.t !== null && e.t > t0 && e.t <= t1) a++; });
    idx.nodes.forEach(function (n) { if (!n.derived && n.t !== null && n.t > t0 && n.t <= t1) nn++; });
    return { edgesRecorded: a, nodesRecorded: nn };
  }

  function atFraction(idx, f) { return idx.min === null ? null : idx.min + (idx.max - idx.min) * Math.min(1, Math.max(0, f)); }
  function fmtUtc(ms) { return ms === null || ms === undefined ? 'not recorded' : new Date(ms).toISOString().replace('T', ' ').replace(/\.\d+Z$/, 'Z'); }
  function fmtSpan(ms) {
    if (ms === null || ms === undefined || !isFinite(ms)) return 'not recorded';
    var s = Math.round(ms / 1000); if (s < 120) return s + ' s'; if (s < 7200) return Math.round(s / 60) + ' min'; if (s < 172800) return (Math.round(s / 360) / 10) + ' h'; return (Math.round(s / 8640) / 10) + ' d';
  }

  /** What the replay can and cannot say about this snapshot (also written to the manifest). */
  function coverage(idx) {
    var realE = idx.edges.filter(function (e) { return !e.derived; }), realN = idx.nodes.filter(function (n) { return !n.derived; });
    var te = realE.filter(function (e) { return e.t !== null; }).length, tn = realN.filter(function (n) { return n.t !== null; }).length;
    var hyper = realE.filter(function (e) { return e.hyper; }).length;
    return { edges: realE.length, timedEdges: te, untimedEdges: realE.length - te, nodes: realN.length, timedNodes: tn, untimedNodes: realN.length - tn, hyperedges: hyper,
      firstRecordedUtc: idx.min === null ? null : new Date(idx.min).toISOString(), lastRecordedUtc: idx.max === null ? null : new Date(idx.max).toISOString(),
      spanMs: idx.min === null ? null : idx.max - idx.min, timeBasis: { edges: idx.basis.edges, nodes: idx.basis.nodes },
      authority: 'SNAPSHOT_RECORDED_TIMES', replayable: te > 0 && idx.max > idx.min };
  }
  function boundary() {
    return 'RECORDED TIMES FROM THE SNAPSHOT, NOT THE LIVE NETWORK STATE: ENTRIES MERGED, UPDATED IN PLACE OR REMOVED BEFORE EXPORT CANNOT BE RECONSTRUCTED; ' +
      'AN EDGE CARRIES ONE RECORDED TIME (FIRST OR LATEST OBSERVATION IS NOT STATED); ENTRIES WITHOUT A TIME ARE NOT GIVEN ONE';
  }

  var api = { toMs: toMs, edgeTime: edgeTime, nodeTime: nodeTime, index: index, stateAt: stateAt, histogram: histogram, delta: delta, atFraction: atFraction, fmtUtc: fmtUtc, fmtSpan: fmtSpan, coverage: coverage, boundary: boundary };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.BundleTimeline = api;
})(typeof window !== 'undefined' ? window : this);
