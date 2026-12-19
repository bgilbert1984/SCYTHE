import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

// The hub refuses the GraphOps, bundle and TAK-ML routes to a request without a session (nginx makes every public request look local).
// shared_auth.js attaches the session to those fetches, same origin only, never over a header the page set.
const source = readFileSync(new URL("../assets/js/shared_auth.js", import.meta.url), "utf8");

function page({token = "tok-1", broker = null, role = "instance"} = {}) {
  const calls = [];
  const window = {
    SCYTHE_RUNTIME: {runtimeRole: role, storagePrefix: role === "broker" ? "scythe:orchestrator" : "inst"},
    location: {origin: "https://scythe.example", href: "https://scythe.example/scythe-web/regional-rf-demo.html"},
    fetch: (input, init) => { calls.push({input, init}); return Promise.resolve({ok: true}); },
    dispatchEvent: () => {},
  };
  const store = token ? {"inst:operatorSession": JSON.stringify({sessionToken: token})} : {};
  const bstore = broker ? {"scythe:orchestrator:brokerSession": JSON.stringify({sessionToken: broker})} : {};
  const context = {
    window, document: {cookie: ""}, URL, Headers, Event: class {},
    ScytheTransport: {clearSessionToken: () => {}},
    localStorage: {getItem: (k) => store[k] ?? null, setItem: () => {}, removeItem: () => {}},
    sessionStorage: {getItem: (k) => bstore[k] ?? null, setItem: () => {}, removeItem: () => {}},
  };
  vm.createContext(context);
  vm.runInContext(source, context);
  return {window, calls};
}
const sent = (calls, i = 0) => new Headers(calls[i].init && calls[i].init.headers);

test("a GraphOps, bundle or TAK-ML fetch carries the session", async () => {
  for (const path of ["/api/graphops/directives/preview", "/api/bundles/jobs", "/api/tak-ml/kserve/infer", "/scythe/i/scythe-8e8d990d/api/bundles/jobs"]) {
    const p = page();
    await p.window.fetch(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: "{}"});
    assert.equal(sent(p.calls).get("Authorization"), "Bearer tok-1", path);
    assert.equal(sent(p.calls).get("X-Session-Token"), "tok-1", path);
    assert.equal(sent(p.calls).get("Content-Type"), "application/json", path);
    assert.equal(p.calls[0].init.method, "POST");
  }
});

test("other paths and other origins are left alone", async () => {
  const p = page();
  await p.window.fetch("/api/rf-hypergraph/status");
  await p.window.fetch("https://other.example/api/graphops/workbench", {method: "POST"});
  await p.window.fetch("//other.example/api/graphops/workbench");
  assert.equal(p.calls.length, 3);
  for (const c of p.calls) assert.equal(c.init === undefined || !new Headers(c.init.headers).has("Authorization"), true, String(c.input));
});

test("a header the page set is never overwritten", async () => {
  const p = page();
  await p.window.fetch("/api/graphops/workbench", {headers: {Authorization: "Bearer mine"}});
  assert.equal(sent(p.calls).get("Authorization"), "Bearer mine");
});

test("with no session the request goes out unchanged", async () => {
  const p = page({token: null});
  const init = {method: "POST"};
  await p.window.fetch("/api/graphops/workbench", init);
  assert.equal(p.calls[0].init, init);
});

test("an instance page with no session of its own falls back to the broker session", async () => {
  const p = page({token: null, broker: "broker-tok"});
  await p.window.fetch("/api/graphops/host-trace", {method: "POST"});
  assert.equal(sent(p.calls).get("Authorization"), "Bearer broker-tok");
  assert.equal(sent(p.calls).get("X-Session-Token"), "broker-tok");
});

test("the instance's own session wins over the broker session", async () => {
  const p = page({token: "own-tok", broker: "broker-tok"});
  await p.window.fetch("/api/bundles/jobs", {method: "POST"});
  assert.equal(sent(p.calls).get("Authorization"), "Bearer own-tok");
});

test("a broker page reads only its own session, and the fallback never leaves the origin or the gated paths", async () => {
  const b = page({token: null, broker: "broker-tok", role: "broker"});
  await b.window.fetch("/api/graphops/workbench", {method: "POST"});
  assert.equal(sent(b.calls).get("Authorization"), "Bearer broker-tok");   // its own key
  const p = page({token: null, broker: "broker-tok"});
  await p.window.fetch("https://other.example/api/graphops/workbench", {method: "POST"});
  await p.window.fetch("/api/rf-hypergraph/status");
  for (const c of p.calls) assert.equal(c.init === undefined || !new Headers(c.init.headers).has("Authorization"), true, String(c.input));
});
