/**
 * RTT horizon from this device's GPS.
 *
 * A reply that took `rtt` ms came from no farther than light travels in half that time. When the browser is on the device that
 * sends the probes (SCYTHE in a phone's Linux VM), its GPS is the probe's position, so a GeoIP claim beyond that distance is
 * impossible. It runs entirely in the browser: the position is not sent anywhere and no line it produces contains it.
 *
 * One direction only, like geo_physics.py: beyond the horizon is refuted, inside it is merely not refuted.
 */
const KM_PER_RTT_MS = 299.792458 / 2;      // vacuum: the hard limit
const TYPICAL_FIBRE = 2 / 3;               // glass carries light at about two thirds of c; an estimate, never used to refute
const EARTH_RADIUS_KM = 6371.0088;
const SLACK_KM = 50;                       // city-centroid GeoIP error, as in geo_physics.py
const radians = (degrees) => degrees * Math.PI / 180;
const degrees = (value) => value * 180 / Math.PI;

function finite(value) {
  if (value === null || value === undefined || value === "" || typeof value === "boolean") return null;
  const number = Number(value);
  return Number.isFinite(number) ? number : null;
}
const positive = (value) => { const number = finite(value); return number !== null && number > 0 ? number : null; };

function position(vantage) {
  const latitude = finite(vantage?.latitude); const longitude = finite(vantage?.longitude);
  const accuracy = finite(vantage?.accuracyMeters);
  if (latitude === null || longitude === null || accuracy === null || accuracy < 0) return null;
  if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180) return null;
  return {latitude, longitude, accuracyKm: accuracy / 1000};
}

function distanceKm(a, b) {
  const h = Math.sin(radians(b.latitude - a.latitude) / 2) ** 2 +
    Math.cos(radians(a.latitude)) * Math.cos(radians(b.latitude)) * Math.sin(radians(b.longitude - a.longitude) / 2) ** 2;
  return 2 * EARTH_RADIUS_KM * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** Points of the circle `radiusKm` around the vantage, closed, as {latitude, longitude}. */
export function circlePoints(vantage, radiusKm, segments = 90) {
  const centre = position(vantage);
  if (!centre || !(radiusKm > 0) || radiusKm >= Math.PI * EARTH_RADIUS_KM) return [];
  const lat = radians(centre.latitude); const d = radiusKm / EARTH_RADIUS_KM;
  return Array.from({length: segments + 1}, (_, index) => {
    const bearing = 2 * Math.PI * index / segments;
    const lat2 = Math.asin(Math.sin(lat) * Math.cos(d) + Math.cos(lat) * Math.sin(d) * Math.cos(bearing));
    const lon2 = radians(centre.longitude) + Math.atan2(Math.sin(bearing) * Math.sin(d) * Math.cos(lat),
      Math.cos(d) - Math.sin(lat) * Math.sin(lat2));
    return {latitude: degrees(lat2), longitude: ((degrees(lon2) + 540) % 360) - 180};
  });
}

/**
 * Returns null when there is nothing to say (no usable position, or a route that was not measured and no probe RTT).
 * `marked` is a copy of the result with refuted hops flagged, for display only; the server's evidence is left alone.
 */
export function assessHorizon(result, vantage) {
  const centre = position(vantage);
  if (!centre) return null;
  const probe = result?.probe ?? {};
  const rtt = result?.evidenceClasses?.rtt === "MEASURED" ? positive(probe.rtt_min_ms) ?? positive(probe.rtt_avg_ms ?? probe.rtt_ms) : null;
  const measuredRoute = result?.evidenceClasses?.route === "MEASURED";
  if (rtt === null && !measuredRoute) return null;

  const refuted = new Set(); let checked = 0;
  for (const hop of measuredRoute ? result?.traceroute?.hops ?? [] : []) {
    const latitude = finite(hop.lat ?? hop.geo?.lat); const longitude = finite(hop.lon ?? hop.geo?.lon);
    const hopRtt = positive(hop.rtt_min_ms ?? hop.rtt_ms);
    if (latitude === null || longitude === null || hopRtt === null) continue;
    checked += 1;
    const limit = KM_PER_RTT_MS * hopRtt + SLACK_KM + Math.max(finite(hop.geo?.accuracy_km) ?? 0, 0) + centre.accuracyKm;
    if (distanceKm(centre, {latitude, longitude}) > limit) refuted.add(Number(hop.hop));
  }
  const mark = (hop) => refuted.has(Number(hop.hop)) ? {...hop, geo_physically_impossible: true} : hop;
  const limitKm = rtt === null ? null : KM_PER_RTT_MS * rtt + centre.accuracyKm;
  const typicalKm = rtt === null ? null : KM_PER_RTT_MS * TYPICAL_FIBRE * rtt + centre.accuracyKm;

  const lines = ["GPS HORIZON // FROM THIS DEVICE'S POSITION // COMPUTED IN THE BROWSER // DERIVED_INFERENCE"];
  if (limitKm !== null) {
    lines.push(`WHOEVER ANSWERED THE PROBE IS WITHIN ${Math.ceil(limitKm)} km (LIGHT LIMIT, ${rtt.toFixed(2)} ms) // ` +
      `ABOUT ${Math.ceil(typicalKm)} km AT TYPICAL FIBRE SPEED (ESTIMATE)`);
  }
  if (measuredRoute) {
    lines.push(refuted.size
      ? `${refuted.size} OF ${checked} HOP LOCATIONS ARE TOO FAR FOR THEIR RTT (HOPS ${[...refuted].map((hop) => String(hop).padStart(2, "0")).join(", ")})`
      : `${checked} HOP LOCATIONS CHECKED // NONE REFUTED (NOT CONFIRMED)`);
  }
  lines.push("ASSUMES THIS BROWSER IS ON THE DEVICE THAT SENT THE PROBES");
  return {limitKm, typicalKm, refutedHops: [...refuted], checkedHops: checked, lines,
    marked: {...result, traceroute: {...result?.traceroute, hops: (result?.traceroute?.hops ?? []).map(mark)},
      geoPath: (result?.geoPath ?? []).map(mark)}};
}
