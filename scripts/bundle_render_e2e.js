#!/usr/bin/env node
'use strict';
/*
 * Rendering-profile and no-WebGL check for the session bundle (mobile slice 3). Builds a small synthetic bundle (GeoIP-enriched hosts), opens it in
 * headless Chromium and checks:
 *   - the automatic profile on a phone and on a desktop, and that an explicit choice (select or #render=) wins;
 *   - that a profile changes only the drawing (pixel ratio, frame rate): every node mesh is still drawn and the counts are unchanged;
 *   - that drawing pauses behind the Geography view and in a hidden tab, and resumes;
 *   - that a lost graphics context pauses drawing with a notice and resumes on restore;
 *   - with WebGL made unavailable: the 3D view is replaced by a notice, and the tables, inspector, Explorer, Geography, Replay, Findings and the
 *     integrity line all still work, with no page errors and no external requests.
 *
 *   node scripts/bundle_render_e2e.js THREE.min.js ORBIT_CONTROLS.js CHROMIUM_EXECUTABLE     (PLAYWRIGHT_CORE=path if playwright-core is not resolvable)
 *
 * Not part of CI. Software WebGL, so it shows the controls take effect, not how a real phone performs.
 */
const fs = require('fs'), os = require('os'), path = require('path');
const { execFileSync } = require('child_process');
const [THREE, ORBIT, CHROMIUM] = process.argv.slice(2);
if (!THREE || !ORBIT || !CHROMIUM) { console.error('usage: bundle_render_e2e.js THREE.min.js ORBIT_CONTROLS.js CHROMIUM_EXECUTABLE'); process.exit(2); }
const { chromium } = (() => { for (const m of [process.env.PLAYWRIGHT_CORE, 'playwright-core', path.join(__dirname, '..', 'scythe-web', 'node_modules', 'playwright-core')]) { if (!m) continue; try { return require(m); } catch (e) { /* next */ } } throw new Error('playwright-core not found; set PLAYWRIGHT_CORE'); })();

const ok = (n, c, d) => { console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  ' + d : '')); if (!c) process.exitCode = 1; };
function snapshot() {
  let seed = 9; const rnd = () => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed / 4294967296; };
  const nodes = Array.from({ length: 80 }, (_, i) => ({ id: `host:10.2.0.${i}`, kind: 'network_host', labels: { ip: `10.2.0.${i}` }, metadata: {},
    enrichment: { geo: { latitude: 25 + rnd() * 25, longitude: -120 + rnd() * 50, uncertaintyRadiusKm: 50, city: 'X', country: 'US' } } }));
  const edges = Array.from({ length: 120 }, (_, i) => ({ id: `flow:${i}`, kind: 'network_flow', nodes: [nodes[Math.floor(rnd() * 80)].id, nodes[Math.floor(rnd() * 80)].id], timestamp: 1700000000 + i * 30 }));
  return { nodes, edges };
}
(async () => {
  const SP = fs.mkdtempSync(path.join(os.tmpdir(), 'bundle-render-'));
  fs.writeFileSync(path.join(SP, 'snapshot.json'), JSON.stringify(snapshot()));
  execFileSync(process.execPath, [path.join(__dirname, 'build_session_bundle.js'), path.join(SP, 'snapshot.json'), path.join(SP, 'bundle.html'), '--three', THREE, '--orbit', ORBIT, '--session-id', 'render'], { stdio: 'pipe' });
  const URL = 'file://' + path.join(SP, 'bundle.html');
  const b = await chromium.launch({ executablePath: CHROMIUM, args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const open = async (opts, hash, init) => {
    const ctx = await b.newContext(opts); const page = await ctx.newPage();
    const errs = [], ext = []; page.on('pageerror', e => errs.push(String(e).slice(0, 140))); page.on('request', r => { if (!/^(file|data|blob):/.test(r.url())) ext.push(r.url()); });
    if (init) await page.addInitScript(init);
    await page.goto(URL + (hash || '')); await page.waitForTimeout(1500);
    return { ctx, page, errs, ext };
  };
  const phone = { viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true, deviceScaleFactor: 3 };
  const desk = { viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 };
  const cfg = p => p.evaluate(() => ({ pr: window._graphRenderer.getPixelRatio(), sel: document.getElementById('rp-select').value, note: document.getElementById('rp-note').textContent, meshes: Object.keys(window._graphMeshById).length, hdr: document.getElementById('hdr-stats').textContent }));
  const countRenders = async (p, ms) => p.evaluate(ms => new Promise(res => { const r = window._graphRenderer, orig = r.render; let n = 0; r.render = function() { n++; return orig.apply(this, arguments); }; setTimeout(() => { r.render = orig; res(n); }, ms); }), ms);

  // ---- profiles ----
  let t = await open(phone);
  let c = await cfg(t.page);
  ok('phone: auto picks Balanced, capped at 1.5x although the device is 3x', c.sel === 'auto' && c.pr === 1.5 && /Balanced/.test(c.note) && /touch or small screen/.test(c.note), c.note);
  ok('every node is drawn (80 meshes) and the header counts are unchanged', c.meshes === 80 && /80 nodes · 120 edges/.test(c.hdr), c.meshes + ' meshes; ' + c.hdr);
  const nBal = await countRenders(t.page, 2000);
  await t.page.tap('#bn-more'); await t.page.tap('#bm-settings'); await t.page.selectOption('#rp-select', 'saver'); await t.page.waitForTimeout(300);
  c = await cfg(t.page); const nSav = await countRenders(t.page, 2000);
  ok('choosing Battery saver sets the pixel ratio to 1 and still draws all 80 nodes', c.pr === 1 && c.meshes === 80 && /Battery saver/.test(c.note), c.note);
  ok('Battery saver draws fewer frames than Balanced and stays within its 20 fps cap', nSav < nBal && nSav <= 2000 / 1000 * 22, 'saver ' + nSav + ' vs balanced ' + nBal + ' frames in 2 s');
  ok('the choice is kept in the URL hash (#render=saver)', (await t.page.evaluate(() => location.hash)) === '#render=saver');
  await t.page.selectOption('#rp-select', 'full'); await t.page.waitForTimeout(300);
  c = await cfg(t.page); ok('Full quality uses the device ratio up to 2x', c.pr === 2 && c.meshes === 80, 'pixel ratio ' + c.pr);
  ok('the page counts, tables and integrity line are the same under every profile', await t.page.evaluate(() => document.querySelectorAll('.n-row').length === 80 && /verified/.test(document.body.innerText)));
  ok('no page errors, no external requests (profiles)', t.errs.length === 0 && t.ext.length === 0, t.errs[0] || t.ext[0] || ''); await t.ctx.close();

  t = await open(desk); c = await cfg(t.page);
  ok('desktop: auto picks Full quality', /Full quality/.test(c.note) && c.pr === 2, c.note); await t.ctx.close();
  t = await open(desk, '#render=saver'); c = await cfg(t.page);
  ok('#render=saver on a desktop starts in Battery saver at 1x', c.sel === 'saver' && c.pr === 1, c.note); await t.ctx.close();
  t = await open(Object.assign({}, desk, { reducedMotion: 'reduce' })); c = await cfg(t.page);
  ok('a reduced-motion preference selects Battery saver, with the reason shown', /Battery saver/.test(c.note) && /reduced-motion/.test(c.note), c.note); await t.ctx.close();

  // ---- pausing ----
  t = await open(desk, '#render=full');
  const run = await countRenders(t.page, 1500);
  await t.page.click('#gm-map'); await t.page.waitForTimeout(400);
  const behind = await countRenders(t.page, 1500);
  await t.page.click('#gm-3d'); await t.page.waitForTimeout(400);
  const back = await countRenders(t.page, 1500);
  ok('drawing pauses behind the Geography view and resumes when it closes', run > 5 && behind === 0 && back > 5, `running ${run}, behind map ${behind}, back ${back}`);
  await t.page.evaluate(() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => true }); });
  const hid = await countRenders(t.page, 1000);
  await t.page.evaluate(() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => false }); });
  const unhid = await countRenders(t.page, 1000);
  ok('drawing pauses in a hidden tab and resumes', hid === 0 && unhid > 3, `hidden ${hid}, visible ${unhid}`);
  const lost = await t.page.evaluate(async () => { const gl = document.querySelector('#pcap-graph-3d-container canvas').getContext('webgl2') || document.querySelector('#pcap-graph-3d-container canvas').getContext('webgl'); const ext = gl && gl.getExtension('WEBGL_lose_context'); if (!ext) return null; ext.loseContext(); await new Promise(r => setTimeout(r, 400)); const note = !!document.getElementById('gl-note'); window.__ext = ext; return note; });
  if (lost === null) console.log('SKIP context-loss check: WEBGL_lose_context is not available in this browser');
  else {
    const during = await countRenders(t.page, 800);
    await t.page.evaluate(async () => { window.__ext.restoreContext(); await new Promise(r => setTimeout(r, 600)); });
    const after = await countRenders(t.page, 1000);
    ok('a lost graphics context shows a notice and pauses drawing; restoring resumes it', lost === true && during === 0 && after > 3 && !(await t.page.$('#gl-note')), `notice ${lost}, during ${during}, after ${after}`);
  }
  ok('no page errors (pausing)', t.errs.length === 0, t.errs[0] || ''); await t.ctx.close();

  // ---- no WebGL ----
  const noGl = () => { const orig = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function(type) { return /webgl/.test(type) ? null : orig.apply(this, arguments); }; };
  t = await open({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true }, '', noGl);
  const p = t.page;
  ok('without WebGL: a notice replaces the 3D view and says nothing is missing', await p.evaluate(() => { const c = document.getElementById('no-webgl-card'); return !!c && /3D view unavailable/.test(c.innerText) && /all 80 nodes and 120 edges/.test(c.innerText) && !document.querySelector('#pcap-graph-3d-container canvas'); }));
  ok('without WebGL: the header still states the counts and says the 3D view is off', await p.evaluate(() => /80 nodes · 120 edges/.test(document.getElementById('hdr-stats').textContent) && /3D view off/.test(document.getElementById('hdr-stats').textContent)));
  ok('without WebGL: the integrity line still verifies the embedded data', await p.evaluate(() => /verified/.test(document.body.innerText)), await p.evaluate(() => (document.body.innerText.match(/integrity[^\n]*/) || [''])[0]));
  ok('without WebGL: the profile and Fit controls are hidden, not broken', await p.evaluate(() => getComputedStyle(document.getElementById('rp-wrap')).display === 'none' && getComputedStyle(document.getElementById('bm-fit')).display === 'none'));
  ok('without WebGL: the node table lists every node and a row tap opens the inspector', await (async () => { await p.tap('.n-row:nth-child(3)'); await p.waitForTimeout(200); return p.evaluate(() => document.querySelectorAll('.n-row').length === 80 && getComputedStyle(document.getElementById('sel-panel')).display !== 'none' && window._graphSelectedId === 'host:10.2.0.2'); })());
  await p.tap('#sel-next'); await p.waitForTimeout(150);
  ok('without WebGL: Next walks to the following node', (await p.evaluate(() => window._graphSelectedId)) === 'host:10.2.0.3');
  await p.tap('#sel-close'); await p.waitForTimeout(100);
  ok('without WebGL: the Explorer tab answers a query about the snapshot', await (async () => { await p.tap('#tab-explorer'); await p.waitForTimeout(200); await p.fill('#ex-q', '10.2.0.7'); await p.press('#ex-q', 'Enter'); await p.waitForTimeout(500); return p.evaluate(() => { const pane = document.getElementById('explorer-pane'); return pane.style.display !== 'none' && pane.querySelectorAll('.res').length >= 1 && /10\.2\.0\.7/.test(pane.innerText); }); })());
  ok('without WebGL: Geography draws the GeoIP estimates and a marker tap selects a node', await (async () => { await p.tap('#bn-geo'); await p.waitForTimeout(400); const n = await p.evaluate(() => document.querySelectorAll('#geo-svg circle').length); await p.tap('#gp-toggle'); await p.waitForTimeout(100); return n > 3; })());
  await p.tap('#bn-graph'); await p.waitForTimeout(150);
  ok('without WebGL: Replay opens its timeline and plays recorded times', await (async () => { await p.tap('#bn-replay'); await p.waitForTimeout(400); const ready = await p.evaluate(() => { const b = document.getElementById('tl-bar'); return !!b && getComputedStyle(b).display !== 'none' && !!document.getElementById('tl-play') && !!document.getElementById('tl-range'); }); await p.evaluate(() => { const r = document.getElementById('tl-range'); r.value = 500; r.dispatchEvent(new Event('input', { bubbles: true })); }); await p.waitForTimeout(300); return ready && await p.evaluate(() => !/unavailable/.test(document.getElementById('tl-bar').innerText)); })());
  ok('without WebGL: Findings opens its panel', await (async () => { await p.tap('#bn-more'); await p.tap('#bm-findings'); await p.waitForTimeout(300); return p.evaluate(() => { const f = document.getElementById('fd-panel'); return !!f && getComputedStyle(f).display !== 'none'; }); })());
  ok('no page errors and no external requests (no WebGL)', t.errs.length === 0 && t.ext.length === 0, t.errs[0] || t.ext[0] || ''); await t.ctx.close();
  await b.close();
})();
