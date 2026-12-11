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

Profiles: `viewport` (at most 500 nodes, 1,000 edges) and `investigation`; `full` is refused with a plain message in this build.

### Investigation profile
A subgraph chosen with the Explorer's own criteria: `query` (text, 128 chars), `protocol`, `start`/`end` (epoch seconds, ordered if swapped), `focusId` with `depth` 0-2. At least one narrowing criterion is required, because an investigation with none would be the whole graph in disguise. The service pages `/api/graphops/explorer` (200 nodes / 300 edges per call) up to 1,000 nodes and 1,500 edges, requiring the same graph revision on every page (one retry, then it refuses). Edges whose endpoints did not make it into the node set are dropped and counted. The manifest scope records the criteria, the matched/returned counts, whether the result was truncated at the caps, and whether the Explorer's own scan limits (2,000 nodes / 10,000 edges of the live graph) cut the search short; nothing is presented as complete when it is not. A missing focus entity is an error. `includeInfrastructure` is refused with this profile (the Lens covers the live viewport, not a selection). Authority label: `BOUNDED_EXPLORER_SELECTION`.

## Progress
Stages: `capture`, `build`, `verify`, `store`. `percent` is always `null`: only the stage count is real. No fake percentage is reported.

## Cache
Identity = profile, limits, focus, infrastructure option, and a digest of the builder, its libraries, the page template and the vendored libraries. The graph revision is *not* in the
identity: it decides currency. An artifact is `usable` only if the revision supplied by the caller matches **and** it is under 10 minutes old. A different revision is reported as stale,
and is never served silently. No "edges behind" figure is produced: a net count change does not measure how much evidence changed. If the caller gives no revision, nothing is usable.

## Limits
One build at a time (others queue); 300 s wall clock; CPU, file-size and core-dump rlimits; Node heap 2 GiB; 256 MiB per artifact; 8 artifacts / 1 GiB total; 24 h retention.

## Large graphs (slice 10)
- **Layout:** above 1,500 nodes the builder uses a Barnes-Hut force layout (`scripts/bundle_layout.js`, same constants and clamps as the page's large-graph solver, deterministic) instead of the all-pairs solver. Measured: 10,000 nodes / 178,000 edges lay out in about 6 s; the all-pairs solver is estimated at about 40 min there. Up to 1,500 nodes the page's exact solver is still used, so existing bundles lay out as before. Positions are cached under `layout_cache/` by a digest of topology only (node ids and connected pairs), so changed labels, evidence or times reuse them. The manifest records the algorithm, cache hit and seconds; positions carry no meaning beyond adjacency.
- **Size guard:** the embedded graph is one string in one file, so before any layout work the builder estimates its size (measured ratio 1.02 of the slimmed entries on a 3,000-node / 30,000-edge export) and refuses over `--max-embedded-mb` (default 200) with the estimate. At about 2.2 KB per edge that is roughly 90,000 edges; the whole dedirock graph (178,216 edges) would be about 400 MB and is refused.
- **Slimmer entries:** besides `metadata.provenance_write`, `metadata.provenance` is dropped only when it is identical to it (the live graph stores the same audit block twice); a different one is kept. Counted in the manifest.
- **Level of detail:** the host and edge tables list at most 2,000 rows each and say so; the graph, Explorer and map cover everything.
- **Not in this slice:** the `full` profile stays unavailable in the service. The live graph API serves at most 500 nodes / 1,000 edges, so a full capture needs a new endpoint that returns the whole graph, with its own authorization decision. The builder CLI can already build a large offline snapshot within the size limit.

## Instances and workspaces (slice 11)
- **Instance scope.** A bundle is of one named instance's graph. `instance` (`scythe-xxxxxxxx`) is part of the cache identity. A request that names none is pinned by the orchestrator to the primary instance (the one with the most nodes, the rule every other orchestrator endpoint uses) *by id*, so a cached bundle can never be matched to a different instance than it was built from. The instance must be running or ready.
- **Path-scoped routes.** `/scythe/i/<id>/api/bundles/...` mirrors every `/api/bundles/...` route with the instance fixed by the path (the path wins over a body or query value). A path-scoped request can only see jobs and artifacts built from that instance (404 otherwise). Pages served under `/scythe/i/<id>/` use these, which also keeps Command Ops' fetch rewriting from sending bundle calls to the instance's own API server.
- **Workspaces.** `scythe-web/bundleLauncher.js` gives Command Ops, the Cesium globe and the Mission Hub a BUNDLE button and a small panel (viewport profile, one instance). The Mission Hub has a button per running/ready instance and retargets one shared panel. The Regional page keeps its own panel (investigation profile, Infrastructure Lens). Command Ops and the globe look up the live graph revision with a one-node query so the server can say whether a cached bundle is current; if that lookup fails, currency is reported as unconfirmed and a fresh bundle is generated.
