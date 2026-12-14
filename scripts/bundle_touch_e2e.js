#!/usr/bin/env node
'use strict';
/*
 * Touch-gesture check for the session bundle (mobile slice 2). Builds a small synthetic bundle (60 GeoIP-enriched hosts), opens it in headless
 * Chromium with touch emulation at 390x844 and drives real touch events through the DevTools protocol: one-finger rotate and two-finger pinch on
 * the 3D view, Fit graph, the inspector's Prev/Next, swipe-down on its grip, double-tap on empty space, and drag / pinch / tap on the geography map.
 *
 *   node scripts/bundle_touch_e2e.js THREE.min.js ORBIT_CONTROLS.js CHROMIUM_EXECUTABLE
 *
 * Not part of CI (it needs a Chromium and playwright-core). It uses software WebGL, so it proves the gestures reach the code and change the view,
 * not that they feel right on a real phone.
 */
const fs = require('fs'), os = require('os'), path = require('path');
const { execFileSync } = require('child_process');
const [THREE, ORBIT, CHROMIUM] = process.argv.slice(2);
if (!THREE || !ORBIT || !CHROMIUM) { console.error('usage: bundle_touch_e2e.js THREE.min.js ORBIT_CONTROLS.js CHROMIUM_EXECUTABLE'); process.exit(2); }
const { chromium } = (() => { for (const m of [process.env.PLAYWRIGHT_CORE, 'playwright-core', path.join(__dirname, '..', 'scythe-web', 'node_modules', 'playwright-core')]) { if (!m) continue; try { return require(m); } catch (e) { /* try the next */ } } throw new Error('playwright-core not found; set PLAYWRIGHT_CORE to its path'); })();

function syntheticSnapshot() {
  let seed = 5; const rnd = () => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed / 4294967296; };
  const nodes = Array.from({ length: 60 }, (_, i) => ({ id: `host:10.1.0.${i}`, kind: 'network_host', labels: { ip: `10.1.0.${i}` }, metadata: {},
    enrichment: { geo: { latitude: 25 + rnd() * 25, longitude: -120 + rnd() * 50, uncertaintyRadiusKm: 50, city: 'X', country: 'US' } } }));
  const edges = Array.from({ length: 90 }, (_, i) => ({ id: `flow:${i}`, kind: 'network_flow', nodes: [nodes[Math.floor(rnd() * 60)].id, nodes[Math.floor(rnd() * 60)].id] }));
  return { nodes, edges };
}
const SP = fs.mkdtempSync(path.join(os.tmpdir(), 'bundle-touch-'));
const E = CHROMIUM;
const ok = (n, c, d) => { console.log((c ? 'PASS ' : 'FAIL ') + n + (d ? '  ' + d : '')); if (!c) process.exitCode = 1; };
(async () => {
  const b = await chromium.launch({ executablePath: E, args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  const ctx = await b.newContext({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true });
  const page = await ctx.newPage(); const errs = []; page.on('pageerror', e => errs.push(String(e).slice(0, 120)));
  const cdp = await ctx.newCDPSession(page);
  const touch = async (type, pts) => cdp.send('Input.dispatchTouchEvent', { type, touchPoints: pts.map((p, i) => ({ x: p[0], y: p[1], id: i })) });
  const drag = async (from, to, steps = 8, dwell = 16) => { await touch('touchStart', [from]); for (let i = 1; i <= steps; i++) { await touch('touchMove', [[from[0] + (to[0] - from[0]) * i / steps, from[1] + (to[1] - from[1]) * i / steps]]); await page.waitForTimeout(dwell); } await touch('touchEnd', []); };
  const pinch = async (c, d0, d1, steps = 8) => { const pts = d => [[c[0] - d / 2, c[1]], [c[0] + d / 2, c[1]]]; await touch('touchStart', pts(d0)); for (let i = 1; i <= steps; i++) { await touch('touchMove', pts(d0 + (d1 - d0) * i / steps)); await page.waitForTimeout(16); } await touch('touchEnd', []); };
  fs.writeFileSync(path.join(SP, 'snapshot.json'), JSON.stringify(syntheticSnapshot()));
  execFileSync(process.execPath, [path.join(__dirname, 'build_session_bundle.js'), path.join(SP, 'snapshot.json'), path.join(SP, 'bundle.html'), '--three', THREE, '--orbit', ORBIT, '--session-id', 'touch'], { stdio: 'pipe' });
  await page.goto('file://' + path.join(SP, 'bundle.html')); await page.waitForTimeout(1500);
  const cam = () => page.evaluate(() => window._graphCamera.position.toArray().map(v => +v.toFixed(2)));
  const box = async sel => page.evaluate(s => { const r = document.querySelector(s).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }, sel);

  // 3D: one-finger drag rotates (OrbitControls touch), pinch changes distance, Fit restores
  const gw = await box('#pcap-graph-3d-container canvas'); const gc = [gw[0] + gw[2] / 2, gw[1] + gw[3] / 2];
  const c0 = await cam();
  await drag([gc[0] - 60, gc[1]], [gc[0] + 60, gc[1]]); const c1 = await cam();
  ok('one-finger drag rotates the 3D view', JSON.stringify(c0) !== JSON.stringify(c1));
  const dist = p => Math.hypot(...p);
  await pinch(gc, 60, 160); const c2 = await cam();
  ok('two-finger spread zooms the 3D view in', dist(c2) < dist(c1), dist(c1).toFixed(0) + ' -> ' + dist(c2).toFixed(0));
  const fitBtn = await page.$('#gm-fit'); ok('Fit graph button exists', !!fitBtn);
  await fitBtn.tap(); await page.waitForTimeout(300); const c3 = await cam();
  const init = await page.evaluate(() => window._graphInitialCamPos);
  ok('Fit graph restores the opening camera distance', Math.abs(dist(c3) - dist([init.x, init.y, init.z])) < 25, dist(c3).toFixed(0) + ' vs ' + dist([init.x, init.y, init.z]).toFixed(0));

  // inspector sheet: Prev/Next and swipe down
  await page.evaluate(() => window._bundleSelectNode('host:10.1.0.5'));
  await page.waitForTimeout(200);
  const sel = () => page.evaluate(() => window._graphSelectedId);
  ok('sheet opens for the selected node', (await sel()) === 'host:10.1.0.5' && await page.evaluate(() => getComputedStyle(document.getElementById('sel-panel')).display !== 'none'));
  const nb = await box('#sel-next'); ok('Next/Prev are at least 40 px tall', nb[3] >= 40, nb[3] + ' px');
  await page.tap('#sel-next'); await page.waitForTimeout(150); const afterNext = await sel();
  await page.tap('#sel-prev'); await page.waitForTimeout(150); const afterPrev = await sel();
  const idx = id => page.evaluate(i => window._bundleNodeIdxMap[i], id);
  ok('Next then Prev walks the node list', (await idx(afterNext)) === (await idx('host:10.1.0.5')) + 1 && afterPrev === 'host:10.1.0.5', afterNext + ' / ' + afterPrev);
  const gr = await box('#sel-grip');
  await drag([gr[0] + gr[2] / 2, gr[1] + 3], [gr[0] + gr[2] / 2, gr[1] + 140], 6, 20);
  await page.waitForTimeout(200);
  ok('swiping the grip down closes the sheet', await page.evaluate(() => getComputedStyle(document.getElementById('sel-panel')).display === 'none' && window._graphSelectedId == null));
  await page.evaluate(() => window._bundleSelectNode('host:10.1.0.5')); await page.waitForTimeout(100);
  const gr2 = await box('#sel-grip');
  await drag([gr2[0] + gr2[2] / 2, gr2[1] + 3], [gr2[0] + gr2[2] / 2, gr2[1] + 15], 3, 200);   // a short slow drag must not close it
  ok('a short, slow drag leaves the sheet open', await page.evaluate(() => getComputedStyle(document.getElementById('sel-panel')).display !== 'none'));
  await page.tap('#sel-close'); await page.waitForTimeout(100);

  // double-tap on empty space fits the graph
  await drag([gc[0] - 60, gc[1] + 150], [gc[0] + 30, gc[1] + 150]); const c4 = await cam();
  const corner = [gw[0] + 8, gw[1] + gw[3] - 8];
  await touch('touchStart', [corner]); await touch('touchEnd', []); await page.waitForTimeout(80); await touch('touchStart', [corner]); await touch('touchEnd', []); await page.waitForTimeout(300);
  const c5 = await cam();
  ok('double-tap on empty space fits the graph', Math.abs(dist(c5) - dist([init.x, init.y, init.z])) < 25 && JSON.stringify(c5) !== JSON.stringify(c4));

  // geography: drag pans, pinch zooms, taps still select
  await page.tap('#gm-map'); await page.waitForTimeout(300);
  const pos = () => page.evaluate(() => Array.from(document.querySelectorAll('#geo-svg circle')).slice(0, 40).map(c => [+c.getAttribute('cx'), +c.getAttribute('cy')]));
  const m0 = await pos(); ok('map draws markers', m0.length > 5, m0.length + ' circles');
  const sb = await box('#geo-svg');
  const mean = (a, k) => a.reduce((s, p) => s + p[k], 0) / a.length;
  const spread = a => Math.max(...a.map(p => p[0])) - Math.min(...a.map(p => p[0]));
  const centre = [sb[0] + mean(m0, 0), sb[1] + mean(m0, 1)];
  await pinch(centre, 60, 130); await page.waitForTimeout(100);
  const m2 = await pos(); ok('pinch spread zooms the map in', m2.length > 0 && spread(m2) > spread(m0) * 1.5, spread(m0).toFixed(0) + ' -> ' + spread(m2).toFixed(0));
  const sc = [sb[0] + sb[2] / 2, sb[1] + sb[3] * 0.7];
  await drag([sc[0] - 40, sc[1]], [sc[0] + 40, sc[1] + 20]);
  const m1 = await pos();
  ok('one-finger drag pans the zoomed map', m1.length > 0 && Math.abs(mean(m1, 0) - mean(m2, 0)) > 20, 'dx ' + (mean(m1, 0) - mean(m2, 0)).toFixed(0));
  const cen2 = [sb[0] + mean(m1, 0), sb[1] + mean(m1, 1)];
  await pinch(cen2, 130, 60); await page.waitForTimeout(100);
  const m3 = await pos(); ok('pinch together zooms the map back out', m3.length > 0 && spread(m3) < spread(m1) * 0.8, spread(m1).toFixed(0) + ' -> ' + spread(m3).toFixed(0));
  await page.evaluate(() => document.getElementById('gm-3d').click());
  // a tap on a marker selects it (and a drag that began on one does not)
  await page.tap('#gm-map'); await page.waitForTimeout(200);
  const mk = await page.evaluate(() => { const c = document.querySelector('#geo-svg circle[fill="#f7d154"]'); const r = c.getBoundingClientRect(); return [r.left + r.width / 2, r.top + r.height / 2]; });
  await touch('touchStart', [mk]); await touch('touchEnd', []); await page.waitForTimeout(250);
  ok('tapping a marker selects its node', (await sel()) !== null && await page.evaluate(() => /^host:/.test(window._graphSelectedId || '')), String(await sel()));
  ok('no page errors', errs.length === 0, errs[0] || '');
  await b.close();
})();
