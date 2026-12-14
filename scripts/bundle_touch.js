/*
 * Touch gesture helpers for the session bundle (Hypergraph Bundle V2, mobile slice 2). Plain ES5; the same source is embedded in the bundle and
 * unit-tested under node. Pure arithmetic on pointer positions: nothing here reads, changes or filters the graph, so a gesture can never alter
 * what the bundle says, only the view of it.
 *
 * A pointer is {x, y} in CSS pixels. A "touch" is the record kept from pointer-down: {x, y, t} (t in milliseconds).
 */
(function (root) {
  var TAP_SLOP_PX = 10;            // a finger that moves further than this was dragging, not tapping
  var TAP_MAX_MS = 500;            // a press held longer than this is not a tap
  var DOUBLE_TAP_MS = 350;
  var DOUBLE_TAP_PX = 40;
  var SWIPE_DISMISS_PX = 70;       // a slow downward drag of the sheet dismisses it past this distance
  var SWIPE_FLICK_PX = 30, SWIPE_FLICK_PX_PER_MS = 0.5;
  var MIN_PINCH_PX = 8;            // two fingers closer than this give no stable scale

  function distance(a, b) { var dx = a.x - b.x, dy = a.y - b.y; return Math.sqrt(dx * dx + dy * dy); }
  function midpoint(a, b) { return { x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 }; }

  // One step of a two-finger gesture, from the previous pair to the current pair. factor < 1 zooms in (the same convention as BundleGeo.zoomView),
  // dx and dy are how far the midpoint moved. Null when either pair is too close for a stable ratio.
  function pinchStep(prev, cur) {
    var d0 = distance(prev[0], prev[1]), d1 = distance(cur[0], cur[1]);
    if (!(d0 >= MIN_PINCH_PX) || !(d1 >= MIN_PINCH_PX)) return null;
    var m0 = midpoint(prev[0], prev[1]), m1 = midpoint(cur[0], cur[1]);
    return { factor: d0 / d1, dx: m1.x - m0.x, dy: m1.y - m0.y, mid: m1 };
  }

  function isTap(down, up) {
    if (!down || !up) return false;
    return distance(down, up) <= TAP_SLOP_PX && (up.t - down.t) <= TAP_MAX_MS && up.t >= down.t;
  }
  function isDoubleTap(prevTap, tap) {
    if (!prevTap || !tap) return false;
    var dt = tap.t - prevTap.t;
    return dt >= 0 && dt <= DOUBLE_TAP_MS && distance(prevTap, tap) <= DOUBLE_TAP_PX;
  }

  // Should a downward drag of dy pixels over ms milliseconds dismiss a bottom sheet? Upward and sideways drags never do.
  function swipeDismiss(dy, ms) {
    if (!(dy > 0)) return false;
    if (dy >= SWIPE_DISMISS_PX) return true;
    return dy >= SWIPE_FLICK_PX && ms > 0 && dy / ms >= SWIPE_FLICK_PX_PER_MS;
  }

  var api = { TAP_SLOP_PX: TAP_SLOP_PX, DOUBLE_TAP_MS: DOUBLE_TAP_MS, distance: distance, midpoint: midpoint, pinchStep: pinchStep, isTap: isTap, isDoubleTap: isDoubleTap, swipeDismiss: swipeDismiss };
  if (typeof module !== 'undefined' && module.exports) module.exports = api; else root.BundleTouch = api;
})(typeof window !== 'undefined' ? window : this);
