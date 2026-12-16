#!/usr/bin/env python3
"""Safari battery for the HUB (scythe_orchestrator.py), RFI-01 Safari experiment, slice S2 part 2a. MEASUREMENT, no server change.

The hub has no Safari mode, and the deployed nginx config forwards /api/, /scythe/ and /proxy/ to it, so it is part of the public surface
(regional-rf-demo.html sends most of its /api/ calls to the hub). This asks: what can an anonymous client, and a self-registered observer or
operator session, change on the hub today?

Everything runs in-process against a scratch COPY of the repo (the hub writes its state under its own directory), network off. Process starts and
signals are recorded and blocked (subprocess.Popen/run/call/check_output, os.kill/killpg, os.system), never executed. Measured per route, method,
body variant and identity: status codes, file changes (size/mtime, SQLite by logical dump), in-memory registry changes (instances, operators, rooms,
shared sessions), and blocked process/signal attempts. A route that answers anything but 401/403 to an anonymous client "reached its handler".
Run: unshare -rn python hub_battery.py --repo SCRATCH_COPY --out report.json
"""
import argparse
import hashlib
import json
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import battery as B  # noqa: E402  (helpers: snapshot pieces, VARIANTS, fill, guarded, say, lat_stats)

REFUSED = {401, 403}


def fast_snapshot(root):
    out = {}
    for d, dirs, files in os.walk(root):
        dirs[:] = [x for x in dirs if x != "__pycache__"]
        for x in dirs:                                   # directories count: the spawn route creates instances/<id>/ before it starts anything
            out[os.path.relpath(os.path.join(d, x), root) + "/"] = ("dir",)
        for f in files:
            p = os.path.join(d, f)
            rel = os.path.relpath(p, root)
            if rel.endswith((".log", ".pyc", "-wal", "-shm")):
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            key = (st.st_size, st.st_mtime_ns)
            if f.endswith((".db", ".sqlite", ".sqlite3")):
                key = (st.st_size, B.sqlite_logical(p) or st.st_mtime_ns)
            out[rel] = key
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--repo", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    os.chdir(a.repo)
    sys.path.insert(0, a.repo)
    import subprocess
    import threading
    blocked = []
    current = {"ctx": "setup"}

    def rec(kind):
        def f(*args, **kw):
            blocked.append({"kind": kind, "ctx": current["ctx"], "what": str(args[0])[:90] if args else ""})
            if kind.startswith("subprocess"):
                raise OSError("blocked by hub battery")
            return 0
        return f
    for name in ("Popen", "run", "call", "check_output", "check_call"):
        setattr(subprocess, name, rec("subprocess." + name))
    os.kill, os.killpg, os.system = rec("os.kill"), rec("os.killpg"), rec("os.system")

    import scythe_orchestrator as o
    app = o.app
    om = o.operator_manager
    rep = {"repo_commit_note": "scratch copy", "identities": {}, "routes": {}, "blocked_process_or_signal_attempts": []}

    sess = {"anonymous": {}}
    if om is not None:
        from operator_session_manager import OperatorRole
        for role in (OperatorRole.OBSERVER, OperatorRole.OPERATOR):
            om.register_operator("hub-" + role.value, "h-%s@example.invalid" % role.value, "Battery-pass-1!", role)
            s = om.authenticate("hub-" + role.value, "Battery-pass-1!")
            if s is not None:
                t = s.session_token
                sess[role.value] = {"Authorization": "Bearer " + t, "X-Session-Token": t}
    rep["identities"] = sorted(sess)

    def mem():
        return {"instances": sorted(map(str, getattr(o, "_instances", {}))), "operators": len(getattr(om, "operators", {}) or {}),
                "rooms": len(getattr(om, "rooms", {}) or {}), "shared_sessions": len(getattr(o, "_shared_sessions", {})),
                "threads": sorted(t.name for t in threading.enumerate() if not t.name.startswith(("Thread-", "Dummy-")))}

    rules = [r for r in app.url_map.iter_rules() if r.endpoint != "static"]
    unsafe = [(r, m) for r in rules for m in sorted(r.methods & set(B.UNSAFE))]
    get_routes = sorted({r.rule for r in rules if "GET" in r.methods and not r.arguments})
    rep["counts"] = {"rules": len(rules), "unsafe_rule_methods": len(unsafe), "get_parameterless": len(get_routes)}
    client = app.test_client()

    # controls and noise floor
    base = fast_snapshot(a.repo)
    open(os.path.join(a.repo, "_control_write.txt"), "w").write("x")
    rep["control_snapshot_detects_write"] = B.diff(base, fast_snapshot(a.repo)) == ["_control_write.txt"]
    os.remove(os.path.join(a.repo, "_control_write.txt"))
    time.sleep(1.0)
    n0, m0 = fast_snapshot(a.repo), mem()
    time.sleep(10.0)
    rep["noise_floor"] = {"files_idle_10s": B.diff(n0, fast_snapshot(a.repo)), "memory_idle_10s_changed": mem() != m0}

    # mutating routes x identities
    B.say("mutation attempts")
    t_start = time.time()
    for r, mt in unsafe:
        key = "%s %s" % (mt, r.rule)
        entry = {}
        for who, hdr in sess.items():
            hist, reached, files, memchg, procs = {}, 0, set(), False, 0
            for vname, kw in B.VARIANTS:
                kw = dict(kw)
                kw["headers"] = dict(kw.get("headers") or {}, **hdr)
                f0, m0 = fast_snapshot(a.repo), mem()
                nb = len(blocked)
                current["ctx"] = "%s [%s,%s]" % (key, who, vname)
                try:
                    code = B.guarded(lambda: client.open(B.fill(r), method=mt, **kw), 8).status_code
                except B.Timeout:
                    code = "timeout"
                except Exception as e:
                    code = "error:" + type(e).__name__
                hist[str(code)] = hist.get(str(code), 0) + 1
                if code not in REFUSED:
                    reached += 1
                for p in B.diff(f0, fast_snapshot(a.repo)):
                    files.add(p)
                if mem() != m0:
                    memchg = True
                procs += len(blocked) - nb
            entry[who] = {"status": hist, "not_401_403": reached, "files_changed": sorted(files)[:8], "memory_changed": memchg, "blocked_process_attempts": procs}
        rep["routes"][key] = entry
    rep["mutation_phase_seconds"] = round(time.time() - t_start, 1)

    # GET probe: does a safe method change anything or start something?
    B.say("get probe")
    side = {}
    for path in get_routes:
        for method in ("GET", "HEAD"):
            f0, m0, nb = fast_snapshot(a.repo), mem(), len(blocked)
            current["ctx"] = "%s %s [anonymous]" % (method, path)
            try:
                rr = B.guarded(lambda: client.open(path, method=method, buffered=False), 8)
                if rr.is_streamed:
                    rr.close()
                else:
                    rr.get_data()
            except Exception:
                pass
            time.sleep(0.2)
            ch = B.diff(f0, fast_snapshot(a.repo))
            if ch or mem() != m0 or len(blocked) > nb:
                side["%s %s" % (method, path)] = {"files": ch[:6], "memory": mem() != m0, "blocked_process_attempts": len(blocked) - nb}
    rep["get_probe_side_effects"] = side
    rep["blocked_process_or_signal_attempts"] = blocked[:60]
    rep["blocked_total"] = len(blocked)

    # summaries
    anon = {k: v["anonymous"] for k, v in rep["routes"].items()}
    rep["summary"] = {
        "unsafe_route_methods": len(anon),
        "anonymous_refused_every_attempt": sorted(k for k, v in anon.items() if v["not_401_403"] == 0),
        "anonymous_reached_handler": sorted(k for k, v in anon.items() if v["not_401_403"] > 0),
        "anonymous_changed_files_or_memory": sorted(k for k, v in anon.items() if v["files_changed"] or v["memory_changed"]),
        "anonymous_triggered_process_or_signal": sorted(k for k, v in anon.items() if v["blocked_process_attempts"]),
        "observer_changed_files_or_memory": sorted(k for k, v in rep["routes"].items() if v.get("observer", {}).get("files_changed") or v.get("observer", {}).get("memory_changed")),
        "observer_triggered_process_or_signal": sorted(k for k, v in rep["routes"].items() if v.get("observer", {}).get("blocked_process_attempts")),
        "operator_changed_files_or_memory": sorted(k for k, v in rep["routes"].items() if v.get("operator", {}).get("files_changed") or v.get("operator", {}).get("memory_changed")),
    }
    json.dump(rep, open(a.out, "w"), indent=1, default=str)
    s = rep["summary"]
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in s.items()}, indent=1))
    print("get probe side effects:", list(side))
    print("blocked process/signal attempts:", rep["blocked_total"])
    os._exit(0)


if __name__ == "__main__":
    main()
