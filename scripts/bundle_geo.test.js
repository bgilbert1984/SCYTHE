'use strict';
const test = require('node:test');
const assert = require('node:assert');
const path = require('path');
const { pathToFileURL } = require('url');
const G = require('./bundle_geo.js');

const host = (id, lat, lon, extra = {}) => ({ id, kind: 'network_host', enrichment: { geo: { latitude: lat, longitude: lon, city: 'Seattle', region: 'Washington', country: 'United States', ...extra } } });

test('only host estimates become points: sensor, derived city nodes, missing and out-of-range coordinates are excluded and counted', () => {
  const nodes = [host('a', 47.6, -122.3), host('b', 95, 0), host('c', 10, 200), { id: 'd', kind: 'network_host' }, { id: 'e', kind: 'network_host', enrichment: { geo: { city: 'X' } } },
    { id: 'sensor:1', kind: 'rf_receiver_sensor', enrichment: { geo: { latitude: 47.1, longitude: -122.2 } } },
    { id: 'city:1', kind: 'geographic_city_context', enrichment: { geo: { latitude: 1, longitude: 1, city: 'Seattle' } } }];
  const e = G.estimates(nodes);
  assert.deepStrictEqual(e.points.map(p => p.id), ['a']);
  assert.deepStrictEqual(e.skipped, { sensor: 1, derived: 1, invalid: 2, none: 2 });
  assert.strictEqual(e.total, 5);                                     // sensor and derived nodes are not hosts under consideration
  assert.ok(!e.points.some(p => p.id === 'sensor:1'));
});

test('a missing uncertainty radius is "not provided" (null), never zero; a stated zero stays zero', () => {
  const e = G.estimates([host('a', 1, 1), host('b', 1, 1, { uncertaintyRadiusKm: 0 }), host('c', 1, 1, { uncertaintyRadiusKm: 20 }), host('d', 1, 1, { uncertaintyRadiusKm: '' }), host('f', 1, 1, { uncertaintyRadiusKm: -5 })]);
  assert.deepStrictEqual(e.points.map(p => p.radiusKm), [null, 0, 20, null, null]);
});

test('the full-world projection is exactly the Regional location view projection', async () => {
  const { projectLocation } = await import(pathToFileURL(path.join(__dirname, '..', 'scythe-web', 'hypergraphLocation.js')).href);
  for (const [lat, lon] of [[0, 0], [47.6, -122.3], [-33.9, 151.2], [90, 180], [-90, -180]])
    for (const [w, h] of [[420, 240], [800, 500]]) {
      const a = projectLocation(lat, lon, w, h), b = G.project(lat, lon, G.fullWorld(), w, h);
      assert.ok(Math.abs(a.x - b.x) < 1e-9 && Math.abs(a.y - b.y) < 1e-9, `${lat},${lon} ${w}x${h}`);
    }
});

test('the boundary text is the Regional location view text', async () => {
  const { locationBoundary } = await import(pathToFileURL(path.join(__dirname, '..', 'scythe-web', 'hypergraphLocation.js')).href);
  assert.strictEqual(G.boundary(171, 180), locationBoundary(171, 180));
  assert.match(G.boundary(1, 5), /NOT PHYSICAL DEVICE LOCATION/);
});

test('unproject inverts project in any window', () => {
  const v = { lon0: -123, lon1: -121, lat0: 46.5, lat1: 47.5 };
  const s = G.project(47.1, -122.4, v, 640, 480), p = G.unproject(s.x, s.y, v, 640, 480);
  assert.ok(Math.abs(p.lat - 47.1) < 1e-9 && Math.abs(p.lon + 122.4) < 1e-9);
});

test('zoom keeps the point under the cursor fixed and stays inside the world; clampView enforces limits', () => {
  const v = G.fullWorld(), z = G.zoomView(v, 0.5, 47.6, -122.3);
  const a = G.project(47.6, -122.3, v, 800, 400), b = G.project(47.6, -122.3, z, 800, 400);
  assert.ok(Math.abs(a.x - b.x) < 1e-6 && Math.abs(a.y - b.y) < 1e-6);
  assert.ok(z.lon1 - z.lon0 < v.lon1 - v.lon0);
  const out = G.zoomView(v, 1 / 0.7, 0, 0); assert.deepStrictEqual(out, G.fullWorld());   // cannot zoom out past the world
  const c = G.clampView({ lon0: 170, lon1: 190, lat0: 80, lat1: 100 }); assert.ok(c.lon1 <= 180 && c.lat1 <= 90 && c.lon1 - c.lon0 === 20);
  assert.ok(G.clampView({ lon0: 0, lon1: 0, lat0: 0, lat1: 0 }).lon1 > 0);                  // never a zero-size window
});

test('boundsFor frames points with a 2:1 window, never zero-size, and the whole world for none', () => {
  assert.deepStrictEqual(G.boundsFor([]), G.fullWorld());
  const one = G.boundsFor([{ lat: 47, lon: -122 }]); assert.ok(one.lon1 - one.lon0 >= 1 && one.lat1 > one.lat0);
  const two = G.boundsFor([{ lat: 47, lon: -122 }, { lat: 48, lon: -121 }]);
  assert.ok(two.lon0 < -122 && two.lon1 > -121 && two.lat0 < 47 && two.lat1 > 48);
  assert.ok(Math.abs((two.lon1 - two.lon0) / (two.lat1 - two.lat0) - 2) < 1e-9);
});

test('aggregation by city and country: counts, a centroid of estimates, and radius only where stated', () => {
  const pts = G.estimates([host('a', 47, -122, { uncertaintyRadiusKm: 10 }), host('b', 49, -122), host('c', 10, 10, { city: 'Lagos', country: 'Nigeria', region: '' })]).points;
  const byCity = G.aggregate(pts, 'city');
  assert.strictEqual(byCity[0].count, 2); assert.strictEqual(byCity[0].lat, 48);
  assert.strictEqual(byCity[0].maxRadiusKm, 10); assert.strictEqual(byCity[0].withRadius, 1);
  assert.strictEqual(byCity[1].maxRadiusKm, null);                      // no radius stated anywhere in that group
  assert.deepStrictEqual(G.aggregate(pts, 'country').map(a => [a.label, a.count]), [['United States', 2], ['Nigeria', 1]]);
  assert.strictEqual(G.aggregate(G.estimates([host('x', 1, 1, { city: '', region: '' })]).points, 'city')[0].label.includes('no city stated'), true);
});

test('clustering merges nearby points in screen space, separates far ones, and drops off-screen points', () => {
  const pts = [{ id: 'a', lat: 47.6, lon: -122.3 }, { id: 'b', lat: 47.6001, lon: -122.3001 }, { id: 'c', lat: -33.9, lon: 151.2 }, { id: 'd', lat: 47.6, lon: -122.3 }];
  const world = G.cluster(pts, G.fullWorld(), 800, 400, 24);
  assert.deepStrictEqual(world.map(c => c.count).sort(), [1, 3]);
  const seattle = { lon0: -123, lon1: -121, lat0: 46.5, lat1: 47.5 };
  const zoomed = G.cluster(pts, seattle, 800, 400, 24);
  assert.ok(zoomed.every(c => c.points.every(p => p.id !== 'c')));      // Sydney is off-screen
  const identical = G.cluster([{ id: 'p', lat: 1, lon: 1 }, { id: 'q', lat: 1, lon: 1 }], { lon0: 0.999, lon1: 1.001, lat0: 0.9995, lat1: 1.0005 }, 800, 400, 24);
  assert.strictEqual(identical.length, 1); assert.strictEqual(identical[0].count, 2);   // co-located estimates cannot be separated by zooming
});

test('uncertainty radius is drawn at true scale: pixels follow km, longitude degrees stretch with latitude', () => {
  const v = { lon0: -123, lon1: -121, lat0: 46.5, lat1: 47.5 };
  const a = G.radiusToPixels(20, 47, v, 800, 400), b = G.radiusToPixels(40, 47, v, 800, 400);
  assert.ok(Math.abs(b / a - 2) < 1e-9);
  assert.ok(G.radiusToPixels(20, 70, v, 800, 400) > a);
  assert.ok(Math.abs(G.kmPerPixel(v, 800, 18, 47) * 764 - 2 * 111.32 * Math.cos(47 * Math.PI / 180)) < 1e-6);
});

test('great-circle distance and the within-radius selection (distance between estimates)', () => {
  const d = G.distanceKm(47.6062, -122.3321, 45.5152, -122.6784);                  // Seattle to Portland, about 233 km
  assert.ok(d > 228 && d < 238, String(d));
  assert.strictEqual(G.distanceKm(10, 10, 10, 10), 0);
  const pts = [{ id: 'a', lat: 47.6, lon: -122.3 }, { id: 'b', lat: 45.5, lon: -122.7 }, { id: 'c', lat: -33.9, lon: 151.2 }];
  assert.deepStrictEqual(G.within(pts, 47.6, -122.3, 300).map(p => p.id), ['a', 'b']);
  assert.deepStrictEqual(G.within(pts, 47.6, -122.3, 10).map(p => p.id), ['a']);
});

test('coverage reports what the map can and cannot say, including the excluded sensor', () => {
  const c = G.coverage([host('a', 47, -122, { uncertaintyRadiusKm: 5 }), host('b', 47, -122), { id: 'h', kind: 'network_host' }, { id: 's', kind: 'rf_receiver_sensor', enrichment: { geo: { latitude: 1, longitude: 1 } } }]);
  assert.strictEqual(c.hostsConsidered, 3); assert.strictEqual(c.located, 2); assert.strictEqual(c.unlocated, 1);
  assert.strictEqual(c.withUncertaintyRadius, 1); assert.strictEqual(c.sensorNodesExcluded, 1);
  assert.strictEqual(c.authority, 'INFERRED_GEOIP_ESTIMATE'); assert.match(c.basemap, /no coastlines/);
});
