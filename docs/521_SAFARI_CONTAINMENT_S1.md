# Safari delivery experiment, slice S1: does `--safari` keep a public client from changing anything? (2026-12-16)

Part of RFI-01 (the collaborator's "Safari claim": third parties can inspect evidence through a public instance without being able to modify it). PR #123 is only the 2026-09-25 prototype; the gate it described has since landed on main, so this measures **main as it is** (commit `9549ee97`, no server code changed). Harness: `scripts/s521_safari/battery.py` (`run_battery.sh` runs two passes on fresh working directories, network disabled with `unshare -rn`, scratch `HOME`). Same harness hash on both hosts: `battery.py` sha256 `056feefc6394b769…`.

## What is measured
Persisted state (every file under the instance working directory, SQLite files by logical dump) and the read model (normalised bodies of 167 parameterless GET routes) are compared before and after each phase. Fixtures: a read-only corpus stand-in, a derived bundle, an ADS-B replay file; their hashes are checked at the end. Controls: the snapshot detects a deliberate write; idle windows show no change; the same battery with Safari **off** changes state.

## Result (identical on both hosts)
- **HTTP:** 1,032 mutation attempts (every POST/PUT/PATCH/DELETE route x 8 body/header variants, incl. wrong or empty internal token and method-override headers): **1,032 x 403**, no file changed, no read-model route changed, fixtures unchanged. 606 further method/path tricks (TRACE, PROPFIND, odd casing, `//`, trailing slash): all 403 or 404, no change.
- **Safe methods:** a sweep of the 167 clean GET routes changed nothing.
- **Trusted paths:** a valid internal token passes the gate; without it the gate blocks; the ADS-B replay serves exactly the fixture's positioned tracks; an authenticated observer session connects over Socket.IO and receives the snapshot.
- **Control, Safari off (local):** the same 1,032 attempts return 265 x 200 and 5 x 201 and change 13 files and 4 read-model routes, so the detector and the attempts are not blind.

## Findings
1. **A GET route changes persisted state in Safari mode:** `GET /api/rf-hypergraph/generate-test` creates and persists synthetic nodes and hyperedges on every call, and Safari lets any GET through. Nothing in the method-based gate prevents it. (`/api/satellites/refresh` flagged once in three trials, below the threshold of two; unconfirmed.) This is the "application-layer read-only is not immutable substrate" case, found in main.
2. **Six Socket.IO events pass the safari gate** for a connected, authenticated client (observer or operator, the default public role): `heartbeat, join_room, leave_room, list_rooms, subscribe_edges, unsubscribe_edges`. The four gated ones (`create_room, publish_entity, scrub_edges, send_message`) are refused with the safari message. The six did not change persisted files or any GET read model in this run; in-memory effects such as room membership are not measured. (The 4 connect/emit errors per client are in the report.)
3. **Anonymous clients cannot open a Socket.IO connection** (40 of 40 refused; operator manager running). Public live updates over sockets therefore need a session token, and self-registration is itself blocked by the HTTP gate in Safari mode. If "public live updates work" is part of the claim, it needs a design decision (a read-only public token, or a non-socket live path).

## Benchmark between the two hosts (in-process test client, not network latency)
| | local (i5-8250U, 8 threads) | dedirock (i9-14900K VM, 4 vCPU) |
|---|---|---|
| rejected mutation, p50 / p99 | 0.48 / 1.7 ms | 0.14 / 0.24 ms |
| GET (167 routes), p50 / p99 | 0.75 / 21.6 ms | 0.17 / 5.2 ms |
Behaviour (status counts, changed files, socket results, trusted paths) is identical. Python 3.12.13 vs 3.12.14, same commit, separate scratch copies; the live instance on dedirock was not touched.

## Limits
In-process Flask test client: no reverse proxy, no real network stack, no real Socket.IO transport (the `/socket.io` polling POST path is only exercised by the HTTP tricks). Only parameterless GET routes were swept; routes with path parameters were attacked only for mutating methods. State is files and GET read models, not process memory. The harness sessions (observer, operator) are registered in-process: a worst case that the HTTP gate would not let a real public user reach.

## Next (not done)
Slice S2: fix the two findings (a method-independent guard for state-changing GET routes; decide the six socket events and the public live-update path), then the derived RFI-01 evidence bundle served read-only with hashes before and after (trusted replay), and a re-run of this battery as the acceptance test. No server code is changed by this PR.
