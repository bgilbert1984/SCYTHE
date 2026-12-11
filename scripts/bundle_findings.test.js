'use strict';
const test = require('node:test');
const assert = require('node:assert');
const F = require('./bundle_findings.js');

const nodes = [{ id: 'a', kind: 'network_host', evidenceClass: 'observed' }, { id: 'b', kind: 'network_host' }, { id: 'city', kind: 'geographic_city_context', evidenceClass: 'INFERRED' }];
const edges = [{ id: 'e1', kind: 'network_flow', evidenceClass: 'OBSERVED' }, { id: 'm', kind: 'geoip_city_membership', evidenceClass: 'INFERRED' }];
const look = F.lookup(nodes, edges);
const hyp = (o = {}) => F.normalize({ id: 'h1', kind: 'hypothesis', title: 'Scanner', status: 'SUPPORTED', refs: [{ type: 'node', id: 'a', role: 'supports' }], ...o }).record;

test('records are normalised: title required, lengths bounded, unknown fields dropped, duplicate refs removed', () => {
  assert.ok(F.normalize({ id: 'x', title: '  ' }).error); assert.ok(F.normalize(null).error); assert.ok(F.normalize({ title: 't' }).error);
  const r = F.normalize({ id: 'x', title: 'T'.repeat(500), text: 'y'.repeat(9000), evil: 1, tags: ['a', '', 'b'.repeat(99)], refs: [{ type: 'node', id: 'a' }, { type: 'node', id: 'a' }, { type: 'host', id: 'q' }, { type: 'edge' }] }).record;
  assert.strictEqual(r.title.length, 160); assert.strictEqual(r.text.length, 4000); assert.strictEqual(r.evil, undefined);
  assert.deepStrictEqual(r.tags.map(t => t.length), [1, 40]); assert.deepStrictEqual(r.refs, [{ type: 'node', id: 'a', role: 'context' }]);
  assert.strictEqual(r.provenance, 'ANALYST_STATEMENT'); assert.strictEqual(r.status, 'NOTE');
});

test('only hypotheses carry supports/contradicts roles; invalid statuses fall back to the first state, never to SUPPORTED', () => {
  const f = F.normalize({ id: 'f', title: 't', status: 'SUPPORTED', refs: [{ type: 'node', id: 'a', role: 'supports' }] }).record;
  assert.strictEqual(f.status, 'NOTE'); assert.strictEqual(f.refs[0].role, 'context');
  assert.strictEqual(hyp({ status: 'banana' }).status, 'OPEN'); assert.strictEqual(hyp().status, 'SUPPORTED');
});

test('model-authored records are held to NOTE/OPEN and marked unverified', () => {
  const m = F.normalize({ id: 'm', kind: 'hypothesis', title: 'AI idea', author: 'model', status: 'SUPPORTED' }).record;
  assert.strictEqual(m.status, 'OPEN'); assert.strictEqual(m.provenance, 'MODEL_GENERATED_UNVERIFIED');
  assert.strictEqual(F.normalize({ id: 'n', title: 't', author: 'model', status: 'INFERENCE' }).record.status, 'NOTE');
});

test('check reports what each reference is in this snapshot and never changes the status', () => {
  const r = hyp({ refs: [{ type: 'node', id: 'a', role: 'supports' }, { type: 'edge', id: 'e1', role: 'supports' }, { type: 'node', id: 'gone', role: 'contradicts' }] });
  const c = F.check(r, look);
  assert.deepStrictEqual(c.mix.supports, { OBSERVED: 2 }); assert.strictEqual(c.missing, 1);
  assert.deepStrictEqual(c.warnings, ['1 referenced entry is not in this snapshot']);
  assert.strictEqual(r.status, 'SUPPORTED');
});

test('warnings: SUPPORTED without present support, support that is all inferred, contradicting entries alongside, CONTRADICTED with none, derived city context', () => {
  assert.match(F.check(hyp({ refs: [] }), look).warnings[0], /no supporting entry present/);
  assert.match(F.check(hyp({ refs: [{ type: 'node', id: 'b', role: 'supports' }] }), look).warnings.join(), /inferred or unclassified/);   // b has no evidence class
  assert.match(F.check(hyp({ refs: [{ type: 'node', id: 'a', role: 'supports' }, { type: 'edge', id: 'e1', role: 'contradicts' }] }), look).warnings.join(), /also referenced/);
  assert.match(F.check(hyp({ status: 'CONTRADICTED', refs: [] }), look).warnings.join(), /no contradicting entry/);
  assert.match(F.check(hyp({ refs: [{ type: 'node', id: 'city', role: 'supports' }, { type: 'node', id: 'a', role: 'supports' }] }), look).warnings.join(), /derived city context/);
  assert.deepStrictEqual(F.check(hyp(), look).warnings, []);
  assert.deepStrictEqual(F.check(hyp({ status: 'OPEN', refs: [] }), look).warnings, []);
});

test('export/import: bound to the snapshot digest, mismatches and bad records are reported, nothing unknown survives', () => {
  const a = hyp(), b = F.normalize({ id: 'f2', title: 'note' }).record;
  const env = F.exportEnvelope([a, b], { graphSha256: 'abc', sessionId: 's', exportedAtUtc: 't' });
  const ok = F.importEnvelope(JSON.parse(JSON.stringify(env)), 'abc'); assert.strictEqual(ok.bindingMatches, true); assert.strictEqual(ok.findings.length, 2);
  const other = F.importEnvelope(env, 'zzz'); assert.strictEqual(other.bindingMatches, false); assert.strictEqual(other.boundTo, 'abc'); assert.strictEqual(other.ok, true);
  assert.strictEqual(F.importEnvelope({ schema: 'x' }, 'abc').ok, false);
  const bad = F.importEnvelope({ schema: F.SCHEMA, binding: {}, findings: [{ id: 'a', title: 'ok', x: 1 }, { id: 'a', title: 'dup' }, { id: 'q' }, 5] }, 'abc');
  assert.strictEqual(bad.findings.length, 1); assert.strictEqual(bad.problems.length, 3); assert.strictEqual(bad.findings[0].x, undefined);
  assert.strictEqual(bad.bindingMatches, false);
});

test('loopback guard: only localhost, 127.0.0.1 and [::1]; lookalikes, userinfo and other schemes are refused', () => {
  for (const u of ['http://localhost:11434', 'http://127.0.0.1:11434/', 'https://localhost', 'http://[::1]:8080/v1']) assert.strictEqual(F.isLoopbackUrl(u), true, u);
  for (const u of ['http://example.com', 'http://localhost.evil.com', 'http://127.0.0.1.evil.com', 'http://user@127.0.0.1', 'ftp://localhost', 'http://10.0.0.5:11434', 'http://0.0.0.0:1', '', null, 'localhost:11434']) assert.strictEqual(F.isLoopbackUrl(u), false, String(u));
});

test('the prompt contains only the supplied records, is bounded, and tells the model not to invent routes, locations or attribution', () => {
  const p = F.buildPrompt([{ type: 'node', id: 'a', text: 'host a' }, { type: 'edge', id: 'e1', text: 'x'.repeat(5000) }], 'what is this?');
  assert.match(p.prompt, /Use ONLY the records below/); assert.match(p.prompt, /Do not claim routes, device locations, intent or attribution/);
  assert.ok(p.prompt.includes('[node a]') && p.prompt.includes('QUESTION: what is this?')); assert.strictEqual(p.recordsIncluded, 2);
  const many = F.buildPrompt(Array.from({ length: 40 }, (_, i) => ({ type: 'node', id: 'n' + i, text: 'y'.repeat(1400) })), 'q');
  assert.ok(many.prompt.length < 12000 + 1500); assert.ok(many.recordsOmitted > 0); assert.strictEqual(many.recordsIncluded + many.recordsOmitted, 40);
});

test('ask sends nothing when off, non-loopback, or without a model; formats both API styles; reports endpoint failures plainly', async () => {
  let calls = 0; const fx = (j, ok = true, status = 200) => (u, i) => { calls++; fx.last = { u, i }; return Promise.resolve({ ok, status, json: () => Promise.resolve(j) }); };
  await assert.rejects(F.ask({ enabled: false, endpoint: 'http://localhost:1', model: 'm' }, 'p', fx({})), /off/);
  await assert.rejects(F.ask({ enabled: true, endpoint: 'http://evil.example', model: 'm' }, 'p', fx({})), /loopback/);
  await assert.rejects(F.ask({ enabled: true, endpoint: 'http://localhost:1', model: '' }, 'p', fx({})), /model/);
  assert.strictEqual(calls, 0);
  const o = await F.ask({ enabled: true, endpoint: 'http://localhost:11434/', model: 'm', api: 'ollama' }, 'hi', fx({ response: 'ans' }));
  assert.strictEqual(o.text, 'ans'); assert.strictEqual(fx.last.u, 'http://localhost:11434/api/generate'); assert.strictEqual(JSON.parse(fx.last.i.body).stream, false);
  const a = await F.ask({ enabled: true, endpoint: 'http://127.0.0.1:8080', model: 'm', api: 'openai' }, 'hi', fx({ choices: [{ message: { content: 'ans2' } }] }));
  assert.strictEqual(a.text, 'ans2'); assert.strictEqual(fx.last.u, 'http://127.0.0.1:8080/v1/chat/completions');
  await assert.rejects(F.ask({ enabled: true, endpoint: 'http://localhost:1', model: 'm' }, 'p', fx({}, false, 500)), /HTTP 500/);
  await assert.rejects(F.ask({ enabled: true, endpoint: 'http://localhost:1', model: 'm' }, 'p', fx({ response: '  ' })), /no text/);
});
