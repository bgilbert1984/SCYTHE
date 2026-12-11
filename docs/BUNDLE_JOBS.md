# Hypergraph Bundle V2 export jobs (bounded viewport)

Server-side generation of the offline Hypergraph Bundle V2 from a frozen, bounded capture of the live graph (`bundle_jobs.py`; routes in `scythe_orchestrator.py`).
Slice 8 of the bundle plan: the service. The Regional button, scope selector and v1 fallback are slice 9; full-graph export is slice 10.

## Governance
- Read-only on the graph. The only side effect is the artifact under `SCYTHE_BUNDLE_DIR` (default `bundle_artifacts/` next to the orchestrator).
- Reads the instance with GET only: the bounded graph view (`/api/graphops/selection/graph`) and, **only when `includeInfrastructure` is true**, the Infrastructure Lens.
  That call has the Regional page's own polling side effect (PeeringDB refresh for the graph's ASNs, RIS Live scope update); the capture envelope records it.
- Never starts SDR hardware, probes hosts, or fetches from the network (three.js and OrbitControls must be provisioned in `SCYTHE_BUNDLE_VENDOR_DIR`, default `~/.cache/scythe_bundle_vendor`).
- Operator/receiver location is never embedded (the builder withholds sensor nodes' location and counts them in the manifest).
- The embedded copy omits `metadata.provenance_write` (audit data); the manifest records this and its snapshot hash covers the original entries.
- Every endpoint uses the same authorization as the other graphops routes. Job creation, joins, cancels, cache hits, evictions and rejections are appended to `audit.jsonl`.

## Endpoints
| Method | Path | |
|---|---|---|
| GET | `/api/bundles/cache?revision=R&include_infrastructure=1` | matching artifacts and how current each is |
| POST | `/api/bundles/jobs` `{profile, nodeLimit, edgeLimit, focusId, includeInfrastructure, reuse, revision}` | create or join a job, or answer `cached` (200); `reuse:false` forces a build |
| GET | `/api/bundles/jobs/{id}` | state, stage list, elapsed |
| GET | `/api/bundles/jobs/{id}/events` | server-sent state changes |
| POST | `/api/bundles/jobs/{id}/cancel` | stop a job (kills the build process group) |
| GET | `/api/bundles/artifacts/{id}` | download; the stored bytes are re-hashed first and a mismatch removes the artifact |

Profiles: `viewport` (at most 500 nodes, 1,000 edges). `investigation` and `full` are refused with a plain message in this build.

## Progress
Stages: `capture`, `build`, `verify`, `store`. `percent` is always `null`: only the stage count is real. No fake percentage is reported.

## Cache
Identity = profile, limits, focus, infrastructure option, and a digest of the builder, its libraries, the page template and the vendored libraries. The graph revision is *not* in the
identity: it decides currency. An artifact is `usable` only if the revision supplied by the caller matches **and** it is under 10 minutes old. A different revision is reported as stale,
and is never served silently. No "edges behind" figure is produced: a net count change does not measure how much evidence changed. If the caller gives no revision, nothing is usable.

## Limits
One build at a time (others queue); 300 s wall clock; CPU, file-size and core-dump rlimits; Node heap 2 GiB; 256 MiB per artifact; 8 artifacts / 1 GiB total; 24 h retention.
