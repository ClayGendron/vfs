# A tree costs what it returns, whatever was deleted and however deep

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. It is part 10 of [the plan](plan.md), which cuts the second half of spec 9 of [the ten specs that stand before 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves stories K7 and D4 of [the roadmap](../../context/standards/roadmap.md). It is converted from [a tree by a named caller](../2026-12-04-a-tree-by-a-named-caller-reads-no-deleted-row/spec.md), [a shallow page](../2026-11-21-a-shallow-tree-page-reads-only-its-depth/spec.md), [whole read rights on Postgres](../2026-12-18-a-caller-with-whole-read-rights-on-postgres-is-never-served-a-generic-plan/spec.md), and the `tree` half of a draft on an unmerged branch, `origin/claude/pensive-pasteur-uxfqb3:agents/2026-12-17-tree-and-search-on-postgres-cost-what-they-return-before-the-store-is-analyzed/spec.md`. It rests on parts 4 and 9.

Claims carry a label. EXECUTED means a probe ran. READ means the code was read at `0b0dbfda`. INFERRED means neither. The seven probes are [what a page costs](probes/part-10/a_page_costs_what_it_returns_output.md) (the page probe), [whether a page returns the right rows](probes/part-10/the_page_returns_the_rows_of_the_whole_set_output.md) (the rows probe), [a store with no statistics](probes/part-10/a_store_with_no_statistics_and_many_grants_output.md) (the statistics probe), [a lookup of one path](probes/part-10/a_path_looked_up_on_a_store_with_no_statistics_output.md) (the lookup probe), [the sixth call](probes/part-10/the_sixth_call_by_the_system_actor_output.md) (the sixth-call probe), [the road walks](probes/part-10/the_road_walks_read_the_live_half_output.md) (the walk probe) and [the weight of the indexes](probes/part-10/what_the_new_indexes_weigh_output.md) (the weight probe). Postgres is 16.16 in each. The read this spec decides was written as a prototype, [`candidate.py`](probes/part-10/candidate.py), and the probes measure it.

## The outcome wanted

- **A page of `tree` costs the page.** The size of the folder adds nothing to it, for the system actor and for a named caller.
- **A deleted row adds nothing to a live `tree`**, however many a path has gathered.
- **`tree` with `max_depth` does not read what lies below the bound.**
- **The sixth call costs what the first did.** On Postgres no read verb is served a plan made without its values, whoever calls it.
- **A Postgres store that was never analyzed answers `tree` in work that grows with its rows, never with their square.**

No name, argument, row or order of an answer changes. It is seen by counting work: steps on SQLite, and rows visited on Postgres.

One bound is looser than the first line. Under `max_depth`, a named caller's page may also read rows at the levels it lists that are closed to that caller. Decision 11 says when, and [Choices to confirm](#choices-to-confirm) holds the way to close it.

## Builds on

- **Part 4 of [the plan](plan.md), specified and not built.** The plan says that it owns "`Migration`, `migrations.py` and the registry", "the schema digest and its test" and "`COMMITTED_FORMAT_VERSION`". This part changes a table, so it adds one to `SCHEMA_FORMAT_VERSION` and sets `SCHEMA_FORMAT_DIGEST`. While `COMMITTED_FORMAT_VERSION` is `None`, a bump needs no step.
- **Part 9 of [the plan](plan.md), specified in the plan and not built.** The plan gives it "`EXPECTED_STATEMENTS` in `tests/support/statement_budgets.py`" and the set-based statements of `move` and `copy`. Those statements write `path`, so they write `depth` too (decision 2).
- **Built**: the page rule, `filled` and `keyed` (`src/vfs/storage/backends/database/keyset.py`); the caller's rights as pieces, `Pieces`, `Rights.span_pieces`, `Rights.owner_road_pieces` and `Rights.hole_pieces` (`src/vfs/storage/grants.py:632` to `:653`); and the grants read by the statement, `GrantsRead` (`ranges.py`).

The build order is part 4, then part 9, then this part.

## Terms

The plan's terms hold. This part adds six. Files named without a directory are in `src/vfs/storage/backends/database/`.

- **Page**: the rows one statement is asked for. A listing asks for `limit + 1`, and more only when some are not shown.
- **Window**: the stored paths a page may hold. It runs from just after the key, or the folder, to the end of the folder.
- **Level**: how deep a row lies, the number of `/` in its stored path, and 0 for the root. The *everyone level* is another thing, the rights everyone has on a row, a number from 0 to 5. This page writes "everyone level" in full.
- **Everyone leg, own leg, grant leg**: the three sources of a named caller's rows. They are the rows everyone may list, the rows the caller owns, and the rows a grant of the caller's reaches.
- **Range**: an open stretch of paths a grant reaches, `lo < path < hi`. A **point** is one path.
- **Generic plan**: a plan Postgres makes once for a prepared statement and reuses without looking at the values. It may choose one after five executions.

## What the code does today

**The visible set.** For a named caller, `tree` joins its statement to `visible_entries` (`ranges.py:146`), a union with one branch for each source of rights. `Visibility.narrow` hands it the folder and nothing else (`rights.py:997`).

- READ: no branch knows the page's key, its limit or its depth. The set of the whole folder is worked out for every page.
- READ: no branch names a side of the tombstone. The liveness term stands on the statement that joins the set, so a deleted row is judged and then dropped.
- EXECUTED, by the page probe: ten rows of `/p` for a caller with one grant on it. Work is SQLite steps, then Postgres rows visited, with statistics. Every label is `none`. The work of `dev` includes the call's lookups.

| What `/p` holds | SQLite, `dev` | SQLite, decided | Postgres, `dev` | Postgres, decided |
|---|---|---|---|---|
| 3,000 files | 77,720 | 320 | 9,491 | 11 |
| 100 files and 6,000 rows deleted at one path | 149,720 | 320 | 18,645 | 11 |
| 100 files and 3,000 more three folders down | 78,920 | 320 | 9,641 | 11 |
| the last, with `max_depth=1` | 127,060 | 540 | 9,641 | 12 |

**Depth.** READ: a page under `max_depth` counts the slashes of each path (`listings.py:482`, `:811`), so it reads every deeper row in its range and drops it. The docstring of `tree_rows` says so. EXECUTED: that is 3,016 rows visited on Postgres for ten, by the system actor.

**Plans.** READ: `Visibility.prepare` sends `range_settings`, which turn JIT off and force a plan made with the values (`rights.py:969`, `dialects.py:583`). A caller whose read rights are whole returns before that (`backend.py:2086`).

- EXECUTED, by the sixth-call probe: the system actor's `tree`, `ls`, `stat`, `read`, `glob` and `grep` were each served a generic plan by the eighth call. For `grep` over about 2,080 files the entry rows read went from 43 on the first call to 2,083 on the eighth. With the settings sent it stayed at 43, and no statement was served generically.

**No statistics.** Postgres knows nothing of a table's contents until it is analyzed.

- EXECUTED, by the statistics probe: a caller with one grant and five rows to see. `dev` visited 270,603 rows in a store of about 300, 1,081,203 at twice the size and 4,322,403 at four times. The work grows with the square. A run over 1,000 folders was still in its first statement after two minutes and was stopped. So the count on `dev` agrees with the unmerged draft.
- EXECUTED, by the lookup probe: `stat` of one path in a folder of 5,000 files visited 5,002 rows, by any caller. READ: every index over the live rows alone answers `deleted_at IS NULL`, and the planner believes each nearly empty. The docstring of `live_generation` (`descent.py:475`) says the same.

**Who reads the visible set.** READ: `listings.py`, the vector leg of `search.py` (`:744`) and `lexical.py` (`:583`). `traverse.py` no longer does. It filters rows with `filter_rows`, so the plan and one source are out of date there.

## The problem

An agent lists a folder a page at a time. For a named caller each page works out every row of the folder that the caller may see. A drain of a folder of 10,000 files in pages of 100 works out the 10,000 a hundred times. Every person and every agent is a named caller, so this is the ordinary call.

Deleted rows make it worse without end. A file is kept a year after its delete, so a name deleted 1,000 times a day holds 365,000 deleted rows, and each page judges them all.

A term for the side alone does not repair this. EXECUTED: the folder with 3,000 live files and none deleted costs the page as much as 77,720 steps. The three sources each remove one cause. The outcome needs the page itself to reach the indexes.

## Decisions

### The table

#### 1. `vfs_entries` has a column `depth`, a `SmallInteger` that is never null and has no default

It holds the number of `/` in the stored `path`, and 0 for the root, which is `Path.depth` (`src/vfs/paths.py:306`). A deleted row keeps the depth of its stored path. A path is at most 1,024 bytes, so the depth is at most 512. The column joins `ENTRY_ROW_ONLY_COLUMNS`: no model, answer or argument carries it. Reason: a level can be sought only if it is stored. There is no default, because a writer that forgot the column must fail at once. A computed column was not taken: each engine spells one its own way, and Postgres would work it out again on every update.

#### 2. Every statement that writes `path` writes `depth` beside it

| Writer | What it writes |
|---|---|
| `engine.py`, `_provision`, the root row | `0` |
| `writes.py`, `_entry_values` | `staged.path.depth` |
| `topology.py`, the moved root | `dest.depth` |
| `topology.py`, the moved descendants | `depth` plus the difference between the new root's depth and the old one's, in the one set-based statement of part 9 |
| `topology.py`, the copied rows | the source row's `depth` plus the same difference |
| `trash.py`, the folders a restore makes | `ancestor.depth` |
| `trash.py`, `_restore_moved_entry`, root and descendants | `plan.dest.depth`, and the depth of each new path |
| `homes.py`, `_assumed` | `Path._brand(path).depth` |

If part 9 keeps a statement that sends each new path from Python, that statement sends its depth the same way. A test over the whole table (`test_every_row_holds_the_depth_of_its_path`) runs after each verb that writes a path. Reason: one derived value with several writers drifts unless one test compares all of them.

#### 3. Three indexes hold the live rows alone, and none is removed

Each has the terms of `_on_side(trashed=False)`. Their names are constants beside `LIVE_PATH_INDEX` in `src/vfs/models/rows.py`.

| Constant | Name | Key |
|---|---|---|
| `LIVE_DEPTH_INDEX` | `ix_vfs_entries_live_depth_path` | `depth, path` |
| `LIVE_EVERYONE_INDEX` | `ix_vfs_entries_live_everyone_path` | `everyone_level, path` |
| `LIVE_OWNER_INDEX` | `ix_vfs_entries_live_owner_path` | `owner_id, path` |

The plan decided the first. The other two are added here. Reason: the everyone leg and the own leg seek `ix_vfs_entries_everyone_path` and `ix_vfs_entries_owner_id`, which hold both sides. A side term filters what those indexes return, and it does not stop them from walking the deleted rows of a path.

The two older indexes stay. Cutting each into a live and a deleted half was measured and not taken. The road walks of `ls` read them whole, by a statement that names no side on purpose (`roads.py`, `_first_key`). EXECUTED, by the walk probe: with halves, an `ls` of 60 hidden homes with no statistics visited 2,078 rows in place of 525.

#### 4. The stored format takes the next free number when this part lands

`SCHEMA_FORMAT_VERSION` goes up by one and `SCHEMA_FORMAT_DIGEST` is set, as part 4 decides. No step is registered, since `COMMITTED_FORMAT_VERSION` is `None`. The number is not fixed here, because pull request 140 takes one too.

### The side of the visible set

#### 5. `visible_entries` and `visible_entries_through` take `side`, a keyword with no default

`ranges.py` holds `VisibleSide = Literal["live", "deleted", "both"]`. With `"live"` or `"deleted"` every branch carries `tombstone_side(entry, trashed=...)`. With `"both"` no branch carries a term, which is today's set. `Visibility.entries(scope=None, *, side)` and `Visibility.narrow(stmt, scope=None, *, side)` take it too and pass it on. The docstrings that say a deleted row "is judged exactly as a live one" say what `side` does instead. Reason: with no default, a caller cannot forget it.

| Caller | Side |
|---|---|
| `listings.py`, a listing in the trash view, and the generic floor's live listing | `"deleted"`, and `"live"` |
| `search.py`, the vector leg | `"deleted"` where the scope is the trash view, else `"live"` |
| `lexical.py`, `_visible_corpus` | `"both"` |

The word ranking keeps `"both"`, and its answers do not change. READ: it counts the documents of the caller's corpus here and the documents that hold a word in `_visible_chunks`, and neither names a side. A side on one alone could count more documents with a word than documents. Changing both changes scores, which belongs to the ranking parts of [the other half](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md).

### The read of a page

#### 6. A live `tree` is read by `visible_page`, a union of limited seeks that selects the columns itself

`ranges.py` gains two names.

- `PageWindow`, a `NamedTuple` of `lo: str`, `hi: str`, `limit: int | None` and `depth: int | None`. `lo` and `hi` are exclusive. `lo` is the later of the page's key and `descendant_bounds(root)`'s first value.
- `visible_page(entry, columns, window, terms, rights, read, profile) -> Select`. `terms` are the liveness and metadata terms of `liveness_filters`. `rights` is the caller's `Rights`, or `None` when every row passes. `read` is the `GrantsRead`, or `None`.

`Visibility.page(columns, window, terms)` in `rights.py` calls it with the view's own rights. In `listings.py`, `tree_rows`, `_TreePage` and `_TreePage._roads_among` use it for a live folder on a dialect with a range source. That covers a page, a whole call and the check of a road.

The statement selects `columns`, with `path`, `owner_id` and `everyone_level` added where they are missing. It merges its branches with `UNION ALL`, orders them by `path` and limits them again. It never joins the entries a second time. Every row still passes `Visibility.holds`, as today.

Reason: a join of a computed set back to the table is what the planner gets wrong with no statistics. With no join there is nothing to get wrong. EXECUTED: over the stores of the statistics probe the prototype visited 606, 1,206 and 2,406 rows for a whole call, where `dev` visited up to 4,322,403.

#### 7. A term that decides whether a row is visible stands inside a branch's limit, and a term that only keeps branches apart stands outside

| Branch | Index | Inside the limit | Outside |
|---|---|---|---|
| Everyone leg, one for each everyone level from `need` to 5 | `LIVE_EVERYONE_INDEX` | the everyone level, and outside every hole | nothing |
| Grant leg, points | `LIVE_PATH_INDEX` | the point | the everyone leg does not return the row |
| Grant leg, ranges | `LIVE_PATH_INDEX` | the range | the same |
| Own leg, one for each owner | `LIVE_OWNER_INDEX` | the owner, and the owner's pieces | the same, and the row lies in none of the caller's grant pieces |

A hole is a region where a change of posture is in flight and the everyone level is ignored. "The everyone leg does not return the row" is `everyone_level < need`, or the row lies in a hole. Every branch also holds the window and `terms` inside. Points take no limit, since each is one row. The grant leg is built from `Rights.span_pieces()` and the own leg from `Rights.owner_road_pieces()`, both cut to the window.

Where the statement reads the grants (`GrantsRead`), the shape is the same. *Sealed* stands inside every branch but the everyone leg and *joined*. *Widened* is a grant leg of its own. The grants' leg leaves out the widened pieces and the caller's own rows, outside its limit. *Joined* is a leg with nothing outside. The grants' leg limits each range to one row more than the page, because a range that does not include its upper bound reads that row and drops it.

Reason: the page is right only if no branch stops early without saying so. Every row inside a limit is one the caller may see. Take the branch that fills its limit at the earliest path. It holds a whole page of visible rows at or before that path, and every other branch is complete up to there. So the first rows of the merge are the first rows of the folder. If a term that keeps branches apart stood inside, a branch would walk on past rows another branch returns, and a closed folder would cost its whole size.

EXECUTED, by the rows probe: 2,592 pages over twelve random trees on both engines, with random postures, owners, grants, deletes, keys, limits and depths. No page differed from the rows the caller may list. On Postgres three of the trees sent the pieces and three read the grants.

#### 8. Where one of the caller's own ranges holds the whole window, the page is read as the system actor's

The test is that `span_pieces()`, cut to the window, is the one range `(lo, hi)`. `visible_page` then takes the single branch over `LIVE_PATH_INDEX` or `LIVE_DEPTH_INDEX`. Reason: every row there is the caller's to see. It is the commonest call, a caller listing inside a folder it was granted, and it costs one seek.

#### 9. A branch led by one value compares the pair, orders by the pair, and stops by its limit

For the everyone leg with no hole, the own leg where the owner's pieces hold the whole window and no level is asked, and the system actor's read of a level:

```sql
SELECT * FROM (
  SELECT ..., everyone_level AS lead FROM vfs_entries
  WHERE (everyone_level, path) > (:value, :lo) AND deleted_at IS NULL
  ORDER BY everyone_level, path LIMIT :limit
) AS led
WHERE lead = :value AND path < :hi
```

The value and the upper bound are tested outside the limit, so the read takes at most `limit` index entries and then stops. A whole call has no limit, so there the value is an equality. Reason: ordered by both columns, one kind of index answers without a sort, whatever the planner believes. It is the precedent of `_first_key` in `roads.py`. With an equality and no statistics, Postgres read a level through another index. EXECUTED: `tree /p max_depth=1` by the system actor on a store with no statistics visits 12 rows, where `dev` visits 3,141.

#### 10. On SQLite each branch is held to its index by the hint, and more than eight ranges drive one seek each

- Every single-table branch takes `INDEXED BY` through `pinned`, with the index of the table above.
- Up to `INLINE_OPENS` ranges are branches of their own on both engines. Their bounds are values of the statement.
- Past that, the unpacked ranges drive. On Postgres each drives a `LATERAL` select with its own order and limit. On SQLite, which has no lateral join, each drives `one.id IN (SELECT id ... ORDER BY path LIMIT :limit)`, where `one` is an alias of the entries. This is the split that `target_seek` already declares.
- SQLAlchemy checks that every table of a statement is joined, and it does not see through that `IN`. The join carries one more term, `one.path || '' > rng.lo`. It is true of every row, no index answers it, and it ties the two sides.

Reason: SQLite's planner chooses among partial indexes by statistics that can be old. EXECUTED: the plan of the second shape is one seek by row id for each row a range returns.

### Depth

#### 11. A page under `max_depth` reads one stream for each level

- `tree` first asks for the greatest live depth, by `SELECT depth ... ORDER BY depth DESC, path DESC LIMIT 1` over `LIVE_DEPTH_INDEX`. That is one more statement, sent only when `max_depth` is given.
- If the folder's depth plus `max_depth` reaches it, there is nothing deeper to leave out. The call is read with no bound.
- Otherwise each level is a stream of its own with `depth = :level`, and `filled` merges the streams by its frontier, as it does those of any listing.
- A call that would need more than `LEVEL_STREAMS = 16` streams is read as one stream with the term `depth <= :deepest_wanted`. The constant is in `listings.py`. It bounds statements and not depth: 12 to 15 levels is the tail of the reference deployment. Such a call reads the deeper rows in its range, as today.
- A whole call with no `limit` reads the same streams with no limit.

For a named caller a level changes two branches of decision 7. The everyone leg is one branch over `LIVE_DEPTH_INDEX`, `everyone_level + 0 >= need`, spelled so that the depth leads. The grant leg's ranges read `LIVE_DEPTH_INDEX`. The own leg keeps its index and filters by depth, so it may read the caller's own deeper rows.

So a named caller's page can read rows of the wanted level that everyone may not list, until it has its page. EXECUTED: `tree / max_depth=2` past a closed folder of 3,000 files visits 3,050 rows for ten. Decision 8 takes that cost away inside a granted folder: a page of that folder itself, at `max_depth=1`, visits 12. The worst case is the number of live entries at those levels in the window. An index that would remove it is under Choices to confirm.

Reason for one statement a level: the planner then sees the value and how common it is. A first shape of the prototype unpacked the everyone levels of decision 7 as rows and drove a seek for each. On Postgres with statistics it visited 15,531 rows for ten, through an index of the wrong order. That shape was dropped and its run was not kept.

`_slash_count` goes, and so does the paragraph of the `tree_rows` docstring that admits the deeper reads. `_depth` gives way to `Path.depth`.

#### 12. A road under `max_depth` shows as it does today

A hidden folder shows in `tree` as a bare name when a row the caller may list lies beneath it and within the bound. EXECUTED: with one grant at `/h/x/y`, `tree / max_depth=2` shows nothing, `max_depth=3` shows `/h`, `/h/x` and `/h/x/y`, and `ls /` shows `/h`. The test oracle knows this rule (`tests/support/oracles/derived.py:181`). Reason: this part changes cost and no answer.

### Postgres plans

#### 13. `range_settings` is renamed `read_settings`, and `_rows` sends it at the head of every read transaction

`DatabaseStorage._rows` (`backend.py:2301`) is the one place a read session is opened for a verb. After the isolation options and before `fn` it runs each statement of `profile.read_settings`, whoever calls. `Visibility.prepare`, `Stamping.prepare` and their two calls in `backend.py` (`:1547`, `:2089`) go. The value does not change: one statement that sets `jit` to `off` and `plan_cache_mode` to `force_custom_plan`, for that transaction. SQLite and the generic floor declare none and send none.

The plan names the read path's `run` as the place. `_rows` is one step further out, and `run` always passes through it. Reason: `find_entries`, the rungs and the embedder's reads pass through `_rows` and not through `run`. One place cannot be missed, and the lookup of the caller's rights is covered too.

It is sent in each transaction and never set on a connection. Reason: a pooler may hand the connection to another client, which is the rule `range_settings` already states. Writes, index passes and maintenance keep the server's settings.

#### 14. A lookup of live rows by path names the live side by the generation

In `rows_by_path` and `classify_misses` (`descent.py`), `tombstone_side(entry, trashed=False)` becomes `live_generation(entry)`. A live row's generation is 0, and a check on the table holds that true. The unique key of `path` and `name_generation` then answers the lookup by itself. Reason: every `tree` looks its folder up before it reads a page, so without this a `tree` of a store with no statistics still reads the whole store. EXECUTED: the `stat` of the lookup probe falls from 5,002 rows visited to 3, and with statistics it stays at 3. The precedent is `on_live_row` in `roads.py`. The other statements that name the live side by its deletion time are not changed.

#### 15. vfs sends no `ANALYZE` and adds no planner setting

The unmerged draft would analyze a table after first touch, after a rebuild and after a large batch. That is not taken. Reason: the plan asks for a statement driven by key, and that alone meets the outcome. A statement that needs statistics to be safe is not safe.

### What keeps the older read

#### 16. The trash view and the generic floor keep `narrow`

A listing in the trash view keeps its statement, its order and its road rule. It gains the side `"deleted"`, and its bound becomes `depth <= :deepest_wanted` in place of the count of slashes. The generic floor has no range source. Its live listing keeps one statement for each clause, with the side and the level as terms. Reason: a trash listing is rare, and the floor is fit for tests alone.

## Cost

Multipliers are the reference deployment's.

- **Per verb call, SQLite and Postgres.** A page by a named caller has at most six everyone branches and one or two for each other source. Each branch reads at most a page of index entries. EXECUTED: a page of ten rows visited 64 rows or fewer on Postgres in every world of the page probe, with statistics and no bound on depth. More than one range adds up to a page for each range. So 1,000 grants of 1,000 files or more and a page of 1,000 rows can read 1,000,000 rows. Past one page for each branch it never reads more than the rows the caller may see in the window, which is what every page reads today.
- **Per verb call, statements.** `tree` sends what it sends today. With `max_depth` it sends one more, and one for each level in place of one, 16 at most.
- **Per verb call, Postgres.** The settings are one short statement and one round trip. A partial caller pays it today. A caller with whole read rights pays it now. All reads together are 112,000 a day, so that is the ceiling.
- **Per file write.** A new row adds three index entries. SQLite's own statistics list 19 indexes on the table today. On Postgres an edit that changes an indexed column adds an entry to every index, these three included. At 1,050,000 file writes a day that is about 3,000,000 more entries. In a 10,000-file batch it is 30,000, in the same statements.
- **At rest.** Two bytes a row for `depth`, 20 MB. EXECUTED, by the weight probe, at 20,000 files with paths of 71 bytes: 106 bytes an entry for the depth index and 173 for each of the other two. At 10,000,000 files that is about 1.1 GB and 3.5 GB, INFERRED from the same slope. The plan's cost row holds the first alone.
- **Per deleted row.** Nothing. A deleted row stands in none of the three, so 365,000 deletes at one path add nothing to them or to a live page.
- **Per lock.** None is taken or held longer.

## Left as it is

- **`ls`, `glob` and `grep`.** A page of `ls` reads the folder's children by their own index and does not use the visible set. The other two filter rows another way. All three gain the settings of decision 13.
- **The road walks of `roads.py`** and the two indexes they read.
- **The road checks** `_owned_beneath` and `_open_beneath` in `rights.py`. Each already names the live side.
- **Rows a relabel leaves behind on Postgres.** A change of posture rewrites rows, and the dead versions stay in every index until a vacuum. A seek passes over them, as it does today.
- **`search` on a store with no statistics.** It serves the other half of the plan.

## Tests

Each is written first and seen failing. "Both engines" is SQLite in a file and `ENGINE_LEGS`, which is Postgres. Work is SQLite steps by the counter that `TestHiddenRoadCost` uses, and on Postgres rows visited, read from `EXPLAIN (ANALYZE)` under the settings. No test reads a clock.

`tests/storage/database/test_tree_cost.py`, new, over both engines. Each builds one world twice, small and large, and asserts that the large one costs less than twice the small one.

- `test_a_page_of_a_tree_costs_the_same_in_a_large_folder`: 100 and 3,000 files. Cases: the system actor, a caller granted the folder, a caller who sees it through its posture, and a caller who owns its rows.
- `test_a_page_of_a_tree_reads_no_deleted_row`: 0 and 2,000 deletes at one path, in the same cases. Deleted rows are owned by the caller in one case and open to everyone in another, so each new index is needed.
- `test_a_whole_tree_reads_no_deleted_row`: the same with no `limit`.
- `test_a_page_under_max_depth_reads_nothing_below_the_bound`: 100 and 3,000 files three folders down.
- `test_a_late_page_costs_what_the_first_did`: the first page of 3,000 files and one past the 2,900th.
- `test_a_tree_of_a_store_with_no_statistics_grows_with_its_rows`: Postgres. 60, 120 and 240 folders, one grant, no `ANALYZE` and autovacuum off for the table. Each doubling costs less than three times the one before. On `dev` it is four times.
- `test_each_branch_seeks_its_own_index`: SQLite. The plan of a page names the three new indexes and `LIVE_PATH_INDEX`, no scan of the entries and no `one` read but by row id.

`tests/storage/database/test_ranges.py`, unit:

- `test_every_branch_of_the_visible_set_names_its_side`: over both functions and the three sides, on the rendered text.
- `test_the_visible_set_has_no_default_side`: a call without it is a `TypeError`.
- `test_a_term_that_keeps_branches_apart_stands_outside_the_limit`: over `visible_page`, with grants, an owner and a hole.
- `test_a_window_inside_one_range_is_one_branch`.
- `test_a_hole_is_outside_the_everyone_leg_and_inside_the_grant_leg`: the pages of a view whose rights hold a hole, against `Rights.admits`. The rows probe made none.

`tests/storage/database/test_tree_pages.py`, new, the leak test, over both engines:

- `test_every_page_is_the_rows_the_caller_may_list`: the rows probe with fixed seeds, for pieces sent and grants read, with holes and a session's folder. The expected rows come from `Rights.admits` over all rows. It fails on a row too many and on a row lost.
- `test_no_page_names_a_closed_row_at_the_wanted_level`: a closed folder beside an open one under `max_depth`.
- `test_a_bound_past_sixteen_levels_answers_the_same`: a folder 20 levels deep, with `max_depth` of 16 and 17. The first sends 16 page statements and the second one.
- `test_a_bound_with_nothing_below_it_is_one_stream`: one page statement when no live row lies deeper than the bound.

`tests/storage/database/test_depth.py`, new, over both engines:

- `test_every_row_holds_the_depth_of_its_path`: after first touch, `write` with parents, `mkdir`, `move` of a folder up and down, `copy`, `delete`, `restore` in place, `restore` to another path, and the making of a home. It reads every row, deleted ones too.
- `test_a_row_without_a_depth_is_refused`: a direct insert.

`tests/storage/database/test_caller_rights.py` and `test_dialects.py`:

- `test_the_read_settings_run_once_in_every_read_transaction` replaces `test_the_range_settings_run_for_a_partial_view_only_whether_or_not_the_fields_are_named` (`:319`). It expects 1 for the partial caller, the whole one and the system actor.
- `test_the_read_settings_hold_in_the_read_and_leave_the_connection_as_found` replaces the test at `:347`, and adds the system actor. `DRIVER_LEGS`.
- `test_no_read_verb_is_served_a_generic_plan`: Postgres. Eight calls each of `tree`, `ls`, `stat`, `read`, `glob`, `grep`, `search` and a graph walk by the system actor on a pool of one. `pg_prepared_statements` holds no statement over the entries with a generic plan. On `dev` it fails for the first six at least.

`tests/storage/database/test_descent.py::test_a_live_lookup_is_one_seek_with_no_statistics`: Postgres, 5,000 files, never analyzed. The plan visits as many rows as paths asked.

`tests/storage/database/test_lexical.py::test_a_side_does_not_change_a_word_ranking`: a named caller's scores with and without deleted files, equal to those pinned from `dev`. It passes before the change and guards it.

**Tests that break and are edited.**

- The three literals of the format number (`tests/models/test_rows.py:278`, `tests/support/cursor_contract.py:154`, `tests/storage/database/test_versions.py:303`), or what part 4 leaves of them, and the lists of indexes in `tests/models/test_rows.py`.
- Rows inserted straight into the table with no depth: `tests/support/commit_worlds.py` (`land`), `tests/support/storage_contract.py`, and `test_reads.py`, `test_trash.py`, `test_commits.py`, `test_races.py`, `test_coherence.py`, `test_engine.py`, `test_bulk.py`, `test_descent.py`, `test_edges.py`, `test_modes.py` and `test_writes.py` in `tests/storage/database/`. Each takes `depth=Path(path).depth`.
- Tests that update `path` alone: `test_coherence.py:102` and `:192`, `test_writes.py:2383` and `test_session_folder_index.py:229`. Each sets both.
- `test_dialects.py:203` to `:209` and `test_rights.py:353`, for the new name.
- Callers of `visible_entries`, `entries`, `narrow` and `prepare`: `test_ranges.py`, `test_rights.py:279` and `test_grants_read.py`. Where the last asserts which indexes a `tree` walked, it names the new ones.
- Counts of statements on Postgres for a caller with whole rights go up by one. `EXPECTED_STATEMENTS` of part 9 is for verbs that write and does not move.

`TestHiddenRoadCost` in `test_rights.py` stays as it is and must pass.

## Scope

**In.** `src/vfs/models/rows.py`; and in `src/vfs/storage/backends/database/`: `ranges.py`, `rights.py`, `listings.py`, `backend.py` (`_rows`, `_viewed`, `find_entries`), `caller_rights.py`, `descent.py`, `dialects.py`, `search.py` and `lexical.py` (the side each passes), and the writers `engine.py`, `writes.py`, `topology.py`, `trash.py` and `homes.py`. The tests above, and `tests/lint/allowlist.py`, where `PATH_STATEMENT_SIDES` gains the point branch of `visible_page` as `live`.

**Out.**

- The word ranking's own treatment of deleted files, and `search` with no statistics: [the other half's plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md).
- The statements of `move` and `copy`: part 9.
- A migration of a store that holds files: part 4's registry, after the first release.
- `traverse.py`: it reads no visible set.

One pull request, green when it lands. The build takes the column and its writers first, then the lookups and the settings, then the side, then the page.

## What the docs must say

- The docstring of `dialects.py` for `read_settings`: sent at the head of every read transaction, and why JIT is off for a caller with whole rights too.
- The module docstrings of `ranges.py`, whose examples pass a side, and of `caller_rights.py`, which says that a whole view "issues none of the dialect's range settings".
- The docstrings of `tree_rows` and `rows_by_path`.
- No page under `documentation/` changes. READ: none names the settings, and the public docstring of `tree` promises nothing about cost.

## Earlier decisions this reverses

- [A shallow page](../2026-11-21-a-shallow-tree-page-reads-only-its-depth/spec.md) and [the tree by a named caller](../2026-12-04-a-tree-by-a-named-caller-reads-no-deleted-row/spec.md) each keep the visible set as it is and add one term. A page here does not use that set.
- The rule that a caller with whole rights is sent no settings, pinned by the test at `test_caller_rights.py:319`. Its reason was that such a read has no range branch. A generic plan harms it without one.

## Not checked

- Postgres 15, 17, 18 and 19, and psycopg. CI has the legs.
- A page while a change of posture is in flight, and a page in a session's folder. The two terms were written into the prototype and no probe made either. The tests name both.
- The sizes at 10,000,000 files. The index weights are from 20,000.
- What three more indexes add to a 10,000-file batch or to the nightly million. The entries were counted by reason and no batch was run.
- `search` and a graph walk were not in the sixth-call probe.
- On SQLite the probes insert rows past the store's own statistics pass, so "no statistics" there means old statistics.
- The one failure of `TestHiddenRoadCost` in CI on 2026-12-09, 765 steps against 88, was not explained or seen again.
- That autovacuum can be held off for a table in the test schema by the test's own login is INFERRED.

## Choices to confirm

- **Two more live indexes, about 3.5 GB at 10,000,000 files.** The side taken: yes, both. Without the everyone index, a deleted row in an open folder is walked by every page. Without the owner index, the same holds for files an agent deletes and makes again itself. An index can be dropped later with no change of an answer. The other side keeps the depth index alone and leaves both costs.
- **A named caller under `max_depth` passes closed rows at the wanted levels.** The side taken: accept it, bounded by those levels. The other side adds `(everyone_level, depth, path)` over the live rows, about 1.7 GB more, and the everyone leg then reads one branch for each everyone level again. It can be added later.
- **JIT is off for callers with whole rights too.** The side taken: yes, by sending the same one statement. The other side sends the plan setting alone to them and needs a second field. The source left this open, and what JIT gives a whole caller's large read was not measured.

## One line

Every row stores its depth, live rows have indexes of their own, and a page of `tree` is a few limited seeks merged by path, so it costs the page whatever was deleted, however deep the folder goes and however often it is asked.
