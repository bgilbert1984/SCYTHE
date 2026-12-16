# Safari experiment S2, part 2: what can an anonymous client change on the hub?

Measurement only. `scripts/s521_safari/hub_battery.py` is the hub counterpart of `battery.py` (S1/S2): the hub (`scythe_orchestrator.py`) has no Safari mode, and the nginx config forwards `/api/`, `/scythe/` and `/proxy/` to it, so it is part of the public surface.

## Method
- In-process, against a scratch **copy** of the repo (the hub writes its state under its own directory), network off (`unshare -rn`).
- Process starts (`subprocess.Popen/run/call/check_output/check_call`) and signals (`os.kill/killpg`, `os.system`) are recorded and blocked, never executed.
- Three identities per route, method and 8 request-body variants: anonymous, a self-registered observer session, a self-registered operator session. Credentials go in `Authorization: Bearer` and `X-Session-Token`.
- Measured: status codes, file and directory changes (size/mtime; SQLite by logical dump), in-memory registry changes (instances, operators, rooms, shared sessions, threads), blocked process/signal attempts.
- Controls: a snapshot test that detects a deliberate write, a 10 s idle noise floor, and a GET/HEAD side-effect probe over the 32 parameterless GET routes.
- Run: `unshare -rn env PYTHONDONTWRITEBYTECODE=1 python hub_battery.py --repo SCRATCH_COPY --out report.json`.

## Results (91 routes, 73 unsafe route-methods)

| | before #599 (main 020be79e) | after #599 |
|---|---|---|
| anonymous refused every attempt (401/403) | 13 | 17 |
| anonymous reached a handler (any other status) | 60 | 56 |
| anonymous changed files or memory | 2 | 1 |
| anonymous triggered a process start or signal | 1 | 0 |
| observer / operator changed files or memory | 1 / 1 | 0 / 0 |
| GET/HEAD side effects; idle noise | none | none |

Before: `POST /api/scythe/instances/new` reached the spawn code as anonymous, observer and operator in all 8 variants (created `instances/<id>/`, tried to start a child; blocked by the harness). Fixed by #599 (`docs/HUB_INSTANCE_MANAGEMENT_AUTH.md`), also checked on the live hub after deployment (401 for unauthenticated `new`, `register`, `rename`, `DELETE`, including through nginx with the public Host header).

## What this does not show
- **Lower bound.** The request bodies are generic and mostly invalid. A route answering 400 or 503 to an anonymous client with an empty body reached its handler; what it does with a valid body is not measured here.
- **56 route-methods still answer an anonymous client** (after #599). Their names are withheld from the published reports until each has been triaged; the reports list only the instance-management routes and the routes that refuse. The same applies to the "before" report.
- **Known residual state change:** `POST /scythe/i/<id>/api/bundles/jobs/<job>/cancel` creates empty `bundle_artifacts/` directories for an anonymous client (no process, no file content).
- Reachability from the internet was not tested; no request was sent to a live service for the measurement. The nginx files were read, not exercised.
- One scratch copy, one host; the reports are not a statement about the live hub's other state.

Files: `scripts/s521_safari/hub_battery.py`, `results/hub_report_before_599.json`, `results/hub_report_after_599.json`.
