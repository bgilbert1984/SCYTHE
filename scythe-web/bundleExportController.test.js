import assert from "node:assert/strict";
import test from "node:test";
import {webcrypto} from "node:crypto";

import {BundleExportController, PROFILES, describeCache, describeJob, formatAge, formatBytes} from "./bundleExportController.js";

const BYTES = new TextEncoder().encode("<html>bundle</html>");
async function sha(buf) { return [...new Uint8Array(await webcrypto.subtle.digest("SHA-256", buf))].map((b) => b.toString(16).padStart(2, "0")).join(""); }
const json = (body, status = 200) => new Response(JSON.stringify(body), {status, headers: {"Content-Type": "application/json"}});
const job = (o = {}) => ({jobId: "job-aaaaaaaaaaaa", state: "running", stage: "build", stagesDone: 1, stageCount: 4, elapsedSeconds: 3.2, ...o});

async function harness(routes) {
  const calls = [], saved = [];
  const fetchImpl = async (url, init = {}) => {
    calls.push({url, method: init.method ?? "GET", body: init.body});
    for (const [pattern, handler] of routes) if (url.includes(pattern)) { const r = await handler(url, init); if (r) return r; }
    return json({error: "no route"}, 404);
  };
  const controller = new BundleExportController({fetchImpl, cryptoImpl: webcrypto, saveBlob: (blob, name) => saved.push({blob, name}), pollMilliseconds: 5});
  const phases = []; controller.subscribe((s) => phases.push(s.phase));
  return {controller, calls, saved, phases};
}
async function until(controller, phase, ms = 2000) {
  const end = Date.now() + ms;
  while (controller.state.phase !== phase && Date.now() < end) await new Promise((r) => setTimeout(r, 5));
  assert.equal(controller.state.phase, phase, controller.state.message);
}
const download = async (sha256, extra = {}) => new Response(BYTES, {status: 200, headers: {"X-Bundle-SHA256": sha256 ?? await sha(BYTES), "Content-Disposition": 'attachment; filename="b.html"', ...extra}});

test("viewport and investigation are offered; the full graph says why it is not", () => {
  assert.deepEqual(PROFILES.map((p) => [p.id, p.available]), [["viewport", true], ["investigation", true], ["full", false]]);
  assert.match(PROFILES[2].reason, /not available in this build/);
});

test("cache text states currency exactly and never invents a delta", () => {
  const base = {ageSeconds: 240, bytes: 7000000, graphRevision: "graph-abc", sameRevision: true, usable: true, staleReasons: []};
  assert.match(describeCache(base), /4 min old · 6\.7 MB · revision graph-abc · same graph revision/);
  const stale = describeCache({...base, usable: false, sameRevision: false, staleReasons: ["the graph revision has changed since this bundle was built"]});
  assert.match(stale, /STALE: the graph revision has changed/); assert.doesNotMatch(stale, /behind|more edges|new edges/i);
  assert.match(describeCache({...base, usable: false, sameRevision: null}), /cannot be confirmed/);
  assert.equal(describeCache(null), "No cached bundle for this scope.");
  assert.equal(formatAge(30), "30 s"); assert.equal(formatAge(600), "10 min"); assert.equal(formatBytes(2048), "2 KB");
});

test("job text shows stage counts and elapsed time, never a percentage", () => {
  const t = describeJob(job()); assert.match(t, /Stage 2 of 4: building the bundle · 3 s/); assert.doesNotMatch(t, /%/);
  assert.match(describeJob(job({state: "queued"})), /Queued/); assert.match(describeJob(job({state: "failed", error: "boom"})), /Failed: boom/);
  assert.equal(describeJob(job({state: "cancelled"})), "Cancelled");
});

test("cache check passes the live revision and the infrastructure choice, and exposes the usable match", async () => {
  const h = await harness([["/api/bundles/cache", () => json({matches: [{artifactId: "bnd-1", usable: false, sameRevision: false, staleReasons: ["x"]}, {artifactId: "bnd-0", usable: true}]})]]);
  await h.controller.checkCache({revision: "graph-9", includeInfrastructure: true});
  assert.equal(h.controller.state.phase, "ready"); assert.equal(h.controller.state.cache.usable.artifactId, "bnd-0"); assert.equal(h.controller.state.cache.newest.artifactId, "bnd-1");
  assert.match(h.calls[0].url, /revision=graph-9/); assert.match(h.calls[0].url, /include_infrastructure=1/);
  await h.controller.checkCache({revision: "graph-9"}); assert.doesNotMatch(h.calls[1].url, /include_infrastructure/);
});

test("a missing, unauthorised or unreachable service is reported as unavailable (the page keeps the v1 download)", async () => {
  for (const [status, text] of [[404, /does not have the bundle service/], [401, /authentication/]]) {
    const h = await harness([["/api/bundles/cache", () => json({error: "x"}, status)]]);
    await h.controller.checkCache({}); assert.equal(h.controller.state.phase, "unavailable"); assert.match(h.controller.state.message, text);
  }
  const c = new BundleExportController({fetchImpl: async () => { throw new TypeError("network down"); }, cryptoImpl: webcrypto});
  await c.checkCache({}); assert.equal(c.state.phase, "unavailable"); assert.match(c.state.message, /unreachable \(network down\)/);
});

test("a usable cached bundle is downloaded and verified without building", async () => {
  const digest = await sha(BYTES);
  const h = await harness([["/api/bundles/jobs", () => json({outcome: "cached", artifact: {artifactId: "bnd-1", sha256: digest}})], ["/api/bundles/artifacts/bnd-1", () => download()]]);
  await h.controller.start({revision: "graph-1"});
  assert.equal(h.controller.state.phase, "done"); assert.equal(h.saved.length, 1); assert.equal(h.saved[0].name, "b.html");
  assert.match(h.controller.state.message, /verified/); assert.equal(JSON.parse(h.calls[0].body).reuse, true); assert.equal(h.controller.state.result.sha256, digest);
});

test("fresh=true asks for a build; progress is tracked to completion; then the artifact is downloaded and saved", async () => {
  let polls = 0;
  const h = await harness([
    ["/api/bundles/jobs/job-", () => json(++polls < 3 ? job({stagesDone: polls}) : job({state: "complete", stagesDone: 4, artifactId: "bnd-2"}))],
    ["/api/bundles/jobs", (u, i) => i.method === "POST" ? json({outcome: "started", job: job({state: "queued", stagesDone: 0})}, 202) : null],
    ["/api/bundles/artifacts/bnd-2", () => download()],
  ]);
  await h.controller.start({revision: "graph-1", includeInfrastructure: true}, {fresh: true});
  await until(h.controller, "done");
  const body = JSON.parse(h.calls[0].body); assert.equal(body.reuse, false); assert.equal(body.includeInfrastructure, true);
  assert.ok(h.phases.includes("building")); assert.equal(h.saved.length, 1); assert.ok(polls >= 3);
});

test("infrastructure is requested only when explicitly true", async () => {
  const h = await harness([["/api/bundles/jobs", () => json({error: "stop"}, 400)]]);
  await h.controller.start({includeInfrastructure: "yes"}); assert.equal(JSON.parse(h.calls[0].body).includeInfrastructure, false);
  assert.equal(h.controller.state.phase, "error"); assert.equal(h.controller.state.message, "stop");
});

test("a failed job is shown with its reason and nothing is saved; a cancelled job returns to idle", async () => {
  let state = "failed";
  const h = await harness([["/api/bundles/jobs/job-", () => json(job({state, error: "the builder failed: boom"}))], ["/api/bundles/jobs", (u, i) => i.method === "POST" ? json({outcome: "started", job: job()}, 202) : null]]);
  await h.controller.start({}); await until(h.controller, "error");
  assert.match(h.controller.state.message, /Failed: the builder failed: boom/); assert.equal(h.saved.length, 0);
  state = "cancelled"; await h.controller.start({}); await until(h.controller, "idle"); assert.equal(h.saved.length, 0);
});

test("cancel posts to the running job", async () => {
  const h = await harness([["/cancel", () => json(job({state: "cancelled"}))], ["/api/bundles/jobs/job-", () => json(job())], ["/api/bundles/jobs", (u, i) => i.method === "POST" ? json({outcome: "joined", job: job()}, 202) : null]]);
  await h.controller.start({}); await h.controller.cancel(); h.controller.reset();
  assert.ok(h.calls.some((c) => c.method === "POST" && c.url.endsWith("/api/bundles/jobs/job-aaaaaaaaaaaa/cancel")));
});

test("a download whose bytes do not match the service's digest is discarded", async () => {
  const wrong = "0".repeat(64);
  const h = await harness([["/api/bundles/artifacts/bnd-1", () => download(wrong)]]);
  await h.controller.download("bnd-1"); assert.equal(h.controller.state.phase, "error"); assert.match(h.controller.state.message, /discarded, not saved/); assert.equal(h.saved.length, 0);
  const h2 = await harness([["/api/bundles/artifacts/bnd-1", () => download()]]);               // header is right, but the cache told us a different digest
  await h2.controller.download("bnd-1", "f".repeat(64)); assert.equal(h2.controller.state.phase, "error"); assert.equal(h2.saved.length, 0);
  const h3 = await harness([["/api/bundles/artifacts/bnd-1", () => new Response(BYTES, {status: 200})]]);   // no digest header at all
  await h3.controller.download("bnd-1"); assert.equal(h3.controller.state.phase, "error"); assert.equal(h3.saved.length, 0);
});

test("download errors from the service are reported, not saved", async () => {
  const h = await harness([["/api/bundles/artifacts/bnd-1", () => json({error: "the stored bundle failed its digest check and was removed"}, 404)]]);
  await h.controller.download("bnd-1"); assert.equal(h.controller.state.phase, "error"); assert.match(h.controller.state.message, /digest check and was removed/); assert.equal(h.saved.length, 0);
});

test("timers are called without the controller as `this`, as browsers require", async () => {
  let badThis = false;
  const setTimeoutImpl = function (fn, ms) { if (this instanceof BundleExportController) badThis = true; return setTimeout(fn, ms); };
  const clearTimeoutImpl = function (id) { if (this instanceof BundleExportController) badThis = true; return clearTimeout(id); };
  const fetchImpl = async (url, init = {}) => url.includes("/api/bundles/jobs/job-") ? json(job({state: "failed", error: "x"})) : json({outcome: "started", job: job()}, 202);
  const c = new BundleExportController({fetchImpl, cryptoImpl: webcrypto, setTimeoutImpl, clearTimeoutImpl, pollMilliseconds: 5});
  await c.start({}); await until(c, "error"); c.destroy();
  assert.equal(badThis, false);
});

const CRIT = {query: "36352", protocol: "tcp", focusId: "", depth: 1, start: null, end: null};

test("investigation: the cache lookup and the job request carry the same criteria, and the infrastructure option is never sent", async () => {
  const h = await harness([["/api/bundles/cache", () => json({matches: []})], ["/api/bundles/jobs", (u, init) => init.method === "POST" ? json({outcome: "started", job: job()}, 202) : null]]);
  const params = {profile: "investigation", criteria: {...CRIT, focusId: "host:1.2.3.4", depth: 2, start: 100, end: 200}, revision: "graph-9", includeInfrastructure: true};
  await h.controller.checkCache(params); await h.controller.start(params);
  const q = new URL("http://x" + h.calls[0].url).searchParams, body = JSON.parse(h.calls.find((c) => c.method === "POST").body);
  assert.deepEqual(Object.fromEntries(q), {profile: "investigation", revision: "graph-9", query: "36352", protocol: "tcp", focus_id: "host:1.2.3.4", depth: "2", start: "100", end: "200"});
  assert.deepEqual(body, {profile: "investigation", query: "36352", protocol: "tcp", focusId: "host:1.2.3.4", depth: 2, start: 100, end: 200, includeInfrastructure: false, revision: "graph-9", reuse: true});
  h.controller.destroy?.();
});

test("investigation without a focus sends no depth, and the viewport request is unchanged", async () => {
  const h = await harness([["/api/bundles/cache", () => json({matches: []})]]);
  await h.controller.checkCache({profile: "investigation", criteria: CRIT, revision: "r"});
  assert.equal(new URL("http://x" + h.calls[0].url).searchParams.has("depth"), false);
  await h.controller.checkCache({revision: "r", includeInfrastructure: true});
  assert.equal(h.calls[1].url, "/api/bundles/cache?profile=viewport&revision=r&include_infrastructure=1");
});

test("a late cache answer for older criteria cannot replace the state for newer ones", async () => {
  let release; const gate = new Promise((r) => { release = r; });
  const h = await harness([["/api/bundles/cache", async (url) => { if (url.includes("query=old")) { await gate; return json({matches: [{artifactId: "bnd-old", usable: true}]}); } return json({matches: []}); }]]);
  const slow = h.controller.checkCache({profile: "investigation", criteria: {...CRIT, query: "old"}, revision: "r"});
  await h.controller.checkCache({profile: "investigation", criteria: {...CRIT, query: "new"}, revision: "r"});
  release(); await slow;
  assert.equal(h.controller.state.cache.usable, null); assert.equal(h.controller.state.params.criteria.query, "new");
});
