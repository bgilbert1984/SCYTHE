# Hub instance management: who may call it

`scythe_orchestrator.py` creates, renames, terminates and registers SCYTHE instances. These routes start processes, send signals and decide where `/scythe/i/<id>/` forwards to (`127.0.0.1:<registered port>`), and `GET /api/scythe/instances` publishes ids, ports and pids. Until this change none of them checked who was calling.

| route | now needs |
|---|---|
| `POST /api/scythe/instances/new` | internal token **or** an administrator session |
| `POST /api/scythe/instances/<id>/rename` | internal token or administrator session |
| `DELETE /api/scythe/instances/<id>` | internal token or administrator session |
| `POST /api/scythe/instances/register` | internal token |

A session is read from `X-Session-Token` or `Authorization: Bearer`, never from the query string. Only the `admin` role counts: `/api/operator/register` is open and gives new accounts the `operator` role, so an operator session is not enough. Refusals are 401 with no credentials and 403 with insufficient ones.

## Callers changed
- The orchestrator's own first-instance bootstrap and its gRPC server (already did) send `X-Internal-Token`.
- Instances send `X-Internal-Token` on registration, readiness and the 5-second heartbeat, when started with `--internal-token` (the orchestrator always does).
- `rf_scythe_home.html` "Launch Instance" sends the browser session; it now works for administrators only.
- `scripts/dedirock_graph_cycle.py` (clear/restart) reads an administrator session token from `~/.scythe_admin_session` (mode 600) on the host and sends it. Without the file the call is refused with 401.

## Rollout
Children started before this change heartbeat to `register` without a token and are refused once the new hub runs; a hub restart empties the in-memory registry, so such a child would not reappear until it is restarted. For the window, start the hub with `SCYTHE_REGISTER_ALLOW_LOOPBACK_LEGACY=1`: registration is then also accepted from a request that arrives on loopback **and** carries no proxy header (`X-Forwarded-For`, `X-Real-IP`, `Forwarded`, ...), so nothing that came through nginx. Unset it after the children have restarted. It is off by default.

## Not covered here
Other hub routes answer without a session (for example several `/api/graphops/*` POSTs, which return 400/503 to an anonymous client with an empty body); what they do with a valid body is not established by this change. Nothing here changes nginx.
