# Safari S2 (part 1): HTTP and Socket.IO fixes for the findings of S1 (2026-12-17)

Fixes the three findings of `docs/521_SAFARI_CONTAINMENT_S1.md`. The gRPC read-only service and the evidence-bundle replay are later parts of S2; nothing here deploys anything.

## Changes in `rf_scythe_api_server.py`
1. **State-changing GET routes are refused in Safari mode**, by URL rule and for HEAD as well as GET (HEAD runs the same handler), unless the request carries the internal token: `/api/rf-hypergraph/generate-test` (persists synthetic nodes), `/api/network-hypergraph/quick-scan` (nmap sweep plus store reset; also needs a session), `/api/satellites/refresh` (background Celestrak fetch that rewrites the satellite database), `/api/collection/tasks/<task_id>/capture-command` and `/api/collection/capture-commands` (emit capture intents). Each was read first.
2. **`join_room` and `leave_room` are gated** like `create_room`: they change shared room membership.
3. **`list_rooms` ignores `include_private` in Safari mode.**
4. Left open on purpose, now an explicit reviewed list: `heartbeat` (the caller's own session), `list_rooms` (a read), `subscribe_edges` / `unsubscribe_edges` (live edge streams, which is what a public viewer needs).

## Tests (`test_scythe_safari_gate.py`, picked up by CI's `test_scythe_*.py` glob)
10 tests, 7 s: the five routes answer 403 in Safari mode for GET, HEAD and a wrong token without running their handler (handlers are stubbed, so no Celestrak or nmap is touched); the internal token and Safari-off still reach the handler; ordinary reads still work; Socket.IO events are classified (a new event fails the test until gated or listed as reviewed-open); a GET route with an action-like name must be in the deny set or the reviewed read-only list. Run against main's unfixed server, 3 fail and 1 errors.

## Acceptance: the S1 battery rerun on both hosts (same harness, `battery.py` sha256 `4710c156a4df4ff1…`)
Probe now uses 3 x GET and 3 x HEAD per route. On local and on dedirock: **0 findings**. 1,032 mutating attempts all 403, 606 tricks all 403/404, 168 GET routes swept, no persisted-state or read-model change in any phase, idle windows clean, fixtures unchanged; socket events: `create_room, join_room, leave_room, publish_entity, scrub_edges, send_message` answer with the Safari error for observer and operator sessions, the four reviewed-open ones do not and change nothing; trusted paths unchanged (valid token passes, ADS-B replay equals the fixture, observer session connects and receives the snapshot). Results: `scripts/s521_safari/results/s2_*.json`.
The dedirock run used a separate scratch copy of the same commit without `assets/` and `game/`, network off; the live instance was not touched, and the copy was deleted afterwards.

## Limits
- The "anonymous" socket rows of the report are meaningless (anonymous clients cannot connect; the findings logic skips them).
- Only the instance server was tested. Most of `regional-rf-demo.html` talks to the hub (orchestrator), which has no Safari gate and was not measured; extending the battery to it is the next part.
- State is files and GET read models, not process memory; `heartbeat`, `subscribe_edges` and `list_rooms` may have in-memory effects that are not measured.
- An unreviewed GET route that changes state is caught by the battery's probe or by the test's name heuristic only if it has an action-like name; the probe is the backstop.
