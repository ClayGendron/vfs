# A search on Postgres does not depend on the planner's statistics

Written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-5-spec-review.md) is answered in the text. Nothing is built. It is part 5 of [the plan](plan.md), which serves spec 9 of [the ten](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md) and story E4 of [the roadmap](../../context/standards/roadmap.md). Its sources are [the draft on stable answers across `ANALYZE`](../2026-12-04-search-on-postgres-answers-the-same-before-and-after-the-store-is-analyzed/spec.md), [the draft on a partial caller's search](../2026-12-04-a-partial-callers-search-reads-the-vector-index/spec.md) and what [the Postgres ranking pin](../2026-11-24-the-postgres-ranking-pin-holds-under-load/spec.md) left open. It rests on [part 3](part-3-the-embedder-is-named-in-one-string-and-its-vectors-add-no-unrelated-file.md) and [part 4](part-4-the-word-ranking-is-exact-and-counts-only-what-the-caller-can-read-now.md), and is built after both.

## The outcome wanted

A caller searches a store on Postgres and gets the ranking that the files give. Gathering the planner's statistics does not change it.

- **The same files, index and caller give the same vector ranking before and after `ANALYZE`.** Today three of the forty golden queries change their ordered top ten.
- **A small store ranks as SQLite does.** Up to 20,000 readable chunks, as the index counts them since the last rebuild, the vector leg reads every one and sorts them exactly.
- **A large store is read through its vector index**, at settings that vfs declares. This holds for a caller with partial rights too, in one statement whatever the number of grants, unless that caller reads under about one chunk in 250.
- **The answer says how it was read.** `legs["vector"]["tier"]` names the read; for a partial caller it names the read that the two counts chose, whatever the scope. `legs["vector"]["cut"]` is true where the leg did not read all it was asked for. Where that left the answer's vector leg short, a `truncated` record says so.
- **What a partial caller is told of the vector leg does not follow the number of hidden files**, in the store or in the scope. `tier`, how many chunks the leg read, `cut` and the record depend on the readable files, and on the power of two that the store's size is under. The few near chunks that a filled walk misses are the one exception, and Left as it is names it.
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
- **A short walk**: one that answered fewer rows than it was asked for.
- **The room**: how many times the average number of rows a walk may visit before its cap ends it.
- **The narrow rung**: how a scope of at most 5,000 entries is read today, by the list of its entry ids. A wider scope, or none, is on the **wide rung**. The 5,000 are counted without rights, hidden entries included.
- **`store`**: the number of chunks in the index, superseded text included, rounded up to a power of two.

## What the code does today

- **The tier is a possibility and not a fact.** `vector_leg_for` names `native_ann` where the mount has a usable index (`src/vfs/storage/backends/database/embed.py:699-704`). The planner then picks the index or a sort from its statistics. `legs` reports `native_ann` in both cases. READ.
- **Statistics move answers.** EXECUTED, on the 1,540 chunks of the golden corpus, [output](probes/part-5/what_the_product_answers_around_an_analyze_output.md). An `ANALYZE` moved the ordered top ten of 3 of 40 queries, q16, q27 and q39. On a new connection for each query, 3 of 40 already differed from the recorded pin before the `ANALYZE`; the server's autovacuum was on. An earlier run of the same probe, whose output is not kept, moved none, so the moment is not fixed.
- **An exact read matches SQLite.** EXECUTED, same probe: read by an order that no index serves, 0 of 40 queries differ from the recorded pin, before and after `ANALYZE`.
- **The walk runs at the engine's defaults**, 40 candidates, 20,000 rows and one `work_mem` of 4 MB. vfs sends `hnsw.iterative_scan` alone (`dialects.py:470`). READ.
- **A partial caller never walks.** `walked` is false wherever the caller has rights clauses, and the leg sends one statement for each clause (`src/vfs/storage/backends/database/search.py:756-763`). READ. EXECUTED on 3,000 files with 1,500 single-file grants: 16 statements. A draft on the unmerged branch `origin/claude/pensive-pasteur-uxfqb3` (`agents/2026-12-17-a-partial-callers-vector-search-sends-statements-that-do-not-grow-with-its-grants/spec.md`) measured 122 statements and 5.9 MB at 10,000 grants.
- **A short list is read as the end of the index.** The loop stops where `len(found) < window` and records nothing (`search.py:784-796`). READ.
- **A walk that its row cap ends counts the hidden files.** It visits about as many rows as the cap allows and answers the readable ones among them. EXECUTED by a prototype with the cap planted at 2,000, [output](probes/part-5/hidden-files/what_a_short_walk_tells_of_hidden_files_output.md): for one caller of 1,000 files and a window of 1,000, eight walks found 990 to 997 rows beside 3,200 hidden files, and 926 to 965 beside 7,000. Under a search for the 50 `.md` files among them they found 47 to 50, and 43 to 48. A leg that walks for a partial caller must not answer that number.
- **The rung of a scope already follows hidden files.** `narrow` is `len(allow) <= SCOPE_ID_BUDGET` (`search.py:741`), and `allow` is counted with no view (`pathterms.py:181`). READ. `tier` does not follow it on `dev`, but the number of probes does: the narrow rung sends one and the wide rung two. EXECUTED, [output](probes/part-5/hidden-files/what_the_rung_of_a_scope_tells_of_hidden_files_output.md), with the rung planted at 40: the same 20 readable files and the same search gave 0 vector hits beside 14 hidden files and 10 beside 40.
- **The stored count holds superseded text.** EXECUTED, [output](probes/part-5/what_a_store_of_rewritten_files_counts_output.md): thirty one-chunk files, rewritten and refreshed five times, read as 180 to a whole caller and 30 to a partial one. A rebuild put the first back to 30.
- **A rebuild leaves no statistics.** EXECUTED, [output](probes/part-5/what_a_rebuild_leaves_for_the_planner_output.md): all eleven tables it wrote read as never analyzed.
- **The pin avoids the product's path.** `EXACT_VECTOR_SCAN` turns index scans off for the whole connection (`tests/ranking/pins.py:39`). READ.

## The problem

The planner decides an answer. A plan may change how long a search takes. Here it changes which files come back, because one of the two reads is approximate. Autovacuum gathers statistics at a moment nobody picks, so the ranking can change with no write.

The walk itself is also too narrow at size. EXECUTED, [output](probes/part-5/the-walk/what_a_walk_costs_and_recalls_output.md): at 100,000 chunks and 40 candidates it finds 118 of the 200 nearest chunks that twenty top tens hold.

The partial caller has the opposite fault. At the reference scale there are about 100,000,000 chunks and 150,000 calls a day. A caller who can read half of them compares fifty million vectors for one search. That breaks the rule that a read costs what it returns.

## Decisions

### Which read runs

### 1. vfs chooses the read from two chunk counts, and the planner never does

Decided 2026-12-25, as the plan rules. Two counts are in hand in `search_rows` before the vector leg runs. `corpus` is `stats.n_docs` as `lexical_stats` answers it. `readable` is `lexicon.stats.n_docs` for a partial caller, and `corpus` for a whole one. `corpus` is kept in a local before `stats` is replaced by the partial caller's.

`IndexWalk` answers two questions from them. `window` is the leg's first one, `vector_depth`.

```python
def widest(self, corpus: int, readable: int) -> int:
    """The widest window that a partial caller's walk asks for."""
    return self.rows * readable // (self.room * _store(corpus))

def serves(self, corpus: int, readable: int, window: int) -> bool:
    if readable <= max(self.exact_chunks, self.exact_per_row * window):
        return False
    store = _store(corpus)
    asked = min(window, self.widest(corpus, readable))
    return readable * self.readable_share >= store and 13 * asked * store <= 5 * readable * readable
```

`_store(corpus)` is `1 << max(0, corpus - 1).bit_length()`, a private function beside the type. `13` and `5` are the module constant `_WALK_TO_EXACT = (13, 5)`: a walked row costs 2.6 times a selected chunk.

- **The read is exact at or below 20,000 readable chunks**, or 40 chunks for each row of the window where that is more. This is `exact_chunks` and `exact_per_row`.
- **A whole caller above that walks.** The last line is then always true.
- **A partial caller above it walks where two things hold.** It reads at least one chunk in 250 of `store`, which is `readable_share`. And the walk is expected to touch no more pages than the exact read.
- **Any other partial caller gets the exact read.**
- **With no published index both counts are 0, and the read is exact.** Such a store holds no vectors, because the embed step runs only after a publish has succeeded (READ, `maintenance.py:174`).
- **A second probe keeps the read that the first took**, but after a reread it is exact, as decision 7 says.

Reason for 20,000: an exact read there costs about what a walk does at the default embedder's 256 numbers. EXECUTED, [output](probes/part-5/the-walk/what_a_wider_vector_reads_output.md) and the walk probe: an exact read touches 0.16 pages a chunk at 64 numbers, 0.25 at 256 and 3.1 at 1,536. A walk at 400 candidates touches 3,100 to 7,200 pages at every size and width tried. So 20,000 chunks are about 5,000 pages at 256 numbers.

Reason for 40: a walk of a wide window touches about 12 pages a row, and an exact read 0.25 a chunk, so the two meet at 48 chunks a row. A limit of 1,000 asks for 10,000 rows, and its read is exact up to 400,000 chunks.

Reason for 13 and 5: a walk under a filter visits about `asked * store / readable` rows at about 12 pages each. An exact read of selected chunks touches about 4.6 pages a chunk. Twelve over 4.6 is 2.6. For a window of 100 the two meet at 23,351 readable chunks of 2,097,152.

Reason for 250: a walk may visit 100,000 rows. With a room of 4 it fills a window of 100 down to one chunk in 250, and `widest` is never under 100 where `serves` is true. At 100,000,000 chunks a partial caller of 536,871 or more walks, so the largest exact read there is 536,870 chunks, except for a window past 13,400.

Reason for the power of two: a partial caller sees its own exact `n_docs` in `lexical_stats`, and sees the tier. If the test used the exact size of the store, a caller adding files one by one could read the hidden count at the moment the tier changed. Rounded up, the change tells it only which power of two the store is under.

What the counts hold beside chunks with a vector: both include chunks that have none yet. For a whole caller each rewrite that a refresh indexes is counted again until the next rebuild, so a store that is rewritten often can pass the count at a fraction of 20,000 chunks. It is then walked until the rebuild. The answer says so in `tier`, and at 400 candidates a store that small loses almost nothing. An exact count is not worth its statement on each search. For a partial caller the superseded text only makes `store` larger, which moves the choice toward the exact read.

### 2. The exact read orders by the distance plus zero

Decided 2026-12-25: `cosine_distance` gains a keyword, `indexed: bool`, with no default. On Postgres `indexed=False` gives `(embedding <=> query) + 0`. The leg passes whether it walks. SQLite ignores the keyword.

Reason: no index holds that expression, so the planner cannot serve the order from the vector index. EXECUTED: at every size from 1,540 to 100,000 chunks, before and after `ANALYZE`, the exact read never used it. No setting is sent, so the planner stays free to pick how the rows are found.

This covers small stores, the narrow rung, and each clause's statement of a partial caller's exact read. They keep the two-key `LIMIT` and its bounded sort.

### 3. A walk is one statement for any caller

Decided 2026-12-25: a walk is `nearest(base, ..., approximate=True, window)`. For a partial caller `base` carries `view.row_predicate()` in its `WHERE`. It is one statement whatever the number of grants. On both engines the predicate is never `None` for a partial view, because each profile has a `range_source`; an `assert` narrows it. The fenced set and the clauses are built only where the leg reads exactly, which includes the narrow rung and the reread of decision 7.

`view.holds` still judges each row that comes back, as today. The rights test in SQL is for filling the window, and the test in Python stays the gate.

EXECUTED on 3,000 files: with 1, 50 and 1,500 grants the walk was one statement, always used `ix_vfs_chunks_embedding`, and gave the same top ten as today's read. With 1,500 grants it touched 2,702 pages against 8,072.

SQLite never walks, so its fenced set is unchanged.

### 4. A walk's settings are declared beside each other and grow with the window

Decided 2026-12-25: `dialects.py` gains a `NamedTuple`, `IndexWalk`, and `DialectProfile` gains `index_walk: IndexWalk | None = None`. Only `POSTGRESQL` sets it. Its fields and defaults:

| Field | Value | What it gives |
|---|---|---|
| `exact_chunks`, `exact_per_row` | 20,000, 40 | decision 1 |
| `readable_share` | 250 | decision 1 |
| `candidates_per_row`, `candidates_most` | 4, 1,000 | `hnsw.ef_search = min(1000, 4 × window)` |
| `rows` | 100,000 | `hnsw.max_scan_tuples`, for every window |
| `room` | 4 | the widest window of a partial caller, decision 7 |
| `row_bytes` | 512 | the memory a visited row is given |
| `before`, `after` | the two statements of decision 5 | |

So a window of 100 walks with 400 candidates, and a window of 400, the second probe, with 1,000. Each may visit 100,000 rows and hold 51 MB. The cap is one number and does not grow with the window: a window of 100 already needs all of it at one chunk in 250. The plan's words are "up to a declared most", and here every window is at that most.

- **Candidates.** 1,000 is pgvector's own most. EXECUTED: at 100,000 chunks, 400 candidates find 198 of the 200 nearest, 200 find 193, and 100 find 168. On five separate builds of the golden index, 400 candidates found every one of the 400 top-ten chunks each time ([output](probes/part-5/the-walk/what_five_builds_of_the_index_recall_output.md)).
- **Rows.** EXECUTED at 100,000 chunks and a window of 100: at one chunk in a hundred, readable chunks spread at random took 8,952 rows on average and 10,868 at most. The chunks of two documents, which lie together in the graph, took 11,773 and 20,188. That is twice the average, and a room of 4 leaves twice that again. At one chunk in 250 the average is 25,000 rows, INFERRED from the share, and the cap is four times that.
- **A whole caller's window is never narrowed.** A walk of it that needs more rows, under a scope that holds few chunks, is reported as cut.
- **Memory.** EXECUTED: 4 MB stopped a walk at 20,393 to 21,532 rows and 8 MB at 42,676 to 43,408, about 200 bytes a row. 512 leaves room, so the row cap ends a walk and not the memory.

### 5. The settings are sent in one statement before each walk, and the sort is given back after

Decided 2026-12-25: `before` is one `SELECT` of `set_config(name, value, true)` calls, run before each walk with `candidates`, `rows` and `bytes` bound as text. `bytes` is `rows × row_bytes`. `true` limits each to the transaction.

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

`after` is `SET LOCAL enable_sort TO DEFAULT`, run once when the leg's last walk is done and before any exact reread, so that the reread and the later statements of the call may sort. An error or a cancellation ends the transaction, which drops every setting.

EXECUTED on asyncpg and psycopg: the statement binds, and `enable_sort` reads `on` after. EXECUTED, [output](probes/part-5/the-walk/whether_settings_hold_on_a_new_connection_output.md): sent on a connection that has not loaded pgvector, the settings hold once it loads, and are gone after the transaction.

### 6. The leg answers which read it took, and whether it was cut

Decided 2026-12-25: `VectorLeg` loses `tier` and `prelude` and gains `walkable: bool`, true where the mount has an index that can serve: provisioned, within 2,000 numbers, on pgvector 0.8 or newer. `vector_leg_for` fills it from the test it makes today. Part 3's `ranks_by_meaning` stays the last field. `PGVECTOR_ITERATIVE_SCAN` is removed.

The leg is **served** where `vector.walkable`, the profile's `index_walk` is set, and `serves` says yes. A served leg walks where the scope is not on the narrow rung. `search_rows` judges whether the leg is served and passes two arguments to `_vector_leg`: `walk: IndexWalk | None`, which is `None` where the leg is not served, and `widest: int | None`, which is `walk.widest(corpus, readable)` for a partial caller of a served leg and `None` otherwise. `_vector_leg` judges the rung.

The rung is judged on a count of entries taken without rights, so for a partial caller no field may follow it. Such a caller's served leg on the narrow rung reads exactly, through the id chunks, at the windows of decision 7: `min(wanted, widest)`, and a second probe under the same conditions as a walk's. It sends no settings. It answers `tier` `native_ann`, and `cut` by the rule of decision 7. EXECUTED by a prototype, [output](probes/part-5/hidden-files/what_the_rung_of_a_scope_tells_of_hidden_files_output.md): with the rung choosing the tier and the window, two stores that differ in hidden files alone answered `native_exact` with 20 hits and `native_ann` with 5. By this rule both answered `native_ann`, 5 hits and `cut` true. This keeps the rule of [part 6, decision 10](part-6-a-folder-is-read-by-its-path-range-and-a-listed-file-by-its-path.md), that nothing in an answer carries a count of the scope taken without rights.

`_vector_leg` answers a `NamedTuple`, `_VectorRead(hits, rows, completed, tier, cut)`. `search_rows` writes `legs["vector"]` with two values from it:

- `tier` is `native_ann` where the leg walked, and for a partial caller wherever the leg was served. It is `native_exact` otherwise: a small store, and a whole caller's narrow rung. A partial caller's walk that decision 7 read again exactly still says `native_ann`, because the reread depends on hidden files and its caller must not learn of it.
- `cut` is a new boolean. It is always present where the leg ran.

### 7. A short walk is cut for a whole caller, and is read again exactly for a partial one

Decided 2026-12-25. The engine does not say why a walk stopped, so a short one is never read as the end of the index.

**A whole caller.** As the plan rules, `cut` is true where the last walk was short, on the rows as fetched. The second probe is not sent after a short one. Nothing is hidden from this caller, so the number of rows tells it nothing it may not read.

**A partial caller.** The number of rows in a short walk depends on how many hidden chunks lie near the query. So it is made rare by the window, and is never answered.

- **The window is one the walk can fill.** Each probe asks for `min(wanted, widest)` rows, where `wanted` is the leg's own window, and four times it on the second probe. `widest` comes from `rows`, `room` and the two numbers this caller may know: its own count, and the power of two. The second probe is not sent where the first already asked for `widest`.
- **A short walk is thrown away.** `after` is sent, and the same window is read exactly, by the statements and in the order of decision 2. The rows of the reread are the leg's rows. If a second probe is wanted after a reread, it is exact too. The wall is not read between the walk and its reread, as it is not read between two probes today.
- **`cut` is true where the last read filled a window that was narrower than wanted.** An exact read that fills less has read everything, so `cut` is false there and the leg stops. It is true too where a second probe was wanted and was not sent, because the first had filled a window of `widest`. All of these follow from the readable chunks alone.
- **What fills a window** is the merged list, after `_nearest` has dropped a chunk named twice and a distance that is not a number. The lists of single statements, one for each clause or id chunk, do not decide it, because how many there are follows the rung.
- **A second probe is wanted** where the window was filled and the gates left fewer than `limit` entries. That is today's test. Part 7 replaces the single second probe by deepening until the page is full, nothing is left, the walk is cut, the window is `widest`, or half the call's time has passed.
- **The narrow rung follows the same rules**, with an exact read in place of the walk. So a scope just under 5,000 entries and one just over it give the same window, the same `cut` and the same `tier`. Part 7 chooses the rung by the entries the caller may read, and then retires this rule: its exact rung answers `native_exact`, is never cut and is not narrowed by `widest`.
- **A partial caller whose leg is not served** sends its second probe on the narrow rung as on the wide one, and fills a window by the same merged list. `widest` is `None`, so nothing is narrowed and `cut` is false. Today the narrow rung sends one probe, and the number of hits shows which rung it was. This holds on SQLite too. EXECUTED, [the same output](probes/part-5/hidden-files/what_the_rung_of_a_scope_tells_of_hidden_files_output.md): the two stores that gave 0 and 10 hits on `dev` gave 10 and 10. A whole caller's narrow rung stays one probe, since nothing is hidden from it.

EXECUTED by a prototype, [output](probes/part-5/hidden-files/what_a_short_walk_tells_of_hidden_files_output.md), with the row cap planted at 2,000 and the two stores of 3,200 and 7,000 hidden files. With no scope each walk was asked for 61 rows and found 61, in both stores. Under the search for `.md` files the walks found 27 to 42 rows and 21 to 28, and each reread gave all 50. The number of hits and `cut` were equal in both stores in all sixteen pairs. The first draft of this decision, which answered what the walk found, was equal in none.

A reread is seldom dear. A walk of 100,000 rows that did not find 100 passed over a set that holds under about one chunk in a thousand near the query. Cost has the arithmetic.

**The record.** Where the leg was cut and left fewer than `limit` entries, `search_rows` appends `("vector walk's end", {"window": window, "found": len(vector_hits)})` to its truncations, with the window of the last read. `_truncation_record` turns it into a `truncated` warning, "at the vector walk's end; " and the usual guidance. It is taken before part 3's rule, since it describes the leg. For a partial caller `window` tells at most the power of two that `tier` tells already, and `found` counts entries among the rows of a full window. Part 7 may reshape this record.

An exact read that `serves` chose is never cut.

### The statistics

### 8. A rebuild on Postgres ends by analyzing the tables it wrote

Decided 2026-12-25: `DialectProfile` gains `rebuild_analysis: str | None = None`, a statement with a `{table}` place. `POSTGRESQL` sets `ANALYZE (SKIP_LOCKED) {table}`. `rebuild()` in `maintenance.py` runs it last, inside the lease, on eleven tables: entry, content, fresh, chunks, segments, edges, posting list, lexical docs, df and postings, and signals. The name is formatted by the dialect's identifier preparer.

- It runs whether or not the context has a retention step, and after that step where it has one. Today `rebuild` returns early where `run_retention` is `None` (READ, `maintenance.py:175-176`); that return goes, and the report is `None` there.
- Each table is a transaction of its own, through `execute_maintenance`. `lost` is read before each table, and the loop stops where it is set.
- A lease lost during the analysis adds the lease-lost record beside the answer, as it does before retention today, and keeps the `retention` report. Where the lease was lost before or in retention, that record is there already (READ, `maintenance.py:177-183`, `backend.py:1995-1996`): the analysis is not started, and no second record is added.
- It runs only on a pass that succeeded.
- A failure is a warning, and the pass stays a success: its index is published. One record covers all tables, of the first failure's kind, with `data={"leg": "statistics", "failed": n}`, and "the planner's statistics were not gathered for n tables; the engine gathers them on its own timer".
- `refresh` does not analyze. Autovacuum serves it.

Reason: decisions 1 to 5 make the vector answer independent of statistics, but not its cost. EXECUTED: one caller's exact read touched 6,572 pages before `ANALYZE` and 569 after. Every other read of a fresh store gains too.

EXECUTED: the lock it takes is `SHARE UPDATE EXCLUSIVE`. It ran beside an open write and an open read. Beside a session that held the same lock it skipped and did not wait. A role that does not own a table gets no error and gathers nothing.

This departs from the sentence in `dialects.py:334` that Postgres "needs none of ours". That holds for organic growth and not for the minute after a rebuild.

### The pins

### 9. The pins run on the product's own path, and the exact scan is the referee

Decided 2026-12-25: `EXACT_VECTOR_SCAN` is deleted. The Postgres hybrid pin uses a storage with no engine arguments, before and after `ANALYZE`. The golden corpus is 1,540 chunks, so the product reads it exactly and must equal the pin SQLite recorded.

The walk is pinned beside it. With `IndexWalk.serves` made to answer true, the product's own statements walk the golden corpus, and at least 390 of the 400 exact top-ten chunks must come back. Five builds gave 400 each; the ten allowed are for the random levels of a graph. This replaces `HNSW_RECALL_FLOOR`, which was 340 at the engine's defaults.

### 10. The fused ranking may fall at most 0.005 below the words alone, for the harness's embedders

Decided 2026-12-25: the harness asserts nDCG@10 of the fused ranking ≥ that of the words − 0.005, for the hash embedder at 256 numbers and for potion where its model is cached. The number is `GATE`, which the harness holds already.

EXECUTED, [output](probes/part-5/what_the_fused_ranking_scores_output.md): the words score 0.7589. At 256 numbers the fused ranking scores 0.7692, and 0.7693 under part 3's rule. The recorded potion number is 0.7809.

**The 64-number hash embedder does not pass, and is not gated.** It scores 0.7470, and 0.7481 under part 3's rule, which is 0.0108 below. It exists to pin an order cheaply, and no host is told to use it. A gate over it would fail on the day it was written.

## Cost

All of it rides on the ranked searches, under a tenth of 150,000 verb calls a day: at most 15,000.

| Read | Statements | Bound |
|---|---|---|
| Exact, whole caller | 1 a probe | 20,000 chunks: about 3,200 pages at 64 numbers, 5,000 at 256, 62,000 at 1,536. A limit of 1,000: 400,000 chunks, 100,000 pages at 256 |
| Exact, partial caller, at or below the count | one for each rights clause, a probe | the clauses, packed by the parameter budget: 16 at 1,500 single-file grants, 122 at 10,000 |
| Exact, partial caller, above the count | the same | the readable chunks, at most 536,870 at 100,000,000 for a window up to 13,400 |
| Exact on the narrow rung, partial caller | one for each rights clause and each id chunk, a probe: two probes where `dev` sends one | the readable chunks of at most 5,000 entries; one id chunk at the engines' caps |
| Walk, any caller | 2 a probe, 1 after: 3 or 5 | 100,000 rows a probe |
| Exact reread, partial caller | one for each rights clause | the chunks that are both readable and in the scope |

- **The usual walk** of a whole caller touched 3,100 to 7,200 pages from 2,500 to 100,000 chunks. It does not follow the size of the store.
- **A partial caller's walk** visits about 100 ÷ share rows for a window of 100. One who reads a hundredth of the store visits about 10,000 rows, 120,000 pages, at any size of store. With all 15,000 searches of a day like that, it is 1.8 × 10^9 page touches.
- **The worst walk** visits 100,000 rows, about 1,200,000 page touches, twice at most in a search. The row cap bounds it. It takes a scope or a caller near the smallest share.
- **The exact read above the count** is the weak row. 536,870 chunks are about 2,500,000 page touches. With all 15,000 searches of a day like that, it is 3.7 × 10^10. It is what such a caller pays today, and its word search reads the same visible set already, which the plan leaves open. It is not made worse. At one hundredth of the store, an ordinary caller, today's read would be 1,000,000 chunks and 4,600,000 pages, and the walk is a fortieth of it.
- **The reread** follows a walk that found fewer than `window` rows among 100,000. At 100,000,000 chunks such a set holds about `window × 1,000` chunks: 100,000 for a window of 100, or 460,000 pages, which is less than the walk before it. A second probe is 400,000 chunks and 1,840,000 pages. A limit of 1,000 asks a caller of half the store for 9,313 rows, so a set just too small holds about 9,300,000 chunks and 43,000,000 pages. A caller of nine tenths of the store has a `widest` of 16,763, so its first reread is about 10,000,000 chunks and 46,000,000 pages, and a second probe's about 16,800,000 chunks and 77,000,000 pages. A caller of nearly the whole store has 18,626, and about 86,000,000 pages. That is the dearest case at that limit. It needs a limit a hundred times the usual one, and today the same search reads no less. INFERRED from the shares: a set that lies far from the query can be larger, and never larger than what today's leg reads for every search of a partial caller. Part 7 scores a scope under its share exactly and without a walk, which takes most rereads away.
- **Memory**: at most 51 MB for one walk, on the server, freed at its end. It is taken as rows are visited, so the usual walk holds far less. At a peak of 20 calls a second under a tenth are searches, so a few stand at once.
- **The counts of decision 1** add no statement.
- **The analysis** is per corpus, once a day. It samples 30,000 rows a table at the engine's default target, so eleven short transactions and at most about 330,000 pages. Its lock stops no read and no write.
- **No other lock is taken.** A read still waits on nobody.

## Left as it is

- **SQLite.** It has no index walk. Its answers and statements change in one place: a partial caller's search on the narrow rung may send the second probe of decision 7, and then finds more.
- **The word leg of a partial caller follows the rung.** On the narrow rung it ranks the best 1,000 chunks of the scope, and on the wide one the best 1,000 of all that the caller can read, which the gates then thin (`search.py:450-489`). READ. So `legs["lexical"]["hits"]`, the rows and the "candidate window" record can tell which rung a scope is on, on `dev` and after this part. It needs a query that matches more than 1,000 readable chunks. Part 7 owns the word leg's depth and the choice of rung, and closes it there.
- **The 5,000 entries of the narrow rung**, the depth of a probe, the number of probes on the wide rung and the ceiling of `search`: part 7.
- **The build parameters of the index**, `m` and `ef_construction`. Changing them is a new index on every store.
- **`ann_honours_scope`** and the `scoped` argument. pgvector honours a scope and nothing reads them differently.
- **`jit` and the plan settings of partial reads** (`range_settings`), sent as today.
- **An answer still changes when a rebuild makes a new graph**, above the count. The graph's levels are drawn at random. At 400 candidates the effect is small, and `ANALYZE` never causes it.
- **Hidden files shape the graph, choose the rung, and take time.** Above the count, which of a caller's own chunks a filled walk misses can depend on files the caller cannot read. EXECUTED: in the prototype above, walks that filled their window gave the same rows in the same order on 3 of 8 queries of the two stores. A narrow scope is read exactly and misses none, so a miss that a caller can prove from its own files also says that the scope is on the wide rung. At 400 candidates a miss is rare: 2 of 200 at 100,000 chunks. A walk under a sparse scope also takes longer beside more hidden files. No hidden row, name or count is returned, and no number of the vector leg follows how many there are past the power of two. Any index shared between callers has this, and the choice is listed below.

## Tests

Each is written first and fails on `dev`. Those marked Postgres carry the `postgres` marker and run in the engine leg on 15 to 19.

`tests/storage/database/test_dialects.py`:

- `TestIndexWalk::test_the_counts_and_the_window_choose_the_read`: `serves` for a window of 100 at 20,000 and 20,001 readable of the same store, false and true; at 0 and 0, false. For a window of 10,000 and a whole caller, 400,000 and 400,001. For a window of 100 under a store of 2^27, 536,870 and 536,871. Under 2^21, 23,350 and 23,351.
- `TestIndexWalk::test_a_served_partial_caller_is_asked_for_a_hundred_rows_or_more`: `widest` at the smallest readable count that `serves` admits, for stores of 2^15 to 2^30, is 100 or more.
- `TestIndexWalk::test_the_tier_changes_only_with_the_power_of_two_of_the_store`: for one `readable`, every `corpus` from 2^21 + 1 to 2^22, sampled, gives one answer of `serves` and one of `widest`.
- `TestIndexWalk::test_the_candidates_grow_with_the_window_to_their_most`: windows 61, 100, 250, 400 and 5,000. The rows and the bytes are the same for each.

`tests/storage/database/test_vector_leg.py`:

**How a walk is staged.** On SQLite the profile gets an `index_walk` whose `before` is `SELECT :candidates, :rows, :bytes` and whose `after` is `SELECT 1`, `VectorLeg.walkable` is planted true, and `IndexWalk.serves` is replaced by one that answers true. The test also replaces `nearest` in the `search` module with a function that records `approximate` and builds the exact shape, because SQLite has no `FETCH ... WITH TIES`. The recorded value is true for a walk. EXECUTED, [output](probes/part-5/what_a_store_of_rewritten_files_counts_output.md): the walk's own shape is a syntax error there, and with `nearest` replaced the search succeeds and records true. The shape itself is pinned by `TestTheStatement`, compiled for Postgres, and by the plan tests on the engine leg. On Postgres only `serves` is replaced, and `rows` where a test says so. So every branch of the leg is covered with no server.

- `TestTheWalk::test_a_walk_is_one_statement_between_its_settings`, on SQLite: 120 one-chunk files, a whole caller, and a partial one that reads all of them under two grants. Each sends `before`, one read with `approximate` true, `after`.
- `TestTheWalk::test_a_whole_callers_short_walk_is_cut_and_not_deepened`, on SQLite: the store holds 20 one-chunk files, the search has no path and no glob, and the limit is 30. The window of 300 is then wider than the store, and the answer is short of its limit. One read, `cut` true, and one `truncated` record.
- `TestTheWalk::test_a_partial_callers_short_walk_is_read_again_exactly`, on SQLite: 20 readable files beside 10 hidden ones, and a limit of 30. The order is `before`, a read with `approximate` true, `after`, a read with it false. `tier` is `native_ann`, `cut` is false, and there is no record.
- `TestTheWalk::test_a_partial_callers_window_is_one_its_walk_can_fill`, on SQLite: the same files, with `rows` planted at 64. `widest` is 64 × 20 ÷ (4 × 32) = 10. One walk of 10 rows and no second probe, `cut` true, and a record with a window of 10.
- `TestTheWalk::test_a_second_probe_held_back_by_the_widest_window_is_cut`, on SQLite: the same files and `rows`, with `VECTOR_DEPTH_FLOOR` patched to 10, `VECTOR_DEPTH_FACTOR` to 1, a limit of 10, and an exclusion that refuses eleven of the 20 readable files, so that at most nine of the ten nearest are admitted. The first window is 10, which is `widest`. One walk, no second probe, `cut` true, and a record with a window of 10.
- `TestTheWalk::test_the_rung_of_a_scope_tells_nothing_of_hidden_files`, on SQLite: a leak test, staged as the others, with `SCOPE_ID_BUDGET` planted at 40 and `rows` at 64, and the files and the query of [the probe](probes/part-5/hidden-files/what_the_rung_of_a_scope_tells_of_hidden_files.py). 20 readable one-chunk files under `/docs/mine`, beside 14 hidden ones under `/docs/theirs` in one store and 40 in the other, and a search with `globs=("/docs/**/*.txt",)` and a limit of 50. Both stores are over 32 chunks and under 64, and the scope is on the narrow rung in the first alone, which the recorded `approximate` shows: false in the first and true in the second. `widest` is 64 × 20 ÷ (4 × 64) = 5 in both. The rows, `legs` and the records are equal: `native_ann`, 5 hits, `cut` true. It fails for a leg that lets the rung choose the tier or the window.
- `TestTheWalk::test_an_exact_read_is_deepened_on_either_rung`, on SQLite, with nothing staged but `SCOPE_ID_BUDGET` at 40, `VECTOR_DEPTH_FLOOR` at 5 and `VECTOR_DEPTH_FACTOR` at 1: a leak test over the same two stores and scope, with a limit of 5 and `globs_not=("/docs/mine/0*",)`. The rows, `legs` and the records are equal, with 10 vector hits each. On `dev` they are 0 and 10.
- `TestTheWalk::test_a_probe_after_a_reread_is_exact`, on SQLite: `VECTOR_DEPTH_FLOOR` and `VECTOR_DEPTH_FACTOR` are patched as in the deepening test that stands, the replaced `nearest` answers the walk one row short, and an exclusion refuses the nearest files. `approximate` is recorded as true, false, false.
- `TestTheWalk::test_a_small_store_is_read_exactly_and_says_so`, over SQLite and `ENGINE_LEGS`: `tier` is `native_exact`, `cut` is false, no record.
- `TestTheWalk::test_hidden_files_change_no_field_of_an_exact_answer`, over SQLite and `ENGINE_LEGS`: a leak test. Two stores hold the same 600 readable files. One also holds 300 hidden ones and the other 400, so both are under 1,024 chunks and neither count is the caller's own. The rows, `legs` and the records are equal, and no hidden path appears.
- `TestTheWalk::test_how_a_walk_ended_tells_nothing_of_hidden_files`, Postgres, marked `slow`: the leak test of decision 7, over the stores of its probe. 1,000 readable files, one in twenty `.md`, beside 3,200 and 7,000 hidden ones; `rows` planted at 2,000; a limit of 100. The embedder is a double that says its vectors carry meaning, so part 3's filter drops none of them. With no scope and with `ext=("md",)`: `legs`, `lexical_stats` and the records are equal in both stores, and no hidden path appears. With `ext` the rows and their order are equal too, since they were read exactly; with no scope they may differ, by the misses that Left as it is names. It fails for a leg that answers what a short walk found.
- `TestTheStatement::test_the_exact_order_is_one_no_index_holds`: the compiled Postgres text has `+ 0` where `indexed=False`, and has not where it is true.
- `TestReferee::test_the_engines_order_is_the_rust_kernels_order` is widened to SQLite and `ENGINE_LEGS`.

`tests/storage/test_conformance.py`, Postgres:

- `TestPostgresRankingPin`: both tests, with no engine arguments, and a third, `test_an_analyze_moves_no_answer`: one store, forty queries, each on a new connection, before and after `ANALYZE`. Rows, order and `legs` are equal.
- `TestPostgresHnswRecall::test_the_products_walk_returns_the_exact_nearest_chunks`: decision 9's floor of 390.
- `TestPostgresVectorPlan::test_a_walk_reads_the_index_for_any_caller`: `serves` replaced as above; a whole caller, one with 50 grants and one with 1,000; before and after `ANALYZE`. Each caller reads at least half of the store, so that no walk is short. One statement each, and the plan names the index.
- `TestPostgresVectorPlan::test_an_exact_read_never_reads_the_index`: the same stores at the shipped count.

`tests/storage/database/test_indexing.py`:

- `TestRebuildAnalysis::test_a_rebuild_ends_by_analyzing_what_it_wrote`, Postgres: `reltuples` is 0 or more for all eleven tables. After a `refresh` alone no `ANALYZE` was sent.
- `TestRebuildAnalysis::test_a_failed_analysis_is_a_warning`, on SQLite under a profile whose statement is not valid SQL: the rebuild is a success with one warning, `failed` 11.
- `TestRebuildAnalysis::test_a_lost_lease_stops_the_analysis`, on SQLite: the lease is lost at the first table, and no second is sent. The answer holds one lease-lost record and keeps its `retention` report. A second case loses it before retention: no table is analyzed, and there is one lease-lost record.
- `TestRebuildAnalysis::test_a_rebuild_with_no_retention_step_is_analyzed`, on SQLite: a context whose `run_retention` is `None` sends all eleven statements.

`tests/ranking/test_harness.py`:

- `TestHybridArms::test_the_fused_ranking_holds_beside_the_words`, for `hash` and `potion`: decision 10.

**Existing tests that change.** `TestTiers` in `test_vector_leg.py` asserts `leg.tier` and `leg.prelude`, and asserts `walkable` instead. The test at `test_vector_leg.py:188` that plants a prelude is replaced by the first of `TestTheWalk`. Case 3 of the partial view test (`:447`) sets `walkable=True` and stays exact. In `test_conformance.py`, `test_the_vector_statement_reads_the_hnsw_index` and `TestPostgresVectorTies` hold 2,000 and 2,300 chunks, so they replace `serves` as above. Their `capture` helpers keep statements that start with `SET LOCAL`; they must keep the `SELECT set_config(` one with its parameters too. `test_vector_native.py:61`, `:68` and `test_sqlite_vec.py:271` pass `indexed`.

## Scope

**In.** Under `src/vfs/storage/backends/database/`: `search.py` (`VectorLeg`, `_vector_leg`, its call and its `legs`), `embed.py` (the end of `vector_leg_for`), `distance.py`, `dialects.py` (the vector fields and `rebuild_analysis`), `maintenance.py` (the end of `rebuild`). `tests/ranking/` and the test files above. The documentation below.

**Out.**

- Scoped searches that come back short, the depth, and what the word leg tells of its rung: part 7.
- Which rows the vector leg may add: part 3. The word ranking: part 4.
- The transactions and the lease of a pass: part 5 of the other half.
- A partial caller's word search, which reads its whole visible set: the plan's first choice.
- `tree` before a store is analyzed: part 10 of the other half.

No table changes, and `SCHEMA_FORMAT_VERSION` stays.

## What the docs must say

- [The page of results](../../documentation/reference/python-api/results.md), at `legs`: the vector leg's `tier` is the read it took, `native_exact` or `native_ann`; for a caller with partial rights it is the read that the size of the store and of what the caller can read chose, whatever the scope; `cut` says that the leg did not read all it was asked for; what to do is to narrow the scope or ask for fewer.
- [The page on production](../../documentation/how-to/take-vfs-to-production.md): on Postgres a search over more than 20,000 chunks reads through the vector index and is approximate. One such search may take about 50 MB on the server. For a caller with partial rights such a search shares one index with files that caller cannot read: no name and no count of them is answered, but which of its own files an approximate search misses, and how long it takes, can depend on them. A `rebuild` ends with `ANALYZE`, which gathers nothing unless the role vfs connects as owns the tables.
- The docstrings of `_vector_leg`, `VectorLeg`, `nearest`, `cosine_distance`, `rebuild` and the module `search.py`. In `DialectProfile`: `vector_distance`, whose "an index the planner may use" becomes an index vfs chooses; `statistics_listing`; and the two new fields.
- `SupportsRebuild` in `protocol.py`: a rebuild leaves the engine's statistics gathered where the engine needs that.

## Earlier decisions this reverses

- **The source draft's recommended option**, the index at every size. The plan reverses it: a small Postgres store would rank unlike SQLite.
- **E4's fourth acceptance line**, that the tier equals `native_` and the profile's `vector_distance` on every leg. A small store on Postgres now says `native_exact`, because that is what ran.
- **Decision 3 of [the inner-read spec](../2026-12-04-the-vector-leg-reads-its-index-on-every-supported-postgres-version/spec.md)**, in part: a partial caller's statement may now take the inner read, where it walks.
- **The exact scan forced by an engine setting**, from [the ranking pin](../2026-11-24-the-postgres-ranking-pin-holds-under-load/spec.md).

- **Two rulings of [the plan](plan.md)**, in part. A walk shorter than its window was to be reported as cut for every caller; for a partial one it is read again exactly, because its length counts hidden files. The row cap was to grow with the window; it is at its declared most for each.

## Not checked

- Postgres 15, 17, 18 and 19. Every run was on 16 with pgvector 0.8.0. The engine leg covers the rest.
- More than 100,000 chunks. The meeting points of decision 1 and the size of a reread are arithmetic from the pages a row.
- The rung of a scope on Postgres. Its prototype ran on SQLite, with an exact read of the same window in place of the walk.
- How often a partial caller's walk is short in use, and the pages of its reread at size. The prototype counted rows only.
- Recall with vectors that carry meaning. Every run used hash vectors; potion is not cached on this machine.
- The memory of a visited row at 400 and 1,000 candidates on a large store. It was measured at 200, and at 10,000 rows a walk at 400 fitted in 2 MB.
- The exact read of a partial caller between 20,000 chunks and the share, at size.
- Whether the misses of filled walks, gathered over many queries, let a caller estimate the store's size inside one power of two.
- A walk over deleted files, which are few in the graph. It is expected to end cut more often.
- pgvector does not index a zero vector under cosine. An exact read drops one too, as its distance is not a number.
- The scores after parts 3 and 4. The gate of decision 10 is measured again when this part is built.

## Choices to confirm

- **20,000 chunks as the count.** Taken because the two reads cost about the same there at 256 numbers. At 1,536 numbers an exact read of 20,000 chunks touches about twelve times the pages a walk does; a count that shrinks with the width would even that out, and would make the width change which read answers. It is one number.
- **A partial caller's walk shares one index with hidden files.** Side taken: it walks, as the plan rules, its short walks are read again exactly, and what can still depend on hidden files is said on the page about production. The other side reads every readable chunk for a partial caller, which depends on nothing hidden and costs up to the whole store for one search. The choice is one test in `serves` and can be changed later.
- **A partial caller with a wide limit is given a narrower window.** At one chunk in a hundred of 100,000,000 it is 186 rows whatever the limit, and `cut` says so. A folder of under 5,000 entries is held to the same window, though it is read exactly, so that the answer does not tell which rung it was on. The other side reads exactly for it, at 4,600,000 pages a search. The word search is not narrowed.
- **For a partial caller `tier` names the read that the counts chose.** A small folder that was read exactly says `native_ann` where the store is large. The other side names the read that ran, and lets a caller count the hidden entries of any folder of under 5,000 with a few searches.
- **400 candidates for the usual window.** 200 read about 40% fewer pages at 100,000 chunks and found 193 of 200 against 198.
- **100,000 rows and 51 MB as the most of one walk.** A host with a small server may want less. It is a field of the profile and not an option of the storage, so an option can be added later.
- **The store's size is rounded up to a power of two** before it is compared. The other side is the exact size, which a caller could then find out.
- **The 64-number hash embedder is outside the quality gate**, since it falls 0.0108 under part 3's rule. The other side is a wider allowance for it alone.
- **A failed `ANALYZE` is a warning on a pass that succeeded.** The other side is silence, since autovacuum follows.

## One line

vfs, and not the planner, decides from two chunk counts and the window whether a Postgres search compares every readable chunk or walks the vector index at declared settings; it says which read was chosen and when it was cut, it never answers how short a partial caller's walk fell or on which rung its scope was read, and a rebuild ends by gathering the statistics that now change only the cost.
