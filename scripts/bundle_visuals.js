/*
 * Browser-side edge geometry for the offline session bundle (slice 2). Plain ES5, no dependencies, so the same source is
 * embedded in the bundle and unit-tested under node.
 *
 * Channels (each carries exactly one meaning):
 *   colour = protocol / flow classification   pattern = evidence class   extra parallel passes = bounded recorded traffic
 *   arrowhead = recorded source→destination   arrowhead colour = operational direction   length = layout only
 * buildEdgeBuffers returns one contiguous float range per link so hop-distance highlighting can scale an edge's own colours
 * (it multiplies, so protocol colours survive highlighting).
 */
(function (root) {
  var PATTERNS = {
    solid: [[0, 1]],
    dashed: [[0, .14], [.18, .32], [.36, .5], [.54, .68], [.72, .86], [.9, 1]],
    dotted: (function () { var a = []; for (var i = 0; i < 16; i++) a.push([i / 16, i / 16 + .03]); return a; })(),
    hashed: (function () { var a = []; for (var i = 0; i < 10; i++) a.push([i / 10, i / 10 + .06]); return a; })(),
    unclassified: [[0, .16], [.22, .26], [.32, .48], [.54, .58], [.64, .8], [.86, .9]]
  };
  var DEFAULT_LAYERS = { observed: true, inferred: true, city: true, unclassified: true, hyperedges: true,
    protocolColours: true, arrows: true, magnitude: true };

  function rgb(hex) {
    var h = String(hex || '#555555').replace('#', '');
    if (h.length === 3) h = h.charAt(0) + h.charAt(0) + h.charAt(1) + h.charAt(1) + h.charAt(2) + h.charAt(2);
    var n = parseInt(h, 16); if (!isFinite(n)) n = 0x555555;
    return [((n >> 16) & 255) / 255, ((n >> 8) & 255) / 255, (n & 255) / 255];
  }
  function finite3(p) { return p && isFinite(p.x) && isFinite(p.y) && isFinite(p.z); }
  function sub(a, b) { return [a[0] - b[0], a[1] - b[1], a[2] - b[2]]; }
  function cross(a, b) { return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]; }
  function norm(v) { var l = Math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2]) || 1; return [v[0] / l, v[1] / l, v[2] / l]; }
  function lerp(a, b, t) { return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t, a[2] + (b[2] - a[2]) * t]; }

  function visible(es, layers) {
    if (!es) return !!layers.observed;                                  // a bare dyadic link with no style record: treat as observed
    var k = es.layer === 'unclassified' ? 'unclassified' : es.layer;
    return layers[k] !== false;
  }

  /**
   * links: [{source:{x,y,z,id}, target:{...}, kind, es}] ; kindColors: {kind: '#hex'}
   * returns { positions:[], colors:[], ranges:[{start,count}] } ; ranges are indexed like links (count 0 for hidden or undrawable).
   */
  function buildEdgeBuffers(links, kindColors, layersIn) {
    var layers = {}, k;
    for (k in DEFAULT_LAYERS) layers[k] = layersIn && layersIn[k] !== undefined ? layersIn[k] : DEFAULT_LAYERS[k];
    layers.nodeSet = layersIn && layersIn.nodeSet ? layersIn.nodeSet : null;
    layers.edgeHidden = layersIn && layersIn.edgeHidden ? layersIn.edgeHidden : null;      // temporal replay: edges not yet recorded, by edge id
    var pos = [], col = [], ranges = [];
    for (var i = 0; i < links.length; i++) {
      var l = links[i], es = l.es || null, start = col.length;
      var inSet = !layers.nodeSet || (layers.nodeSet[l.source.id] && layers.nodeSet[l.target.id]);      // explorer isolation: both endpoints selected
      if (layers.edgeHidden && l.eid !== undefined && layers.edgeHidden[l.eid]) inSet = false;
      if (!inSet || !finite3(l.source) || !finite3(l.target) || !visible(es, layers)) { ranges.push({ start: start, count: 0 }); continue; }
      var a = [l.source.x, l.source.y, l.source.z], b = [l.target.x, l.target.y, l.target.z];
      var c = rgb(layers.protocolColours && es && es.color ? es.color : (kindColors && kindColors[l.kind]) || '#555555');
      var pattern = PATTERNS[es && es.pattern] || PATTERNS.solid;
      var passes = layers.magnitude && es && es.passes ? es.passes : 1;
      var dir = norm(sub(b, a));
      var side = norm(cross(dir, Math.abs(dir[1]) > .9 ? [1, 0, 0] : [0, 1, 0]));
      for (var p = 0; p < passes; p++) {
        var off = (p - (passes - 1) / 2) * .45;
        for (var s = 0; s < pattern.length; s++) {
          var p0 = lerp(a, b, pattern[s][0]), p1 = lerp(a, b, pattern[s][1]);
          pos.push(p0[0] + side[0] * off, p0[1] + side[1] * off, p0[2] + side[2] * off, p1[0] + side[0] * off, p1[1] + side[1] * off, p1[2] + side[2] * off);
          col.push(c[0], c[1], c[2], c[0], c[1], c[2]);
        }
      }
      if (layers.arrows && es && es.arrow && es.arrow.from && es.arrow.to) {      // flows only; membership edges never carry an arrow
        var fromP = es.arrow.from === l.source.id ? a : b, toP = es.arrow.from === l.source.id ? b : a;
        var d = norm(sub(toP, fromP)), sd = norm(cross(d, Math.abs(d[1]) > .9 ? [1, 0, 0] : [0, 1, 0]));
        var size = 2.4 * (es.arrow.scale || 1), tip = lerp(fromP, toP, .62);
        var base = [tip[0] - d[0] * size, tip[1] - d[1] * size, tip[2] - d[2] * size];
        var ac = rgb(es.arrow.color);
        for (var w = -1; w <= 1; w += 2) {
          pos.push(tip[0], tip[1], tip[2], base[0] + sd[0] * size * .45 * w, base[1] + sd[1] * size * .45 * w, base[2] + sd[2] * size * .45 * w);
          col.push(ac[0], ac[1], ac[2], ac[0], ac[1], ac[2]);
        }
      }
      ranges.push({ start: start, count: col.length - start });
    }
    return { positions: pos, colors: col, ranges: ranges };
  }

  var api = { buildEdgeBuffers: buildEdgeBuffers, DEFAULT_LAYERS: DEFAULT_LAYERS, PATTERNS: PATTERNS, rgb: rgb };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.BundleVisuals = api;
})(typeof window !== 'undefined' ? window : this);
