"""Self-test for the configured probe vantage (SCYTHE_PROBE_VANTAGE_*).

The vantage bound in ``geo_physics`` treats the configured position as ground truth, so a wrong position (a VM
that moved, an egress that is not where the address says) turns correct GeoIP claims into false
"impossible" flags. This module asks the one question a measurement can answer: is the configured position
*contradicted* by the round-trip time to anchors whose position is known?

An anchor at distance ``d`` from the vantage cannot answer in less than ``2 d / c`` (vacuum). A minimum RTT
``r`` to the anchor therefore puts the probe within ``C_KM_PER_RTT_MS * r`` km of it, and a configured vantage
farther than that (plus slack and both positions' accuracy) is impossible. Nothing more is claimed:

- ``NOT_REFUTED`` is not confirmation. The vacuum bound is loose: an anchor that answers in 33 ms only rules
  out positions more than 4,900 km from it. ``tightAnchors`` counts the anchors whose bound is under
  ``TIGHT_KM``; with none, a pass says very little.
- A slow answer is never evidence (queueing, a long path, ICMP rate limits only raise an RTT), and a probe is
  the *minimum* over several tries, which can miss a contradiction but cannot invent one.
- The anchors are trusted. A wrong anchor position can only refute a correct vantage, so anchors come from an
  operator-supplied file (``SCYTHE_PROBE_VANTAGE_ANCHORS``) and none are built in.

Probes: ``ntp`` (an SNTP request on UDP 123: no raw socket, answered by design by NTP servers, and the server
only ever adds delay) and ``icmp`` (the system ``ping``, where ICMP is not filtered).

What leaves this module is a status and counts. The per-anchor distances and bounds are range circles around
the probe, so they stay in the local detail and are never part of ``public_summary``.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import shutil
import socket
import struct
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

import geo_physics

EVIDENCE_CLASS = "DERIVED_INFERENCE"
STATUS_CONTRADICTED = "CONTRADICTED"
STATUS_NOT_REFUTED = "NOT_REFUTED"
STATUS_NOT_CHECKED = "NOT_CHECKED"
TIGHT_KM = 1000.0                 # an anchor bound below this is informative about where the probe is
CACHE_TTL_SECONDS = 6 * 3600
PROBES_PER_ANCHOR = 5
PROBE_TIMEOUT_SECONDS = 1.5
NTP_PORT = 123
_HOST = re.compile(r"[A-Za-z0-9][A-Za-z0-9.:-]{0,252}\Z")      # a name or an address, never an option or a shell word
_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._ -]{0,63}\Z")
_METHODS = ("ntp", "icmp")
_NTP_UNIX_OFFSET = 2208988800


class AnchorFileError(ValueError):
    pass


def load_anchors(path: str) -> List[Dict[str, Any]]:
    """Read and validate the anchor file: {"anchors": [{name, host, lat, lon, accuracy_km?, method?}]}.
    Anything malformed raises: a half-read anchor list must not become a smaller, weaker test."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            document = json.load(handle)
    except (OSError, ValueError) as exc:
        raise AnchorFileError(f"cannot read anchors file: {exc}") from exc
    items = document.get("anchors") if isinstance(document, dict) else None
    if not isinstance(items, list) or not items:
        raise AnchorFileError("anchors file needs a non-empty 'anchors' list")
    anchors, seen = [], set()
    for position, item in enumerate(items):
        where = f"anchor #{position + 1}"
        if not isinstance(item, dict):
            raise AnchorFileError(f"{where}: not an object")
        name, host = item.get("name"), item.get("host")
        if not isinstance(name, str) or not _NAME.match(name):
            raise AnchorFileError(f"{where}: bad name")
        if not isinstance(host, str) or not _HOST.match(host):
            raise AnchorFileError(f"{where} ({name}): bad host")
        lat, lon = geo_physics._number(item.get("lat")), geo_physics._number(item.get("lon"))
        if lat is None or lon is None or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise AnchorFileError(f"{where} ({name}): bad lat/lon")
        accuracy = item.get("accuracy_km", 30.0)
        accuracy = geo_physics._number(accuracy)
        if accuracy is None or accuracy < 0:
            raise AnchorFileError(f"{where} ({name}): bad accuracy_km")
        method = item.get("method", "ntp")
        if method not in _METHODS:
            raise AnchorFileError(f"{where} ({name}): method must be one of {', '.join(_METHODS)}")
        if (name, host) in seen:
            raise AnchorFileError(f"{where}: duplicate anchor {name}/{host}")
        seen.add((name, host))
        anchors.append({"name": name, "host": host, "lat": lat, "lon": lon,
                        "accuracy_km": accuracy, "method": method})
    return anchors


# --- probes -----------------------------------------------------------------------------------------------

def measure_ntp(host: str, count: int = PROBES_PER_ANCHOR, timeout: float = PROBE_TIMEOUT_SECONDS,
                port: int = NTP_PORT) -> Optional[float]:
    """Minimum SNTP round trip to ``host`` in ms, or None. The reply must echo our transmit timestamp, so a
    stray datagram is not mistaken for an answer."""
    best: Optional[float] = None
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)
    except OSError:
        return None
    family, kind, proto, _canon, address = infos[0]
    for _ in range(count):
        stamp = os.urandom(8)
        packet = bytearray(48)
        packet[0] = 0x1B                      # LI 0, version 3, mode 3 (client)
        packet[40:48] = stamp
        try:
            with socket.socket(family, kind, proto) as sock:
                sock.settimeout(timeout)
                started = time.perf_counter()
                sock.sendto(bytes(packet), address)
                data, _peer = sock.recvfrom(512)
                elapsed = (time.perf_counter() - started) * 1000.0
        except OSError:
            continue
        if len(data) >= 48 and (data[0] & 0x07) == 4 and data[24:32] == stamp:
            best = elapsed if best is None else min(best, elapsed)
    return best


def measure_icmp(host: str, count: int = PROBES_PER_ANCHOR, timeout: float = PROBE_TIMEOUT_SECONDS) -> Optional[float]:
    """Minimum ICMP round trip to ``host`` in ms from the system ping, or None."""
    ping = shutil.which("ping")
    if not ping:
        return None
    try:
        done = subprocess.run([ping, "-c", str(count), "-q", "-W", str(max(1, int(math.ceil(timeout)))), host],
                              capture_output=True, text=True, timeout=count * (timeout + 1) + 5, check=False)
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"= ([0-9.]+)/", done.stdout or "")
    return float(found.group(1)) if found else None


_PROBES: Dict[str, Callable[..., Optional[float]]] = {"ntp": measure_ntp, "icmp": measure_icmp}


# --- the check ---------------------------------------------------------------------------------------------

def evaluate(vantage: Optional[Mapping[str, Any]], measurements: List[Dict[str, Any]], *,
             slack_km: float = geo_physics.SLACK_KM) -> Dict[str, Any]:
    """Pure: the vantage against measured anchors ({name, lat, lon, accuracy_km, rtt_min_ms}). The result's
    ``details`` carry distances and bounds and are LOCAL ONLY; use ``public_summary`` for anything that leaves."""
    origin = geo_physics._vantage(vantage)
    if origin is None:
        return {"status": STATUS_NOT_CHECKED, "reason": "NO_USABLE_VANTAGE", "evidence_class": EVIDENCE_CLASS,
                "anchorsMeasured": 0, "anchorsContradicted": 0, "tightAnchors": 0, "details": []}
    details = []
    for item in measurements:
        rtt = geo_physics._number(item.get("rtt_min_ms"))
        lat, lon = geo_physics._number(item.get("lat")), geo_physics._number(item.get("lon"))
        if rtt is None or rtt <= 0 or lat is None or lon is None:
            details.append({"name": item.get("name"), "status": STATUS_NOT_CHECKED, "reason": "NO_USABLE_RTT"})
            continue
        accuracy = max(geo_physics._number(item.get("accuracy_km")) or 0.0, 0.0)
        reach = geo_physics.C_KM_PER_RTT_MS * rtt
        limit = reach + slack_km + accuracy + origin["accuracy_km"]
        distance = geo_physics.haversine_km(origin["lat"], origin["lon"], lat, lon)
        details.append({"name": item.get("name"), "rtt_min_ms": round(rtt, 3), "distance_km": round(distance, 1),
                        "max_km": round(limit, 1), "tight": reach < TIGHT_KM,
                        "status": STATUS_CONTRADICTED if distance > limit else STATUS_NOT_REFUTED})
    measured = [d for d in details if d["status"] != STATUS_NOT_CHECKED]
    contradicted = [d for d in measured if d["status"] == STATUS_CONTRADICTED]
    status = (STATUS_CONTRADICTED if contradicted else STATUS_NOT_REFUTED if measured else STATUS_NOT_CHECKED)
    result = {"status": status, "evidence_class": EVIDENCE_CLASS, "anchorsMeasured": len(measured),
              "anchorsContradicted": len(contradicted), "tightAnchors": sum(1 for d in measured if d["tight"]),
              "details": details}
    if status == STATUS_NOT_CHECKED:
        result["reason"] = "NO_ANCHOR_ANSWERED"
    return result


def public_summary(result: Mapping[str, Any]) -> Dict[str, Any]:
    """The part of a result that may leave this host: a status and counts, never a distance or a bound."""
    summary = {key: result[key] for key in ("status", "evidence_class", "anchorsMeasured", "anchorsContradicted",
                                             "tightAnchors") if key in result}
    if result.get("reason"):
        summary["reason"] = result["reason"]
    return summary


def run_selftest(vantage: Optional[Mapping[str, Any]], anchors: List[Dict[str, Any]], *,
                 probes: Optional[Mapping[str, Callable[..., Optional[float]]]] = None,
                 slack_km: float = geo_physics.SLACK_KM) -> Dict[str, Any]:
    """Probe every anchor (concurrently) and evaluate."""
    table = dict(_PROBES if probes is None else probes)

    def one(anchor: Dict[str, Any]) -> Dict[str, Any]:
        probe = table.get(anchor["method"])
        rtt = probe(anchor["host"]) if probe else None
        return {**{k: anchor[k] for k in ("name", "lat", "lon", "accuracy_km")}, "rtt_min_ms": rtt}

    with ThreadPoolExecutor(max_workers=max(1, min(8, len(anchors)))) as pool:
        measurements = list(pool.map(one, anchors))
    result = evaluate(vantage, measurements, slack_km=slack_km)
    result["measuredAt"] = time.time()
    return result


# --- the gate the orchestrator uses --------------------------------------------------------------------------

_CACHE_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"key": None, "at": 0.0, "result": None}


def vantage_with_selftest(environ: Mapping[str, str], *, now: Callable[[], float] = time.time,
                          probes: Optional[Mapping[str, Callable[..., Optional[float]]]] = None,
                          ttl: float = CACHE_TTL_SECONDS) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """(vantage to use, public self-test summary). A vantage the self-test CONTRADICTS is not used (fail closed);
    with no anchors configured the vantage is used as configured and the summary says NOT_CHECKED. The probe
    results are cached for ``ttl`` seconds per configuration."""
    vantage = geo_physics.vantage_from_env(environ)
    if vantage is None:
        return None, None
    path = (environ.get("SCYTHE_PROBE_VANTAGE_ANCHORS") or "").strip()
    if not path:
        return vantage, {"status": STATUS_NOT_CHECKED, "evidence_class": EVIDENCE_CLASS,
                         "reason": "NO_ANCHORS_CONFIGURED", "anchorsMeasured": 0, "anchorsContradicted": 0,
                         "tightAnchors": 0}
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        mtime = None
    key = (path, mtime, json.dumps(vantage, sort_keys=True))
    with _CACHE_LOCK:
        if _CACHE["key"] == key and now() - _CACHE["at"] < ttl:
            result = _CACHE["result"]
        else:
            try:
                result = run_selftest(vantage, load_anchors(path), probes=probes)
            except AnchorFileError as exc:
                # An unreadable anchor file is a broken configuration, not a pass: the bound is not used.
                return None, {"status": STATUS_NOT_CHECKED, "evidence_class": EVIDENCE_CLASS,
                              "reason": "ANCHORS_FILE_INVALID", "anchorsMeasured": 0, "anchorsContradicted": 0,
                              "tightAnchors": 0}
            _CACHE.update(key=key, at=now(), result=result)
    summary = public_summary(result)
    return (None if result["status"] == STATUS_CONTRADICTED else vantage), summary


# --- command line --------------------------------------------------------------------------------------------

def main(argv: Optional[List[str]] = None, environ: Optional[Mapping[str, str]] = None) -> int:
    environ = os.environ if environ is None else environ
    parser = argparse.ArgumentParser(description="Check the configured probe vantage against anchors with known positions.")
    parser.add_argument("--anchors", default=environ.get("SCYTHE_PROBE_VANTAGE_ANCHORS"),
                        help="anchors JSON (default: SCYTHE_PROBE_VANTAGE_ANCHORS)")
    parser.add_argument("--json", action="store_true", help="print the full local result as JSON")
    args = parser.parse_args(argv)
    vantage = geo_physics.vantage_from_env(environ)
    if vantage is None:
        print("no usable SCYTHE_PROBE_VANTAGE_* configuration", file=sys.stderr)
        return 3
    if not args.anchors:
        print("no anchors file (--anchors or SCYTHE_PROBE_VANTAGE_ANCHORS)", file=sys.stderr)
        return 3
    try:
        anchors = load_anchors(args.anchors)
    except AnchorFileError as exc:
        print(str(exc), file=sys.stderr)
        return 3
    result = run_selftest(vantage, anchors)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"vantage self-test: {result['status']}  ({result['anchorsMeasured']} anchors answered, "
              f"{result['anchorsContradicted']} contradict, {result['tightAnchors']} tight)")
        for item in result["details"]:
            if item["status"] == STATUS_NOT_CHECKED:
                print(f"  {item['name']:<28} no answer")
            else:
                print(f"  {item['name']:<28} {item['rtt_min_ms']:>8.2f} ms  bound {item['max_km']:>8.0f} km  "
                      f"distance {item['distance_km']:>7.0f} km  {item['status']}{'  (tight)' if item['tight'] else ''}")
        if result["status"] == STATUS_NOT_REFUTED and not result["tightAnchors"]:
            print("note: no tight anchor answered, so this says little about where the probe is")
    return {STATUS_NOT_REFUTED: 0, STATUS_CONTRADICTED: 2}.get(result["status"], 3)


if __name__ == "__main__":
    raise SystemExit(main())
