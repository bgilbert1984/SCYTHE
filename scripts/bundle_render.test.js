'use strict';
const test = require('node:test');
const assert = require('node:assert');
const R = require('./bundle_render.js');

const desk = { coarsePointer: false, narrow: false, deviceMemory: 8, hardwareConcurrency: 8 };

test('profiles only carry drawing parameters, ordered from cheapest to richest', () => {
  assert.deepStrictEqual(R.ORDER, ['saver', 'balanced', 'full']);
  for (const n of R.ORDER) assert.deepStrictEqual(Object.keys(R.PROFILES[n]).sort(), ['antialias', 'fps', 'label', 'name', 'pixelRatio']);
  const p = R.ORDER.map(n => R.PROFILES[n]);
  assert.ok(p[0].pixelRatio < p[1].pixelRatio && p[1].pixelRatio < p[2].pixelRatio);
  assert.ok(p[0].fps < p[1].fps && p[1].fps < p[2].fps);
});

test('the automatic choice reads only the device and the graph size, and always says why', () => {
  const c = (env, nodes, edges) => R.chooseProfile(Object.assign({}, desk, env), { nodes, edges });
  assert.strictEqual(c({}, 300, 600).name, 'full');
  assert.strictEqual(c({ coarsePointer: true }, 300, 600).name, 'balanced');
  assert.strictEqual(c({ narrow: true }, 300, 600).name, 'balanced');
  assert.strictEqual(c({}, 10000, 25000).name, 'balanced');
  assert.strictEqual(c({}, 30000, 40000).name, 'saver');
  assert.strictEqual(c({ coarsePointer: true }, 8000, 15000).name, 'saver');
  assert.strictEqual(c({ reducedMotion: true }, 10, 10).name, 'saver');
  assert.strictEqual(c({ saveData: true }, 10, 10).name, 'saver');
  assert.strictEqual(c({ deviceMemory: 2 }, 10, 10).name, 'saver');
  assert.strictEqual(c({ hardwareConcurrency: 2 }, 10, 10).name, 'saver');
  assert.strictEqual(R.chooseProfile(undefined, undefined).name, 'full');   // nothing known is not a reason to degrade
  for (const env of [{}, { coarsePointer: true }, { saveData: true }, { reducedMotion: true }]) assert.ok(c(env, 5, 5).reason.length > 5);
});

test('an explicit choice wins over the device and is reported as chosen', () => {
  const r = R.resolve('saver', desk, { nodes: 5, edges: 5 });
  assert.strictEqual(r.name, 'saver'); assert.strictEqual(r.auto, false); assert.strictEqual(r.pixelRatio, 1); assert.strictEqual(r.fps, 20); assert.strictEqual(r.antialias, false);
  assert.strictEqual(R.resolve('full', { saveData: true }, {}).name, 'full');
  for (const junk of ['auto', '', undefined, null, 'ultra', '__proto__', 'constructor', 'toString']) {
    const a = R.resolve(junk, desk, { nodes: 5, edges: 5 });
    assert.strictEqual(a.auto, true, String(junk)); assert.strictEqual(a.name, 'full');
  }
});

test('the render= hash selects a profile and anything else is auto', () => {
  assert.strictEqual(R.fromHash('#render=saver'), 'saver');
  assert.strictEqual(R.fromHash('#a=1&render=full&b=2'), 'full');
  assert.strictEqual(R.fromHash('#render=ultra'), 'auto');
  assert.strictEqual(R.fromHash('#render=__proto__'), 'auto'); assert.strictEqual(R.fromHash('#render=constructor'), 'auto'); assert.strictEqual(R.fromHash('#render=toString'), 'auto');
  assert.strictEqual(R.fromHash(''), 'auto'); assert.strictEqual(R.fromHash(undefined), 'auto');
  assert.strictEqual(R.fromHash('#xrender=saver'), 'auto');
});

test('pixel ratio is the device ratio capped by the profile, never below 1', () => {
  assert.strictEqual(R.effectivePixelRatio(3, 1.5), 1.5);
  assert.strictEqual(R.effectivePixelRatio(1, 2), 1);
  assert.strictEqual(R.effectivePixelRatio(1.25, 2), 1.25);
  for (const bad of [0, -2, NaN, undefined, null, 'x']) assert.strictEqual(R.effectivePixelRatio(bad, 2), 1);
});

test('frameDue enforces the cap with a small tolerance and never stalls', () => {
  assert.ok(R.frameDue(0, null, 30));
  assert.ok(!R.frameDue(10, 0, 30));              // 33.3 ms interval
  assert.ok(R.frameDue(32, 0, 30));               // within the 2 ms tolerance
  assert.ok(R.frameDue(16.7, 0, 60));             // a 60 Hz display is not halved by a 60 fps cap
  assert.ok(!R.frameDue(30, 0, 20));              // 50 ms interval
  assert.ok(R.frameDue(50, 0, 20));
  assert.ok(R.frameDue(5, 100, 30));              // the clock went backwards: draw rather than wait
  assert.ok(R.frameDue(5, 0, 0) && R.frameDue(5, 0, NaN));   // no cap
});
