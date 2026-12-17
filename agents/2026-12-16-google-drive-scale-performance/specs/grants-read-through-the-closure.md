# A caller's grants are read through the principal closure when a statement runs, and no per-caller copy is stored

A draft, written on 2026-12-17 against branch `perf/arch-1-grant-materialization` at `31f974fd`, whose base is `8ec2fb58`. Nothing is built. It supersedes [`server-side-visible-set-and-grant-materialization.md`](server-side-visible-set-and-grant-materialization.md) for everything that spec stores per caller: the span, road and state tables, the background writer and its queue, the sweep, the stamp bit and the threshold. That spec's principal closure table and its folded cold resolution stay. Every count below was measured by a script in [`../spikes/`](../spikes/README.md); a count that is a prediction says so.

## The outcome wanted

A read verb by a caller with many grants sends no list of that caller's grants to the database and reads no stored copy of them. The statement itself reads the caller's rows of `vfs_grants` through `vfs_principal_closure`, once, and judges its candidates against what it read. A grant, a revoke or a membership change writes the rows it changes and nothing else, so no reader ever waits for, or sees the lag of, a second copy.

The priorities, in order, are the ones the work was given: the same answers with no window; a read that costs in proportion to what it returns and whose plan does not depend on luck; the ordinary caller first; round trips and bytes on a remote Postgres; a rights change that costs what it changes; simplicity counted in mechanisms; and both engines, with Postgres driving the design. Each decision below names the line it serves.

## Terms

- **Piece**: one point or one open range of paths in a caller's resolved rights. A grant on `/a` is two pieces: the point `/a` and the open range from `/a/` to `/a0`.
- **Closure path**: a statement that reads the caller's grants itself. **Bound path**: the base's statement, which is sent the caller's pieces as values.
- **Filter direction**: candidates are found first (a page of children, the files a grep matched) and each is tested against the caller's grants. **Enumerate direction**: the caller's visible entries are produced first and joined to something else (the lexical documents, the chunks).
- **Road**: a directory the caller cannot see by its own row but which must be listed because a row the caller can see lies beneath it.
- **Block**: one buffer touched on Postgres. **Step**: one virtual-machine step on SQLite.

## Two facts in the code the design rests on

A read verb's statements share one snapshot on both engines. `op_isolation` is `REPEATABLE READ` in the Postgres profile (`src/vfs/storage/backends/database/dialects.py`) and SQLite sends one `BEGIN` per transaction (`begin_statement` in `core.py`). The rights cache is validated against the principals' stamps inside that snapshot (`_revalidate` in `rights.py`). So what the resolver knows about a caller is exact for every statement of the verb, on the base as well as here. Reading the grants in the statement does not make a read fresher than the base; it removes what the base sends and what the stored-rows change stores. A fact the resolver holds (how many pieces, whether any grant nests under another, whether the scope is covered) may therefore choose a statement without opening a window.

The base's cost for a caller with many grants is the bytes. Its statements carry every piece: 661,811 bytes for one warm `grep` and 3,023,692 for one warm lexical search by a caller of 10,000 grants on Postgres, and 122 statements carrying 5,934,008 bytes for the vector leg (`../results/7e3d8c75_postgres_small.json`). Its blocks do not grow: 151 for that `grep` at every rung.

## The design

### One read model on both engines

Every closure-path statement does the same three things. It names the caller's principals: the caller's own id and the `ancestor_id` of each of its rows in `vfs_principal_closure`. It reads those principals' rows of `vfs_grants` at or above the level the verb needs, through the existing key `(principal_id, path_prefix)`, narrowed to the statement's scope where it has one. It does this once per statement, never once per candidate. What differs by engine is only the form the rows are held in and the way a candidate is tested, and that difference lives in one module, `ranges.py`, behind the two builders every verb already calls (`row_visible` and `visible_entries`).

### Postgres: one multirange per statement

The schema gains one type, `CREATE TYPE vfs_path_range AS RANGE (subtype = text, collation = "C")`. Postgres creates its multirange type with it.

Each grant on a prefix `p` yields two ranges, the point `[p, p]` and the subtree `[p/, p0)`; the root yields `[/, 0)`. One aggregate, `range_agg(... ORDER BY lower bound)`, turns the caller's ranges into one multirange, as a one-row common table expression or an uncorrelated subquery the executor evaluates once. The multirange is sorted and disjoint by construction: a grant nested under another, and the same prefix held through two principals, merge into one range. It is the resolver's own normal form, computed by the server from the rows of the statement's snapshot.

- Filter direction: `mine @> e.path::text`. The test is a binary search in memory and touches no block.
- Enumerate direction: `unnest(mine)` gives the disjoint ranges, and each drives one keyed read of the entries inside a `LATERAL` subquery fenced with `OFFSET 0`: `e.path >= lower(r) AND e.path <= upper(r)`, with `upper_inc(r) OR e.path < upper(r)` tested outside the fence. One leg reads every range, whatever its bounds. The ranges are disjoint, so the leg is joined with `UNION ALL` beside the base's everyone and owner legs, and nothing is sorted or hashed to remove repeats.
- A range is never read by its kind. A multirange merges ranges that touch as well as ranges that overlap, so a subtree `[/a/, /a0)` and the point `[/a0, /a0]` of a sibling named `a0` become one range `[/a/, /a0]`, closed above and not a point. The draft's two legs, one for ranges open above and one that read `e.path = lower(r)` for ranges closed above, lost every entry under `/a` and the entry `/a0` for a caller granted both: of the five entries `/a`, `/a/x`, `/a/y`, `/a0`, `/a0/z` the filter direction returned five and the two legs returned two. The random worlds held the names `a` and `a0` and did not grant both to one caller in 1,000 worlds.

The principals are joined in SQL, not sent: `(SELECT $caller UNION ALL SELECT c.ancestor_id FROM vfs_principal_closure c WHERE c.member_id = $caller)`.

### SQLite: the base's statements with their source changed

SQLite has no multirange and no `LATERAL`. It keeps the base's two statement shapes and changes only where the caller's prefixes come from: an uncorrelated subquery over the grants through the closure in place of `json_each` over a bound document. SQLite evaluates such a subquery once into a transient index.

- Filter direction: the candidate's own path, and each ancestor below the scope from the base's recursive walk, are probed in that index. A grant on the root is one more constant probe.
- Enumerate direction: each granted prefix drives the point seek and the subtree seek of the entries, held to the index and the join order the base already pins (`CROSS JOIN`, `INDEXED BY`). Nested or repeated prefixes are removed first by one ordered pass with a window function: with `/` mapped below every path byte, a prefix's subtree sorts directly after it, so a prefix is covered exactly when its key is below the furthest subtree end seen so far. The pass is left out when the resolver saw no granted prefix equal to or under another, which it knows exactly in the statement's snapshot.

### Which callers take the closure path

A statement takes the closure path when all of these hold, and the bound path of the base otherwise.

- The authority is one named subject. Several subjects (a room) need the meet across members, and anonymous holds no grants.
- The caller's pieces number more than `_INLINE_OPEN_LIMIT` (8, the base's constant, applied to points and ranges together). At or under it the base's statement is kept as it is: its bound values are under 300 bytes and it reads no extra block.
- The caller's final rights differ from the plain union of its grants by at most a few pieces. The resolver computes both differences with the range algebra it already has (`subtract` in `grants.py`): what the final rights add (the session folder) and what they remove (the sealed `/tmp`, the holes of a posture change in flight). The statement binds those few pieces beside the closure read. When either difference is larger than the inline limit the statement takes the bound path.

A scope the caller's grants cover whole takes no rights term at all, as on the base.

### Listing: one statement reads the directory and settles its roads

For one unpaged parent under a partial view, one statement replaces the base's children statement and the road statements that follow it.

- `kids` reads the directory's live children once and marks the ones the caller sees by their own row.
- Only hidden directories need a road. Three sources settle them: the caller's grants strictly inside the directory, read through the closure and grouped to the child they lie under; a walk of the caller's owned rows over `ix_vfs_entries_owner_id`; and a walk of the rows everyone may list over `ix_vfs_entries_everyone_path`, one per level.
- A walk jumps from child to child and takes at most as many steps as there are hidden directories; a hidden directory past the point a walk stopped is probed alone. Nothing runs when no directory is hidden.
- A grant names a path, not a row, so a child reached only through a grant is confirmed by one probe that the granted path is live. A child that fails it goes to the base's road check.

On Postgres a walk step reads the first live row after its position with the two index columns compared as one row value and ordered by both, inside an `OFFSET 0` fence with the liveness test outside it, and tests that row against the directory's end itself. On SQLite each walk names its index with `INDEXED BY`.

### What stays in Python

The resolver, the resolved rights and the rights cache stay as the base has them. They are the per-row judge of every returned row and the gate of every write, and they are exact in the verb's snapshot. The cold resolution stays folded: 6 statements where the base issues 9 to 11. A warm `stat` stays at 5 statements. The probe for stored rows that rode in the stamp statement goes.

### What a rights change costs

`grant`, `revoke`, `add_member` and `remove_member` write what the base writes: the grant or closure rows, the principals' stamps and the history row, in the caller's transaction. No task is queued and nothing is written per member of a group.

### The schema, inside format 42

- `vfs_rights_spans`, `vfs_rights_roads` and `vfs_rights_span_state` are not created.
- Postgres gains the range type, and the grants key carries the level: `UNIQUE (principal_id, path_prefix) INCLUDE (level)`, under the same name.
- `SCHEMA_FORMAT_VERSION` stays 42. No profile field, cache, table, background task or threshold is added.

## Decisions, with what was measured and what was rejected

| # | Question | Choice | The count that decided it | Rejected, with its count | Serves |
|---|---|---|---|---|---|
| 1 | Filter direction on Postgres | One multirange per statement, tested with `@>` | The rights term adds 6 blocks to a scoped statement for a caller of 1 grant and of 10,000: 1,038 against 1,032 for 1,000 candidates and 10,581 against 10,575 for 20,000. It adds 202 when the statement has no scope and the caller holds 10,000 grants, and 609 for a caller in 200 groups, one seek per principal. About 0.1 µs a candidate; 0 bytes bound | A probe through the closure per candidate: 19,829 blocks per 1,000 candidates for a direct caller, 108,130 with 5 groups, 559,000 with 30, 3.5 million with 200. The set as JSON probed with each candidate's ancestors: the same blocks but 5 to 9 µs a candidate (175 to 210 ms for 20,000 against 6). The base's bound pieces: 250,031 bytes sent at 10,000 grants, and 127 ms for 20,000 candidates above 8 pieces against 13 to 20 ms | 2, 4 |
| 2 | Enumerate direction on Postgres | The multirange's ranges drive fenced keyed reads | The same count and sum as the base for every caller, nested and many-group ones included; 81,677 blocks against the base's 81,544 at 10,000 grants and 11,551 against 37,556 at 10, where the base's plan turns; 0 bytes bound against 2,049,948 | Removing repeats afterwards with a sort or a hash, which grows with the visible set | 1, 2, 4 |
| 3 | Roads | One statement per listing: the directory read once, roads from three sources | A directory of 20 children with one road: 62 blocks; a directory of 2,500 homes: 2,346 blocks plus about 3 per road; the same blocks with fresh and with no statistics | Per-child probes: 29,326 to 48,534 blocks on the 2,500 homes. A second arm that reads only the caller's sources: see "Where the design is worst" | 2, 4 |
| 4 | The closure | Joined in SQL | 9 blocks against 4 for one principal and 1,011 against 1,007 for 201; 0 bytes against up to 4,706 | A bound list of principal ids | 4 |
| 5 | One path or two | The base's bound statement at 8 pieces or fewer; the closure path above | Always reading through the closure costs the small caller 6 blocks a statement on Postgres and 66,230 steps against 19,640 per 1,000 candidates on SQLite | One path for every caller | 3 |
| 6 | What stays in Python | All of the resolver and the cache | Warm `stat` 5 statements, cold resolution 6, as measured on the stored-rows head | Moving the per-row judge into SQL: a rewrite of every verb, outside this change | 1, 6 |
| 7 | The vector leg | Leave today's exact statement for the everyone and owner clauses; read the grant clauses through the closure in one statement | The grant legs cost about 10 blocks per visible granted file in one statement, where the base sends 122 statements and 5.9 MB at 10,000 grants | One statement for every leg: 202,110 blocks where today's everyone clause reads 3,663 | 4 |
| 8 | The grants key | `level` rides in it on Postgres only | Reading 10,000 grants: 202 blocks as shipped and 78 with the level included when the heap is in key order; 7,094 and 78 when it is scattered. Index 51.9 MB to 61.5 MB; a 10,000-grant batch writes 3,401,738 bytes of log against 3,275,586 | A second index led by the path: a scope read finds the caller's 1,001 grants among 108,926 of 2,385 principals, and one popular directory is held by 2,000. On SQLite the covering key saves one step in ten and is not added | 2, 5 |
| 9 | Raw grants or a normal form | Raw grants; the multirange is the normal form and lives for one statement | 4.5 to 16.6 ms to build from 10,000 grants; nothing to keep current | A normalized table: a second copy to maintain on every rights change | 5, 6 |
| 10 | Plans | Shapes the planner cannot turn | Filter: the same plan and the same blocks (10,581 at 1 grant, 10,601 at 10,000, 11,387 with 200 groups) with fresh, missing and ten-row statistics, custom and generic. Listing: the same blocks (62, 664, 2,346, 11,364) in all six. Enumerate: the grant legs keep their blocks in all six; the everyone leg, which is the base's, does not (see Risks) | A fence on the everyone leg as well: 15,910 blocks without statistics but 113,601 against 11,494 with them | 2 |
| 11 | Filter direction on SQLite | The caller's prefixes read once, the base's walk probing them | 66,230 to 74,240 steps per 1,000 candidates for every caller from 1 grant to 10,000 and from 1 group to 200, against the base's 183,750 to 283,650 above 8 pieces; the same plan before and after `ANALYZE` | Seeks of the grants key per candidate, per ancestor and per principal: 243,940 steps per 1,000 candidates with one principal, 9.2 million with 201 | 2, 7 |
| 12 | Enumerate direction on SQLite | The collapse only when grants nest | 10,000 grants: 771,960 steps without the collapse, 1,291,970 with it, 871,870 for the base's bound pieces | Always collapsing: 48% over the base for a caller whose grants do not nest | 3, 7 |

## Where the design is worst, and how bad

**An unscoped statement reads every grant the caller holds.** The closure path's work per statement grows with the caller's grants in scope, and an unscoped `grep`, `traverse` or search has no scope. On Postgres that is about 8 blocks and 0.5 to 1.6 ms of aggregate per 1,000 grants: 78 to 202 blocks and 4.5 to 16.6 ms at 10,000. Blocks hide most of it; the time is real. On SQLite it is 13 steps per grant per probe site. The stored rows answered such a call with one seek per candidate, flat in the caller's grants. Predicted for the benchmark's caller of 10,000 grants: `grep` 229 to 353 blocks on Postgres (base 151, stored rows 846) and about 140,000 to 270,000 steps on SQLite (base 209,100, stored rows 6,500); `traverse` about 130,000 to 260,000 steps on SQLite (base 201,000, stored rows 900). The only shape found that is flat in the caller's grants without a stored copy is the per-candidate seek of decision 11, whose cost multiplies by the caller's principals and by the path's depth, and which costs the caller of 5 groups three times this design on every candidate.

**A listing reads the whole directory.** The listing costs one block per child plus about 3 per road, so a directory of 2,500 homes of which the caller sees 51 costs 2,346 blocks before its roads. The base pays 31,213 to 37,272 blocks and 9 to 10 statements for the benchmark's `/users` listings; the stored rows paid 284 to 2,663 and 6 statements. A second arm that never reads the directory was measured: 30 blocks for the caller who sees nothing there, 545 for 51 rows, 10,051 for 1,001. It is not chosen, because every exact way found to choose between the arms costs the ordinary directory. A probe that counts hidden children reads a directory of 1,000 visible files twice (1,713 blocks against 700). A read in chunks that stops early stopped at 125 blocks but kept its plan at one chunk size only. A running count bounded by the enclosing query stops the read only for `count(*)`, not for a count of hidden rows. Choosing by the directory's size alone sends every large public directory to the walks, at about ten times the blocks of reading it.

**The collapse on SQLite.** A caller whose grants nest pays for the ordered pass: 1,291,970 steps at 10,000 grants where the statement without it costs 771,960 and the base's bound pieces 871,870.

## What is deleted

- `src/vfs/storage/backends/database/rights_materialization.py`, all 622 lines, and `tests/storage/database/test_rights_materialization.py`, all 582.
- The three tables and their indexes in `models/rows.py`, and `VFSTables.caller_spans` with its siblings.
- In `engine.py`: the queue, `request_rights_materialization`, `_materialize_rights_loop`, `_materialize_rights`, and the `_name_background_statement` listener registered on every engine; in `backend.py` the call that queues a caller; in `maintenance.py` the sweep.
- In `rights.py`: the stamp bit and its decode, `should_materialize`, `materialized_handle`, `Resolution.with_materialization`, `Visibility.materialized`, and the threshold of 32.
- In `ranges.py`: `_in_materialized_spans_counted`, `_stored_rank`, `_stored_where`, `_stored_arms`, and the `caller_spans`, `materialized` and `level` arguments. In `listings.py` and `reads.py`: `visible_children_select`, `road_hint_column`, the skip cap of 256 and its overflow fallback, `ROAD_CONFIRMED_COL`, `ROAD_HINT_COL`, `OVERFLOW_COL`.

## What is kept from the stored-rows change

- `vfs_principal_closure`, its writers in `add_member` and `remove_member`, and the one delete that clears a removed member's rows.
- The cold resolution folded into 6 statements.
- The pin of the visible-corpus aggregate to the documents' entry index on SQLite, and the fence that makes Postgres drive the entries from the caller's rows.
- Every test of the stored-rows change that pins a verb's answer, re-aimed at the closure path.

## Out of scope

- A rewrite that removes the resolved rights from Python. The cold load stays in proportion to the caller's grants, as on the base.
- Several subjects, anonymous, and rights whose differences from the plain union are large: they keep the base's bound path and its cost.
- A listing arm for directories whose children are mostly hidden. It needs a read that stops early and holds its plan; the counts above are its starting point.
- pgvector's filtered index walk. A partial caller's vector leg stays an exact bounded sort, so it never returns a short answer.
- Stacked pull requests 139 and 140, which were cut from an earlier state of the stored-rows change and name what this change removes. In 139, `traverse.py` imports `road_hint_column` and reads `view.materialized` at five places. In 140, `lexical.py` imports `in_materialized_spans_counted` and reads `view.materialized` and `tables.caller_spans` with its columns. Both carry the earlier names `request_rights_materialization`, `materialize_caller`, `should_materialize` and `sweep_stale_caller_spans`.

## Acceptance criteria

Each is a count or a plan shape a test holds, on both engines unless it names one.

1. **Answers.** A differential test compares every read verb against an independent judge for the system actor, anonymous, a named caller of 1, 9 and 1,000 grants, a caller in nested groups, several subjects, an owner, a grant on the root, a grant on a path that does not exist, nested and repeated grants, a posture change in flight, and moved, trashed and restored entries. No difference, and no path returned twice.
2. **No list is sent.** A closure-path statement binds the same number of values for a caller of 9 pieces and of 10,000.
3. **Statements.** Warm `stat` 5, warm `ls` 6, warm `grep` 12, warm lexical search 17, warm `traverse` 8, cold resolution 6. A listing of a directory with hidden directories issues one statement for children and roads together.
4. **Work does not follow the candidates' count times the grants.** On Postgres, for a page of 1,000 candidates, the blocks of a caller of 10,000 grants exceed those of a caller of 10 by no more than 210; from 1,000 candidates to 20,000 the blocks grow as the same statement's with no rights term, within 5%. On SQLite the steps of a scoped page are within 15% from 10 grants to 10,000 and from 1 group to 200.
5. **Plan shapes on Postgres**, each held with fresh statistics, with none and with ten-row statistics, under a custom and a generic plan, run alone six times: the grants are read through `uq_vfs_grants_key` in a node that runs once; no node under a candidate loop reads `vfs_grants` or `vfs_principal_closure`; the enumerate legs are nested loops from the unnested ranges into an index of the entries led by `path`; no sequential scan of `vfs_entries` or `vfs_grants` in a grant leg or in the listing; no temporary block the base's statement does not write. The pins name these properties and not a whole node list: the listing's children read is an index scan or a bitmap scan of the same index by statistics, at the same blocks.
6. **Plan shapes on SQLite**: the text of `EXPLAIN QUERY PLAN` of each closure-path statement is the same before and after `ANALYZE`.
7. **A rights change.** `grant` and `revoke` issue the base's statements and write the base's rows. No task named for rights materialization exists, and an engine registers the listeners the base registers.
8. **Schema.** The three tables are absent, the range type is present on Postgres, the grants key carries the level there, and the format version is 42.
9. **Benchmark.** Against the base, the strict gate passes with no accepted entry. Against the stored-rows head, statements and bytes sent do not rise on any row; the rows named under "Where the design is worst" are expected to show more blocks or steps and are listed with their counts in the result, not accepted silently.

## Risks

- **Only Postgres 16 was measured.** Multiranges exist from 14 and every statement uses only them, `LATERAL`, and row-value comparisons, but plan shapes on 15, 17, 18 and 19 are unmeasured until CI runs them.
- **The aggregate's time.** 16.6 ms per statement at 10,000 grants is invisible in blocks. Two aggregates in index order (points, subtrees) cost 4.5 to 4.8 ms each and are the first refinement.
- **The index-only read.** 78 blocks needs the visibility map set; after a bulk load without a vacuum the read falls back to the heap and costs what the shipped key costs.
- **Size.** A multirange is one value, capped at 1 GB. It is reached only at millions of grants in one scope, where the resolver's own copy in memory is the earlier limit.
- **The differences.** The closure path is exact only if the final rights equal the plain union plus and minus the bound pieces. The resolver computes the pieces from both sides, so a mistake shows as a difference in criterion 1, not as a silent wrong answer.
- **The everyone leg without statistics.** The enumerate statement's leg for rows everyone may read is the base's. With no statistics it becomes a sequential scan of the entries: 28,553 more blocks at every caller size on the spike corpus (40,047 against 11,494 at 1 grant, 110,232 against 81,677 at 10,000), which is the table. Fencing it per level was measured and is worse with statistics. The base and the stored-rows head share it; it is recorded here and not fixed by this change.
- **The heap's order.** Candidate reads cost 29 blocks per 1,000 rows while the spike corpus sat in path order and 1,032 after 160,000 of its rows were rewritten. Every count of the rights term above is a difference that held on both.
- **The mistakes the spikes made**, each needing its test: a row-value upper bound that is no stop for an index read, a null owner, and the root's bounds in three places.
- **End-to-end counts are predictions.** No production code exists, so the per-verb counts against both baselines are spike constants applied to the baselines' own numbers.

## Choices closed on review, before the build

- **The rows that cost more than the stored rows are accepted.** The stored copy was flat in the caller's grants because it was a second copy; the group grant that rewrote it for every member is the price that is not paid again. On Postgres the unscoped heavy caller pays about 8 blocks per 1,000 grants. On SQLite it pays about what the base pays. The listing of a mostly hidden directory costs its children, 85 to 93% under the base. The per-candidate seek on SQLite and the second listing arm are not built and are not specified here.
- **The gate is the base.** The strict gate is held against the base with no accepted entry. The comparison against the stored-rows head is run and reported row by row, and does not gate: that head is the design this change removes.
- **The vector leg's one statement for grant clauses is not in this change.** It is a question of ranked search under a filter, it meets the path-ordered chunk ordinals of the stacked search change, and it is specified with them.
- **The listing statement lands last and alone.** It is the largest statement of the change and the one no random world has yet judged. Its differential test, on both engines, with hidden directories, names whose bytes sort around `/`, trashed rows, owners and every everyone level, is written and seen failing before it. It is built from the same named parts on both engines (the child of a path, the walk step, the probe beneath a child), not as one string per engine. If it cannot be made exact under that test it is left out, the listing keeps the base's road check, and the counts of that are reported.
- **The differential test forces what the random worlds missed.** Grants on a name and on the same name followed by `0`, held by one principal and by two; a granted prefix that is another's point or subtree bound; the root with each.

## Prior art

[The study of 2026-12-17](../research/2026-12-17-no-project-studied-keeps-a-per-caller-copy-of-grants-as-the-truth-a-check-reads.md), in five parts, informed four decisions. Part 4, on row filters through membership in Postgres, found that such a filter is cheap only when the caller's side is evaluated once per statement, written in the statement and not as a row-security policy: decision 1 is that shape, and the per-candidate probe it warns against is the rejected alternative with its count. Part 3, on file-sharing products, found that each resolves the caller to a small set of subtree roots and then reads inside them with no per-row check: decision 2 is that shape, with the collapse done by the multirange. Part 2, on per-user access tables, records the cost of keeping one current (one user authorized on about 47,000 projects, one group move that expands to 201,000) and that GitLab now answers its single-object check from the object's ancestors: the first is the case for the deletion, and the second is the per-candidate seek measured and rejected in decisions 1 and 11. Part 5, on ranked search under a filter, found that pgvector's filtered index walk can stop early and return a short answer: decision 7 keeps the exact sort.
