# A traversal sends fewer statements and ships what it shows

Written on 2026-12-17 on the branch `perf/arch-2-recursive-cte-traverse` at `c68d0057`, whose base is the grants read through the closure at `e10c263e`; built on the same branch on 2026-12-18, code head `08047ac4`. Decisions 1, 2, 4, 5 and 7 are built; decision 3 is not built and decision 6 found no remedy to build, for the reasons under What was built. The build is reviewed, and the review's verdict is that it lands: [the review record](../2026-12-16-google-drive-scale-performance/reviews/2026-12-18-code-review-rebuilt-traversal.md). It answers the design question the code review of the one-hop traversal statement left open, and it is built on this branch in place of that statement. Its evidence is [the review record](../2026-12-16-google-drive-scale-performance/reviews/2026-12-17-code-review-one-hop-traversal.md) and the scripts under [repro/rev139b](../2026-12-16-google-drive-scale-performance/reviews/repro/rev139b). The walk this spec changes is the same on `dev` at `29591618` and on this branch's base.

## The outcome wanted

A `traverse` call sends fewer statements than it does today at every depth, receives bytes in proportion to the nodes and edges it returns, and reads no more blocks than it does today. The answer is unchanged.

How it is seen: the default call (`depth` 1, `limit` 128) is a gated benchmark row at a leaf, at an ordinary node and at a much-linked node, on both engines; `neighborhood` falls from 5 statements to 3; the bytes received at a node of 100,000 edges fall from 27.9 MB to about what 128 nodes weigh.

## Terms

- **The walk.** `frontier_walk` in `src/vfs/storage/backends/database/traverse.py`: one hop per level, the application holding the frontier and the set of nodes already expanded.
- **Hop statement.** The statement of one level: the edges leaving the frontier in one direction, joined to their live far endpoint, filtered by the caller's view.
- **Induced edges.** The edges among the nodes shown that the walk did not meet while expanding: the edges of the last level's nodes. One more fetch after the walk.
- **The default call.** `traverse` with no depth and no limit given: one hop, at most 128 nodes (`src/vfs/ops.py:423-424`).

## What the code does today

READ at `29591618` and measured by the review on PostgreSQL 16 to 19 and SQLite.

- A hop sends one statement per direction per chunk of the frontier (`hop`, the loop over `request.directions`). `neighborhood` follows both directions, so each level is two statements.
- The induced-edge fetch sends one statement per direction per chunk, selects every edge of the unexpanded nodes, and judges the far endpoint in Python against the kept set (`induced_edges`). At a leaf whose neighbour is much linked, the default `neighborhood` call receives 79,675 bytes to return a handful of edges.
- A hop returns every node reached, and the cut at `limit` is made in Python. At a node of 100,000 edges the default call with a limit of 10 receives 27.9 MB.
- The default call is 2 statements at a leaf for `outbound` and 3 at an ordinary node; `neighborhood` is 5. On a server 20 to 50 ms away each statement is a round trip.
- On the benchmark snapshot the hop from the hub reads `vfs_entries` whole.
- A single recursive statement was built for this and reviewed twice. Past one hop it read 1.1 to 2,600 times the walk's work. At one hop it saved one round trip on `outbound` and three on `neighborhood`, and on PostgreSQL read up to 137 times the walk's blocks (1,201,682 against 8,774 at the node of 100,000 edges), read `vfs_entries` whole on versions 17 to 19, and needed covering indexes that doubled the write-ahead log of every edge write (11.3 MB to 24.3 MB for 10,000 inserts) and grew the two adjacency indexes from 11.3 MB to 45.0 MB at 304,000 edges.

## The problem

`traverse` is a read an agent waits on, and its default call is one hop. Today that call costs 3 to 5 round trips and, at a much-linked file, tens of megabytes to return 128 nodes. The single statement tried for it bought the round trips at a cost in blocks that grows with the node's degree and changes with the server's version. The round trips and the bytes are still worth winning; the walk can win most of them without a second path.

## Decisions

1. **One hop statement a level, for both directions.** For `neighborhood` and `meet` the two directions' hop statements are sent as one statement under `UNION ALL`, each arm carrying its direction as a literal column. The bind budget of a chunk is halved for it. Reason: the two arms are the statements sent today, each planned as today, so the blocks do not change and a level is one round trip.
2. **The induced-edge fetch filters the far endpoint in SQL.** The statement selects the edges whose near endpoint is unexpanded and whose far endpoint is kept. The kept set is bound once as the membership list of both terms where the dialect binds a list as one array, and chunked on both terms otherwise. Both directions go as one statement under `UNION ALL`. Reason: bytes then follow the edges returned, and the fetch is one round trip.
3. **A hop cuts at `limit` in the statement when it is the last hop.** At the level where the walk would stop (the depth is spent, or the nodes already held plus this level's reach the limit), the hop statement orders by `(path)` and returns the first `limit - held + 1` far nodes with a count of the rest. The extra row tells `more`. Earlier levels are not cut: their nodes are the next frontier. Reason: the default call then ships 128 nodes, not the node's degree. See Choices to confirm.
4. **The adjacency indexes stay the base's.** `ix_vfs_edges_fwd (source_id, edge_type)` and `ix_vfs_edges_rev (target_id, edge_type)`, with no far endpoint and no `INCLUDE`. `SCHEMA_FORMAT_VERSION` is not raised for this work. Reason: the review measured the covering indexes at twice the write-ahead log on every edge write and four times the size, for a mixed result on the walk (41% fewer blocks on `outbound` at depth 2, 3% more on `neighborhood` at depth 2, 7% more at depth 3).
5. **No single-statement path.** The recursive statement, its gate, its constants and its tests are not carried. Reason: the review's findings 1 and 2. See Choices to confirm.
6. **The hub's hop is read before anything else is built.** A probe takes the plan of the hop from the benchmark's hub on PostgreSQL 16 to 19 and names why it reads `vfs_entries` whole; the remedy is decided on the plan. Reason: it is older than every change here and it dominates the hub rows.
7. **The default call is a benchmark front.** `traverse` with no depth and no limit given, `outbound`, `inbound` and `neighborhood`, from a leaf, from a node of about 10 neighbours and from the hub, by the system actor and by a caller of 250 grants, on both engines. Reason: it is the call made when nothing is specified, no row held it, and neither finding of the review would have moved a gated row.

## Cost

Per verb call. Statements, with the seed fetch and the induced fetch counted: `outbound` and `inbound` at depth d stay at d + 2; `neighborhood` falls from 2d + 3 to d + 2. Blocks: unchanged by decisions 1 and 2; decision 3 adds one sort of a level's far nodes by path, bounded by the level, in the engine instead of in Python. Bytes received: by the nodes and edges returned. Binds: a chunk carries its frontier once per arm, inside `membership_budget`.

## Tests

Written first, each seen failing:

- Counted tests on both engines, by the statement spy: the default `neighborhood` call is 3 statements; a `neighborhood` walk of depth 3 is 5; `outbound` is unchanged or lower.
- A counted test: the default call at a node of 2,000 neighbours fetches at most 129 node rows, asserted on rows fetched.
- A counted test: the induced fetch at a leaf beside a much-linked neighbour fetches only edges whose two ends are shown.
- The existing parity and leak tests of `traverse` stand unchanged as the test that the answer did not move, with one added: a trashed neighbour and a hidden directory on a road at the level a hop cuts.
- The benchmark's default-call rows, specified as decision 7, gated.

## Scope

In: `hop`, `hop_statement`, `induced_edges` and `frontier_walk` in `traverse.py`; their tests. Out: `meet`'s pruning; the generic floor's clause fan, which keeps today's statements; edge writes.

## Left as it is

The walk stays the one path at every depth. The application keeps the frontier and the expanded set: that set is what a recursive statement lacks, and it is why the walk reads less past one hop.

## What was built

The recursive statement, its tests, its covering indexes and the two results measured at schema 43 are removed; `src`, `crates` and `tests` equalled `e10c263e` again and `SCHEMA_FORMAT_VERSION` is 42 (decisions 4 and 5).

Decision 1 is built. `hop` sends both directions of a frontier chunk as the two arms of one `UNION ALL` (`_hop_statements`), each arm filtered by the view exactly as before. `arms_together` keeps one statement per direction on the generic floor without a range source and for a type list too long to bind in both arms; `frontier_budget` gives each arm its share of the membership budget. A row carries no direction column: its near end is the edge's other end from the far node it joined. `meet` uses the same hop.

The two arms are planned as the two statements. `EXPLAIN (ANALYZE, BUFFERS)` of the depth-1 `neighborhood` hop, for the system actor and callers of 250 and 10,000 grants at a leaf, a node of 10, a node of 1,000 and a node of 100,000 edges, with statistics gathered and with the two tables' statistics removed: on PostgreSQL 16.16, 17.12, 18.7 and 19.0 every one of the 24 pairs a version used the same scans in the union as in the two statements, and 23 of 24 read the same blocks; the 24th (250 grants, leaf, statistics gathered) read 3 more blocks in the grants aggregate of the second arm on every version (19 against 16, 134 against 131). On SQLite each arm searched the same index as its statement, and virtual-machine steps were equal within one tick of 100.

Decision 2 is built, narrower than written. A walk that follows both directions saw every edge of each node it expanded, so the induced fetch needs only the edges among the unexpanded nodes; a one-direction walk needs the edges from the unexpanded to any kept node. Where the two lists bind in one membership budget the fetch is one statement filtering both endpoints in SQL: the unexpanded twice for two directions, as many binds as the two statements it replaces, and the unexpanded plus the kept set for one direction. Past the budget it keeps the chunked statements and the check in Python. No dialect profile declares a one-array bind, so none is used, and the two terms are never chunked against each other.

Decision 6 was probed and nothing was changed. On the benchmark's schema-42 snapshot the hop from the hub reaches 5,000 of 40,500 entries, 12% of the table. With custom plans, PostgreSQL 16 and 19 read `vfs_entries` by a sequential scan and hash join (4,243 blocks on 16, 1,784 on 19 over a restored copy of 1,725 pages); disabling the hash join gave index plans of 15,059 to 17,772 blocks. PostgreSQL 17 and 18 chose a merge join on the entry-id index and read 17,672 blocks. The whole read is the statement's shape at that fraction and the cheaper plan; the estimates (2,142 to 3,718 rows against 5,000) do not change the choice, and the snapshot's page count changes its cost, not the plan. No small change to the hop statement improves it on all four versions.

Decision 3 is not built. Today's answer reports `nodes_found`, the number of distinct nodes the stopping level reached, so a cut that keeps the answer must still count every distinct new far node of the level. A spike on PostgreSQL 16 at the node of 100,000 edges, system actor, limit 128: the hop as today read 7,397 blocks and wrote 1,909 temporary blocks; a dense-rank window form read 8,575 and wrote 5,845; a top-N form with a distinct count over a materialized hop read 7,400 and wrote 5,122, returning 128 rows. For a caller whose view is not whole, the cut must also drop rows that `holds` refuses and count hidden directories only once `view.road` confirms them after the hop; the row predicate is not proven equal to `holds`, so only callers whose view is whole could be cut exactly, through a second hop shape with a count carried into the walk. The bytes at a much-linked node stay what the level returns.

Decision 7 is built. The front `default` calls `traverse` with no depth and no limit, in each direction, from a star leaf, the star of 10 edges and the hub of 5,000 as the system actor, from the hub as the region's reader, and from its own file of about 15 edges as the caller of 250 grants (`gdrive_250`), 15 workloads; the caller of 250 grants holds no grant on the graph region, so it walks from its own file. Two more walk the `neighborhood` of one of the hub's 5,000 neighbours, the first file of the wide directory, as the system actor and as the region's reader: the case the induced fetch's endpoint filter fixes, 17 workloads in all. Tests under `bench/tests` hold the calls' arguments.

Counted tests: a `neighborhood` level and a `meet` level are one hop statement; the default call beside a much-linked node fetches one induced row, the one edge the hops did not see, and sends 3 statements; a `neighborhood` walk of depth 3 sends 5 statements, as `outbound` does; both arms of a full chunk under a 64-subject view compile within 32,766 binds on SQLite and 32,767 on PostgreSQL; on the generic floor a `neighborhood` walk sends one hop statement per direction per clause and no union, as the system actor and through the clause fan; the induced fetch counts its type list against the budget, one statement at the budget's edge and the chunked statements one id past it, each within 32,766 binds on SQLite and 32,767 on PostgreSQL, for one direction and for two. The `meet` pin of 1,000 seeds fell from 4 hops and 6 edge statements to 2 and 3.

The walk's answer did not move. A differential judge ran the head's `traverse_rows` against the base's in one process on the review's random worlds (trashed neighbours, postured directories, hidden directories on a road, owned rows, ten callers), `outbound`, `inbound`, `neighborhood` and `meet`, depths 1, 2, 3 and none, limits from 1 to 128: 1,200 calls on SQLite and 1,200 on PostgreSQL 16, 0 differences in any field of any node, edge or error.

Measured on a world of 100,000 files with a leaf, a node of 10, a node of 1,000 and a node of 100,000 edges, `limit` 128, depths 1 to 3, three methods, the system actor and callers of 250 and 10,000 grants, 108 calls an engine: every answer equal to the base's. On PostgreSQL 16 statements and round trips fell or held in every call: the default `neighborhood` call fell from 5 statements and 7 round trips to 3 and 5; at depth 3 from 5 to 9 statements to 3 to 5. Bytes received at the leaf's default `neighborhood` call fell from 79,675 to 630; at depth 3 for the caller of 250 grants from 7.9 MB to 4,087; at the hub's default call they stay 27.9 MB.

Bytes sent rose on one-direction calls by the kept set once: 3,086 to 5,902 bytes at the default `outbound` call from the node of 1,000 and from the hub. Blocks held within 4 of the base in every call but one; that one is the system actor's hub hop taking PostgreSQL's generic plan after five executions on a connection (401,575 blocks against 7,655), which the base does the same.

On SQLite, over the same 108 calls, statements, rows and bytes fell or held in every call, and virtual-machine steps rose by at most one tick of 100 in 11 calls.

The benchmark at `08047ac4`, scale `small`, against `fb642216`: on SQLite `compare --strict-gate` passes. On PostgreSQL it fails on 11 lines, the same 11 as at `364dd6c6`, all `largest_flight_sent` or `largest_flight_received` of `neighborhood` and `meet` rows: the two statements of a level, and their rows, now travel as one flight, while `bytes_sent` and `bytes_received` fell or held on every row. The default front, run with the base's code against the same snapshot: `neighborhood` falls by 2 statements and 2 round trips at every seed, its bytes received at the leaf from 1,300 to 589 and for the caller of 250 grants from 8,317 to 4,710; `outbound` from the hub sends 3,099 to 5,918 bytes, the kept set once. The `neighborhood` call from a neighbour of the hub receives 586 bytes in 5 statements and 5 round trips as the system actor and 694 bytes in 7 and 7 as the region's reader on PostgreSQL, and 426 and 434 bytes in 6 and 7 statements on SQLite; the base's code was not run on that row.

## Review

Reviewed on 2026-12-18 between `e10c263e` and `687c3837`, with the fixes that followed to `c8b68965`: [the review record](../2026-12-16-google-drive-scale-performance/reviews/2026-12-18-code-review-rebuilt-traversal.md). Verdict: lands.

- 4,500 random calls on SQLite, PostgreSQL 16 and the generic floor gave the base's answer in every field, and no leak.
- Two guards no test held now have tests, each seen failing against its mutant. One docstring sentence and one comment were corrected.
- On PostgreSQL 16 the fetch after the walk, with both ends named, reads up to 13 times the blocks on small lists (39 against 3) and at most twice on large ones. Three one-direction rows of the benchmark rise by 36 to 132 blocks, under the gate's floor. Accepted, with the reason in the record's finding 6.
- The strict gate failed 11 lines on PostgreSQL, each the largest single flight of a `neighborhood` or `meet` row, because two statements' rows now travel in one flight. Round trips, bytes received and modelled network time fall on every one. The 11 lines were accepted on review on 2026-12-18 as bounded entries of `bench/accepted.py`, and the gate passes on both engines with them.
- Found on the base and written as specs of their own: a caller with whole read rights on PostgreSQL is served a generic plan from its sixth call on a connection, and two embed tests fail when coverage measures one module.

## Not checked

- Whether the cut at `limit` can be exact for a caller whose view is not whole: it needs the row predicate proven equal to `holds` and the road confirmation moved into the statement, neither of which was attempted.
- Whether forcing a custom plan for the system actor's reads, as partial callers already are, removes the generic plan that reads 401,575 blocks at the node of 100,000 edges; it is outside the hop statement and was not changed.
- What a plain one-hop join costs. The review sketched it (the hop's own statement per direction under `UNION ALL`, the entries joined once, a count and the first `limit` nodes, the edges among them; 70 to 90 lines) and did not build it.
- Whether `INCLUDE (weight, distance)` on the unique key `uq_vfs_edges_src_tgt_type`, with `ix_vfs_edges_fwd` dropped, gives the walk the index-only read at no extra index.
- The union's plans on PostgreSQL 15, which no server here runs.

## Choices to confirm

- **Whether a single statement serves the one-hop call.** Decided 2026-12-17: none. The recursive statement, its gate, its tests and the covering indexes are removed from this branch, the schema number returns to 42, and the walk's own statements are cut as decided here. Reason: the review's findings 1, 2 and 5. A plain one-hop join (the hop's own statement per direction under `UNION ALL`, the entries joined once, a count and the first `limit` nodes, the edges among them) stays open as a later change, to be measured on four server versions at a leaf, an ordinary node and a hub once the default call is a benchmark row.
- **Where the cut at `limit` is made.** Left in Python. The cut in the last hop's statement (decision 3) was probed and is not built, for the reasons under What was built: it must still count every distinct node of the level, it read no fewer blocks and wrote more temporary blocks in the spike, and it is exact only for a caller whose view is whole. The 27.9 MB on the default call at a much-linked node therefore stays, and a later change that cuts it is judged on bytes for whole views.
- **Where it is built.** Decided 2026-12-17: on this branch, in place of the statement.

## One line

The default traversal is one hop and costs 3 to 5 round trips and, at a much-linked file, megabytes; the build sends one hop statement a level and filters the induced edges in SQL, keeps the walk as the one path, and leaves the cut at the limit in Python.
