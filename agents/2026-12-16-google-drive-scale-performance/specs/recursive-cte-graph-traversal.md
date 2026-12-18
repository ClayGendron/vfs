# Recursive CTE graph traversal collapses multi-hop round trips and covers adjacency seeks

A draft, written on 2026-12-16 against `dev` at `2959161` and branch `perf/google-drive-scale-performance` at `b2eb80e`. It is not reviewed, and nothing is built. It addresses the remaining multi-hop latency and statement count of `traverse` measured in [`../results.md`](../results.md).

## The outcome wanted

A depth-3 outbound, depth-2 neighborhood, or bidirectional `meet` traversal for a caller with 1,000 Google-Drive shares runs in 2–3 SQL statements and under 10 ms on both SQLite and Postgres, using index-only adjacency scans with zero per-hop client round trips.

## Builds on

- `perf/google-drive-scale-performance` (`b2eb80e`, open branch): batched frontier expansion and `pinned_join` edge-to-entry probes (`src/vfs/storage/backends/database/traverse.py:177`), which already accelerated `traverse_outbound_d3_gdrive_1000` by 139.0× on Postgres (`5,151.9 → 37.1 ms`) and 5.2× on SQLite (`122.4 → 23.4 ms`).
- [`server-side-visible-set-and-grant-materialization.md`](server-side-visible-set-and-grant-materialization.md) (draft, not built): decision 4 supplies a database-resident visibility join for callers with `> 32` spans, though covering adjacency indexes and recursive CTE expansion deliver large gains independently for both `system` and named callers.

## What the code does today

- `traverse_rows` (`src/vfs/storage/backends/database/traverse.py:177`) runs one Python loop iteration per hop depth: each hop executes a separate SQL round trip to fetch outgoing/incoming edges, joins `vfs_entries` to verify target liveness and visibility, and returns intermediate rows to Python before issuing the next hop.
- On `small` and `medium`, `traverse_outbound_d3_gdrive_1000` executes 7 SQL statements (23.4 ms SQLite / 37.1 ms Postgres on `small`; 52.6 ms / 32.7 ms on `medium`) and `traverse_neighborhood_d2_gdrive_1000` executes 9 SQL statements (27.8 ms / 41.4 ms on `small`).
- The adjacency indexes in `src/vfs/models/rows.py:722-723` are `Index("ix_vfs_edges_fwd", "source_id", "edge_type")` and `Index("ix_vfs_edges_rev", "target_id", "edge_type")`; neither covers the far endpoint (`target_id` / `source_id`) or edge payload (`weight`, `distance`), forcing a heap fetch on `vfs_edges` for every traversed edge.

## The problem

At `AGENTS.md`'s reference deployment (10,000,000 files, 150,000 verb calls/day, 20 calls/s peak) with remote Postgres network latency (0.5–2 ms per round trip), issuing 2–3 SQL round trips per depth level adds 10–30 ms of pure wire stalls and forces heap fetches on `vfs_edges` for every candidate edge — including edges pointing to hidden or deleted entries that are immediately discarded.

## Decisions

1. **Extend the adjacency indexes to cover the far endpoint and scoring columns (`SCHEMA_FORMAT_VERSION` bump).** Replace `ix_vfs_edges_fwd` with `(source_id, edge_type, target_id)` (adding `INCLUDE (id, weight, distance, provenance)` on Postgres) and `ix_vfs_edges_rev` with `(target_id, edge_type, source_id)` (adding `INCLUDE (id, weight, distance, provenance)` on Postgres) so both engines resolve edge endpoints via index-only scans.
2. **Execute bounded-depth `outbound`, `inbound`, and `neighborhood` walks in one `WITH RECURSIVE` statement per direction** (up to `max_depth`), with cycle prevention (`UNION` deduplication on `(node_id)` / depth guard `depth < :max_depth` and `LIMIT :node_cap`) and server-side visibility filtering joined at every recursive step.
3. **Preserve exact hidden-node opacity.** The recursive step joins `vfs_entries` with `deleted_at IS NULL` and the caller's visibility predicate before emitting any neighbor into the next frontier, guaranteeing a traversal never crosses through a hidden intermediate node to discover a visible node beyond it.
4. **Enforce deterministic ordering and node/edge caps inside the CTE** (`max_nodes`, `max_depth`, edge-type filter, and deterministic `(depth, path)` tie-breaking) so results remain bit-for-bit identical to the iterative frontier implementation.
5. **Keep bidirectional `meet` as two bounded CTEs (forward from source, reverse from target) intersected in one statement**, stopping at `ceil(max_depth / 2)` from each side.

## Cost

- **Per verb call (150,000/day)**: statement count drops from `3 + 2 * depth` (7–9 statements) to 2–3 statements regardless of depth (`depth` 1 to 6); wire round trips drop by 60–75%; `vfs_edges` heap visits drop to zero on index-only scans.
- **Per file write / edge write**: two slightly wider B-tree index entries on `vfs_edges` (+16 bytes for the second ULID); negligible write overhead because `fs` mirror edges and link edges already maintain both indexes.
- **Memory and planner bounds**: bounded by `max_depth` and `max_nodes` (`LIMIT`) on both engines; no unbounded recursion or table scan is possible.
- **Locks**: read-only `SELECT`; never waits on writers or rights changes.

## Left as it is

- Edge creation/deletion (`mkedge_rows`, `rmedge_rows`), provenance rules, and reserved `fs` mirror edge semantics (`src/vfs/storage/backends/database/edges.py`) are untouched.
- Graph signal computation (`PageRank`, `Katz`) during `rebuild` (`src/vfs/storage/backends/database/signals.py`) stays in Rust (`crates/vfs-core/src/signals.rs`).

## Tests

- Statement-count tests in `tests/storage/database/test_traverse.py` asserting `traverse` at `depth=1, 2, 3, 4` issues a constant count of `<= 3` SQL statements (independent of `depth`).
- Security leak tests on SQLite and Postgres proving a hidden node at depth 1 blocks discovery of a visible node at depth 2 in both `outbound`, `neighborhood`, and `meet` modes.
- Parity test comparing the recursive CTE against a pure BFS oracle across cyclic graphs, disconnected components, edge-type filters, and `max_nodes` caps.
- `EXPLAIN` plan test confirming index-only scans on `ix_vfs_edges_fwd` / `ix_vfs_edges_rev` on Postgres and covering index seeks on SQLite.

## Scope

In: `src/vfs/models/rows.py` (adjacency index definitions), `src/vfs/storage/backends/database/traverse.py`, and `tests/storage/database/test_traverse.py` + Postgres conformance leg.

Out: graph ranking signals, edge write arbitration, and `vfs_caller_spans` materialization.

## What the docs must say

Update the `traverse` backend docstring and schema index summary to describe the covering adjacency indexes and single-query recursive traversal.

## Not checked

- Whether SQLite's recursive CTE planner preserves `CROSS JOIN` join order inside the recursive term when joining `vfs_edges` to `vfs_entries` under stale `sqlite_stat1`; must be verified with `EXPLAIN QUERY PLAN` under poisoned statistics before landing.
- Postgres recursive CTE work-table memory when `max_nodes` is omitted vs capped.

## Choices to confirm

1. **Inline `INCLUDE` columns on Postgres vs 3-column composite only.** Recommended: `INCLUDE (id, weight, distance, provenance)` on Postgres (pure index-only scan, reversible by dropping/recreating the index) and 3-column composite `(source_id, edge_type, target_id)` on SQLite (SQLite has no `INCLUDE` syntax, and adding the trailing ULID alone eliminates heap fetches on non-weighted traversals).
2. **Fall back to iterative hops on `GENERIC` dialect.** Recommended: yes, keep the iterative frontier path on `GENERIC` (which does not guarantee recursive CTE planner behavior), using recursive CTE only where `profile.name in ("sqlite", "postgresql")`.

## Review

Reviewed twice. [The first review](../reviews/2026-12-16-code-review.md), of `fc2cb009`, found the statement wrong on a dense `meet` and far slower than the walk past one hop; the repair kept it for one hop alone, where it answers the default call. [The second review](../reviews/2026-12-17-code-review-one-hop-traversal.md), of `4e09acba`, found the one-hop statement right and without a leak, and found that on PostgreSQL it reads up to 137 times the walk's blocks on the default call, reads `vfs_entries` whole on versions 17 and later, and that the covering indexes double the write-ahead log of every edge write. It does not land as built. The second review names three answers, and which is taken is not decided: the statement as built, a plain one-hop join in its place, or no single statement and fewer statements in the walk.

## One line

Add covering adjacency indexes on `vfs_edges` and execute bounded multi-hop `traverse` walks inside a single visibility-filtered `WITH RECURSIVE` CTE to cut statement counts and latency across both engines.
