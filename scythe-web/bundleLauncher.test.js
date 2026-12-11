import assert from "node:assert/strict";
import test from "node:test";
import {webcrypto} from "node:crypto";

import {mountBundlePanel, panelModel, scopeFromLocation} from "./bundleLauncher.js";
import {BundleExportController} from "./bundleExportController.js";
import {mountHub} from "./hubSummaryView.js";

const json = (body, status = 200) => new Response(JSON.stringify(body), {status, headers: {"Content-Type": "application/json"}});

class FakeEl {
  constructor(tag) { this.tag = tag; this.children = []; this.style = {}; this.dataset = {}; this.listeners = {}; this._text = ""; this.hidden = false; this.className = ""; }
  append(...kids) { this.children.push(...kids); }
  set textContent(v) { this._text = v; if (v === "") this.children = []; }
  get textContent() { return this._text + this.children.map((c) => c.textContent).join("|"); }
  addEventListener(type, fn) { (this.listeners[type] ??= []).push(fn); }
  click(target = this) { for (const fn of this.listeners.click ?? []) fn({target}); }
  find(pred, out = []) { if (pred(this)) out.push(this); for (const c of this.children) c.find(pred, out); return out; }
}
const doc = {createElement: (tag) => new FakeEl(tag)};

test("a page under /scythe/i/<id>/ is scoped to its own instance and uses the path-scoped routes; anywhere else the server pins its primary", () => {
  assert.deepEqual(scopeFromLocation("/scythe/i/scythe-8e8d990d/command-ops-visualization.html", "https://h"), {apiBase: "https://h/scythe/i/scythe-8e8d990d", instance: "scythe-8e8d990d"});
  assert.deepEqual(scopeFromLocation("/scythe/i/scythe-8e8d990d", "https://h"), {apiBase: "https://h/scythe/i/scythe-8e8d990d", instance: "scythe-8e8d990d"});
  assert.deepEqual(scopeFromLocation("/command-ops-visualization.html", "https://h", "http://lan:5001/"), {apiBase: "http://lan:5001", instance: ""});
  assert.equal(scopeFromLocation("/scythe/i/not-an-id/x", "https://h").instance, "");
  assert.equal(scopeFromLocation("/scythe/i/scythe-8e8d990dEVIL/x", "https://h").instance, "");
});

test("the panel model offers only what is true: cached download only when usable, cancel only while building", () => {
  const usable = {phase: "ready", cache: {usable: {usable: true, artifactId: "a", ageSeconds: 5, bytes: 2048, graphRevision: "r1", sameRevision: true}, newest: null, matches: []}};
  assert.deepEqual(panelModel(usable).buttons, ["download-cached", "generate-fresh"]);
  const stale = {phase: "ready", cache: {usable: null, newest: {ageSeconds: 5, bytes: 1, graphRevision: "r0", sameRevision: false, staleReasons: ["the graph revision has changed since this bundle was built"]}}};
  const m = panelModel(stale); assert.deepEqual(m.buttons, ["generate"]); assert.ok(m.lines.some((l) => /STALE/.test(l)));
  assert.deepEqual(panelModel({phase: "building", job: {state: "running", stage: "build", stagesDone: 1, stageCount: 4, elapsedSeconds: 2}}).buttons, ["cancel"]);
  assert.ok(panelModel({phase: "building", job: null}).lines.includes("Stage count only; no percentage is estimated."));
  assert.ok(panelModel({phase: "unavailable", message: "Server bundle service unavailable: x."}).warns.length === 1);
  assert.ok(panelModel({phase: "ready", cache: {usable: null, newest: null}}, {instance: "scythe-aaaaaaaa"}).lines[0].includes("scythe-aaaaaaaa"));
});

test("the panel checks the cache for its own instance with the live revision, then builds and downloads on request", async () => {
  const urls = [];
  const fetchImpl = async (url, init = {}) => {
    urls.push([init.method ?? "GET", url]);
    if (url.includes("/api/bundles/cache")) return json({matches: []});
    if (url.includes("/api/bundles/jobs") && init.method === "POST") return json({outcome: "started", job: {jobId: "job-1", state: "running", stage: "capture", stagesDone: 0, stageCount: 4, elapsedSeconds: 0, stages: []}}, 202);
    return json({error: "no route"}, 404);
  };
  const panel = new FakeEl("div"), scope = {apiBase: "https://h/scythe/i/scythe-bbbbbbbb", instance: "scythe-bbbbbbbb"};
  const m = mountBundlePanel({document: doc, panel, scope, fetchImpl, fetchRevision: async () => "graph-7", controllerOptions: {cryptoImpl: webcrypto, pollMilliseconds: 1000000, setTimeoutImpl: () => 0, clearTimeoutImpl: () => {}}});
  await m.open();
  assert.equal(panel.hidden, false);
  assert.equal(urls[0][1], "https://h/scythe/i/scythe-bbbbbbbb/api/bundles/cache?profile=viewport&instance=scythe-bbbbbbbb&revision=graph-7");
  const button = panel.find((n) => n.dataset.bundleAction === "generate")[0]; assert.ok(button);
  panel.click(button); await new Promise((r) => setTimeout(r, 10));
  const post = urls.find(([method]) => method === "POST"); assert.equal(post[1], "https://h/scythe/i/scythe-bbbbbbbb/api/bundles/jobs");
  assert.equal(m.controller.state.phase, "building");
  await m.open();                                                      // reopening while a job runs shows it; it does not start another or reset it
  assert.equal(urls.filter(([method]) => method === "POST").length, 1); assert.equal(m.controller.state.phase, "building");
  panel.click(panel.find((n) => n.dataset.bundleAction === "close")[0]); assert.equal(panel.hidden, true);
});

test("a failed revision lookup degrades to 'currency cannot be confirmed', never to a guessed revision", async () => {
  const panel = new FakeEl("div"), urls = [];
  const fetchImpl = async (url) => { urls.push(url); return json({matches: []}); };
  const m = mountBundlePanel({document: doc, panel, scope: {apiBase: "", instance: ""}, fetchImpl, fetchRevision: async () => { throw new Error("down"); }});
  await m.open(); assert.equal(urls[0], "/api/bundles/cache?profile=viewport");
});

test("the controller sends the instance with both the lookup and the job request", async () => {
  const calls = [];
  const fetchImpl = async (url, init = {}) => { calls.push({url, body: init.body}); return url.includes("/cache") ? json({matches: []}) : json({outcome: "started", job: {jobId: "j", state: "queued", stages: []}}, 202); };
  const c = new BundleExportController({fetchImpl, cryptoImpl: webcrypto, setTimeoutImpl: () => 0, clearTimeoutImpl: () => {}});
  await c.checkCache({instance: "scythe-aaaaaaaa", revision: "r"}); await c.start({instance: "scythe-aaaaaaaa", revision: "r"});
  assert.equal(new URL("http://x" + calls[0].url).searchParams.get("instance"), "scythe-aaaaaaaa");
  assert.equal(JSON.parse(calls[1].body).instance, "scythe-aaaaaaaa");
  c.destroy?.();
});

test("the Mission Hub shows a Bundle button only for instances that can be bundled, wired to that instance's id", async () => {
  const instances = [{id: "scythe-aaaaaaaa", name: "A", status: "running", port: 1, info: {}}, {id: "scythe-bbbbbbbb", name: "B", status: "ready", port: 2, info: {}}, {id: "scythe-cccccccc", name: "C", status: "starting", port: 3, info: {}}];
  const root = new FakeEl("div"), opened = [];
  const hubDoc = {createElement: (tag) => new FakeEl(tag), hidden: false};
  mountHub({root, document: hubDoc, fetchImpl: async () => json({instances}), setTimer: null, onBundle: (id) => opened.push(id)});
  await new Promise((r) => setTimeout(r, 10));
  const buttons = root.find((n) => n.dataset.bundleInstance);
  assert.deepEqual(buttons.map((b) => b.dataset.bundleInstance), ["scythe-aaaaaaaa", "scythe-bbbbbbbb"]);
  buttons[1].click(); assert.deepEqual(opened, ["scythe-bbbbbbbb"]);
  const plain = new FakeEl("div"); mountHub({root: plain, document: hubDoc, fetchImpl: async () => json({instances}), setTimer: null}); await new Promise((r) => setTimeout(r, 10));
  assert.equal(plain.find((n) => n.dataset.bundleInstance).length, 0);                       // no handler, no button
});
