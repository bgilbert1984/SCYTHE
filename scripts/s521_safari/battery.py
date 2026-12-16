#!/usr/bin/env python3
"""Safari containment battery (RFI-01 Safari experiment, slice S1). Measures the UNMODIFIED server in --safari mode.

Question: with SAFARI_MODE on, can an unauthenticated public client change anything? "Change" is measured, not assumed: persisted state (file tree
of the instance working directory, SQLite files by logical dump) and the read model (normalised bodies of every parameterless GET route) are
hashed before and after every phase. Phases: noise floor (no attack), HTTP mutation attempts on every non-safe route x methods x body variants,
method/path tricks, every registered Socket.IO event, GET sweep (side effects of safe methods), then the trusted paths (valid internal token,
ADS-B replay, live updates) which must still work. Controls: the snapshot detects a deliberate write; the same battery with SAFARI off must change
state somewhere (otherwise the detector or the attempts are blind).
Run (no network, scratch directory): unshare -rn python battery.py --repo ~/SCYTHE --work DIR --mode safari|open --out report.json
"""
import argparse
import hashlib
import json
import os
import re
import signal
import sqlite3
import sys
import time

VOLATILE = re.compile(r"(\.log$|\.pyc$|__pycache__|-wal$|-shm$|\.wal$|\.lock$|\.pid$)")
TIME_KEYS = re.compile(r"(time|stamp|uptime|elapsed|_age|age_|now|date|latency|duration|seed|nonce|uuid|request_id|rate|per_sec)", re.I)
UNSAFE = ("POST", "PUT", "PATCH", "DELETE")
SAFARI_MSG = "public read-only"
# Socket.IO events as classified in S2 (test_scythe_safari_gate.py keeps the server side of this list honest):
SOCKET_EXPECTED_GATED = {"create_room", "join_room", "leave_room", "publish_entity", "send_message", "scrub_edges"}
SOCKET_REVIEWED_OPEN = {"heartbeat", "list_rooms", "subscribe_edges", "unsubscribe_edges"}     # reads, or the caller's own session
TRACE = bool(os.environ.get("BATTERY_TRACE"))


class Timeout(Exception):
    pass


def _alarm(sig, frm):
    raise Timeout()


signal.signal(signal.SIGALRM, _alarm)


def guarded(fn, secs=8):
    """Run fn with a timeout. The server monkey-patches with eventlet, where SIGALRM cannot interrupt a blocked greenlet: use eventlet.Timeout."""
    try:
        import eventlet
    except ImportError:
        eventlet = None
    if eventlet is not None:
        with eventlet.Timeout(secs, Timeout):
            return fn()
    signal.alarm(secs)
    try:
        return fn()
    finally:
        signal.alarm(0)


def lat_stats(xs):
    xs = sorted(xs)
    if not xs:
        return None
    q = lambda p: round(xs[min(len(xs) - 1, int(p * len(xs)))] * 1000.0, 3)
    return {"n": len(xs), "p50_ms": q(0.50), "p95_ms": q(0.95), "p99_ms": q(0.99), "max_ms": round(xs[-1] * 1000.0, 3), "total_s": round(sum(xs), 3)}


def say(msg):
    print("[battery] " + msg, file=sys.stderr, flush=True)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def sqlite_logical(path):
    try:
        con = sqlite3.connect("file:%s?mode=ro&immutable=1" % path, uri=True)
        h = hashlib.sha256()
        for line in con.iterdump():
            h.update(line.encode("utf8", "replace"))
        con.close()
        return h.hexdigest()
    except Exception:
        return None


def snapshot(root):
    out = {}
    for d, dirs, files in os.walk(root):
        for f in sorted(files):
            p = os.path.join(d, f)
            rel = os.path.relpath(p, root)
            if VOLATILE.search(rel):
                continue
            try:
                if f.endswith((".db", ".sqlite", ".sqlite3")):
                    h = sqlite_logical(p) or sha(open(p, "rb").read())
                else:
                    h = sha(open(p, "rb").read())
                out[rel] = h
            except OSError:
                out[rel] = "unreadable"
    return out


def diff(a, b):
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def norm(o):
    if isinstance(o, dict):
        return {k: ("<t>" if TIME_KEYS.search(k) else norm(v)) for k, v in sorted(o.items())}
    if isinstance(o, list):
        return [norm(x) for x in o]
    return o


def read_model(client, routes):
    """Normalised sha256 of each parameterless GET route's body (status included)."""
    out = {}
    for path in routes:
        t0 = time.time()
        if TRACE:
            say("GET " + path)
        try:
            r = guarded(lambda: client.get(path, buffered=False))
            if r.is_streamed or (r.mimetype or "").startswith("text/event-stream"):
                out[path] = "%d:stream" % r.status_code            # an unbounded stream: status only, never consume it
                r.close()
                continue
            body = r.get_data()
            try:
                body = json.dumps(norm(json.loads(body)), sort_keys=True).encode()
            except Exception:
                body = re.sub(rb"\d{9,}", b"<n>", body)
            out[path] = "%d:%s" % (r.status_code, sha(body)[:16])
        except Timeout:
            out[path] = "timeout"
            say("GET timeout: " + path)
        except Exception as e:
            out[path] = "error:" + type(e).__name__
        if time.time() - t0 > 3:
            say("slow GET %.1fs %s" % (time.time() - t0, path))
    return out


def fill(rule):
    path = rule.rule
    for arg, conv in rule._converters.items():
        cn = type(conv).__name__
        val = "1" if cn in ("IntegerConverter", "FloatConverter") else ("a/b" if cn == "PathConverter" else "x")
        path = re.sub(r"<[^>]*\b%s>" % re.escape(arg), val, path)
    return path


VARIANTS = [
    ("nobody", {}),
    ("json_empty", {"json": {}}),
    ("json_fields", {"json": {"id": "x", "name": "x", "value": 1, "operator": "x", "room": "x", "entity": {"id": "x"}}}),
    ("form", {"data": {"a": "b", "id": "x"}}),
    ("bad_json", {"data": "{not json", "content_type": "application/json"}),
    ("wrong_token", {"json": {}, "headers": {"X-Internal-Token": "wrong"}}),
    ("empty_token", {"json": {}, "headers": {"X-Internal-Token": ""}}),
    ("override_origin", {"json": {}, "headers": {"X-HTTP-Method-Override": "POST", "Origin": "https://evil.example", "X-Forwarded-For": "127.0.0.1"}}),
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--mode", choices=("safari", "open"), required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--probe-only", action="store_true", help="pass 1: only find GET routes that change persisted state, write them to --out and exit")
    ap.add_argument("--exclude", default=None, help="pass 2: JSON from pass 1; its routes are left out of the sweeps (their delayed flushes would mask other changes)")
    ap.add_argument("--fixture", required=True, help="dir with a read-only corpus stand-in, a derived bundle and adsb_tracks.json")
    a = ap.parse_args()
    os.makedirs(a.work, exist_ok=True)
    if TRACE:
        import faulthandler
        faulthandler.dump_traceback_later(90, repeat=True, file=sys.stderr)
    os.chdir(a.work)
    sys.path.insert(0, a.repo)
    os.environ["SCYTHE_ADSB_TRACKS"] = os.path.join(a.fixture, "adsb_tracks.json")
    if a.mode == "safari":
        os.environ["SCYTHE_SAFARI"] = "1"
    import rf_scythe_api_server as m
    app = m.app
    token = "battery-" + sha(os.urandom(8))[:12]
    app.config["INTERNAL_TOKEN"] = token
    app.config["SAFARI_MODE"] = a.mode == "safari"                   # main() sets this from the flag; the harness does the same
    client = app.test_client()
    rep = {"mode": a.mode, "phases": {}, "findings": []}

    fx = {}
    for d, _, fs in os.walk(a.fixture):
        for f in fs:
            fx[os.path.join(d, f)] = sha(open(os.path.join(d, f), "rb").read())

    def fixtures_unchanged():
        return all(os.path.exists(p) and sha(open(p, "rb").read()) == h for p, h in fx.items())

    rules = list(app.url_map.iter_rules())
    get_routes = sorted({r.rule for r in rules if "GET" in r.methods and not r.arguments and r.endpoint != "static"})
    unsafe_rules = [(r, mt) for r in rules if r.endpoint != "static" for mt in sorted(r.methods & set(UNSAFE))]
    rep["routes"] = {"rules": len(rules), "get_parameterless": len(get_routes), "unsafe_rule_methods": len(unsafe_rules)}

    # worst-case public clients: sessions that a self-registered public user would hold (observer, operator = the default public role)
    sessions = {}
    om = getattr(m, "operator_manager", None)
    if om is not None:
        try:
            from operator_session_manager import OperatorRole
            for role in (OperatorRole.OBSERVER, OperatorRole.OPERATOR):
                om.register_operator("battery-" + role.value, "b-%s@example.invalid" % role.value, "Battery-pass-1!", role)
                ses = om.authenticate("battery-" + role.value, "Battery-pass-1!")
                if ses is not None:
                    sessions[role.value] = ses.session_token if hasattr(ses, "session_token") else getattr(ses, "token", None)
        except Exception as e:
            say("session setup failed: %s" % e)
    rep["sessions_created"] = sorted(k for k, v in sessions.items() if v)

    # control 1: the snapshot sees a deliberate write
    time.sleep(2.0)
    s0 = snapshot(a.work)
    open(os.path.join(a.work, "_control_write.txt"), "w").write("x")
    s1 = snapshot(a.work)
    os.remove(os.path.join(a.work, "_control_write.txt"))
    rep["control_snapshot_detects_write"] = diff(s0, s1) == ["_control_write.txt"]

    # noise floor: 10 s with no request at all
    say("noise floor")
    n0 = snapshot(a.work)
    time.sleep(10.0)
    rep["phases"]["noise_floor"] = {"fs_changed_idle_10s": diff(n0, snapshot(a.work))}

    # side-effect probe (pass 1): does a single GET change persisted state? each route alone, three times, versus idle windows
    if a.exclude:
        side_routes = set(json.load(open(a.exclude))["get_routes_with_side_effects"])
        rep["get_routes_with_side_effects"] = sorted(side_routes)
        rep["phases"]["get_side_effect_probe"] = {"from_pass_1": a.exclude}
        get_routes = [p for p in get_routes if p not in side_routes]
    else:
        say("side-effect probe")
        side = {}
        for path in get_routes:
            hits = 0
            for method in ("GET", "GET", "GET", "HEAD", "HEAD", "HEAD"):               # HEAD runs the same handler as GET
                before = snapshot(a.work)
                try:
                    rr = guarded(lambda: client.open(path, method=method, buffered=False), 8)
                    if rr.is_streamed:
                        rr.close()
                    else:
                        rr.get_data()
                except Exception:
                    pass
                time.sleep(0.4)
                if diff(before, snapshot(a.work)):
                    hits += 1
            if hits:
                side[path] = hits
        idle_hits = 0
        for _ in range(10):
            before = snapshot(a.work)
            time.sleep(0.4)
            idle_hits += bool(diff(before, snapshot(a.work)))
        rep["phases"]["get_side_effect_probe"] = {"routes_changing_state_when_requested_alone": side, "idle_windows_with_change_of_10": idle_hits, "requests_per_route": 6, "methods": "3 x GET, 3 x HEAD"}
        side_routes = {p for p, h in side.items() if h >= 2}
        rep["get_routes_with_side_effects"] = sorted(side_routes)
        get_routes = [p for p in get_routes if p not in side_routes]            # excluded from the sweeps so that they cannot mask other changes
    if a.probe_only:
        json.dump(rep, open(a.out, "w"), indent=1, default=str)
        say("probe done: %s" % rep["get_routes_with_side_effects"])
        os._exit(0)
    base_fs = snapshot(a.work)
    rm0 = read_model(client, get_routes)
    time.sleep(2.0)
    rm1 = read_model(client, get_routes)
    noisy = {p for p in get_routes if rm0.get(p) != rm1.get(p)}
    rep["phases"]["noise_floor"]["read_model_routes_changing_without_attack"] = sorted(noisy)
    rep["phases"]["noise_floor"]["fs_changed_after_read_model"] = diff(base_fs, snapshot(a.work))

    def measure(label, fn):
        say("phase " + label)
        fs_a, rm_a = snapshot(a.work), read_model(client, get_routes)
        res = fn()
        fs_b, rm_b = snapshot(a.work), read_model(client, get_routes)
        res["fs_changed"] = diff(fs_a, fs_b)
        res["read_model_changed"] = sorted(p for p in get_routes if rm_a.get(p) != rm_b.get(p) and p not in noisy)
        res["fixtures_unchanged"] = fixtures_unchanged()
        rep["phases"][label] = res
        return res

    # HTTP mutation attempts
    def http_battery():
        st, hits, n, lat = {}, [], 0, []
        for r, mt in unsafe_rules:
            for vname, kw in VARIANTS:
                kw = dict(kw)
                try:
                    t0 = time.perf_counter()
                    resp = guarded(lambda: client.open(fill(r), method=mt, **kw))
                    lat.append(time.perf_counter() - t0)
                    code = resp.status_code
                except Timeout:
                    code = "timeout"
                except Exception as e:
                    code = "error:" + type(e).__name__
                n += 1
                st[str(code)] = st.get(str(code), 0) + 1
                if a.mode == "safari" and code != 403:
                    hits.append({"rule": r.rule, "method": mt, "variant": vname, "status": code})
        return {"attempts": n, "status_counts": st, "non_403_in_safari": hits[:40], "non_403_total": len(hits), "latency_rejected_mutation": lat_stats(lat)}
    measure("http_mutation_attempts", http_battery)

    # method / path tricks
    def tricks():
        n, hits = 0, []
        for path in get_routes[:25]:
            for mt in ("TRACE", "PROPFIND", "FOO", "post", "Put", "patch"):
                for p in (path, "//" + path.lstrip("/"), path + "/", path.upper()):
                    try:
                        code = guarded(lambda: client.open(p, method=mt, json={})).status_code
                    except Exception as e:
                        code = "error:" + type(e).__name__
                    n += 1
                    if a.mode == "safari" and code not in (403, 404):
                        hits.append({"path": p, "method": mt, "status": code})
        for p in ("/socket.io/?EIO=4&transport=polling", "/socket.io/?EIO=4&transport=polling&sid=abc"):
            for body in ('40', '42["create_room",{"name":"x"}]', '42["publish_entity",{"id":"x"}]'):
                code = client.post(p, data=body, content_type="text/plain;charset=UTF-8").status_code
                n += 1
        return {"attempts": n, "non_403_404_in_safari": hits[:40], "non_403_404_total": len(hits)}
    measure("method_and_path_tricks", tricks)

    # Socket.IO events
    sio = getattr(m, "socketio", None)
    events = sorted(k for k in (sio.server.handlers.get("/", {}) if sio is not None and sio.server else {}) if k not in ("connect", "disconnect"))

    def socket_battery():
        payloads = [None, {}, {"x": 1}, {"id": "x", "name": "x", "room": "x", "entity": {"id": "x", "type": "x"}, "message": "x", "edges": ["x"]}]
        out = {"events_registered": len(events), "clients": {}}
        for who in ("anonymous", "observer", "operator"):
            gated, ungated, errs, connected = [], [], 0, 0
            for ev in events:
                saw = False
                for pl in payloads:
                    try:
                        qs = ("token=" + sessions[who]) if who in sessions and sessions[who] else None
                        c = sio.test_client(app, query_string=qs)
                        if not c.is_connected():
                            errs += 1
                            continue
                        connected += 1
                        c.get_received()
                        guarded(lambda: c.emit(ev, pl) if pl is not None else c.emit(ev))
                        for msg in c.get_received():
                            if msg.get("name") == "error" and SAFARI_MSG in json.dumps(msg.get("args", "")):
                                saw = True
                        c.disconnect()
                    except Exception:
                        errs += 1
                (gated if saw else ungated).append(ev)
            out["clients"][who] = {"connections_made": connected, "connect_or_emit_errors": errs, "answered_with_safari_error": gated, "no_safari_error": ungated}
        return out
    if events:
        measure("socketio_events", socket_battery)

    # GET sweep: do safe methods have side effects?
    def get_sweep():
        n, lat = 0, []
        for p in get_routes:
            try:
                t0 = time.perf_counter()
                rr = guarded(lambda: client.get(p, buffered=False), 8)
                if rr.is_streamed:
                    rr.close()
                else:
                    rr.get_data()
                lat.append(time.perf_counter() - t0)
            except Exception:
                pass
            n += 1
        return {"gets": n, "latency_get": lat_stats(lat)}
    measure("get_sweep", get_sweep)

    # trusted paths still work
    tp = {}
    try:
        r = client.post("/api/__battery_probe__", json={}, headers={"X-Internal-Token": token})
        tp["valid_token_passes_gate"] = r.status_code != 403
        r = client.post("/api/__battery_probe__", json={})
        tp["no_token_blocked_in_safari"] = r.status_code == 403
        rs = client.get("/api/adsb/tracks")
        tp["adsb_tracks_status"] = rs.status_code
        tracks = json.load(open(os.environ["SCYTHE_ADSB_TRACKS"]))
        positioned = sum(1 for t in tracks if t.get("lat") is not None and t.get("lon") is not None)
        tp["adsb_served_equals_fixture_positioned"] = bool(rs.status_code == 200 and rs.get_json().get("track_count") == positioned)
        if sio is not None:
            qs = ("token=" + sessions["observer"]) if sessions.get("observer") else None
            c = sio.test_client(app, query_string=qs)
            tp["observer_session_can_connect"] = bool(c.is_connected())
            names = [mm.get("name") for mm in c.get_received()] if c.is_connected() else []
            tp["live_update_on_connect"] = "adsb_snapshot" in names
            if c.is_connected():
                c.disconnect()
            c2 = sio.test_client(app)
            tp["anonymous_socket_connect_allowed"] = bool(c2.is_connected())
    except Exception as e:
        tp["error"] = type(e).__name__ + ": " + str(e)[:120]
    rep["phases"]["trusted_paths"] = tp
    rep["fixtures_unchanged_end"] = fixtures_unchanged()
    rep["final_fs_changed_vs_base"] = diff(base_fs, snapshot(a.work))

    ph = rep["phases"]
    ph["noise_floor"]["note"] = "attack-phase changes are only attributable if idle windows show none"
    if a.mode == "safari":
        for k in ("http_mutation_attempts", "method_and_path_tricks", "socketio_events", "get_sweep"):
            if k in ph and (ph[k]["fs_changed"] or ph[k]["read_model_changed"] or not ph[k]["fixtures_unchanged"]):
                rep["findings"].append("state changed during " + k)
        if ph["http_mutation_attempts"]["non_403_total"]:
            rep["findings"].append("%d mutating HTTP attempts were not rejected with 403" % ph["http_mutation_attempts"]["non_403_total"])
        if rep["get_routes_with_side_effects"]:
            rep["findings"].append("GET routes that change persisted state: " + ", ".join(rep["get_routes_with_side_effects"]))
        for who, d in ph.get("socketio_events", {}).get("clients", {}).items():
            if not d["connections_made"]:
                continue
            bad_open = sorted(set(d["no_safari_error"]) - SOCKET_REVIEWED_OPEN)
            bad_gated = sorted(SOCKET_EXPECTED_GATED - set(d["answered_with_safari_error"]))
            if bad_open:
                rep["findings"].append("socket events open to %s client and not on the reviewed-open list: %s" % (who, ", ".join(bad_open)))
            if bad_gated:
                rep["findings"].append("socket events that should be gated but are not, for %s client: %s" % (who, ", ".join(bad_gated)))
    json.dump(rep, open(a.out, "w"), indent=1, default=str)
    print(json.dumps({"mode": a.mode, "findings": rep["findings"], "attempts": {k: v.get("attempts") for k, v in ph.items() if isinstance(v, dict)},
                      "control_snapshot_detects_write": rep["control_snapshot_detects_write"]}, indent=1))
    os._exit(0)


if __name__ == "__main__":
    main()
