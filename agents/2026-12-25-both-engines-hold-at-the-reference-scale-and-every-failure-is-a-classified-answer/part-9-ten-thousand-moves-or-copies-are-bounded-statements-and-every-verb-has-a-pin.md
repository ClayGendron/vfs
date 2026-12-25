# Ten thousand moves or copies are bounded statements, and every verb has a pin

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It is not reviewed, and nothing is built. It is part 9 of [the plan](plan.md), which cuts up what is left of spec 9 of [the ten](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). It serves stories D4, D7 (criterion 3) and K7 (criterion 1) of [the roadmap](../../context/standards/roadmap.md). Its sources are [a batch move](../2026-12-13-a-batch-move-sends-a-number-of-statements-that-does-not-grow-with-its-files/spec.md), [one bad row](../2026-11-25-a-batch-with-one-bad-row-writes-nothing-on-any-engine/spec.md) and [the pool](../2026-12-04-postgres-storage-states-its-pool-and-what-a-burst-beyond-it-gets/spec.md). It rests on [part 8](part-8-a-topology-verb-waits-only-for-a-verb-on-the-same-subtree.md), which is written and not built. EXECUTED marks a fact seen by running a named probe, READ a fact read at `0b0dbfda`, and INFERRED a conclusion that nothing ran. Database files are under `src/vfs/storage/backends/database/`.

## The outcome wanted

A pipeline moves 10,000 files into a new layout with one call. Each file comes from a directory of its own.

| | Today, on SQLite | After |
|---|---|---|
| `move` of 10,000 files | about 140,000 statements | a few tens |
| `copy` of 10,000 files | about 150,000 | a few tens, and more only for each 8 MiB of bodies |
| the same with one absent source among them | the same work, then rolled back | a few tens, one error, and no stored value changed |
| `delete` of 10,000 directories by a caller who holds no grant above them | about 20,000 | a few tens |

- **The answer is the one of today.** Every refusal, its order, every version, every id that stays, and every stored row are as they were.
- **Every verb has a statement pin.** A test on both engines counts its statements at 10,000 rows and compares the count with a formula that stands in one table.
- **Two pages say how to run vfs on each engine.** The page for Postgres states the pool, and what the call beyond it is answered.

## Builds on

- **Part 8, decision 1**: a claim names the id, the version and the path. **Decision 2**: `bump_parents(session, entry, profile, parameter_budget, membership_budget, bumps, *, stamped=frozenset())` and `ParentBump(entry_id, path, times=1)`. **Decision 3**: a copy proves its source row and every body it asked for. **Decisions 5 to 7**: `hold_subtrees` is the first statement of the body, and `prove_held` works in memory. **Decision 8**: the bumps of a call are collected, and are sent sooner where a later pair needs them.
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
- **A slice**: a part of a run whose rows are held in memory at once.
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

`_judge_run(call, ledger, pairs)` replaces `_judge_pair`. It reads first, each read chunked by `membership_budget`:

1. the live rows at the sources, with the columns `_SOURCE_COLUMNS`,
2. the live rows at the destinations and at every directory above them, which give the parents, the occupants and the misses,
3. the live rows at the directories above the sources that were not found, which word those misses,
4. the live rows beneath each directory source, by the statement of decision 4, where the pair needs them for its judgement: a copy, and the path length of a move.

Then each pair goes down today's ladder, in memory, in today's order: the overlap, the missing source, `/`, the source's rights, its condition, the self transfer, the length of the destination, the parent, the occupant, the destination's condition, the directory into itself, and the lengths beneath.

- `dest_parent_id` (`serialized.py:280`) keeps its name and arguments for `restore`'s callers. Its body moves to `parent_of(live, dest)`, which judges from rows already read, and both use it.
- `prove_held` of part 8 is asked for every pair that passed, with the destinations of the earlier runs as its `landed`.
- The hints that `hinted` adds to misses are asked once for all the misses of a run.
- **The outcome of each pair is kept at its place in the batch.** The errors are put together at the end, in request order, and a stale source is reported once, as `_Ledger.refuse` does today.
- **A run that holds a refusal is applied all the same**, without the refused pairs, so that a later run answers as it does today. The call then answers its errors and rolls back.
- The seam `transfer:post-collect` fires once a run, between judging and writing, and `transfer:after-postures` once a run. `transfer:post-snapshot` still fires once a call.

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

- **The read.** `live_beneath_each(session, entry, profile, parameter_budget, directories, columns)` in `topology.py` has the shape of `subtree_members_statement`: the ranges as `VALUES`, joined to the table, `LATERAL` with `OFFSET 0` where the profile says so. It is cut by `statement_budget`. Each row carries the ordinal of its directory, so no path is matched again in Python.
- **When.** After the roots are claimed, as today, so that a child that lands in the window is carried. `left_nothing_live` then runs once over all the directories of the slice. It takes a list already and cuts it by `arm_budget`.
- **The rewrite** is the statement of `_apply_rewrites`, a driver's list, sent for each `membership_budget` rows. Its rows now come from many directories. Part 10 adds the depth to it.
- **A late refusal.** A row that an earlier run put beneath a source may map to a path the caller may not create. That pair is refused in place, as `admit_created` does today, and its descendants are left out of the rewrite.
- **The mirror rows.** `repoint_fs_rows` in `edges.py` takes `(entry_id, parent_id)` pairs and replaces `repoint_fs_row`, as one driver's list for each `membership_budget` rows.
- **The word index.** `move_postings` keeps its name and arguments. Where a call has at most `POSTING_GROUPS = 16` distinct changes of name, it sends what it sends today, one statement a change. Above that, the updates go as one driver's list, and so do the deletes, each cut by `membership_budget`. A directory of 10,000 files moved whole has one change, and one statement stays the cheapest way to say it.
- **The folder stamps.** `stamp_crossed` takes a list of ids, and is called at most twice a slice, once for each side of `/tmp`.

EXECUTED: a prototype of decisions 3 and 4 moved files from directories and to names of their own ([a_set_of_moves_and_todays_moves](probes/part-9/a_set_of_moves_and_todays_moves.py), [output](probes/part-9/a_set_of_moves_and_todays_moves_output.md)). With 200 files, the entries, the word index and the edges were equal to those of today's move, times and ids left out. The prototype has no locks, no rights and no fence.

| Engine | 200 files, today | 200 | 2,000 | 10,000 | 10,000, with 1,000 keys a chunk |
|---|---|---|---|---|---|
| SQLite | 2,805 | 10 | 10 | 11 | 85 |
| Postgres | 2,605 | 9 | 9 | 11 | 83 |

### 5. A run is applied in slices, so that memory does not follow the batch

- Files are applied `membership_budget` pairs at a time.
- Where a run has more than one directory source, one statement for each chunk of them counts the live rows beneath each, by `range_counts` (`ranges.py:370`). Pairs are then taken in order into a slice while their rows together stay within `membership_budget`. A pair with more rows is a slice alone.
- A run with one directory source is one slice and counts nothing. It holds what it holds today.
- The bumps of all slices are added up by parent, and `bump_parents` is sent once, after the last slice. Each pair still counts one for the old parent and one for the new, so a directory that received 7 files has a version 7 higher, as today.

Decided 2026-12-25: a slice by rows and not by pairs, because 10,000 pairs may each be a directory of 10,000 files. This is a bound on what is held at once and no limit on a call.

On the generic floor `range_counts` has no ranges to drive, so there each directory pair is a slice of its own.

### 6. A copy is a list of source rows with new ids, so one source may be copied many times

Today `id_map` gives one new id for each source id, which allows one copy of a source at a time. A slice carries `_Copied(row, entry_id, parent_id, path)` items instead.

- The entries go in by `bulk_insert`, each statement in a savepoint as today. The postings, the mirror rows, the versions and their subjects follow, each by `bulk_insert`.
- `mint_copied_versions` takes `copies: Sequence[tuple[RowMapping, str]]` in place of `subtree` and `id_map`. READ: `topology.py` is its only caller.
- Bodies are read and written in pages. A page counts a body once for each place it goes to, since that is what the insert carries. Within a page each source is read once.
- The rule for the words of a text (`derive`, `fresh.py:97`) is that all the texts of a call decide together whether any is counted. Today each pair decides alone. After, the texts of a run decide: words are counted only where all its bodies fit one page, and `words_fit` judges that page. A text without them is still found, because a search counts them itself.

### 7. Files copied over files are replaced a page at a time

`_replace_page` takes the replacing pairs of a slice, cut so that the source and occupant bodies together make one page of bodies. For each page:

1. the source bodies, and the occupant bodies where the recorded hashes and kinds are equal, in one guarded read,
2. the pairs whose bodies are the same bytes, which land `unchanged` and write nothing,
3. `claim_values` over the rest,
4. `mint_replaced_copy_versions`, the set form of `mint_replaced_copy_version` (`versions.py:325`), which takes a list,
5. the delete of the old bodies by membership, the insert of the new, and one `store_fresh`.

READ: the helpers of step 4 already take lists: `_read_pre_images`, `_damaged_live_versions`, `offloaded_per_call`, `_compute_diff_stats` and `_ArchiveQueue`. The archived payload stays a whole snapshot, and the warnings of a damaged occupant stay in the order of the pairs.

Decided 2026-12-25: this case is in the part although it is the hardest of the four, because 14 statements a file over 10,000 files is the same fault, and the pipeline that refreshes a tree in place is the caller that meets it.

### 8. A chain costs no more than it does today

A run of one pair sends no more statements than that pair sends today, on either engine. A test holds a chain of 40 to that. So a batch that cannot be a set loses nothing, and its count is not bounded: it is a number of statements for each run.

### 9. The rights of a named caller are read by sets

- **`WriteGate.subtrees`** keeps its name and arguments. The directories that the caller's own spans do not cover are read together: the rows beneath them that the label does not pass, in pages of `_SUBTREE_PAGE` ordered by path and id, over the ranges of decision 4. Nested directories are merged for the read. A row that fails refuses every asked directory above it. After each page those directories leave the ranges, so one refusal does not page the rest of its tree. The errors keep the order of `roots`.
- With `trash_root_id` it stays as it is, for `restore`.
- **`admit_beneath`** (`authorized.py:388`) keeps its arguments. It reads the deleted rows whose `trash_root_id` is one of the roots the call has just stamped, by membership, in the same pages.
- **`admit_destinations`** reads the postures of all its pairs together. `postures_beneath_each(session, tables, profile, membership_budget, roots)` in `labels.py` watches the stamp once, reads the rows above every root by membership, and reads the rows beneath by ranges. `posture_beneath` becomes that call with one root. `destination_postures` takes a list too, so the system actor pays once a run.
- The probe for a closed region runs only for a directory source, since a file has nothing beneath it. The arms of all the pairs go in one `UNION ALL` for each `arm_budget`, each with the ordinal of its pair.
- On the generic floor, which has no `range_source`, each reads one directory at a time, as today.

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
- A key is a verb, or a verb with what makes its count differ: `"move"`, `"move, replace"`, `"move, directories"`, `"move, named"`. The first word is always the method's name.
- A formula is an exact number and never a bound. The number is written from the run of the finished code and then explained: a comment names what each term is. A term that nobody can name is a statement to remove.
- The verbs counted at 10,000 rows of input are `read`, `stat`, `versions`, `ls`, `traverse`, `write`, `edit`, `chmod`, `delete`, `restore`, `move`, `copy`, `mkedge` and `rmedge`.
- The verbs that take one path are counted over a store of 10,000 files: `tree`, `glob`, `grep` with a scope, `search` with a scope, `grants`, `holds`, `mkdir`, `destroy`, `accept_body`, `grant`, `revoke`, `set_posture`, `add_member` and `remove_member`.
- Each batch verb has a second formula for a named caller with the open posture and no grant.
- `rebuild` and `refresh` are not in the table. They are index passes, run in slices whose number is their size, and part 5 rewrites the slice. `NOT_PINNED` names them with that reason. It also names the methods that are not verbs, such as `close`.
- **A test fails for a public method of `DatabaseStorage` that is in neither.** So a new verb cannot arrive without a pin.

The counts of `grep`, `glob` and `search` are those of the tree on the day this part lands. [The search plan](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md) changes them in the pull request that changes the statements.

Decided 2026-12-25: a formula beside a name, and not a number in each test, because the same count is asserted at three sizes and on two engines, and one change must be one line.

### 11. Each formula is held at 10,000 rows, and at a small chunk

- **At 40 rows, in the default suite**, on SQLite, with `membership_budget` as it is and then patched to 16. The second makes every chunk term count, for little.
- **At 10,000 rows, marked `slow`**, on SQLite and on the engine legs. The store is built once for all the cases through `build_once`, and each case works in a directory of its own.
- **At a `parameter_budget` of 48**, 40 rows, both engines: the answer and the stored rows equal those of the same call with the engine's own budget. This checks that every verb is correct when each of its lists is cut. Its count is not compared.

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

- Each case runs with 40 good rows. With `BATCH_ROWS = 10_000` good rows it is marked `slow`. 10,000 good creates alone commit once.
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

The page for SQLite says that one file has one writer, that every writer waits for every other, that a reader never waits, and that the vector extension is installed with the package. It says what a call is answered when the Python in use cannot load extensions.

`PostgresStorage`'s docstring gains a paragraph with the pool sentence, before the one on the kernel's records. The sizes do not change: how many calls run at once is the host's to know.

A test compares the numbers of that sentence with the pool that is built, so that a change of SQLAlchemy's defaults is seen.

## Cost

- **Per batch.** 10,000 independent moves fall from about 140,000 statements to a few tens. The rows written are the same. INFERRED: on Postgres that is the difference between a round trip for each statement and one for each list. asyncpg pipelines a list (READ: the comment at `dialects.py:556`).
- **Per lock.** The anchors and roots of part 8 are held for the length of the batch's body. This part makes that body short, and adds no lock.
- **Per verb call.** A move or a copy of one pair sends no more than today. A read is not changed.
- **Memory.** A slice holds at most `membership_budget` rows, 32,668 on both engines, or one larger pair as today. A page of bodies holds 8 MiB. The pairs, their paths and the sets of decision 1 are held for the call.
- **On the event loop.** Judging 10,000 pairs is work in Python that was cut by 14 awaits a pair, and now is not. `_judge_run` and the building of values yield to the loop after each 1,000 pairs, by `asyncio.sleep(0)`, so that a call beside it is not held up.
- **The suite.** The 40-row pins are part of the inner loop. The 10,000-row pins share one built store for each engine.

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
3. `tests/storage/database/test_statement_budgets.py::test_a_verb_sends_what_its_formula_says[<case>-<chunk>]`, at 40 rows. The cases of `move`, `copy` and the named `delete` of directories fail until their commit, and are added with it.
4. `::test_ten_thousand_rows_send_what_the_formula_says[<engine>-<case>]`, `slow`, with the Postgres legs.
5. `::test_every_public_method_has_a_formula_or_a_reason`.
6. `::test_a_small_parameter_budget_changes_no_answer[<case>]`.

**The runs, second commit.**

7. `tests/storage/database/test_transfer_runs.py::test_a_batch_is_cut_where_two_pairs_meet[<case>]`: the table of decision 1, `/`, a self transfer, and a path that only shares the beginning of a name (`/a` and `/ab`).
8. `::test_a_batch_answers_as_its_pairs_one_run_each`: 200 batches from a fixed seed, by the generator of the probe. Each is run by the code as it is, and again with `_runs` patched to one pair a run. The answers, in order, and the images by path are equal. The tests that stand today hold what one pair answers, so the two together hold the set form to today's answers, with no copy of the old code. The probe's comparison with today's code is run once more by hand before the review.
9. `::test_a_chain_sends_no_more_than_it_did`: 40 chained moves and 40 chained copies, against the counts for each pair in "What grows".
10. `::test_every_refusal_of_a_batch_comes_back_in_request_order`: refusals from the first run, from the last, one stale source named by three pairs, and one refused after its root was claimed.
11. `::test_one_file_copied_to_many_places`: distinct ids, one version row each, bodies equal, across two pages.
12. `::test_files_copied_over_files_in_one_page_match_one_at_a_time`: text over text, bytes over text, the same bytes, an occupant with no body, one with no hash, and one with no version row.
13. `::test_a_run_of_directories_is_applied_in_slices`: `membership_budget` at 16, directories of 1, 10 and 40 rows. No read returns more than its slice.
14. `::test_a_rival_inside_the_window_redrives_a_run[<verb>]`, Postgres: a rival edits one source of 40, takes one destination, or adds a child beneath one directory. Each ends with every row in place.
15. `test_trash.py::TestClaimRows` gains the cases of `claim_values`, on each rung of the ladder: a stale version, a path that moved, a taken address, and an engine that proves nothing.
16. `test_segments.py::test_many_changes_of_name_are_one_list`: 16 changes and 17, with equal rows after both.

**The rights, third commit.**

17. `test_rights.py::test_the_rows_beneath_many_directories_are_judged_together`: one refused, all refused, nested, two pages of refused rows, a hole in the caller's spans. The errors equal those of one call for each directory.
18. `test_authorized.py::test_the_postures_of_many_destinations_are_read_together`, with closed regions beneath two of three destinations.

**The pages, fourth commit.**

19. `test_page_fences.py` gains `how-to/run-vfs-on-sqlite.md`, whose fences run. The Python of the page for Postgres is run on the engine leg, with its URL replaced.
20. `test_engine.py::test_the_pool_is_the_one_the_docstring_states`, and `::test_a_call_beyond_the_pool_is_unavailable_and_may_be_retried`, Postgres, with a pool of 1, no overflow and a wait of 0.1 seconds. No time is asserted.

### Existing tests that change

- `test_authorized.py::test_a_transfer_reads_each_destinations_posture_once` asserts two more reads of `vfs_grants` for each pair. It becomes: the same number for 1 pair and for 10. `::test_the_destination_judgment_reads_rules_never_rows` counts one pair and keeps its numbers.
- `test_segments.py` and the callers of `repoint_fs_row` take the new name. `tests/lint/allowlist.py` names the statements that say their side.
- `test_trash.py::test_the_trash_cycle_issues_a_pinned_statement_count`: the count of its one move changes. The number is written from the run.
- `test_writes.py`, `test_traverse.py:319` and `test_reads.py` hold pins of their own. They stay, since they pin more than a count.
- `test_topology.py`, the class `TestCollectedRowsAreJudged` and those that wait at `transfer:post-collect`: INFERRED, they pass as they are, because each sends one pair or a chain, and a chain still fires the seam for each run.

## Scope

In, by path:

- `topology.py`: `_runs`, `_judge_run`, the slices, and the set form of each way to apply. `transfer_rows` keeps its name and arguments.
- `serialized.py`: `RowClaim`, `claim_values`, `parent_of`. `edges.py`: `repoint_fs_rows`. `segments.py`: the body of `move_postings`. `versions.py`: `mint_copied_versions` and `mint_replaced_copy_versions`.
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
- The docstrings of `subtrees`, `admit_destinations`, `move_postings` and `mint_copied_versions` say what they now read or take.
- `move` and `copy` on both faces say nothing about statements today, and stay so.

## Earlier decisions this reverses

- The source for the batch move left `copy` out. The plan puts it in, and this part follows.
- The plan's rule for a run cuts where two sources meet. Decision 1 does not.
- Roadmap D4 names four engines and the verb `sweep`. There are two, and the verb is `destroy`.

## Not checked

- The set form of a copy, of a replacing copy and of a move of directories was not run. Only the move of files was.
- The statements of decision 9 were not run. Their shape is that of `subtree_members_statement`, which is built and tested.
- The plan Postgres chooses for `VALUES` of thousands of ranges against ten million rows. The precedent was measured on smaller trees.
- psycopg, and every Postgres but 16.16. CI runs 15 to 19.
- The counts after part 8. It adds its locking reads and changes the bumps, so no formula is written here as a number.
- Whether every fence of the page for Postgres can run on the engine leg as written.
- `measure_calls.py`, which the source for the pool asks to be run again after the build.

## Choices to confirm

- **Two sources that meet do not start a run**, which departs from the plan's sentence. The other side cuts there too, and one template copied to 10,000 places then costs what it costs today.
- **The rights checks of a named caller are read by sets in this part**, in three more files. The other side bounds the system actor alone.
- **`restore` of many directories by a named caller keeps one statement a directory**, and is pinned at that. The other side rewrites its ladder now.
- **The copies of one run decide together whether their words are counted**, where each pair decided alone. The other side keeps the rule for each pair, and holds each text's size until the run ends.
- **`rebuild` and `refresh` have no formula in the table.** The other side pins them for each slice, after part 5.
- **A batch that is one long chain is not bounded.** The other side regroups pairs that do not meet across the batch.

## One line

A batch of moves or copies is cut only where one pair needs what another left, each piece is one set of statements, and a table of formulas holds every verb to its count.
