# The stored session closes what its reviews left

A draft, written on 2026-12-15 from the findings the code reviews of the stored session, of each part and of the whole branch, made and its build did not act on. It was checked against the work branch `a-session-is-stored-under-its-owner-and-remembers-what-it-read` at `4263287c`, which is 116 commits ahead of `dev` at `c279eb26`. It is not reviewed, and nothing is built. It rests on [the stored session](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md) and its nine part specs.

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
- **F20. A handle of a removed session, used after the name is made again, files its next change under its old turn number in the new session's record.** The handle keeps the turn it was in; the record's row then names a turn the new session never opened. Read, by the security review of the whole branch.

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

The structure, from the structural review of the whole branch at `604e5945`:

- **F29. The kernel store takes two decisions by the dialect's name.** `stamp_bytes` in `src/vfs/kernel_store/stamps.py` picks `length(cast(path, LargeBinary))` or `octet_length` by `store.dialect_name`, where the profile's `stored_length` holds that fact. `locking` in `src/vfs/kernel_store/sessions.py` returns early unless the name is `postgresql`, under a `# pragma: no cover`; `select(...).with_for_update(read=True, key_share=True)` compiles to a plain `SELECT` on SQLite, so the branch is not needed. Run for the second, read for the first. The third such site, the upsert, is fixed.
- **F30. The kernel-only storage members take a path as `str`.** `session_folder_life`, `make_session_folder`, `delete_session_folder`, `purge_session_folder` and `find_entries` in `src/vfs/storage/protocol.py` take strings, and the backend brands them itself with `Path._brand` at three sites. The protocol's docstring now names the exception; the paths are still not minted once where they are built. Read.
- **F31. The folder lifecycle is methods of the kernel class.** About 170 lines of `src/vfs/base.py` make, end and purge a session's folder and end its record (`_folder_stands`, `_standing_life`, `_end_path`, `_purge_path`, `_end_session_folders`, `_end_folders_once`, `_end_owner_directory`, `_end_session_changes`). `src/vfs/rewind.py` shows the other shape: a module beneath the kernel that takes a small dataclass of what it needs. Read.
- **F32. The session tests each rebuild the same world.** A byte-identical seeded `fs` fixture stands in three files of `tests/base/`, the `session` fixture in six files, a `rival` helper in four and a `record()` helper in three, two of which read `storage._host.tables.session_changes` directly. `tests/base/test_session_rewind_files.py` defines a class `Sent` beside the `Sent` of `tests/support/kernel_store.py`. Run, by a count.
- **F33. Smaller points of layout.** `_page_cut` in `src/vfs/session_records.py` reads a plain integer key with the audience-name parser. The private functions of `src/vfs/rewind.py` sit under its concern banners, not under one trailing banner. `REWIND_UNDOES` and `rewind_undoes` live in `src/vfs/storage/session_changes.py` and no storage module reads them. `records_changes(s) and isinstance(s, SupportsSessionChanges)` is written in `src/vfs/base.py` and in `src/vfs/rewind.py`. `members_statement` and `subtree_members_statement` end with the same lateral-or-plain-join tail. `raise session_error(failure.error, op=...) from failure` under `except KernelStoreUnavailable` is written eleven times. `keeps_folders: bool` is threaded through seventeen signatures of the database backend. `SESSION_STAMP_BYTES * 3 // 4` in `src/vfs/kernel_store/stamps.py` is unnamed, and two tests that patch `SESSION_STAMP_BYTES` hold it inline. Read.
- **F34. A rewind refused for a right or by a policy raises `WriteConflictError` from the handle,** the error of a change that met another caller's. Read, by the security review of the whole branch.

The correctness review of the whole branch at `4263287c`. Its two High findings and two of its Medium findings were fixed on the branch; these are what it left:

- **F35. A rewind is blocked by a directory the session itself made and deleted.** The walk moves an entry back one hop at a time, and a hop through a directory the session made and deleted in the removed turns needs that directory, which the plan treats as finished. Three scripts of one session alone, each refused `no_parent`: `mkdir /build`, write `/build/out.md`, move it to `/out.md`, delete `/build`; `mkdir /stage`, move `/a.md` to `/stage/a.md`, move it to `/b.md`, delete `/stage`; and the fuzz seeds 19, 153 and 261. Part 10's outcome says a rewind puts back every file where nobody else changed it, and here nobody else did. The code follows part 10's decisions 4 and 6 as written. Run, on both engines. A replay of the fuzz over seeds 0 to 899 after the last fixes ends in no wrong state and no raise, and serves every rewind it served before; seeds 354 and 571 are still refused at the same rewinds, now as `not_empty` on a directory the session made, where before they were refused `not_there` and `no_parent`.
- **F36. A second life of a session id is handed the first life's kept answer for a request key.** `request_id_of` in `src/vfs/storage/request_keys.py` adds the session's folder, which names the session and not its life, and `remove_session` removes no kept answer. A session writes `/k.md` with the key `K7`, is removed, another caller writes `/k.md`, the session is made again and writes with `K7` and the same arguments: it is answered `updated`, marked `vfs.replayed`, and nothing was written. Part 3's decision 18 says a keyed resend is answered only inside its session, and part 2's decision 8 that a name made again is a new session. It needs a host that uses a session id again and takes its keys from counters, inside the hours a kept answer lives. Run, on both engines.
- **F37. The words of `path_taken` are false when the holder is the session's own file.** A restore with `to` in the removed turns, with the session's own new file at the earlier path, blocks `path_taken`, whose words say the path holds something the session did not put there. Part 10's spec gives those words. Run.
- **F38. `sed -i` through a handle whose turn a rewind removed says the file does not exist.** The refusal is `vfs.not_found`, "the turn this handle is in was removed by a rewind", and the shell prints "couldn't open file /a.md: No such file or directory". Run, on both engines.
- **F39. An entry restored alone out of a set whose root was deleted before the cut is not put back in that set.** The rewind deletes it as the root of a set of its own, so a later restore of the directory does not bring it. Read, when the fix for the member restored alone was written.
- **F40. Three reads of the kernel store name pairs in one `IN` list of up to 16,350 pairs:** `src/vfs/kernel_store/sessions.py` at two sites and `src/vfs/kernel_store/turns.py` at one. Postgres refused such a list past about 7,000 pairs, `stack depth limit exceeded` under the default `max_stack_depth`. Their callers pass at most one flush of `FLUSH_ROWS`, 1,024 rows, so none is reached today. Run for the limit, read for the three sites.
- **F41. One half of a guard of the record has no test.** `if result.success and notes:` in `recorded`, `src/vfs/storage/backends/database/session_changes.py`: with `result.success` removed every test passes, since a refusal rolls its transaction back. Likely an equivalent mutant.
- **F42. A batch move sends about 11 statements a file,** with or without a session: 1,116 for 100 files and 4,416 for 400. A rewind's moves back inherit it. Each statement is bounded. Not of this branch. Run.
- **F43. A change through a session is refused `vfs.unavailable` in a burst.** On Postgres, 40 changes at once through 10 sessions: 4 missed the 0.1 second `CONFIRM_DEADLINE` and were refused as retryable; outside a session all were served. Declared by part 9's decision 8, and the how-to page now says to send such a change again. Run.

## The problem

None of these loses data on a path the specs promise. Each finding of a part's review was judged Low by its review, F21 excepted, which its spec accepted. F35 and F36 were judged Medium by the review of the whole branch: F35 refuses a rewind that should be served, and F36 reports a write that was not made, to a host that uses a session id again. Together they are the distance between what the ten specs say and what the branch does. Left in review records they would be lost, since a review record is not read again. F1 to F4 are questions of behaviour that the build answered by default and no ruling covers.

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
12. **F20: a handle is tied to the life it was made for.** A handle whose session was removed and made again is refused as removed, by the life it carries, before it files anything. Reason: a record's row must name a turn its session opened.
13. **F28: the pages are corrected.**
14. **F29: both decisions are read off the profile.** `stamp_bytes` uses the profile's stored length, the early return in `locking` and its pragma are removed, and `dialect_name` goes when it has no reader.
15. **F30: a folder's path is minted once, where it is built.** `session_temp_path` and the owner-directory helper answer a `Path`, the five members take a `Path`, and the docstring of `Path._brand` names that one site.
16. **F31: the folder lifecycle and the record's ending move to one module beside `src/vfs/rewind.py`,** a class that takes the store, the root storage and the door to a storage call. No behaviour changes.
17. **F32: one `tests/base/conftest.py` holds the seeded `fs` and `session` fixtures, and one helper in `tests/support/` reads the record's rows.** The second `Sent` is renamed.
18. **F33: each point is fixed where it stands,** except `keeps_folders`, which becomes a field of the host object the functions already take.
19. **F34: a rewind's refusal for a right or by a policy raises the error of a refused call,** not of a conflict.
20. **F35: a chain's moves are folded into one step.** An entry made in the removed turns is deleted where it stands. An entry that stood before the cut is moved once, from where it stands to the path of its oldest row. No hop then needs a directory that will not stand after the rewind. Part 10's decisions 4 and 6 are amended. Reason: the part's own outcome.
21. **F36: a kept answer is of one life.** The owner form of a request id carries the session's life in place of its folder name. Reason: part 2's decision 8, a name made again is a new session.
22. **F37: the words of `path_taken` say only that the earlier path is held,** and part 10's table of words is amended.
23. **F38: the shell prints the refusal's own words** where a file's write is refused for a reason that is not of the file.
24. **F40: each of the three reads names one session's rows in a plain list,** as the write of stamps now does, with a test of 10,000 on the Postgres leg where a caller can reach that size.

## Left as it is

- F7. The walk's refusal and undo answer it correctly; a plan-time check would cost a listing of every directory the plan moves.
- F14. Nothing commits on that path, so no row is filed and no point is needed. The spec's sentence is amended to say so.
- F27. The eighth statement is a path-ranged read that returns no row on a root with no kept-out folder. Part 3's spec is amended to say `grep` sends one more statement there.
- F39. A verb cannot put a row into another row's delete set, and the entry is in the trash either way, as it was at the cut.
- F41. The refusal's rollback holds what the missing half would.
- F42. It is the move's own cost, and the work of another spec.
- F43. Declared retryable; the deadline is one try by part 9's decision 8.

## Tests

Each decision names its test in the file of the module it changes, written before the code and seen failing. Decision 2 carries a count: a rewind of 10,000 files sends fewer statements than today's 1,617 on SQLite, and no body is fetched by the size read. Decisions 4, 7, 8 and 9 each run on the Postgres legs. Decisions 14 to 18 change no behaviour: the tests that stand hold them, and decision 16 is one commit that moves code and changes no test.

## Scope

In: `src/vfs/rewind.py`, `src/vfs/storage/backends/database/version_reads.py`, `src/vfs/storage/backends/database/edges.py`, `src/vfs/kernel_store/store.py`, `src/vfs/base.py`, `src/vfs/turns.py`, `src/vfs/shell/host.py`, `src/vfs/sync.py`, `src/vfs/sync_session.py`, `src/vfs/kernel_store/stamps.py`, `src/vfs/kernel_store/sessions.py`, `src/vfs/storage/protocol.py`, `src/vfs/session_folders.py`, `src/vfs/session_records.py`, a new module for the folder lifecycle, `src/vfs/storage/request_keys.py`, `src/vfs/kernel_store/turns.py`, their tests, `tests/base/conftest.py`, `tests/support/`, and the pages F28 names. Out: any change to what a stamp means, which is the choices below.

## Not checked

- No finding of a part's review was reproduced again at `4263287c`. Each is as its review ran or read it at its part's commit, and lines have moved since. The findings of the three reviews of the whole branch were run at `4263287c` or `604e5945`.
- Seven schemas named `vfs_t_*`, holding kernel-store tables alone, stand in the test database `vfs_test` of the machine the branch was built on. No probe of the last review made them. Whether a test's teardown leaks a schema when its run is killed was not checked.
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
- **F35. Should a rewind move an entry back in one step, past a directory the session made and deleted?** Taken: yes, decision 20. The other side is to keep the hop-by-hop walk and say in part 10 that such a rewind is blocked.
- **F36. Should a session made again under a removed session's name be answered a kept answer of the first?** Taken: no, decision 21. The other side is to drop a session's kept answers when it is removed, which needs the kept answer to name its session.

## One line

Each finding the reviews of the stored session left is fixed with a test, written into its spec, or put to a ruling.
