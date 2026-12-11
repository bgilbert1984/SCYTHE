/*
 * Offline geography engine for the session bundle (Hypergraph Bundle V2, slice 4). Plain ES5; the same source is embedded in the bundle
 * and unit-tested under node.
 *
 * Every point here is a GeoIP ESTIMATE of an IP network location (evidence class INFERRED). It is never a device location. The sensor/operator
 * node is never plotted. A missing uncertainty radius is "not provided", never zero. The projection is the equirectangular one the Regional
 * Live Hypergraph location view uses (scythe-web/hypergraphLocation.js projectLocation), generalised to a zoomable window.
 */
(function (root) {
  var SENSOR_KINDS = { rf_receiver_sensor: 1 };
  var DERIVED_KINDS = { geographic_city_context: 1 };
  var KM_PER_DEG = 111.32;

  function finite(v) { var n = Number(v); return v !== null && v !== undefined && v !== '' && isFinite(n) ? n : null; }
  function str(v) { return v === undefined || v === null ? '' : String(v).trim(); }

  /** Located host estimates. Sensor nodes and derived city-context nodes are not points; coordinates outside the valid range are rejected. */
  function estimates(nodes) {
    var out = [], skipped = { sensor: 0, derived: 0, invalid: 0, none: 0 };
    nodes.forEach(function (n) {
      if (SENSOR_KINDS[n.kind]) { skipped.sensor++; return; }
      if (DERIVED_KINDS[n.kind]) { skipped.derived++; return; }
      var g = n.enrichment && n.enrichment.geo; if (!g) { skipped.none++; return; }
      var lat = finite(g.latitude), lon = finite(g.longitude);
      if (lat === null || lon === null) { skipped.none++; return; }
      if (lat < -90 || lat > 90 || lon < -180 || lon > 180) { skipped.invalid++; return; }
      var r = finite(g.uncertaintyRadiusKm);
      out.push({ id: n.id, lat: lat, lon: lon, radiusKm: r !== null && r >= 0 ? r : null, city: str(g.city), region: str(g.region),
        country: str(g.country || g.countryCode), kind: n.kind });
    });
    return { points: out, skipped: skipped, total: nodes.length - skipped.sensor - skipped.derived };
  }

  function fullWorld() { return { lon0: -180, lon1: 180, lat0: -90, lat1: 90 }; }

  /** Window (lon0..lon1, lat0..lat1) onto a w x h pixel area with padding. At the full-world window this is exactly projectLocation(). */
  function project(lat, lon, view, w, h, pad) {
    pad = pad === undefined ? 18 : pad;
    var uw = Math.max(1, w - pad * 2), uh = Math.max(1, h - pad * 2);
    return { x: pad + ((lon - view.lon0) / (view.lon1 - view.lon0)) * uw, y: pad + ((view.lat1 - lat) / (view.lat1 - view.lat0)) * uh };
  }
  function unproject(x, y, view, w, h, pad) {
    pad = pad === undefined ? 18 : pad;
    var uw = Math.max(1, w - pad * 2), uh = Math.max(1, h - pad * 2);
    return { lon: view.lon0 + ((x - pad) / uw) * (view.lon1 - view.lon0), lat: view.lat1 - ((y - pad) / uh) * (view.lat1 - view.lat0) };
  }

  /** Keep a window inside the world and at least minSpan degrees wide. */
  function clampView(v, minSpan) {
    minSpan = minSpan || 0.02;
    var w = Math.min(360, Math.max(minSpan, v.lon1 - v.lon0)), h = Math.min(180, Math.max(minSpan, v.lat1 - v.lat0));
    var lon0 = Math.min(180 - w, Math.max(-180, v.lon0)), lat0 = Math.min(90 - h, Math.max(-90, v.lat0));
    return { lon0: lon0, lon1: lon0 + w, lat0: lat0, lat1: lat0 + h };
  }
  function zoomView(view, factor, aboutLat, aboutLon) {
    var fx = (aboutLon - view.lon0) / (view.lon1 - view.lon0), fy = (view.lat1 - aboutLat) / (view.lat1 - view.lat0);
    var w = (view.lon1 - view.lon0) * factor, h = (view.lat1 - view.lat0) * factor;
    return clampView({ lon0: aboutLon - fx * w, lon1: aboutLon + (1 - fx) * w, lat1: aboutLat + fy * h, lat0: aboutLat + fy * h - h });
  }
  /** Bounding window of some points with padding; a single point gets a modest window (never a zero-size one). Keeps the map's aspect ratio (2:1) loosely. */
  function boundsFor(points, padFrac) {
    if (!points.length) return fullWorld();
    var la0 = 90, la1 = -90, lo0 = 180, lo1 = -180;
    points.forEach(function (p) { la0 = Math.min(la0, p.lat); la1 = Math.max(la1, p.lat); lo0 = Math.min(lo0, p.lon); lo1 = Math.max(lo1, p.lon); });
    var pf = padFrac === undefined ? 0.15 : padFrac;
    var w = Math.max(1, (lo1 - lo0) * (1 + 2 * pf)), h = Math.max(0.5, (la1 - la0) * (1 + 2 * pf));
    if (w / 2 > h) h = w / 2; else w = h * 2;                                   // equirectangular window shaped like the full map
    var cx = (lo0 + lo1) / 2, cy = (la0 + la1) / 2;
    return clampView({ lon0: cx - w / 2, lon1: cx + w / 2, lat0: cy - h / 2, lat1: cy + h / 2 });
  }

  function groupKey(p, by) {
    if (by === 'country') return p.country || '(no country)';
    return (p.city || '(no city)') + '|' + (p.region || '') + '|' + (p.country || '');
  }
  /** Aggregation of host estimates by city or country: count, mean position (a centroid of estimates, not a place), largest stated radius. */
  function aggregate(points, by) {
    var g = {}, order = [];
    points.forEach(function (p) {
      var k = groupKey(p, by);
      if (!g[k]) { g[k] = { key: k, label: by === 'country' ? (p.country || 'no country stated') : [p.city || 'no city stated', p.region, p.country].filter(Boolean).join(', '),
        count: 0, ids: [], sLat: 0, sLon: 0, maxRadiusKm: null, withRadius: 0 }; order.push(k); }
      var a = g[k]; a.count++; a.ids.push(p.id); a.sLat += p.lat; a.sLon += p.lon;
      if (p.radiusKm !== null) { a.withRadius++; a.maxRadiusKm = a.maxRadiusKm === null ? p.radiusKm : Math.max(a.maxRadiusKm, p.radiusKm); }
    });
    return order.map(function (k) { var a = g[k]; return { key: a.key, label: a.label, count: a.count, ids: a.ids, lat: a.sLat / a.count, lon: a.sLon / a.count,
      maxRadiusKm: a.maxRadiusKm, withRadius: a.withRadius }; }).sort(function (x, y) { return y.count - x.count || (x.label < y.label ? -1 : 1); });
  }

  /** Screen-space grid clustering so a dense map stays readable and the DOM small. */
  function cluster(points, view, w, h, cellPx) {
    cellPx = cellPx || 26; var cells = {}, order = [];
    points.forEach(function (p) {
      var s = project(p.lat, p.lon, view, w, h);
      if (s.x < -cellPx || s.x > w + cellPx || s.y < -cellPx || s.y > h + cellPx) return;
      var key = Math.floor(s.x / cellPx) + ':' + Math.floor(s.y / cellPx);
      if (!cells[key]) { cells[key] = { ids: [], sx: 0, sy: 0, sLat: 0, sLon: 0, points: [] }; order.push(key); }
      var c = cells[key]; c.ids.push(p.id); c.sx += s.x; c.sy += s.y; c.sLat += p.lat; c.sLon += p.lon; c.points.push(p);
    });
    return order.map(function (k) { var c = cells[k], n = c.ids.length; return { count: n, ids: c.ids, x: c.sx / n, y: c.sy / n, lat: c.sLat / n, lon: c.sLon / n, points: c.points }; });
  }

  function radiusToPixels(radiusKm, lat, view, w, h, pad) {
    pad = pad === undefined ? 18 : pad;
    var uw = Math.max(1, w - pad * 2), pxPerDegLon = uw / (view.lon1 - view.lon0);
    var degLon = radiusKm / (KM_PER_DEG * Math.max(0.05, Math.cos(lat * Math.PI / 180)));
    return degLon * pxPerDegLon;
  }
  function kmPerPixel(view, w, pad, lat) {
    pad = pad === undefined ? 18 : pad;
    return ((view.lon1 - view.lon0) / Math.max(1, w - pad * 2)) * KM_PER_DEG * Math.max(0.05, Math.cos((lat || 0) * Math.PI / 180));
  }
  function distanceKm(aLat, aLon, bLat, bLon) {
    var R = 6371.0088, rad = Math.PI / 180, dLat = (bLat - aLat) * rad, dLon = (bLon - aLon) * rad;
    var s = Math.sin(dLat / 2) * Math.sin(dLat / 2) + Math.cos(aLat * rad) * Math.cos(bLat * rad) * Math.sin(dLon / 2) * Math.sin(dLon / 2);
    return 2 * R * Math.asin(Math.min(1, Math.sqrt(s)));
  }
  /** Estimates whose stated position lies within km of a point. This is distance between ESTIMATES, not between devices. */
  function within(points, lat, lon, km) {
    return points.filter(function (p) { return distanceKm(lat, lon, p.lat, p.lon) <= km; });
  }
  function boundary(located, total) {
    return 'LOCATION ESTIMATES // ' + located + ' GEOIP-PLOTTED // ' + Math.max(0, total - located) + ' UNLOCATED\n' +
      'AUTHORITY // INFERRED · LOCAL GEOIP DATABASE\n' +
      'BOUNDARY // IP NETWORK LOCATION ESTIMATE; NOT PHYSICAL DEVICE LOCATION';
  }
  /** Coverage figures for the manifest. */
  function coverage(nodes) {
    var e = estimates(nodes), p = e.points, ctry = {}, city = {};
    p.forEach(function (x) { if (x.country) ctry[x.country] = 1; if (x.city) city[x.city + '|' + x.region + '|' + x.country] = 1; });
    return { hostsConsidered: e.total, located: p.length, unlocated: e.total - p.length, withUncertaintyRadius: p.filter(function (x) { return x.radiusKm !== null; }).length,
      countries: Object.keys(ctry).length, cities: Object.keys(city).length, sensorNodesExcluded: e.skipped.sensor, invalidCoordinates: e.skipped.invalid,
      authority: 'INFERRED_GEOIP_ESTIMATE', projection: 'equirectangular (as the Regional location view)', basemap: 'graticule only; no coastlines or tiles are embedded' };
  }

  var api = { estimates: estimates, fullWorld: fullWorld, project: project, unproject: unproject, clampView: clampView, zoomView: zoomView, boundsFor: boundsFor,
    aggregate: aggregate, cluster: cluster, radiusToPixels: radiusToPixels, kmPerPixel: kmPerPixel, distanceKm: distanceKm, within: within, boundary: boundary, coverage: coverage };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.BundleGeo = api;
})(typeof window !== 'undefined' ? window : this);
