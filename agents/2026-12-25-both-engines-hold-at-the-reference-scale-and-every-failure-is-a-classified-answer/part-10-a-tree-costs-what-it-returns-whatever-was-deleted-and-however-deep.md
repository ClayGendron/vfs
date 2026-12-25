# A tree costs what it returns, whatever was deleted and however deep

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-10-spec-review.md) is answered in the text. Nothing is built. It is part 10 of [the plan](plan.md), which cuts the second half of spec 9 of [the ten specs that stand before 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves stories K7 and D4 of [the roadmap](../../context/standards/roadmap.md). It is converted from [a tree by a named caller](../2026-12-04-a-tree-by-a-named-caller-reads-no-deleted-row/spec.md), [a shallow page](../2026-11-21-a-shallow-tree-page-reads-only-its-depth/spec.md), [whole read rights on Postgres](../2026-12-18-a-caller-with-whole-read-rights-on-postgres-is-never-served-a-generic-plan/spec.md), and the `tree` half of a draft on an unmerged branch, `origin/claude/pensive-pasteur-uxfqb3:agents/2026-12-17-tree-and-search-on-postgres-cost-what-they-return-before-the-store-is-analyzed/spec.md`. It rests on parts 4 and 9.

Claims carry a label. EXECUTED means a probe ran. READ means the code was read at `0b0dbfda`. INFERRED means neither. Postgres is 16.16 in every probe.

- Six probes measured `dev` and the first prototype, [`candidate.py`](probes/part-10/candidate.py): [what a page costs](probes/part-10/a_page_costs_what_it_returns_output.md) (the page probe), [whether a page returns the right rows](probes/part-10/the_page_returns_the_rows_of_the_whole_set_output.md), [a store with no statistics](probes/part-10/a_store_with_no_statistics_and_many_grants_output.md) (the statistics probe), [a lookup of one path](probes/part-10/a_path_looked_up_on_a_store_with_no_statistics_output.md) (the lookup probe), [the sixth call](probes/part-10/the_sixth_call_by_the_system_actor_output.md) (the sixth-call probe) and [the road walks](probes/part-10/the_road_walks_read_the_live_half_output.md) (the walk probe).
- **The read this spec decides is the amended prototype, [`amended.py`](probes/part-10/round-1/amended.py), with [`whole.py`](probes/part-10/round-2/whole.py) for a whole call.** Five probes measure the first: [which index each branch seeks](probes/part-10/round-1/which_index_each_branch_seeks_output.md) (the index probe), [every page against the rights](probes/part-10/round-1/every_page_against_the_rights_output.md) (the rows probe), [the first tables again](probes/part-10/round-1/the_first_tables_again_output.md) (the second page probe), [the weight of the indexes](probes/part-10/round-1/what_the_amended_indexes_weigh_output.md) (the weight probe) and [what an index pass reads](probes/part-10/round-1/what_a_pass_reads_through_rows_output.md) (the pass probe). Where one of them reads a call whole, it does so in pages of 10,000, which decision 9 does not take.
- Two probes measure the whole call: [its cost, and that of a large page](probes/part-10/round-2/what_a_whole_call_and_a_large_page_cost_output.md) (the whole-call probe) and [the rows probe again](probes/part-10/round-2/every_whole_call_against_the_rights_output.md), with each whole call one statement for each stream.

## The outcome wanted

- **A page of `tree` costs the page.** The size of the folder adds nothing to it, for the system actor and for a named caller.
- **A deleted row adds nothing to a page of a live `tree`**, however many a path has gathered and whenever Postgres last counted the table.
- **`tree` with `max_depth` does not read what lies below the bound.**
- **The sixth call costs what the first did.** On Postgres no read verb is served a plan made without its values, whoever calls it.
- **A Postgres store that was never analyzed answers `tree` in work that grows with its rows, never with their square.**

No name, argument, row or order of an answer changes. It is seen by counting work: steps on SQLite, and rows visited on Postgres.

Five bounds are looser than the first line.

- **Many grants.** A caller with many grants beneath the folder may read one page for each range that lies in the window. 1,000 grants of 1,000 files and a page of 1,000 rows can read 1,000,000 rows, and never more than the caller may see there. Where the statement reads the grants itself, a range that ends before the key still costs one empty seek a page.
- **`max_depth`.** A named caller's page may also read rows at the levels it lists that are closed to that caller. Decision 11 says when, and [Choices to confirm](#choices-to-confirm) holds the way to close it.
- **A change of posture in flight.** While it runs, the labels of its region are not trusted. A page whose window holds the region passes the rows there that are labelled open. EXECUTED, by the index probe: 2,046 rows for 11, past a region of 2,000 files. `dev` passes them too.
- **A whole call**, one with no `limit`, reads the folder's live rows once for each source of rights that reaches them, in one statement for each stream. Where the folder is a large share of a small store, or a filled store was last analyzed while nearly empty, Postgres may scan the table for it, once for each branch. Decision 9 has the figures.
- **A large page on Postgres.** Where a page is a large share of what is left of the folder, Postgres may read all that is left and sort it, because that touches fewer blocks. EXECUTED, by the whole-call probe: 24,000 rows for a page of 10,001 of an open folder, by 1,099 blocks. Pages of 1,001 stayed on the index at 8,000 files and at 24,000. In a store last analyzed while it held folders alone, such a page may scan the table once for each branch, until the next analyze: 612,036 rows for 10,001.

## Builds on

- **Part 4 of [the plan](plan.md), specified and not built.** The plan says that it owns "`Migration`, `migrations.py` and the registry", "the schema digest and its test" and "`COMMITTED_FORMAT_VERSION`". This part changes a table, so it adds one to `SCHEMA_FORMAT_VERSION` and sets `SCHEMA_FORMAT_DIGEST`. While `COMMITTED_FORMAT_VERSION` is `None`, a bump needs no step.
- **[Part 9](part-9-ten-thousand-moves-or-copies-are-bounded-statements-and-every-verb-has-a-pin.md), specified and not built.** Its decision 3 moves roots by `claim_values`, its decision 4 keeps `_apply_rewrites` for the rows beneath and says "Part 10 adds the depth to it", and its decision 6 copies by `bulk_insert`. Those statements write `path`, so they write `depth` too (decision 2). Its decision 10 holds an exact count for every verb in `EXPECTED_STATEMENTS`. This part changes some of those counts, and Tests says which.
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
- EXECUTED, by the page probe: ten rows of `/p` for a caller with one grant on it. Work is SQLite steps, then Postgres rows visited, with statistics. Every label is `none`. The work of `dev` includes the call's lookups. The decided columns are the second page probe's, of the page's statements alone.

| What `/p` holds | SQLite, `dev` | SQLite, decided | Postgres, `dev` | Postgres, decided |
|---|---|---|---|---|
| 3,000 files | 77,720 | 300 | 9,491 | 11 |
| 100 files and 6,000 rows deleted at one path | 149,720 | 300 | 18,645 | 11 |
| 100 files and 3,000 more three folders down | 78,920 | 300 | 9,641 | 11 |
| the last, with `max_depth=1` | 127,060 | 340 | 9,641 | 12 |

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
| `topology.py`, the moved roots, by part 9's `claim_values` | `dest.depth` of each pair, one more name in `names` and one more value in `RowClaim.assign` |
| `topology.py`, the moved descendants, by `_apply_rewrites` | `Path._brand(row["b_path"]).depth`, one more value of each row of the driver's list |
| `topology.py`, the copied rows | `Path._brand(path).depth` of each copy's new path |
| `trash.py`, the folders a restore makes | `ancestor.depth` |
| `trash.py`, `_restore_moved_entry`, root and descendants | `plan.dest.depth`, and the depth of each new path |
| `homes.py`, `_assumed` | `Path._brand(path).depth` |

Each of these statements already sends the new path from Python, so the depth is worked out beside it and no statement is added. A test over the whole table (`test_every_row_holds_the_depth_of_its_path`) runs after each verb that writes a path. Reason: one derived value with several writers drifts unless one test compares all of them.

#### 3. Three indexes hold the live rows alone, and none is removed

Each has the terms of `_on_side(trashed=False)`. Their names are constants beside `LIVE_PATH_INDEX` in `src/vfs/models/rows.py`.

| Constant | Name | Key |
|---|---|---|
| `LIVE_DEPTH_INDEX` | `ix_vfs_entries_live_depth_path` | `depth, path` |
| `LIVE_EVERYONE_INDEX` | `ix_vfs_entries_live_everyone_path` | `(0 + everyone_level), path` |
| `LIVE_OWNER_INDEX` | `ix_vfs_entries_live_owner_path` | `('' \|\| owner_id), path` |

The plan decided the first. The other two are added here. Reason: the everyone leg and the own leg seek `ix_vfs_entries_everyone_path` and `ix_vfs_entries_owner_id`, which hold both sides. A side term filters what those indexes return, and it does not stop them from walking the deleted rows of a path.

**The last two are led by an expression that changes no value.** `models/rows.py` holds the two expressions as functions, `everyone_key(entry)` and `owner_key(entry)`, and the index and the read both call them, so they cannot drift. Reason: with the plain columns the older index on the same pair answers whatever the new one answers. Postgres then chooses between them by statistics, and was seen to take the older one and walk 4,000 deleted rows for a page of ten. An index is used for an expression only where it is spelled the same way, so no older index can answer a branch. The spelling is `0 + everyone_level` and not `everyone_level + 0`, because `ranges.py` already writes the second where no index may answer (`_FENCE`).

A key with the generation in the middle, `everyone_level, name_generation, path`, was tried beside it and not taken. It takes the order away from the older index and leaves it the leading column. EXECUTED, by the index probe, at 2,000 live files a folder and 2,000 deletes a path:

| Statistics | Call | Generation in the middle | Expression |
|---|---|---|---|
| gathered before the deletes | a page of `/own` | 11 | 11 |
| gathered before the deletes | `/own` to its end, 2,000 rows | 6,000 | 2,000 |
| gathered while the store held folders alone | a page of `/own` | 4,011 | 11 |

The two carry `.ddl_if(dialect=("sqlite", "postgresql"))`, as `uq_vfs_edges_fs_parent` does. Reason: the generic floor does not read them (decision 16), and an engine without indexes on expressions would refuse the table.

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

- `PageWindow`, a `NamedTuple` of `lo: str`, `hi: str`, `limit: int | None` and `depth: int | None`. A `limit` of `None` is a whole call (decision 9). `lo` and `hi` are exclusive. `lo` is the later of the page's key and `descendant_bounds(root)`'s first value.
- `visible_page(entry, columns, window, terms, rights, read, profile) -> Select`. `terms` are the liveness and metadata terms of `liveness_filters`. `rights` is the caller's `Rights`, or `None` when every row passes. `read` is the `GrantsRead`, or `None`. With a `depth` it takes one more argument, `admitted: ColumnElement[bool] | None`, the row filter of decision 11, and builds one branch.

`Visibility.page(columns, window, terms)` in `rights.py` calls it with the view's own rights. In `listings.py`, `tree_rows`, `_TreePage` and `_TreePage._roads_among` use it for a live folder on a dialect with a range source. That covers a page, a whole call and the check of a road.

The statement selects `columns`, with `path`, `owner_id` and `everyone_level` added where they are missing. It merges its branches with `UNION ALL`, orders them by `path` and limits them again. It never joins the entries a second time. Every row still passes `Visibility.holds`, as today.

Reason: a join of a computed set back to the table is what the planner gets wrong with no statistics. With no join back to the entries, what is left to get wrong is the index of one branch, and decisions 3, 7, 9 and 10 fix it for each. EXECUTED, by the second page probe: over the stores of the statistics probe the amended read visited 5 rows for the 5 it returned, at all three sizes, where `dev` visited up to 4,322,403.

#### 7. A term that decides whether a row is visible stands inside a branch's limit, and a term that only keeps branches apart stands outside

| Branch | Index | Inside the limit | Outside |
|---|---|---|---|
| Everyone leg, one for each everyone level from `need` to 5 | `LIVE_EVERYONE_INDEX` | the everyone level, and outside every hole | nothing |
| Grant leg, points | the unique key of `path` and `name_generation`; `LIVE_PATH_INDEX` on SQLite | the point | the everyone leg does not return the row |
| Grant leg, ranges | `LIVE_PATH_INDEX` | the range | the same |
| Own leg, one for each owner | `LIVE_OWNER_INDEX` | the owner, and the owner's pieces | the same, and the row lies in none of the caller's grant pieces |

A hole is a region where a change of posture is in flight and the everyone level is ignored. "The everyone leg does not return the row" is `everyone_level < need`, or the row lies in a hole. Every branch also holds the window and `terms` inside. Points take no limit, since each is one row. The table is of a page with no bound on depth; decision 11 has the other. The grant leg is built from `Rights.span_pieces()` and the own leg from `Rights.owner_road_pieces()`, both cut to the window.

**On Postgres each point drives a `LATERAL` select of its own**, `path = :point AND name_generation = 0` beside the metadata terms of `terms`, kept whole by `OFFSET 0`. The planner turns a plain join, and reads the live rows whole. The deletion time is left out of that select, because beside it every index over the live rows alone answers. EXECUTED: with it, a page for five points on a store with no statistics visited 2,773 rows, in a trial whose run was not kept. Without it, a page of `/` by a caller with five single files visits 38 rows at 100 files a folder and 38 at 2,000, in all four states of the statistics. On SQLite the join keyword and the hint hold the seek.

**"The everyone leg does not return the row" is spelled `everyone_level + 0 < need`** (`_FENCE`). Reason: SQLite pushes the plain term into the driven read of decision 10 and walks an index over it.

Where the statement reads the grants (`GrantsRead`), the shape is the same. *Sealed* stands inside every branch but the everyone leg and *joined*. *Widened* is a grant leg of its own. The grants' leg leaves out the widened pieces and the caller's own rows, outside its limit. *Joined* is a leg with nothing outside. The grants' leg limits each range to one row more than the page, because a range that does not include its upper bound reads that row and drops it. A whole call has no limit to add to.

Reason: the page is right only if no branch stops early without saying so. Every row inside a limit is one the caller may see. Take the branch that fills its limit at the earliest path. It holds a whole page of visible rows at or before that path, and every other branch is complete up to there. So the first rows of the merge are the first rows of the folder. If a term that keeps branches apart stood inside, a branch would walk on past rows another branch returns, and a closed folder would cost its whole size.

EXECUTED, by the rows probe: 3,177 pages over eight random trees on both engines, with random postures, owners, grants, deletes, keys, limits and depths. Each tree was read as it stands, with a hole, with a sealed region, with a folder joined inside it, and with a widened region. The rows expected are those `Rights.admits` passes, and no page differed. On Postgres two of the trees sent the pieces and two read the grants.

#### 8. Where one of the caller's own ranges holds the whole window, the page is read as the system actor's

The test is that `span_pieces()`, cut to the window, is the one range `(lo, hi)`. `visible_page` then takes the single branch over `LIVE_PATH_INDEX` or `LIVE_DEPTH_INDEX`. Reason: every row there is the caller's to see. It is the commonest call, a caller listing inside a folder it was granted, and it costs one seek.

#### 9. A branch led by one value holds that value and the window inside its limit, and orders by the whole key

A led branch is an everyone leg, the own leg, or a read of one level. The *lead* is the first column of its index: `everyone_key`, `owner_key` or `depth`. On Postgres:

```sql
SELECT ... FROM vfs_entries
WHERE (0 + everyone_level, path) > (:value, :lo) AND (0 + everyone_level, path) < (:value, :hi)
  AND deleted_at IS NULL
ORDER BY 0 + everyone_level, path LIMIT :limit
```

The two comparisons are one stretch of the index. The read is closed above as well as below, because another term inside the limit, a hole or the row filter of decision 11, would otherwise carry it on into the next value's rows. Reason for the order: ordered by the whole key, one index answers without a sort, whatever the planner believes. It is the precedent of `_first_key` in `roads.py`. With an equality in its place and no statistics, Postgres read a level through another index.

On SQLite the lead is an equality, the path is between its bounds, and the order is the path. Reason: SQLite seeks no row comparison on an index that an expression leads. EXECUTED: that spelling cost 754,600 steps for a page in a trial whose run was not kept, and this one costs 2,340. The hint of decision 10 holds the index there.

An owner whose pieces do not hold the window takes one such read for each piece.

EXECUTED, by the index probe, a page of 11 rows on Postgres by a caller with one folder granted, at 100 and at 2,000 files a folder. Every count is the same with no statistics, and with statistics gathered while the store held folders alone, before the deletes, and after them:

| Call | 100 files | 2,000 files |
|---|---|---|
| `/` | 45 | 45 |
| a folder everyone may read, with deletes at one path | 22 | 22 |
| a folder of the caller's own files, with deletes at one path | 11 | 11 |

**A whole call is one statement for each stream, with the same branches and no limit, on both engines.** `filled` asks a stream for no batch, as it does today, and `PageWindow.limit` is then `None`: no branch, no range and no merge has a limit. Each branch keeps its order. A call with an `after` and no `limit` is read the same way from its key. `tree_rows` reads a whole live call through `filled` with no limit, in place of `_visible_rows`, and works out its bare road folders as today.

Reason: pages would read a late branch again on every page, and Postgres would sort what is left of the folder once a page. EXECUTED, by the whole-call probe: a whole call of `/` by a caller with forty folders granted, of 16,000 files in all, beside 16,000 open files, 16,000 of the caller's own and 16,000 closed. Postgres is in rows visited, SQLite in steps, and 48,041 rows come back. 2,000 deletes lie at one path of each part the caller sees.

| Statistics | One statement | Pages of 10,000 |
|---|---|---|
| Postgres, never gathered | 48,001 | 102,162 |
| Postgres, gathered while the store held folders alone | 48,001 | 140,205 |
| Postgres, gathered before the deletes, and after them | 48,001 | 140,205 |
| SQLite | 2,722,240 | 5,581,660 |

No older index holds the expression that leads a branch, so with no limit a named caller's branches still read no deleted row. Postgres may prefer to scan the table, deleted rows with it, in two cases.

- **The system actor's call over a large share of the store.** EXECUTED: `/` whole was one scan of 70,045 rows for 64,044.
- **A store last analyzed while nearly empty.** It then scans once for each branch. EXECUTED, with one folder granted and 24,000 files a part: 612,036 rows for an open folder's 24,000, six scans of the table. Autovacuum analyzes a table once about a tenth of it has changed, so it ends that state soon after a load (INFERRED).

#### 10. On SQLite each branch is held to its index by the hint, and more than eight ranges drive one seek each

- Every single-table branch takes `INDEXED BY` through `pinned`, with the index of the table above.
- Up to `INLINE_OPENS` ranges are branches of their own on both engines. Their bounds are values of the statement.
- Past that, the unpacked ranges drive. On Postgres each drives a `LATERAL` select with its own order and limit. In a whole call the select keeps its range and its order, and takes `OFFSET 0` in place of the limit.
- SQLite has no lateral join, and a table function there takes a value of the row before it. So each range drives a list of ids, `json_each((SELECT json_group_array(id) FROM (SELECT id ... ORDER BY path LIMIT :limit)))`, and each id drives the entries by `one.id = hit.value`, where `one` is an alias of the entries. Both joins are written with the profile's keyword, `CROSS JOIN`, which holds the order.
- With no limit there is no list of ids on SQLite. The unpacked ranges drive the entries themselves, joined by the profile's keyword, with the hint on `LIVE_PATH_INDEX` and the range's two bounds as the term.
- SQLAlchemy checks that every table of a statement is joined, and it does not see through that argument. Where there is a list, the join of the ranges to it carries one more term, `hit.key + 0 >= 0 * length(rng.lo)`. It is true of every pair, and it ties the two sides.

Reason: SQLite's planner chooses by statistics that can be old. A first shape, `one.id IN (SELECT id ...)`, was dropped for that. EXECUTED: with forty ranges and the statistics a new store starts with, it read the entries whole for each range, 1,136,700 steps at 100 files a folder and 67,193,300 at 2,000, in a trial whose run was not kept. The shape decided costs 8,020 and 20,020, and the same with statistics gathered last. It grows until each range holds a page and then stops.

Reason for the order in a whole call's `LATERAL` select: without it any index over the live rows answers the range, and the planner believes each nearly empty in a store with no statistics. EXECUTED, by the whole-call probe: forty folders of 30 files, never analyzed, visited 390,081 rows for the 3,641 of `/` without the order, through the index of children, and 3,681 with it.

### Depth

#### 11. A page under `max_depth` reads one stream for each level

- `tree` first asks for the greatest live depth, by `SELECT depth ... ORDER BY depth DESC, path DESC LIMIT 1` over `LIVE_DEPTH_INDEX`. That is one more statement, sent only when `max_depth` is given.
- If the folder's depth plus `max_depth` reaches it, there is nothing deeper to leave out. The call is read with no bound.
- Otherwise each level is a stream of its own with `depth = :level`, and `filled` merges the streams by its frontier, as it does those of any listing.
- A call that would need more than `LEVEL_STREAMS = 16` streams is read as one stream with the term `depth <= :deepest_wanted`. The constant is in `listings.py`. It bounds statements and not depth: 12 to 15 levels is the tail of the reference deployment. The term is one more of `terms`, so for a named caller it stands inside the limit of each branch of decision 7. Such a call reads the deeper rows in its range, as today.
- A whole call with no `limit` reads the same streams, each as one statement (decision 9).

**For a named caller a level is one branch and not a union.** It is the led read of `(depth, path)` with the row filter inside its limit. The filter is `Visibility.row_predicate()`, which `grep.py:729` and `scope.py:347` already use and which spells the same law as `Rights.admits`, holes and sealed regions included. Its bound values are few, since more than `INLINE_OPENS` ranges ride as one. `Visibility.page` passes it to `visible_page` as `admitted`.

Reason: the everyone leg of a level has to pass every closed row of the level until it has its page, since no index leads with both. With the caller's own rows and granted rows admitted in the same read, it stops no later, and often sooner. So the other legs would add work and save none. No branch then leaves the level: the caller's own deeper rows are not read, and nor are another caller's.

So a named caller's page can read rows of the wanted level that are closed to that caller, until it has its page. EXECUTED, by the index probe: `tree / max_depth=2` past a closed folder of 2,000 files visits 2,018 rows for 11, and `max_depth=1` in a folder of the caller's own files, which sorts last, visits 12. Decision 8 takes that cost away inside a granted folder. The worst case is the number of live entries at those levels in the window. At the reference deployment `/home` at `max_depth=1` passes at most 1,000 closed homes. A bound of five or more at `/` reaches the levels where most files lie, and one page by a caller who may see little can pass millions of rows there. `dev` passes those and every deeper row too. An index that would remove it is under Choices to confirm.

Reason for one statement a level: the planner then sees the value and how common it is, and the merge is `filled`'s, which every listing uses.

`_slash_count` goes, and so does the paragraph of the `tree_rows` docstring that admits the deeper reads. `_depth` gives way to `Path.depth`.

#### 12. A road under `max_depth` shows as it does today

A hidden folder shows in `tree` as a bare name when a row the caller may list lies beneath it and within the bound. EXECUTED: with one grant at `/h/x/y`, `tree / max_depth=2` shows nothing, `max_depth=3` shows `/h`, `/h/x` and `/h/x/y`, and `ls /` shows `/h`. The test oracle knows this rule (`tests/support/oracles/derived.py:181`). Reason: this part changes cost and no answer.

The check of a road under a bound reads the levels from one below the folder it asks about to the deepest wanted, by the rule of decision 11, each with a limit, and stops at the first row shown.

### Postgres plans

#### 13. `range_settings` is renamed `read_settings`, and `_rows` sends it at the head of every read transaction

`DatabaseStorage._rows` (`backend.py:2301`) is the one place a read session is opened for a verb. After the isolation options and before `fn` it runs each statement of `profile.read_settings`, for every caller of a verb.

**Index passes are left out by an argument.** `_rows` and `_execute_as` take a keyword, `settled: bool = True`, and send the settings only when it is true. READ: `_maintenance` hands both to every pass (`backend.py:1957`, `:1960`). It hands them as `partial(self._execute_as, settled=False)` and `partial(self._rows, settled=False)`, so a read of a pass keeps the server's settings, and `maintenance.py` does not change. The read half of `accept_body` and the reads of the kernel through `_record_read` are reads of a verb and are sent them. EXECUTED, by the pass probe: a `rebuild` of ten files opens six read sessions through `_rows`, and a `refresh` two.

**The older sending goes**: `Visibility.prepare`, `Stamping.prepare` and their two calls in `backend.py` (`:1547`, `:2089`). The value does not change: one statement that sets `jit` to `off` and `plan_cache_mode` to `force_custom_plan`, for that transaction. SQLite and the generic floor declare none and send none.

The plan names the read path's `run` as the place. `_rows` is one step further out, and `run` always passes through it. Reason: `find_entries` and the rungs pass through `_rows` and not through `run`. One place cannot be missed, and the lookup of the caller's rights is covered too.

It is sent in each transaction and never set on a connection. Reason: a pooler may hand the connection to another client, which is the rule `range_settings` already states. Writes, index passes and maintenance keep the server's settings. Reason for the passes: they read the whole corpus, where JIT may pay, and no count shows a harm there.

#### 14. A lookup of live rows by path names the live side by the generation

In `rows_by_path` and `classify_misses` (`descent.py`), `tombstone_side(entry, trashed=False)` becomes `live_generation(entry)`. A live row's generation is 0, and a check on the table holds that true. The unique key of `path` and `name_generation` then answers the lookup of one path by itself. Reason: every `tree` looks its folder up before it reads a page, so without this a `tree` of a store with no statistics still reads the whole store. EXECUTED: the `stat` of the lookup probe falls from 5,002 rows visited to 3, and with statistics it stays at 3, or goes from 3 to 6 where 3,000 deleted rows lie at the path. A batch of 1,000 paths with no statistics reads the live rows whole, once, by either spelling (EXECUTED in the review). That grows with the store's rows and never with their square. The precedent is `on_live_row` in `roads.py`. The other statements that name the live side by its deletion time are not changed.

#### 15. vfs sends no `ANALYZE` and adds no planner setting

The unmerged draft would analyze a table after first touch, after a rebuild and after a large batch. That is not taken. Reason: the plan asks for a statement driven by key, and that alone meets the outcome. A statement that needs statistics to be safe is not safe.

### What keeps the older read

#### 16. The trash view and the generic floor keep `narrow`

A listing in the trash view keeps its statement, its order and its road rule. It gains the side `"deleted"`, and its bound becomes `depth <= :deepest_wanted` in place of the count of slashes. The generic floor has no range source. Its live listing keeps one statement for each clause, with the side and the level as terms. Reason: a trash listing is rare, and the floor is fit for tests alone.

## Cost

Multipliers are the reference deployment's.

- **Per verb call, SQLite and Postgres.** A page by a named caller has at most five everyone branches, since a listing needs level 1 and the levels end at 5, and one or two for each other source. Each branch returns at most a page, and by its index it reads no more. EXECUTED, by the index probe: a page of 11 rows visited 45 rows or fewer on Postgres for a caller with one folder or five files granted, and 513 for one with forty folders. At the default page of 32,768 rows over MCP, five everyone branches, one own leg and one range read at most about 230,000 index entries, unless Postgres prefers to read what is left of a small folder whole. More than one range adds up to a page for each range, as the outcome says. Past one page for each branch a page never reads more than the rows the caller may see in the window, but for the rows of a change of posture in flight and a scan of a store that was last analyzed while nearly empty.
- **Per whole call.** The rows beneath the folder that the caller may see, once for each source that reaches them, and never the pages times the ranges.
- **Per verb call, statements.** `tree` with a `limit` sends what it sends today. With `max_depth` it sends one more, and one for each level in place of one, 16 at most. A whole call sends one for each stream, as today.
- **In memory.** On SQLite the ids of one range are one value of at most a page, and a whole call sends no such list. The rows of a whole call are held at once, as today.
- **Per verb call, Postgres.** The settings are one short statement and one round trip. A partial caller pays it today. A caller with whole read rights pays it now. All reads together are 112,000 a day, so that is the ceiling: index passes send none.
- **Per file write.** A new row adds three index entries. SQLite's own statistics list 19 indexes on the table today. On Postgres an edit that changes an indexed column adds an entry to every index, these three included. At 1,050,000 file writes a day that is about 3,000,000 more entries. In a 10,000-file batch it is 30,000, in the same statements.
- **Per index visit.** No statement is added to a pass, and none writes a column of the three keys. But a pass stamps the rows it visits (READ, `indexing.py:717` and `:747`), and `encoded` is an indexed column. On Postgres an update that changes one adds an entry to every index of the row, these three included. At 11,000,000 visits a day that is at most 33,000,000 more entries, beside about 19 indexes that take theirs today. It is fewer where a stamp leaves `encoded` as it was (INFERRED), and the share was not counted.
- **At rest.** Two bytes a row for `depth`, 20 MB. EXECUTED, by the weight probe, at 20,000 files with paths of 71 bytes: 106 bytes an entry for the depth index and 173 for each of the other two, which is what the two older ones on the same columns take. At 10,000,000 files that is about 1.1 GB and 3.5 GB, INFERRED from the same slope. The plan's cost row holds the first alone.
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

**On Postgres each test of a page runs in four states of the statistics**: never analyzed, analyzed when the store held its folders alone, analyzed after the live rows and before the deletes, and analyzed last. The tests of a whole call run in all but the second. Each page asked is of 10 rows, but where a test says another size. Autovacuum is off for the table, by `ALTER TABLE ... SET (autovacuum_enabled = false)`, which the test's own login may send (EXECUTED).

- `test_a_page_of_a_tree_costs_the_same_in_a_large_folder`: 100 and 3,000 files. Cases: the system actor, a caller granted the folder, a caller who sees it through its posture, a caller who owns its rows, and a caller with five single files granted in it who lists the folder above. It asks a page of 1,000 rows too, over 8,000 and 24,000 files, analyzed last.
- `test_a_page_of_a_tree_reads_no_deleted_row`: 0 and 2,000 deletes at one path, in the same cases. Deleted rows are owned by the caller in one case and open to everyone in another, so each new index is needed.
- `test_a_whole_tree_reads_no_deleted_row`: the same with no `limit`, over a folder of 2,000 live files that is a tenth of the store or less, and without the last case, which lists the folder above.
- `test_a_whole_tree_reads_each_row_once`: with `keyset.LISTING_FILL_CEILING` set to 50, a named caller's `tree /` with no `limit`, over forty folders of 30 files granted, an open folder, one of the caller's own and a closed one, of 1,200 files each. No file is reached by two sources. The call is one page statement. On Postgres it visits no more than 1.2 times the rows it returns, never analyzed and analyzed last. On SQLite twice the files cost less than three times the steps.
- `test_a_page_under_max_depth_reads_nothing_below_the_bound`: 100 and 3,000 files three folders down. One case is a caller who owns the deep rows, and one a caller whose own folder sorts last in the store.
- `test_many_grants_cost_a_page_each`: forty folders granted, with 10 and with 200 files each and a page of 5. It runs on SQLite with the statistics a new store starts with and with statistics gathered last.
- `test_a_late_page_costs_what_the_first_did`: the first page of 3,000 files and one past the 2,900th.
- `test_a_tree_of_a_store_with_no_statistics_grows_with_its_rows`: Postgres. 60, 120 and 240 folders, one grant, never analyzed. Each doubling costs less than three times the one before. On `dev` it is four times.
- `test_each_branch_seeks_its_own_index`: SQLite. The plans of a page and of a page under `max_depth` name the three new indexes and `LIVE_PATH_INDEX` between them, no scan of the entries and no `one` read but by row id.

`tests/storage/database/test_ranges.py`, unit:

- `test_every_branch_of_the_visible_set_names_its_side`: over both functions and the three sides, on the rendered text.
- `test_the_visible_set_has_no_default_side`: a call without it is a `TypeError`.
- `test_a_term_that_keeps_branches_apart_stands_outside_the_limit`: over `visible_page`, with grants, an owner and a hole.
- `test_a_level_is_one_branch_with_the_row_filter_inside_its_limit`.
- `test_a_point_on_postgres_names_no_deletion_time`: on the rendered text.
- `test_a_window_inside_one_range_is_one_branch`.
- `test_a_window_with_no_limit_limits_nothing_and_keeps_its_order`: on the rendered text for both engines, with nine ranges. No `LIMIT` stands anywhere, and on Postgres the driven select holds `ORDER BY path` and `OFFSET 0`.
- `test_a_hole_is_outside_the_everyone_leg_and_inside_the_grant_leg`: the pages of a view whose rights hold a hole, against `Rights.admits`.

`tests/storage/database/test_tree_pages.py`, new, the leak test, over both engines:

- `test_every_page_is_the_rows_the_caller_may_list`: the rows probe with fixed seeds, for pieces sent and grants read, with a hole, a sealed region, a folder joined inside it and a widened region, by pages and by whole calls. The expected rows come from `Rights.admits` over all rows. It fails on a row too many and on a row lost.
- `test_no_page_names_a_closed_row_at_the_wanted_level`: a closed folder beside an open one under `max_depth`.
- `test_a_bound_past_sixteen_levels_answers_the_same`: a folder 20 levels deep, with `max_depth` of 16 and 17. The first sends 16 page statements and the second one.
- `test_a_bound_with_nothing_below_it_is_one_stream`: one page statement when no live row lies deeper than the bound.

`tests/storage/database/test_depth.py`, new, over both engines:

- `test_every_row_holds_the_depth_of_its_path`: after first touch, `write` with parents, `mkdir`, `move` of a folder up and down, `copy`, `delete`, `restore` in place, `restore` to another path, and the making of a home. It reads every row, deleted ones too.
- `test_a_row_without_a_depth_is_refused`: a direct insert.

`tests/storage/database/test_caller_rights.py` and `test_dialects.py`:

- `test_the_read_settings_run_once_in_every_read_transaction` replaces `test_the_range_settings_run_for_a_partial_view_only_whether_or_not_the_fields_are_named` (`:319`). It expects 1 for the partial caller, the whole one and the system actor.
- `test_an_index_pass_sends_no_read_settings`: a `rebuild` and a `refresh` with the spelled setting of the test above, which is counted 0 times.
- `test_the_read_settings_hold_in_the_read_and_leave_the_connection_as_found` replaces the test at `:347`, and adds the system actor. `DRIVER_LEGS`.
- `test_no_read_verb_is_served_a_generic_plan`: Postgres. Eight calls each of `tree`, `ls`, `stat`, `read`, `glob`, `grep`, `search` and a graph walk by the system actor on a pool of one. `pg_prepared_statements` holds no statement over the entries with a generic plan. On `dev` it fails for the first six at least.

`tests/storage/database/test_descent.py::test_a_live_lookup_is_one_seek_with_no_statistics`: Postgres, 5,000 files, never analyzed. One path is asked, beside its ancestors. The plan visits as many rows as paths asked.

`tests/storage/database/test_lexical.py::test_a_side_does_not_change_a_word_ranking`: a named caller's scores with and without deleted files, equal to those pinned from `dev`. It passes before the change and guards it.

**Tests that break and are edited.**

- The three literals of the format number (`tests/models/test_rows.py:278`, `tests/support/cursor_contract.py:154`, `tests/storage/database/test_versions.py:303`), or what part 4 leaves of them, and the lists of indexes in `tests/models/test_rows.py`.
- Rows inserted straight into the table with no depth: `tests/support/commit_worlds.py` (`land`), `tests/support/storage_contract.py`, and `test_reads.py`, `test_trash.py`, `test_commits.py`, `test_races.py`, `test_coherence.py`, `test_engine.py`, `test_bulk.py`, `test_descent.py`, `test_edges.py`, `test_modes.py` and `test_writes.py` in `tests/storage/database/`. Each takes `depth=Path(path).depth`.
- Tests that update `path` alone: `test_coherence.py:102` and `:192`, `test_writes.py:2383` and `test_session_folder_index.py:229`. Each sets both.
- `test_dialects.py:203` to `:209` and `test_rights.py:353`, for the new name.
- Callers of `visible_entries`, `entries`, `narrow` and `prepare`: `test_ranges.py`, `test_rights.py:279` and `test_grants_read.py`. Where the last asserts which indexes a `tree` walked, it names the new ones.
- Counts of statements on Postgres go up by one for a read verb by a caller with whole rights. In `EXPECTED_STATEMENTS` of part 9 that is the `postgres` formula of each verb whose read goes through `_rows`, `accept_body` among them. The formula of `tree` moves by that alone. The formulas of `write`, `edit`, `chmod`, `delete`, `restore`, `move` and `copy` do not move.

`TestHiddenRoadCost` in `test_rights.py` stays as it is and must pass.

## Scope

**In.** `src/vfs/models/rows.py`; and in `src/vfs/storage/backends/database/`: `ranges.py`, `rights.py`, `listings.py`, `backend.py` (`_rows`, `_execute_as`, `_maintenance`, `_viewed`, `find_entries`), `caller_rights.py`, `descent.py`, `dialects.py`, `search.py` and `lexical.py` (the side each passes), and the writers `engine.py`, `writes.py`, `topology.py`, `trash.py` and `homes.py`. The tests above, and `tests/lint/allowlist.py`, where `PATH_STATEMENT_SIDES` gains the point branch of `visible_page` as `live`.

**Out.**

- The word ranking's own treatment of deleted files, and `search` with no statistics: [the other half's plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md).
- The statements of `move` and `copy`: part 9.
- A migration of a store that holds files: part 4's registry, after the first release.
- `traverse.py`: it reads no visible set.

One pull request, green when it lands. The build takes the column and its writers first, then the lookups and the settings, then the side, then the page.

## What the docs must say

- The docstring of `dialects.py` for `read_settings`: sent at the head of every read transaction, and why JIT is off for a caller with whole rights too.
- The module docstrings of `ranges.py`, whose examples pass a side, and of `caller_rights.py`, which says that a whole view "issues none of the dialect's range settings".
- The docstrings of `tree_rows` and `rows_by_path`, and of `_rows` and `_execute_as` for `settled`.
- The docstrings of `everyone_key` and `owner_key`: the expression changes no value and is there so that no other index answers.
- No page under `documentation/` changes. READ: none names the settings, and the public docstring of `tree` promises nothing about cost.

## Earlier decisions this reverses

- [A shallow page](../2026-11-21-a-shallow-tree-page-reads-only-its-depth/spec.md) and [the tree by a named caller](../2026-12-04-a-tree-by-a-named-caller-reads-no-deleted-row/spec.md) each keep the visible set as it is and add one term. A page here does not use that set.
- The rule that a caller with whole rights is sent no settings, pinned by the test at `test_caller_rights.py:319`. Its reason was that such a read has no range branch. A generic plan harms it without one.

## Not checked

- Postgres 15, 17, 18 and 19, and psycopg. CI has the legs.
- A real change of posture in flight and a real session's folder. The rows probe set the regions on the caller's rights by hand, as the resolver would state them.
- The index probe is at 2,000 files a folder and about 10,000 to 20,000 rows. That Postgres keeps the same choice at 10,000,000 is INFERRED: a scan or a sort grows with the table, and a limited read of the one index that answers the order does not.
- The sizes at 10,000,000 files. The index weights are from 20,000.
- A page of 32,768 rows, the default over MCP, was not counted at 10,000,000 files. That Postgres stays on the index there is INFERRED from 1,001 rows of 8,000.
- What three more indexes add to a 10,000-file batch, to the nightly million or to a rebuild. The entries were counted by reason and no batch was run.
- `search` and a graph walk were not in the sixth-call probe.
- On SQLite the probes insert rows past the store's own statistics pass, so "no statistics" there means old statistics.
- The one failure of `TestHiddenRoadCost` in CI on 2026-12-09, 765 steps against 88, was not explained or seen again.

## Choices to confirm

- **Two more live indexes, about 3.5 GB at 10,000,000 files.** The side taken: yes, both. Without the everyone index, a deleted row in an open folder is walked by every page. Without the owner index, the same holds for files an agent deletes and makes again itself. An index can be dropped later with no change of an answer. The other side keeps the depth index alone and leaves both costs.
- **The two extra indexes are led by an expression, `0 + everyone_level` and `'' || owner_id`.** The side taken: yes, because no other index can then answer. The other side puts `name_generation` between the plain column and the path. It reads as a plainer table, and reads deleted rows for a whole call after new deletes and for a page of a store that was analyzed while nearly empty. No answer changes with the choice, and until the first release changing it costs one format number.
- **A named caller under `max_depth` passes closed rows at the wanted levels.** The side taken: accept it, bounded by those levels. The other side adds a live index on the everyone level, the depth and the path, about 1.7 GB more, and a level is then a union of the sources again. It can be added later.
- **JIT is off for callers with whole rights too.** The side taken: yes, by sending the same one statement. The other side sends the plan setting alone to them and needs a second field. The source left this open, and what JIT gives a whole caller's large read was not measured.

## One line

Every row stores its depth, live rows have indexes of their own, no other index can answer for those, and a page of `tree` is a few limited seeks merged by path, so it costs the page whatever was deleted, however deep the folder goes and however often it is asked.
