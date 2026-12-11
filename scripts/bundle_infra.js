/*
 * Infrastructure grouping for the session bundle (Hypergraph Bundle V2, slice 5). Plain ES5; embedded in the bundle and unit-tested under node.
 *
 * Two sources are kept apart and labelled apart:
 *   SIDECAR   the Infrastructure Lens response captured from a live instance (scripts/capture_infrastructure_sidecar.py), embedded verbatim.
 *             Its own authority labels travel with it: ASN ownership INFERRED (local host/prefix database), PeeringDB SELF-REPORTED,
 *             RIS Live COLLECTOR-VANTAGE control-plane evidence, modeled paths NOT OBSERVED.
 *   SNAPSHOT  the per-host network enrichment already inside the snapshot (INFERRED, local database). Useful for grouping, but it is not the lens
 *             and is never presented as PeeringDB/RIS/flow evidence.
 * Nothing here is reconstructed from GeoIP, nothing is upgraded, and a stale or failed refresh stays visible.
 */
(function (root) {
  function str(v) { return v === undefined || v === null ? '' : String(v); }
  function num(v) { var n = Number(v); return isFinite(n) ? n : null; }
  function isHost(n) { return n && n.kind !== 'rf_receiver_sensor' && n.kind !== 'geographic_city_context'; }

  /** Group the snapshot's hosts by the network enrichment they carry. by: 'asn' | 'org' | 'prefix'. Hosts without it are counted, not guessed. */
  function hostGroups(nodes, by) {
    var g = {}, order = [], withNet = 0, hosts = 0;
    nodes.forEach(function (n) {
      if (!isHost(n)) return; hosts++;
      var net = n.enrichment && n.enrichment.network; if (!net || (net.asn == null && !net.organization && !net.prefix)) return; withNet++;
      var key = by === 'org' ? str(net.organization) || '(no organization)' : by === 'prefix' ? str(net.prefix) || '(no prefix)' : (net.asn != null ? 'AS' + net.asn : '(no ASN)');
      if (!g[key]) { g[key] = { key: key, label: key, asn: net.asn != null ? Number(net.asn) : null, orgs: {}, prefixes: {}, ids: [] }; order.push(key); }
      var x = g[key]; x.ids.push(n.id); if (net.organization) x.orgs[net.organization] = 1; if (net.prefix) x.prefixes[net.prefix] = 1; if (net.asn != null) x.asn = Number(net.asn);
    });
    var rows = order.map(function (k) { var x = g[k]; return { key: x.key, label: by === 'asn' && Object.keys(x.orgs).length ? x.key + ' · ' + Object.keys(x.orgs)[0] : x.label, asn: x.asn,
      organizations: Object.keys(x.orgs), prefixes: Object.keys(x.prefixes), count: x.ids.length, ids: x.ids }; })
      .sort(function (a, b) { return b.count - a.count || (a.key < b.key ? -1 : 1); });
    return { rows: rows, hosts: hosts, withNetwork: withNet, withoutNetwork: hosts - withNet,
      authority: 'INFERRED · LOCAL HOST/PREFIX DATABASE (per-host enrichment inside the snapshot; not the Infrastructure Lens)' };
  }

  /** Parse an embedded sidecar envelope. Returns {ok, problems, body}. The byte-level digest is checked by the builder/verifier. */
  function parseSidecar(env) {
    var problems = [], body = null;
    if (!env || env.schema !== 'scythe.infrastructure-sidecar.v1') return { ok: false, problems: ['not a scythe.infrastructure-sidecar.v1 envelope'], body: null };
    try { body = JSON.parse(env.responseText); } catch (e) { return { ok: false, problems: ['responseText is not JSON'], body: null }; }
    if (!body || body.schemaVersion !== 'graphops.infrastructure.v1') problems.push('response is not graphops.infrastructure.v1');
    return { ok: problems.length === 0, problems: problems, body: body };
  }

  function domainRow(d, ids) {
    var seen = Array.isArray(d.observedHostIds) ? d.observedHostIds : [];
    var inBundle = ids ? seen.filter(function (h) { return ids[h]; }) : [];
    var hc = num(d.hostCount);
    return { id: d.id, asn: d.asn != null ? Number(d.asn) : null, organization: str(d.organization), prefixes: Array.isArray(d.prefixes) ? d.prefixes : [],
      hostCount: hc === null ? seen.length : hc, listedHosts: seen.length, hostsTruncated: hc !== null && hc > seen.length, hostsInBundle: inBundle,
      evidenceClass: str(d.evidenceClass), authority: str(d.authority), centroid: d.centroid || null };
  }

  /** Sidecar domains, optionally regrouped by organization or prefix. ids: {hostId:1} of the bundle's nodes (to say how much of a domain the bundle can show). */
  function sidecarGroups(body, by, ids) {
    var rows = (body.domains || []).map(function (d) { return domainRow(d, ids); });
    if (by === 'org') {
      var m = {}, o = [];
      rows.forEach(function (r) { var k = r.organization || '(no organization)'; if (!m[k]) { m[k] = { key: k, label: k, asns: [], prefixes: [], hostCount: 0, hostsInBundle: [], truncated: false, evidence: {} }; o.push(k); }
        var x = m[k]; if (r.asn !== null) x.asns.push(r.asn); x.prefixes = x.prefixes.concat(r.prefixes); x.hostCount += r.hostCount; x.hostsInBundle = x.hostsInBundle.concat(r.hostsInBundle); x.truncated = x.truncated || r.hostsTruncated; x.evidence[r.evidenceClass || 'unstated'] = 1; });
      return o.map(function (k) { var x = m[k]; return { key: x.key, label: x.label, asns: x.asns, prefixes: x.prefixes, hostCount: x.hostCount, hostsInBundle: x.hostsInBundle, hostsTruncated: x.truncated, evidence: Object.keys(x.evidence) }; })
        .sort(function (a, b) { return b.hostCount - a.hostCount || (a.key < b.key ? -1 : 1); });
    }
    if (by === 'prefix') {
      var out = [];
      rows.forEach(function (r) { r.prefixes.forEach(function (p) { out.push({ key: p, label: p, asns: r.asn !== null ? [r.asn] : [], organization: r.organization, hostCount: r.hostCount, hostsInBundle: r.hostsInBundle, hostsTruncated: r.hostsTruncated,
        evidence: [r.evidenceClass || 'unstated'], note: r.prefixes.length > 1 ? 'host counts are for the whole ' + (r.asn !== null ? 'AS' + r.asn : 'domain') + ', which has ' + r.prefixes.length + ' prefixes' : '' }); }); });
      return out.sort(function (a, b) { return b.hostCount - a.hostCount || (a.key < b.key ? -1 : 1); });
    }
    return rows.map(function (r) { return { key: r.id, label: (r.asn !== null ? 'AS' + r.asn : r.id) + (r.organization ? ' · ' + r.organization : ''), asns: r.asn !== null ? [r.asn] : [], organization: r.organization,
      prefixes: r.prefixes, hostCount: r.hostCount, hostsInBundle: r.hostsInBundle, hostsTruncated: r.hostsTruncated, evidence: [r.evidenceClass || 'unstated'], authority: r.authority, centroid: r.centroid }; })
      .sort(function (a, b) { return b.hostCount - a.hostCount || (a.key < b.key ? -1 : 1); });
  }

  /** Observed flows between domains (the lens's aggregation of observed graph edges). Direction is the tuple's; routes are never claimed. */
  function flowRows(body) {
    var label = {}; (body.domains || []).forEach(function (d) { label[d.id] = (d.asn != null ? 'AS' + d.asn : d.id) + (d.organization ? ' · ' + d.organization : ''); });
    return (body.observedFlows || []).map(function (f) { return { id: f.id, source: f.sourceDomain, target: f.targetDomain, sourceLabel: label[f.sourceDomain] || f.sourceDomain, targetLabel: label[f.targetDomain] || f.targetDomain,
      protocol: str(f.protocol), flowCount: num(f.flowCount) || 0, bytes: f.bytes == null ? null : num(f.bytes), packets: f.packets == null ? null : num(f.packets), edgeCount: Array.isArray(f.memberEdgeIds) ? f.memberEdgeIds.length : 0,
      firstSeen: f.firstSeen, lastSeen: f.lastSeen, routeAuthority: str(f.routeAuthority), pathClaim: !!f.pathClaim }; })
      .sort(function (a, b) { return b.flowCount - a.flowCount; });
  }

  /** The state of each external source, as the lens reported it. Stale, failed or empty sources are stated, not hidden. */
  function sources(body) {
    var p = body.peeringdbEvidence || {}, r = body.controlPlaneEvidence || {}, c = body.infrastructureContradictions || {}, f = body.sourceFreshness || {};
    function len(x) { return Array.isArray(x) ? x.length : 0; }
    return {
      peeringdb: { status: str(p.status), cache: str(p.cache), refreshError: p.refreshError || null, retrievedAt: p.retrievedAt || null, recordUpdatedThrough: p.recordUpdatedThrough || null, datasetRevision: p.datasetRevision || null,
        networks: len(p.networks), exchanges: len(p.exchanges), facilities: len(p.facilities), ixMemberships: len(p.ixMemberships), boundary: str(p.boundary), stale: p.status === 'stale' || (!!p.cache && p.cache !== 'FRESH' && p.cache !== 'HIT') || !!p.refreshError },
      controlPlane: { status: str(r.status), collectors: Array.isArray(r.collectors) ? r.collectors : [], paths: len(r.controlPlanePaths), window: r.observationWindow || null, lastError: r.lastError || null, capturedAt: r.capturedAt || null, boundary: str(r.boundary) },
      contradictions: { status: str(c.status), findings: len(c.findings), changes: len(c.changes), withheld: Array.isArray(c.withheld) ? c.withheld.map(function (w) { return { kind: w.kind, reason: w.reason, needed: w.needed }; }) : [], boundary: str(c.boundary) },
      declaredSharedIx: len(body.declaredSharedIxCandidates), modeledPaths: len(body.modeledPathCandidates),
      freshness: { liveGraphCapturedAt: f.liveGraphCapturedAt || null, externalControlPlaneCapturedAt: f.externalControlPlaneCapturedAt || null, peeringdbRetrievedAt: f.peeringdbRetrievedAt || null,
        localEnrichmentDatabases: Array.isArray(f.localEnrichmentDatabases) ? f.localEnrichmentDatabases : [] },
      authority: body.authority || {}, boundary: str(body.boundary)
    };
  }

  function changeRows(body) {
    var c = (body.infrastructureContradictions || {}).changes || [];
    return c.map(function (x) { return { id: x.id, kind: str(x.kind), prefix: str(x.prefix), collector: str(x.collectorId), variants: num(x.variants), evidenceClass: str(x.evidenceClass), boundary: str(x.boundary) }; });
  }
  function declaredIxRows(body) {
    return (body.declaredSharedIxCandidates || []).map(function (x) { return { id: x.id, sourceAsn: x.sourceAsn, targetAsn: x.targetAsn, ixId: x.ixId, claim: str(x.adjacencyClaim), trafficObserved: !!x.trafficObserved, routeObserved: !!x.routeObserved }; });
  }

  /**
   * Cross-check: for the bundle's hosts that carry network enrichment AND appear in a sidecar domain's listed hosts, do the two sources agree on the ASN?
   * (They come from the same local database, so disagreement means the sidecar and the snapshot describe different moments, not that either is wrong.)
   */
  function crossCheck(nodes, body) {
    var dom = {}; (body.domains || []).forEach(function (d) { (d.observedHostIds || []).forEach(function (h) { dom[h] = d.asn; }); });
    var compared = 0, agree = 0, disagree = [], inSidecarOnly = 0, bundleHosts = 0, inBoth = 0;
    nodes.forEach(function (n) {
      if (!isHost(n)) return; bundleHosts++;
      if (dom[n.id] === undefined) return; inBoth++;
      var net = n.enrichment && n.enrichment.network; if (!net || net.asn == null || dom[n.id] == null) return;
      compared++; if (Number(net.asn) === Number(dom[n.id])) agree++; else if (disagree.length < 20) disagree.push({ id: n.id, snapshotAsn: Number(net.asn), sidecarAsn: Number(dom[n.id]) });
    });
    var listed = Object.keys(dom).length;
    return { bundleHosts: bundleHosts, sidecarListedHosts: listed, inBoth: inBoth, compared: compared, agree: agree, disagree: disagree, sidecarListedNotInBundle: listed - inBoth };
  }

  function boundary() {
    return 'TRAFFIC EDGES ARE OBSERVED; ASN OWNERSHIP IS INFERRED FROM A LOCAL HOST/PREFIX DATABASE; PEERINGDB IS SELF-REPORTED; RIS IS COLLECTOR-VANTAGE CONTROL-PLANE EVIDENCE; ' +
      'NEITHER ESTABLISHES THE DATA-PLANE PATH; A DOMAIN GROUPS HOSTS, IT IS NOT A ROUTE OR A LOCATION';
  }

  var api = { hostGroups: hostGroups, parseSidecar: parseSidecar, sidecarGroups: sidecarGroups, flowRows: flowRows, sources: sources, changeRows: changeRows, declaredIxRows: declaredIxRows, crossCheck: crossCheck, boundary: boundary };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.BundleInfra = api;
})(typeof window !== 'undefined' ? window : this);
