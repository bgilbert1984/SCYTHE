# Hub: "from 127.0.0.1" is not "a local client"

nginx runs on the same host and proxies every public request to `127.0.0.1:5001`. The hub sees every public request as loopback. These checks treated loopback as trusted and therefore let the public through without a session:

- `_graphops_directive_authorized()`: all `/api/graphops/*` POSTs that use it (directives, conversation, cloud-full-fidelity, workbench, host-trace, host-liveness, flow-evidence, address-context, rf-observations, rf-tune/propose, rf-antenna/declare, eve/events) and the bundle job routes
- `explain-coverage-cell` and `rf-solver-lineage` (their own loopback checks)
- `_bundle_requester()` (recorded every public requester as `loopback`)
- `POST /api/tak-ml/kserve/infer`: no check at all, and it forwards to the instance with the internal token

Several of these forward to the instance with `X-Internal-Token` (`_proxy_post`), which the instance's Safari gate lets through. Measured with valid bodies on an anonymous client (scratch copy, network off, Safari-mode instance behind it): an antenna declaration was accepted (changing the declared antenna and its declaration hash), an RF tune proposal was recorded in the control audit, Eve events and RF observations were ingested, a bundle job was started.

## Change
`_is_direct_local_request()`: a request is local only if it comes from loopback, carries none of the headers a reverse proxy adds (`X-Forwarded-For`, `X-Real-IP`, `Forwarded`, `X-Forwarded-Host/Proto/Port`, `Via`, `CF-Connecting-IP`, `True-Client-IP`), and names a loopback `Host` (nginx passes the public Host through). A missing Host fails closed. Every location in the repo's and the live nginx config sets `X-Real-IP` and `X-Forwarded-For`, so a public request always fails the second test; the Host test is a second line. All five loopback decisions in the hub now use it (`rg "remote_addr"` finds only the predicate).

Local callers are unchanged: a script, the gRPC server or curl on localhost, talking to `127.0.0.1` directly, still needs no session. Public callers now need a valid session (`Authorization: Bearer`; the TAK-ML route also takes `X-Session-Token`).

`assets/js/shared_auth.js` attaches the stored session to same-origin fetches of `/api/graphops/`, `/api/bundles/`, `/api/tak-ml/` (and the `/scythe/i/<id>/` forms), so the existing pages keep working for a signed-in visitor. It never overrides a header the page set and never sends the token to another origin. **A visitor with no session now gets 401 from these routes**, including the read-only ones the public demo used (directive preview/execute, solver lineage). Which of those should be public is a decision for the public/Safari design, not this change.

## Not changed
- A self-registered account (open registration gives `operator`) still passes the other checks, so it can still propose a tune (proposal only, audited), start bundle jobs and use the read-only analysis routes. Antenna declaration and RF-observation and Eve ingest are administrator-only: see below.
- The hub still forwards with the internal token for any caller that passes the check.
- The instance side has its own loopback-style exemptions (for requests the hub proxies with `/scythe/i/<id>/`); not touched here.
- nginx is unchanged.

## Evidence writes need an administrator
`POST /api/graphops/rf-antenna/declare`, `/api/graphops/rf-observations` and `/api/graphops/eve/events` decide what the system says is attached (the declaration hash keys the signal chain of every RF product), what sensors reported, and what the graph contains. They now accept: a direct local client (the gRPC server's Eve forwarder posts from loopback), the internal token, or an `admin` session (`Authorization: Bearer` or `X-Session-Token`, never the query string). 401 for no, unknown or wrong credentials; 403 for a known session that is not an administrator.

Side effect to know about: the "operator synthetic RF" form in `regional-rf-demo.html` posts to `rf-observations`, so it now needs an administrator session. Narrowing the gate to `observation_origin = EXTERNAL_SENSOR` would keep that form for operators; this change does not.
