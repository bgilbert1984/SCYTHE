import assert from "node:assert/strict";
import test from "node:test";

import {flowAnimationBudget, flowMotion} from "./evidenceStyles.js";

test("temporal counter deltas retain measured animation authority", () => {
  const result = flowMotion({labels:{motion_basis:"OBSERVED_SURICATA_COUNTER_DELTA",
    motion_interval_ms:"900",motion_forward_delta_packets:"5",motion_reverse_delta_packets:"2",
    flow_pkts_toserver:"50",flow_pkts_toclient:"20"}});
  assert.equal(result.measured,true); assert.equal(result.observedSummary,false);
  assert.equal(result.basis,"OBSERVED_SURICATA_COUNTER_DELTA"); assert.equal(result.forwardPackets,5);
});

test("a one-shot Suricata flow summary is animatable but explicitly not a live rate", () => {
  const result = flowMotion({labels:{motion_basis:"INSUFFICIENT_TEMPORAL_COUNTERS",
    flow_pkts_toserver:"7",flow_pkts_toclient:"1"}});
  assert.equal(result.measured,false); assert.equal(result.observedSummary,true); assert.equal(result.animatable,true);
  assert.equal(result.basis,"OBSERVED_SURICATA_FLOW_SUMMARY"); assert.match(result.label,/NOT A LIVE RATE/);
});

test("flow animation budget grows with detail but stays bounded", () => {
  assert.equal(flowAnimationBudget(0),48); assert.equal(flowAnimationBudget(600),120);
  assert.equal(flowAnimationBudget(1000),200); assert.equal(flowAnimationBudget(5000),200);
});

test("a host-pair aggregate animates from its running totals and says it is a total of many flows", () => {
  const result = flowMotion({labels: {aggregation: "HOST_PAIR_PROTO", flow_records: "12",
    pkts_toserver_total: "30", pkts_toclient_total: "4"}});
  assert.equal(result.basis, "OBSERVED_SURICATA_FLOW_TOTALS");
  assert.equal(result.animatable, true); assert.equal(result.measured, false);
  assert.equal(result.aggregated, true); assert.equal(result.flowRecords, 12);
  assert.equal(result.forwardPackets, 30); assert.equal(result.reversePackets, 4);
  assert.match(result.label, /TOTAL OF 12 FLOWS/); assert.match(result.label, /NOT A LIVE RATE/);
});

test("an aggregate with no counters stays static, and a single flow is unchanged by the aggregate path", () => {
  assert.equal(flowMotion({labels: {aggregation: "HOST_PAIR_PROTO", flow_records: "3"}}).animatable, false);
  // totals under the aggregate names mean nothing on an edge that is not an aggregate
  assert.equal(flowMotion({labels: {pkts_toserver_total: "30"}}).animatable, false);
  const single = flowMotion({labels: {flow_pkts_toserver: "5", flow_pkts_toclient: "2"}});
  assert.equal(single.basis, "OBSERVED_SURICATA_FLOW_SUMMARY"); assert.equal(single.aggregated, false);
  assert.match(single.label, /OBSERVED FLOW SUMMARY/);
});
