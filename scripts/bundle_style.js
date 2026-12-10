'use strict';
/*
 * Per-edge and per-node presentation records for the offline session bundle (Hypergraph Bundle V2, slice 2).
 *
 * The classification, evidence styles, direction styles and bounded scales come from the SAME modules the Regional Live
 * Hypergraph uses (scythe-web/evidenceStyles.js, scythe-web/graphVisualScale.js); nothing is re-implemented here. This file only
 * (a) adapts a snapshot edge/node to those modules and (b) keeps the honesty rules the modules do not enforce on their own:
 *   - an edge or node with no evidenceClass stays UNCLASSIFIED (the shared flowTypeStyle would otherwise default it to INFERRED)
 *   - a missing traffic counter is "not recorded", never a measured zero
 *   - port 443 alone is a "TLS / QUIC CANDIDATE" (shared classifier), never confirmed TLS
 *   - GeoIP city membership edges carry no direction and are always INFERRED display context
 * The snapshot itself is never modified; these records are derived at export time.
 */
const COUNTER_KEYS = ['packets', 'bytes', 'flow_pkts_toserver', 'flow_pkts_toclient', 'flow_bytes_toserver', 'flow_bytes_toclient',
  'motion_forward_delta_packets', 'motion_reverse_delta_packets', 'motion_forward_delta_bytes', 'motion_reverse_delta_bytes'];
const DERIVED_EDGE_KINDS = new Set(['geoip_city_membership']);
const KNOWN_CLASSES = ['OBSERVED', 'MEASURED', 'SOLVER_OUTPUT', 'REDUCED_ORDER', 'SYNTHETIC', 'ILLUSTRATIVE', 'INFERRED', 'COUNTERFACTUAL'];
const NODE_SHAPES = { OBSERVED: 'sphere', MEASURED: 'sphere', INFERRED: 'octahedron', SYNTHETIC: 'tetrahedron', ILLUSTRATIVE: 'tetrahedron',
  COUNTERFACTUAL: 'tetrahedron', SOLVER_OUTPUT: 'icosahedron', REDUCED_ORDER: 'icosahedron', UNCLASSIFIED: 'dodecahedron' };

function recorded(v) { return v !== undefined && v !== null && String(v).trim() !== '' && Number.isFinite(Number(v)); }
function num(v) { return recorded(v) ? Number(v) : 0; }
function fmt(n) { return Number(n).toLocaleString('en-US'); }

function classOf(x) {
  const c = x && typeof x.evidenceClass === 'string' ? x.evidenceClass.toUpperCase() : '';
  return KNOWN_CLASSES.includes(c) ? c : null;
}

/** Which layer an edge belongs to; the layer toggles in the page filter on this and nothing else. */
function layerOf(edge) {
  if (DERIVED_EDGE_KINDS.has(edge.kind)) return 'city';
  const c = classOf(edge);
  if (c === null) return 'unclassified';
  return c === 'INFERRED' || c === 'COUNTERFACTUAL' ? 'inferred' : 'observed';
}

function makeStyler({ evidenceStyles, graphVisualScale }) {
  const { evidenceStyle, flowTypeStyle, flowDirectionStyle } = evidenceStyles;
  const { graphFlowScale, graphNodeScale } = graphVisualScale;

  function edge(e) {
    const labels = e.labels || {};
    const layer = layerOf(e);
    const cls = classOf(e);
    const members = Array.isArray(e.nodes) ? e.nodes : [];
    const isFlow = e.kind === 'network_flow';
    const evStyle = cls ? evidenceStyle(cls) : null;
    // colour: protocol for flows (shared classifier), evidence colour for other classified edges, none (page falls back to kind colour) otherwise
    let color = null, type = null, typeLabel = null, basis = null;
    if (isFlow) {
      const f = flowTypeStyle(e); color = f.color; type = f.type; typeLabel = f.label; basis = f.basis;
    } else if (evStyle) { color = evStyle.color; typeLabel = evStyle.label; basis = 'EVIDENCE_CLASS'; }
    const pattern = evStyle ? evStyle.line : 'unclassified';             // solid | dashed | dotted | hashed | unclassified
    // magnitude: only when at least one counter was recorded; otherwise the baseline width and an explicit "not recorded"
    const counters = isFlow && COUNTER_KEYS.some(k => recorded(labels[k]));
    const scale = isFlow ? graphFlowScale(e) : null;
    const passes = counters && scale ? 1 + Math.round(Math.min(1, Math.max(0, scale.intensity)) * 2) : 1;
    // direction: recorded tuple direction, flows only; colour = operational direction (UNRESOLVED when not established)
    let arrow = null;
    if (isFlow && members.length === 2 && String(labels.tuple_direction || '').toUpperCase() === 'SOURCE_TO_DESTINATION') {
      const src = labels.src_ip ? 'host:' + labels.src_ip : null, dst = labels.dest_ip ? 'host:' + labels.dest_ip : null;
      const forward = src === members[0] && dst === members[1], reverse = src === members[1] && dst === members[0];
      if (forward || reverse) {
        const d = flowDirectionStyle(e);
        arrow = { from: forward ? members[0] : members[1], to: forward ? members[1] : members[0], color: d.color, operational: d.direction,
          label: d.label, basis: d.basis, scale: counters && scale ? scale.threeArrowScale : 1 };
      }
    }
    const rows = [];
    rows.push(['kind', e.kind || 'edge']);
    rows.push(['evidence class', cls || 'UNCLASSIFIED (none in snapshot)']);
    if (layer === 'city') {
      rows.push(['relationship', 'GeoIP city membership · display context']);
      rows.push(['boundary', 'inferred from a GeoIP estimate; not a physical device location; no direction']);
    } else if (isFlow) {
      rows.push(['flow type', typeLabel + (type === 'TLS_OR_QUIC' ? ' (port-based, not confirmed)' : '')]);
      rows.push(['classification basis', String(basis)]);
      if (labels.proto) rows.push(['transport', String(labels.proto).toUpperCase()]);
      if (labels.src_port) rows.push(['source port', String(labels.src_port)]);
      if (labels.dest_port) rows.push(['destination port', String(labels.dest_port)]);
      if (labels.app_proto) rows.push(['app protocol (recorded)', String(labels.app_proto)]);
      rows.push(['tuple direction', arrow ? arrow.from + ' → ' + arrow.to : 'not drawn (no recorded source→destination)']);
      rows.push(['operational direction', arrow ? arrow.label + ' · ' + arrow.basis : String(labels.operational_direction || 'UNRESOLVED')]);
      const pk = num(labels.packets) || num(labels.flow_pkts_toserver) + num(labels.flow_pkts_toclient);
      const by = num(labels.bytes) || num(labels.flow_bytes_toserver) + num(labels.flow_bytes_toclient);
      rows.push(['packets', counters && (recorded(labels.packets) || recorded(labels.flow_pkts_toserver) || recorded(labels.flow_pkts_toclient)) ? fmt(pk) : 'not recorded']);
      rows.push(['bytes', counters && (recorded(labels.bytes) || recorded(labels.flow_bytes_toserver) || recorded(labels.flow_bytes_toclient)) ? fmt(by) : 'not recorded']);
      rows.push(['width basis', counters ? scale.basis : 'baseline (no counters recorded)']);
    } else {
      rows.push(['relationship', typeLabel || e.kind || 'edge']);
    }
    rows.push(['members', members.length ? String(members.length) : '0']);
    rows.push(['temporal authority', 'frozen snapshot']);
    rows.push(['boundary', 'observed communication does not establish causality, intent or physical device location']);
    return { layer, evidence: cls, pattern, color, type, typeLabel, passes, countersRecorded: counters, arrow, rows };
  }

  function node(n) {
    const cls = classOf(n);
    const s = graphNodeScale(n);
    return { evidence: cls, shape: NODE_SHAPES[cls || 'UNCLASSIFIED'], factor: Math.round(s.factor * 1000) / 1000, sizeBasis: s.basis };
  }
  return { edge, node };
}

module.exports = { makeStyler, layerOf, classOf, COUNTER_KEYS, NODE_SHAPES };
