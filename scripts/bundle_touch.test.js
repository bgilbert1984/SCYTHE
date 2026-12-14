'use strict';
const test = require('node:test');
const assert = require('node:assert');
const T = require('./bundle_touch.js');

test('pinchStep: spreading zooms in (factor < 1), pinching zooms out, and the midpoint movement is reported', () => {
  const s = T.pinchStep([{ x: 100, y: 100 }, { x: 200, y: 100 }], [{ x: 80, y: 100 }, { x: 220, y: 100 }]);
  assert.ok(Math.abs(s.factor - 100 / 140) < 1e-9 && s.factor < 1);
  assert.deepStrictEqual([s.dx, s.dy], [0, 0]);
  assert.ok(T.pinchStep([{ x: 0, y: 0 }, { x: 100, y: 0 }], [{ x: 20, y: 0 }, { x: 60, y: 0 }]).factor > 1);
  const pan = T.pinchStep([{ x: 100, y: 100 }, { x: 200, y: 100 }], [{ x: 130, y: 90 }, { x: 230, y: 90 }]);
  assert.ok(Math.abs(pan.factor - 1) < 1e-9);
  assert.deepStrictEqual([pan.dx, pan.dy], [30, -10]);
});

test('pinchStep refuses an unstable pair rather than dividing by almost nothing', () => {
  assert.strictEqual(T.pinchStep([{ x: 5, y: 5 }, { x: 6, y: 5 }], [{ x: 0, y: 0 }, { x: 100, y: 0 }]), null);
  assert.strictEqual(T.pinchStep([{ x: 0, y: 0 }, { x: 100, y: 0 }], [{ x: 5, y: 5 }, { x: 5, y: 5 }]), null);
  assert.strictEqual(T.pinchStep([{ x: 0, y: 0 }, { x: NaN, y: 0 }], [{ x: 0, y: 0 }, { x: 100, y: 0 }]), null);
});

test('isTap needs little movement and a short press; a drag or a long press is not a tap', () => {
  const down = { x: 50, y: 50, t: 1000 };
  assert.ok(T.isTap(down, { x: 53, y: 54, t: 1120 }));
  assert.ok(!T.isTap(down, { x: 80, y: 50, t: 1120 }));
  assert.ok(!T.isTap(down, { x: 50, y: 50, t: 1700 }));
  assert.ok(!T.isTap(down, { x: 50, y: 50, t: 900 }));
  assert.ok(!T.isTap(null, down));
});

test('isDoubleTap needs two taps close in time and in place', () => {
  const a = { x: 100, y: 100, t: 5000 };
  assert.ok(T.isDoubleTap(a, { x: 110, y: 95, t: 5250 }));
  assert.ok(!T.isDoubleTap(a, { x: 110, y: 95, t: 5400 }));
  assert.ok(!T.isDoubleTap(a, { x: 200, y: 100, t: 5200 }));
  assert.ok(!T.isDoubleTap(a, { x: 100, y: 100, t: 4900 }));
  assert.ok(!T.isDoubleTap(null, a));
});

test('swipeDismiss: a long or fast downward drag dismisses; upward, short and slow drags do not', () => {
  assert.ok(T.swipeDismiss(90, 900));
  assert.ok(T.swipeDismiss(40, 60));
  assert.ok(!T.swipeDismiss(40, 600));
  assert.ok(!T.swipeDismiss(20, 10));
  assert.ok(!T.swipeDismiss(-120, 100));
  assert.ok(!T.swipeDismiss(0, 100));
  assert.ok(!T.swipeDismiss(NaN, 100));
});
