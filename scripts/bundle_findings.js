/*
 * Captured findings, hypothesis exploration and an optional local-AI adapter for the session bundle (Hypergraph Bundle V2, slice 7).
 * Plain ES5; embedded in the bundle and unit-tested under node.
 *
 * Principles:
 *  - A finding or hypothesis is the ANALYST'S statement about the snapshot. It is never evidence, never changes the graph, and is stored apart from it.
 *  - A hypothesis status (OPEN / SUPPORTED / CONTRADICTED / INCONCLUSIVE) is set by a person. Nothing here scores or decides it. The check only lists what the
 *    referenced entries ARE in this snapshot (present or missing, evidence class) and warns when a status is not backed by what is referenced.
 *  - Model output (optional, off by default, loopback endpoint only) is stored as MODEL_GENERATED_UNVERIFIED, can never be SUPPORTED or CONTRADICTED, and the
 *    prompt contains only records already inside the bundle.
 */
(function (root) {
  var SCHEMA = 'scythe.bundle-findings.v1';
  var LIM = { title: 160, text: 4000, refs: 200, findings: 500, tags: 12, tag: 40, prompt: 12000, item: 1500, items: 12, answer: 8000 };
  var KINDS = ['finding', 'hypothesis'], FSTAT = ['NOTE', 'OBSERVATION', 'INFERENCE'], HSTAT = ['OPEN', 'SUPPORTED', 'CONTRADICTED', 'INCONCLUSIVE'];
  var ROLES = ['supports', 'contradicts', 'context'];

  function s(v, n) { return (v === undefined || v === null ? '' : String(v)).slice(0, n); }
  function has(a, v) { return a.indexOf(v) >= 0; }

  /** Normalise one record. Unknown fields are dropped; lengths are bounded; a model author is held to NOTE/OPEN. Returns {record} or {error}. */
  function normalize(input, ctx) {
    ctx = ctx || {};
    if (!input || typeof input !== 'object') return { error: 'not an object' };
    var kind = has(KINDS, input.kind) ? input.kind : 'finding', author = input.author === 'model' ? 'model' : 'analyst';
    var title = s(input.title, LIM.title).trim(); if (!title) return { error: 'a title is required' };
    var status = String(input.status || '').toUpperCase(), allowed = kind === 'hypothesis' ? HSTAT : FSTAT;
    status = has(allowed, status) ? status : allowed[0];
    if (author === 'model') status = allowed[0];                         // model output is never SUPPORTED/CONTRADICTED/INFERENCE
    var refs = [], seen = {};
    (Array.isArray(input.refs) ? input.refs : []).forEach(function (r) {
      if (!r || (r.type !== 'node' && r.type !== 'edge') || !r.id) return;
      var role = has(ROLES, r.role) ? r.role : 'context'; if (kind !== 'hypothesis' && role !== 'context') role = 'context';
      var key = r.type + '|' + r.id + '|' + role; if (seen[key] || refs.length >= LIM.refs) return; seen[key] = 1;
      refs.push({ type: r.type, id: s(r.id, 300), role: role });
    });
    var tags = (Array.isArray(input.tags) ? input.tags : []).map(function (t) { return s(t, LIM.tag).trim(); }).filter(Boolean).slice(0, LIM.tags);
    var id = s(input.id || ctx.id, 64); if (!id) return { error: 'an id is required' };
    return { record: { id: id, kind: kind, title: title, text: s(input.text, LIM.text), status: status, author: author,
      provenance: author === 'model' ? 'MODEL_GENERATED_UNVERIFIED' : 'ANALYST_STATEMENT', createdAtUtc: s(input.createdAtUtc || ctx.now, 40) || null, refs: refs, tags: tags } };
  }

  function lookup(nodes, edges) {
    var m = {};
    (nodes || []).forEach(function (n) { m['node|' + n.id] = { evidence: ev(n), derived: n.kind === 'geographic_city_context' }; });
    (edges || []).forEach(function (e) { m['edge|' + e.id] = { evidence: ev(e), derived: e.kind === 'geoip_city_membership' }; });
    return m;
  }
  function ev(x) { return typeof x.evidenceClass === 'string' && x.evidenceClass ? x.evidenceClass.toUpperCase() : 'UNCLASSIFIED'; }

  /** What each reference is in THIS snapshot, and warnings where a status is not backed by them. Never scores or changes a status. */
  function check(rec, look) {
    var refs = rec.refs.map(function (r) { var x = look[r.type + '|' + r.id]; return { type: r.type, id: r.id, role: r.role, present: !!x, evidenceClass: x ? x.evidence : null, derived: x ? x.derived : false }; });
    var mix = { supports: {}, contradicts: {}, context: {} }, missing = 0;
    refs.forEach(function (r) { if (!r.present) { missing++; return; } mix[r.role][r.evidenceClass] = (mix[r.role][r.evidenceClass] || 0) + 1; });
    var warnings = [], sup = refs.filter(function (r) { return r.role === 'supports'; }), supPresent = sup.filter(function (r) { return r.present; });
    var con = refs.filter(function (r) { return r.role === 'contradicts' && r.present; });
    if (missing) warnings.push(missing + ' referenced ' + (missing === 1 ? 'entry is' : 'entries are') + ' not in this snapshot');
    if (rec.kind === 'hypothesis') {
      if (rec.status === 'SUPPORTED' && !supPresent.length) warnings.push('marked SUPPORTED but no supporting entry present in this snapshot is referenced');
      if (rec.status === 'SUPPORTED' && supPresent.length && supPresent.every(function (r) { return r.evidenceClass !== 'OBSERVED'; })) warnings.push('every supporting entry is inferred or unclassified, none is observed');
      if (rec.status === 'SUPPORTED' && con.length) warnings.push(con.length + ' contradicting ' + (con.length === 1 ? 'entry is' : 'entries are') + ' also referenced');
      if (rec.status === 'CONTRADICTED' && !con.length) warnings.push('marked CONTRADICTED but no contradicting entry present in this snapshot is referenced');
      if (supPresent.some(function (r) { return r.derived; })) warnings.push('derived city context cannot support a hypothesis about observed traffic (it is inferred from GeoIP)');
    }
    return { refs: refs, mix: mix, missing: missing, warnings: warnings };
  }

  function exportEnvelope(list, binding) {
    return { schema: SCHEMA, binding: { graphSha256: s(binding && binding.graphSha256, 64), sessionId: s(binding && binding.sessionId, 64), exportedAtUtc: s(binding && binding.exportedAtUtc, 40) },
      findings: list.slice(0, LIM.findings) };
  }
  /** Validate an envelope. Records that fail are dropped and named; a snapshot mismatch is reported, not hidden. */
  function importEnvelope(obj, graphSha256) {
    if (!obj || obj.schema !== SCHEMA || !Array.isArray(obj.findings)) return { ok: false, problems: ['not a ' + SCHEMA + ' file'], findings: [], bindingMatches: false };
    var out = [], problems = [], ids = {};
    obj.findings.slice(0, LIM.findings).forEach(function (f, i) {
      var r = normalize(f); if (r.error) { problems.push('record ' + (i + 1) + ': ' + r.error); return; }
      if (ids[r.record.id]) { problems.push('record ' + (i + 1) + ': duplicate id ' + r.record.id); return; }
      ids[r.record.id] = 1; out.push(r.record);
    });
    if (obj.findings.length > LIM.findings) problems.push('only the first ' + LIM.findings + ' records were read');
    var match = !!graphSha256 && !!obj.binding && obj.binding.graphSha256 === graphSha256;
    return { ok: true, problems: problems, findings: out, bindingMatches: match, boundTo: obj.binding ? s(obj.binding.graphSha256, 64) : '' };
  }

  // ---- optional local AI (disabled by default; loopback only) ----
  function isLoopbackUrl(u) {
    var m = /^(https?):\/\/(localhost|127\.0\.0\.1|\[::1\])(:\d{1,5})?(\/[^\s]*)?$/i.exec(String(u || '').trim());
    return !!m && String(u).indexOf('@') < 0;
  }
  /** items: [{type,id,text}] drawn from records already in the bundle. Bounded, and says what the model is and is not allowed to assume. */
  function buildPrompt(items, question) {
    var head = 'You are assisting an analyst with a snapshot of recorded network observations. Use ONLY the records below. ' +
      'Separate what a record states (OBSERVED) from what is inferred (INFERRED, e.g. GeoIP location, ASN ownership). ' +
      'Do not claim routes, device locations, intent or attribution that the records do not state. Say when the records are insufficient. Be brief.' + '\n\n';
    var body = '', used = 0, omitted = 0;
    (items || []).forEach(function (it, i) {
      if (i >= LIM.items) { omitted++; return; }
      var block = '[' + it.type + ' ' + s(it.id, 200) + ']\n' + s(it.text, LIM.item) + '\n\n';
      if (body.length + block.length > LIM.prompt) { omitted++; return; } body += block; used++;
    });
    return { prompt: head + body + 'QUESTION: ' + s(question, 1000) + '\n', recordsIncluded: used, recordsOmitted: omitted };
  }
  function requestFor(cfg, prompt) {
    var base = String(cfg.endpoint || '').replace(/\/+$/, '');
    if (cfg.api === 'openai') return { url: base + '/v1/chat/completions', init: { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model: cfg.model, messages: [{ role: 'user', content: prompt }], stream: false }) } };
    return { url: base + '/api/generate', init: { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ model: cfg.model, prompt: prompt, stream: false }) } };
  }
  function parseAnswer(api, j) {
    var t = api === 'openai' ? (j && j.choices && j.choices[0] && j.choices[0].message && j.choices[0].message.content) : (j && j.response);
    return typeof t === 'string' && t.trim() ? t.slice(0, LIM.answer) : null;
  }
  /** cfg: {enabled, endpoint, model, api}. Resolves {text} or rejects with a plain-language reason. Nothing is sent unless enabled and loopback. */
  function ask(cfg, prompt, fetchImpl) {
    if (!cfg || !cfg.enabled) return Promise.reject(new Error('local AI is off'));
    if (!isLoopbackUrl(cfg.endpoint)) return Promise.reject(new Error('endpoint must be a loopback address (localhost, 127.0.0.1 or [::1]); nothing was sent'));
    if (!cfg.model) return Promise.reject(new Error('a model name is required'));
    var rq = requestFor(cfg, prompt);
    return fetchImpl(rq.url, rq.init).then(function (r) { if (!r.ok) throw new Error('the local endpoint answered HTTP ' + r.status); return r.json(); })
      .then(function (j) { var t = parseAnswer(cfg.api, j); if (!t) throw new Error('the local endpoint returned no text'); return { text: t }; });
  }

  var api = { SCHEMA: SCHEMA, LIMITS: LIM, KINDS: KINDS, FINDING_STATUS: FSTAT, HYPOTHESIS_STATUS: HSTAT, ROLES: ROLES, normalize: normalize, lookup: lookup, check: check,
    exportEnvelope: exportEnvelope, importEnvelope: importEnvelope, isLoopbackUrl: isLoopbackUrl, buildPrompt: buildPrompt, requestFor: requestFor, parseAnswer: parseAnswer, ask: ask };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.BundleFindings = api;
})(typeof window !== 'undefined' ? window : this);
