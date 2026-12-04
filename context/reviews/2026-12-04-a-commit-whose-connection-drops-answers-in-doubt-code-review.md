# Code review of A connection lost during `COMMIT` answers `vfs.unavailable.in_doubt`, retry class `refresh`, and is never redriven

Reviewed by a fresh Opus agent that did not write the change. It was briefed by the coordinating session, and it is not the author. The contract is [the spec](../../agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/spec.md), with [its spec review](../../agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/reviews/2026-12-03-spec-review.md) and [the second read](../../agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/reviews/2026-12-03-spec-review-second-read.md) beside it. The range is `2c385779..3a6ba5a2`, four commits, on branch `a-commit-whose-connection-drops-answers-in-doubt`, cut from `origin/dev` at `bd9bc4d1` and 8 commits ahead of it with none behind. The tree was clean at `3a6ba5a2`. What was run again: `ruff check`, `ruff format --check` and `ty check` over `src/` and `tests/`, each at zero; `tests/storage/database/test_commits.py`, `tests/storage/database/test_dialects.py`, `tests/kernel_store/test_store.py` and `tests/lint/` with the Postgres 19 leg, 220 passed; the 12-target mutant selection unmutated, 247 passed with the Postgres leg; the two landed statement-count pins of `tests/storage/database/test_writes.py`, 2 passed. Scratch probes ran on Postgres 19 (pgvector 0.8.7, database `vfs_doubt`) and on SQLite files, each under its own deadline: real cuts at the commit for nine verbs, certain rollbacks and a real cancellation at `COMMIT`, 32 concurrent appenders with 300+ backends ended at random, cost counts against an export of `src/` at `2c385779`, and 12 mutants. No whole-suite run was made: the coordinator withdrew it mid-review, because the open pull request runs the suite on Python 3.11 to 3.14 and the Postgres legs 15 to 19 in CI. `scripts/ci.sh` and `scripts/docs.sh check` were not run either. The method is one reviewer, lenses in order. The box was 60 minutes, cut by the coordinator to 45 more from the point of the change; every lens below finished inside it. EXECUTED means I ran it; READ means I read the file cited; INFERRED means my reasoning.

## Scope

`d38b85cb` results: a commit that did not answer has its own kind, vfs.unavailable.in_doubt, retry class refresh

`9a7eea22` storage: a connection SQLAlchemy reports lost is vfs.unavailable.backend for every caller of the classifier

`9fc8b602` storage: a mutation whose commit fails without a transient refusal answers vfs.unavailable.in_doubt, once

`3a6ba5a2` agents: the in-doubt commit spec records what was decided in its build and the counts it was built to

The diff touches 16 files, 740 lines added and 33 removed: `src/vfs/results/kinds.py`, `src/vfs/storage/backends/database/{backend,commits,core,dialects}.py`, `documentation/maintainers/cancellation.md`, `tests/storage/database/test_commits.py` (new), `test_dialects.py`, `test_sqlite_vec.py`, `tests/base/test_dispatch.py`, `tests/kernel_store/test_store.py`, `tests/results/test_result_laws.py`, `tests/shell/test_host.py`, `tests/support/database_helpers.py`, `tests/lint/allowlist.py` and the spec. There was no drift.

## Acceptance criteria against evidence

1. Kind, phrase, class, family and exception: met, `tests/results/test_result_laws.py::TestKindContracts::test_in_doubt_is_a_child_of_unavailable_whose_retry_class_is_refresh` (EXECUTED).
2. Flag read without asking the dialect: met, `test_dialects.py::TestDialectPolicy::test_an_invalidated_connection_is_a_disconnect_without_asking_the_dialect`; mutant d01 killed (EXECUTED).
3. Dialect decides when the flag is unset, and an `OSError` is none: met, `::test_the_dialects_verdict_decides_when_the_flag_is_unset`; mutant d02 killed (EXECUTED).
4. A raising check reads as no disconnect: met, landed tests unedited (EXECUTED).
5. The classifier's three answers: met, `::test_the_classifier_answers_each_escaped_failure` (EXECUTED).
6. The vector probe's lost connection is `backend`: met, `test_sqlite_vec.py::TestInstallExtensions::test_a_probe_that_cost_the_connection_is_classified_and_never_read_as_missing` (EXECUTED).
7. Reply lost after the commit: met, `test_commits.py::TestAGuardedCommit::test_a_reply_lost_after_the_commit_is_in_doubt_and_the_change_is_there`; mutants g02, g05 and c01 killed (EXECUTED).
8. Connection lost before the commit: met, `::test_a_connection_lost_before_the_commit_is_in_doubt_and_the_change_is_absent` (EXECUTED).
9. Bare transport error: met, `::test_a_bare_transport_error_at_the_commit_is_in_doubt`; mutant g06 killed (EXECUTED).
10. A failure no policy names: met, `::test_a_commit_failure_no_policy_names_is_in_doubt`; mutant g04 killed (EXECUTED).
11. A transient refusal is redriven and lands once: met for the redrive, `::test_a_transient_refusal_at_the_commit_is_redriven_and_lands_once`; its store clause cannot tell one application from two, see M1 (EXECUTED).
12. A transient code on a lost connection is in doubt: met, `::test_a_transient_code_on_a_lost_connection_is_in_doubt`; mutant g03 killed (EXECUTED).
13. A loss inside the statement is `backend`, after one attempt: met, `::test_a_connection_lost_inside_the_statement_is_backend_unavailable` (EXECUTED).
14. SQLAlchemy's own refusal keeps its kind: met, `::test_an_error_sqlalchemy_raises_itself_keeps_its_classification`; mutants g01 and g07 killed (EXECUTED).
15. A move in doubt after its commit has moved: met, `::test_a_move_in_doubt_after_its_commit_has_moved` (EXECUTED).
16. A relabel chunk in doubt: met, `::test_a_relabel_chunk_in_doubt_fails_the_call_and_the_next_call_settles` (EXECUTED).
17. Connection ended before the commit, both engines: met, `test_commits.py::test_a_connection_ended_before_the_commit_is_in_doubt_and_the_mount_still_serves[sqlite]` and `[postgres]` (EXECUTED).
18. Router rendering: met, `tests/base/test_dispatch.py::test_an_in_doubt_commit_names_its_mount_and_renders_the_refresh_directive` (EXECUTED).
19. Statement pins 8, 8 and 7 unedited: met, the two `test_writes.py::TestWriteMechanics` nodes (EXECUTED).
20. A cancelled write keeps its answers: met, `tests/storage/test_cancelled_call.py` in the 247-pass baseline (EXECUTED).
21. The size baseline: met, `tests/lint/` with `backend.py` lowered to 1,562 (EXECUTED).
22. The hint names no argument: met, `::test_the_in_doubt_hint_tells_every_caller_to_read_first_and_names_no_argument` (EXECUTED).
23. A held advisory rides the answer once: met, `::test_a_held_advisory_rides_an_in_doubt_answer_once` (EXECUTED).
24. A two-mount write in doubt on one mount: met, `test_dispatch.py::test_a_two_mount_write_in_doubt_on_one_mount_keeps_the_other_mounts_row` (EXECUTED).
25. A shell line keeps the fact: met, `tests/shell/test_host.py::test_a_line_whose_write_is_in_doubt_keeps_the_fact` (EXECUTED).
26. The engine code on the answer: not built, and rightly so. The spec gives it to whichever of this unit and unit 179-5 lands second, and 179-5 has not landed (READ).
27. No statistics pass after doubt: met, `::test_an_in_doubt_answer_requests_no_statistics_pass`; mutant b05 killed (EXECUTED).
28. A cancellation passes through the guard: met, `test_commits.py::test_a_cancellation_at_the_commit_passes_through_the_guard[postgres]`. A real cancellation while `COMMIT` was held on Postgres 19 also raised `CancelledError`, with the file absent and the pool clean (EXECUTED).
29. A backend ended inside a statement: met, `test_commits.py::test_a_backend_ended_inside_a_statement_is_backend_unavailable[postgres]` (EXECUTED).
30. The kernel store's lost try: met, `tests/kernel_store/test_store.py::test_a_lost_connection_in_a_store_try_is_backend_unavailable` (EXECUTED).

## Findings, most severe first

M1 (Tests, gap; does not break the promise, see the Verdict). Test 11's store clause cannot go red for a double application, and the spec's As-built line that justifies it states a false EXECUTED fact. The places are `tests/storage/database/test_commits.py:181-185` and the spec's "As built, test 11" line. The defect: the test asserts version 1 and zero version rows after the redrive. But the same create sent twice leaves exactly that: two writes of `content="x"` to `/f.txt` gave `version=1 vrows=0` after each, because a write of unchanged content is a no-op (EXECUTED, `review-doubt-code/same_content.py`). So the As-built claim that "one applied twice is at version 2 with one" holds only for different content, and a call redriven after a landed commit resends the same content. The guarantee itself is pinned elsewhere: test 8 and mutant g05, and the real cuts below, show no double apply. What closes it: stage the transient refusal on an append of `x` to a file holding `a` and assert the body is `ax`; then correct the As-built line.

L1 (Tests, survived mutant g08, minor). The in-doubt detail on the runner's path is not pinned (`src/vfs/storage/backends/database/commits.py:79`). Raising `CommitInDoubt(str(exc))` in place of the driver's text survived all 247 tests (EXECUTED). Test 5 builds `CommitInDoubt` by hand, and tests 7 to 17 never read the message. The fix text for test 7: `assert result.errors[0].message.endswith("write failed at its commit: lost")`.

L2 (Tests, minor). The `storage` fixture of `tests/storage/database/test_commits.py:109-111` never closes the storage it returns. Its neighbours yield and close (`test_edges.py:50-53`, `test_pathterms.py:142`), and `pyproject.toml` treats a connection left open as the failure of the test that left it. The fix text: `async def storage(tmp_path) -> AsyncIterator[DatabaseStorage]: mount = DatabaseStorage(url=_url(tmp_path)); yield mount; await mount.close()`.

L3 (Ownership, misplacement, minor). Test 23 imports the private helpers `_entries` and `_fail_analyze`, with `CROSSING_ROOTS`, from another test module (`tests/storage/database/test_commits.py:30`). The precedent the build cites imports a public constant, `ENGINE_LEGS`. The fix: move the three names into `tests/support/` (beside `commit_worlds.py`) under public names, and import them from there in both files.

L4 (Ownership, size, question). `src/vfs/storage/backends/database/dialects.py` is at 962 lines against the 1,000-line ceiling. The spec's figure for the first-touch branch is stale: that branch now adds 31 lines, not 18 (`origin/first-touch-…`, 971 at its tip). The branch `the-deletes-spec-is-trued-after-the-vid-and-kernel-store-landings` adds 24 more (EXECUTED, `git diff --numstat origin/dev...<branch>`). If those three land before `the-bulk-insert-path-has-a-module-of-its-own` (net −122), the module reaches 1,017 and the third to land fails the lint. Nothing is wrong in this change. The note for whoever lands third: land after the bulk-insert branch, or move a group out of `dialects.py`.

L5 (Contract, wording, minor). The reason the build gives for the `is_disconnect` departure is imprecise (`9a7eea22` message and the spec's "As built, decision 13" line). The dialects' own checks do answer `True` for a raw driver exception: asyncpg's `InterfaceError("connection is closed")` and aiosqlite's `OperationalError("no active connection")`, each unwrapped, changed from `True` to `False` (EXECUTED, `review-doubt-code/disconnect_matrix.py`). No answer changes only because no caller hands the classifier a raw driver exception. Every caller catches `SQLAlchemyError`, `OSError` or `DBAPIError` first (READ, `backend.py:1408`, `:1558`, `engine.py:252`, `:283`, `kernel_store/store.py:602`, `:671`, `:709`, `:728`). The fix text for the As-built line: "No answer changes, because every caller of the classifier hands it a SQLAlchemy error, an `OSError` or one of the two signals, never a raw driver exception."

## Lenses

### Contract

Every decision was read against the code at `3a6ba5a2`. The guard's text is the spec's text (decision 1). The catch is `DBAPIError` and `OSError` only (decisions 2 and 4). `CommitInDoubt(Exception)` carries `context` and is raised `from` the cause (decision 5). The kind's place, string, contract and hint match decisions 6, 7 and 26 word for word. The answer is `retryable=False`, with no path, no data and no row (decisions 8 and 9). The classifier owns both branches, each runner keeps one arm, and `ensure_ready`'s arm is untouched (decision 10). `is_disconnect` reads the flag first (decision 13). The seams are named and placed as decided (decision 15), and no analysis follows doubt (decision 17). `engine.py`, `src/vfs/shell/` and `src/vfs/kernel_store/` are not edited. The `ErrorKind` docstring and the cancellation page carry the spec's exact sentences (decision 25). Each commit message's claims were checked: the 1,565 to 1,562 drop, the unedited pins, the size entry, and "no path, no data and no row" (EXECUTED in the cuts below).

The build's departures were judged. Test 11 is wrong in its reason (M1). The `is_disconnect` departure is right in effect, and its stated reason is reworded in L5. Test 23's import works but belongs in `tests/support/` (L3). Leaving test 26 unbuilt is right, and the spec already says so. The spec's description of the flaky shell test names the wrong deadline (see Disposition).

Close-out: every decision and every commit message was read; nothing was left unread.

### Scale

The guard adds no statement, and the failure path is one exception object whatever the batch size. A 10,000-entry write cut at each point answered one error and no row on both engines (EXECUTED, below). Cost was counted against the base export, per call, on a fresh storage with the statistics pass off. On SQLite, statements / checkouts / commits were: create 11/1/1, overwrite 11/1/1, edit 10/1/1, a 200-entry write 15/1/1, a 10,000-entry write 40/1/1, read 2/1/0, ls 3/1/0, grep 5/1/0. On Postgres 19: 10/1/1, 8/1/1, 7/1/1, 14/1/1, 38/1/1, 1/1/0, 2/1/0, 4/1/0. Every figure was identical before and after (EXECUTED, `review-doubt-code/counts.py`, `counts_base.json` and `counts_tip.json`). No lock is added or held longer, and no read path is edited.

Close-out: clean. Only Postgres 19 and SQLite were exercised; Postgres 15 to 18 are CI's.

### Tests

Of the seven named mutants, all were killed (EXECUTED, `mutants.log` and `mutants2.log`):

- g01, the guard catches `BaseException`: killed by test 14.
- g02, the guard re-raises as retryable: killed by tests 7 and 18.
- c01, `with_retry` restarts on `CommitInDoubt`: killed by tests 7 and 18.
- g05, the after-commit seam moved before the commit: killed by test 7.
- b05, the statistics pass requested in a `finally`: killed by test 27.
- d01, `is_disconnect` ignoring the flag: killed by test 13.
- d02, `is_disconnect` ignoring the dialect: killed by the landed `test_a_disconnect_classifies_backend_unavailable`.

Five more ran before the run was cut to the named set. g03, g04, g06 and g07 were killed, and g08 survived (L1). Each mutated file was restored from its scratch copy, and its sha256 matched `HEAD`. Test 11's store clause is vacuous (M1).

Close-out: the selection covered every new test node. Mutants c02 to c07, d03, d04 and b01 to b04 were written and not run, because the coordinator limited the run.

### Ownership

Layer map: `vfs.results.kinds` on rung 3; `vfs.storage.backends.database.backend`, `.commits`, `.core` and `.dialects` on rung 7, unit `vfs.storage.backends`; the added imports (`commits` from `backend` and `core`, `dialects` and `seams` from `commits`) stay inside that unit; ladder unchanged.

Size: `src/vfs/results/kinds.py` 331 to 345, `backend.py` 1,565 to 1,562, `commits.py` 0 to 79, `core.py` 311 to 315, `dialects.py` 940 to 962; allowlist changed: `src/vfs/storage/backends/database/backend.py` lowered from 1,565 to 1,562.

One classifier now answers every failure that leaves the retry, and the two duplicated `StaleSnapshot` arms are gone. `is_disconnect` has one owner beside `is_retryable`. `commits.py` follows the module layout: a docstring, imports, a `TYPE_CHECKING` block, two banners, and no helpers. Comments are two lines at most and cite no spec. No `assert` was added to `src/`, and all imports are at the top.

Close-out: L3 and L4. Nothing else is misplaced.

### Adversarial

The real cuts ran on Postgres 19 for create, overwrite, edit, append, delete, move, mkdir, restore and a 10,000-entry write (EXECUTED, `review-doubt-code/cuts.py`, `cuts_pg.log`). Three cuts each:

- idle: `pg_terminate_backend` at `mutate:before-commit`.
- in flight: `COMMIT` held by a deferred constraint trigger waiting on an advisory lock, its backend ended once `pg_blocking_pids` showed the wait.
- reply lost: a TCP proxy let `COMMIT` reach the server and dropped its `CommandComplete`, closing the client socket.

All 27 runs answered exactly one `vfs.unavailable.in_doubt` with `retryable=False`. Each entered the guard once and called the commit once, with no row returned. Every idle and in-flight run left the change absent. Every reply-lost run left it once:

- create v1;
- overwrite v2 with 1 version row;
- edit `foo!` at v2;
- append `ab` at v2;
- delete tombstoned at v2;
- move with the source absent and the destination at v2;
- mkdir present at v1;
- restore live at v3;
- 10,000 of 10,000 rows.

After every run the pool had 0 checked out, no backend was idle in a transaction, no advisory lock or lease was held, and the next read and write succeeded.

On SQLite files the same nine verbs ran with three cuts: the driver connection closed at `mutate:before-commit`, a lost-connection error staged after the commit, and an `OSError` staged after the commit (`cuts_sqlite.log`). All answered one in-doubt error, `retryable=False`, after one guard entry. The change was absent on the close and present once on the staged cuts. The pool settled to 0 once the background statistics pass ended, and the next calls succeeded. On the 10,000-entry batch a background statistics pass sometimes lost the write lock to the batch, and its warning rode the in-doubt answer as decision 9 intends. That is the tree's behaviour, seen the same way on a successful batch.

The failures at `COMMIT` that are certainly a rollback ran on Postgres 19 (`certain.py`):

- A deferred `40001` raised once was redriven: 2 commit calls, success, version 1.
- A deferred `40P01` raised once: the same.
- `40001` raised at every commit exhausted the retry: 4 commit calls, a retryable `vfs.conflict`, the file absent.
- A deferred `23505`: one call, in doubt, the file absent (the accepted false doubt of decision 2).
- A real cancellation while `COMMIT` was held: `CancelledError` raised, the file absent, the pool clean.

The storm ran 32 appenders, 25 calls each, against 323 backends ended at random (`storm.py`, `storm_tip.log`). No call reached its 60-second deadline. The answers were 496 successes, 271 `backend` retryable, 19 `vfs.unavailable` retryable, and 14 in doubt with `retryable=False`. No token landed twice, none landed under a refusal, and none landed from an in-doubt call. Nothing answered `internal`. The pool, transactions and advisory locks were clean afterwards. The 19 plain `unavailable` answers are asyncpg's "another operation is in progress", raised inside a statement on a connection SQLAlchemy did not flag. On the base the same storm gave 0 in-doubt answers and 267 plain `unavailable` (`storm_base.log`). The garbage collector's warnings about connections never checked back in appear on both trees (26 base, 38 tip, in proportion to kills); they are the tree's.

The classifier's reach was traced. Its callers are the two runners, first touch, install extensions and the kernel store (READ). None hands it a `StaleSnapshot` or a `CommitInDoubt`, and none hands it a raw driver exception (L5). So the only changed answer is decision 14's: an invalidated wrapper that the dialect does not recognise. The one landed assertion on that input is updated.

Close-out: clean apart from the findings. The whole suite on SQLite and on Postgres was not run here (withdrawn); CI runs it on the open pull request.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, with no run folder. The blocks read in `ATTACK-CLASSES.md` were "Feature abuse and data leakage" and "Business logic".

The boundaries: the driver's error text reaching the caller in the in-doubt detail; a caller acting on `retryable` after a commit that landed (business logic, a double application); and a batch's size against the failure path.

The records:

- `rejected`, data leakage: the detail is `str(driver_origin(exc))`, the same text `classify_failure` already shows for the same error. It names no path, grant or row. asyncpg's message for the deferred `23505` carried the exception class and message, with no key values (EXECUTED).
- `rejected`, double application: no in-doubt answer was retryable across 27 real Postgres cuts, 27 SQLite cuts and 14 storm answers, and nothing in `src/vfs` resends a call on `retryable` (READ, a grep for `.retryable`).
- `rejected`, resource exhaustion: one error per mount whatever the batch size (EXECUTED).

## Standards checks

- Tests first: not reproduced.
- The constitution: Article 2 (no blind retry) is served by the kind and `retryable=False`. The primitives are not touched.
- The production posture: both engines are served, no statement is added, no statement grows with the batch, and no cap is declared (EXECUTED counts).
- The patterns standard: the classified `Result` for failures, seams for faults, and count-based pins are each used as named. No pin reads a clock; test 29 polls a server state under its timeout mark, as the spec decided.
- Tooling: `ruff check`, `ruff format --check` and `ty` at zero (EXECUTED). `assert` narrows only, in tests only. Imports are at the top, and no spec or decision number appears in code.

## Disposition

- M1: fixed in `11580bc8`. Test 11 appends `x` to a file holding `a` and asserts the body `ax`, version 2 and one version row; staging the refusal at `mutate:after-commit` read `axx` and failed it; the spec's test 11 line and its As-built line are corrected.
- L1: fixed in `11580bc8`. Test 7 asserts the message ends with "write failed at its commit: lost".
- L2: fixed in `11580bc8`. The `storage` fixture of `tests/storage/database/test_commits.py` yields its storage and closes it.
- L3: fixed in `11580bc8`. `CROSSING_ROOTS`, `plan_shaped_entries` and `fail_analyze` live in `tests/support/statistics_store.py`, and both test files import them from there.
- L4: noted: the bulk-insert move lands first and frees 122 lines.
- L5: fixed in `11580bc8`. The spec's As-built line for decision 13 carries the replacement text.

Owed to a spec of its own (the tree's, not this change's): `tests/shell/test_host.py::test_two_opens_of_one_version_share_one_body_past_the_budget` runs a shell loop of 200,000 `read` builtins with 8 host reads in 7.6 to 9.4 seconds alone at load average 8.7 on 4 cores (EXECUTED, on the base export, whose `src/` and `tests/shell/` equal `origin/dev`). Its governing limit is the line's 30-second `DEADLINE_SECONDS` in `src/vfs/shell/host.py`, not the 10-second `WALL_TIME_BUDGET` of `src/vfs/deadline.py` that the build named. Shrinking `WALL_TIME_BUDGET` to 1 ms left the test passing, and shrinking `DEADLINE_SECONDS` to 2 s ended the line with `vfs.timeout` and empty output. So it fails when a loaded machine slows it about threefold, on `origin/dev` as on this branch, and the fix is the shape of `3e5d2f7b`: a smaller loop that still crosses the budget.

The flaky shell test: fixed on the deletes branch in `f70e2976`, where the test reads 200 lines of 1,000 bytes; no spec of its own is owed.

## Verdict

Lands: nothing High stands, and M1 is a vacuous test clause whose guarantee (applied once or not at all, never redriven after the commit was sent) is evidenced by test 8, by the killed mutants and by 54 real cuts and a 323-kill storm with no double apply and no retryable in-doubt answer. M1 and L1 to L5 are listed with their fixes and do not hold the landing.
