#!/usr/bin/env python3
"""Export, clear and restart the live hypergraph of a SCYTHE instance on dedirock, in the one safe order.

The "graph" an operator sees is the HypergraphEngine state of one instance, persisted in its data dir as
hypergraph_snapshot.json. /api/rf-hypergraph/reset resets a different store (the RF hypergraph store), so it does NOT clear
this graph; clearing means: stop the instance, move the snapshot aside, start the instance again under the SAME id so the
public URL (/scythe/i/<id>/...) does not change. A child instance that finds no snapshot starts with an empty graph.

    export   copy the snapshot here (hash-checked against the remote), attach offline GeoLite2 enrichment
             (scripts/enrich_snapshot_geo.py) and build the offline session-graph bundle with --city-context
             (scripts/build_session_bundle.js), into a new directory. Read-only on the host.
    clear    needs --yes: stop the instance through the orchestrator, archive the snapshot on the host (never deleted),
             restart under the same id, wait for it, copy the archive here and check its hash. Without --yes it prints the plan.
    cycle    export, then clear (needs --yes).

Everything geographic is INFERRED GeoIP (GEOIP_ESTIMATE), never a device location. The instance is not supervised: if it
dies nothing restarts it. The restart first asks the orchestrator for the pinned id; an orchestrator that predates the pinned-id
feature ignores it and creates a different id, which this script detects and undoes (stops the stray child and starts the same
command under the wanted id, which registers itself through the orchestrator's external-registration endpoint).

    python scripts/dedirock_graph_cycle.py export --instance scythe-8e8d990d
    python scripts/dedirock_graph_cycle.py clear  --instance scythe-8e8d990d --yes
"""
import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
INSTANCE_RE = re.compile(r"^scythe-[0-9a-f]{8}$")
THREE_URL = "https://cdn.jsdelivr.net/npm/three@0.125.2/build/three.min.js"
ORBIT_URL = "https://cdn.jsdelivr.net/npm/three@0.125.2/examples/js/controls/OrbitControls.js"
ORCH = "http://127.0.0.1:5001"
SECRET_FLAGS = ("--internal-token",)


# ---- pure helpers (unit-tested) -------------------------------------------------------------------------------------

def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def check_instance_id(instance_id):
    if not INSTANCE_RE.match(instance_id or ""):
        raise ValueError(f"instance id must look like scythe-xxxxxxxx (8 lowercase hex digits), got {instance_id!r}")
    return instance_id


def archive_name(now=None):
    now = now or datetime.datetime.now()
    return "hypergraph_snapshot.archived_%s.json" % now.strftime("%Y%m%dT%H%M%S")


def argv_for_instance(argv, instance_id, data_dir, port):
    """A copy of a child's argv with its identity replaced (used to restart a child under a different id)."""
    out = list(argv)
    for flag, value in (("--instance-id", instance_id), ("--data-dir", data_dir), ("--port", str(port))):
        if flag not in out:
            raise ValueError(f"{flag} not in the child's command line")
        out[out.index(flag) + 1] = value
    return out


def redact(argv):
    """argv with secret values hidden, for printing."""
    out, hide = [], False
    for a in argv:
        out.append("***" if hide else a)
        hide = a in SECRET_FLAGS
    return out


def registry_ids(registry):
    return [i.get("id") for i in (registry or {}).get("instances", [])]


def stray_children(registry, wanted_id):
    """Instances the orchestrator holds that are not the wanted one."""
    return [i for i in (registry or {}).get("instances", []) if i.get("id") != wanted_id]


def needs_fallback(created_id, wanted_id):
    """True when the orchestrator ignored the pinned id (it predates that feature) and made another instance."""
    return bool(created_id) and created_id != wanted_id


def check_plan_guards(snapshot_present_after_archive):
    """Never start an instance while a snapshot file is in place: it would reload the graph that was meant to be cleared."""
    if snapshot_present_after_archive:
        raise RuntimeError("hypergraph_snapshot.json is still in place after archiving; refusing to start the instance")


# ---- remote helpers -------------------------------------------------------------------------------------------------

def ssh(host, command, stdin_text=None, check=True, timeout=600):
    p = subprocess.run(["ssh", "-o", "BatchMode=yes", host, command], input=stdin_text, capture_output=True, text=True, timeout=timeout)
    if check and p.returncode != 0:
        raise RuntimeError(f"ssh {host} failed ({p.returncode}): {p.stderr.strip()[:300]}")
    return p


def remote_py(host, script, timeout=600):
    """Run a Python script on the host over stdin; return stdout (text)."""
    return ssh(host, "python3 -", stdin_text=script, timeout=timeout).stdout


def remote_registry(host):
    out = ssh(host, "curl -s -m 10 %s/api/scythe/instances" % ORCH).stdout
    return json.loads(out)


def fetch_remote_file(host, remote_path, local_path):
    """Copy a remote file with its hash computed on the host from the same bytes; refuse a mismatch. Returns (sha256, size)."""
    script = ("import hashlib,sys,os\n"
              "p=os.path.expanduser(%r)\n"
              "d=open(p,'rb').read()\n"
              "sys.stderr.write('SHA '+hashlib.sha256(d).hexdigest()+' '+str(len(d))+'\\n')\n"
              "sys.stdout.buffer.write(d)\n") % remote_path
    with open(local_path, "wb") as fh:
        p = subprocess.run(["ssh", "-o", "BatchMode=yes", host, "python3 -"], input=script.encode(), stdout=fh, stderr=subprocess.PIPE, timeout=1800)
    if p.returncode != 0:
        raise RuntimeError("ssh read failed: " + p.stderr.decode(errors="replace")[:300])
    line = [l for l in p.stderr.decode().splitlines() if l.startswith("SHA ")][-1]
    remote_sha, remote_size = line.split()[1], int(line.split()[2])
    with open(local_path, "rb") as fh:
        local_sha = hashlib.sha256(fh.read()).hexdigest()
    if local_sha != remote_sha or os.path.getsize(local_path) != remote_size:
        raise RuntimeError(f"copy of {remote_path} does not match the host: {local_sha} vs {remote_sha}")
    return local_sha, remote_size


# ---- export ----------------------------------------------------------------------------------------------------------

def fetch_vendor(vendor_dir):
    os.makedirs(vendor_dir, exist_ok=True)
    paths = {}
    for name, url in (("three.min.js", THREE_URL), ("OrbitControls.js", ORBIT_URL)):
        path = os.path.join(vendor_dir, name)
        if not os.path.isfile(path) or os.path.getsize(path) < 1000:
            with urllib.request.urlopen(url, timeout=60) as r, open(path, "wb") as fh:
                shutil.copyfileobj(r, fh)
        paths[name] = path
    return paths


def cmd_export(a):
    iid = check_instance_id(a.instance)
    out = a.out or os.path.join(os.path.expanduser("~/scythe_graph_exports"), "%s_%s" % (datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), iid))
    os.makedirs(out, exist_ok=False)
    snap = os.path.join(out, "snapshot.json")
    remote = f"~/SCYTHE/instances/{iid}/hypergraph_snapshot.json"
    sha, size = fetch_remote_file(a.host, remote, snap)
    d = json.load(open(snap))
    print(f"snapshot copied and checked: {size} bytes, sha256 {sha}, {len(d.get('nodes', []))} nodes, {len(d.get('edges', []))} edges")
    enriched = os.path.join(out, "snapshot_enriched.json")
    r = subprocess.run([sys.executable, os.path.join(HERE, "enrich_snapshot_geo.py"), snap, enriched], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("enrichment failed: " + r.stderr[-300:])
    print("enrichment:", r.stdout.strip())
    vendor = fetch_vendor(a.vendor_dir)
    bundle = os.path.join(out, "session_bundle_%s.html" % iid)
    r = subprocess.run(["node", os.path.join(HERE, "build_session_bundle.js"), enriched, bundle, "--three", vendor["three.min.js"], "--orbit", vendor["OrbitControls.js"],
                        "--session-id", iid, "--city-context"], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError("bundle build failed: " + (r.stderr or r.stdout)[-300:])
    print("bundle:", r.stdout.strip().splitlines()[-1])
    sums = []
    for name in sorted(os.listdir(out)):
        with open(os.path.join(out, name), "rb") as fh:
            sums.append("%s  %s\n" % (sha256_bytes(fh.read()), name))
    open(os.path.join(out, "SHA256SUMS"), "w").write("".join(sums))
    open(os.path.join(out, "README.txt"), "w").write(
        "Export of the live hypergraph of instance %s from %s at %s.\nsnapshot.json is byte-identical to the host's hypergraph_snapshot.json (sha256 %s).\n"
        "All geographic data is INFERRED GeoIP (GEOIP_ESTIMATE): city centroids, never device locations.\n" % (iid, a.host, datetime.datetime.now().isoformat(timespec="seconds"), sha))
    print("export directory:", out)
    return out


# ---- clear -----------------------------------------------------------------------------------------------------------

REMOTE_RESTART = r'''
import json, os, subprocess, sys, time, urllib.request
WANT, PORT, NAME = {want!r}, {port}, {name!r}
home = os.path.expanduser("~"); data_dir = home + "/SCYTHE/instances/" + WANT
def _headers():
    # Creating and renaming an instance needs an administrator session (or the orchestrator's internal token). The session token is read from
    # a mode-600 file on this host so that it never appears on a command line.
    h = {{"Content-Type": "application/json"}}
    f = home + "/.scythe_admin_session"
    if os.path.exists(f):
        h["X-Session-Token"] = open(f).read().strip()
    return h
def call(method, path, body=None):
    req = urllib.request.Request("{orch}" + path, method=method, data=(json.dumps(body).encode() if body is not None else None), headers=_headers())
    return json.load(urllib.request.urlopen(req, timeout=60))
assert not os.path.exists(data_dir + "/hypergraph_snapshot.json"), "snapshot in place: refusing to start"
created = call("POST", "/api/scythe/instances/new", {{"instance_id": WANT, "name": NAME}})
print("orchestrator created", created.get("instance_id"))
if created.get("instance_id") != WANT:
    sid, spid = created["instance_id"], created["pid"]
    argv = [x.decode() for x in open("/proc/%d/cmdline" % spid, "rb").read().split(b"\0")[:-1]]
    env = dict(l.split(b"=", 1) for l in open("/proc/%d/environ" % spid, "rb").read().split(b"\0") if b"=" in l)
    for flag, value in (("--instance-id", WANT), ("--data-dir", data_dir), ("--port", str(PORT))):
        argv[argv.index(flag) + 1] = value
    print("stray stop:", call("DELETE", "/api/scythe/instances/" + sid).get("status"), sid)
    for _ in range(30):
        if not os.path.exists("/proc/%d" % spid): break
        time.sleep(1)
    assert not os.path.exists("/proc/%d" % spid), "stray still running"
    assert not os.path.exists(data_dir + "/hypergraph_snapshot.json"), "snapshot appeared: refusing to start"
    log = open(data_dir + "/api_server.log", "ab")
    p = subprocess.Popen(argv, cwd=home + "/SCYTHE", env={{k.decode(): v.decode() for k, v in env.items()}}, stdout=log, stderr=log, stdin=subprocess.DEVNULL, start_new_session=True)
    print("started", WANT, "pid", p.pid)
    time.sleep(15)
    try:
        print("rename:", call("POST", "/api/scythe/instances/" + WANT + "/rename", {{"name": NAME}}).get("status"))
    except Exception as exc:
        print("rename failed:", exc)
'''


def wait_ready(host, iid, timeout=120):
    end = time.time() + timeout
    while time.time() < end:
        try:
            for i in remote_registry(host).get("instances", []):
                if i.get("id") == iid and i.get("status") in ("ready", "running"):
                    return i
        except Exception:
            pass
        time.sleep(3)
    raise RuntimeError(f"{iid} did not become ready within {timeout}s")


def cmd_clear(a):
    iid = check_instance_id(a.instance)
    reg = remote_registry(a.host)
    inst = [i for i in reg.get("instances", []) if i.get("id") == iid]
    if not inst:
        raise RuntimeError(f"{iid} is not registered with the orchestrator on {a.host}; ids: {registry_ids(reg)}")
    name = a.name or inst[0].get("name") or iid
    port = inst[0].get("port") or 44337
    data_dir = f"~/SCYTHE/instances/{iid}"
    arch = archive_name()
    plan = ["stop %s (%s) through the orchestrator (DELETE /api/scythe/instances/%s)" % (iid, name, iid),
            "move %s/hypergraph_snapshot.json to %s/%s (never deleted)" % (data_dir, data_dir, arch),
            "start %s again under the same id (port %s); it starts with an empty graph" % (iid, port),
            "wait until it is ready, copy the archive here and check its hash"]
    print("plan:\n  " + "\n  ".join(plan))
    if not a.yes:
        print("nothing was changed (add --yes to run the plan)")
        return None
    print(ssh(a.host, "curl -s -m 60 -X DELETE %s/api/scythe/instances/%s" % (ORCH, iid)).stdout.strip())
    stop_script = ("import os,time,hashlib,sys\n"
                   "d=os.path.expanduser(%r)\n"
                   "pid=%r\n"
                   "for _ in range(60):\n"
                   "    if pid is None or not os.path.exists('/proc/%%d'%%pid): break\n"
                   "    time.sleep(1)\n"
                   "assert pid is None or not os.path.exists('/proc/%%d'%%pid), 'instance still running'\n"
                   "src=d+'/hypergraph_snapshot.json'; dst=d+'/'+%r\n"
                   "os.rename(src,dst) if os.path.isfile(src) else sys.exit('no snapshot to archive')\n"
                   "print(hashlib.sha256(open(dst,'rb').read()).hexdigest(), os.path.getsize(dst))\n") % (data_dir, inst[0].get("pid"), arch)
    sha, size = remote_py(a.host, stop_script).split()
    check_plan_guards(ssh(a.host, "test -e %s/hypergraph_snapshot.json && echo yes || echo no" % data_dir).stdout.strip() == "yes")
    print("snapshot archived on the host:", arch, sha, size)
    print(remote_py(a.host, REMOTE_RESTART.format(want=iid, port=int(port), name=name, orch=ORCH), timeout=300))
    info = wait_ready(a.host, iid)
    print("instance ready:", {k: info.get(k) for k in ("id", "name", "port", "status")}, "graph", (info.get("info") or {}).get("node_count"), "nodes")
    out = a.out or os.path.join(os.path.expanduser("~/scythe_graph_exports"), "%s_%s_archive" % (datetime.datetime.now().strftime("%Y%m%d_%H%M%S"), iid))
    os.makedirs(out, exist_ok=True)
    local = os.path.join(out, arch)
    got, _ = fetch_remote_file(a.host, f"{data_dir}/{arch}", local)
    if got != sha:
        raise RuntimeError("archived snapshot copied here does not match the host's hash")
    print("archive copied and verified:", local)
    return out


def cmd_cycle(a):
    cmd_export(a)
    return cmd_clear(a)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=("export", "clear", "cycle"))
    ap.add_argument("--instance", required=True, help="instance id, e.g. scythe-8e8d990d")
    ap.add_argument("--host", default="dedirock", help="ssh host alias (default dedirock)")
    ap.add_argument("--out", help="output directory (default ~/scythe_graph_exports/<time>_<instance>)")
    ap.add_argument("--vendor-dir", default=os.path.expanduser("~/.cache/scythe_bundle_vendor"), help="cache of three@0.125.2 and OrbitControls.js")
    ap.add_argument("--name", help="instance display name to restore (default: the current one)")
    ap.add_argument("--yes", action="store_true", help="really clear (clear and cycle); without it only the plan is printed")
    a = ap.parse_args(argv)
    {"export": cmd_export, "clear": cmd_clear, "cycle": cmd_cycle}[a.command](a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
