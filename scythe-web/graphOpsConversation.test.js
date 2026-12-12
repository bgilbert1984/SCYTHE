import assert from "node:assert/strict";
import test from "node:test";

import {CLOUD_PROVIDERS, DEFAULT_CLOUD_PROVIDER, askGraphOps, askGraphOpsCloudFullFidelity, formatCloudFullFidelityConversation,
  formatGraphOpsConversation, formatTraversalReceipt, operatorQuestionOnly} from "./graphOpsConversation.js";

const payload = {status: "completed", bounded: true, modelAuthority: "INTERPRETIVE_ONLY",
  ollamaRoute: "LOCAL_FALLBACK", maxSteps: 1,
  question: "What changed?", selection: {kind: "graph-node", entityId: "host:a", graphRevision: "graph-1"},
  boundary: "OLLAMA INTERPRETS; IT DOES NOT EXECUTE DIRECTIVES", result: {model: "gemma3:1b", confidence: .7,
    report: {situation: "One host changed", assessment: "Evidence is sparse", direction: "Measure again"}},
  retrieval: {mode: "pinned_fused", version: "graphfusion.traversal.v1",
    graph: {revision: "graph-1", detectedNodes: 10, detectedEdges: 20},
    projection: {hash: "proj-1", nodes: 10, edges: 20, nodeLimit: 500, edgeLimit: 1000, truncated: false},
    traversal: {hash: "trav-1", maxHops: 2, seeds: 2, nodesVisited: 5, edgesInspected: 6,
      candidatePaths: 4, admittedPaths: 1},
    paths: [{pathId: "path-1", role: "RELATIONAL_SUPPORT", score: .8,
      steps: [{type: "node", id: "host:a"}, {type: "edge", id: "flow:1"},
        {type: "node", id: "host:b"}]}],
    boundary: "PATHS ARE EVIDENCE CHAINS, NOT CAUSAL PROOF"}};

test("conversation sends only a pinned selection reference and read-only mode", async () => {
  let request; const controller = new AbortController();
  const fetchImpl = async (url, init) => { request = {url, init};
    return new Response(JSON.stringify(payload), {status: 200}); };
  await askGraphOps("What changed?", {kind: "graph-node", entityId: "host:a",
    graphRevision: "graph-1", enrichment: {unsafe: true}}, {fetchImpl, signal: controller.signal});
  assert.equal(request.url, "/api/graphops/conversation");
  assert.deepEqual(JSON.parse(request.init.body), {mode: "ask", question: "What changed?", maxSteps: 3,
    selection: {kind: "graph-node", entityId: "host:a", graphRevision: "graph-1"}});
  assert.equal(request.init.signal, controller.signal);
});

test("rendered host-trace transcripts collapse to the operator prompt", () => {
  assert.equal(operatorQuestionOnly("GRAPHOPS // HOST TRACE // COMPLETED\nTARGET // 1.1.1.1\n" +
    "PROMPT // Explain route anomalies and identify a falsifier."),
  "Explain route anomalies and identify a falsifier.");
  assert.equal(operatorQuestionOnly("What changed?"), "What changed?");
});

test("conversation rendering includes tooltip context and epistemic boundary", () => {
  const output = formatGraphOpsConversation(payload, {entityContext: "NETWORK // INFERRED · LOCAL DB"});
  assert.match(output, /GRAPHOPS CONVERSATION \/\/ COMPLETED \/\/ OLLAMA/);
  assert.match(output, /NETWORK \/\/ INFERRED/);
  assert.match(output, /OLLAMA ROUTE \/\/ LOCAL_FALLBACK/);
  assert.match(output, /REASONING BUDGET \/\/ 1 BOUNDED STEP/);
  assert.match(output, /SELECTION PIN \/\/ ORIGINAL REVISION RETAINED/);
  assert.match(output, /ASSESSMENT \/\/ Evidence is sparse/);
  assert.match(output, /GRAPHFUSION \/\/ TRAVERSAL RECEIPT/);
  assert.match(output, /TRAVERSAL \/\/ trav-1 \/\/ 2 HOPS · 2 SEEDS/);
  assert.match(output, /PATH \/\/ host:a → flow:1 → host:b/);
  assert.match(output, /DOES NOT EXECUTE DIRECTIVES/);
});

test("pinned legacy receipt distinguishes projection from disabled traversal", () => {
  const output = formatTraversalReceipt({...payload.retrieval, mode: "pinned_legacy",
    traversal: null, paths: []});
  assert.match(output, /PROJECTION \/\/ proj-1/);
  assert.match(output, /TRAVERSAL \/\/ DISABLED FOR ABLATION MODE/);
});

test("conversation rejects responses that claim execution authority", async () => {
  const fetchImpl = async () => new Response(JSON.stringify({...payload,
    modelAuthority: "EXECUTIVE"}), {status: 200});
  await assert.rejects(() => askGraphOps("Why?", payload.selection, {fetchImpl}), /bounded contract/);
});

test("full-fidelity Cloud sends only an evidence reference after explicit acknowledgement", async () => {
  let request;
  const cloudPayload = {...payload, mode: "cloud-full-fidelity", provider: "ollama-cloud",
    ollamaRoute: "OLLAMA_CLOUD_FULL_FIDELITY", directiveExecution: false,
    evidenceId: "trace-1", result: {model: "gpt-oss:20b", report: {
      situation: "Measured route", anomalies: "One RTT spike",
      measuredVsInferred: "RTT measured; GeoIP inferred", assessment: "Bounded",
      falsifier: "Repeat trace", direction: "Measure again", confidence: .6,
      validationConstraints: ["GEOIP_UNCORROBORATED_CONFIDENCE_CEILING_0.60"]}},
    disclosureReceipt: {route: "OLLAMA_CLOUD_FULL_FIDELITY", capsuleId: "ffc-1",
      capsuleSha256: "a".repeat(64), destination: "OLLAMA_CLOUD", model: "gpt-oss:20b",
      disclosed: {exactIpAddresses: 4, exactLocations: 2, incidentEdges: 3, memberNodes: 0},
      excluded: ["CREDENTIALS"]}};
  const fetchImpl = async (url, init) => { request = {url, init};
    return new Response(JSON.stringify(cloudPayload), {status: 200}); };
  await assert.rejects(() => askGraphOpsCloudFullFidelity("Explain", payload.selection, "trace-1",
    {fetchImpl}), /not acknowledged/);
  await askGraphOpsCloudFullFidelity("Explain", {...payload.selection, enrichment: {unsafe: true}},
    "trace-1", {fetchImpl, acknowledgeExactDisclosure: true, provider: "ollama-cloud"});
  assert.equal(request.url, "/api/graphops/conversation/cloud-full-fidelity");
  assert.deepEqual(JSON.parse(request.init.body), {mode: "cloud-full-fidelity", provider: "ollama-cloud",
    question: "Explain", evidenceId: "trace-1", acknowledgeExactDisclosure: true, selection: payload.selection});
  assert.doesNotMatch(request.init.body, /unsafe/);

  const output = formatCloudFullFidelityConversation(cloudPayload);
  assert.match(output, /FULL-FIDELITY DISCLOSURE RECEIPT/);
  assert.match(output, /4 EXACT IPs/);
  assert.match(output, /SHA-256 \/\/ a{64}/);
  assert.match(output, /MEASURED VS INFERRED/);
  assert.match(output, /VALIDATION \/\/ GEOIP_UNCORROBORATED/);
});

const mistralPayload = () => ({...payload, mode: "cloud-full-fidelity", provider: "mistral",
  boundary: "EXACT EVIDENCE DISCLOSED TO MISTRAL; MODEL OUTPUT IS INTERPRETIVE ONLY",
  route: "MISTRAL_FULL_FIDELITY", directiveExecution: false, evidenceId: "trace-1",
  result: {model: "mistral-small-latest", report: {situation: "S", anomalies: "A",
    measuredVsInferred: "M", assessment: "B", falsifier: "F", direction: "D", confidence: .4}},
  disclosureReceipt: {route: "MISTRAL_FULL_FIDELITY", destination: "MISTRAL",
    capsuleId: "ffc-2", capsuleSha256: "b".repeat(64), model: "mistral-small-latest",
    disclosed: {}, excluded: ["CREDENTIALS"]}});

test("Mistral is the default cloud provider and the request names it", async () => {
  assert.equal(DEFAULT_CLOUD_PROVIDER, "mistral");
  let body;
  const fetchImpl = async (_url, init) => { body = JSON.parse(init.body);
    return new Response(JSON.stringify(mistralPayload()), {status: 200}); };
  const result = await askGraphOpsCloudFullFidelity("Explain", payload.selection, "trace-1",
    {fetchImpl, acknowledgeExactDisclosure: true});
  assert.equal(body.provider, "mistral");
  assert.equal(body.acknowledgeExactDisclosure, true);
  const output = formatCloudFullFidelityConversation(result);
  assert.match(output, /COMPLETED \/\/ MISTRAL \/\/ FULL FIDELITY/);
  assert.match(output, /ROUTE \/\/ MISTRAL_FULL_FIDELITY/);
  assert.match(output, /DESTINATION \/\/ MISTRAL \/\/ mistral-small-latest/);
  assert.doesNotMatch(output, /OLLAMA/);
});

test("a response from a different destination than the one acknowledged is rejected", async () => {
  const ask = (provider, reply) => askGraphOpsCloudFullFidelity("Explain", payload.selection,
    "trace-1", {acknowledgeExactDisclosure: true, provider,
      fetchImpl: async () => new Response(JSON.stringify(reply), {status: 200})});
  const good = mistralPayload();
  await assert.rejects(() => ask("ollama-cloud", good), /bounded disclosure contract/);
  await assert.rejects(() => ask("mistral", {...good, provider: "ollama-cloud"}),
    /bounded disclosure contract/);
  await assert.rejects(() => ask("mistral", {...good, disclosureReceipt: {
    ...good.disclosureReceipt, destination: "OLLAMA_CLOUD"}}), /bounded disclosure contract/);
  await assert.rejects(() => ask("mistral", {...good, directiveExecution: true}),
    /bounded disclosure contract/);
});

test("unknown providers are refused before any request is made", async () => {
  let called = false;
  for (const provider of ["openai", "__proto__", "constructor", ""]) {
    await assert.rejects(() => askGraphOpsCloudFullFidelity("Explain", payload.selection,
      "trace-1", {acknowledgeExactDisclosure: true, provider,
        fetchImpl: async () => { called = true; return new Response("{}"); }}),
    /Unknown cloud provider/);
  }
  assert.equal(called, false);
  assert.deepEqual(Object.keys(CLOUD_PROVIDERS).sort(), ["mistral", "ollama-cloud"]);
});
