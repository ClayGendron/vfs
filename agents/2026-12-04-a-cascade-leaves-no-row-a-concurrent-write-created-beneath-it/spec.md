# A cascade leaves no row a concurrent write created beneath it

A draft, written on 2026-12-04 from finding M1 and point 1 of the topology lock spec review, `agents/2026-11-21-the-topology-lock-is-held-for-a-commit/reviews/2026-12-04-spec-review.md` on the branch `the-topology-lock-is-held-for-a-commit`, whose probe found the gap on a branch cut from `dev`. The facts here were read and run on the branch `a-cascade-leaves-no-row-a-concurrent-write-created-beneath-it`, cut from `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings` at `d248d2a4` (pull request 65, not yet on `dev`), because that branch rewrites the delete and trash code this fix touches. Built on 2026-12-04 in `00068afb`, on the same branch; the spec is not reviewed. See As built.

## The outcome wanted

A cascade delete or a move of a directory that answers `ok` leaves no live row beneath the deleted directory and no row at the old path, whatever a concurrent write, `mkdir` or write with `parents=True` did inside the subtree. SQLite and Postgres give the same verb results. The losing call is redriven and then succeeds, or is refused honestly; no call answers `ok` over a torn tree.

## Builds on

- The write family's guarded parent bump, `_bump_parents` in `src/vfs/storage/backends/database/writes.py`: a write inserts its rows, then bumps each existing parent guarded on its id, its path and its liveness, and holds that row lock until it commits. A miss raises `StaleSnapshot` and the write redrives.
- The descendant stamp, `_tombstone_descendants` in `src/vfs/storage/backends/database/trash.py`, one `UPDATE … WHERE path LIKE :pattern AND deleted_at IS NULL` per claimed directory, sent as one executemany per membership chunk; and the move's rewrite, `_rewrite_descendants` in `src/vfs/storage/backends/database/topology.py`, a select of the live descendants, then an update by id of each.
- The isolation pins in `src/vfs/storage/backends/database/dialects.py`: on Postgres a topology verb (delete, restore, destroy, move, copy) runs at READ COMMITTED, a plain write at REPEATABLE READ. Another change in flight moves plain writes to READ COMMITTED.
- `live_beneath` in `src/vfs/storage/backends/database/authorized.py`: the least path of a live row strictly beneath any of a list of directories, one ordered, limited seek per directory, `UNION ALL`-ed under the arm budget (`arm_budget`, 200 arms a statement on both engines). The restore already uses it.

## What the code does today, with what was run

- **Probe.** [probe-01](probe-01-a-deep-create-beside-a-cascade.py) seeds `/a/b/old.md`, starts a create, pauses it right after its guarded parent bump, starts the rival topology call, waits until a Postgres backend queues on a lock (or 0.5 s on SQLite), then releases the create and reads every row back. Creates: a write of `/a/b/new.md`; a write of `/a/b/c/d/new.md` with `parents=True`; a `mkdir -p /a/b/c/d`. Rivals: a cascade delete of `/a`; a move of `/a` to `/z`; a copy of `/a` to `/z` (out of the subtree); a copy of `/q` to `/a/b/q` (into it); a restore of a deleted `/r` beside a create that remakes `/r`'s directories. Each case ran with the write at its pinned REPEATABLE READ and again at READ COMMITTED (`op_execution_options` patched). Postgres 19 with pgvector at `localhost:54320`, a schema per case, dropped after. EXECUTED.
- **Delete, Postgres, both isolations, all three creates: torn.** Both calls answer `ok`; the delete's stamp waits on `/a/b` (`pg_stat_activity` shows `UPDATE … SET encoded=CASE …` waiting on a lock); the rows read back `/a/b` deleted and `/a/b/new.md` (or `/a/b/c` with all beneath it) live under it. EXECUTED.
- **Move, Postgres, both isolations, all three creates: torn.** Both answer `ok`; the rewrite's `UPDATE … SET path=$1` on `/a/b` waits on the lock; `/a/b/new.md` (or `/a/b/c`) stays live at its old path while its parent row is at `/z/b`. EXECUTED.
- **The statement order that tears.** (1) The create inserts its rows. (2) The create bumps `/a/b`, holding its row lock. (3) The cascade claims `/a` (no conflict: the create did not touch `/a`). (4) The cascade's stamp or rewrite starts; its statement snapshot predates the create's commit, so the create's rows are not in it; it reaches `/a/b` and waits. (5) The create commits. (6) Postgres rechecks only the row it waited on, `/a/b`, which still matches, and the statement ends without the create's rows. (7) The cascade commits. READ for steps 1 to 3, EXECUTED for 4 to 7.
- **Isolation.** The tear is the same with the write at REPEATABLE READ and at READ COMMITTED: the write's isolation does not enter, because the write's statements all run before the cascade touches its rows. The cascade's READ COMMITTED is what lets it proceed after the wait; at REPEATABLE READ its update of `/a/b` would fail with a serialization error. EXECUTED for the write's two levels; INFERRED for the cascade at REPEATABLE READ, not run.
- **Copy out, copy in, restore: clean on Postgres.** A copy out of `/a` takes no lock the create holds and copies what its snapshot saw: the serial order copy, then write. A copy into `/a/b` bumps `/a/b`, waits on the create, and lands beside it. A restore of `/r` waits on the create's uncommitted `/r` through the unique key and is then refused `exists` at `/r`. EXECUTED.
- **SQLite: clean in every case.** The create's `BEGIN IMMEDIATE` holds the writer; every rival waits for its commit and then sees its rows. EXECUTED. So the two engines give different verb results today.
- **The reverse order is closed today.** A create whose bump comes after the stamp or rewrite reached its parent waits on the cascade's lock, and its guard (live, at the path read) then misses and the write redrives into a refusal (`TestForwardOrdering` in `tests/storage/database/test_races.py`, READ). A create whose parent is the cascade's root flips the root's version guard (READ).

## The problem

- **A live row under a deleted directory.** It is reached by no listing of the trash's set (it is not in it), a `restore` of `/a` does not bring it back as part of its set, and a retention purge of `/a`'s set leaves it with a deleted parent. EXECUTED for the row state; INFERRED for the downstream effects.
- **A torn path cache after a move.** The row's `path` says `/a/b/new.md` while its parent sits at `/z/b`. No listing of `/a` (gone) or `/z/b` (by path) reaches it. EXECUTED.
- **Both calls answer `ok`.** No caller learns of it, and SQLite never produces it, which breaks the Production posture's rule that both engines give the same verb results.

## Decisions

1. **After the stamp or the rewrite, the cascade seeks one live row beneath what it changed; one found raises `StaleSnapshot` and the verb redrives.** The seek is a statement of its own, so at the topology verbs' READ COMMITTED it takes a fresh snapshot, and every create the stamp or rewrite waited on has committed by then (the wait ended at its commit). The redrive reads the committed rows and carries them. Refused: a lock that keeps creates out of a subtree for the length of a cascade (every write beneath a running 10,000-file batch would wait for its body, which the per-lock rules forbid); a guard on the write side alone (the write did nothing wrong: its parent was live at its path when it bumped, and it committed first, so the serial order write-then-cascade is the honest one and only the cascade can honour it).
2. **The delete seeks beneath every claimed directory, under `cascade=True` only.** Without cascade a claimed directory had no live child, and a create beneath it bumps it, which flips the root claim's version guard. Refused: a seek on every delete (a file delete has nothing beneath it and gains no statement).
3. **The move seeks beneath the old path, for a directory source only.** A deleted descendant stays at its old path by design, so the seek counts live rows only; a later pair of the same batch that moves something into the vacated path runs after this pair's seek. Refused: a seek by `parent_id` joins (a create deeper than one level hangs under a row the cascade did rewrite, and the join would have to walk the subtree).
4. **The seek is `live_beneath`, the restore's existing probe.** One ordered, limited seek per directory, nested directories merged into one range, one statement per 200 directories. Refused: a new `LIKE ANY` or join form (Postgres only, or a new plan to pin); a new profile field to skip the seek on SQLite (the seek is one statement per chunk there and finds nothing; a field would be justified by no decision SQLAlchemy leaves open).
5. **The losing side is the cascade, and it is answered by its redrive.** The redrive succeeds, carrying the create's rows (deleted with `/a`, or moved to `/z/b`); the create's answer stays `ok`, which matches the serial order. A cascade that keeps losing to creates beneath it exhausts its attempts and answers `conflict` with `retryable=True`, the existing answer of every exhausted redrive (`_execute` in `backend.py`, READ). No answer changes outside the race.

## Cost at the reference deployment

- **Per verb call:** nothing added to reads, lists, globs, greps or searches. A file delete or a file move adds nothing.
- **Per file write:** nothing added; the write's statements are unchanged.
- **Per batch:** a cascade delete adds one statement per 200 claimed directories, nested ones merged: at most 50 for a 10,000-directory batch, beside the stamp's own executemany of 10,000. A directory move adds one statement per pair. Each seek walks the path index over the range beneath its directory, and the liveness term is not served by the index (the probe's form keeps the planner off the tombstone index), so a seek visits the rows the stamp just deleted plus the deleted rows already stored there: in proportion to the subtree, the same order as the stamp itself. INFERRED, no plan read at 10,000,000 rows.
- **Per lock:** no lock is added and none is held longer. The seek is a plain select. A redrive repeats the cascade's body once, only when a create lands inside the window between the stamp's snapshot and its wait.
- **Per index visit and per corpus:** nothing added.

## Tests

- `TestCascadeAfterALateCreate` in `tests/storage/database/test_races.py`, the Postgres leg: twelve cases, delete or move, times write, write with parents or `mkdir -p`, times the write at its pinned isolation or READ COMMITTED. The write is paused right after its parent bump by wrapping `_bump_parents`, the rival starts and is seen queued on a lock in `pg_stat_activity` for its own schema, then the write commits. Both answer `ok`, the created path is gone from `/a`, and it is in the trash or under `/z`. The campaign audit `_audit` gains a check that no live row has a deleted parent.
- `TestScale.test_a_cascade_checks_beneath_its_directories_in_one_statement_per_arm_chunk` in `tests/storage/database/test_trash.py`, SQLite, marked `slow`: a cascade delete of 10,000 directories issues exactly `ceil(10,000 / arm budget) - 1` statements more than one of 10.
- Pins that count a cascade's or a directory move's statements gain one: `test_the_trash_cycle_issues_a_pinned_statement_count`, `test_a_required_vid_adds_no_statement[cascade]` and `test_the_judgments_issue_no_statement_where_nothing_landed`.

## Scope

In: the seek after the delete's stamp and after the move's rewrite, the tests above. Out: the topology lock's own design (its spec carries M2 and M3); copy and restore, which were run clean; the cascade at REPEATABLE READ, which no profile declares.

## Not checked

- The seek's plan on Postgres at 10,000,000 rows with many deleted rows under one directory; its cost is inferred.
- A create that lands under a directory the move or the delete reaches through an earlier pair of the same batch; the seek runs per pair, after that pair, and was argued, not run.
- How often the window opens at the reference rates; it needs a create in a subtree inside the few statements between a stamp's snapshot and its wait.

## As built

- **The delete.** `delete_rows` in `src/vfs/storage/backends/database/trash.py` calls `_left_nothing_live` after `_tombstone_descendants` when `cascade` is set; it runs `live_beneath` over the claimed directories' paths and raises `StaleSnapshot` naming the first live row found.
- **The move.** `_execute_move` in `src/vfs/storage/backends/database/topology.py` runs `live_beneath` over the old path after `_rewrite_descendants` when the source is a directory, and raises `StaleSnapshot` on a find. It now takes `parameter_budget`, which `transfer_rows` passes.
- **The tests.** The pause wraps `_bump_parents` in the test rather than adding a seam to `writes.py`, which the module-size lint holds at its listed length. The lock-wait probe filters `pg_stat_activity` by the test's own schema: unfiltered, a waiter of the other xdist worker released the create early and two cases passed before the fix.
- **Run before the fix:** the probe on Postgres, 28 cases, 12 torn (delete and move, three creates, two isolations), 16 clean; on SQLite, 14 cases, all clean. The twelve race tests failed, and the counted test failed with equal counts at 10 and 10,000 directories (5 and 5). EXECUTED.
- **Run after the fix:** the probe on Postgres, 28 of 28 clean, every delete and move answering `ok`. The twelve race tests passed; with the two source files put back to their committed form they failed again, 12 of 12. The counted test passed. `test_trash.py`, `test_topology.py`, `test_races.py` and `test_writes.py` on SQLite (233 passed after the three pins were moved), the same files with `test_authorized.py` on Postgres (124 passed), `test_conformance.py` on Postgres narrowed to delete, move, cascade and trash (135 passed), and the delete, move and statement-count tests of ten more test files on SQLite (382 passed after the one pin in `test_authorized.py` was moved). `ruff check`, `ruff format --check` and `ty check` on the touched files, and `tests/lint`: clean. EXECUTED.
- **Not run:** the whole suite, `scripts/ci.sh`, the docs check (the docstrings touched are `delete_rows`, `_left_nothing_live` and `_execute_move` in the database backend modules, which the public API export was not checked for), and the whole `test_conformance.py` on Postgres, which ran past an eight-minute timeout and was narrowed instead.

## One line

After a cascade's stamp or a move's rewrite, one seek per chunk of directories finds any live row a concurrent create committed beneath them, and the cascade redrives to carry it, so both engines answer with an untorn tree.
