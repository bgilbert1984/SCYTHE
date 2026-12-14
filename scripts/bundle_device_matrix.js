#!/usr/bin/env node
'use strict';
/*
 * Cross-device validation matrix for the session bundle (mobile slice 4). Builds one synthetic bundle (GeoIP-enriched hosts, recorded edge times),
 * then opens it on a grid of device profiles, with WebGL available and with WebGL made unavailable, and checks the same things on each:
 *
 *   layout     no horizontal scroll; the header, view bar and tabs inside the viewport; nothing the page itself draws wider than the screen
 *   touch      every visible control on a touch device is at least MIN_TARGET px in both directions (WCAG 2.5.8 asks 24, Apple 44, Material 48)
 *   text       no visible text under MIN_FONT_PX on a touch device
 *   evidence   the header integrity line says verified; the embedded graph hashes to the manifest; counts match; nothing is fetched from the network
 *   views      the 3D canvas exists (or the notice does); the node table lists every node; the inspector opens; the Explorer finds a host; Geography
 *              draws markers; Replay opens; and a subgraph export downloads valid JSON bound to the bundle's own graph hash
 *   rotation   after rotating the device the layout still has no horizontal scroll and the evidence line is unchanged
 *   phone nav  on phone widths the bottom bar reaches Graph, Explore, Geo, Replay and More, and More reaches Infrastructure, Findings, Fit and the legend
 *
 *   node scripts/bundle_device_matrix.js THREE.min.js ORBIT_CONTROLS.js CHROMIUM_EXECUTABLE [--audit]
 *
 * --audit also lists each undersized control and each small text run instead of only counting them.
 * Not part of CI (needs a Chromium and playwright-core; PLAYWRIGHT_CORE=path if it is not resolvable). All devices are emulated in Chromium with software
 * WebGL: this checks layout, targets and behaviour at each size, not how Safari or a real phone GPU behaves.
 */
const fs = require('fs'), os = require('os'), path = require('path'), crypto = require('crypto');
const { execFileSync } = require('child_process');
const args = process.argv.slice(2), AUDIT = args.includes('--audit'), pos = args.filter(a => !a.startsWith('--'));
const [THREE, ORBIT, CHROMIUM] = pos;
if (!THREE || !ORBIT || !CHROMIUM) { console.error('usage: bundle_device_matrix.js THREE.min.js ORBIT_CONTROLS.js CHROMIUM_EXECUTABLE [--audit]'); process.exit(2); }
const { chromium } = (() => { for (const m of [process.env.PLAYWRIGHT_CORE, 'playwright-core', path.join(__dirname, '..', 'scythe-web', 'node_modules', 'playwright-core')]) { if (!m) continue; try { return require(m); } catch (e) { /* next */ } } throw new Error('playwright-core not found; set PLAYWRIGHT_CORE'); })();

const MIN_TARGET = 40, MIN_FONT_PX = 10;
const DEVICES = [
  { name: 'phone 320x568 (small)', w: 320, h: 568, dpr: 2, touch: true },
  { name: 'phone 375x667', w: 375, h: 667, dpr: 2, touch: true },
  { name: 'phone 390x844', w: 390, h: 844, dpr: 3, touch: true },
  { name: 'phone 412x915', w: 412, h: 915, dpr: 2.6, touch: true },
  { name: 'phone landscape 844x390', w: 844, h: 390, dpr: 3, touch: true },
  { name: 'tablet 768x1024', w: 768, h: 1024, dpr: 2, touch: true },
  { name: 'tablet landscape 1024x768', w: 1024, h: 768, dpr: 2, touch: true },
  { name: 'laptop 1280x800', w: 1280, h: 800, dpr: 1, touch: false },
  { name: 'desktop 1920x1080', w: 1920, h: 1080, dpr: 1, touch: false },
];
const PHONE = d => d.touch && (d.w < 768 || d.h <= 500);   // the widths and heights the bottom bar is for

function snapshot() {
  let seed = 11; const rnd = () => { seed = (Math.imul(seed, 1664525) + 1013904223) >>> 0; return seed / 4294967296; };
  const nodes = Array.from({ length: 80 }, (_, i) => ({ id: `host:10.3.0.${i}`, kind: 'network_host', labels: { ip: `10.3.0.${i}` }, metadata: {},
    enrichment: { geo: { latitude: 25 + rnd() * 25, longitude: -120 + rnd() * 50, uncertaintyRadiusKm: 50, city: 'X', country: 'US' } } }));
  const edges = Array.from({ length: 120 }, (_, i) => ({ id: `flow:${i}`, kind: 'network_flow', nodes: [nodes[Math.floor(rnd() * 80)].id, nodes[Math.floor(rnd() * 80)].id], timestamp: 1700000000 + i * 30 }));
  return { nodes, edges };
}

// ---- measured inside the page ----
function pageAudit([minTarget, minFont, touch]) {
  const vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
  const vis = el => { const r = el.getBoundingClientRect(), cs = getComputedStyle(el); return r.width > 0 && r.height > 0 && cs.visibility !== 'hidden' && cs.display !== 'none' && +cs.opacity > 0; };
  const inClippedScroller = el => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) { const o = getComputedStyle(p); if (/(auto|scroll|hidden)/.test(o.overflowY + o.overflowX)) { const pr = p.getBoundingClientRect(); const r = el.getBoundingClientRect(); if (r.bottom < pr.top || r.top > pr.bottom || r.right < pr.left || r.left > pr.right) return true; } } return false; };
  const label = el => (el.id ? '#' + el.id : el.tagName.toLowerCase() + (el.className && typeof el.className === 'string' ? '.' + el.className.trim().split(/\s+/)[0] : '')) + (el.textContent ? ' "' + el.textContent.trim().replace(/\s+/g, ' ').slice(0, 24) + '"' : '');
  const mainEl = document.getElementById('main');
  const out = { vw, vh, scrollW: document.documentElement.scrollWidth, mainOver: mainEl ? mainEl.scrollHeight - mainEl.clientHeight : 0, graphH: Math.round(document.getElementById('graph-wrap').getBoundingClientRect().height), small: [], tiny: [], clipped: [] };
  const sel = 'button, select, input:not([type=hidden]), textarea, a[href], .tab, summary, [role=button]';
  document.querySelectorAll(sel).forEach(el => {
    if (!vis(el) || inClippedScroller(el)) return;
    const r = el.getBoundingClientRect(); if (r.bottom < 0 || r.top > vh || r.right < 0 || r.left > vw) return;
    if (touch && (r.width < minTarget - 0.5 || r.height < minTarget - 0.5) && !(el.type === 'checkbox' && el.closest('label') && el.closest('label').getBoundingClientRect().height >= minTarget))
      out.small.push(label(el) + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
  });
  document.querySelectorAll('#hdr, #hdr *, #bnav, #bnav *, .tab-bar, .tab-bar *, #graph-wrap > div[style*="z-index"], #graph-wrap > div[style*="z-index"] *').forEach(el => {
    if (!vis(el)) return; const r = el.getBoundingClientRect();
    if (r.right > vw + 1 || r.left < -1) out.clipped.push(label(el) + ' [' + Math.round(r.left) + ',' + Math.round(r.right) + '] of ' + vw);
  });
  if (touch) {
    const seen = new Set();
    document.querySelectorAll('body *').forEach(el => {
      if (!vis(el) || inClippedScroller(el) || /^(SCRIPT|STYLE|CANVAS|SVG|PATH|G|CIRCLE|LINE|RECT|OPTION)$/i.test(el.tagName)) return;
      const own = Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
      if (!own) return; const r = el.getBoundingClientRect(); if (r.bottom < 0 || r.top > vh) return;
      const fs = parseFloat(getComputedStyle(el).fontSize); if (fs < minFont) { const k = label(el) + ' ' + fs + 'px'; if (!seen.has(k)) { seen.add(k); out.tiny.push(k); } }
    });
  }
  return out;
}

(async () => {
  const SP = fs.mkdtempSync(path.join(os.tmpdir(), 'bundle-matrix-'));
  fs.writeFileSync(path.join(SP, 'snapshot.json'), JSON.stringify(snapshot()));
  execFileSync(process.execPath, [path.join(__dirname, 'build_session_bundle.js'), path.join(SP, 'snapshot.json'), path.join(SP, 'bundle.html'), '--three', THREE, '--orbit', ORBIT, '--session-id', 'matrix'], { stdio: 'pipe' });
  const html = fs.readFileSync(path.join(SP, 'bundle.html'), 'utf8');
  const gData = html.match(/<script[^>]*id="g-data"[^>]*>([\s\S]*?)<\/script>/)[1];
  const graphSha = crypto.createHash('sha256').update(gData).digest('hex');
  const URL = 'file://' + path.join(SP, 'bundle.html');
  const noGl = () => { const o = HTMLCanvasElement.prototype.getContext; HTMLCanvasElement.prototype.getContext = function(t) { return /webgl/.test(t) ? null : o.apply(this, arguments); }; };
  const b = await chromium.launch({ executablePath: CHROMIUM, args: ['--use-gl=swiftshader', '--enable-unsafe-swiftshader'] });
  let failures = 0, checks = 0;
  const ok = (dev, name, c, d) => { checks++; if (!c) { failures++; process.exitCode = 1; } console.log((c ? 'PASS ' : 'FAIL ') + '[' + dev + '] ' + name + (d ? '  ' + d : '')); };

  for (const d of DEVICES) for (const gl of [true, false]) {
    const tag = d.name + (gl ? '' : ', no WebGL');
    const ctx = await b.newContext({ viewport: { width: d.w, height: d.h }, deviceScaleFactor: d.dpr, hasTouch: d.touch, isMobile: d.touch, acceptDownloads: true });
    const page = await ctx.newPage(); const errs = [], ext = [];
    page.on('pageerror', e => errs.push(String(e).slice(0, 140))); page.on('request', r => { if (!/^(file|data|blob):/.test(r.url())) ext.push(r.url()); });
    if (!gl) await page.addInitScript(noGl);
    await page.goto(URL); await page.waitForTimeout(1500);
    const tap = async sel => d.touch ? page.tap(sel) : page.click(sel);
    // the same size audit with a view open: undersized controls hide in the panels, not on the first screen
    const auditView = async view => { if (!d.touch) return; const v = await page.evaluate(pageAudit, [MIN_TARGET, MIN_FONT_PX, true]);
      ok(tag, `${view}: every visible control is at least ${MIN_TARGET} px and no text is under ${MIN_FONT_PX} px`, v.small.length === 0 && v.tiny.length === 0, (v.small.length + v.tiny.length) + ' found' + (AUDIT ? ': ' + v.small.concat(v.tiny).join('; ') : ' (use --audit)')); };

    // layout, targets, text
    const a = await page.evaluate(pageAudit, [MIN_TARGET, MIN_FONT_PX, d.touch]);
    ok(tag, 'no horizontal scroll', a.scrollW <= a.vw, a.scrollW + ' of ' + a.vw);
    ok(tag, 'the graph and the sidebar fit the screen (nothing pushed out of the main area) and the graph keeps at least 120 px', a.mainOver <= 1 && a.graphH >= 120, 'overflow ' + a.mainOver + ' px, graph ' + a.graphH + ' px high');
    ok(tag, 'header, view bar and tabs inside the viewport', a.clipped.length === 0, a.clipped.slice(0, 3).join('; '));
    if (d.touch) {
      ok(tag, `every visible control is at least ${MIN_TARGET} px`, a.small.length === 0, a.small.length + ' under' + (AUDIT ? ': ' + a.small.join('; ') : ' (use --audit)'));
      ok(tag, `no visible text under ${MIN_FONT_PX} px`, a.tiny.length === 0, a.tiny.length + ' runs' + (AUDIT ? ': ' + a.tiny.join('; ') : ' (use --audit)'));
    }

    // evidence
    const ev = await page.evaluate(() => ({ line: (document.body.innerText.match(/integrity[^\n]*/) || [''])[0], rows: document.querySelectorAll('.n-row').length, hdr: document.getElementById('hdr-stats').textContent }));
    ok(tag, 'integrity line says verified and the header counts match', /verified/.test(ev.line) && /80 nodes · 120 edges/.test(ev.hdr), ev.line.slice(0, 40));
    ok(tag, 'the embedded graph hashes to the value the manifest records', await page.evaluate(async ([g]) => { const m = JSON.parse(document.getElementById('g-manifest').textContent); const t = document.getElementById('g-data').textContent; const h = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(t)))).map(x => x.toString(16).padStart(2, '0')).join(''); return h === m.embedded.graphSha256 && h === g; }, [graphSha]));
    ok(tag, 'the node table lists every node', ev.rows === 80, ev.rows + ' rows');

    // views
    if (gl) ok(tag, 'the 3D canvas exists and draws all 80 nodes', await page.evaluate(() => !!document.querySelector('#pcap-graph-3d-container canvas') && Object.keys(window._graphMeshById).length === 80));
    else ok(tag, 'the 3D view is replaced by a notice that says nothing is missing', await page.evaluate(() => /3D view unavailable/.test((document.getElementById('no-webgl-card') || {}).innerText || '')));
    await page.evaluate(() => window._bundleSelectNode('host:10.3.0.5')); await page.waitForTimeout(200);
    ok(tag, 'the inspector opens for a node', await page.evaluate(() => getComputedStyle(document.getElementById('sel-panel')).display !== 'none' && window._graphSelectedId === 'host:10.3.0.5'));
    await page.evaluate(() => window._bundleClearSelection());

    // phone bottom bar, or the top view bar elsewhere
    if (PHONE(d)) {
      ok(tag, 'the bottom bar is visible with Graph, Explore, Geo, Replay and More', await page.evaluate(() => { const n = document.getElementById('bnav'); return !!n && getComputedStyle(n).display !== 'none' && ['Graph', 'Explore', 'Geo', 'Replay', 'More'].every(t => n.innerText.includes(t)); }));
      await tap('#bn-explore'); await page.waitForTimeout(250);
      await auditView('Explorer');
      ok(tag, 'Explore opens the Explorer', await page.evaluate(() => { const p = document.getElementById('explorer-pane'); return !!p && getComputedStyle(p).display !== 'none'; }));
      await page.fill('#ex-q', '10.3.0.7'); await page.press('#ex-q', 'Enter'); await page.waitForTimeout(400);
      ok(tag, 'the Explorer finds a host from the phone', await page.evaluate(() => /10\.3\.0\.7/.test(document.getElementById('explorer-pane').innerText)));
      const dl = page.waitForEvent('download', { timeout: 4000 }).catch(() => null);
      await tap('#ex-exp'); const dlh = await dl;
      let sub = null; if (dlh) { try { sub = JSON.parse(fs.readFileSync(await dlh.path(), 'utf8')); } catch (e) { sub = null; } }
      ok(tag, 'a subgraph export downloads valid JSON bound to this bundle\'s graph hash', !!sub && sub.schema === 'scythe.bundle-subgraph.v1' && sub.exportedFrom.bundleGraphSha256 === graphSha && sub.nodes.length >= 1 && sub.selection.nodeCount === sub.nodes.length, sub ? sub.selection.nodeCount + ' nodes' : 'no download');
      await tap('#bn-geo'); await page.waitForTimeout(400);
      await auditView('Geography (details folded)'); if (await page.isVisible('#gp-toggle')) { await tap('#gp-toggle'); await page.waitForTimeout(150); await auditView('Geography (details open)'); await tap('#gp-toggle'); }
      ok(tag, 'Geo shows the map with markers', await page.evaluate(() => { const o = document.getElementById('geo-overlay'); return !!o && o.style.display !== 'none' && document.querySelectorAll('#geo-svg circle').length > 3; }));
      await tap('#bn-replay'); await page.waitForTimeout(400);
      await auditView('Replay');
      ok(tag, 'Replay opens the timeline', await page.evaluate(() => { const t = document.getElementById('tl-bar'); return !!t && getComputedStyle(t).display !== 'none' && !!document.getElementById('tl-play'); }));
      await tap('#bn-more'); await page.waitForTimeout(250);
      await auditView('More menu');
      ok(tag, 'More lists Infrastructure and Findings, plus Fit graph, Legend and Display settings when the 3D view runs', await page.evaluate(gl => { const m = document.getElementById('bnav-more'); return !!m && getComputedStyle(m).display !== 'none' && ['Infrastructure', 'Findings'].concat(gl ? ['Fit graph', 'Legend', 'Display settings'] : []).every(t => m.innerText.includes(t)) && (gl || !/Fit graph|Legend|Display settings/.test(m.innerText)); }, gl));
      await tap('#bm-findings'); await page.waitForTimeout(300);
      await auditView('Findings');
      ok(tag, 'More → Findings opens the findings panel and closes the menu', await page.evaluate(() => { const f = document.getElementById('fd-panel'), m = document.getElementById('bnav-more'); return !!f && getComputedStyle(f).display !== 'none' && getComputedStyle(m).display === 'none'; }));
      await tap('#bn-more'); await page.waitForTimeout(200); await tap('#bm-infra'); await page.waitForTimeout(400);
      ok(tag, 'More → Infrastructure opens its view (an explanation when the bundle carries no sidecar)', await page.evaluate(() => { const o = document.getElementById('infra-overlay'); return !!o && o.style.display !== 'none' && o.innerText.length > 20; }));
      await auditView('Infrastructure');
      await tap('#bn-graph'); await page.waitForTimeout(300);
      ok(tag, 'Graph returns to the 3D view with no overlay left open', await page.evaluate(() => { const g = document.getElementById('geo-overlay'); const f = document.getElementById('fd-panel'); return (!g || g.style.display === 'none') && (!f || getComputedStyle(f).display === 'none'); }));
    } else {
      await page.fill('#ex-q', '10.3.0.7').catch(() => {});
      await tap('#tab-explorer'); await page.waitForTimeout(200); await page.fill('#ex-q', '10.3.0.7'); await page.press('#ex-q', 'Enter'); await page.waitForTimeout(400);
      await auditView('Explorer');
      ok(tag, 'the Explorer finds a host', await page.evaluate(() => /10\.3\.0\.7/.test(document.getElementById('explorer-pane').innerText)));
      const dl = page.waitForEvent('download', { timeout: 4000 }).catch(() => null);
      await tap('#ex-exp'); const dlh = await dl; let sub = null; if (dlh) { try { sub = JSON.parse(fs.readFileSync(await dlh.path(), 'utf8')); } catch (e) { sub = null; } }
      ok(tag, 'a subgraph export downloads valid JSON bound to this bundle\'s graph hash', !!sub && sub.exportedFrom.bundleGraphSha256 === graphSha && sub.nodes.length >= 1, sub ? sub.selection.nodeCount + ' nodes' : 'no download');
      await tap('#gm-map'); await page.waitForTimeout(400);
      await auditView('Geography');
      ok(tag, 'Geography draws markers', await page.evaluate(() => document.querySelectorAll('#geo-svg circle').length > 3));
      await tap('#gm-3d'); await page.waitForTimeout(200);
      await tap('#gm-replay'); await page.waitForTimeout(400);
      await auditView('Replay');
      ok(tag, 'Replay opens the timeline', await page.evaluate(() => { const t = document.getElementById('tl-bar'); return !!t && getComputedStyle(t).display !== 'none'; }));
    }

    // rotation: swap width and height
    await page.setViewportSize({ width: d.h, height: d.w }); await page.waitForTimeout(700);
    const r = await page.evaluate(pageAudit, [MIN_TARGET, MIN_FONT_PX, false]);
    ok(tag, 'after rotating: no horizontal scroll and the evidence line is unchanged', r.scrollW <= r.vw && /verified/.test(await page.evaluate(() => document.body.innerText)), r.scrollW + ' of ' + r.vw);

    ok(tag, 'no page errors and nothing fetched from the network', errs.length === 0 && ext.length === 0, errs[0] || ext[0] || '');
    await ctx.close();
  }
  await b.close();
  console.log(`\n${checks - failures} of ${checks} checks passed on ${DEVICES.length} devices x 2 (WebGL on / off)`);
})();
