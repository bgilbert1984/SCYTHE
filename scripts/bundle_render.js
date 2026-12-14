/*
 * Rendering profiles for the session bundle (Hypergraph Bundle V2, mobile slice 3). Plain ES5; the same source is embedded in the bundle and
 * unit-tested under node.
 *
 * A profile changes HOW the picture is drawn (device pixel ratio, frame rate, anti-aliasing) and nothing else. It never changes which nodes or
 * edges are drawn, what the tables list, what the Explorer finds or what the integrity check hashes: a rendering limit must not become an
 * evidence limit. The automatic choice below reads only the device and the size of the graph, and is deterministic.
 */
(function (root) {
  var PROFILES = {
    saver:    { name: 'saver',    label: 'Battery saver', pixelRatio: 1,   fps: 20, antialias: false },
    balanced: { name: 'balanced', label: 'Balanced',      pixelRatio: 1.5, fps: 30, antialias: true },
    full:     { name: 'full',     label: 'Full quality',  pixelRatio: 2,   fps: 60, antialias: true }
  };
  var ORDER = ['saver', 'balanced', 'full'];
  function known(name) { return typeof name === 'string' && Object.prototype.hasOwnProperty.call(PROFILES, name); }   // not 'constructor', '__proto__' ...

  // env: { coarsePointer, narrow, deviceMemory, hardwareConcurrency, saveData, reducedMotion }, counts: { nodes, edges }
  // Returns { name, reason }. The reason is shown to the user so the choice is never opaque.
  function chooseProfile(env, counts) {
    env = env || {}; counts = counts || {};
    var size = (+counts.nodes || 0) + (+counts.edges || 0);
    if (env.reducedMotion) return { name: 'saver', reason: 'reduced-motion preference' };
    if (env.saveData) return { name: 'saver', reason: 'data-saver mode' };
    if (env.deviceMemory && env.deviceMemory <= 2) return { name: 'saver', reason: 'device reports 2 GB of memory or less' };
    if (env.hardwareConcurrency && env.hardwareConcurrency <= 2) return { name: 'saver', reason: 'device reports 2 processor cores or fewer' };
    if (size > 60000) return { name: 'saver', reason: 'very large graph (' + size + ' nodes and edges)' };
    if (env.coarsePointer && size > 20000) return { name: 'saver', reason: 'large graph on a touch device' };
    if (env.coarsePointer || env.narrow) return { name: 'balanced', reason: 'touch or small screen' };
    if (size > 30000) return { name: 'balanced', reason: 'large graph (' + size + ' nodes and edges)' };
    return { name: 'full', reason: 'desktop-class device and a moderate graph' };
  }

  // requested: 'auto' | 'saver' | 'balanced' | 'full' | anything else (treated as auto)
  function resolve(requested, env, counts) {
    var auto = !known(requested), pick = auto ? chooseProfile(env, counts) : { name: requested, reason: 'chosen by you' };
    var p = PROFILES[pick.name];
    return { name: p.name, label: p.label, auto: auto, reason: pick.reason, pixelRatio: p.pixelRatio, fps: p.fps, antialias: p.antialias };
  }

  // the value of render=... in a URL hash such as "#render=saver", or 'auto'
  function fromHash(hash) {
    var m = /(?:^|[#&])render=([a-z]+)(?:&|$)/.exec(String(hash || ''));
    return m && known(m[1]) ? m[1] : 'auto';
  }

  // the ratio actually used: the device's own, capped by the profile, never below 1 and never a non-number
  function effectivePixelRatio(devicePixelRatio, cap) {
    var d = +devicePixelRatio; if (!(d >= 1)) d = 1;
    return Math.min(d, cap);
  }

  // Is a frame due? lastMs is null before the first frame. A 2 ms tolerance keeps a 60 fps cap from skipping every other 60 Hz frame.
  function frameDue(nowMs, lastMs, fps) {
    if (!(fps > 0)) return true;
    if (lastMs === null || lastMs === undefined || nowMs < lastMs) return true;
    return nowMs - lastMs >= 1000 / fps - 2;
  }

  var api = { PROFILES: PROFILES, ORDER: ORDER, chooseProfile: chooseProfile, resolve: resolve, fromHash: fromHash, effectivePixelRatio: effectivePixelRatio, frameDue: frameDue };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.BundleRender = api;
})(typeof window !== 'undefined' ? window : this);
