"""Server-side jobs that build the offline Hypergraph Bundle V2 from a frozen, bounded capture of the live graph.

Bundle generation is a read-only evidence operation whose only side effect is the artifact it writes under its own directory. A job:
  * reads the instance through GET endpoints only (the bounded graph view the Regional page already polls and, only when asked for, the Infrastructure
    Lens, whose call has the page's own polling side effect: a PeeringDB refresh and a RIS Live scope update);
  * never starts SDR hardware, probes a host, or writes to the hypergraph;
  * does not include operator or receiver location (the builder withholds sensor nodes' location and counts them in the manifest);
  * runs the Node builder as a child process under CPU, memory, file-size and wall-clock limits, with no network fetch (the vendored three.js and
    OrbitControls must already be on disk).

Cache identity is (profile, limits, focus, infrastructure option, builder version). The graph revision is NOT part of the identity: it decides whether a matching
artifact is current. A matching artifact whose revision differs is reported as stale and is never served silently. No count of "edges behind" is ever reported,
because a net change in counts does not measure how much evidence changed.
"""
import hashlib
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
STAGES = ("capture", "build", "verify", "store")
TERMINAL = ("complete", "failed", "cancelled")
PROFILES = {
    "viewport": "the bounded live view (the Regional page's own query)",
    "investigation": "a bounded subgraph selected with the Explorer's own search (text, protocol, time window, focus and depth)",
}
UNAVAILABLE_PROFILES = {
    "full": "full-graph export is not available in this build (the live graph API serves at most a bounded view; a whole-graph capture needs its own endpoint and authorization decision)",
}
MAX_NODES, MAX_EDGES = 500, 1000
INV_MAX_NODES, INV_MAX_EDGES = 1000, 1500          # investigation caps, gathered in Explorer pages
EXPLORER_NODE_PAGE, EXPLORER_EDGE_PAGE = 200, 300  # the Explorer's own per-call limits
PROTOCOL_RE = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
INSTANCE_RE = re.compile(r"^scythe-[0-9a-f]{8}$")
ID_RE = re.compile(r"^(job|bnd)-[0-9a-f]{12,40}$")


class BundleError(Exception):
    """A plain-language failure that is safe to show to the operator."""


def _read_json(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _write_json(path, value, **kw):
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(value, fh, **kw)


def sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def normalize_params(raw):
    """Validate and normalise a request. Raises BundleError for anything not supported."""
    raw = raw or {}
    profile = str(raw.get("profile", "viewport"))
    if profile in UNAVAILABLE_PROFILES:
        raise BundleError(UNAVAILABLE_PROFILES[profile])
    if profile not in PROFILES:
        raise BundleError("unknown profile %r; available: %s" % (profile[:40], ", ".join(sorted(PROFILES))))
    if profile == "investigation":
        return _normalize_investigation(raw)
    try:
        nodes = int(raw.get("nodeLimit", MAX_NODES))
        edges = int(raw.get("edgeLimit", MAX_EDGES))
    except (TypeError, ValueError):
        raise BundleError("nodeLimit and edgeLimit must be integers")
    if not (1 <= nodes <= MAX_NODES and 1 <= edges <= MAX_EDGES):
        raise BundleError("the viewport profile is bounded to %d nodes and %d edges" % (MAX_NODES, MAX_EDGES))
    return {"profile": profile, "instance": _instance_of(raw), "nodeLimit": nodes, "edgeLimit": edges, "focusId": str(raw.get("focusId") or "")[:256],
            "includeInfrastructure": raw.get("includeInfrastructure") is True}


def _instance_of(raw):
    """Which SCYTHE instance's graph is bundled. Empty means the caller did not say (the orchestrator then pins the actual instance before the job exists,
    so a cached bundle can never be matched to a different instance than the one it was built from)."""
    inst = str(raw.get("instance") or "").strip()
    if inst and not INSTANCE_RE.match(inst):
        raise BundleError("instance must look like scythe-xxxxxxxx")
    return inst


def _epoch(v, name):
    if v in (None, ""):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        raise BundleError("%s must be an epoch timestamp" % name)
    if f != f or f in (float("inf"), float("-inf")) or f < 0:
        raise BundleError("%s must be a finite epoch timestamp" % name)
    return f


def _normalize_investigation(raw):
    """A subgraph is chosen with the Explorer's own criteria. At least one narrowing criterion is required: an investigation with none would be the whole graph in disguise."""
    query = str(raw.get("query") or "").strip()[:200]
    if len(query) > 128:
        raise BundleError("query exceeds 128 characters")
    protocol = str(raw.get("protocol") or "").strip().lower()
    if protocol and not PROTOCOL_RE.match(protocol):
        raise BundleError("protocol is invalid")
    focus = str(raw.get("focusId") or "").strip()[:256]
    try:
        depth = int(raw.get("depth", 1))
    except (TypeError, ValueError):
        raise BundleError("depth must be 0, 1 or 2")
    if not 0 <= depth <= 2:
        raise BundleError("depth must be 0, 1 or 2")
    if not focus:
        depth = 1      # depth only means something with a focus entity; the same selection must not get two cache identities
    start, end = _epoch(raw.get("start"), "start"), _epoch(raw.get("end"), "end")
    if start is not None and end is not None and start > end:
        start, end = end, start
    if raw.get("includeInfrastructure") is True:
        raise BundleError("the Infrastructure Lens covers the live viewport, not an investigation subgraph, so it cannot be combined with this profile")
    if not (query or protocol or focus or start is not None or end is not None):
        raise BundleError("an investigation needs a text query, a protocol, a time window or a focus entity; without one it would be the whole graph (use the viewport profile)")
    return {"profile": "investigation", "instance": _instance_of(raw), "query": query, "protocol": protocol, "focusId": focus, "depth": depth, "start": start, "end": end,
            "includeInfrastructure": False}


def builder_version(repo_dir, vendor_dir=None):
    """Digest of every file that shapes the output: the builder, its libraries, the page template and the vendored libraries."""
    h = hashlib.sha256()
    scripts = os.path.join(repo_dir, "scripts")
    files = ["build_session_bundle.js"] + sorted(f for f in os.listdir(scripts) if f.startswith("bundle_") and f.endswith(".js") and not f.endswith(".test.js"))
    paths = [os.path.join(scripts, f) for f in files] + [os.path.join(repo_dir, "command-ops-visualization.html")]
    for p in paths:
        h.update(os.path.basename(p).encode() + b"\0")
        try:
            h.update(open(p, "rb").read())
        except OSError:
            h.update(b"<missing>")
    if vendor_dir:
        for name in ("three.min.js", "OrbitControls.js"):
            try:
                with open(os.path.join(vendor_dir, name), "rb") as fh:
                    h.update(fh.read())
            except OSError:
                h.update(b"<missing>")
    return h.hexdigest()[:20]


def identity_of(params, version):
    return sha256_bytes(json.dumps({"p": params, "builder": version}, sort_keys=True).encode())[:24]


def run_builder(argv, cwd, timeout, cancel_event, limits):
    """Run the Node builder in its own process group under resource limits; returns (returncode, tail_of_output). Honours cancellation and the wall-clock limit."""
    def prepare():
        import resource
        os.setsid()
        resource.setrlimit(resource.RLIMIT_CPU, (limits["cpu"], limits["cpu"]))
        resource.setrlimit(resource.RLIMIT_FSIZE, (limits["fsize"], limits["fsize"]))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "LANG": "C.UTF-8"}
    proc = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, preexec_fn=prepare)
    started = time.monotonic()
    out = []
    reader = threading.Thread(target=lambda: out.append(proc.stdout.read()), daemon=True)
    reader.start()
    try:
        while proc.poll() is None:
            if cancel_event.is_set():
                _kill(proc)
                raise BundleError("cancelled")
            if time.monotonic() - started > timeout:
                _kill(proc)
                raise BundleError("the build exceeded its %d s limit and was stopped" % timeout)
            time.sleep(0.1)
    finally:
        if proc.poll() is None:
            _kill(proc)
    reader.join(2)
    text = (out[0] if out else b"").decode("utf-8", "replace")
    return proc.returncode, text[-600:]


def _kill(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass
    try:
        proc.wait(5)
    except Exception:
        pass


class BundleJobService:
    """capture must provide graph(params) -> dict and, optionally, sidecar(params) -> (response_text, http_status)."""

    def __init__(self, root, repo_dir=HERE, capture=None, vendor_dir=None, node="node", clock=time.time, runner=run_builder, fresh_seconds=600, retain_seconds=86400,
                 max_artifacts=8, max_total_bytes=1 << 30, max_artifact_bytes=256 << 20, job_timeout=300, max_active=1, node_heap_mb=2048):
        self.root, self.repo, self.capture, self.vendor, self.node, self.clock, self.runner = root, repo_dir, capture, vendor_dir, node, clock, runner
        self.fresh, self.retain, self.max_artifacts, self.max_total, self.max_artifact = fresh_seconds, retain_seconds, max_artifacts, max_total_bytes, max_artifact_bytes
        self.timeout, self.heap = job_timeout, node_heap_mb
        self._lock = threading.RLock()
        self._jobs, self._order, self._events = {}, [], {}
        self._slots = threading.Semaphore(max_active)
        self.version = builder_version(repo_dir, vendor_dir)
        os.makedirs(os.path.join(root, "artifacts"), exist_ok=True)

    # ---- audit ----
    def _audit(self, event, **fields):
        rec = {"t": round(self.clock(), 3), "event": event, **fields}
        try:
            with open(os.path.join(self.root, "audit.jsonl"), "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, sort_keys=True) + "\n")
        except OSError:
            pass

    # ---- artifacts and cache ----
    def _artifact_dir(self, aid):
        if not ID_RE.match(aid or ""):
            raise BundleError("not an artifact id")
        return os.path.join(self.root, "artifacts", aid)

    def artifacts(self):
        out = []
        base = os.path.join(self.root, "artifacts")
        for name in sorted(os.listdir(base)):
            try:
                meta = _read_json(os.path.join(base, name, "meta.json"))
                out.append(meta)
            except (OSError, ValueError):
                continue
        return sorted(out, key=lambda m: m["createdAt"], reverse=True)

    def lookup(self, params, revision=None):
        """Matching artifacts with an honest statement of how current each is. Never counts 'edges behind'."""
        params = normalize_params(params)
        ident = identity_of(params, self.version)
        now = self.clock()
        matches = []
        for m in self.artifacts():
            if m.get("identity") != ident:
                continue
            age = max(0, now - m["createdAt"])
            same = None if revision is None else (m.get("graphRevision") == revision)
            reasons = []
            if same is False:
                reasons.append("the graph revision has changed since this bundle was built")
            if age > self.fresh:
                reasons.append("older than %d min" % (self.fresh // 60))
            matches.append({"artifactId": m["artifactId"], "createdAt": m["createdAt"], "ageSeconds": int(age), "graphRevision": m.get("graphRevision"), "sameRevision": same,
                            "fresh": age <= self.fresh, "usable": same is True and age <= self.fresh, "staleReasons": reasons, "bytes": m["bytes"], "sha256": m["sha256"],
                            "nodes": m.get("nodes"), "edges": m.get("edges"), "includesInfrastructure": m.get("includesInfrastructure", False)})
        return {"identity": ident, "builderVersion": self.version, "params": params, "revisionKnown": revision is not None, "matches": matches}

    def open_artifact(self, aid):
        """(path, meta). Re-verifies the stored bytes against the recorded digest and rejects (and removes) an artifact that fails."""
        d = self._artifact_dir(aid)
        try:
            meta = _read_json(os.path.join(d, "meta.json"))
        except (OSError, ValueError):
            raise BundleError("no such artifact")
        path = os.path.join(d, "bundle.html")
        if not os.path.exists(path) or sha256_file(path) != meta["sha256"]:
            shutil.rmtree(d, ignore_errors=True)
            self._audit("artifact_rejected", artifactId=aid, reason="digest mismatch")
            raise BundleError("the stored bundle failed its digest check and was removed")
        return path, meta

    def _evict(self):
        now = self.clock()
        arts = self.artifacts()
        keep = []
        for m in arts:
            if now - m["createdAt"] > self.retain:
                shutil.rmtree(self._artifact_dir(m["artifactId"]), ignore_errors=True)
                self._audit("artifact_evicted", artifactId=m["artifactId"], reason="retention")
            else:
                keep.append(m)
        total = sum(m["bytes"] + m.get("inputBytes", 0) for m in keep)
        while keep and (len(keep) > self.max_artifacts or total > self.max_total):
            old = keep.pop()
            total -= old["bytes"] + old.get("inputBytes", 0)
            shutil.rmtree(self._artifact_dir(old["artifactId"]), ignore_errors=True)
            self._audit("artifact_evicted", artifactId=old["artifactId"], reason="quota")

    # ---- jobs ----
    def submit(self, raw_params, requester="unknown", reuse=True, revision=None):
        """Create, join or short-circuit. Returns {outcome: cached|joined|started, ...}."""
        params = normalize_params(raw_params)
        ident = identity_of(params, self.version)
        with self._lock:
            if reuse:
                usable = [m for m in self.lookup(params, revision)["matches"] if m["usable"]]
                if usable:
                    self._audit("cache_hit", requester=requester, artifactId=usable[0]["artifactId"])
                    return {"outcome": "cached", "artifact": usable[0]}
            for jid in self._order:
                j = self._jobs[jid]
                if j["identity"] == ident and j["state"] not in TERMINAL:
                    j["joined"] += 1
                    self._audit("job_joined", requester=requester, jobId=jid)
                    return {"outcome": "joined", "job": self._view(j)}
            jid = "job-" + secrets.token_hex(8)
            now = self.clock()
            job = {"jobId": jid, "identity": ident, "params": params, "state": "queued", "stage": None, "stages": [{"name": n, "status": "pending"} for n in STAGES],
                   "createdAt": now, "startedAt": None, "endedAt": None, "error": None, "artifactId": None, "joined": 0, "requester": requester, "graphRevision": None}
            self._jobs[jid] = job
            self._order.append(jid)
            self._events[jid] = threading.Event()
            while len(self._order) > 50:
                old = self._order.pop(0)
                if self._jobs[old]["state"] in TERMINAL:
                    self._jobs.pop(old, None)
                    self._events.pop(old, None)
                else:
                    self._order.insert(0, old)
                    break
            self._audit("job_created", requester=requester, jobId=jid, params=params)
        threading.Thread(target=self._work, args=(jid,), daemon=True, name=jid).start()
        return {"outcome": "started", "job": self.get(jid)}

    def _cancel_flag(self, jid):
        return self._events[jid]

    def get(self, jid):
        with self._lock:
            j = self._jobs.get(jid)
            if not j:
                raise BundleError("no such job")
            return self._view(j)

    def _view(self, j):
        end = j["endedAt"] or self.clock()
        done = sum(1 for s in j["stages"] if s["status"] == "done")
        return {"jobId": j["jobId"], "state": j["state"], "stage": j["stage"], "stages": [dict(s) for s in j["stages"]], "stagesDone": done, "stageCount": len(STAGES),
                "percent": None, "percentNote": "stage count only; no per-stage progress is reported", "elapsedSeconds": round(end - (j["startedAt"] or j["createdAt"]), 1),
                "error": j["error"], "artifactId": j["artifactId"], "params": j["params"], "graphRevision": j["graphRevision"], "joinedRequests": j["joined"]}

    def cancel(self, jid, requester="unknown"):
        with self._lock:
            j = self._jobs.get(jid)
            if not j:
                raise BundleError("no such job")
            if j["state"] in TERMINAL:
                return self._view(j)
            self._events[jid].set()
            self._audit("job_cancel_requested", requester=requester, jobId=jid)
        return self.get(jid)

    def wait(self, jid, timeout=30):
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if self.get(jid)["state"] in TERMINAL:
                break
            time.sleep(0.02)
        return self.get(jid)

    def _stage(self, j, name, status):
        with self._lock:
            for s in j["stages"]:
                if s["name"] == name:
                    s["status"] = status
                    s["at"] = round(self.clock(), 3)
            if status == "running":
                j["stage"] = name

    def _finish(self, j, state, error=None, artifact=None):
        with self._lock:
            j["state"], j["error"], j["endedAt"] = state, error, self.clock()
            if artifact:
                j["artifactId"] = artifact
            j["stage"] = None
        self._audit("job_" + state, jobId=j["jobId"], error=error, artifactId=artifact)

    @staticmethod
    def _scope_text(params, graph):
        if params["profile"] == "investigation":
            sc = graph.get("scope") or {}
            bits = [("text %r" % params["query"]) if params["query"] else "", ("protocol %s" % params["protocol"]) if params["protocol"] else "",
                    ("focus %s depth %d" % (params["focusId"], params["depth"])) if params["focusId"] else "", "time window" if params["start"] is not None or params["end"] is not None else ""]
            note = "; the Explorer scanned only the first %s nodes and %s edges of a larger graph" % ((sc.get("scanLimits") or {}).get("nodeScan"), (sc.get("scanLimits") or {}).get("edgeScan")) if sc.get("scanTruncated") else ""
            return "investigation subgraph (%s): %d nodes, %d edges%s%s" % (", ".join(b for b in bits if b), len(graph["nodes"]), len(graph["edges"]),
                                                                         "; truncated at the caps" if sc.get("truncatedNodes") or sc.get("truncatedEdges") else "", note)
        return "bounded live viewport (%d of up to %d nodes, %d of up to %d edges)" % (len(graph["nodes"]), params["nodeLimit"], len(graph["edges"]), params["edgeLimit"])

    def _work(self, jid):
        j = self._jobs[jid]
        cancel = self._events[jid]
        workdir = os.path.join(self.root, "work", jid)
        self._slots.acquire()
        try:
            if cancel.is_set():
                return self._finish(j, "cancelled")
            with self._lock:
                j["state"], j["startedAt"] = "running", self.clock()
            os.makedirs(workdir, exist_ok=True)
            params = j["params"]
            self._stage(j, "capture", "running")
            if self.capture is None:
                raise BundleError("no graph source is configured")
            graph = self.capture.graph(params)
            if not isinstance(graph, dict) or not isinstance(graph.get("nodes"), list) or not isinstance(graph.get("edges"), list):
                raise BundleError("the graph source returned no graph")
            if not graph["nodes"]:
                raise BundleError("the live graph is empty; nothing to bundle")
            cap_n, cap_e = (INV_MAX_NODES, INV_MAX_EDGES) if params["profile"] == "investigation" else (MAX_NODES, MAX_EDGES)
            if len(graph["nodes"]) > cap_n or len(graph["edges"]) > cap_e:
                raise BundleError("the graph source returned more than the %s bound; refusing" % params["profile"])
            j["graphRevision"] = str(graph.get("graphRevision", "graph-unknown"))
            snap_bytes = json.dumps(graph, sort_keys=True).encode("utf-8")
            snap_path = os.path.join(workdir, "snapshot.json")
            with open(snap_path, "wb") as fh:
                fh.write(snap_bytes)
            sidecar_path, sidecar_sha = None, None
            if params["includeInfrastructure"]:
                got = self.capture.sidecar(params) if hasattr(self.capture, "sidecar") else None
                if not got:
                    raise BundleError("the Infrastructure Lens was requested but is not available")
                sys.path.insert(0, os.path.join(self.repo, "scripts"))
                try:
                    import capture_infrastructure_sidecar as cap
                finally:
                    sys.path.pop(0)
                try:
                    env = cap.build_envelope(got[0], got[1], {"node_limit": params["nodeLimit"], "edge_limit": params["edgeLimit"]}, via="orchestrator job")
                except ValueError as exc:
                    raise BundleError("the Infrastructure Lens response was not usable: %s" % exc)
                sidecar_path = os.path.join(workdir, "infrastructure_sidecar.json")
                _write_json(sidecar_path, env, ensure_ascii=False)
                sidecar_sha = env["acquisition"]["responseSha256"]
            self._stage(j, "capture", "done")
            if cancel.is_set():
                raise BundleError("cancelled")

            self._stage(j, "build", "running")
            if not self.vendor or not all(os.path.exists(os.path.join(self.vendor, n)) for n in ("three.min.js", "OrbitControls.js")):
                raise BundleError("the vendored three.js and OrbitControls are not provisioned on this host (no network fetch is attempted)")
            out_path = os.path.join(workdir, "bundle.html")
            script = os.path.join(self.repo, "scripts", "build_session_bundle.js")
            argv = [self.node, "--max-old-space-size=%d" % self.heap, script, snap_path, out_path, "--three", os.path.join(self.vendor, "three.min.js"),
                    "--orbit", os.path.join(self.vendor, "OrbitControls.js"), "--session-id", jid[:12], "--city-context",
                    "--layout-cache", os.path.join(self.root, "layout_cache")]
            if sidecar_path:
                argv += ["--infrastructure", sidecar_path]
            limits = {"cpu": int(self.timeout) + 30, "fsize": int(self.max_artifact) * 2}
            rc, tail = self.runner(argv, self.repo, self.timeout, cancel, limits)
            if rc != 0:
                raise BundleError("the builder failed: %s" % (tail.strip().splitlines() or ["no output"])[-1][:300])
            if not os.path.exists(out_path):
                raise BundleError("the builder produced no file")
            size = os.path.getsize(out_path)
            if size > self.max_artifact:
                raise BundleError("the bundle is %d bytes, over the %d byte limit" % (size, self.max_artifact))
            self._stage(j, "build", "done")
            if cancel.is_set():
                raise BundleError("cancelled")

            self._stage(j, "verify", "running")
            rc, tail = self.runner([self.node, script, "--verify", out_path], self.repo, 120, cancel, limits)
            if rc != 0:
                raise BundleError("the finished bundle failed verification: %s" % (tail.strip().splitlines() or [""])[-1][:300])
            self._stage(j, "verify", "done")

            self._stage(j, "store", "running")
            digest = sha256_file(out_path)
            aid = "bnd-" + digest[:20]
            d = self._artifact_dir(aid)
            shutil.rmtree(d, ignore_errors=True)
            os.makedirs(d)
            shutil.move(out_path, os.path.join(d, "bundle.html"))
            shutil.move(snap_path, os.path.join(d, "input_graph.json"))
            if sidecar_path:
                shutil.move(sidecar_path, os.path.join(d, "infrastructure_sidecar.json"))
            with open(os.path.join(d, "bundle.html"), encoding="utf-8", errors="replace") as fh:
                html = fh.read()
            m = re.search(r'id="g-manifest">(.*?)</script>', html, re.S)
            manifest = json.loads(m.group(1)) if m else {}
            meta = {"artifactId": aid, "identity": j["identity"], "params": params, "graphRevision": j["graphRevision"], "createdAt": self.clock(), "bytes": size, "sha256": digest,
                    "nodes": len(graph["nodes"]), "edges": len(graph["edges"]), "builderVersion": self.version, "includesInfrastructure": bool(sidecar_path), "sidecarSha256": sidecar_sha,
                    "inputGraphSha256": sha256_bytes(snap_bytes), "inputBytes": len(snap_bytes), "manifestGraphSha256": (manifest.get("embedded") or {}).get("graphSha256"),
                    "jobId": jid, "requester": j["requester"],
                    "scope": self._scope_text(params, graph), "selection": graph.get("scope")}
            _write_json(os.path.join(d, "meta.json"), meta, sort_keys=True)
            self._stage(j, "store", "done")
            self._evict()
            self._finish(j, "complete", artifact=aid)
        except BundleError as exc:
            if str(exc) == "cancelled" or cancel.is_set():
                self._finish(j, "cancelled")
            else:
                self._finish(j, "failed", error=str(exc))
        except Exception as exc:                                    # an unexpected fault is reported without internals
            self._audit("job_fault", jobId=jid, type=type(exc).__name__, detail=str(exc)[:300])
            self._finish(j, "failed", error="the build failed unexpectedly (%s)" % type(exc).__name__)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
            self._slots.release()


class InstanceCapture:
    """Reads the live instance through GET endpoints only. fetch_text(path, timeout) -> (response_text, http_status) or raises."""

    def __init__(self, fetch_text):
        self._fetch = fetch_text

    def _get(self, params, path, timeout):
        """The instance is passed only when the request names one (a fetcher that serves just the primary keeps its two-argument form)."""
        inst = params.get("instance")
        return self._fetch(path, timeout, inst) if inst else self._fetch(path, timeout)

    def graph(self, params):
        if params.get("profile") == "investigation":
            return self._investigation(params)
        from urllib.parse import urlencode
        q = {"node_limit": params["nodeLimit"], "edge_limit": params["edgeLimit"]}
        if params["focusId"]:
            q["focus_id"] = params["focusId"]
        try:
            text, status = self._get(params, "/api/graphops/selection/graph?" + urlencode(q), 60)
        except Exception:
            raise BundleError("the graph instance is unreachable")
        if status != 200:
            raise BundleError("the graph instance answered HTTP %s" % status)
        try:
            return json.loads(text)
        except ValueError:
            raise BundleError("the graph instance returned something that is not JSON")

    def _investigation(self, params):
        """Page through the Explorer (200 nodes and 300 edges per call, same graph revision throughout) up to the investigation caps, then keep only edges whose
        endpoints were all returned. Everything dropped or truncated is counted in `scope`; nothing is invented."""
        from urllib.parse import urlencode

        def call(node_off, edge_off):
            q = {"node_limit": EXPLORER_NODE_PAGE, "edge_limit": EXPLORER_EDGE_PAGE, "node_offset": node_off, "edge_offset": edge_off, "depth": params["depth"]}
            for key, name in (("query", "q"), ("protocol", "protocol"), ("focusId", "focus_id")):
                if params[key]:
                    q[name] = params[key]
            for key in ("start", "end"):
                if params[key] is not None:
                    q[key] = params[key]
            try:
                text, status = self._get(params, "/api/graphops/explorer?" + urlencode(q), 30)
            except Exception:
                raise BundleError("the graph instance is unreachable")
            if status != 200:
                raise BundleError("the graph instance answered HTTP %s" % status)
            try:
                body = json.loads(text)
            except ValueError:
                raise BundleError("the graph instance returned something that is not JSON")
            if body.get("status") != "ok":
                raise BundleError("the Explorer refused the request: %s" % str(body.get("error", body.get("status")))[:200])
            return body

        for attempt in (0, 1):
            nodes, edges, revision, first, n_off, e_off, changed = [], [], None, None, 0, 0, False
            while True:
                body = call(n_off, e_off)
                if first is None:
                    first, revision = body, body.get("graphRevision")
                elif body.get("graphRevision") != revision:
                    changed = True
                    break
                nodes += body.get("nodes", [])
                edges += body.get("edges", [])
                more_n = len(body.get("nodes", [])) == EXPLORER_NODE_PAGE and len(nodes) < INV_MAX_NODES
                more_e = len(body.get("edges", [])) == EXPLORER_EDGE_PAGE and len(edges) < INV_MAX_EDGES
                if not (more_n or more_e):
                    break
                n_off += EXPLORER_NODE_PAGE
                e_off += EXPLORER_EDGE_PAGE
            if not changed:
                break
        if changed:
            raise BundleError("the graph changed while the subgraph was being captured; try again")
        if first.get("focus", {}).get("requested") and not first["focus"].get("found"):
            raise BundleError("the focus entity was not found in the graph")
        matched_n, matched_e = first["counts"]["matchedNodes"], first["counts"]["matchedEdges"]
        nodes, edges = nodes[:INV_MAX_NODES], edges[:INV_MAX_EDGES]
        have = {n["id"] for n in nodes}
        kept = [e for e in edges if e.get("nodes") and all(m in have for m in e["nodes"])]
        scope = {"profile": "investigation", "authority": "BOUNDED_EXPLORER_SELECTION", "query": first.get("query"), "counts": first.get("counts"),
                 "returnedNodes": len(nodes), "returnedEdges": len(kept), "edgesDroppedForMissingEndpoints": len(edges) - len(kept),
                 "truncatedNodes": matched_n > len(nodes), "truncatedEdges": matched_e > len(edges), "caps": {"nodes": INV_MAX_NODES, "edges": INV_MAX_EDGES},
                 "scanTruncated": bool(first.get("scanTruncated")), "scanLimits": first.get("limits"),
                 "boundary": first.get("boundary"), "temporalSemantics": first.get("temporalSemantics")}
        return {"status": "ok", "graphRevision": revision, "capturedAt": first.get("capturedAt"), "bounded": True, "snapshotAuthority": "BOUNDED_EXPLORER_SELECTION",
                "nodes": nodes, "edges": kept, "scope": scope}

    def sidecar(self, params):
        from urllib.parse import urlencode
        q = {"node_limit": params.get("nodeLimit", MAX_NODES), "edge_limit": params.get("edgeLimit", MAX_EDGES)}
        if params["focusId"]:
            q["focus_id"] = params["focusId"]
        try:
            return self._get(params, "/api/graphops/infrastructure/snapshot?" + urlencode(q), 100)
        except Exception:
            raise BundleError("the Infrastructure Lens is unreachable")
