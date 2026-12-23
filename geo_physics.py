"""Speed-of-light consistency check for the GeoIP claims on a traceroute.

A hop that answers in ``rtt`` ms was at most ``C_KM_PER_RTT_MS * rtt`` kilometres from the vantage that
sent the probe: the signal cannot have travelled faster than light in vacuum, and the round trip covers the
distance twice. Two hops that answer in ``a`` and ``b`` ms were therefore at most ``C * (a + b)`` km apart
(triangle inequality through the vantage), whatever the vantage's own position is. If their GeoIP claims
sit farther apart than that, at least one of the two claims is wrong.

Only one direction is ever claimed. A pair that passes is NOT_REFUTED, never confirmed: real routes are
slower than light, and ICMP generation delay, queueing and asymmetric return paths only make an RTT larger,
which loosens the bound. A reported RTT is never below the true minimum, so using it can miss a
contradiction but cannot invent one.

The bound is the vacuum speed of light, not the ~2/3 c of glass fibre, so a flag means "impossible", not
"unusual". A pair does not say which of its two claims is wrong; a minimal set of claims that resolves every
conflict (greedy, most-conflicted first) is the one flagged ``geo_physically_impossible``. Nothing here is a
confidence score and nothing is promoted to a measurement: the result is DERIVED_INFERENCE.

Vantage bound (optional). The pairwise bound is blind to where the probe ran, so it cannot tell which of two
conflicting claims is wrong, and it is loose for hops that answered quickly but are claimed far away. When the
probe's own position is configured (``vantage``), a hop that answered in ``rtt`` ms was at most
``C_KM_PER_RTT_MS * rtt`` km from it, and a claim farther than that (plus the same slack, the claim's accuracy
and the vantage's accuracy) is wrong on its own, with no partner needed. Those hops are flagged first, and the
pairs they are part of are treated as resolved, so the greedy cover never blames a correct claim for the wrong
one's conflict. The result is only as good as the vantage: a probe that left through a tunnel or another host
measures that exit's position, not the configured one. Without a vantage nothing changes.
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Mapping, Optional, Tuple

C_KM_PER_MS = 299.792458                  # km per millisecond, vacuum
C_KM_PER_RTT_MS = C_KM_PER_MS / 2.0       # radius around the vantage per millisecond of round trip
SLACK_KM = 50.0                           # allowance for city-centroid GeoIP error, per claim
EARTH_RADIUS_KM = 6371.0088

EVIDENCE_CLASS = "DERIVED_INFERENCE"
STATUS_CONTRADICTED = "CONTRADICTED"
STATUS_NOT_REFUTED = "NOT_REFUTED"
STATUS_NOT_CHECKED = "NOT_CHECKED"
VANTAGE_BOUND_DISCLOSED_KEYS = ("refuted", "light_limit_km")   # no probe-to-claim distance, no limit with slack
BASIS_PAIRWISE = "PAIRWISE_BOUND"
BASIS_VANTAGE = "VANTAGE_BOUND"
DEFAULT_VANTAGE_ACCURACY_KM = 100.0       # metro-scale, used when the configured vantage names no accuracy
MIN_CLAIM_ACCURACY_ENV = "SCYTHE_GEO_MIN_ACCURACY_KM"
BOUNDARY = ("A CONTRADICTED GEOIP CLAIM CONFLICTS WITH ANOTHER HOP'S CLAIM, OR WITH THE PROBE'S CONFIGURED "
            "POSITION, UNDER THE SPEED-OF-LIGHT BOUND ON THE MEASURED RTTS; AT LEAST ONE CLAIM OF EACH "
            "CONFLICTING PAIR IS WRONG. NOT_REFUTED IS NOT CONFIRMED; THIS NEVER ESTABLISHES WHERE A ROUTER IS")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dlmb = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def differential_records(subset_anomalies: List[Dict[str, Any]],
                         geo_hops: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Map the differential-RTT check's anomalies, which index a compact subset of located hops, onto the
    traceroute. ``geo_hops`` items carry ``_trace_index`` (position in the full hop list) and ``_ttl`` (the hop
    number the operator sees). ``hop`` and ``from`` in the result are TTL hop numbers, the same numbering as
    every other hop reference in a trace; the list positions are kept as ``trace_index`` and
    ``from_trace_index``. (``hop`` used to be the list position while ``ttl`` held the hop number, so a trace
    that starts at hop 3 had its differential anomaly on hop 9 reported as hop 6.) A subset index that does
    not exist is skipped."""
    records = []
    for anomaly in subset_anomalies:
        to, frm = int(anomaly["hop"]), int(anomaly["from"])
        if not (0 <= frm < len(geo_hops) and 0 <= to < len(geo_hops)):
            continue
        records.append({**anomaly,
                        "hop": geo_hops[to]["_ttl"], "from": geo_hops[frm]["_ttl"],
                        "trace_index": geo_hops[to]["_trace_index"],
                        "from_trace_index": geo_hops[frm]["_trace_index"],
                        "ttl": geo_hops[to]["_ttl"], "from_ttl": geo_hops[frm]["_ttl"]})
    return records


def mark_contradicted_anchors(hops: List[Dict[str, Any]]) -> List[int]:
    """Flag each differential-RTT anomaly that compares against a GeoIP claim the speed-of-light check has
    already contradicted. The differential check measures the distance between two claims against the RTT
    difference; if either claim is the wrong one, the anomaly is the same error counted again, not a second
    finding. The record is kept and gets ``anchor_contradicted`` with the hop numbers involved, and the
    returned list is the hop numbers of the anomalies so marked. Call it on the output of ``check_hops``;
    a hop whose number cannot be found is left alone."""
    by_number = {hop.get("hop"): hop for hop in hops if hop.get("hop") is not None}
    marked = []
    for hop in hops:
        anomaly = hop.get("physics_anomaly")
        if not isinstance(anomaly, dict):
            continue
        origin = anomaly.get("from_ttl", anomaly.get("from"))
        involved = [number for number, member in ((hop.get("hop"), hop), (origin, by_number.get(origin)))
                    if member is not None and member.get("geo_physically_impossible")]
        if involved:
            hop["physics_anomaly"] = {**anomaly, "anchor_contradicted": True,
                                      "contradicted_hops": sorted(involved),
                                      "note": ("COMPARES AGAINST A GEOIP CLAIM THE SPEED-OF-LIGHT CHECK HAS "
                                               "CONTRADICTED; THE SAME ERROR, NOT AN INDEPENDENT ANOMALY")}
            marked.append(hop.get("hop"))
    return marked


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _claim(hop: Dict[str, Any]) -> Optional[Tuple[float, float, float, float]]:
    """(lat, lon, rtt_ms, accuracy_km) when the hop carries both a located claim and a usable RTT."""
    geo = hop.get("geo") if isinstance(hop.get("geo"), dict) else {}
    lat = _number(hop.get("lat") if hop.get("lat") is not None else geo.get("lat"))
    lon = _number(hop.get("lon") if hop.get("lon") is not None else geo.get("lon"))
    rtt = _number(hop.get("rtt_min_ms") if hop.get("rtt_min_ms") is not None else hop.get("rtt_ms"))
    if lat is None or lon is None or rtt is None or rtt <= 0:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    accuracy = _number(geo.get("accuracy_km")) or 0.0
    return lat, lon, rtt, max(accuracy, 0.0)


_CONFIG_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}\Z")


def vantage_from_env(environ: Mapping[str, str]) -> Optional[Dict[str, Any]]:
    """The probe's configured position, or None. SCYTHE_PROBE_VANTAGE_LAT / _LON (degrees) are both required.
    _ACCURACY_KM may be left out (100 km is then assumed) but a value that is given and unusable disables the
    bound. _ID is an opaque label for the configuration (for example ``dedirock-egress-v1``): it carries no
    position and is recorded in the summary so a result can be tied to the configuration that produced it."""
    return _vantage({"lat": environ.get("SCYTHE_PROBE_VANTAGE_LAT"),
                     "lon": environ.get("SCYTHE_PROBE_VANTAGE_LON"),
                     "accuracy_km": environ.get("SCYTHE_PROBE_VANTAGE_ACCURACY_KM"),
                     "config_id": environ.get("SCYTHE_PROBE_VANTAGE_ID")})


def _absent(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _vantage(value: Any) -> Optional[Dict[str, Any]]:
    """Fail closed: a missing accuracy or id is a default, a malformed one disables the vantage bound."""
    if not isinstance(value, Mapping):
        return None
    lat, lon = _number(value.get("lat")), _number(value.get("lon"))
    if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    if _absent(value.get("accuracy_km")):
        accuracy = DEFAULT_VANTAGE_ACCURACY_KM
    else:
        accuracy = _number(value.get("accuracy_km"))
        if accuracy is None or accuracy < 0:
            return None
    config_id = None
    if not _absent(value.get("config_id")):
        config_id = str(value.get("config_id")).strip()
        if not _CONFIG_ID.match(config_id):
            return None
    return {"lat": lat, "lon": lon, "accuracy_km": accuracy, "config_id": config_id}


def min_claim_accuracy_from_env(environ: Mapping[str, str]) -> float:
    """SCYTHE_GEO_MIN_ACCURACY_KM, or 0.0 (no floor). Fails closed: a value that is missing, not a finite
    number or negative is no floor, never a guess."""
    value = _number(environ.get(MIN_CLAIM_ACCURACY_ENV))
    return value if value is not None and value > 0 else 0.0


def check_hops(hops: List[Dict[str, Any]], *, slack_km: float = SLACK_KM,
               vantage: Optional[Mapping[str, Any]] = None,
               min_accuracy_km: float = 0.0) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Return (annotated copies of the hops, summary). Input hops are not modified.

    ``vantage`` is the probe's own position as {"lat", "lon", "accuracy_km"}; see the module docstring.

    ``min_accuracy_km`` is a floor on each claim's own accuracy radius (default 0: off). A GeoIP database that
    reports a small radius for a block it has placed at a city centroid understates its error; a floor makes
    the limit at least that generous. It only widens a limit by a fixed distance, so it cannot rescue a claim
    that is far outside what the RTT allows (a 3.9 ms hop claimed 1,900 km away stays refuted at any floor
    below about 1,200 km), and it is applied to the claims, not to the vantage."""
    floor = min_accuracy_km if isinstance(min_accuracy_km, (int, float)) and not isinstance(min_accuracy_km, bool) \
        and math.isfinite(min_accuracy_km) and min_accuracy_km > 0 else 0.0
    annotated = [dict(hop) for hop in hops]
    claims = {i: _claim(hop) for i, hop in enumerate(annotated)}
    if floor:
        claims = {i: (None if c is None else (c[0], c[1], c[2], max(c[3], floor))) for i, c in claims.items()}
    checked = [i for i, c in claims.items() if c is not None]
    origin = _vantage(vantage)

    # Unilateral bound: a claim farther from the probe than light could have gone in half the RTT is wrong.
    by_vantage: Dict[int, Dict[str, Any]] = {}
    if origin is not None:
        for i in checked:
            lat, lon, rtt, accuracy = claims[i]
            distance = haversine_km(origin["lat"], origin["lon"], lat, lon)
            limit = C_KM_PER_RTT_MS * rtt + slack_km + accuracy + origin["accuracy_km"]
            if distance > limit:
                # distance_km and max_km are local analytic evidence only: with the claim's own coordinates
                # they would range-find the probe, so consumers outside this host project them away.
                by_vantage[i] = {"refuted": True, "light_limit_km": round(C_KM_PER_RTT_MS * rtt, 1),
                                 "distance_km": round(distance, 1), "max_km": round(limit, 1)}

    conflicts: Dict[int, Dict[int, Dict[str, Any]]] = {i: {} for i in checked}
    pairs = 0
    for pos, i in enumerate(checked):
        for j in checked[pos + 1:]:
            lat_i, lon_i, rtt_i, acc_i = claims[i]
            lat_j, lon_j, rtt_j, acc_j = claims[j]
            distance = haversine_km(lat_i, lon_i, lat_j, lon_j)
            limit = C_KM_PER_RTT_MS * (rtt_i + rtt_j) + slack_km + acc_i + acc_j
            if distance > limit:
                pairs += 1
                conflicts[i][j] = {"distance_km": round(distance, 1), "max_km": round(limit, 1)}
                conflicts[j][i] = {"distance_km": round(distance, 1), "max_km": round(limit, 1)}

    # Greedy cover: repeatedly flag the claim in the most conflicts (ties: larger total excess, then lower index).
    # Claims the vantage bound already refuted resolve every pair they are in, so the cover skips them.
    flagged: List[int] = sorted(by_vantage)
    remaining = {i: {j: v for j, v in partners.items() if j not in by_vantage}
                 for i, partners in conflicts.items() if i not in by_vantage}
    remaining = {i: partners for i, partners in remaining.items() if partners}
    while any(remaining.values()):
        pick = max((i for i in remaining if remaining[i]), key=lambda i: (
            len(remaining[i]), sum(v["distance_km"] - v["max_km"] for v in remaining[i].values()), -i))
        flagged.append(pick)
        for partner in list(remaining[pick]):
            remaining[partner].pop(pick, None)
        remaining[pick] = {}

    for i, hop in enumerate(annotated):
        if claims[i] is None:
            hop["geo_check"] = {"status": STATUS_NOT_CHECKED, "evidence_class": EVIDENCE_CLASS}
            continue
        if i in flagged:
            hop["geo_physically_impossible"] = True
            hop["geo_check"] = {
                "status": STATUS_CONTRADICTED, "evidence_class": EVIDENCE_CLASS,
                "basis": ([BASIS_VANTAGE] if i in by_vantage else []) + ([BASIS_PAIRWISE] if conflicts[i] else []),
                "rtt_ms_used": claims[i][2],
                "conflicts": [{"hop": annotated[j].get("hop"), "ip": annotated[j].get("ip"), **detail}
                              for j, detail in sorted(conflicts[i].items())],
            }
            if i in by_vantage:
                # The probe's own position is never copied into a hop or the summary. The distances here are
                # local-only; ``VANTAGE_BOUND_DISCLOSED_KEYS`` is what may leave the host.
                hop["geo_check"]["vantage_bound"] = by_vantage[i]
        else:
            hop["geo_check"] = {"status": STATUS_NOT_REFUTED, "evidence_class": EVIDENCE_CLASS,
                                "rtt_ms_used": claims[i][2]}

    summary = {
        "method": ("PAIRWISE_AND_VANTAGE_SPEED_OF_LIGHT_BOUND" if origin is not None
                   else "PAIRWISE_SPEED_OF_LIGHT_BOUND"),
        "vantageBoundApplied": origin is not None,
        "vantageConfigId": origin["config_id"] if origin is not None else None,
        "evidenceClass": EVIDENCE_CLASS,
        "boundKmPerRttMs": round(C_KM_PER_RTT_MS, 3),
        "slackKm": slack_km,
        "minClaimAccuracyKm": floor,
        "checkedHops": len(checked),
        "conflictingPairs": pairs,
        "contradictedHops": sorted(annotated[i].get("hop") for i in flagged if annotated[i].get("hop") is not None),
        "vantageContradictedHops": sorted(annotated[i].get("hop") for i in by_vantage
                                          if annotated[i].get("hop") is not None),
        "boundary": BOUNDARY,
    }
    return annotated, summary
