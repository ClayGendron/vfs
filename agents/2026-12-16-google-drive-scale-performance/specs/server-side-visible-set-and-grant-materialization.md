# Server-side grant materialization keeps multi-share visibility sub-10 ms at enterprise scale

A draft, written on 2026-12-16 against `dev` at `2959161` and branch `perf/google-drive-scale-performance` at `b2eb80e`. It is not reviewed, and nothing is built. It addresses the remaining 1,000-share rights, `ls`, `glob`, `read`, `write`, and cache-thrash ceilings measured in [`../results.md`](../results.md).

Superseded on 2026-12-17 by [`grants-read-through-the-closure.md`](grants-read-through-the-closure.md) for everything this spec stores per caller: the span, road and state tables, the background writer and its queue, the sweep, the stamp bit and the threshold. The principal closure table and the folded cold resolution described here stay. The text below is kept as the record of what was built on this branch up to `31f974fd`.

## The outcome wanted

A caller holding 1,000 single-file and directory shares lists `/users`, globs `/users/*`, resolves cold rights, and executes high-churn multi-tenant bursts across 2,500+ principals in single-digit milliseconds without re-sending 1,000 path ranges over the wire on every verb call or scanning every grant table on a cache miss.

## Builds on

- `perf/google-drive-scale-performance` (`b2eb80e`, open branch): batched single-statement `visible_span_entries` (`src/vfs/storage/backends/database/ranges.py:124`), `RightsCache` LRU sizing (`src/vfs/storage/backends/database/rights.py:362`), and coalesced principal revision checks (`src/vfs/storage/backends/database/rights.py:464`).
- `src/vfs/models/rows.py:151` (`SCHEMA_FORMAT_VERSION = 41`).

## Terms

- **Principal closure**: the transitive set of principals (the caller plus every ancestor group) whose grants apply to one caller, versioned by a single monotonic revision.
- **Grant span table**: a database-resident table (or per-principal materialized index) mapping `(principal_id, grant_revision)` to normalized disjoint visibility spans and posture-narrowing holes (regions narrowed by `none` posture, sealed `/tmp` regions, or in-flight relabels) so SQL joins read server-side rows instead of client-bound JSON/array literals.
- **Road ancestor**: a non-readable directory that must appear as a traversal stub because at least one descendant holds an explicit share.

## What the code does today

- `resolve_authority` (`src/vfs/storage/backends/database/rights.py:464`) executes 8 SQL statements on a cold miss (`rights_cold_resolve_gdrive_1000`: 23.6 ms SQLite / 28.0 ms Postgres) to load memberships, grants, postures, and revisions, then compiles Python `Pieces` spans.
- `RightsCache` (`src/vfs/storage/backends/database/rights.py:362`) is process-local; across 1,250 active principals (`rights_cache_thrash_1250_users`) each cold miss pays 2 SQL statements (2,500 total, ~5 s) and drops all cached state across worker processes.
- `visible_span_entries` (`src/vfs/storage/backends/database/ranges.py:124`) binds the caller's full set of 800 point paths and 200 open ranges as JSON (`json_each`) or Postgres `ARRAY`/`unnest` parameters on every read verb (`rights_ls_users_gdrive_1000`: 89 ms SQLite / 112.5 ms Postgres; `glob_users_root_gdrive_1000`: 86.9 ms / 104.1 ms).
- Computing road directories under `/users` inspects 2,500 direct child rows plus ancestor probes for all 1,000 shares on every call.

## The problem

At `AGENTS.md`'s reference deployment (10,000,000 files, 1,000,000 directories, 1,000+ callers, 150,000 verb calls/day, 20 calls/s peak), sending 1,000–5,000 grant spans per verb call over the database wire costs ~60–250 KB of bind payload per query and forces SQLite and Postgres to re-parse and re-hash the same span list on every call. Furthermore, a multi-worker web/MCP deployment cannot share an in-process `RightsCache`, multiplying cold resolutions proportionally to worker count.

## Decisions

1. **Bump `SCHEMA_FORMAT_VERSION` from 41 to 42** to introduce two additive server-side tables: `vfs_principal_closure (member_id, ancestor_id)` maintained synchronously on membership writes, and `vfs_caller_spans (principal_id, grant_revision, kind, lo, hi, level)` lazily materialized per caller on first use at a given `grant_revision`.
2. **Keep reads strictly lock-free against rights changes.** `vfs_caller_spans` rows are keyed by `(principal_id, grant_revision)` and inserted with `ON CONFLICT DO NOTHING`; stale revisions are swept asynchronously during `refresh`/`rebuild`, never deleted under a lock that blocks concurrent readers.
3. **Add a precomputed road-parent index on `vfs_caller_spans`** storing `(principal_id, grant_revision, parent_path, child_name)` for road stubs exposed by grants, so `ls /users` and `glob /users/*` join an indexed range on `parent_path = '/users'` rather than re-extracting ancestors from 1,000 grant paths in Python and probing `vfs_entries`.
4. **Replace client-bound span arrays with an indexed join against `vfs_caller_spans`** when `len(points) + len(opens) > 32`; callers with `<= 32` spans keep the existing inline predicate to avoid extra catalog rows for simple mounts.
5. **Fold cold principal resolution into 2 SQL statements** (one `vfs_meta.grant_revision` + `vfs_principal_closure` check, one span probe) on both SQLite and Postgres, eliminating per-process cache cold starts across horizontally scaled workers.

## Cost

- **Per verb call (150,000/day, 20/s peak)**: zero client-side JSON/array serialization of 1,000+ grant paths; `ls /users` and `glob /users/*` read only visible children + road stubs via PK seek `(principal_id, grant_revision, parent_path)` (O(visible children), ~1–5 ms).
- **Per rights change (a few/day)**: increments `grant_revision` and inserts `vfs_principal_closure` delta rows in one commit-length transaction; existing readers finish on their snapshot without waiting.
- **Storage footprint**: 2,500 callers × 1,000 spans × ~120 B ≈ 300 MB across the entire 10M-file enterprise corpus (under 0.01% of 3–7 TB body storage), bounded to the active `grant_revision` plus one retiring revision.
- **Locks**: no table locks; `ON CONFLICT DO NOTHING` insert into `vfs_caller_spans` never blocks concurrent reads or writes on `vfs_entries`.

## Left as it is

- Effective permission resolution semantics (`src/vfs/storage/grants.py:751`), grant precedence, posture narrowing, and sealed-region rules are unchanged; `vfs_caller_spans` is a pure materialized projection of the existing `RightsView`.
- Inline predicates for callers with `<= 32` spans stay untouched so single-user and small-share mounts pay zero materialization overhead.

## Tests

- Operation-count test in `tests/storage/database/test_rights.py` proving a 1,000-share caller issues `<= 3` SQL statements and `< 1 KB` bind bytes on warm `ls /users` and `glob /users/*`, independent of share count (50 vs 250 vs 1,000).
- Conformance leak tests across SQLite and Postgres (`tests/storage/test_conformance.py`) verifying grant revocation, posture narrowing (`none`), and group-membership removal immediately invalidate the previous `(principal_id, grant_revision)` without exposing hidden rows or road stubs.
- Concurrency test on Postgres proving readers complete without waiting while a rights mutation commits and advances `grant_revision`.

## Scope

In: `src/vfs/models/rows.py`, `src/vfs/storage/backends/database/rights.py`, `src/vfs/storage/backends/database/ranges.py`, `src/vfs/storage/backends/database/listings.py`, `src/vfs/storage/backends/database/maintenance.py`, and corresponding unit and Postgres conformance tests.

Out: graph traversal SQL (`recursive-cte-graph-traversal.md`), lexical/vector search ordinals (`path-ordered-chunk-ordinals-for-search.md`), and external identity provider sync.

## What the docs must say

Update the storage schema notes and `RightsCache` architecture description to document `vfs_principal_closure`, `vfs_caller_spans`, and the `SCHEMA_FORMAT_VERSION` bump.

## Not checked

- Exact `EXPLAIN (ANALYZE, BUFFERS)` plan stability on Postgres 15–19 when joining `vfs_caller_spans` against a 10,000,000-row `vfs_entries` table under skewed directory fan-out.
- Whether `vfs_caller_spans` should partition by `grant_revision` or rely on primary-key prefix pruning plus `VACUUM`.

## Choices to confirm

1. **Lazy per-caller materialization vs eager materialization on grant mutation.** Recommended: lazy on first verb call at a new `grant_revision` (reversible and keeps grant writes O(1) even for a group with 2,500 members). Eager materialization would shift cost onto group edits.
2. **Materialization threshold (`32` spans).** Recommended: `32` spans, measured against Postgres and SQLite plan cutovers before finalizing.

## One line

Materialize principal closures, normalized grant spans, and road stubs per `(principal_id, grant_revision)` inside the database so multi-share visibility joins server-side indexes in single-digit milliseconds without re-binding grant lists per call.
