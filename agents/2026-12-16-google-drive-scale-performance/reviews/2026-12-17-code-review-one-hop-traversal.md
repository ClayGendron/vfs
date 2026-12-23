# Code review of the one-hop traversal statement: right answers, no leak, and it does not land as built

Written on 2026-12-17. It covers `perf/arch-2-recursive-cte-traverse` as repaired after [the first review](2026-12-16-code-review.md), between its base `e10c263e` (the grants read through the closure) and `4e09acba`. Against the base the reviewed head changes 2 files under `src` (410 lines added) and 6 under `tests` (827 added, 51 removed), and takes `SCHEMA_FORMAT_VERSION` from 42 to 43. Every finding below was executed on SQLite and on PostgreSQL 16.16, 17.12, 18.7 and 19.0 with pgvector 0.8.1 unless it says READING. The machine had 4 cores and 15 GiB and ran nothing else. The scripts and the outputs quoted are under [repro/rev139b](repro/rev139b).

## What was reviewed

The first review found the recursive statement wrong on a dense `meet` and far slower than the level-by-level walk on deep traversals. The repair keeps the statement for one case: `depth == 1`, a method other than `meet`, 1 to 64 roots, inside the bind budget. Every other traversal takes the base's walk. The repair also deletes the `meet` statement, the overflow leg, the row cap and the statement cache, carries rights through the base's view, and narrows the covering edge indexes to `INCLUDE (weight, distance)`.

One hop is the default call: `TRAVERSE_DEPTH_DEFAULT = 1` and `TRAVERSE_LIMIT_DEFAULT = 128` (`src/vfs/ops.py:423-424`). The statement therefore serves the call made when nothing is specified. No workload of the benchmark is one hop, so the benchmark never runs it.

## Verdict

- **Security.** No leak was found. A judge written apart from the change's own tests, built from the public `stat` and `read`, raw edge rows and "a nameable descendant exists" for a road, compared 1,225 random one-hop calls, 999 of them answered by the statement, on SQLite and PostgreSQL 16: 0 differences from the judge and 0 from the walk, over every field of every node, edge and error, their order, and whether a node came back whole or bare. The callers were the system, a whole-rights caller, anonymous, callers of 1, 8, 9 and 250 pieces, a group member, an owner, an acting-for caller and a sealed session.
- **Correctness.** The statement's answer is the walk's. For every depth other than one and for every `meet`, 108 calls per engine sent statements identical in text and count to the base's.
- **Scale.** On PostgreSQL the statement reads far more than the walk on the call it exists for. At a node of 100,000 edges the default `outbound` call read 1,201,682 blocks where the walk read 8,774. On PostgreSQL 17, 18 and 19 its `neighborhood` form reads `vfs_entries` whole at every node. The larger indexes double the write-ahead log of every edge write.
- **Design.** It does not land as built. The round trips it saves (one on `outbound` and `inbound`, three on `neighborhood`) are worth having on a remote server; this statement is not the way to get them.

## Major findings

1. **The statement joins `vfs_entries` three times for every node reached.** `traverse.py:667-733`. EXECUTED, [repro/rev139b/perf_measure.py](repro/rev139b/perf_measure.py), figures in [pg16_onehop.tsv](repro/rev139b/pg16_onehop.tsv), plan in [plans/pg16_system_hub_outbound_128.txt](repro/rev139b/plans/pg16_system_hub_outbound_128.txt). The recursive step probes the entry for liveness and rights, the cut at `limit` probes it again for its path, and the node leg probes it a third time, each a nested-loop index probe of four blocks. The planner sees a common table expression of a guessed 200 rows and never picks a hash join; the grouping over the recursion spills to disk. PostgreSQL 16, the default call, `outbound`, blocks for the statement against the walk: a leaf 19 against 7; a node of 10 neighbours 170 against 78; a node of 1,000 neighbours 12,425 against 4,409; a node of 100,000 edges 1,201,682 against 8,774 for the system, 403,992 against 8,779 for a caller of 250 grants, and 482,133 against 8,888 for one of 10,000. PostgreSQL 17 to 19 read 1.10 to 1.20 million against 5,431 at that node. The answer is 128 nodes. Any much-linked file is such a node. A read must cost in proportion to what it returns, and the walk, which costs in proportion to the node's degree, is already the weaker of the two bounds.
2. **On PostgreSQL 17, 18 and 19 the `neighborhood` statement reads `vfs_entries` whole.** `traverse.py:573-582`. EXECUTED, [repro/rev139b/plans_all.py](repro/rev139b/plans_all.py), figures in [plans_custom.tsv](repro/rev139b/plans_custom.tsv), plan in [plans/pg15417_system_leaf_neighborhood_custom.txt](repro/rev139b/plans/pg15417_system_leaf_neighborhood_custom.txt). With statistics gathered, on a store of 100,000 entries, the recursive step hash-joins a sequential scan of the entries: a leaf 3,090 blocks against the walk's 32, a node of 10 neighbours 3,190 against 113, the node of 100,000 edges 804,176 against 5,441, the same on all three versions. PostgreSQL 16 does the same once statistics are absent ([plans_nostats.tsv](repro/rev139b/plans_nostats.tsv)). The plan follows the working table's guessed size, about 1,011 rows, against which a scan and a hash is costed below 1,011 probes. The plan test added for the statement asserts that index-only scans are present and never that a sequential scan is absent, so it passes on all four versions.

## Minor findings

3. **Code only a forced gate reaches.** READING, `traverse.py:806-809`. With `depth == 1` a road candidate's depth is always 1, so `road_depth < request.depth` is never true and the fallback to the walk inside `_cte_frontier_walk` cannot run. One test reaches it by replacing the gate with one that admits depth 2. The same is true of `WITH RECURSIVE`, the `min(depth)` grouping, `max_depth`, the level loop of `_build_frontier_walk`, and two tests that pin a depth-3 statement production never builds.
4. **Four of fifteen mutants survive the tests.** EXECUTED, [repro/rev139b/mutate.py](repro/rev139b/mutate.py), [mutants.txt](repro/rev139b/mutants.txt). The seed cap raised from 64 to 1,000, and the fixed bind allowance set to 0, change nothing a test sees (the bind sweep of 288 shapes shows at least 119 binds of headroom, [gate_edge.py](repro/rev139b/gate_edge.py)). With the road leg's "not already reached" term removed, and with liveness removed from the step, the judge records 18 and 41 differences from the walk and no test of the tree fails: no test puts a trashed neighbour on the statement's path.
5. **The covering indexes cost every edge write.** EXECUTED on PostgreSQL 16 at 304,000 edges, [repro/rev139b/idx_trade.py](repro/rev139b/idx_trade.py), [idx_trade.txt](repro/rev139b/idx_trade.txt), [idx_writes.txt](repro/rev139b/idx_writes.txt).

   | | Base: `(source, type)` | Keys with the far end | With `INCLUDE (weight, distance)` |
   |---|---|---|---|
   | Forward and reverse index, after a rebuild | 11.3 MB | 35.9 MB | 45.0 MB |
   | Write-ahead log of 10,000 edge inserts | 11.3 MB | 21.1 MB | 24.3 MB |
   | Write-ahead log of 10,000 weight changes | 15.0 MB | 25.2 MB | 28.8 MB |
   | Weight updates that stay on their page | 10,223 of 20,000 | the same | 223 of 20,000 |
   | One-hop statement, `outbound` and `neighborhood`, blocks | 3,491 and 6,575 | 3,507 and 6,562 | 802 and 1,511 |
   | Walk at depth 1, the same | 434 and 3,753 | 458 and 5,601 | 381 and 2,001 |
   | Walk at depth 2, the same | 10,726 and 17,495 | 10,774 and 31,910 | 6,355 and 18,100 |
   | Walk at depth 3, a caller of 10,000 grants, `outbound` | 3,488 | 3,501 | 3,734 |

   The base's indexes are small because their keys repeat and the engine stores a repeated key once; an index that holds the far end cannot. What the larger indexes buy is mostly the statement's own reads. On the walk the result is mixed: 41% fewer blocks on `outbound` at depth 2, 3% more on `neighborhood` at depth 2, 7% more at depth 3.

## Found on the base as well

- At one hop the walk also ships every node reached before it cuts at `limit`: 27.9 MB received at the node of 100,000 edges with a limit of 10. The statement ships 23.5 MB.
- The walk's fetch of the edges among the nodes shown ships every edge of a much-linked neighbour: 79,675 bytes received for the default `neighborhood` call at a leaf, against the statement's 633.
- On the benchmark snapshot the hop from the hub reads `vfs_entries` whole.

## The default call, statement against walk

PostgreSQL 16; statements, round trips, bytes received, blocks.

| Call | Statement | Walk |
|---|---|---|
| leaf, `outbound`, system | 2, 4, 283, 19 | 2, 4, 283, 7 |
| leaf, `neighborhood`, system | 2, 4, 633, 38 | 5, 7, 79,675, 39 |
| leaf, `outbound`, 250 grants | 4, 6, 391, 357 | 4, 6, 391, 8 |
| 10 neighbours, `outbound`, system | 2, 4, 4,063, 170 | 3, 5, 3,098, 78 |
| 10 neighbours, `neighborhood`, system | 2, 4, 4,063, 174 | 5, 7, 4,874, 113 |
| 10 neighbours, `outbound`, 10,000 grants | 4, 6, 768, 522 | 5, 7, 694, 165 |
| 1,000 neighbours, `outbound`, system | 2, 4, 253,654, 12,425 | 3, 5, 279,562, 4,409 |
| 100,000 edges, `outbound`, system | 2, 4, 23.5 MB, 1,201,682 | 3, 5, 27.9 MB, 8,774 |
| 100,000 edges, `outbound`, 10,000 grants | 4, 6, 2.37 MB, 482,133 | 5, 7, 2.79 MB, 8,888 |

SQLite ([perf_sqlite.txt](repro/rev139b/perf_sqlite.txt)): the statement saves one statement on `outbound` and three on `neighborhood`; at a leaf's `neighborhood` it takes 10,800 virtual-machine steps against 13,400 and receives 777 bytes against 136,895; at a node of 10 neighbours 2,500 steps against 1,000; at the node of 100,000 edges 13.0 million against 5.4 million. Its two-direction arm reads both covering indexes and scans neither table; it sorts the whole reached set before the limit.

## The six lines the strict gate fails on PostgreSQL

Against the base's result file `fb642216` the gate exits 1 on PostgreSQL and 0 on SQLite. Each line was isolated by swapping the adjacency indexes on one clone of each snapshot ([repro/rev139b/hub_gate.py](repro/rev139b/hub_gate.py), [hub_gate.txt](repro/rev139b/hub_gate.txt), [hub_gate42.txt](repro/rev139b/hub_gate42.txt)) and by three harness runs a side.

- **Four hub rows** (`graph_neighborhood_d2_l10_hub` and `d6_l10_hub` 4,310 to 5,722 blocks; `d2_l128_hub` and `d6_l128_hub` 5,021 to 6,430). On one snapshot the indexes of the head add 75 to 77 blocks, under 2%. The other 1,400 are the snapshot: the hop from the hub reads `vfs_entries` whole, and that table holds the same 40,500 rows in 5,485 pages in the snapshot built for schema 43 against 4,091 in the one built for schema 42. Not caused by the change.
- **`vector_page_write_4096x1536`.** Three runs a side with 201 identical statements: 3.41, 4.47 and 4.45 million blocks on the base, 3.41, 4.51 and 3.37 million on the head. Both sides draw from the same two values. Not caused by the change.
- **The shape `hub_neighborhood`** (42.25 to 57.22 against a bound of 3) is the hub row over the star row; it was past its bound on the base.

None of the six is accepted in `bench/accepted.py` by this review: whether the change they would be accepted for lands is not decided.

## The design question, and the three ways to answer it

The statement saves 20 to 50 ms a call on `outbound` and 60 to 150 ms on `neighborhood` at a round trip of 20 to 50 ms, on the default call. Against that: findings 1, 2 and 5, about 310 lines of source and 860 of tests, and a second path that must be kept in step with the walk.

1. **As built.** Not recommended: findings 1 and 2 are costs on the default call that grow with the node's degree and with the server's version.
2. **A plain one-hop join in its place.** One statement that runs the hop's own statement for each direction under `UNION ALL`, joins the entries once, filters through the view as the hop does, returns a count and the first `limit` nodes, and adds the edges among them: about 70 to 90 lines, with no recursion, no replay of levels, no road leg of its own and no fallback. It is a new statement and is believed only after it is measured on four server versions at a leaf, an ordinary node and a hub.
3. **No single statement; fewer statements in the walk.** Remove the statement, its gate and its tests, return the indexes to the base's and the schema to 42, and cut the walk's round trips at every depth instead: one hop statement a level for both directions, and a fetch of the edges among the nodes shown that filters the far end in SQL. The default `neighborhood` call goes from 5 statements to 3 and `outbound` stays at 3; every depth gains; no second path exists to keep in step. About 30 to 50 lines.

The review recommends the third. The second is the only way to one round trip and is worth a spec once the default call is a benchmark row. Which is taken is not decided here: removing the statement removes what the change was written to add.

## Clean

EXECUTED: the judge and the walk differential above; the bind sweep; the statement text of every traversal past one hop and every `meet` against the base's; the road leg at 1,000 and 50,000 directories, which seeks from what was reached. READING: the merge onto the redesigned base keeps every decision of it (the source equals the base's apart from `rows.py` and `traverse.py`); the test bound of `traverse` in `test_reads.py` was tightened from 3 statements to 2; the statement is one read on the verb's snapshot and waits on no writer; no new test reads a clock or skips by hand; no comment names a spec or runs past two lines. The plan test's wait for all-visible pages is a sound answer to another test worker's open snapshot, not a hidden flake.

## Not checked

PostgreSQL 15. Generic plans: `EXPLAIN` under `force_generic_plan` returned the custom figures. Whether the planner of finding 2 returns to index probes at 10,000,000 entries. A neighbour that is a metadata row. Seals beyond one session caller. Anonymous callers beyond the few draws the posture did not refuse.

## One line

The one-hop statement answers as the walk does and leaks nothing, and on PostgreSQL it reads up to 137 times the walk's blocks on the default call and the whole entries table on 17 and later, so it does not land as built; the round trips are better won inside the walk.
