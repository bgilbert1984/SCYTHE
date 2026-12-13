import assert from "node:assert/strict";
import test from "node:test";

import {formatHostTracePrompt, geoPathPoints, runHostTrace} from "./hostTraceWorkflow.js";

const result = {status: "completed", target: "8.8.8.8", maxHops: 20, cached: false,
  selection: {entityId: "host:8.8.8.8", graphRevision: "graph-1"},
  probe: {status: "ok", rtt_avg_ms: 12.5}, evidenceClasses: {rtt: "MEASURED", route: "MEASURED", geography: "INFERRED"},
  traceroute: {hops: [{hop: 1, ip: "10.0.0.1", rtt_ms: 1.2},
    {hop: 2, ip: "203.0.113.4", rtt_ms: 12.5, geo: {lat: 37.4, lon: -122.1, city: "San Jose", confidence: .6}}]},
  geoPath: [{hop: 2, ip: "203.0.113.4", rtt_ms: 12.5,
    geo: {lat: 37.4, lon: -122.1, city: "San Jose", confidence: .6}}],
  boundary: "RTT IS MEASURED; GEOGRAPHY IS ESTIMATED", bounded: true, rawPacketsExposed: false};

test("host trace prompt distinguishes measurement from inferred geography", () => {
  const prompt = formatHostTracePrompt(result, {entityContext:
    "SELECTED GRAPH ENTITY // TOOLTIP CONTEXT\nAS15169 · Google LLC\nNETWORK // INFERRED"});
  assert.match(prompt, /RTT \/\/ 12.50 ms \/\/ MEASURED/);
  assert.match(prompt, /GEO-PATH \/\/ 1 ESTIMATED WAYPOINTS \/\/ INFERRED/);
  assert.match(prompt, /PROMPT \/\/ Explain route anomalies/);
  assert.match(prompt, /AS15169 · Google LLC/);
  assert.ok(prompt.indexOf("SELECTED GRAPH ENTITY") < prompt.indexOf("PROBE RTT"));
});

test("geo path exposes only finite, explicitly inferred waypoints", () => {
  assert.deepEqual(geoPathPoints(result), [{hop: 2, ip: "203.0.113.4", latitude: 37.4,
    longitude: -122.1, city: "San Jose", confidence: .6, authority: "INFERRED_GEOIP_ESTIMATE"}]);
});

test("host trace sends only the graph selection reference", async () => {
  let request;
  const fetchImpl = async (url, init) => { request = {url, init}; return new Response(JSON.stringify(result), {status: 200}); };
  await runHostTrace({entityId: "host:8.8.8.8", graphRevision: "graph-1", ip: "127.0.0.1"}, {fetchImpl});
  assert.deepEqual(JSON.parse(request.init.body), {entityId: "host:8.8.8.8", graphRevision: "graph-1", maxHops: 20});
});

test("synthetic fallback is rendered as non-evidence", () => {
  const prompt = formatHostTracePrompt({...result,
    probe: {status: "unavailable", reason: "INSUFFICIENT_PRIVILEGE"},
    traceroute: {status: "simulated", simulated: true,
      hops: [{hop: 1, ip: "10.0.0.1", rtt_ms: 8.5}]},
    geoPath: [], evidenceClasses: {rtt: "UNAVAILABLE", route: "SYNTHETIC", geography: "UNAVAILABLE"},
    boundary: "SYNTHETIC ROUTE DATA IS ILLUSTRATIVE ONLY"});
  assert.match(prompt, /PROBE RTT \/\/ UNAVAILABLE \/\/ UNAVAILABLE \/\/ INSUFFICIENT_PRIVILEGE/);
  assert.match(prompt, /SYNTHETIC HOPS \/\/ NOT MEASUREMENTS/);
  assert.match(prompt, /Discard synthetic hops as evidence/);
  assert.doesNotMatch(prompt, /ROUTE HOPS ARE ACTIVE MEASUREMENTS/);
});

test("a hop whose GeoIP claim is contradicted by RTT is flagged and not drawn", () => {
  const contradicted = {...result,
    traceroute: {hops: [
      {hop: 6, ip: "62.115.167.184", rtt_ms: 3.36, geo: {lat: 42.9, lon: -78.9, city: "Buffalo", country: "United States"}},
      {hop: 9, ip: "154.54.170.166", rtt_ms: 3.69, geo_physically_impossible: true,
        geo: {lat: 32.8, lon: -96.8, city: "Dallas", country: "United States"}}]},
    geoPath: [{hop: 6, ip: "62.115.167.184", rtt_ms: 3.36, lat: 42.9, lon: -78.9, geo: {lat: 42.9, lon: -78.9, city: "Buffalo"}},
      {hop: 9, ip: "154.54.170.166", rtt_ms: 3.69, geo_physically_impossible: true}],
    geoPhysics: {evidenceClass: "DERIVED_INFERENCE", checkedHops: 2, contradictedHops: [9],
      boundary: "NOT_REFUTED IS NOT CONFIRMED"}};
  assert.deepEqual(geoPathPoints(contradicted).map((point) => point.hop), [6]);
  // a contradicted hop that still carries coordinates (e.g. an older cached result) is also kept off the path
  const leaked = {...contradicted, geoPath: [...contradicted.geoPath.slice(0, 1),
    {hop: 9, ip: "154.54.170.166", lat: 32.8, lon: -96.8, geo_physically_impossible: true}]};
  assert.deepEqual(geoPathPoints(leaked).map((point) => point.hop), [6]);
  const prompt = formatHostTracePrompt(contradicted);
  assert.match(prompt, /GEO-PATH \/\/ 1 ESTIMATED WAYPOINTS/);
  assert.match(prompt, /GEO-PHYSICS \/\/ 1 OF 2 GEOIP CLAIMS CONTRADICTED BY RTT \(HOPS 09\) \/\/ DERIVED_INFERENCE/);
  assert.match(prompt, /09  154\.54\.170\.166  3\.69 ms  ≈ Dallas, United States \(REFUTED BY RTT\)  ⚠ geo_physically_impossible/);
  assert.doesNotMatch(prompt, /Buffalo.*REFUTED/);
  assert.match(prompt, /GEO-PHYSICS BOUNDARY \/\/ NOT_REFUTED IS NOT CONFIRMED/);
});

test("a clean check says none contradicted, not confirmed", () => {
  const prompt = formatHostTracePrompt({...result, geoPhysics: {evidenceClass: "DERIVED_INFERENCE",
    checkedHops: 1, contradictedHops: []}});
  assert.match(prompt, /GEO-PHYSICS \/\/ 1 GEOIP CLAIMS CHECKED \/\/ NONE CONTRADICTED \(NOT CONFIRMED\)/);
  assert.doesNotMatch(formatHostTracePrompt(result), /GEO-PHYSICS/);
});

test("a differential-RTT anomaly is labelled apart from the speed-of-light flag", () => {
  const prompt = formatHostTracePrompt({...result, traceroute: {hops: [
    {hop: 16, ip: "105.16.9.89", rtt_ms: 243.24, anomaly: "rtt_spike", physics_anomaly: {type: "relay_chain"}}]}});
  assert.match(prompt, /16  105\.16\.9\.89  243\.24 ms  ⚠ rtt_spike \+ differential_rtt:relay_chain/);
  assert.doesNotMatch(prompt, /geo_physically_impossible/);
});
