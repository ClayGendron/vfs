# The stored session closes what its reviews left

A draft, written on 2026-12-15 from the findings the code reviews of the stored session made and its build did not act on. It was checked against the work branch `a-session-is-stored-under-its-owner-and-remembers-what-it-read` at `4263287c`, which is 116 commits ahead of `dev` at `c279eb26`. It is not reviewed, and nothing is built. It rests on [the stored session](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md) and its nine part specs.

## The outcome wanted

Every behaviour the stored session's specs name is held by a test that can fail. Each place where the build answers differently from its spec is either changed to the spec or written into the spec. The four questions a review raised about what a rewind with files should do are ruled on, and the rewind does what the ruling says.

## Builds on

- [The stored session](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md), parts 2 to 10, built on the work branch named above and not yet on `dev`. Every path and line below is as that branch holds it at `4263287c`, unless a line says the review read it at an earlier commit.

## What the code does today

Each fact is a finding of the review of one part. A finding marked "run" was reproduced by a script of that review; one marked "read" was not.

The rewind with files (part 10):

- **F1. A sweep is asked of the policies differently from how it is sent.** The delete of a directory the session restored is shown to a policy as one path with `cascade=True` and no vid. It is sent as the named paths with their vids (`src/vfs/rewind.py`, `_questions` and `_Walk`). Run.
- **F2. A member taken away is treated unlike a member written.** A member of a directory the session restored, which another caller then moved out or deleted, does not block: the rewind deletes the directory and the other caller's file stays where they put it. A member another caller wrote blocks `not_empty`. The spec rules on neither. Run.
- **F3. A rewind can reverse another caller's delete of a directory.** A directory the session deleted, which another caller restored, changed and deleted again, is restored with that caller's changes. A directory has no version, so it is judged by its path and whether it is live. Run.
- **F4. The rights proof judges the mount as it stands.** A right missing at a path that exists only after an earlier step is found during the walk, as a refusal that is undone, not before it as a block. An exception that is not a refusal, raised during the walk or during the undo, leaves the steps sent and no report. Read.
- **F5. Each body a rewind puts back is read twice.** A batch of writes first reads its sizes, to cut the batch by `REWIND_BODY_BYTES` (`src/vfs/rewind.py:81`). A storage verifies a body whatever columns are asked (`tests/support/history_contract.py`, `test_read_version_confirms_integrity_faults_without_leaking_bytes`), so the size read fetches every body. Counted: a rewind of 10,000 files sends 1,617 statements on SQLite.
- **F6. A report of `left` after an earlier try carries errors and no rows.** The report after a walk undone part way gives a row for each entry left; the report that names what an earlier try put back does not.
- **F7. A stranger's file inside a directory the plan moves into a restored directory is found by the walk, not the plan.** The step is refused and the walk undone. Run.
- **F8. A deleted row in front is lifted only when an earlier rewind of the same session left it.** Any other deleted row in front of an entry to restore is `path_taken`, the session's own included, when the session deleted it by hand after a rewind.

The record of a session's changes (part 9):

- **F9. `mkedge` at the storage with one triple twice records the call's own insert as what stood before** (`src/vfs/storage/backends/database/edges.py:207`). The kernel refuses such a call, so only a direct storage caller reaches it. Run. The matching guard in `rmedge` has no test.
- **F10. Two guards of the kernel store's one-shot read have no test:** the cap on its wait for a busy SQLite file, and the filter of pool keywords (`src/vfs/kernel_store/store.py`, `query_once`). Each mutant passed every test.
- **F11. The two protocol members differ from the spec's sketch.** `session_changes` answers `ChangePage | ResultError` and `end_session_changes` answers a mapping of life to error (`src/vfs/storage/protocol.py`). The spec's sketch has them raise.
- **F12. A store failure that arrives after the deadline is answered as "did not answer in time; call again"** (`src/vfs/base.py:4732`). A closed store is then answered as one to try again. Read.
- **F13. `query_once` takes the path with no deadline for any `StaticPool`** (`src/vfs/kernel_store/store.py:306`). A store in a file that names that pool class would be read with no deadline. Read.
- **F14. `accept_body` with a filing takes no point and no confirm when its first read answers unchanged or refused.** The spec says every change through a session does. Nothing commits on that path. Read.
- **F15. The ending of a session's record skips, without a word, a storage that declares the trait and lacks the member** (`src/vfs/base.py`, `_end_session_changes`). Read.

The fork, the turns and the shell state (parts 6 to 8):

- **F16. Four tests explain a statement the test typed, not the one the code sends:** `tests/kernel_store/test_turns.py` (the state read), `tests/kernel_store/test_rewind.py` (the delete of stamps), `tests/kernel_store/test_forks.py` (`test_a_chunk_of_stamps_visits_its_rows_alone`). A change to the real statement would fail none of them.
- **F17. Five guards of the fork have no test:** that step 6 passes the making's time, `last_used_at` at the opening, a held name refused before any lock, the `ORDER BY` under the `LIMIT` of `copy_turns`, and the Postgres case of a making cancelled at its commit. `tests/kernel_store/test_forks.py` holds an `assert not writing.done()` after one `asyncio.sleep(0)` that cannot fail.
- **F18. A stored shell state is not fully checked when it is read back** (`src/vfs/turns.py:89-102`). A relative `cwd`, a `cwd` with a NUL, a 3,000-byte `cwd`, and variables named as the host's own (`TMPDIR`, `PWD`) are accepted. Only a direct write to the database reaches it. Run, at part 6's commit.
- **F19. `export IFS=x` is carried to the next line and changes its word splitting.** A shell does not take `IFS` from its environment. Run.
- **F20. The sync `Session` is built the same way in two places** (`src/vfs/sync.py:321`, `src/vfs/sync_session.py:199`).

The stamps, the saved output, the folder and the session row (parts 2 to 5):

- **F21. A read masked for rights leaves a null stamp over a valid one.** The session's next write is then sent with no vid and can land over another caller's change, when the right was taken away and given back in between. Part 5's spec records the case as found in the build and accepted. Run.
- **F22. `chmod` and `restore` through a session leave a stamp of the new version of a file the session was never shown.** By part 5's decision 9. Run.
- **F23. A keyed change sent through a guarded handle and sent again through a handle with `write_guard=False` is refused `vfs.invalid`.** Part 5's decision 7 says any handle of the session. Run.
- **F24. Three mutants of the stamps pass every test:** the order in which the stamp steps are registered, `restore` and `accept_body` sent around the guard, and which of an in-flight row and a buffered row of one path wins.
- **F25. Spec-named tests that were not written.** Part 2: the Postgres-leg tests that read `pg_locks`, of the expiry, the reclaim and the races of a removal. Part 4: a cancel during the save, the save spending none of the line's budgets, a background job past the reply, `exec` with no session, a member added to an audience, the sixteen-MiB line, and the Postgres leg. Part 5: three Postgres-leg tests of two flushes of one stamp.
- **F26. The marker's own `tail -n R <path>` is itself cut and saved again when the rest is past the cap.** One 108,894-character output left three files. Run, at part 4's commit.
- **F27. `grep` on a root that keeps session folders sends eight statements where it sent seven.** Part 3's spec says `grep` is unchanged; the count pin in `tests/storage/database/test_reads.py` was moved.

The pages:

- **F28. The kernel store's maintainers page** leaves `insert_new_rows` out of its table of statements for many rows, and does not describe `commit(repeatable=True)` or `BehindKind.account`. The `destroy` docstring in `src/vfs/base.py` still names jobs past `job_lifetime`. `documentation/reference/python-api/steps.md` says `Mutation` covers 17 verbs where `policies.md` says 16.

## The problem

None of these loses data on a path the specs promise, and each was judged Low by its review, F21 excepted, which its spec accepted. Together they are the distance between what the ten specs say and what the branch does. Left in review records they would be lost, since a review record is not read again. F1 to F4 are questions of behaviour that the build answered by default and no ruling covers.

## Decisions

1. **F1: a sweep is asked as it is sent.** The question for a restored directory's delete names the paths and vids the walk will send. Reason: a policy typed for `DeleteStep` must see the call that is made.
2. **F5: a storage reads sizes alone.** `read_versions` asked for `size_bytes` alone answers from the version rows and fetches no body. The pinned contract is narrowed to say a body is verified when it is read. Reason: the rewind is per batch, 100 a night, and the second fetch doubles its bytes.
3. **F6: the report of an earlier try's `left` gives a row for each entry,** as the report of an undone walk does.
4. **F9: `mkedge` and `rmedge` at the storage take each triple once,** refusing a repeat as the kernel does, each with a test.
5. **F10, F16, F17, F24, F25: each guard named gets the test that fails without it,** and each plan test explains the statement the code sends, captured from the call.
6. **F11: the spec's sketch is amended to the answers built.** Reason: the build's answers carry which life failed; a raise cannot.
7. **F12: a failure that is not the deadline is answered as itself.** The kernel keeps the store's error and rewords only a cut by the deadline.
8. **F13: the path with no deadline is taken by the store's own mark of a store in memory,** not by its pool class.
9. **F15: a storage that declares the trait and lacks the member is refused at mount,** not skipped at the ending.
10. **F18: a state read back is checked as a state written is:** `validate_path` on `cwd`, and the host's own names dropped.
11. **F19: `IFS` is not carried between lines.**
12. **F20: the sync handle is built by one function.**
13. **F28: the pages are corrected.**

## Left as it is

- F7. The walk's refusal and undo answer it correctly; a plan-time check would cost a listing of every directory the plan moves.
- F14. Nothing commits on that path, so no row is filed and no point is needed. The spec's sentence is amended to say so.
- F27. The eighth statement is a path-ranged read that returns no row on a root with no kept-out folder. Part 3's spec is amended to say `grep` sends one more statement there.

## Tests

Each decision names its test in the file of the module it changes, written before the code and seen failing. Decision 2 carries a count: a rewind of 10,000 files sends fewer statements than today's 1,617 on SQLite, and no body is fetched by the size read. Decisions 4, 7, 8 and 9 each run on the Postgres legs.

## Scope

In: `src/vfs/rewind.py`, `src/vfs/storage/backends/database/version_reads.py`, `src/vfs/storage/backends/database/edges.py`, `src/vfs/kernel_store/store.py`, `src/vfs/base.py`, `src/vfs/turns.py`, `src/vfs/shell/host.py`, `src/vfs/sync.py`, `src/vfs/sync_session.py`, their tests, and the pages F28 names. Out: any change to what a stamp means, which is the choices below.

## Not checked

- No finding was reproduced again at `4263287c`. Each is as its review ran or read it at its part's commit, and lines have moved since.
- The review of part 3 left four findings that are not restated here, because its record was not kept: surviving mutants, and three Low findings.
- No decision was costed against the reference deployment beyond decision 2.

## Choices to confirm

- **F2. Should a member another caller took out of a restored directory block the rewind?** Taken: no, as built. The member is where the other caller put it, and the rewind touches nothing of theirs. The other side: block `not_empty`, for symmetry with a member written.
- **F3. Should a directory another caller restored, changed and deleted again be restored by the rewind?** Taken: yes, as built, since a directory has no version to tell the two states apart. The other side needs a version or a mark on a directory's row.
- **F4. Should a right missing at a path an earlier step makes be a block before any step?** Taken: no, as built; the walk's refusal is undone. The other side is a proof that models the plan's steps.
- **F8. Should the rewind lift the session's own deleted rows that no rewind left?** Taken: no, as built.
- **F21. Should a read that answers `not_found` keep a valid stamp?** Taken: no, as part 5 decided. The other side needs the kernel to tell the guard, out of the caller's sight, that an answer was a mask.
- **F22. Should `chmod` and `restore` leave the stamp as it was?** Taken: no, as part 5's decision 9 has it.
- **F23. Should a handle with `write_guard=False` look up a keyed change's request id?** Taken: no; part 5's decision 7 is amended to say a resend goes through a handle of the same guard.
- **F26. Should a read of a saved file through the marker's own command be returned whole?** Taken: no, as built; the spec's first outcome is amended to say the rest is read in pieces.

## One line

Each finding the reviews of the stored session left is fixed with a test, written into its spec, or put to a ruling.
