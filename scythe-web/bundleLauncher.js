/*
 * A small BUNDLE launcher for the SCYTHE workspaces other than the Regional page (Command Ops, the Cesium globe, the Mission Hub): one button and one
 * panel that drive the same server-side export job service (BundleExportController). It exports the bounded live viewport of ONE named instance; the
 * Regional page keeps its own richer panel (investigation profile, Infrastructure Lens). Every honesty rule of the controller applies: progress is a
 * stage count, a cached bundle is offered only when the server says it is the same graph revision and recent, and a download whose bytes do not match
 * the SHA-256 the server sent is discarded.
 */
import {BundleExportController, describeCache, describeJob} from "./bundleExportController.js";

const INSTANCE_PATH = /^\/scythe\/i\/(scythe-[0-9a-f]{8})(?=\/|$)/;

/** Where the bundle service is and which instance a page is about. On /scythe/i/<id>/ the path-scoped routes are used, so the page can only ever bundle its own instance. */
export function scopeFromLocation(pathname, origin, override = "") {
  const m = INSTANCE_PATH.exec(String(pathname ?? ""));
  if (m) return {apiBase: `${origin}${m[0]}`, instance: m[1]};
  return {apiBase: String(override || "").replace(/\/$/, ""), instance: ""};
}

/** What the panel shows for a controller state: plain lines plus the buttons that make sense. Pure, so it is tested without a DOM. */
export function panelModel(state, {instance = "", busy = state.phase === "checking" || state.phase === "building" || state.phase === "downloading"} = {}) {
  const lines = [], warns = [], buttons = [];
  lines.push(instance ? `Instance ${instance}: bounded live view, up to 500 nodes and 1,000 edges.` : "The primary instance: bounded live view, up to 500 nodes and 1,000 edges.");
  if (state.phase === "checking") lines.push("Checking for a cached bundle…");
  if (state.phase === "unavailable") warns.push(state.message);
  if (state.cache && !busy && state.phase !== "unavailable") {
    const usable = state.cache.usable;
    lines.push(describeCache(usable ?? state.cache.newest));
    if (usable) buttons.push("download-cached");
    buttons.push(usable ? "generate-fresh" : "generate");
  }
  if (state.phase === "idle" && !state.cache) buttons.push("generate");
  if (state.phase === "building") { lines.push(describeJob(state.job) || "Starting…", "Stage count only; no percentage is estimated."); buttons.push("cancel"); }
  if (state.phase === "downloading" || state.phase === "done") lines.push(state.message);
  if (state.phase === "error") warns.push(state.message);
  lines.push("Location estimates are inferred GeoIP; no operator or receiver location is included.");
  return {lines, warns, buttons};
}

const LABELS = {"download-cached": "DOWNLOAD CACHED", generate: "GENERATE BUNDLE", "generate-fresh": "GENERATE FRESH", cancel: "CANCEL"};

/**
 * Mount a launcher. `getContext()` -> {instance, apiBase} may be called again on every open (the Mission Hub retargets one panel to a different card).
 * `fetchRevision(scope)` is optional: the live graph revision, so the server can say whether a cached bundle is current; without it currency cannot be
 * confirmed and a fresh bundle is generated.
 */
export function mountBundlePanel({document: doc = globalThis.document, panel, scope, fetchImpl = globalThis.fetch?.bind(globalThis), controllerOptions = {}, fetchRevision = null} = {}) {
  if (!panel) throw new TypeError("a panel element is required");
  let current = scope, controller = null, unsubscribe = null, params = null;
  const el = (tag, text, style) => { const n = doc.createElement(tag); if (text !== undefined) n.textContent = text; if (style) n.style.cssText = style; return n; };

  function draw(state) {
    if (panel.hidden) return;
    const model = panelModel(state, {instance: current.instance});
    panel.textContent = "";
    panel.append(el("div", "HYPERGRAPH BUNDLE V2", "font-weight:700;letter-spacing:1px;margin-bottom:4px"));
    for (const line of model.lines) panel.append(el("div", line, "opacity:.8;margin:2px 0"));
    for (const warn of model.warns) panel.append(el("div", warn, "color:#f7d154;margin:3px 0"));
    const row = el("div", undefined, "margin-top:6px;display:flex;gap:6px");
    for (const id of model.buttons) { const b = el("button", LABELS[id]); b.dataset.bundleAction = id; b.type = "button"; row.append(b); }
    const close = el("button", "CLOSE"); close.dataset.bundleAction = "close"; close.type = "button"; row.append(close);
    panel.append(row);
  }

  async function open(next) {
    if (next) current = next;
    const sameRun = controller && ["building", "downloading"].includes(controller.state.phase) && params?.instance === (current.instance || undefined);
    panel.hidden = false;
    if (sameRun) return draw(controller.state);                       // a running job survives closing and reopening
    if (controller && ["building", "downloading"].includes(controller.state.phase)) return draw(controller.state);   // another card's job is still running: show it rather than start a second
    unsubscribe?.(); controller?.destroy?.();
    controller = new BundleExportController({apiBase: current.apiBase, fetchImpl, ...controllerOptions});
    unsubscribe = controller.subscribe(draw);
    const revision = fetchRevision ? await fetchRevision(current).catch(() => null) : null;
    params = {instance: current.instance || undefined, revision: revision || undefined};
    await controller.checkCache(params);
  }

  panel.addEventListener("click", (event) => {
    const action = event.target?.dataset?.bundleAction;
    if (!action || !controller) return;
    if (action === "close") panel.hidden = true;
    else if (action === "download-cached") { const m = controller.state.cache?.usable; if (m) controller.download(m.artifactId, m.sha256); }
    else if (action === "generate" || action === "generate-fresh") controller.start(params, {fresh: action === "generate-fresh"});
    else if (action === "cancel") controller.cancel();
  });
  return {open, close: () => { panel.hidden = true; }, get controller() { return controller; }};
}

const PANEL_STYLE = "position:fixed;right:12px;top:48px;z-index:100000;width:340px;max-width:92vw;padding:10px 12px;background:#0a1624;color:#cfe8f5;border:1px solid #1d6f93;border-radius:4px;font:11px/1.4 monospace;box-shadow:0 4px 18px rgba(0,0,0,.6)";

/** Install a floating panel and return `{open(scope)}`; a page supplies its own button that calls it. */
export function installBundlePanel({document: doc = globalThis.document, location: loc = globalThis.location, fetchImpl, override = globalThis.SCYTHE_API_BASE ?? ""} = {}) {
  const panel = doc.createElement("div"); panel.id = "scythe-bundle-panel"; panel.hidden = true; panel.style.cssText = PANEL_STYLE; doc.body.append(panel);
  const fetchRevision = async (scope) => {
    const response = await (fetchImpl ?? globalThis.fetch).call(globalThis, `${scope.apiBase}/api/graphops/selection/graph?node_limit=1&edge_limit=1`, {credentials: "same-origin", cache: "no-store"});
    return response.ok ? ((await response.json()).graphRevision ?? null) : null;
  };
  const mounted = mountBundlePanel({document: doc, panel, scope: scopeFromLocation(loc.pathname, loc.origin, override), fetchImpl, fetchRevision});
  return {open: (scope) => mounted.open(scope ?? scopeFromLocation(loc.pathname, loc.origin, override)), close: mounted.close, panel};
}
