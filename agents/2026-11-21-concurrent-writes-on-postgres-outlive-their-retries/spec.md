# On Postgres, 32 concurrent file writes that share a parent directory are all served with no retry, because a file write runs at READ COMMITTED, where the parent's version bump waits for its rival's commit instead of failing serialization.

A draft, first written on 2026-11-21 from the study `agents/2026-11-21-what-a-log-row-per-call-costs/` and rewritten on 2026-12-04 from measurements on `dev` at `bd9bc4d1`. Amended after its review (`reviews/2026-12-04-spec-review.md`, "Not yet" on M1 and M2): the fix text of M1, M2 and L1 to L4 is applied. Decisions 1 to 3 are built as one landing on this branch; "As built" records what was built and measured. The probes and their printed results are under `probes/`.

## The outcome wanted

On the Postgres leg, 32 calls started together that each create one new file in one directory, or under one parent none of them has made, are all served, the retry loop makes zero retries, and the directory's version rises by exactly 32; SQLite gives the same verb results, as it does today.

## Builds on

- The study `agents/2026-11-21-what-a-log-row-per-call-costs/`, whose `results/calls-postgres.json` first saw 13 of 960 sequential one-file writes refused `vfs.conflict` with 32 concurrent writers on PostgreSQL 19.
- AGENTS.md, "The reference deployment": about 1,050,000 file writes a day, a hot row taking about 30 updates a second at the daytime peak and about 50 through the nightly batch, a read that never waits on a writer, and a lock others need held for the length of a commit.
- The write path as built: plan-then-execute in `src/vfs/storage/backends/database/writes.py`, the shared mutation runner `_mutate` in `src/vfs/storage/backends/database/backend.py:1521-1565`, and the retry loop `EngineCore.with_retry` in `src/vfs/storage/backends/database/core.py:154-189`.
- Pull request #62 (`a-commit-whose-connection-drops-answers-in-doubt`) wraps the commit in `_mutate`; a redrive is raised from the body before the commit and a `CommitInDoubt` is never retried, so the two compose, and whichever lands second rebases `_execute_write`. Pull request #65 (`the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings`) rewrites delete, restore and destroy; they keep the topology runner at `READ COMMITTED`, and their claims stay guarded on the parent's version.
- No directory-aggregate work exists on `dev` or on any open branch (EXECUTED, grep over `agents/`, `src/` and `git branch -r`). The hot row below is not an aggregate; an aggregate spec, when written, inherits decision 1's isolation.

## Terms

- **Parent bump.** The guarded `UPDATE ... SET version = version + 1 WHERE entry_id AND path AND deleted_at IS NULL` that every create, and every revive, issues against its committed parent directory (`writes.py:1222-1321`). It makes a directory's vid change when its listing changes, as `documentation/reference/python-api/entry.md:19` promises, and proves the parent still lives at its address.
- **Op isolation.** The isolation level `op_execution_options` stamps on a verb's connection (`dialects.py:480-493`): `REPEATABLE READ` on Postgres (`dialects.py:424`), read and write verbs alike.
- **Topology isolation.** The level the serialized verbs (delete, restore, sweep, destroy, move, copy) and append run at: `READ COMMITTED` on Postgres (`dialects.py:425`), beside the per-mount serialization point for all but append.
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

   On Postgres a revoke, posture or membership change committed inside a file write's window is now seen by the fence, and the write redrives into the later rights, as the topology verbs do today; `REPEATABLE READ` had ordered the write before the change. `_snapshot_writes` in `tests/storage/database/test_races.py` reads `write_execution_options(profile)` instead of `op_isolation`, so `test_a_revoke_committed_inside_the_window_is_seen[postgres-write]` takes the refusing arm; the docstrings at `authorized.py:17-22` and `test_races.py:2042-2045` and `:2068-2074` say that a write's commit point on Postgres is its fence.
3. **On Postgres a guard miss redrives the attempt instead of re-probing.** `POSTGRESQL.guard_miss` becomes `"redrive"` (`dialects.py:422`). Reason: at `READ COMMITTED` a miss means a rival committed to the row inside this attempt, and the `reprobe` classifier answers it `conflict` "concurrent modification" even to a caller who pinned no vid (probe 03 `rc`: 155 of 160 same-row calls refused at once, against 139 today). A redrive re-plans from the newest row: an unpinned overwrite or an edit then applies over the rival's body, and a caller who pinned a vid is answered `conflict` by the fresh plan's staging, as before, one attempt later. `not_found` for a row that is gone comes from the fresh plan too. SQLite keeps `reprobe`: its single writer never misses a guard to a concurrent rival. Append, which already runs at `READ COMMITTED`, takes the redrive too; its own rule already redrives a retryable conflict (`writes.py:404-412`), so its answers do not change. An unpinned overwrite whose row a rival tombstoned inside the window is re-planned as a revive, the answer today's 40001 retry gives.
4. **The retry budget and backoff do not change.** Reason: after decisions 1 to 3 no measured case retries except same-row writers, which probe 03 `rc-redrive` serves 18 of 24 at N=8 and refuses 84 of 96 at N=32 with budget 4. Same-row concurrency at that depth is outside the reference deployment: its ceiling for one name is about 1,000 writes a day, about one every 30 seconds through an eight-hour day, so two overlapping writers of one file are rare and 32 are not a design load. Choice 2 records the alternative of queueing same-row writers on a row lock.
5. **The parent bump stays where it is, the last mutation before the fence (`writes.py:566`), and no statement is added.** At `READ COMMITTED` the bump's row lock is held from the bump to the commit: the bump's chunks, the read-back of bumped versions when a pending row needs one (`writes.py:1262-1273`), the rights fence and the label hold (`authorized.py:221-236`), at most four statements, and the commit; the label hold waits behind a posture write that has taken the stamps door (`labels.py:260-278`), a short transaction. That is the "length of a commit" AGENTS.md allows for a lock others need. Writers into the same directory queue on it in commit order; no read waits on it, because a plain read never waits on a row lock at either level.
6. **The shared new parent is served by the same decision, with no change to arbitration.** At `READ COMMITTED` the losing `ON CONFLICT DO NOTHING` waits for the winner's insert and then sees it, so its occupant probe (`writes.py:704`) finds the winner and adopts it (`writes.py:709-711`); the `StaleSnapshot` there becomes a guard against a winner that was itself rolled back. Probe 03 `rc` measured zero retries for 200 such calls.
7. **`PostgresStorage`'s docstring states the pool's default and what a burst beyond it does.** The default pool is 5 connections and 10 overflow; a 16th concurrent call waits up to 30 s for a checkout and is then answered `vfs.unavailable`. A host that runs more concurrent calls passes `engine_arguments={"pool_size": ...}`. Reason: the draft's 32 concurrent 10,000-file batches were refused this way, and nothing tells a host. Sizing the pool from the host's concurrency is the host's decision, so no default changes.
8. **The study's own measurement is re-run after the build as a check, not a test.** `agents/2026-11-21-what-a-log-row-per-call-costs/scripts/measure_calls.py` on the Postgres leg should then count zero of 960 refused; a residue is reported as a new spec, with the losses probe 01's spy records.

## Answers that change

One answer a caller can see changes, on Postgres only, and it is the stricter one.

- **A write whose rights are revoked inside its window.** Bob holds `read_write` at `/g`; his write of `/g/new.txt` has passed its gate, and a revoke of bob at `/g` commits before his write commits. Before: the write lands, because `REPEATABLE READ` fixed its commit point at its first statement, ordering it before the revoke; `/g/new.txt` exists, owned by bob. After: the fence, which reads the stamps after the body at `READ COMMITTED`, sees the revoke, the attempt redrives, and its fresh gate refuses the write `not_found` on `/g`, the answer the same call gives once the revoke has committed; no row is written. A posture tightening or a membership removal committed inside the window is answered the same way. Delete, move, copy and sweep already answer so on Postgres. SQLite does not change: the revoke cannot commit inside the window there, because it waits for the write lock the write took at its first statement.
- **Same-row writers at depth are still refused, as choice 2 rules.** Many callers overwriting or editing one file at once still exhaust the budget of 4 with the same retryable `conflict`; after the build the lost attempt is a guard miss redriven instead of a 40001, and in one measured run at 8 such callers more were refused than before (see "As built").
- **No other answer changes.** Creates that lost the parent bump to a sibling and were refused `conflict` after four attempts are now served; that is the outcome wanted, not a change of contract. A caller who pinned a vid is still answered `conflict` when a rival moved the row, one attempt later; an unpinned overwrite or edit beaten by a rival still applies over the rival's body, as today's 40001 retry does.

## Cost

- **Per file write, about 1,050,000 a day.** No statement is added or removed. Each Postgres file write stamps a different isolation on its connection: one `SET TRANSACTION` the driver already sends. A create that overlapped a sibling no longer restarts: today at 8 concurrent writers into one directory each call costs about 3.2 attempts (126 over 40 calls), after the change 1.
- **Per hot row.** At the daytime peak's 30 updates a second, and 50 through the nightly batch, each bump holds the parent's row lock for the bump, two fence reads and the commit. At a few milliseconds each the row is held well under a fifth of each second at 50 a second, NOT MEASURED; the writers queue in order instead of restarting.
- **Per verb call that reads.** Unchanged: reads keep their isolation and never wait on a row lock.
- **Per batch.** A 10,000-file batch's plan read is still one chunked select; at `READ COMMITTED` its chunks may see a rival's commit between them. Every mutation it then issues is guarded by version, path and liveness, or arbitrated by `ON CONFLICT`, against the newest row, so a torn read is a guard miss and, by decision 3, a redrive, never a torn commit. A batch that creates into a directory a single-file writer also creates into waits at most one commit for the bump, and the single-file writer waits at most the batch's bump-to-commit tail, not its body. A 10,000-file batch bumps each parent once, after its body, so the hot-row rate through the night is the single-file creates', not the batch's 50 files a second; and at `REPEATABLE READ` any create into a directory during a batch's body made the batch's own bump fail 40001 and restart all of its files, which this change removes.
- **Per lock.** No lock is added. The parent's row lock already existed for the length of the bump; it is now waited for rather than failed on.

## Left as it is

- SQLite's isolation, writer `BEGIN IMMEDIATE` and `guard_miss="reprobe"`.
- The parent bump and the vid it gives a directory.
- The topology verbs' serialization point and isolation.
- The retry budget, 4, and the base delay, 50 ms.
- The pool defaults.

## Tests

Written first, each seen failing before the code that passes it. Every test counts calls, attempts, refusals or versions; none reads a clock. The retry count comes from a spy that wraps `EngineCore.with_retry`'s attempt function, as probe 01 does, in a helper `tests/support/attempt_counter.py` (`AttemptCounter`, used as a context manager on a storage). On the Postgres leg each lives in a new class `TestPostgresConcurrentFileWrites` in `tests/storage/test_conformance.py`, and on SQLite in `TestSqliteConcurrentFileWrites` beside it, both from one mixin so the two engines answer the same assertions. Tests 1 to 3 run on both engines from one mixin. Tests 4 to 7 are Postgres-only nodes in `tests/storage/database/test_races.py`, beside the seam tests they extend; they pass on the code as it is and are written to fail a build that lands decision 1 without decision 3 (tests 4 and 5 then answer `conflict` on attempt 1) or that weakens the bump's guard (test 7). Test 7 is the existing `test_write_under_a_relocating_parent_never_tears` with the attempt count added, not a new node.

1. `test_thirty_two_creates_in_one_directory_are_served_with_no_retry`: 32 calls each writing `/d/n<i>.md` under an existing `/d`, started together on a storage whose pool holds 32: 32 successes, 32 attempts counted, and `/d`'s version risen by exactly 32. Fails today on Postgres with about 26 refusals.
2. `test_thirty_two_creates_under_one_new_parent_are_served_with_no_retry`: 32 calls each writing `/p/s<i>/n.md` with `parents=True`, `/p` absent: 32 successes, 32 attempts, `/p` one live directory row whose version is its creation's 1 plus the 31 bumps of the creates that adopted it.
3. `test_thirty_two_new_sibling_directories_are_served_with_no_retry`: 32 calls each writing `/r/s<i>/n.md` with `parents=True` under an existing `/r`: 32 successes, 32 attempts, `/r`'s version risen by 32.
4. `test_an_overwrite_beaten_by_a_rival_redrives_and_applies_over_it`: one write of `/d/same.md` with a rival overwrite installed on the seam `write:before-apply`: the call succeeds with 2 attempts counted, and the stored body is the caller's.
5. `test_an_edit_beaten_by_a_rival_redrives_and_keeps_both_edits`: one edit of line 1 of `/d/same.md` with a rival edit of line 2 committed on `write:before-apply`: success, 2 attempts, and both lines edited in the stored body.
6. `test_a_pinned_overwrite_beaten_by_a_rival_is_answered_conflict`: as 4, with the caller's `if_vids` naming the vid it read: `vfs.conflict` naming the rival's version, 2 attempts, the rival's body stored.
7. `test_a_create_under_a_parent_deleted_mid_window_is_refused_and_leaves_no_row`: a rival deletes `/d` on `write:before-apply`; the create of `/d/n.md` answers the refusal a create under a deleted parent answers today, and no live row is under `/d`. The parent bump's guard is what refuses it; the test pins that the guard still holds at the new isolation.
8. `tests/storage/database/test_dialects.py::test_file_writes_take_read_committed_on_postgres_and_reads_keep_repeatable_read`: `write_execution_options(POSTGRESQL)` carries `"READ COMMITTED"`, `op_execution_options(POSTGRESQL, writer=False)` and `writer=True` still carry `"REPEATABLE READ"`, `write_execution_options(SQLITE)` equals `op_execution_options(SQLITE, writer=True)`, and `POSTGRESQL.guard_miss == "redrive"`.
9. `test_a_grant_still_runs_at_repeatable_read` (Postgres leg): a `before_cursor_execute` listener records the isolation each connection is set to; a `grant` call records `REPEATABLE READ` and a `write` records `READ COMMITTED`.

The existing write-versus-topology and write-versus-write seam tests on the Postgres leg (`-m postgres`) pass unchanged, except `test_a_revoke_committed_inside_the_window_is_seen[postgres-write]`, which takes the refusing arm as decision 2's last paragraph and "Answers that change" rule; any other that pinned a `REPEATABLE READ`-only outcome and now sees the newest row stops the build and is reported for a ruling, as AGENTS.md's autonomous pass requires of a behaviour change.

## Scope

One landing. In: `src/vfs/storage/backends/database/dialects.py` (the field, the function, the Postgres profile's two values and their docstrings), `src/vfs/storage/backends/database/backend.py` (the file-write runner), `src/vfs/storage/backends/postgres.py` (the pool sentence), `src/vfs/storage/backends/database/authorized.py` (the commit-point docstring), `tests/storage/database/test_races.py` (`_snapshot_writes`, the docstrings it feeds, tests 4 to 7), `src/vfs/storage/backends/database/writes.py` (the docstrings at `:30-36`, `:697-702` and `_update_materials`'s that name `REPEATABLE READ` blindness), `tests/support/attempt_counter.py`, `tests/storage/test_conformance.py`, `tests/storage/database/test_dialects.py`. About 40 lines of source and docstring and about 250 lines of tests, in 7 files. Gates: `scripts/ci.sh` and the Postgres leg.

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

## Choices taken in the build

The three choices above were ruled on as recommended; each can be overruled.

1. Choice 1, (a): the parent bump stays, and the file-write verbs run at `READ COMMITTED` on Postgres.
2. Choice 2, (a): the retry budget stays at 4, and same-row writers redrive under it.
3. Choice 3: whichever of a flag and a sibling runner is the smaller diff carries the isolation; "As built" names which.

## As built

Built on the branch `concurrent-writes-on-postgres-outlive-their-retries`, tests at `408b8036` and source at `7bff98d6`, on 2026-12-04, against PostgreSQL 19.0 with pgvector and SQLite.

What was built:

- `DialectProfile.write_isolation`, `None` by default, `"READ COMMITTED"` on `POSTGRESQL`; its docstring says why SQLAlchemy, which sets one level per connection, takes no position on which verb takes which level. `write_execution_options(profile)` returns `op_execution_options(profile, writer=True)` with the write level laid over it when declared, so SQLite and the generic floor get exactly what their writers got before. `POSTGRESQL.guard_miss` is `"redrive"`, and the `guard_miss` paragraph says why. `dialects.py` grew by 18 lines, to 958, under its 1,000-line ceiling.
- A sibling runner `_execute_file_write` in `backend.py`, which `write` (without `append`), `edit`, `mkdir`, `mkedge` and `rmedge` call; `_execute_write` keeps the op pin for `add_member`, `remove_member`, the grant verbs and the posture write, and `_execute_maintenance` and `_rows` are untouched.
- `backend.py` (1,565 lines) and `writes.py` (1,463) are on the module-size allowlist and may not grow, so both end at their entries: the runner docstrings of `_execute_write`, `_execute_maintenance` and `_execute_append` are reflowed to the file's 120-column width with their words kept, and the `writes.py` docstrings were rewritten to the same line count.
- Docstrings: the commit point in `authorized.py` (a file write's commit point on Postgres is its fence), the module docstring of `writes.py` and its two arbitration-loss docstrings and `_update_materials`'s guard-miss sentence.

Where the build differs from the spec, and why:

1. Choice 3 took the sibling runner: it changes five call sites and adds one method, and leaves `_execute_write`'s signature and its three admin callers untouched, where a flag changes the same five call sites and the runner's signature.
2. No `tests/support/attempt_counter.py`: the existing helper `attempts` in `tests/support/commit_worlds.py` records one gate per attempt of a gated verb, and every file-write verb's attempt opens with its gate. A seam node's count therefore includes the rival's one attempt, and says so.
3. `_snapshot_writes` in `test_races.py` is removed rather than pointed at `write_execution_options`: no shipped profile now pins a snapshot for writes, so its arm would be dead, and `test_a_revoke_committed_inside_the_window_is_seen` now asserts the refusal on every engine with no branch.
4. Tests 1 to 3 are parametrized at 8 and 32 callers, the 32-caller nodes marked `slow`, and named `test_creates_in_one_directory_are_served_with_no_retry`, `test_creates_under_one_new_parent_are_served_with_no_retry` and `test_new_sibling_directories_are_served_with_no_retry`, in `ConcurrentFileWrites`, a mixin of `TestSqliteConcurrentFileWrites` and `TestPostgresConcurrentFileWrites` in `tests/storage/test_conformance.py`.
5. Test 6 is the existing `test_a_rival_inside_the_window_refuses_a_required_change` with an attempt count of 3 for each of its three rivals (wrote, moved, deleted), not a new node. Two nodes were added beside tests 4 and 5 for the guard-miss change: `test_a_rival_inside_every_window_exhausts_the_budget_and_no_more` (a rival commits inside every attempt: 4 attempts, never 5, a retryable `conflict`) and `test_a_redriven_attempt_never_sent_its_commit` (the commits counted are the rival's and the second attempt's, none from the redriven first).
6. Test 9 has a SQLite counterpart, `test_only_the_file_write_verbs_take_the_declared_write_isolation` in `test_dialects.py`, which declares two levels SQLite accepts and checks that the five file-write verbs take one and `add_member`, `remove_member`, `grant` and `read` the other. The Postgres node reads the level from each statement's connection options, because asyncpg sets the level when the transaction begins and sends no statement for it.
7. Decisions 7 (the pool sentence in `PostgresStorage`'s docstring) and 8 (the study's script re-run) are not built: the ruling covered decisions 1 to 3. `postgres.py` is unchanged; both are carried by `agents/2026-12-04-postgres-storage-states-its-pool-and-what-a-burst-beyond-it-gets/spec.md`.
8. Probe 01 was re-run in place of decision 8's script, on both engines.

Existing tests whose assertions changed:

- `tests/storage/database/test_races.py::TestRightsAtCommit::test_a_revoke_committed_inside_the_window_is_seen[postgres-write]`: the write was asserted to land; it is now asserted refused, with the answer a call after the revoke gives, and nothing written. This is the change "Answers that change" states.
- `tests/storage/database/test_coherence.py::TestWriteVsTopologyCoherence::test_guard_miss_mode_is_declared_per_dialect`: Postgres's mode was asserted `reprobe`; it is now asserted `redrive`.
- `tests/storage/database/test_writes.py::TestGuardedAttribution`, three unit tests (`test_returning_arm_attributes_guarded_success_by_membership`, `test_returning_arm_guard_miss_reprobes_a_vanished_row_to_not_found`, `test_a_guard_lost_to_a_row_that_moved_is_a_conflict_whatever_its_body`): they used `POSTGRESQL` as the stand-in for the RETURNING arm with a re-probing classifier, and now use `replace(POSTGRESQL, guard_miss="reprobe")`; the classifier is shared with SQLite's rowcount arm, so the arm stays covered with no Postgres.
- `test_write_under_a_relocating_parent_never_tears` and `test_a_rival_inside_the_window_refuses_a_required_change` gained an attempt count of 3; their other assertions are unchanged.
- Docstrings only: `TestPostgresRivalRedrive.test_one_increment_rival_redrives_to_success` and `test_a_posture_tightening_committed_inside_the_window_is_seen`.

Tests seen failing first: tests 1 to 3 on Postgres (7 nodes with test 9) and the revoke node failed on the code before the build; the dialect tests failed on the missing function. With decision 1 built alone, 8 nodes of `TestRequiredVidRivals` failed, tests 4, 5 and 6, the budget and commit nodes and the landed `test_a_rival_inside_the_window_refuses_a_required_edit` among them, and all passed once decision 3 was added.

Results: `tests/storage/database/test_races.py` on Postgres, 115 passed; on SQLite the suite is server-only, 2 passed. On SQLite: `test_writes.py`, `test_coherence.py`, `test_dialects.py`, `test_trash.py`, `tests/base/test_write_at_scale.py` and `tests/storage/test_conformance.py`, all passed. On Postgres: those files under `-m postgres`, the concurrent-writes class, and the conformance write, edit, mkdir and edge contracts, 119 passed. `ruff check`, `ruff format --check`, `ty check` and `tests/lint` at zero. Not run here: the whole suite, the whole Postgres leg, `scripts/ci.sh` and `scripts/docs.sh check`, left to the pull request's workflows.

Probe 01 before (`probes/01_results.txt`, `dev` at `bd9bc4d1`) and after (`probes/01_results_after_build.txt`, `7bff98d6`), Postgres, budget 4, five rounds, refused calls with retries in brackets:

| Case | N=8 before | N=8 after | N=32 before | N=32 after |
|---|---|---|---|---|
| new file, one existing directory | 8/40 (86) | 0/40 (0) | 129/160 (447) | 0/160 (0) |
| new file, own existing directory each | 0/40 (0) | 0/40 (0) | 0/160 (0) | 0/160 (0) |
| new file under one new parent | 12/40 (89) | 0/40 (0) | 136/160 (450) | 0/160 (0) |
| new file in a new directory each, one existing parent | 9/40 (87) | 0/40 (0) | 134/160 (450) | 0/160 (0) |
| overwrite, a different existing file each | 0/40 (0) | 0/40 (0) | 0/160 (0) | 0/160 (0) |
| overwrite, the same file | 11/40 (88) | 17/40 (90) | 139/160 (450) | 137/160 (446) |
| edit, a different file each | 0/40 (0) | 0/40 (0) | 0/160 (0) | 0/160 (0) |
| edit, its own line of the same file | 8/40 (88) | 16/40 (90) | 138/160 (450) | 132/160 (441) |

N=1 refused nothing before or after. After the build every lost attempt is the redrive of a guard miss, `StaleSnapshot: 1 guarded update(s) missed their snapshot`; no 40001, deadlock or unique violation was recorded. SQLite refused and retried none of the same 24 rows after the build, as before. The same-row rows are choice 2's (a): refused at depth under the budget of 4. At N=8 one run refused more than before (17 and 16 of 40 against 11 and 8); retries per call are about the same (90 against 88), so the difference is which attempt each loser lost on, one run of five rounds each, and is NOT CHECKED beyond it. Choice 2's (b) and (c) remain the answers if same-file concurrency is measured at the reference deployment.

Out of scope, written as a draft spec: the parent bump locks rows in the `VALUES` join's order, not path order (`agents/2026-12-04-two-batches-that-bump-the-same-parents-take-their-row-locks-in-path-order/spec.md`).

## One line

On Postgres every create bumps its parent's version inside a `REPEATABLE READ` snapshot, so writers into one directory fail serialization and four retries do not drain them (129 of 160 refused at 32); running the file-write verbs at `READ COMMITTED` with guard misses redriven serves all of them with no retry and keeps the directory's version exact.
