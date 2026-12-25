# Ten thousand moves or copies are bounded statements, and every verb has a pin

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`, reviewed twice on 2026-12-25; every finding of [the review](reviews/part-9-spec-review.md) is answered in the text. Nothing is built. It is part 9 of [the plan](plan.md), which cuts up what is left of spec 9 of [the ten](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves stories D4, D7 (criterion 3) and K7 (criterion 1) of [the roadmap](../../context/standards/roadmap.md). Its sources are [a batch move](../2026-12-13-a-batch-move-sends-a-number-of-statements-that-does-not-grow-with-its-files/spec.md), [one bad row](../2026-11-25-a-batch-with-one-bad-row-writes-nothing-on-any-engine/spec.md) and [the pool](../2026-12-04-postgres-storage-states-its-pool-and-what-a-burst-beyond-it-gets/spec.md). It rests on [part 8](part-8-a-topology-verb-waits-only-for-a-verb-on-the-same-subtree.md), which is written and not built. EXECUTED marks a fact seen by running a named probe, READ a fact read at `0b0dbfda`, and INFERRED a conclusion that nothing ran. Database files are under `src/vfs/storage/backends/database/`.

## The outcome wanted

A pipeline moves 10,000 files into a new layout with one call. Each file comes from a directory of its own.

| | Today, on SQLite | After |
|---|---|---|
| `move` of 10,000 files | about 140,000 statements | a few tens |
| `copy` of 10,000 files | about 150,000 | a few tens, and more only for each 8 MiB of bodies |
| the same with one absent source among them | the same work, then rolled back | a few tens, one error, and no stored value changed |
| `delete` of 10,000 directories by a caller who holds no grant above them | about 20,000 | a few tens |

- **The answer is the one of today.** Every refusal, its order, every version, every id that stays, and every stored row are as they were, but for one thing: counted words. A run that copies more than 100 texts, or more than the other two limits of `words_fit`, or more rows than one slice holds, stores them without their words, as a write of so many files does. Until the next index pass a search reads those bodies, and may rank them otherwise.
- **Every verb has a statement pin.** A test on both engines counts its statements at 10,000 rows and compares the count with a formula that stands in one table.
- **Two pages say how to run vfs on each engine.** The page for Postgres states the pool, and what the call beyond it is answered.

## Builds on

- **Part 8, decision 1**: a claim names the id, the version and the path. **Decision 2**: `bump_parents(session, entry, profile, parameter_budget, membership_budget, bumps, *, stamped=frozenset())` and `ParentBump(entry_id, path, times=1)`. **Decision 3**: a copy proves its source row and every body it asked for. Decision 2 here keeps that proof, for each pair. **Decisions 5 to 7**: `hold_subtrees` is the first statement of the body, and `prove_held` works in memory. **Decision 8**: the bumps of a call are collected, and are sent sooner where a later pair needs them.
- READ: `transfer_rows` (`topology.py:336`), and what it calls for each pair: `_judge_pair` (`:451`), `_apply_move` (`:625`), `_apply_copy` (`:656`), `_execute_replace_copy` (`:1126`).
- READ: `membership_budget` (`dialects.py:701`), `arm_budget` (`:716`), `chunked` (`:737`), `rows_per_statement` (`:744`), `statement_budget` (`:762`) and `supports_values_update` (`:797`).
- READ: three shapes this part repeats. `_values_update` (`writes.py:952`) updates many rows, each to values of its own, behind a guard. `subtree_members_statement` (`trash.py:1399`) reads beneath many directories in one statement. `tombstone_roots` (`trash.py:858`) deletes many rows in one guarded set.
- READ: `METHOD_ATOMICITY` (`src/vfs/storage/protocol.py:161`) says which methods commit once.
- READ: `recorded` (`tests/support/statements.py`), `ENGINE_LEGS` and `server_storage` (`tests/support/server_schemas.py`), `build_once` (`tests/support/shared_builds.py`), `attempts` and `clearing` (`tests/support/commit_worlds.py`).

## Terms

The plan's terms and part 8's terms hold. This part adds these.

- **A pair**: one source and one destination of a `move` or a `copy`.
- **Two paths meet** when they are equal, or when one lies beneath the other. `/a` and `/a/b` meet. `/a/x` and `/a/y` do not.
- **A run**: neighbouring pairs of a batch that can be judged and applied together.
- **A slice**: neighbouring pairs of a run whose rows are read, held in memory and written together.
- **The floor**: an engine with no profile. It has no `range_source`, the table function that unpacks a list of ranges into rows, and each read over many directories asks one directory at a time there, as today.
- **A statement**: one `before_cursor_execute` event of the engine. A statement that the driver runs over a list of rows (`executemany`) is one event. READ: a bulk insert that goes through asyncpg's `COPY` raises none (`bulk.py`).
- **A named caller**: any caller but the system actor. Its rights are judged row by row where no grant covers the whole subtree.
- **A page of bodies**: at most `BLOB_PAGE_BYTES`, 8 MiB, or one larger body.

## What the code does today

**The loop.** READ: `transfer_rows` judges and applies one pair, then the next. A pair sees what the pairs before it did, because it reads the rows they wrote.

**What grows.** EXECUTED: each batch call was sent with 8 rows and with 24, each file in a directory of its own ([which_verbs_grow_with_the_batch](probes/part-9/which_verbs_grow_with_the_batch.py), [output](probes/part-9/which_verbs_grow_with_the_batch_output.md)). Statements for each row more:

| Call | SQLite, system | SQLite, named | Postgres, system | Postgres, named |
|---|---|---|---|---|
| `move`, files | 14 | 14 | 13 | 13 |
| `move`, directories | 15 | 16 | 15 | 16 |
| `move`, files over files | 12 | 12 | 12 | 12 |
| `copy`, files | 15 | 15 | 10 | 9 |
| `copy`, directories | 15 | 16 | 10 | 10 |
| `copy`, files over files | 14 | 14 | 12 | 11 |
| `copy`, one file to many places | 15 | 15 | 10 | 9 |
| `delete`, directories | 0 | 2 | 0 | 2 |
| `restore`, directories | 0 | 1 | 0 | 1 |
| every other batch verb | 0 | 0 | 0 | 0 |

The plan's probe counted 12 and 14 for files that share one directory and one name. The two more here are the word index: `move_postings` (`segments.py:94`) sends a statement for each distinct pair of directory names.

**Why the named caller's deletes grow.** READ: `WriteGate.subtrees` (`rights.py:1382`) reads beneath each directory with a statement of its own, before the verb writes, and `admit_beneath` (`authorized.py:388`) does it again after. `admit_destinations` (`authorized.py:163`) sends two more for each pair.

**One bad row.** EXECUTED: ten batch calls were each sent with 60 good rows and one bad one, on both engines. Each answered one error, for the bad row, committed nothing, and left every column of every table as it was ([what_one_bad_row_and_a_full_pool_answer](probes/part-9/what_one_bad_row_and_a_full_pool_answer.py), [output](probes/part-9/what_one_bad_row_and_a_full_pool_answer_output.md)). So the behaviour stands, and no test holds it at 10,000 rows.

**The pool.** EXECUTED, the same probe: `PostgresStorage` with no engine arguments builds a pool of 5 connections with an overflow of 10 and a wait of 30 seconds. With the pool drained and a wait of 1 second, the next call was answered `vfs.unavailable` with `retryable` true, and succeeded once the connections came back. Neither the class nor a page says so.

## The problem

At the reference scale the nightly batch is 10,000 files, a hundred times. A move that sends 14 statements a file sends 140,000 a batch, each a round trip on Postgres, inside one transaction. Part 8 lets other subtrees go on meanwhile. The directories that the batch works in stay locked for all of it.

The loop cannot be made a set by itself, since a batch may be a chain. `/a` to `/b` and then `/b` to `/c` is lawful, and the second pair must find what the first one left. A set form that forgets this answers wrongly and says nothing.

The counts of the other verbs are flat today, and mostly by care. A statement put inside a loop is found by no test at 10,000 rows, except for a write, an edit and a walk.

## Decisions

Decisions 1 to 8 are the moves and copies. Decision 9 is the rights checks. Decisions 10 to 12 are the pins, and 13 the pages.

### 1. A batch is cut into runs, and a pair starts a new run where it meets an earlier pair's destination, or its destination meets an earlier source

`_runs(operations) -> list[range]` in `topology.py` walks the pairs in request order. A pair starts a new run when, within the current run:

- its **source** meets an earlier **destination**, or
- its **destination** meets an earlier **source** or an earlier **destination**.

| Batch | Runs |
|---|---|
| `/in/1` to `/out/1`, `/in/2` to `/out/2`, and so on to 10,000 | 1 |
| copy `/template` to `/p1`, to `/p2`, and so on to 10,000 | 1 |
| `/a` to `/b`, then `/b` to `/c` | 2 |
| `/d` to `/e`, then `/x` to `/e/x`, then `/y` to `/e/y` | 2 |
| `/2` to `/3`, then `/1` to `/2` | 2 |

- A pair that names `/` never starts a run and is not remembered. It is refused `invalid` and writes nothing.
- A pair whose source is its own destination is remembered like any other. READ: a later pair that lands on that path is refused for it (`_judge_self`, `topology.py:516`).
- A pair that will be refused is remembered too. It is not yet known to be refused, and one cut too many changes no answer.
- The walk keeps four sets for the run: the sources, the destinations, and the directories above each. Two paths meet when one is in the other's set or in the set above it. The work is the pairs times their depth, in memory, with no statement.

**Two sources that meet do not cut.** The plan's sentence would cut there. A copy only reads its source, so one template copied to 10,000 places is one run, and by the plan's sentence it would be 10,000. In a move, equal or nested sources are refused by the shape of the batch, from the snapshot taken before the first pair (`_overlap_error`), so they write nothing.

EXECUTED: if the pairs of a run are independent, today's code must answer them the same in any order. Batches were cut by this rule, the pairs were shuffled within each run, and both orders ran on equal stores: moves and copies, with and without `replace`, with and without conditions on versions, by the system actor and by a named caller ([does_order_matter_inside_a_run](probes/part-9/does_order_matter_inside_a_run.py), [output](probes/part-9/does_order_matter_inside_a_run_output.md)). Of 240 batches none differed, in the answers as a multiset or in the stored rows; 80 of them landed whole and 160 were refused. Two looser rules were run as controls, 120 batches each. One that does not compare the source differed in 25, and one that compares equal paths only differed in 32. This ran on SQLite.

Decided 2026-12-25: neighbouring pairs only, and no regrouping of pairs that are far apart, because a run then needs no proof about the pairs between. A batch that is one long chain stays one pair a run.

### 2. A run is judged from set reads, and its refusals keep the order of the request

`_judge_run(call, ledger, pairs)` replaces `_judge_pair`. It takes the pairs down today's ladder, in memory, with four reads between the rungs. Each read is chunked by `membership_budget`, and asks only about the pairs that no rung before it has settled:

1. the live rows at the sources that the shape of the batch does not refuse, with the columns `_SOURCE_COLUMNS` for a move, and for a copy `_SUBTREE_COLUMNS`, `owner_id` and `everyone_level`,
2. the live rows at the directories above the sources that were not found, which word those misses,
3. the live rows at the destinations and at every directory above them, which give the parents, the occupants and the misses,
4. **the sizes**: for each directory source that may still move or copy, how many live rows lie beneath it and the greatest byte length of a path there. It answers one row a directory, and never the rows themselves.

The order of the rungs is today's. The overlap comes before read 1. After it come the missing source, with read 2, then `/`, the source's rights, its condition, the self transfer, and the length of the destination. After read 3 come the parent, the occupant, the destination's condition and the directory into itself. After read 4 come the lengths beneath. A length beneath is arithmetic on the size: the greatest length beneath, less the source's, plus the destination's.

- `dest_parent_id` (`serialized.py:280`) keeps its name and arguments for `restore`'s callers. Its body moves to `parent_of(live, dest)`, which judges from rows already read, and both use it.
- `prove_held` of part 8 is asked for every pair that passed, with the destinations of the earlier runs as its `landed`.
- The hints that `hinted` adds to misses are asked once for all the misses of a run.
- **The outcome of each pair is kept at its place in the batch.** The errors are put together at the end, in request order, and a stale source is reported once, as `_Ledger.refuse` does today.
- **The notes of a pair and its warnings are kept with its outcome.** They are appended in request order after the last run: a move's `deleted` before its `moved`, a copy's by path. `notes_of` stores them in the order they were appended.
- **A run that holds a refusal is applied all the same**, without the refused pairs, so that a later run answers as it does today. The call then answers its errors and rolls back.
- `transfer:post-snapshot` still fires once a call. A new seam, `transfer:post-judge`, fires once a run, after the judgement and before the first slice. `transfer:post-collect` and `transfer:after-postures` fire once a slice, where decision 5 puts them.

**The sizes are one statement for each chunk of directories.** `beneath_each(entry, opens, profile, terms, *columns, total=False)` in `ranges.py` builds it, and the reads of decision 4 and the groups of decision 9 too. The ranges come from `open_rows`, one bound list on SQLite and two on Postgres, and drive the join. On Postgres the joined select is `LATERAL`, and is fenced by `OFFSET 0` or by being an aggregate. A range names its directory by its lower bound, so no path is matched again in Python. The term on the live side is always given. A range is given once, however many pairs name its directory. The length is `octet_length` on Postgres and the length of the path as a blob on SQLite, since `length` counts characters there.

EXECUTED ([what_the_grouped_reads_visit](probes/part-9/what_the_grouped_reads_visit.py), [output](probes/part-9/what_the_grouped_reads_visit_output.md)), over 200 directories with deleted rows, look-alike names and a name outside ASCII: the sizes are right on both engines. On Postgres they visited 4,000 rows, the live rows beneath, from an index alone. The same read as a plain join with a `GROUP BY` visited every live row of the store, 8,404. So `range_counts` is not used: it has that shape, and it counts deleted rows too (READ, `ranges.py:370`).

**A copied directory's own row and the rows beneath it come from one statement.** The source of a copy is not locked, so two statements are two moments, and a rival that moves the directory away between them would leave a copy with no file. Read 1 therefore only judges a directory. The rows that are written come from the read of decision 4 with `roots=True`. Two proofs follow it, for each pair:

- Its rows hold its root with the id that read 1 judged, and, where `if_vids` names the source, with that version. If not, the call raises `StaleSnapshot`.
- No mapped path is longer than the budget. A longer one arrived after the sizes, and raises `StaleSnapshot`, as the rewrite of a move does today.

A copied file has nothing beneath it, so its row from read 1 is of one moment by itself and is the row written. Its body is read behind the version and the hash of that row, as today, so a rival's edit, move or delete of it redrives.

Decided 2026-12-25: every refusal of a batch is still reported, because a caller mends a whole batch from one answer, and today it can.

### 3. One guarded statement moves the roots of a run

`claim_values` in `serialized.py` is the form of `claim_rows` in which each row takes values of its own:

```python
class RowClaim(NamedTuple):
    entry_id: str
    version: int
    path: str
    assign: tuple[object, ...]

async def claim_values(session, entry, profile, parameter_budget, membership_budget, claims, *, names, assign, miss) -> ResultError | None: ...
```

- `names` are the columns that `RowClaim.assign` fills, in order. `assign` holds what is the same for every row. The guard is the id, the version, the path and the live side, as part 8's decision 1 has it.
- Its ladder is that of `claim_rows`: a `VALUES` join with `RETURNING` where `supports_values_update` holds, the driver's list with the total row count on SQLite, one row at a time where only single counts are sane, and else `unsupported`. A shortfall raises `StaleSnapshot`.
- Each chunk runs in one savepoint. A unique violation there is a rival that took the address, and raises `StaleSnapshot`, as `_execute_move` does today.

No statement can collide with itself. The destinations of a run do not meet each other or a source, and each occupant was deleted by `tombstone_roots` just before.

Decided 2026-12-25: a new function beside `claim_rows` and not an argument of it, because the callers of `claim_rows` set the same values on every row and need no typed `VALUES` columns.

An engine that can prove no count is refused `unsupported` once for the call, where today each pair repeats it. Neither supported engine is one.

### 4. What lies beneath the moved roots is read and rewritten by sets

- **The read.** `live_beneath_each(session, entry, profile, membership_budget, directories, columns, *, roots=False)` in `topology.py` sends `beneath_each` for each `membership_budget` distinct directories. With `roots=True` the statement is a `UNION ALL` of two arms, the rows at the directories and the rows beneath them. Two arms and not an `OR`, because each is then one seek of the live path index. EXECUTED, the same probe: 200 directories of 20 files visited 4,200 rows on Postgres, and both engines seek that index in both arms.
- **When.** After the roots are claimed, as today, so that a child that lands in the window is carried. `left_nothing_live` runs once after the rewrite, over the directories of the slice whose rows were rewritten. It takes a list already and cuts it by `arm_budget`.
- **The rewrite** is the statement of `_apply_rewrites`, a driver's list, sent for each `membership_budget` rows. Its rows now come from many directories. Part 10 adds the depth to it.
- **A late refusal.** A row that an earlier run put beneath a source may map to a path the caller may not create. That pair is refused in place, as `admit_created` does today, and its descendants are left out of the rewrite. It is left out of `left_nothing_live` too: its rows are still at their old path, and the call rolls back. Asked about it, the proof would find them and redrive the call until it answered `vfs.conflict`.
- **The mirror rows.** `repoint_fs_rows` in `edges.py` takes `(entry_id, parent_id)` pairs and replaces `repoint_fs_row`, as one driver's list for each `membership_budget` rows.
- **The word index.** `move_postings` keeps its name and arguments. Where a call has at most `POSTING_GROUPS = 16` distinct changes of name, it sends what it sends today, one statement a change. Above that, the updates go as one driver's list, and so do the deletes, each cut by `membership_budget`. A directory of 10,000 files moved whole has one change, and one statement stays the cheapest way to say it.
- **The folder stamps.** `stamp_crossed` takes a list of ids, and is called at most twice a slice, once for each side of `/tmp`.

EXECUTED: a prototype of decisions 3 and 4 moved files from directories and to names of their own ([a_set_of_moves_and_todays_moves](probes/part-9/a_set_of_moves_and_todays_moves.py), [output](probes/part-9/a_set_of_moves_and_todays_moves_output.md)). With 200 files, the entries, the word index and the edges were equal to those of today's move, times and ids left out. The prototype has no locks, no rights and no fence.

| Engine | 200 files, today | 200 | 2,000 | 10,000 | 10,000, with 1,000 keys a chunk |
|---|---|---|---|---|---|
| SQLite | 2,805 | 10 | 10 | 11 | 85 |
| Postgres | 2,605 | 9 | 9 | 11 | 83 |

### 5. A run is applied in slices, so that memory does not follow the batch

- A pair weighs one row, and a directory pair weighs the count of its size more. Pairs are taken in order into a slice while they weigh at most `membership_budget` together. A pair that weighs more is a slice alone, and holds what it holds today.
- **The weight is of pairs and not of sources.** One directory of 1,000 files copied to 10,000 places weighs 10,010,000, and is cut into some 310 slices. The source is read once a slice.
- The rows beneath a directory are read by its slice, and let go when the slice is written. No row beneath a source is held for the run.
- Each slice does this, in this order: for a copy, its read of the rows beneath, the rights and the two proofs over them; the seam `transfer:post-collect`; the postures of its destinations, and the seam `transfer:after-postures`; for a copy, the rights on each path it creates; the writes, which for a move are the stamps on the files it replaces and then the claims; for a move, the read of decision 4, its rights, its rewrite and its proof. This is the order of one pair today.
- A pair refused inside a slice is refused at its place, as any other, and the rest of the slice goes on.
- The bumps of all slices are added up by parent, and `bump_parents` is sent once, after the last slice. Each pair still counts one for the old parent and one for the new, so a directory that received 7 files has a version 7 higher, as today.

Decided 2026-12-25: a slice by rows and not by pairs, because 10,000 pairs may each be a directory of 10,000 files. A row that a rival adds between the size and the read makes a slice that much larger, and no more. This is a bound on what is held at once and no limit on a call.

### 6. A copy is a list of source rows with new ids, so one source may be copied many times

Today `id_map` gives one new id for each source id, which allows one copy of a source at a time. A slice carries `_Copied(row, entry_id, parent_id, path)` items instead.

- The entries go in by `bulk_insert`, each statement in a savepoint as today. The postings, the mirror rows, the versions and their subjects follow, each by `bulk_insert`.
- `mint_copied_versions` takes `copies: Sequence[tuple[RowMapping, str]]` in place of `subtree` and `id_map`. READ: `topology.py` is its only caller.
- Bodies are read and written in pages. A page counts a body once for each place it goes to, since that is what the insert carries. Within a page each source is read once.
- The rule for the words of a text (`derive`, `fresh.py:97`) is that all the texts of a call decide together whether any is counted. Today each pair decides alone. After, the texts of a run decide, those of its free and its replacing copies together. Where the run is one slice, and its source texts are within the three limits of `words_fit` by their recorded sizes, so at most 100 texts and 1 MiB, they are held to the last page and go to one `store_fresh` with `words=True`. A text counts once for each place it goes to. The lengths of the texts as they are read are added up too. Once those pass a limit, as a rendering longer than its file can, the texts held go to a `store_fresh` with `words=False` and are let go, and so do those of each later page. Any other run gives each page a `store_fresh` of its own with `words=False`. A text without them is still found: a search reads its body, and may rank it otherwise until the next index pass.
- **What is a text**, where only the row is read: one whose `source` is `text`, or whose `render_status` is one of `RENDERED_STATUSES` (`src/vfs/models/media.py:50`). A replacing pair's text counts even where the pair then lands `unchanged`, since that is not known yet.
- READ: these are the numbers `words_fit` itself uses (`src/vfs/models/fresh.py:138`). It takes the texts with their repeats, so one file for 101 places is refused its words there, and holding its text for them would gain nothing. The recorded size of a file of bytes is that of the bytes and not of the rendering (`src/vfs/models/entry.py:317`), so the size alone does not bound what is held.

### 7. Files copied over files are replaced a page at a time

`_replace_page` takes the replacing pairs of a slice, cut so that the source and occupant bodies together make one page of bodies. For each page:

1. the source bodies, and the occupant bodies where the recorded hashes and kinds are equal, in one guarded read,
2. the pairs whose bodies are the same bytes, which land `unchanged` and write nothing,
3. `claim_values` over the rest,
4. `mint_replaced_copy_versions`, the set form of `mint_replaced_copy_version` (`versions.py:325`), which takes a list and answers the ids it minted a version for,
5. for those of them whose claim kept `body_version`, because the recorded hashes are equal, one update for each `membership_budget` ids that sets `body_version = version`,
6. the delete of the old bodies by membership, the insert of the new, and the fresh rows, as decision 6 has them.

READ (`topology.py:1195`, `:1217`): step 5 is today's second update. It is met where the stored body of an occupant was damaged: its hash says that the body is the same, and the mint writes a version row all the same. Without it the live row would name the archived version as its body's.

READ: the helpers of step 4 already take lists: `_read_pre_images`, `_damaged_live_versions`, `offloaded_per_call`, `_compute_diff_stats` and `_ArchiveQueue`. The archived payload stays a whole snapshot, and the warnings of a damaged occupant stay in the order of the pairs.

Decided 2026-12-25: this case is in the part although it is the hardest of the four, because 14 statements a file over 10,000 files is the same fault, and the pipeline that refreshes a tree in place is the caller that meets it.

### 8. A chain costs no more than it does today

A run of one pair sends no more statements than that pair sends today, on either engine, whether it lands, is refused or is a self transfer. The reads of decision 2 ask only about pairs still unsettled for this reason, and decision 9 sends no count for one directory. Tests hold a chain of 40 to it, and each of the other cases. So a batch that cannot be a set loses nothing, and its count is not bounded: it is a number of statements for each run.

### 9. The rights of a named caller are read by sets

- **`WriteGate.subtrees`** keeps its name and arguments. The directories that the caller's own spans do not cover, files left out as today, are judged together, for each of the terms it asks about today (the rows the label does not pass, and the rows inside a hole). It works in rounds, over the outermost of the asked directories:
  1. **A count, where the round asks about more than one outermost directory.** One statement for each `membership_budget` directories counts, for each, the live rows beneath it that the term finds, and stops at `_SUBTREE_PAGE + 1`. The count stands over a select with that limit, inside the lateral select on Postgres and in a correlated scalar subquery on SQLite. A directory with none is done. One that reaches the limit is a large one. A round with one outermost directory sends no count and is walked as step 3 says, so a call on one directory sends and visits what it does today.
  2. **The groups.** The directories are taken in path order into groups that hold at most `_SUBTREE_PAGE` rows together. For these the count is exact, since it did not reach the limit. Each group is one read, with no order and no limit. A row that fails refuses every asked directory above it.
  3. **The large ones.** A directory that reached the limit is walked alone by today's `_refused_beneath`, which stops at the first refusal. If it passes, every asked directory beneath it passes. If it is refused, the asked directories beneath it are the next round.
- A directory refused under one term is not asked about under the next. The errors are put together at the end, in the order of `roots`.
- `counted_beneath(entry, opens, profile, terms, stop)` in `ranges.py` builds the count, and `beneath_each` the groups. The ranks the label does not pass are given as a list, `everyone_level IN (...)`, as `_open_beneath` does (`rights.py:2402`), so that SQLite seeks each rank with the path range. The walk of step 3 keeps the term it has today.
- Nothing is ordered across directories, because no index can serve one order over many ranges. EXECUTED, the probe of decision 2: with 2,001 failing rows beneath 100 of 200 directories, ordered pages over all the ranges visited 8,406 rows on Postgres, and the groups together 2,000. The count before them visited the 4,000 live rows beneath. The steps on SQLite were 94,800 for the pages, and 54,710 and 30,350 for the count and the groups. That count had no limit.
- EXECUTED ([where_the_gates_count_may_stop](probes/part-9/where_the_gates_count_may_stop.py), [output](probes/part-9/where_the_gates_count_may_stop_output.md)), on both engines: the count that stops gives, for each directory, the lesser of the full count and the limit. With a limit of 6 over 200 directories it visited 2,600 rows on Postgres where the full count visited 4,000. With 1,001 over one directory of 3,000 failing rows it visited 1,001. The same probe shows what one directory sends today: one statement for a move, and one before and one after a delete. Where the first of 3,000 rows is another caller's, both are refused after one page of 1,000. A count sent first would double those statements, and a count with no limit would visit all 3,000.
- With `trash_root_id` it stays as it is, for `restore`.
- **`admit_beneath`** (`authorized.py:388`) keeps its arguments. The roots that the caller's spans do not cover are counted by `trash_root_id`, one statement for each `membership_budget` of them, over the rows of each set but its root. The deleted roots drive it, read by membership of their ids, because an id is a `uuid` on Postgres and the list of `point_rows` is of text. The count stops at the same limit. Sets that did not reach it are read in the same groups, by membership of `trash_root_id`, and one that did is walked by today's call. A call with one such root sends no count, and is walked by today's call. A row that fails redrives. EXECUTED, the same probe: over 100 deleted sets of 20 rows this count, with a limit of 6, was right on both engines and sought `ix_vfs_entries_trash_root_path`.
- **`admit_destinations`** reads the postures of all its pairs together. `postures_beneath_each(session, tables, profile, membership_budget, roots)` in `labels.py` watches the stamp once, reads the rows above every root by membership, and reads the rows beneath by ranges. `posture_beneath` becomes that call with one root. `destination_postures` takes a list too, so the system actor pays once a slice.
- The probe for a closed region runs only for a directory source, since a file has nothing beneath it. The arms of all the pairs go in one `UNION ALL` for each `arm_budget`, each with the ordinal of its pair.
- On the floor each reads one directory at a time, as today.

Decided 2026-12-25: the gate is in this part, because a bound that holds for the system actor alone does not hold for the callers of the reference deployment, all of whom are named.

**`restore` of many directories by a named caller keeps one statement a directory.** Its check runs inside the ladder of a restore and depends on the verdict on each target. It is pinned at what it is. See "Choices to confirm".

### 10. One table holds the expected count of every verb

`tests/support/statement_budgets.py`:

```python
class Shape(NamedTuple):
    engine: Literal["sqlite", "postgres"]
    rows: int
    keys: int         # host.membership_budget
    parameters: int   # host.parameter_budget

    def chunks(self, count: int) -> int: ...
    def inserts(self, count: int, width: int) -> int: ...

EXPECTED_STATEMENTS: Final[dict[str, Callable[[Shape], int]]] = {...}
```

- `chunks` is the number of statements that `count` keys take. `inserts` is the number of a multi-row insert, and 0 on Postgres, where `COPY` raises no event.
- `postgres` in `Shape` is Postgres through asyncpg, which is what `ENGINE_LEGS` runs. No formula is held on psycopg, where an insert is an event.
- A key is a verb, or a verb with what makes its count differ: `"move"`, `"move, replace"`, `"move, directories"`, `"move, named"`. The first word is always the method's name.
- A formula is an exact number and never a bound. The number is written from the run of the finished code and then explained: a comment names what each term is. A term that nobody can name is a statement to remove.
- The verbs counted at 10,000 rows of input are `read`, `stat`, `versions`, `ls`, `traverse`, `write`, `edit`, `chmod`, `delete`, `restore`, `move`, `copy`, `mkedge` and `rmedge`.
- The verbs that take one path are counted over a store of 10,000 files: `tree`, `glob`, `grep` with a scope, `search` with a scope, `grants`, `holds`, `mkdir`, `destroy`, `accept_body`, `grant`, `revoke`, `set_posture`, `add_member` and `remove_member`.
- Each batch verb has a second formula for a named caller with the open posture and no grant.
- `rebuild` and `refresh` are not in the table. They are index passes, run in slices whose number is their size, and part 5 rewrites the slice. `NOT_PINNED` names them with that reason. It also names the methods that are not verbs, such as `close`.
- **A test fails for a public method of `DatabaseStorage` that is in neither.** So a new verb cannot arrive without a pin.

The counts of `grep`, `glob` and `search` are those of the tree on the day this part lands. [The search plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md) changes them in the pull request that changes the statements. If [part 6 of that plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-6-a-folder-is-read-by-its-path-range-and-a-listed-file-by-its-path.md) lands first, the pins of `grep` and `search` over listed files, and of a `glob` past one statement, take the formulas of its Cost section. A call of `grep` with neither `after` nor `limit` keeps the pinned count; a paged call has its own formula, given by [part 10 of that plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-10-grep-answers-a-page-at-a-time-and-a-shell-line-stops-when-its-reader-does.md).

[Part 10](part-10-a-tree-costs-what-it-returns-whatever-was-deleted-and-however-deep.md) changes some of these formulas in its own pull request: on Postgres, one more statement for a read verb by a caller with whole rights, `accept_body` among them.

Decided 2026-12-25: a formula beside a name, and not a number in each test, because the same count is asserted at three sizes and on two engines, and one change must be one line.

### 11. Each formula is held at 10,000 rows, and at a small chunk

- **At 40 rows, in the default suite**, on SQLite, with `membership_budget` as it is and then patched to 16. The second makes every chunk term count, for little.
- **At 10,000 rows, marked `slow`**, on SQLite and on the engine legs. All the cases of one engine run in one worker, one after another, over one store. They run inside the function given to `build_once` (`tests/support/shared_builds.py`), which publishes the count of each case with its `keys` and `parameters`. A test node for each case compares the published count with the formula. A case that is refused publishes its errors, and its own node fails with them.
- The cases that only read share one directory of 10,000 files. A case that writes works on the files that a case before it made, where it can: the files a `write` made are edited, moved, deleted and restored.
- **At a `parameter_budget` of 48**, 40 rows, both engines: the answer and the stored rows equal those of the same call with the engine's own budget. This checks that every verb is correct when each of its lists is cut. Its count is not compared. For a `copy` the counted words are left out of the comparison, since a run of several slices counts none.

Decided 2026-12-25: one worker for each engine, because nothing deselects `slow` by default, and pytest-xdist spreads the nodes of one test over many workers. Over one SQLite file those are writers that queue for one lock. With a store for each node, 10,000 files are written dozens of times.

READ: tests patch both properties on `EngineHost` already (`test_reads.py:471`, `test_search.py:2061`).

### 12. One bad row among 10,000 changes nothing, on every leg

`AtomicityRows` in `tests/support/atomicity_contract.py` joins the conformance contracts, so it runs on memory, on a SQLite file and on Postgres with each driver. `full_image(storage)` in `tests/support/images.py` selects every column of every table of the mount, ordered by primary key, on a connection of its own.

A case sends good rows and one bad one. It requires `success` false, no row in the answer, exactly one error with the kind and path below, no commit, and an equal image. Commits are counted by the engine's `commit` event, without those of the statistics pass, as `test_atomicity.py` does.

| Call | The bad row | The error |
|---|---|---|
| `write(parents=True)` | a file beneath a file | `vfs.wrong_kind` at the file above, the child in `vfs.target` |
| `write(if_absent=True)` | a path that exists | `vfs.exists` |
| `write` | a file where a directory stands | `vfs.wrong_kind` |
| `write` by a named caller | a file beneath a file | as for the system actor |
| `edit` | a file without the text | `vfs.invalid` |
| `chmod`, `delete` | an absent path | `vfs.not_found` |
| `restore` | a live file | `vfs.exists` |
| `move` | an absent source | `vfs.not_found` |
| `copy` | an occupied destination | `vfs.exists` |
| `mkedge` | an absent target | `vfs.not_found` |
| `rmedge` by a named caller | a source it may only read | `vfs.permission_denied` |

- Each case runs with 40 good rows, as a node of its own, on every leg.
- **With `BATCH_ROWS = 10_000` good rows, all the cases of a leg are one node, marked `slow`, over one store.** The store holds 10,000 live files, 10,000 deleted ones and 10,000 edges. The cases run one after another. A refused call leaves the store as it was, so the image after one case is the image before the next, and one image is taken for each case. The node collects the cases that fail and names them all. Last, 10,000 good creates commit once.
- That node runs on the SQLite file and on Postgres through asyncpg. The memory leg and the psycopg leg run the 40-row cases alone. Each names another leg in `engine_proven_by`, and `_skip_a_proven_engine` (`tests/support/storage_contract.py:404`) is the skip that stands for that.
- The 10,000-row cases of `move` and `copy` go in with the second commit, since before it each sends about 140,000 statements.

These run with 40 good rows alone:

- **A refusal after rows were written.** At the seam `write:before-apply` the bad row's version is moved, through `clearing`. The creates go in first, and the guard on the bad row then fails. The answer is one `vfs.conflict`, and the image is equal.
- **A chained move.** Good pairs, a pair that chains on one of them, and an absent source: the first run has been written when the refusal is reported.
- **An `rmedge` with one absent triple** is no refusal. It warns, removes the others and commits once.
- **Two mounts.** A write over two mounts, with the bad row in the second, leaves the second as it was, and the first keeps its rows and says so.

A crash at every mutating statement is out, as the plan rules.

### 13. Two pages, and the docstring, state how each engine is run

`documentation/how-to/run-vfs-on-sqlite.md` and `documentation/how-to/run-vfs-on-postgres.md`. Each says in this order: when to choose the engine, the package and the URL, what the database role needs, what the first call makes, what it is answered when the vector function is absent, how many callers can work at once, and what waits for what.

The page for Postgres says:

- the extra is `vfs-py[postgres]`, and the URL begins `postgresql+asyncpg://`. psycopg 3 is served with `postgresql+psycopg://`, and is installed beside the extra.
- `CREATE EXTENSION vector` is run once by a role that may, or `install_extensions()` under one. Without it the first call is refused, and the message names that statement.
- **"A storage holds a pool of 5 connections and opens up to 10 more. A 16th call at the same moment waits up to 30 seconds for one, and is then answered `vfs.unavailable`, which a retry can clear. For more calls at once, pass `engine_arguments={"pool_size": 20}`."** The file system's own records use a second pool of the same size, so a process may open twice that. The page says to keep the sum over all processes below the server's `max_connections`.
- "A delete, move, copy, restore or destroy waits only for another one on the same files or on a directory above them, and a read never waits." This is the sentence of part 8.
- "VFS 0.1.0 does not work behind a transaction pooler, which lends one server connection for one transaction at a time. Connect to the server itself, or to a pooler in session mode."

The page for SQLite says that one file has one writer, that every writer waits for every other, that a reader never waits, and that the vector extension is installed with the package. It says what a call is answered when the Python in use cannot load extensions. It says that a write waits about twenty seconds for the file's one writer and is then answered `vfs.unavailable.busy`, or `vfs.conflict` where [part 3](part-3-every-failure-to-reach-a-database-is-a-classified-answer-on-both-drivers.md) has not landed yet, and that a deployment whose writers meet often belongs on Postgres.

`PostgresStorage`'s docstring gains a paragraph with the pool sentence, before the one on the kernel's records. The sizes do not change: how many calls run at once is the host's to know.

A test compares the numbers of that sentence with the pool that is built, so that a change of SQLAlchemy's defaults is seen.

## Cost

- **Per batch.** 10,000 independent moves fall from about 140,000 statements to a few tens. The rows written are the same. INFERRED: on Postgres that is the difference between a round trip for each statement and one for each list. asyncpg pipelines a list (READ: the comment at `dialects.py:556`).
- **Per lock.** The anchors and roots of part 8 are held for the length of the batch's body. This part makes that body short, and adds no lock.
- **Per verb call.** A move or a copy of one pair sends no more than today, by a named caller too, since one directory is walked with no count before it. So does a delete of one directory. A read is not changed.
- **Memory.** A slice holds at most `membership_budget` rows, 32,668 on both engines, or one larger pair as today, and no other row beneath a source is held. One size a directory is held for the run. The ids of the rows a call made or moved, and a session's notes, are held for the call, as today. A page of bodies holds 8 MiB. The texts held for their words are at most 1 MiB and the one that passed it. The pairs, their paths and the sets of decision 1 are held for the call.
- **The sizes.** One statement for each 32,668 directories, over the live rows beneath them, which the read that judged lengths visited today. A move or a copy of files sends none.
- **The rights of a named caller.** For 10,000 directories of 100 rows that the label does not pass, 1,000,000 rows: one count and 1,000 group reads, where today sends 10,000. The count takes at most 1,001 rows of a directory that the label does not pass, and a group or a walk reads each such row once. An asked directory beneath a large one that is refused is counted and read again in the next round. Under an open posture the groups are none. On Postgres the planner may still pass over rows that everyone holds: the count of an open directory of 3,000 visited all 3,000, and so did today's page (EXECUTED, the second probe of decision 9). SQLite's count took 70 steps there, and today's page 21,170.
- **On the event loop.** Judging 10,000 pairs is work in Python that was cut by 14 awaits a pair, and now is not. `_judge_run` and the building of values yield to the loop after each 1,000 pairs, by `asyncio.sleep(0)`, so that a call beside it is not held up.
- **The suite.** The 40-row pins are part of the inner loop. The 10,000-row pins share one store for each engine, built and used by one worker, and so do the 10,000-row refusals.

## Left as it is

- **The answer to a batch that is one chain**: a number of statements for each pair.
- **`restore` of directories by a named caller**: one statement a directory.
- **`left_nothing_live`** and the probe of a closed region grow by one statement for each 200 directories, the ceiling of `arm_budget`. For 10,000 directories that is 50. The formulas name it.
- **`_execute_copy`'s merge** with a child that a rival put under the destination, and every other race that part 8 settles.
- **The pool's sizes**, and the kernel store's second pool.

## Tests

Counted, never timed. "Postgres" marks a node on the engine legs. Each new test is seen failing first, except where the text says that it pins what stands.

**The pins and the oracle, first commit. They hold today's behaviour.**

1. `tests/support/images.py`, with `tests/storage/database/test_images.py::test_an_image_names_every_table_and_sees_one_changed_value`.
2. `AtomicityRows` with the cases of decision 12, on every conformance leg, and `tests/base/test_dispatch.py::test_a_write_over_two_mounts_is_whole_on_each`. These pin what stands. Two mutants prove them, and go to `context/standards/mutant-ledger.md`: a runner that commits a refused answer, and a commit after each page of an insert.
3. `tests/storage/database/test_statement_budgets.py::test_a_verb_sends_what_its_formula_says[<case>-<chunk>]`, at 40 rows. The cases of `move`, `copy` and the named `delete` of directories fail until their commit, and are added with it, at every size.
4. `::test_ten_thousand_rows_send_what_the_formula_says[<engine>-<case>]`, `slow`, with the Postgres legs.
5. `::test_every_public_method_has_a_formula_or_a_reason`.
6. `::test_a_small_parameter_budget_changes_no_answer[<case>]`.

**The runs, second commit.**

7. `tests/storage/database/test_transfer_runs.py::test_a_batch_is_cut_where_two_pairs_meet[<case>]`: the table of decision 1, `/`, a self transfer, and a path that only shares the beginning of a name (`/a` and `/ab`).
8. `::test_a_batch_answers_as_its_pairs_one_run_each`: 200 batches from a fixed seed, by the generator of the probe. Each is run by the code as it is, and again with `_runs` patched to one pair a run. The answers, in order, their warnings and the images by path are equal. A third of the batches run in a session, and the image holds the table of session changes in its order. The tests that stand today hold what one pair answers, so the two together hold the set form to today's answers, with no copy of the old code. The probe's comparison with today's code is run once more by hand before the review.
9. `::test_a_chain_sends_no_more_than_it_did`: 40 chained moves and 40 chained copies, against the counts for each pair in "What grows". Then one pair alone, for a move and for a copy: an absent source, a stale condition, a source onto itself, an absent parent, and a directory moved by a named caller. The numbers are written from the code before the second commit.
10. `::test_every_refusal_of_a_batch_comes_back_in_request_order`: refusals from the first run, from the last, one stale source named by three pairs, and one refused after its root was claimed. The last is answered in one attempt, for a grown pair alone in its run and for one beside a directory that lands.
11. `::test_one_file_copied_to_many_places`: distinct ids, one version row each, bodies equal, across two pages.
12. `::test_files_copied_over_files_in_one_page_match_one_at_a_time`: text over text, bytes over text, the same bytes, an occupant with no body, one with no hash, one with no version row, one whose recorded hash equals the source's and whose stored body is damaged, and one with the same bytes and another media type. The first of the last two names its new version in `body_version`, and the second gains no version row.
13. `::test_a_run_of_directories_is_applied_in_slices`: `membership_budget` at 16, directories of 1, 10 and 40 rows, moved and copied. No read of rows returns more than its slice. Then one directory of 10 rows is copied to 40 places: each slice inserts at most 16 rows, and the source is read once a slice.
14. `::test_a_rival_inside_the_window_redrives_a_run[<verb>]`, Postgres: a rival edits one source of 40, takes one destination, or adds a child beneath one directory. Each ends with every row in place. Two cases are of a copy of 40 directories, with the rival at `transfer:post-judge`. It moves one of them away: one redrive, one `not_found`, and nothing landed. Or it adds a child to one that `if_vids` names: one redrive, one `conflict`, and nothing landed.
15. `test_trash.py::TestClaimRows` gains the cases of `claim_values`, on each rung of the ladder: a stale version, a path that moved, a taken address, and an engine that proves nothing.
16. `test_segments.py::test_many_changes_of_name_are_one_list`: 16 changes and 17, with equal rows after both.
21. `test_ranges.py::test_the_sizes_beneath_many_directories[<engine>]`, on SQLite and Postgres: deleted rows are left out, a file whose name begins with the directory's is left out, a name outside ASCII is measured in bytes, and an empty directory has none. The compiled statement holds `LATERAL` on Postgres.
22. `test_transfer_runs.py::test_a_run_of_copies_counts_words_as_one_call`: 100 texts have their words and 101 have none, in one run, some copied over files and the rest to free paths. One file copied to 101 places has no words, and no more than one page of texts is held. A file of bytes whose rendering passes 256 KiB, though its recorded size does not, leaves the whole run without words.

**The rights, third commit.**

17. `test_rights.py::test_the_rows_beneath_many_directories_are_judged_together`: one refused, all refused, nested, two pages of refused rows, a hole in the caller's spans, and a directory of more than a page that holds asked directories, one refused and one not. The errors equal those of one call for each directory. The rows that the group reads return together are no more than the rows beneath that the label does not pass. One directory of more than a page, asked alone, sends the statements it sends today, and is refused after one page where its first row is another caller's. Beside a second directory, the count of it answers a page and one. A delete of one such directory sends no count after it either.
18. `test_authorized.py::test_the_postures_of_many_destinations_are_read_together`, with closed regions beneath two of three destinations.

**The pages, fourth commit.**

19. `test_page_fences.py` gains `how-to/run-vfs-on-sqlite.md`, whose fences run. The Python of the page for Postgres is run on the engine leg, with its URL replaced.
20. `test_engine.py::test_the_pool_is_the_one_the_docstring_states`, and `::test_a_call_beyond_the_pool_is_unavailable_and_may_be_retried`, Postgres, with a pool of 1, no overflow and a wait of 0.1 seconds. No time is asserted.

### Existing tests that change

- `test_authorized.py::test_a_transfer_reads_each_destinations_posture_once` asserts two more reads of `vfs_grants` for each pair. It becomes: the same number for 1 pair and for 10. `::test_the_destination_judgment_reads_rules_never_rows` counts one pair and keeps its numbers.
- `repoint_fs_row` has one caller, in `topology.py`, and no test. `tests/lint/allowlist.py` names the statements that say their side.
- `test_trash.py::test_the_trash_cycle_issues_a_pinned_statement_count`: the count of its one move changes. The number is written from the run.
- `test_writes.py`, `test_traverse.py:319` and `test_reads.py` hold pins of their own. They stay, since they pin more than a count.
- `test_topology.py`, the class `TestCollectedRowsAreJudged` and those that wait at `transfer:post-collect`: INFERRED, they pass as they are, because each sends one pair or a chain, and each pair of a chain is a run of one slice, which fires the seam as the pair does today.

## Scope

In, by path:

- `topology.py`: `_runs`, `_judge_run`, the slices, and the set form of each way to apply. `transfer_rows` keeps its name and arguments.
- `serialized.py`: `RowClaim`, `claim_values`, `parent_of`. `edges.py`: `repoint_fs_rows`. `segments.py`: the body of `move_postings`. `versions.py`: `mint_copied_versions` and `mint_replaced_copy_versions`.
- `ranges.py`: `beneath_each` and `counted_beneath`. `range_counts` stays as it is, for the relabel.
- `rights.py`: the body of `WriteGate.subtrees`. `authorized.py`: `admit_beneath`, `admit_destinations`, `destination_postures`. `labels.py`: `postures_beneath_each`.
- `src/vfs/storage/backends/postgres.py`: the docstring. The two pages, `documentation/navigation.json`, and one link to each from `take-vfs-to-production.md`.
- `tests/support/`: `statement_budgets.py`, `atomicity_contract.py`, `images.py`. The tests named above, and `context/standards/mutant-ledger.md`.

The four commits are one pull request, and the tree is green after each.

Out:

- The locks and the guards of a topology verb: part 8. The depth of a moved row: part 10.
- What `grep`, `glob` and `search` send: the search plan.
- A crash at each statement, a transaction pooler, and a change of the pool's sizes: after 0.1.0.
- A `restore` by sets for a named caller.

## What the docs must say

- The two pages of decision 13. Each goes into the "How-to Guides" group after `take-vfs-to-production`. Each is prose, links the first use of a glossary term, and has no term that the glossary lacks.
- The docstring of `transfer_rows` says "pair by pair" today. It says instead that a batch is cut into runs, what cuts one, and that the answer is the one of the pairs taken in order.
- The docstrings of `subtrees`, `admit_destinations`, `move_postings` and `mint_copied_versions` say what they now read or take. That of `subtrees` says that one directory is walked and stops at the first refusal, and that many are counted first, each no further than a page and one row.
- `move` and `copy` on both faces say nothing about statements today, and stay so.

## Earlier decisions this reverses

- The source for the batch move left `copy` out. The plan puts it in, and this part follows.
- The plan's rule for a run cuts where two sources meet. Decision 1 does not.
- Roadmap D4 names four engines and the verb `sweep`. There are two, and the verb is `destroy`.

## Not checked

- The set form of a copy, of a replacing copy and of a move of directories was not run whole. The move of files was, and so were the statements that size and read the rows beneath. Test 8 compares every form with one pair a run.
- Of decision 9, the count and the groups over live rows were run, and the count over `trash_root_id`. The groups over `trash_root_id`, the terms of a hole and the postures of many destinations were not.
- The plans of thousands of ranges against ten million rows. They were read for at most 200 ranges in stores of some ten thousand live entries, with statistics gathered.
- psycopg, and every Postgres but 16.16. CI runs 15 to 19.
- The counts after part 8. It adds its locking reads and changes the bumps, so no formula is written here as a number.
- Whether every fence of the page for Postgres can run on the engine leg as written.
- `measure_calls.py`, which the source for the pool asks to be run again after the build.

## Choices to confirm

- **Two sources that meet do not start a run**, which departs from the plan's sentence. The other side cuts there too, and one template copied to 10,000 places then costs what it costs today.
- **The rights checks of a named caller are read by sets in this part**, in three more files. The other side bounds the system actor alone.
- **`restore` of many directories by a named caller keeps one statement a directory**, and is pinned at that. The other side rewrites its ladder now.
- **The copies of one run decide together whether their words are counted**, where each pair decided alone. A batch of more than 100 texts then waits for the index pass to be ranked by its words, as a write of so many does. The other side keeps the rule for each pair, and holds each text's size until the run ends.
- **`rebuild` and `refresh` have no formula in the table.** The other side pins them for each slice, after part 5.
- **The 10,000-row refusals run on the SQLite file and on Postgres through asyncpg**, and on the memory and psycopg legs with 40 rows. The other side runs them on every leg, twice over each engine.
- **A batch that is one long chain is not bounded.** The other side regroups pairs that do not meet across the batch.

## One line

A batch of moves or copies is cut only where one pair needs what another left, each piece is one set of statements, and a table of formulas holds every verb to its count.
