# On Postgres, 32 concurrent file writes that share a parent directory are all served with no retry, because a file write runs at READ COMMITTED, where the parent's version bump waits for its rival's commit instead of failing serialization.

A draft, first written on 2026-11-21 from the study `agents/2026-11-21-what-a-log-row-per-call-costs/` and rewritten on 2026-12-04 from measurements on `dev` at `bd9bc4d1`. It is not reviewed, and nothing is built. The probes and their printed results are under `probes/`.

## The outcome wanted

On the Postgres leg, 32 calls started together that each create one new file in one directory, or under one parent none of them has made, are all served, the retry loop makes zero retries, and the directory's version rises by exactly 32; SQLite gives the same verb results, as it does today.

## Builds on

- The study `agents/2026-11-21-what-a-log-row-per-call-costs/`, whose `results/calls-postgres.json` first saw 13 of 960 sequential one-file writes refused `vfs.conflict` with 32 concurrent writers on PostgreSQL 19.
- AGENTS.md, "The reference deployment": about 1,050,000 file writes a day, a hot row taking about 30 updates a second at the daytime peak and about 50 through the nightly batch, a read that never waits on a writer, and a lock others need held for the length of a commit.
- The write path as built: plan-then-execute in `src/vfs/storage/backends/database/writes.py`, the shared mutation runner `_mutate` in `src/vfs/storage/backends/database/backend.py:1521-1565`, and the retry loop `EngineCore.with_retry` in `src/vfs/storage/backends/database/core.py:154-189`.
- No directory-aggregate work exists on `dev` or on any open branch (EXECUTED, grep over `agents/`, `src/` and `git branch -r`). The hot row below is not an aggregate; an aggregate spec, when written, inherits decision 1's isolation.

## Terms

- **Parent bump.** The guarded `UPDATE ... SET version = version + 1 WHERE entry_id AND path AND deleted_at IS NULL` that every create, and every revive, issues against its committed parent directory (`writes.py:1222-1321`). It makes a directory's vid change when its listing changes, as `documentation/reference/python-api/entry.md:19` promises, and proves the parent still lives at its address.
- **Op isolation.** The isolation level `op_execution_options` stamps on a verb's connection (`dialects.py:480-493`): `REPEATABLE READ` on Postgres (`dialects.py:424`), read and write verbs alike.
- **Topology isolation.** The level the topology verbs (move, copy, append) run at: `READ COMMITTED` on Postgres (`dialects.py:425`), beside an advisory serialization point.
- **File-write verbs.** `write` without `append`, `edit`, `mkdir`, `mkedge` and `rmedge`: the verbs whose runner is `_execute_write` and whose body is a builder in `writes.py` or `edges.py` (`backend.py:785`, `:819`, `:988`, `:1035`, `:1064`).
- **Burst.** N calls started together with `asyncio.gather` on one storage whose pool holds N connections, so no call waits for a checkout.

## What the code does today

Every fact is marked EXECUTED (run by a probe on `dev` at `bd9bc4d1`, PostgreSQL 19.0 with pgvector, 4 shared cores) or READ.

- Probe 01 (`probes/01_concurrent_writes.py`, printed in `probes/01_results.txt`) ran eight cases in bursts of 1, 8 and 32, five rounds each, and wrapped `with_retry` to count every attempt and record what each lost attempt raised. EXECUTED. Postgres, at the default budget of 4 attempts:

| Case | N=1 refused | N=8 refused (retries) | N=32 refused (retries) | What every lost attempt raised |
|---|---|---|---|---|
| new file, one existing directory | 0/5 | 8/40 (86) | 129/160 (447) | 40001 on the parent bump `UPDATE vfs_entries SET version=` |
| new file, own existing directory each | 0/5 | 0/40 (0) | 0/160 (0) | nothing |
| new file under one new parent, `parents=True` | 0/5 | 12/40 (89) | 136/160 (450) | 40001 on the parent bump (431), 40001 on the entries `INSERT ... ON CONFLICT` (155) |
| new file in a new directory each, one existing parent | 0/5 | 9/40 (87) | 134/160 (450) | 40001 on the parent bump |
| overwrite, a different existing file each | 0/5 | 0/40 (0) | 0/160 (0) | nothing |
| overwrite, the same file | 0/5 | 11/40 (88) | 139/160 (450) | 40001 on the guarded material `UPDATE ... SET kind=incoming.v_kind` |
| edit, a different file each | 0/5 | 0/40 (0) | 0/160 (0) | nothing |
| edit, its own line of the same file | 0/5 | 8/40 (88) | 138/160 (450) | 40001 on the guarded material update |

- Every refusal is `vfs.conflict`, `retryable=True`, "kept losing to concurrent changes: a retryable engine conflict outlived 4 attempts", raised by `_mutate` (`backend.py:1557-1560`). No refusal came from a deadlock (40P01), a unique violation (23505), a lock timeout or a `StaleSnapshot` guard. EXECUTED.
- SQLite refuses none of the 1,640 calls of the same 24 rows and retries none: its writer `BEGIN IMMEDIATE` serializes them. EXECUTED (`probes/01_results.txt`).
- The hot row is the parent directory's entry row. Every create bumps it (`WritePlan.derive_bumps`, `staging.py:509-532`; `_bump_by_values`, `writes.py:1286-1306`), and every file-write verb runs at `REPEATABLE READ` (`backend.py:1439`, `dialects.py:424`, `:491-492`). At that level an update of a row a rival changed and committed after the transaction's snapshot fails 40001 whenever the two overlap. READ.
- No lock taken inside a `REPEATABLE READ` transaction can order the bump. Probe 02 (`probes/02_hot_row_under_repeatable_read.py`, `probes/02_results.txt`) on a throwaway table: the guarded bump after a rival's committed bump fails 40001 (F1), and so does it when the transaction's first statement waited on the rival's row lock (F2, `SELECT ... FOR UPDATE`) or advisory lock (F3), because Postgres takes the snapshot when that first statement starts, before the wait. At `READ COMMITTED` the same bump waits, re-checks its guard on the rival's row and succeeds (F4). `FOR KEY SHARE` survives a rival's version bump (F5) and fails on a rival's path change (F6) but not on its tombstone (F7). EXECUTED.
- The shared new parent loses a second way. A losing `ON CONFLICT DO NOTHING` of a directory whose winner is not in the snapshot fails 40001 (`writes.py:660-663`), or its occupant probe raises `StaleSnapshot` (`writes.py:704-706`, whose docstring names the snapshot blindness). READ, and 155 such losses EXECUTED.
- The retry budget is 4 attempts with jittered waits of at most 50, 100 and 200 ms (`core.py:110-111`, `:176-188`): at most 350 ms of spreading. A burst of 32 rivals on one row commits about one winner per attempt round, so about 28 of 32 exhaust 4 attempts, as measured. READ, then EXECUTED.
- Rows a call writes that no rival writes conflict nowhere: different files and different directories are served at N=32 with zero retries. EXECUTED. The `hold_postures` share lock every minting attempt takes (`labels.py:243-257`) is shared among writers and caused no loss. EXECUTED (no loss names it).
- Probe 03 (`probes/03_candidate_designs.py`, `probes/03_results.txt`) patches candidate designs in at run time and checks invariants per burst. EXECUTED:
  - `rc`, the write runner pinned to `READ COMMITTED` with nothing else changed: the three create cases serve 360 of 360 calls at N=8 and 32 with zero retries, and in every one-directory burst the directory's version rose by exactly the number of creates. The two same-row cases are refused at once instead: 155 of 160 at N=32, `vfs.conflict` "concurrent modification", from the `reprobe` classifier (`writes.py:1088-1123`, `_conflict` at `:1152-1165`).
  - `rc-redrive`, as `rc` with the profile's `guard_miss` set to `redrive`: creates still serve with zero retries; same-row writes and edits are refused 84 and 83 of 96 at budget 4, and all 96 of each are served at budget 40, using at most 8 and 9 attempts and about 5 retries a call. Every served edit's line is in the final body.
  - `nobump`, `REPEATABLE READ` kept and the parent bump removed: creates serve, and the shared new parent takes one retry for each of 31 losers of 32.
- The study's 13 of 960 were sequential writes into a directory each, after a warm-up that created those directories under one shared parent. Probe 01's "own existing directory" case does not reproduce a residue (0 of 160), so the study's count is read as the shared parent at the writers' staggered first writes, plus warm-ups that did not cover every writer's first write. NOT CHECKED beyond that reading.

## The problem

A file write on Postgres runs every statement in one `REPEATABLE READ` snapshot, and every create ends by bumping its parent's version. Two creates in one directory that overlap in time therefore cannot both commit: the later bump fails serialization, and the attempt restarts from scratch. The retry loop spreads restarts over at most 350 ms, which does not drain a queue. At 8 concurrent writers into one directory one call in five is refused; at 32 four in five are.

At the reference deployment this is the daytime path, not an edge. A directory that takes 30 creates a second at peak, or 50 through the nightly batch, is updated by every one of them. With transactions of tens of milliseconds, overlaps are the rule, and every overlap is a full restart: the write, its body, its postings, its edges, re-sent. The same rows on SQLite are served by one writer in turn, so the engines give different verb results for the same calls, which AGENTS.md, "Design for both engines", does not allow.

## Decisions

1. **The file-write verbs run at `READ COMMITTED` on Postgres; every other runner keeps its isolation.** `DialectProfile` gains `write_isolation: str | None = None`, documented beside `op_isolation`; `POSTGRESQL` declares `write_isolation="READ COMMITTED"`; a new `write_execution_options(profile)` in `dialects.py`, under the same banner as `op_execution_options`, returns the writer marker and `write_isolation` when declared, else `op_isolation`. `_execute_write` takes those options. Reason: probe 02 shows no in-transaction lock can order the bump under `REPEATABLE READ` (F1 to F3), and at `READ COMMITTED` the bump waits for its rival's commit and re-checks its guard on the newest row (F4); probe 03 `rc` served 360 of 360 creates with zero retries and the directory versions exact. The guard already proves address and liveness against the newest row, so the bump keeps both its meanings. Alternatives refused: (a) raising the retry budget, which leaves every overlap a full restart, costs about 5 retries a call at 32 same-row writers (probe 03) and multiplies the write path's statements at the hot row's 30 to 50 a second; (b) removing the parent bump (`nobump`), which serves creates but changes the published vid of a directory and drops the address proof (choice 1); (c) moving the bump to a commutative delta row folded later, which keeps the vid only by a read-time sum, a larger redesign the measurements do not need; (d) an advisory lock per parent, which F3 shows cannot help under `REPEATABLE READ`; (e) `SERIALIZABLE`, which fails more, not less.
2. **The runners that keep `REPEATABLE READ` are named.** `_execute_write` also runs `add_member`, `remove_member`, the grant verbs and the posture write (`backend.py:1151`, `:1161`, `:1364`), and `_execute_maintenance` runs the rebuild phases, the lease and the relabel chunks (`backend.py:1442-1452`). Those are administrative acts a few times a day, or a single writer under a lease, and their fences are argued in the label memo against `REPEATABLE READ`. They take the op isolation as today: the five file-write verbs pass a `writer_isolation=True` flag through `_execute_write`, or reach it through a sibling runner `_execute_file_write`; the build picks the smaller diff. Reads (`_rows`, `backend.py:1413-1427`) keep `REPEATABLE READ`, so a multi-statement read still sees one snapshot.
3. **On Postgres a guard miss redrives the attempt instead of re-probing.** `POSTGRESQL.guard_miss` becomes `"redrive"` (`dialects.py:422`). Reason: at `READ COMMITTED` a miss means a rival committed to the row inside this attempt, and the `reprobe` classifier answers it `conflict` "concurrent modification" even to a caller who pinned no vid (probe 03 `rc`: 155 of 160 same-row calls refused at once, against 139 today). A redrive re-plans from the newest row: an unpinned overwrite or an edit then applies over the rival's body, and a caller who pinned a vid is answered `conflict` by the fresh plan's staging, as before, one attempt later. `not_found` for a row that is gone comes from the fresh plan too. SQLite keeps `reprobe`: its single writer never misses a guard to a concurrent rival.
4. **The retry budget and backoff do not change.** Reason: after decisions 1 to 3 no measured case retries except same-row writers, which probe 03 `rc-redrive` serves 18 of 24 at N=8 and refuses 84 of 96 at N=32 with budget 4. Same-row concurrency at that depth is outside the reference deployment: its ceiling for one name is about 1,000 writes a day, about one every 30 seconds through an eight-hour day, so two overlapping writers of one file are rare and 32 are not a design load. Choice 2 records the alternative of queueing same-row writers on a row lock.
5. **The parent bump stays where it is, the last mutation before the fence (`writes.py:566`), and no statement is added.** At `READ COMMITTED` the bump's row lock is held from the bump to the commit: the bump, the two fence reads (`authorized.py:228-234`) and the commit. That is the "length of a commit" AGENTS.md allows for a lock others need. Writers into the same directory queue on it in commit order; no read waits on it, because a plain read never waits on a row lock at either level.
6. **The shared new parent is served by the same decision, with no change to arbitration.** At `READ COMMITTED` the losing `ON CONFLICT DO NOTHING` waits for the winner's insert and then sees it, so its occupant probe (`writes.py:704`) finds the winner and adopts it (`writes.py:709-711`); the `StaleSnapshot` there becomes a guard against a winner that was itself rolled back. Probe 03 `rc` measured zero retries for 200 such calls.
7. **`PostgresStorage`'s docstring states the pool's default and what a burst beyond it does.** The default pool is 5 connections and 10 overflow; a 16th concurrent call waits up to 30 s for a checkout and is then answered `vfs.unavailable`. A host that runs more concurrent calls passes `engine_arguments={"pool_size": ...}`. Reason: the draft's 32 concurrent 10,000-file batches were refused this way, and nothing tells a host. Sizing the pool from the host's concurrency is the host's decision, so no default changes.
8. **The study's own measurement is re-run after the build as a check, not a test.** `agents/2026-11-21-what-a-log-row-per-call-costs/scripts/measure_calls.py` on the Postgres leg should then count zero of 960 refused; a residue is reported as a new spec, with the losses probe 01's spy records.

## Cost

- **Per file write, about 1,050,000 a day.** No statement is added or removed. Each Postgres file write stamps a different isolation on its connection: one `SET TRANSACTION` the driver already sends. A create that overlapped a sibling no longer restarts: today at 8 concurrent writers into one directory each call costs about 3.2 attempts (126 over 40 calls), after the change 1.
- **Per hot row.** At the daytime peak's 30 updates a second, and 50 through the nightly batch, each bump holds the parent's row lock for the bump, two fence reads and the commit. At a few milliseconds each the row is held well under a fifth of each second at 50 a second, NOT MEASURED; the writers queue in order instead of restarting.
- **Per verb call that reads.** Unchanged: reads keep their isolation and never wait on a row lock.
- **Per batch.** A 10,000-file batch's plan read is still one chunked select; at `READ COMMITTED` its chunks may see a rival's commit between them. Every mutation it then issues is guarded by version, path and liveness, or arbitrated by `ON CONFLICT`, against the newest row, so a torn read is a guard miss and, by decision 3, a redrive, never a torn commit. A batch that creates into a directory a single-file writer also creates into waits at most one commit for the bump, and the single-file writer waits at most the batch's bump-to-commit tail, not its body.
- **Per lock.** No lock is added. The parent's row lock already existed for the length of the bump; it is now waited for rather than failed on.

## Left as it is

- SQLite's isolation, writer `BEGIN IMMEDIATE` and `guard_miss="reprobe"`.
- The parent bump and the vid it gives a directory.
- The topology verbs' serialization point and isolation.
- The retry budget, 4, and the base delay, 50 ms.
- The pool defaults.

## Tests

Written first, each seen failing before the code that passes it. Every test counts calls, attempts, refusals or versions; none reads a clock. The retry count comes from a spy that wraps `EngineCore.with_retry`'s attempt function, as probe 01 does, in a helper `tests/support/attempt_counter.py` (`AttemptCounter`, used as a context manager on a storage). On the Postgres leg each lives in a new class `TestPostgresConcurrentFileWrites` in `tests/storage/test_conformance.py`, and on SQLite in `TestSqliteConcurrentFileWrites` beside it, both from one mixin so the two engines answer the same assertions.

1. `test_thirty_two_creates_in_one_directory_are_served_with_no_retry`: 32 calls each writing `/d/n<i>.md` under an existing `/d`, started together on a storage whose pool holds 32: 32 successes, 32 attempts counted, and `/d`'s version risen by exactly 32. Fails today on Postgres with about 26 refusals.
2. `test_thirty_two_creates_under_one_new_parent_are_served_with_no_retry`: 32 calls each writing `/p/s<i>/n.md` with `parents=True`, `/p` absent: 32 successes, 32 attempts, `/p` one live directory row whose version is its creation's 1 plus the 31 bumps of the creates that adopted it.
3. `test_thirty_two_new_sibling_directories_are_served_with_no_retry`: 32 calls each writing `/r/s<i>/n.md` with `parents=True` under an existing `/r`: 32 successes, 32 attempts, `/r`'s version risen by 32.
4. `test_an_overwrite_beaten_by_a_rival_redrives_and_applies_over_it`: one write of `/d/same.md` with a rival overwrite installed on the seam `write:before-apply`: the call succeeds with 2 attempts counted, and the stored body is the caller's.
5. `test_an_edit_beaten_by_a_rival_redrives_and_keeps_both_edits`: one edit of line 1 of `/d/same.md` with a rival edit of line 2 committed on `write:before-apply`: success, 2 attempts, and both lines edited in the stored body.
6. `test_a_pinned_overwrite_beaten_by_a_rival_is_answered_conflict`: as 4, with the caller's `if_vids` naming the vid it read: `vfs.conflict` naming the rival's version, 2 attempts, the rival's body stored.
7. `test_a_create_under_a_parent_deleted_mid_window_is_refused_and_leaves_no_row`: a rival deletes `/d` on `write:before-apply`; the create of `/d/n.md` answers the refusal a create under a deleted parent answers today, and no live row is under `/d`. The parent bump's guard is what refuses it; the test pins that the guard still holds at the new isolation.
8. `tests/storage/database/test_dialects.py::test_file_writes_take_read_committed_on_postgres_and_reads_keep_repeatable_read`: `write_execution_options(POSTGRESQL)` carries `"READ COMMITTED"`, `op_execution_options(POSTGRESQL, writer=False)` and `writer=True` still carry `"REPEATABLE READ"`, `write_execution_options(SQLITE)` equals `op_execution_options(SQLITE, writer=True)`, and `POSTGRESQL.guard_miss == "redrive"`.
9. `test_a_grant_still_runs_at_repeatable_read` (Postgres leg): a `before_cursor_execute` listener records the isolation each connection is set to; a `grant` call records `REPEATABLE READ` and a `write` records `READ COMMITTED`.

The existing write-versus-topology and write-versus-write seam tests on the Postgres leg (`-m postgres`) pass unchanged; any that pinned a `REPEATABLE READ`-only outcome and now sees the newest row stops the build and is reported for a ruling, as AGENTS.md's autonomous pass requires of a behaviour change.

## Scope

One landing. In: `src/vfs/storage/backends/database/dialects.py` (the field, the function, the Postgres profile's two values and their docstrings), `src/vfs/storage/backends/database/backend.py` (the file-write runner), `src/vfs/storage/backends/postgres.py` (the pool sentence), `src/vfs/storage/backends/database/writes.py` (the docstrings at `:30-36`, `:697-702` and `_update_materials`'s that name `REPEATABLE READ` blindness), `tests/support/attempt_counter.py`, `tests/storage/test_conformance.py`, `tests/storage/database/test_dialects.py`. About 40 lines of source and docstring and about 250 lines of tests, in 7 files. Gates: `scripts/ci.sh` and the Postgres leg.

Out:

- Queueing same-row writers on a row lock taken at the plan read (choice 2): a later spec, if same-file concurrency is measured at the reference deployment.
- Directory aggregates (counts and byte totals per directory): their own spec, which inherits decision 1.
- The pool's default size, and 32 concurrent 10,000-file batches, beyond decision 7's sentence.
- Grants, membership, posture and maintenance isolation.
- SQLite's writer, which `agents/2026-11-21-a-write-beside-a-batch-on-sqlite-is-refused-after-twenty-seconds/spec.md` covers.

## What the docs must say

- `DialectProfile`'s docstring: `write_isolation` is the level the file-write verbs run at, separate from the reads' snapshot, because a create's parent bump must wait for a sibling's rather than fail; `guard_miss`'s paragraph no longer says Postgres re-probes.
- `PostgresStorage`'s class docstring: decision 7's pool sentence.
- `writes.py`'s module docstring and the arbitration-loss docstring: a file write on Postgres reads the newest committed row at each statement, and the guards are what keep the plan honest.
- `documentation/maintainers/` is not touched; no page states the isolation of a write.

## Not checked

- Postgres 15 to 18; probes ran on 19 only. The behaviour in probe 02 is the documented `REPEATABLE READ` rule, unchanged since 9.1.
- How long a bump holds the parent's row lock at the reference deployment's rate; decision 5's cost is reasoned, not measured.
- The full Postgres conformance leg at `READ COMMITTED`; probe 03 checked only its own invariants.
- Whether every 10,000-file batch path stays correct when its plan read is torn across chunks; decision 3's redrive is the argument, and the build's seam tests are the proof.
- The study's 13 of 960 with its own script after the change (decision 8).
- Line coverage of `_classify_arbitration_loss`'s `StaleSnapshot` arm once Postgres sees the winner: if only a rolled-back winner reaches it, the coverage gate may need a seam test of that case.

## Choices to confirm

1. **Whether a directory's vid keeps changing when a child is added.** Options: (a) keep the parent bump and run file writes at `READ COMMITTED` (decisions 1 to 3); (b) drop the bump, prove the parent's address with `FOR KEY SHARE`, and let a directory's vid change only when the directory itself is written, which changes `entry.md:19`'s promise and needs a tombstone proof F7 shows `FOR KEY SHARE` does not give; (c) keep the vid through a commutative delta table folded at the rebuild. Recommended: (a), because it serves every measured create with zero retries, changes no published behaviour, and adds no table or statement.
2. **What same-row writers do at depth.** Options: (a) redrive under the unchanged budget of 4 (decision 4), refusing most of 32 simultaneous writers of one file; (b) raise the file-write budget to about 10, which probe 03 shows serves 32 with at most 9 attempts; (c) lock the rows a call will update at the plan read, `FOR NO KEY UPDATE` in path order, so same-row writers queue with no retry, at the cost of a 10,000-file batch holding its rows for its body. Recommended: (a), because the reference deployment's per-name ceiling makes two overlapping writers of one file rare, (b) restarts whole calls to buy depth no measured load needs, and (c) breaks the rule that a lock others need is never held for a batch's body.
3. **Which runner carries the new isolation.** Options: (a) a flag on `_execute_write`; (b) a sibling `_execute_file_write`. Recommended: whichever is the smaller diff; both leave grants and posture at `REPEATABLE READ`.

## One line

On Postgres every create bumps its parent's version inside a `REPEATABLE READ` snapshot, so writers into one directory fail serialization and four retries do not drain them (129 of 160 refused at 32); running the file-write verbs at `READ COMMITTED` with guard misses redriven serves all of them with no retry and keeps the directory's version exact.
