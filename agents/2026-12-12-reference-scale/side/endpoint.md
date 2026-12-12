# A correct drift report can still cause a bad repair

**EXECUTED** · In [the race](endpoint_race.jsonl), a successful rebuild can insert a filesystem edge to a destroyed parent. This required one deliberately missing mirror row and a concurrent purge. The experiment does not show corruption starting from an intact mirror.

## How the stale addition happens

**READ** · [The collector](../../../src/vfs/storage/backends/database/edges.py#L295) treats a tombstone as an existing endpoint. A deleted child can keep its original parent id when that parent is destroyed. The child then needs no filesystem edge until restore. [Collection and application](../../../src/vfs/storage/backends/database/maintenance.py#L701) run in separate transactions. [Repair](../../../src/vfs/storage/backends/database/edges.py#L343) checks that the child exists and still names the same parent. An insertion depends also on that parent still existing.

**EXECUTED** · [The harness](endpoint_race.py) writes `/d/x.txt`, deletes the file and then deletes `/d` separately. It removes just the file's filesystem edge by SQL. It calls public `rebuild` with a scheduling hook immediately after the real collection. The intervening verb destroys `/.vfs/trash/d` on another connection. The child remains deleted under the same parent id. The control leaves the parent present. A second public rebuild always runs without hooks.

**EXECUTED** · The two scratch variants first read both entry ids in sorted order in the repair transaction. They skip the single proposed addition if the child no longer points at that existing parent. They then call the production repair, which retains its own child guard. PostgreSQL uses either `FOR UPDATE NOWAIT` or `FOR KEY SHARE NOWAIT`. SQLite already has the writer slot. The following are counts for one run of each case per engine.

| Parent | Guard | First repair warnings | Incoming edges after commit | Dangling edges | Warnings at next rebuild |
|---|---|---:|---:|---:|---:|
| Present | Each of the three | 1 | 1 | 0 | 0 |
| Destroyed | Current | 1 | 1 | 1 | 1 |
| Destroyed | Both endpoints, either variant | 0 | 0 | 0 | 0 |

**EXECUTED** · After the last repair statement and before commit, a second connection reads the child’s parent id. In the parent-present cases, two separate probes try the locks a parent deletion or a non-key update would need. PostgreSQL probes use `FOR UPDATE NOWAIT` and `FOR NO KEY UPDATE NOWAIT`, counting SQLSTATE `55P03`. SQLite probes try `BEGIN IMMEDIATE` with zero busy timeout, counting `SQLITE_BUSY`. Probe transactions roll back. These are conflicts at a forced overlap, separate from the frequency of waits in ordinary operation.

**EXECUTED** · The race reproduced on PostgreSQL 15.20, 16.16, 17.12, 18.7, 19.0 and SQLite 3.46.1. All 36 plain reads completed with the expected parent id. The guarded arms add one query for the pair. The lock probes count conflicts among attempts with the parent still present.

| Engine | Guard | Parent deletion conflicts | Non-key update conflicts |
|---|---|---:|---:|
| PostgreSQL | Current | 0/5 | 0/5 |
| PostgreSQL | Exclusive | 5/5 | 5/5 |
| PostgreSQL | Key share | 5/5 | 0/5 |
| SQLite | All three | 3/3 | 3/3 |

**EXECUTED** · Each PostgreSQL major used an isolated schema through a local Unix socket. The four extra majors ran one at a time with TCP listeners disabled, 64 MB shared buffers and JIT off. The [store helper](../reads/stores.py) disables parallel gather workers. SQLite used a temporary file. The probes measure a single SQL reader and lock requests, with no claim about concurrent end-to-end verb latency.

**INFERRED** · A missing mirror should be added only after rechecking the child, its current parent and the continued absence of the correct edge. A parent key-share lock can prevent a competing delete through commit while allowing a non-key update. A failed try-lock should roll back and defer that repair. The child lock and SQLite writer slot can still serialize writers. The spike covers one missing addition only. A general implementation must check wrong-row deletions independently, handle an intervening restore, and group repairs into short transactions with a durable retry record.

## Comparing the whole drift set

**EXECUTED** · [The audit](endpoint.py) uses actual mount tables and existing indexes. It checks the multiset of actions, including entry ids, path or parent guards and bad edge row ids, against the shipping [path](../../../src/vfs/storage/backends/database/segments.py#L169), [edge](../../../src/vfs/storage/backends/database/edges.py#L295) and [flag](../../../src/vfs/storage/backends/database/flags.py#L38) collectors. Three keyset scans run in independent page transactions.

1. **EXECUTED** · Visit entries in surrogate row order, including tombstones. Check directory flags and ask whether the stored parent exists and its exact filesystem triple is absent. Generate the distinct, case-sensitive ancestor names with production `path_segments`. Submit expected pairs in bounded `VALUES` groups and return missing postings.
2. **EXECUTED** · Walk the segment primary key `(segment, entry_id)`, fetching the authoritative path by id. Emit an orphan if absent and an excess term if the path no longer contains that ancestor. This stream advances without grouping all postings for a corrupt id in memory.
3. **EXECUTED** · Walk edge row ids. Test source and target existence for every type. Report a dangling edge once even if both endpoints are gone. Only a non-dangling filesystem edge is compared with the child's current parent, including the root's null parent.

**EXECUTED** · The [records](endpoint.jsonl) include a complete VFS lifecycle on PostgreSQL 17.12 and SQLite 3.46.1. Real writes, authored links, a Markdown-extracted link, repeated and Unicode path components, a deleted subtree and a separately deleted child with a destroyed parent gave zero drift. The scratch fixture then introduced 35 actions. All variants agreed with the production collectors, on both engines, down to the guards. A production rebuild repaired the drift. The next comparisons found none, both before and after recreating the parent and restoring the deleted entries.

| Missing terms | Extra terms | Orphan terms | Directory flags | Missing filesystem edges | Wrong filesystem edges | Dangling edges |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 2 | 20 | 1 | 3 | 2 | 5 |

**EXECUTED** · Orphan terms use the smallest and largest binary ULIDs, with 19 postings on one id and pages of three. The damaged lifecycle fixture took 24 SELECT or WITH requests across 21 transactions. The 10 entry, 27 posting and 15 edge rows included a filesystem edge pointing to root, a missing edge on a deleted child with a deleted parent, and dangling references with a missing source, target or both. One misplaced edge can require two actions.

## High degree and query plans

**EXECUTED** · A separate fixture starts with a real file at `/r/a/b/c/d/hub.txt`. Its extra leaves share that parent. They are bulk inserted into the same production entry, segment and edge tables, with one reference to and one from the hub for every new leaf. They have no bodies or histories. The fixture corrupts ten individual actions and runs ANALYZE. Both engines use 256-row pages. Each missing-row test uses either `NOT EXISTS` or a correlated scalar projection of a non-null key with `LIMIT 1` and a null test. The cached variant reuses the full-page scalar query's compiled SQLAlchemy statement with new bound values.

**EXECUTED** · Query counts include page-end probes and expected-term queries. Transaction boundaries, setup, counters and the reference run are separate. PostgreSQL visits sum sequential tuples and index entries read across the three tables in a fresh schema, differencing statistics after `pg_stat_force_next_flush()`. SQLite counts `SQLITE_SCANSTAT_NVISIT` via [the scan hook](../index/visits.c). Neither counts pages or physical reads. Compare visits within each engine. Clocks include collecting and spilling prototype actions to a temporary file, excluding the subsequent test comparison. The reference clock includes normalizing its findings. The reference runs first, then the three variants in fixed order on a shared host.

**EXECUTED** · Each query returned at most 256 rows. The maximum bind count was 513 on PostgreSQL and 514 on SQLite. Across the three sizes, all variants on both engines took respectively 21, 59 and 553 queries. These include 6, 20 and 196 expected-term queries in 15, 39 and 357 page transactions. The cached variant reused its compiled query 3, 17 and 193 times.

| Engine | Extra leaves | Reference visits | NOT EXISTS visits | Scalar visits | Cached visits |
|---|---:|---:|---:|---:|---:|
| PostgreSQL | 257 | 2,873 | 15,925 | 7,288 | 7,286 |
| PostgreSQL | 1,000 | 10,045 | 155,638 | 28,090 | 28,089 |
| PostgreSQL | 10,000 | 100,045 | 3,442,653 | 380,509 | 380,509 |
| SQLite | 257 | 2,609 | 8,591 | 8,591 | 8,591 |
| SQLite | 1,000 | 10,039 | 33,124 | 33,124 | 33,124 |
| SQLite | 10,000 | 100,039 | 330,300 | 330,300 | 330,300 |

**EXECUTED** · Observed seconds per detection run, including driver overhead. These are single observations. The compilation comparison includes the cost of constructing parameters.

| Engine | Extra leaves | Reference | NOT EXISTS | Scalar | Cached |
|---|---:|---:|---:|---:|---:|
| PostgreSQL | 257 | 0.061 | 0.141 | 0.157 | 0.091 |
| PostgreSQL | 1,000 | 0.344 | 1.310 | 0.882 | 0.413 |
| PostgreSQL | 10,000 | 2.782 | 9.462 | 6.491 | 2.718 |
| SQLite | 257 | 0.054 | 0.118 | 0.140 | 0.047 |
| SQLite | 1,000 | 0.146 | 0.325 | 0.291 | 0.170 |
| SQLite | 10,000 | 1.673 | 3.382 | 3.218 | 1.976 |

**EXECUTED** · The first page of each SQL shape was also replayed separately under EXPLAIN. PostgreSQL records show node type, index or relation, loop count and actual rows per loop. At 257 extra leaves, the first 256 expected terms produced a hash join and a scan of all 1,303 stored postings under `NOT EXISTS`. The full audit read 7,818 sequential segment tuples, exactly six passes. The corresponding scalar query used 256 probes of the existing segment primary key. SQLite planned a covering index lookup for both. A bounded result page can hide repeated full scans.

**EXECUTED** · At 10,000 leaves the first `NOT EXISTS` edge page performed two full scans of 10,007 entries. The complete audit read 2,751,925 sequential entry tuples, equivalent to 275 scans. The scalar variant read zero sequential entry tuples. Its segment index visits still grew from 10,032 at 1,000 leaves to 200,445 at 10,000 leaves. The first expected-term page switched from the composite segment primary key to `ix_vfs_segments_entry`, a lookup by entry id alone. A 10× growth in leaves increased total scalar visits 13.5× on PostgreSQL.

**EXECUTED** · Separate warm runs tracked peak additional Python allocations with `tracemalloc`. From 1,000 to 10,000 leaves the reference rose from 1,148,230 to 8,483,047 bytes on PostgreSQL and 1,094,243 to 8,433,319 bytes on SQLite. Cached scalar went from 1,303,778 to 1,303,588 and 1,069,410 to 1,068,324 bytes respectively. These figures exclude the prebuilt fixture, engine memory, process baseline, other native allocations and the file cache. Pages bound rows. The length of a path still affects both bytes per row and the number of expected batches in a transaction.

**INFERRED** · Carry the cached scalar form forward as the candidate for this fixture. At 10,000 leaves the cost per added leaf, including fixed overhead, was 38.1 visits and 272 μs on PostgreSQL, 33.0 visits and 198 μs on SQLite. Charging that rate a thousand times gives 45.3 and 32.9 minutes respectively for ten million leaves. This sensitivity estimate assumes the same plans, hit rates, paths, fanout, host and workload. The observed plan changes preclude a linearity claim. Measure at the larger sizes before budgeting a daily sweep, including directories, signal audit and repairs separately.

**INFERRED** · These comparisons isolate detection. A durable implementation needs a per-scan cursor and idempotent action log. Each page uses a consistent read, and a later page can see a later commit. The experiment assumes a quiet source while comparing all pages with one oracle. Revalidate guards and the actual drift under the write transaction. File-sink crash recovery, false-positive rates during churn and a deadline for applying a large backlog remain unmeasured.

## Replay

**EXECUTED** · The offline `--check` in `endpoint.py` runs `replay` and `check` on 42 records. It checks coverage, fixture counts, page and bind bounds and query identities across forms and engines. The live runs also check the full action multiset and `verify_topology`. The offline `--check` in `endpoint_race.py` runs `verify` on the 36 overlap records. No clock is a pass criterion.

**READ** · Start at the repository root in the locked uv environment. Use a disposable PostgreSQL database with pgvector and schema-creation privileges. Set `READS_URL` to its SQLAlchemy asyncpg URL. Set `SCANDIR` to the instrumented SQLite library directory from [the index replay](../index/replay.md). The mount helper uses a new random schema or temporary SQLite file. The second script needs no SQLite instrumentation.

```bash
set -eu
d=agents/2026-12-12-reference-scale
export PYTHONPATH=.:"$d/reads"
LD_LIBRARY_PATH="$SCANDIR:${LD_LIBRARY_PATH:-}" timeout 480 uv run --no-sync python "$d/side/endpoint.py"
timeout 120 uv run --no-sync python "$d/side/endpoint_race.py"
# Repeat once for each other PostgreSQL version, pointing READS_URL at that test database.
timeout 60 uv run --no-sync python "$d/side/endpoint_race.py" --postgres-only
# Check the checked-in records without opening a database.
timeout 20 uv run --no-sync python "$d/side/endpoint.py" --check
timeout 20 uv run --no-sync python "$d/side/endpoint_race.py" --check
```

**INFERRED** · Page the three key spaces, verify the plans at scale and recheck both endpoints before adding a missing filesystem edge.
