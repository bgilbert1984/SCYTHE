#!/usr/bin/env python3
"""Capture the Infrastructure Lens response of a live SCYTHE instance as an offline sidecar for the session bundle.

The sidecar is the lens's own answer (GET /api/graphops/infrastructure/snapshot on the orchestrator, the same call the Regional page
makes), kept verbatim as the response text it was received as, with the acquisition time, the scope of the request and the SHA-256 of
those exact bytes. The bundle builder (--infrastructure) embeds it unchanged and records its digest in the manifest. It is never
reconstructed from GeoIP, and nothing in it is upgraded: PeeringDB stays SELF-REPORTED, RIS stays COLLECTOR-VANTAGE control-plane
evidence, ASN ownership stays INFERRED.

Side effect on the host, same as the live page's own polling: the call makes the instance refresh its PeeringDB view for the ASNs in
its graph and update its RIS Live collector scope. The instance's address and credentials are not recorded in the sidecar.

    python scripts/capture_infrastructure_sidecar.py --ssh dedirock --out sidecar.json [--focus-id ID] [--since T --until T]
"""
import argparse
import datetime
import hashlib
import json
import shlex
import subprocess
import sys

SCHEMA = "scythe.infrastructure-sidecar.v1"
ENDPOINT = "/api/graphops/infrastructure/snapshot"
DEFAULT_BASE = "http://127.0.0.1:5001"


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def build_query(node_limit=500, edge_limit=1000, focus_id="", since=None, until=None):
    q = {"node_limit": int(node_limit), "edge_limit": int(edge_limit)}
    if focus_id:
        q["focus_id"] = str(focus_id)[:256]
    if since is not None and until is not None:
        if not (until > since and until - since <= 604800):
            raise ValueError("since/until must be increasing and at most 7 days apart")
        q["since"], q["until"] = since, until
    return q


def build_envelope(response_text, http_status, query, fetched_at=None, via="orchestrator proxy"):
    """Wrap the exact response text. Raises on anything that is not a successful, parseable lens response."""
    if http_status != 200:
        raise ValueError("the lens answered HTTP %s; nothing was captured" % http_status)
    body = json.loads(response_text)
    if not isinstance(body, dict) or body.get("schemaVersion") != "graphops.infrastructure.v1":
        raise ValueError("not an infrastructure lens response (schemaVersion %r)" % (body.get("schemaVersion") if isinstance(body, dict) else None))
    if body.get("status") not in ("ok", "empty"):
        raise ValueError("lens status %r; nothing was captured" % body.get("status"))
    fetched_at = fetched_at or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {
        "schema": SCHEMA,
        "acquisition": {
            "fetchedAtUtc": fetched_at,
            "endpoint": ENDPOINT,
            "via": via,
            "query": query,
            "httpStatus": http_status,
            "responseBytes": len(response_text.encode("utf-8")),
            "responseSha256": sha256_text(response_text),
            "hostSideEffect": "the call refreshed the instance's PeeringDB view for the ASNs in its graph and updated its RIS Live collector scope",
        },
        "lens": {"graphRevision": body.get("graphRevision"), "capturedAt": body.get("capturedAt"), "status": body.get("status"),
                 "sourceFreshness": body.get("sourceFreshness")},
        "responseText": response_text,
    }


def validate_envelope(env):
    """Return a list of problems (empty when the envelope is intact)."""
    problems = []
    if not isinstance(env, dict) or env.get("schema") != SCHEMA:
        return ["schema is not " + SCHEMA]
    acq, text = env.get("acquisition") or {}, env.get("responseText")
    if not isinstance(text, str):
        return ["responseText missing"]
    if sha256_text(text) != acq.get("responseSha256"):
        problems.append("responseText does not match acquisition.responseSha256")
    if len(text.encode("utf-8")) != acq.get("responseBytes"):
        problems.append("responseBytes mismatch")
    try:
        body = json.loads(text)
        if body.get("schemaVersion") != "graphops.infrastructure.v1":
            problems.append("response is not graphops.infrastructure.v1")
    except ValueError as exc:
        problems.append("responseText is not JSON: %s" % exc)
    return problems


def fetch_via_ssh(host, base, query, timeout=100):
    from urllib.parse import urlencode
    url = "%s%s?%s" % (base, ENDPOINT, urlencode(query))
    cmd = "curl -s -m %d -w '\\n%%{http_code}' %s" % (timeout, shlex.quote(url))
    out = subprocess.run(["ssh", "-o", "ConnectTimeout=20", host, cmd], capture_output=True, text=True, timeout=timeout + 40)
    if out.returncode != 0:
        raise RuntimeError("ssh/curl failed (%s): %s" % (out.returncode, out.stderr.strip()[:200]))
    text, _, code = out.stdout.rpartition("\n")
    return text, int(code or 0)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--ssh", required=True, help="host that can reach the orchestrator on 127.0.0.1")
    ap.add_argument("--base", default=DEFAULT_BASE)
    ap.add_argument("--out", required=True)
    ap.add_argument("--focus-id", default="")
    ap.add_argument("--since", type=float)
    ap.add_argument("--until", type=float)
    a = ap.parse_args(argv)
    query = build_query(focus_id=a.focus_id, since=a.since, until=a.until)
    text, code = fetch_via_ssh(a.ssh, a.base, query)
    env = build_envelope(text, code, query)
    problems = validate_envelope(env)
    if problems:
        print("refusing to write: " + "; ".join(problems), file=sys.stderr)
        return 1
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(env, f, ensure_ascii=False)
    print("wrote %s: %d bytes of lens response, revision %s, sha256 %s" % (a.out, env["acquisition"]["responseBytes"], env["lens"]["graphRevision"], env["acquisition"]["responseSha256"][:16]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
