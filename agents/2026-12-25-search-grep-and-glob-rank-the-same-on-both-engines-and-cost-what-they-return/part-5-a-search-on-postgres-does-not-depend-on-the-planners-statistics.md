# A search on Postgres does not depend on the planner's statistics

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. It is part 5 of [the plan](plan.md), which serves spec 9 of [the ten](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) and story E4 of [the roadmap](../../context/standards/roadmap.md). Its sources are [the draft on stable answers across `ANALYZE`](../2026-12-04-search-on-postgres-answers-the-same-before-and-after-the-store-is-analyzed/spec.md), [the draft on a partial caller's search](../2026-12-04-a-partial-callers-search-reads-the-vector-index/spec.md) and what [the Postgres ranking pin](../2026-11-24-the-postgres-ranking-pin-holds-under-load/spec.md) left open. It rests on [part 3](part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md) and [part 4](part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md), and is built after both.

## The outcome wanted

A caller searches a store on Postgres and gets the ranking that the files give. Gathering the planner's statistics does not change it.

- **The same files, index and caller give the same vector ranking before and after `ANALYZE`.** Today three of the forty golden queries change their ordered top ten.
- **A small store ranks as SQLite does.** Up to 20,000 readable chunks, the vector leg reads every one and sorts them exactly.
- **A large store is always read through its vector index**, at settings that vfs declares. This holds for a caller with partial rights too, in one statement whatever the number of grants.
- **The answer says how it was read.** `legs["vector"]["tier"]` names what ran, and `legs["vector"]["cut"]` is true where the walk ended before it filled its window. Where that left the answer's vector leg short, a `truncated` record says so.
- **A `rebuild` leaves the planner informed.** It ends by analyzing the tables it wrote.
- **The quality pins run on the path a caller gets**, with no engine setting of their own.

It is seen by searching a store, running `ANALYZE`, and searching again. The rows, their order and `legs` are equal.

## Builds on

- **[Part 3](part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md), a draft, not built.** Its decision 3 adds a last field, `ranks_by_meaning: bool`, to `VectorLeg`, and filters the vector hits directly before `_fuse`. Its decision 4 makes that a rule by file. Its decision 15 deselects the potion tests by a marker where the model is not cached, and removes `_embedders()` from the harness.
- **[Part 4](part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md), a draft, not built.** Its decision 9 admits a doc row only where its entry is `encoded` and `indexable`. Its decision 13 keeps a partial caller's `n_docs` a count of what that caller can read. Its decision 14 leaves a whole caller's `n_docs` as the stored count. Decision 1 here reads those two counts.
- **The inner read with ties, built on `dev`**, from [its own spec](../2026-12-04-the-vector-leg-reads-its-index-on-every-supported-postgres-version/spec.md): `nearest(..., approximate=True)` (`src/vfs/storage/backends/database/distance.py:49`). An index can serve it on every supported version.
- **The rights test as one predicate, built on `dev`**: `Visibility.row_predicate()` (`src/vfs/storage/backends/database/rights.py:1048`). `grep` and the scope reads use it already.
- **[The other half's plan](../2026-12-25-both-engines-hold-at-the-reference-scale-and-every-failure-is-a-classified-answer/plan.md)** edits other fields of `dialects.py`. Neither waits for the other.

Part 7 waits on this part. It reads the `cut` flag of decision 6 and does not deepen a cut walk.

## Terms

- **A chunk**: a piece of a file's text that has one vector.
- **The exact read**: every readable chunk is compared with the query, and the nearest are kept.
- **The index walk**, or **walk**: a read through pgvector's HNSW index, a graph of near vectors. It is fast and approximate: it can miss a near chunk.
- **The window**: how many chunks one read asks for. It is ten times `limit`, and at least 100.
- **Candidates**: the size of the list a walk keeps while it searches the graph, pgvector's `hnsw.ef_search`. More candidates miss less and read more.
- **A whole caller** can read everything. **A partial caller** is one whose rights are a set of grants.
- **A page**: 8 KB of the database, counted each time a statement touches it.
- **A cut walk**: one that answered fewer rows than its window.

## What the code does today

- **The tier is a possibility and not a fact.** `vector_leg_for` names `native_ann` where the mount has a usable index (`src/vfs/storage/backends/database/embed.py:699-704`). The planner then picks the index or a sort from its statistics. `legs` reports `native_ann` in both cases. READ.
- **Statistics move answers.** EXECUTED, on the 1,540 chunks of the golden corpus, [output](probes/part-5/what_the_product_answers_around_an_analyze_output.md). An `ANALYZE` moved the ordered top ten of 3 of 40 queries, q16, q27 and q39. On a new connection for each query, 3 of 40 already differed from the recorded pin before the `ANALYZE`; the server's autovacuum was on. An earlier run of the same probe, whose output is not kept, moved none, so the moment is not fixed.
- **An exact read matches SQLite.** EXECUTED, same probe: read by an order that no index serves, 0 of 40 queries differ from the recorded pin, before and after `ANALYZE`.
- **The walk runs at the engine's defaults**, 40 candidates, 20,000 rows and one `work_mem` of 4 MB. vfs sends `hnsw.iterative_scan` alone (`dialects.py:470`). READ.
- **A partial caller never walks.** `walked` is false wherever the caller has rights clauses, and the leg sends one statement for each clause (`src/vfs/storage/backends/database/search.py:756-763`). READ. EXECUTED on 3,000 files with 1,500 single-file grants: 16 statements. A draft on the unmerged branch `origin/claude/pensive-pasteur-uxfqb3` (`agents/2026-12-17-a-partial-callers-vector-search-sends-statements-that-do-not-grow-with-its-grants/spec.md`) measured 122 statements and 5.9 MB at 10,000 grants.
- **A short list is read as the end of the index.** The loop stops where `len(found) < window` and records nothing (`search.py:784-796`). READ.
- **A rebuild leaves no statistics.** EXECUTED, [output](probes/part-5/what_a_rebuild_leaves_for_the_planner_output.md): all eleven tables it wrote read as never analyzed.
- **The pin avoids the product's path.** `EXACT_VECTOR_SCAN` turns index scans off for the whole connection (`tests/ranking/pins.py:39`). READ.

## The problem

The planner decides an answer. A plan may change how long a search takes. Here it changes which files come back, because one of the two reads is approximate. Autovacuum gathers statistics at a moment nobody picks, so the ranking can change with no write.

The walk itself is also too narrow at size. EXECUTED, [output](probes/part-5/what_a_walk_costs_and_recalls_output.md): at 100,000 chunks and 40 candidates it finds 118 of the 200 nearest chunks that twenty top tens hold.

The partial caller has the opposite fault. At the reference scale there are about 100,000,000 chunks and 150,000 calls a day. A caller who can read half of them compares fifty million vectors for one search. That breaks the rule that a read costs what it returns.

## Decisions

### Which read runs

### 1. vfs chooses the read from two chunk counts, and the planner never does

Decided 2026-12-25, as the plan rules. Two counts are in hand in `search_rows` before the vector leg runs. `corpus` is `stats.n_docs` as `lexical_stats` answers it. `readable` is `lexicon.stats.n_docs` for a partial caller, and `corpus` for a whole one. `corpus` is kept in a local before `stats` is replaced by the partial caller's.

`IndexWalk.serves(corpus, readable)` answers whether to walk:

```python
def serves(self, corpus: int, readable: int) -> bool:
    if readable <= self.exact_chunks:
        return False
    return readable * self.readable_share >= 1 << (corpus - 1).bit_length()
```

- **At or below 20,000 readable chunks the read is exact.** This is `exact_chunks`.
- **Above it, the read walks where the caller can read at least one hundredth of the store.** This is `readable_share = 100`. A whole caller always passes.
- **A partial caller below that share gets the exact read.**
- **With no published index both counts are 0, and the read is exact.**

Reason for 20,000: an exact read there costs about what a walk does at the default embedder's 256 numbers. EXECUTED, [output](probes/part-5/what_a_wider_vector_reads_output.md) and the walk probe: an exact read touches 0.16 pages a chunk at 64 numbers, 0.25 at 256 and 3.1 at 1,536. A walk at 400 candidates touches 3,100 to 7,200 pages at every size and width tried. So 20,000 chunks are about 5,000 pages at 256 numbers.

Reason for one hundredth: a walk under a filter visits about window ÷ share rows, at about 12 pages each. An exact read of selected chunks touches about 4.6 pages a chunk. At one hundredth the two meet near 2,000,000 chunks, where one hundredth is 20,000. It is also part 7's share.

Reason for the power of two: a partial caller sees its own exact `n_docs` in `lexical_stats`, and sees the tier. If the test used the exact size of the store, a caller adding files one by one could read the hidden count at the moment the tier changed. Rounded up, the change tells it only which power of two the store is under.

The counts include chunks with no vector yet, and for a whole caller also superseded text. Both only move a store across the line slightly early.

### 2. The exact read orders by the distance plus zero

Decided 2026-12-25: `cosine_distance` gains a keyword, `indexed: bool`, with no default. On Postgres `indexed=False` gives `(embedding <=> query) + 0`. The leg passes whether it walks. SQLite ignores the keyword.

Reason: no index holds that expression, so the planner cannot serve the order from the vector index. EXECUTED: at every size from 1,540 to 100,000 chunks, before and after `ANALYZE`, the exact read never used it. No setting is sent, so the planner stays free to pick how the rows are found.

This covers small stores, the narrow rung, and each clause's statement of a partial caller. They keep the two-key `LIMIT` and its bounded sort.

### 3. A walk is one statement for any caller

Decided 2026-12-25: a walk is `nearest(base, ..., approximate=True, window)`. For a partial caller `base` carries `view.row_predicate()` in its `WHERE`. It is one statement whatever the number of grants. On both engines the predicate is never `None` for a partial view, because each profile has a `range_source`; an `assert` narrows it. Where the leg walks, the fenced set and the clauses are not built.

`view.holds` still judges each row that comes back, as today. The rights test in SQL is for filling the window, and the test in Python stays the gate.

EXECUTED on 3,000 files: with 1, 50 and 1,500 grants the walk was one statement, always used `ix_vfs_chunks_embedding`, and gave the same top ten as today's read. With 1,500 grants it touched 2,702 pages against 8,072.

SQLite never walks, so its fenced set is unchanged.

### 4. A walk's settings are declared beside each other and grow with the window

Decided 2026-12-25: `dialects.py` gains a `NamedTuple`, `IndexWalk`, and `DialectProfile` gains `index_walk: IndexWalk | None = None`. Only `POSTGRESQL` sets it. Its fields and defaults:

| Field | Value | What it gives |
|---|---|---|
| `exact_chunks` | 20,000 | decision 1 |
| `readable_share` | 100 | decision 1 |
| `candidates_per_row`, `candidates_most` | 4, 1,000 | `hnsw.ef_search = min(1000, 4 × window)` |
| `rows_per_row`, `rows_most` | 400, 100,000 | `hnsw.max_scan_tuples = min(100000, 400 × window)` |
| `row_bytes` | 512 | the memory a visited row is given |
| `before`, `after` | the two statements of decision 5 | |

So a window of 100 walks with 400 candidates, at most 40,000 rows and 20 MB. A window of 400, the second probe, has 1,000 candidates, 100,000 rows and 51 MB.

- **Candidates.** 1,000 is pgvector's own most. EXECUTED: at 100,000 chunks, 400 candidates find 198 of the 200 nearest, 200 find 193, and 100 find 168. On five separate builds of the golden index, 400 candidates found every one of the 400 top-ten chunks each time ([output](probes/part-5/what_five_builds_of_the_index_recall_output.md)).
- **Rows.** A scope at one hundredth needs 100 × window rows on average. EXECUTED at 100,000 chunks: readable chunks spread at random took 8,952 on average and 10,868 at most. The chunks of two documents, which lie together in the graph, took 11,773 and 20,188. Four times the average leaves room for twice the worst seen.
- **The most.** Above a window of 250 the room shrinks. At 500, the window of fifty results, 100,000 rows are twice the average. A walk that needs more is reported as cut.
- **Memory.** EXECUTED: 4 MB stopped a walk at 20,393 to 21,532 rows and 8 MB at 42,676 to 43,408, about 200 bytes a row. 512 leaves room, so the row cap ends a walk and not the memory.

### 5. The settings are sent in one statement before each walk, and the sort is given back after

Decided 2026-12-25: `before` is one `SELECT` of `set_config(name, value, true)` calls, run before each probe with its window's numbers bound as text. `true` limits each to the transaction.

```sql
SELECT set_config('hnsw.iterative_scan', 'relaxed_order', true),
       set_config('hnsw.ef_search', CAST(:candidates AS text), true),
       set_config('hnsw.max_scan_tuples', CAST(:rows AS text), true),
       set_config('hnsw.scan_mem_multiplier', CAST(least(1000, greatest(1, ceil(
           CAST(CAST(:bytes AS text) AS numeric) / pg_size_bytes(current_setting('work_mem'))))) AS text), true),
       set_config('jit', 'off', true),
       set_config('enable_sort', 'off', true)
```

- `enable_sort` off makes the index the only cheap way to order the inner read. EXECUTED: every walk used the index, from 1,540 to 100,000 chunks, before and after `ANALYZE`.
- `jit` off, because on 17 and older a disabled sort adds a large cost that would start the compiler. INFERRED from how those versions price a disabled node.
- The memory is a multiple of `work_mem`, which a host may have changed, so the statement divides by the setting in force. Zero is not possible: the engine's least `work_mem` is 64 kB.

`after` is `SET LOCAL enable_sort TO DEFAULT`, run once when the leg's last probe is done, so later statements of the call may sort. An error or a cancellation ends the transaction, which drops every setting.

EXECUTED on asyncpg and psycopg: the statement binds, and `enable_sort` reads `on` after. EXECUTED, [output](probes/part-5/whether_settings_hold_on_a_new_connection_output.md): sent on a connection that has not loaded pgvector, the settings hold once it loads, and are gone after the transaction.

### 6. The leg answers what ran, and whether it was cut

Decided 2026-12-25: `VectorLeg` loses `tier` and `prelude` and gains `walkable: bool`, true where the mount has an index that can serve: provisioned, within 2,000 numbers, on pgvector 0.8 or newer. `vector_leg_for` fills it from the test it makes today. Part 3's `ranks_by_meaning` stays the last field. `PGVECTOR_ITERATIVE_SCAN` is removed.

The leg walks where `vector.walkable`, the profile's `index_walk` is set, the scope is not on the narrow rung, and `serves` says yes. `search_rows` computes the last and passes one argument, `walk: IndexWalk | None`, to `_vector_leg`.

`_vector_leg` answers a `NamedTuple`, `_VectorRead(hits, rows, completed, walked, cut)`. `search_rows` writes `legs["vector"]` with two values from it:

- `tier` is `native_ann` where the leg walked, and `native_exact` otherwise. The narrow rung and a small store now say `native_exact`.
- `cut` is a new boolean. It is always present where the leg ran.

### 7. A walk that answers fewer rows than its window is cut, and is not deepened

Decided 2026-12-25, as the plan rules: `cut` is `walked and len(found) < window`, on the rows as fetched. The engine does not say why a walk stopped, so a short one is never read as the end of the index. The second probe is not sent after a cut one. A walk that filled its window and left too few entries after the gates still deepens once, as today.

Where the leg was cut and left fewer than `limit` entries, `search_rows` appends `("vector walk's end", {"window": window, "found": len(vector_hits)})` to its truncations. `_truncation_record` turns it into a `truncated` warning, "at the vector walk's end; " and the usual guidance. `found` counts only rows the caller may read. It is taken before part 3's rule, since it describes the walk. Part 7 may reshape this record.

An exact read is never cut, so a store of 20,000 chunks or fewer never carries it.

### The statistics

### 8. A rebuild on Postgres ends by analyzing the tables it wrote

Decided 2026-12-25: `DialectProfile` gains `rebuild_analysis: str | None = None`, a statement with a `{table}` place. `POSTGRESQL` sets `ANALYZE (SKIP_LOCKED) {table}`. `rebuild()` in `maintenance.py` runs it after retention, inside the lease, on eleven tables: entry, content, fresh, chunks, segments, edges, posting list, lexical docs, df and postings, and signals. The name is formatted by the dialect's identifier preparer.

- Each table is a transaction of its own, through `execute_maintenance`. The loop stops where the lease is lost.
- It runs only on a pass that succeeded.
- A failure is a warning, and the pass stays a success: its index is published. One record covers all tables, of the first failure's kind, with `data={"leg": "statistics", "failed": n}`, and "the planner's statistics were not gathered for n tables; the engine gathers them on its own timer".
- `refresh` does not analyze. Autovacuum serves it.

Reason: decisions 1 to 5 make the vector answer independent of statistics, but not its cost. EXECUTED: one caller's exact read touched 6,572 pages before `ANALYZE` and 569 after. Every other read of a fresh store gains too.

EXECUTED: the lock it takes is `SHARE UPDATE EXCLUSIVE`. It ran beside an open write and an open read. Beside a session that held the same lock it skipped and did not wait. A role that does not own a table gets no error and gathers nothing.

This departs from the sentence in `dialects.py:334` that Postgres "needs none of ours". That holds for organic growth and not for the minute after a rebuild.

### The pins

### 9. The pins run on the product's own path, and the exact scan is the referee

Decided 2026-12-25: `EXACT_VECTOR_SCAN` is deleted. The Postgres hybrid pin uses a storage with no engine arguments, before and after `ANALYZE`. The golden corpus is 1,540 chunks, so the product reads it exactly and must equal the pin SQLite recorded.

The walk is pinned beside it. With `exact_chunks` set to 0 on the profile, the product's own statements walk the golden corpus, and at least 390 of the 400 exact top-ten chunks must come back. Five builds gave 400 each; the ten allowed are for the random levels of a graph. This replaces `HNSW_RECALL_FLOOR`, which was 340 at the engine's defaults.

### 10. The fused ranking may fall at most 0.005 below the words alone, for the harness's embedders

Decided 2026-12-25: the harness asserts nDCG@10 of the fused ranking ≥ that of the words − 0.005, for the hash embedder at 256 numbers and for potion where its model is cached. The number is `GATE`, which the harness holds already.

EXECUTED, [output](probes/part-5/what_the_fused_ranking_scores_output.md): the words score 0.7589. At 256 numbers the fused ranking scores 0.7692, and 0.7693 under part 3's rule. The recorded potion number is 0.7809.

**The 64-number hash embedder does not pass, and is not gated.** It scores 0.7470, and 0.7481 under part 3's rule, which is 0.0108 below. It exists to pin an order cheaply, and no host is told to use it. A gate over it would fail on the day it was written.

## Cost

All of it rides on the ranked searches, under a tenth of 150,000 verb calls a day: at most 15,000.

| Read | Statements | Bound |
|---|---|---|
| Exact, whole caller | 1 a probe | 20,000 chunks: about 3,200 pages at 64 numbers, 5,000 at 256, 62,000 at 1,536 |
| Exact, partial caller, at or below 20,000 readable | one for each rights clause, a probe | the clauses, packed by the parameter budget: 16 at 1,500 single-file grants, 122 at 10,000 |
| Exact, partial caller, above it and below the share | the same | the readable chunks, at most one hundredth of the store rounded up: about 1,340,000 at 100,000,000 |
| Walk, any caller | 2 a probe, 1 after: 3 or 5 | 40,000 rows then 100,000 |

- **The usual walk** of a whole caller touched 3,100 to 7,200 pages from 2,500 to 100,000 chunks. It does not follow the size of the store.
- **The worst walk** visits 100,000 rows, about 1,200,000 page touches, once in a search. The row cap bounds it. It takes a scope or a caller near the smallest share.
- **The third row is the weak one.** 1,340,000 chunks are about 6,000,000 page touches. It is what such a caller pays today, and its word search reads the same visible set already, which the plan leaves open. It is not made worse.
- **Memory**: at most 51 MB for one walk, on the server, freed at its end. At a peak of 20 calls a second under a tenth are searches, so a few stand at once.
- **The counts of decision 1** add no statement.
- **The analysis** is per corpus, once a day. It samples 30,000 rows a table at the engine's default target, so eleven short transactions and at most about 330,000 pages. Its lock stops no read and no write.
- **No other lock is taken.** A read still waits on nobody.

## Left as it is

- **SQLite.** It has no index walk, and its answers and statements do not change.
- **The narrow rung** of 5,000 entries, the depth of a probe and the ceiling of `search`: part 7.
- **The build parameters of the index**, `m` and `ef_construction`. Changing them is a new index on every store.
- **`ann_honours_scope`** and the `scoped` argument. pgvector honours a scope and nothing reads them differently.
- **`jit` and the plan settings of partial reads** (`range_settings`), sent as today.
- **An answer still changes when a rebuild makes a new graph**, above the count. The graph's levels are drawn at random. At 400 candidates the effect is small, and `ANALYZE` never causes it.
- **Hidden files shape the graph.** Above the count, which of a caller's own chunks a walk misses, and whether it is cut, can depend on files the caller cannot read. No hidden row, name or count is returned. Any index shared between callers has this.

## Tests

Each is written first and fails on `dev`. Those marked Postgres carry the `postgres` marker and run in the engine leg on 15 to 19.

`tests/storage/database/test_dialects.py`:

- `TestIndexWalk::test_the_count_and_the_share_choose_the_read`: `serves` at 20,000 and 20,001 readable, for a whole caller, at one hundredth of a power of two and one below it, and at 0 and 0.
- `TestIndexWalk::test_the_tier_changes_only_with_the_power_of_two_of_the_store`: for one `readable`, every `corpus` from 2^21 + 1 to 2^22, sampled, gives one answer.
- `TestIndexWalk::test_the_settings_grow_with_the_window_to_their_most`: windows 100, 250, 400 and 5,000.

`tests/storage/database/test_vector_leg.py`:

- `TestTheWalk::test_a_walk_is_one_statement_between_its_settings`, on SQLite under a profile whose `index_walk` has `exact_chunks=0` and harmless statements, so that the branch is covered with no server: a whole and a partial caller each send `before`, one read, `after`.
- `TestTheWalk::test_a_short_walk_is_cut_and_not_deepened`: the same profile and a scope with fewer chunks than the window. One read, `cut` true, and one `truncated` record.
- `TestTheWalk::test_a_small_store_is_read_exactly_and_says_so`, over SQLite and `ENGINE_LEGS`: `tier` is `native_exact`, `cut` is false, no record.
- `TestTheWalk::test_a_hidden_half_changes_no_field_of_the_answer`, over SQLite and `ENGINE_LEGS`: the leak test. Two stores hold the same readable files, one also a hidden half within the same power of two. Read exactly, and on Postgres walked with `exact_chunks=0`: the rows, `legs` and the records are equal, and no hidden path appears.
- `TestTheStatement::test_the_exact_order_is_one_no_index_holds`: the compiled Postgres text has `+ 0` where `indexed=False`, and has not where it is true.
- `TestReferee::test_the_engines_order_is_the_rust_kernels_order` is widened to SQLite and `ENGINE_LEGS`.

`tests/storage/test_conformance.py`, Postgres:

- `TestPostgresRankingPin`: both tests, with no engine arguments, and a third, `test_an_analyze_moves_no_answer`: one store, forty queries, each on a new connection, before and after `ANALYZE`. Rows, order and `legs` are equal.
- `TestPostgresHnswRecall::test_the_products_walk_returns_the_exact_nearest_chunks`: decision 9's floor of 390.
- `TestPostgresVectorPlan::test_a_walk_reads_the_index_for_any_caller`: `exact_chunks=0`; a whole caller, one with 50 grants and one with 1,000; before and after `ANALYZE`. One statement each, and the plan names the index.
- `TestPostgresVectorPlan::test_an_exact_read_never_reads_the_index`: the same stores at the shipped count.

`tests/storage/database/test_indexing.py`:

- `TestRebuildAnalysis::test_a_rebuild_ends_by_analyzing_what_it_wrote`, Postgres: `reltuples` is 0 or more for all eleven tables. After a `refresh` alone no `ANALYZE` was sent.
- `TestRebuildAnalysis::test_a_failed_analysis_is_a_warning`, on SQLite under a profile whose statement is not valid SQL: the rebuild is a success with one warning, `failed` 11.
- `TestRebuildAnalysis::test_a_lost_lease_stops_the_analysis`, on SQLite: the lease is lost at the first table, and no second is sent.

`tests/ranking/test_harness.py`:

- `TestHybridArms::test_the_fused_ranking_holds_beside_the_words`, for `hash` and `potion`: decision 10.

**Existing tests that change.** `TestTiers` in `test_vector_leg.py` asserts `leg.tier` and `leg.prelude`, and asserts `walkable` instead. The test at `test_vector_leg.py:188` that plants a prelude is replaced by the first of `TestTheWalk`. Case 3 of the partial view test (`:447`) sets `walkable=True` and stays exact. In `test_conformance.py`, `test_the_vector_statement_reads_the_hnsw_index` and `TestPostgresVectorTies` hold 2,000 and 2,300 chunks, so they set `exact_chunks=0`. Their `capture` helpers keep statements that start with `SET LOCAL`; they must keep the `SELECT set_config(` one with its parameters too. `test_vector_native.py:61`, `:68` and `test_sqlite_vec.py:271` pass `indexed`.

## Scope

**In.** Under `src/vfs/storage/backends/database/`: `search.py` (`VectorLeg`, `_vector_leg`, its call and its `legs`), `embed.py` (the end of `vector_leg_for`), `distance.py`, `dialects.py` (the vector fields and `rebuild_analysis`), `maintenance.py` (the end of `rebuild`). `tests/ranking/` and the test files above. The documentation below.

**Out.**

- Scoped searches that come back short, and the depth: part 7.
- Which rows the vector leg may add: part 3. The word ranking: part 4.
- The transactions and the lease of a pass: part 5 of the other half.
- A partial caller's word search, which reads its whole visible set: the plan's first choice.
- `tree` before a store is analyzed: part 10 of the other half.

No table changes, and `SCHEMA_FORMAT_VERSION` stays.

## What the docs must say

- [The page of results](../../documentation/reference/python-api/results.md), at `legs`: the vector leg's `tier` is what ran, `native_exact` or `native_ann`; `cut` says that a walk ended before it had all it asked for; what to do is to narrow the scope or ask for more.
- [The page on production](../../documentation/how-to/take-vfs-to-production.md): on Postgres a search over more than 20,000 chunks reads through the vector index and is approximate. One such search may take about 50 MB on the server. A `rebuild` ends with `ANALYZE`, which gathers nothing unless the role vfs connects as owns the tables.
- The docstrings of `_vector_leg`, `VectorLeg`, `nearest`, `cosine_distance`, `rebuild` and the module `search.py`. In `DialectProfile`: `vector_distance`, whose "an index the planner may use" becomes an index vfs chooses; `statistics_listing`; and the two new fields.
- `SupportsRebuild` in `protocol.py`: a rebuild leaves the engine's statistics gathered where the engine needs that.

## Earlier decisions this reverses

- **The source draft's recommended option**, the index at every size. The plan reverses it: a small Postgres store would rank unlike SQLite.
- **E4's fourth acceptance line**, that the tier equals `native_` and the profile's `vector_distance` on every leg. A small store on Postgres now says `native_exact`, because that is what ran.
- **Decision 3 of [the inner-read spec](../2026-12-04-the-vector-leg-reads-its-index-on-every-supported-postgres-version/spec.md)**, in part: a partial caller's statement may now take the inner read, where it walks.
- **The exact scan forced by an engine setting**, from [the ranking pin](../2026-11-24-the-postgres-ranking-pin-holds-under-load/spec.md).

## Not checked

- Postgres 15, 17, 18 and 19. Every run was on 16 with pgvector 0.8.0. The engine leg covers the rest.
- More than 100,000 chunks. The meeting point near 2,000,000 is arithmetic from the pages a row.
- Recall with vectors that carry meaning. Every run used hash vectors; potion is not cached on this machine.
- The memory of a visited row at 400 and 1,000 candidates on a large store. It was measured at 200, and at 10,000 rows a walk at 400 fitted in 2 MB.
- The exact read of a partial caller between 20,000 chunks and the share, at size.
- A walk over deleted files, which are few in the graph. It is expected to end cut more often.
- pgvector does not index a zero vector under cosine. An exact read drops one too, as its distance is not a number.
- The scores after parts 3 and 4. The gate of decision 10 is measured again when this part is built.

## Choices to confirm

- **20,000 chunks as the count.** Taken because the two reads cost about the same there at 256 numbers. At 1,536 numbers an exact read of 20,000 chunks touches about twelve times the pages a walk does; a count that shrinks with the width would even that out, and would make the width change which read answers. It is one number.
- **400 candidates for the usual window.** 200 read about 40% fewer pages at 100,000 chunks and found 193 of 200 against 198.
- **100,000 rows and 51 MB as the most of one walk.** A host with a small server may want less. It is a field of the profile and not an option of the storage, so an option can be added later.
- **The store's size is rounded up to a power of two** before it is compared. The other side is the exact size, which a caller could then find out.
- **The 64-number hash embedder is outside the quality gate**, since it falls 0.0108 under part 3's rule. The other side is a wider allowance for it alone.
- **A failed `ANALYZE` is a warning on a pass that succeeded.** The other side is silence, since autovacuum follows.

## One line

vfs, and not the planner, decides from two chunk counts whether a Postgres search compares every readable chunk or walks the vector index at declared settings; it says which it did and when a walk was cut, and a rebuild ends by gathering the statistics that now change only the cost.
