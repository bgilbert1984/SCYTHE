/*
 * Client for the server-side Hypergraph Bundle V2 export jobs (/api/bundles/*). Pure state machine plus fetch; the page owns the markup.
 *
 * Honesty rules carried from the service: progress is a STAGE COUNT (never an invented percentage); a cached bundle is offered for immediate
 * download only when the service says it is usable (same graph revision, recent); a bundle of another revision is shown as stale with the reason
 * and is never downloaded as if it were current; no "edges behind" figure is shown; a download whose bytes do not match the SHA-256 the service
 * sent is discarded, not saved. If the service is not there (older orchestrator, no auth, unreachable) the controller says so and the page keeps
 * the v1 browser-built snapshot available.
 */
const POLL_MS = 1000;   // progress is polled; the service also offers server-sent events, which this page does not need at one-second granularity

export const PROFILES = Object.freeze([
  {id: "viewport", label: "Current live viewport", detail: "up to 500 nodes · 1,000 edges", available: true},
  {id: "investigation", label: "Investigation subgraph", detail: "up to 1,000 nodes · 1,500 edges, chosen in the Graph Explorer", available: true},
  {id: "full", label: "Full authorized graph", detail: "the whole graph, as a background job", available: false,
    reason: "not available in this build (the live graph API serves a bounded view; a whole-graph capture needs its own endpoint and authorization decision)"},
]);

export function formatAge(seconds) {
  const s = Math.max(0, Math.round(Number(seconds) || 0));
  if (s < 90) return `${s} s`;
  if (s < 5400) return `${Math.round(s / 60)} min`;
  return `${Math.round(s / 360) / 10} h`;
}
export function formatBytes(n) {
  n = Number(n) || 0;
  return n > 999999 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.ceil(n / 1024))} KB`;
}

/** One line for a cache match, stating exactly why it is or is not current. */
export function describeCache(match) {
  if (!match) return "No cached bundle for this scope.";
  const base = `Cached bundle · ${formatAge(match.ageSeconds)} old · ${formatBytes(match.bytes)} · revision ${String(match.graphRevision).slice(0, 18)}`;
  if (match.usable) return `${base} · same graph revision`;
  if (match.sameRevision === null) return `${base} · current graph revision not supplied, so currency cannot be confirmed`;
  return `${base} · STALE: ${match.staleReasons.join("; ")}`;
}

/** One line for a job view: the stage, the stage count and the elapsed time. No percentage is shown. */
export function describeJob(view) {
  if (!view) return "";
  const names = {capture: "capturing the graph", build: "building the bundle", verify: "verifying it", store: "storing it"};
  if (view.state === "queued") return "Queued behind another build…";
  if (view.state === "running") return `Stage ${Math.min(view.stagesDone + 1, view.stageCount)} of ${view.stageCount}: ${names[view.stage] ?? view.stage} · ${Math.round(view.elapsedSeconds)} s`;
  if (view.state === "complete") return `Built in ${Math.round(view.elapsedSeconds)} s`;
  if (view.state === "failed") return `Failed: ${view.error ?? "unknown error"}`;
  return "Cancelled";
}

async function sha256Hex(buffer, cryptoImpl) {
  if (!cryptoImpl?.subtle) throw new Error("Web Crypto SHA-256 is unavailable, so the download cannot be verified");
  const digest = await cryptoImpl.subtle.digest("SHA-256", buffer);
  return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

export class BundleExportController {
  constructor({apiBase = "", fetchImpl = globalThis.fetch, cryptoImpl = globalThis.crypto,
    saveBlob = null, pollMilliseconds = POLL_MS, setTimeoutImpl = globalThis.setTimeout, clearTimeoutImpl = globalThis.clearTimeout} = {}) {
    this.apiBase = apiBase; this.fetchImpl = fetchImpl; this.cryptoImpl = cryptoImpl;
    this.saveBlob = saveBlob; this.pollMs = pollMilliseconds; this.setT = (fn, ms) => setTimeoutImpl(fn, ms); this.clearT = (id) => clearTimeoutImpl(id);   // never call the browser's timers with the controller as `this` (Illegal invocation)
    this.listeners = new Set(); this.timer = null; this.destroyed = false; this.seq = 0;
    this.state = {phase: "idle", cache: null, job: null, message: "", result: null, params: null};
  }
  subscribe(listener) { this.listeners.add(listener); listener(this.state); return () => this.listeners.delete(listener); }
  #set(patch) { if (this.destroyed) return; this.state = {...this.state, ...patch}; for (const l of this.listeners) l(this.state); }
  /** The request fields a profile sends; the cache lookup and the job request use the same ones so both normalize to one identity. */
  static criteriaOf(params) {
    const instance = params.instance ? {instance: String(params.instance)} : {};     // which SCYTHE instance's graph; omitted, the server pins its primary
    if (params.profile !== "investigation") return {profile: "viewport", ...instance, includeInfrastructure: params.includeInfrastructure === true};
    const c = params.criteria ?? {};
    return {profile: "investigation", ...instance, query: c.query ?? "", protocol: c.protocol ?? "", focusId: c.focusId ?? "", depth: c.depth ?? 1,
      start: c.start ?? null, end: c.end ?? null, includeInfrastructure: false};
  }
  #query(params) {
    const c = BundleExportController.criteriaOf(params), q = new URLSearchParams({profile: c.profile});
    if (c.instance) q.set("instance", c.instance);
    if (params.revision) q.set("revision", String(params.revision));
    if (c.profile === "viewport") { if (c.includeInfrastructure) q.set("include_infrastructure", "1"); return q; }
    if (c.query) q.set("query", c.query);
    if (c.protocol) q.set("protocol", c.protocol);
    if (c.focusId) { q.set("focus_id", c.focusId); q.set("depth", String(c.depth)); }
    if (c.start != null) q.set("start", String(c.start));
    if (c.end != null) q.set("end", String(c.end));
    return q;
  }
  async #json(url, init) {
    const response = await this.fetchImpl.call(globalThis, `${this.apiBase}${url}`, {credentials: "same-origin", cache: "no-store", ...init});
    let body = null; try { body = await response.json(); } catch { body = null; }
    return {ok: response.ok, status: response.status, body};
  }
  #unavailable(status, body) {
    const why = status === 404 ? "this server does not have the bundle service yet" : status === 401 ? "authentication is required" :
      (body?.error ?? `the service answered HTTP ${status}`);
    this.#set({phase: "unavailable", message: `Server bundle service unavailable: ${why}.`, cache: null});
  }

  /** Ask which cached bundles match the scope and how current each is. */
  async checkCache(params) {
    const token = ++this.seq;
    this.#set({phase: "checking", params, message: "", result: null, job: null});
    try {
      const {ok, status, body} = await this.#json(`/api/bundles/cache?${this.#query(params)}`);
      if (token !== this.seq) return;                      // a newer request (other criteria, or a build) owns the state now
      if (!ok) return this.#unavailable(status, body);
      const matches = body.matches ?? [];
      this.#set({phase: "ready", cache: {matches, usable: matches.find((m) => m.usable) ?? null, newest: matches[0] ?? null}});
    } catch (error) {
      if (token !== this.seq) return;
      this.#set({phase: "unavailable", message: `Server bundle service unreachable (${error.message}).`, cache: null});
    }
  }

  /** Start (or join) a job; a usable cached bundle is answered immediately unless fresh=true. */
  async start(params, {fresh = false} = {}) {
    ++this.seq;
    this.#set({phase: "building", params, message: "", result: null, job: null});
    try {
      const {ok, status, body} = await this.#json("/api/bundles/jobs", {method: "POST", headers: {"Content-Type": "application/json"},
        body: JSON.stringify({...BundleExportController.criteriaOf(params), revision: params.revision || undefined, reuse: !fresh})});
      if (!ok) { if (status === 400) return this.#set({phase: "error", message: body?.error ?? "the request was refused"}); return this.#unavailable(status, body); }
      if (body.outcome === "cached") return this.download(body.artifact.artifactId, body.artifact.sha256);
      this.#set({job: body.job});
      this.#track(body.job.jobId);
    } catch (error) {
      this.#set({phase: "unavailable", message: `Server bundle service unreachable (${error.message}).`});
    }
  }

  #track(jobId) {
    this.#stopTracking();
    const finish = (view) => {
      this.#stopTracking();
      if (view.state === "complete") return this.download(view.artifactId, null);
      this.#set({phase: view.state === "cancelled" ? "idle" : "error", job: view, message: describeJob(view)});
    };
    const apply = (view) => { this.#set({job: view}); if (["complete", "failed", "cancelled"].includes(view.state)) finish(view); };
    const poll = async () => {
      if (this.destroyed || !this.timer) return;
      try { const {ok, body} = await this.#json(`/api/bundles/jobs/${jobId}`); if (ok) apply(body); } catch { /* try again on the next tick */ }
      if (this.timer) this.timer = this.setT(poll, this.pollMs);
    };
    this.timer = this.setT(poll, 0);
  }
  #stopTracking() { if (this.timer) this.clearT(this.timer); this.timer = null; }

  async cancel() {
    const id = this.state.job?.jobId; if (!id) return;
    try { await this.#json(`/api/bundles/jobs/${id}/cancel`, {method: "POST"}); } catch { /* the next poll reports the state */ }
  }

  /** Fetch a stored bundle, check its bytes against the digest the service sent (and the cache's, when known), then save it. */
  async download(artifactId, expectedSha256 = null) {
    this.#stopTracking(); this.#set({phase: "downloading", message: "Downloading and verifying…"});
    try {
      const response = await this.fetchImpl.call(globalThis, `${this.apiBase}/api/bundles/artifacts/${artifactId}`, {credentials: "same-origin", cache: "no-store"});
      if (!response.ok) { let m = `HTTP ${response.status}`; try { m = (await response.json()).error ?? m; } catch { /* keep status */ } throw new Error(m); }
      const header = response.headers.get("X-Bundle-SHA256");
      const buffer = await response.arrayBuffer();
      const actual = await sha256Hex(buffer, this.cryptoImpl);
      if (!header || actual !== header || (expectedSha256 && actual !== expectedSha256)) {
        this.#set({phase: "error", message: "The downloaded bundle did not match its SHA-256 and was discarded, not saved."}); return;
      }
      const filename = /filename="?([^";]+)"?/.exec(response.headers.get("Content-Disposition") ?? "")?.[1] ?? `hypergraph-bundle-v2-${artifactId}.html`;
      const blob = new Blob([buffer], {type: "text/html;charset=utf-8"});
      (this.saveBlob ?? defaultSave)(blob, filename);
      this.#set({phase: "done", message: `Saved ${filename} · ${formatBytes(buffer.byteLength)} · SHA-256 ${actual.slice(0, 12)}… verified`,
        result: {artifactId, filename, bytes: buffer.byteLength, sha256: actual, graphRevision: response.headers.get("X-Bundle-Graph-Revision")}});
    } catch (error) {
      this.#set({phase: "error", message: `Download failed: ${error.message}`});
    }
  }

  reset() { this.#stopTracking(); this.#set({phase: "idle", job: null, message: "", result: null}); }
  destroy() { this.#stopTracking(); this.destroyed = true; this.listeners.clear(); }
}

function defaultSave(blob, filename) {
  const url = URL.createObjectURL(blob), a = document.createElement("a");
  a.href = url; a.download = filename; a.click(); setTimeout(() => URL.revokeObjectURL(url), 5000);
}
