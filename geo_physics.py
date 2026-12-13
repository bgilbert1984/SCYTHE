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
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional, Tuple

C_KM_PER_MS = 299.792458                  # km per millisecond, vacuum
C_KM_PER_RTT_MS = C_KM_PER_MS / 2.0       # radius around the vantage per millisecond of round trip
SLACK_KM = 50.0                           # allowance for city-centroid GeoIP error, per claim
EARTH_RADIUS_KM = 6371.0088

EVIDENCE_CLASS = "DERIVED_INFERENCE"
STATUS_CONTRADICTED = "CONTRADICTED"
STATUS_NOT_REFUTED = "NOT_REFUTED"
STATUS_NOT_CHECKED = "NOT_CHECKED"
BOUNDARY = ("A CONTRADICTED GEOIP CLAIM CONFLICTS WITH ANOTHER HOP'S CLAIM UNDER THE SPEED-OF-LIGHT BOUND ON "
            "THE MEASURED RTTS; AT LEAST ONE CLAIM OF EACH CONFLICTING PAIR IS WRONG. NOT_REFUTED IS NOT "
            "CONFIRMED; THIS NEVER ESTABLISHES WHERE A ROUTER IS")


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi, dlmb = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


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


def check_hops(hops: List[Dict[str, Any]], *, slack_km: float = SLACK_KM) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
    """Return (annotated copies of the hops, summary). Input hops are not modified."""
    annotated = [dict(hop) for hop in hops]
    claims = {i: _claim(hop) for i, hop in enumerate(annotated)}
    checked = [i for i, c in claims.items() if c is not None]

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
    flagged: List[int] = []
    remaining = {i: dict(partners) for i, partners in conflicts.items() if partners}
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
                "rtt_ms_used": claims[i][2],
                "conflicts": [{"hop": annotated[j].get("hop"), "ip": annotated[j].get("ip"), **detail}
                              for j, detail in sorted(conflicts[i].items())],
            }
        else:
            hop["geo_check"] = {"status": STATUS_NOT_REFUTED, "evidence_class": EVIDENCE_CLASS,
                                "rtt_ms_used": claims[i][2]}

    summary = {
        "method": "PAIRWISE_SPEED_OF_LIGHT_BOUND",
        "evidenceClass": EVIDENCE_CLASS,
        "boundKmPerRttMs": round(C_KM_PER_RTT_MS, 3),
        "slackKm": slack_km,
        "checkedHops": len(checked),
        "conflictingPairs": pairs,
        "contradictedHops": sorted(annotated[i].get("hop") for i in flagged if annotated[i].get("hop") is not None),
        "boundary": BOUNDARY,
    }
    return annotated, summary
