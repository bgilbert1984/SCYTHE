import assert from "node:assert/strict";
import test from "node:test";

import {assessHorizon, circlePoints} from "./gpsHorizon.js";
import {formatHostTracePrompt, geoPathPoints} from "./hostTraceWorkflow.js";

const seattle = {latitude: 47.6062, longitude: -122.3321, accuracyMeters: 20};
const london = {lat: 51.5074, lon: -0.1278, city: "London"};   // about 7,700 km from Seattle
const portland = {lat: 45.5152, lon: -122.6784, city: "Portland"};
const hops = [{hop: 1, ip: "10.0.0.1", rtt_ms: 2}, {hop: 2, ip: "192.0.2.2", rtt_ms: 9, geo: portland},
  {hop: 3, ip: "192.0.2.3", rtt_ms: 20, geo: london}];
const result = {target: "192.0.2.3", maxHops: 20, probe: {rtt_min_ms: 20, rtt_avg_ms: 30},
  evidenceClasses: {rtt: "MEASURED", route: "MEASURED"}, traceroute: {hops}, geoPath: hops.slice(1)};

test("a claim beyond the light limit is refuted and a near one is not", () => {
  const horizon = assessHorizon(result, seattle);
  assert.deepEqual(horizon.refutedHops, [3]);
  assert.equal(horizon.checkedHops, 2);
  assert.deepEqual(geoPathPoints(horizon.marked).map((point) => point.hop), [2]);
  assert.match(formatHostTracePrompt(horizon.marked), /London.*REFUTED BY RTT/);
});

test("the target limit uses the minimum RTT", () => {
  const horizon = assessHorizon(result, seattle);
  assert.equal(Math.ceil(horizon.limitKm), 2998);
  assert.ok(horizon.typicalKm < horizon.limitKm);
});

test("the server's result is not modified", () => {
  assessHorizon(result, seattle);
  assert.equal(hops[2].geo_physically_impossible, undefined);
});

test("no line carries the device position", () => {
  const text = assessHorizon(result, seattle).lines.join("\n");
  for (const part of ["47.6", "122.3", "7700", "7,7"]) assert.ok(!text.includes(part), part);
});

test("nothing is claimed without a usable position or a measurement", () => {
  for (const vantage of [null, {}, {latitude: 47, longitude: -122}, {...seattle, latitude: 147}]) {
    assert.equal(assessHorizon(result, vantage), null);
  }
  assert.equal(assessHorizon({...result, evidenceClasses: {rtt: "UNAVAILABLE", route: "SYNTHETIC"}}, seattle), null);
});

test("a synthetic route refutes nothing", () => {
  const horizon = assessHorizon({...result, evidenceClasses: {rtt: "MEASURED", route: "SYNTHETIC"}}, seattle);
  assert.deepEqual(horizon.refutedHops, []);
});

test("circle points are closed, at the radius, and omitted when the limit covers the globe", () => {
  const ring = circlePoints(seattle, 1111.95, 4);
  assert.equal(ring.length, 5);
  assert.ok(Math.abs(ring[0].latitude - (seattle.latitude + 10)) < 0.01);
  assert.ok(Math.abs(ring[0].latitude - ring[4].latitude) < 1e-9);
  assert.deepEqual(circlePoints(seattle, 25_000), []);
});
