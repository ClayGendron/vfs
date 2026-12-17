# A traversal sends fewer statements and ships what it shows

A draft, written on 2026-12-17 on the branch `perf/arch-2-recursive-cte-traverse` at `c68d0057`, whose base is the grants read through the closure at `e10c263e`. It is not reviewed. It answers the design question the code review of the one-hop traversal statement left open, and it is built on this branch in place of that statement. Its evidence is [the review record](../2026-12-16-google-drive-scale-performance/reviews/2026-12-17-code-review-one-hop-traversal.md) and the scripts under [repro/rev139b](../2026-12-16-google-drive-scale-performance/reviews/repro/rev139b). The walk this spec changes is the same on `dev` at `29591618` and on this branch's base.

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

## Not checked

- Whether a `UNION ALL` of the two hop arms is planned as the two statements are, on PostgreSQL 15 to 19 and SQLite; the review inferred it and did not run it.
- Whether the cut of decision 3 holds with hidden directories on a road, which the walk confirms after the hop: a cut made before that confirmation may need a margin.
- What a plain one-hop join costs. The review sketched it (the hop's own statement per direction under `UNION ALL`, the entries joined once, a count and the first `limit` nodes, the edges among them; 70 to 90 lines) and did not build it.
- Whether `INCLUDE (weight, distance)` on the unique key `uq_vfs_edges_src_tgt_type`, with `ix_vfs_edges_fwd` dropped, gives the walk the index-only read at no extra index.

## Choices to confirm

- **Whether a single statement serves the one-hop call.** Decided 2026-12-17: none. The recursive statement, its gate, its tests and the covering indexes are removed from this branch, the schema number returns to 42, and the walk's own statements are cut as decided here. Reason: the review's findings 1, 2 and 5. A plain one-hop join (the hop's own statement per direction under `UNION ALL`, the entries joined once, a count and the first `limit` nodes, the edges among them) stays open as a later change, to be measured on four server versions at a leaf, an ordinary node and a hub once the default call is a benchmark row.
- **Where the cut at `limit` is made.** Taken: in the last hop's statement (decision 3). The other option is to leave the cut in Python and bound only the bytes of the induced fetch; it leaves 27.9 MB on the default call at a much-linked node.
- **Where it is built.** Decided 2026-12-17: on this branch, in place of the statement.

## One line

The default traversal is one hop and costs 3 to 5 round trips and, at a much-linked file, megabytes; send one hop statement a level, filter the induced edges and cut at the limit in SQL, and keep the walk as the one path.
