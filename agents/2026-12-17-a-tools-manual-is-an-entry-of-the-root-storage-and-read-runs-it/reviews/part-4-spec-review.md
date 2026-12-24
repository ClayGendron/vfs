# Spec review: `/bin` is a directory of the root storage, and `exec` runs an entry by its mark

The review was made on 2026-12-17 by a reader that did not write the part. The time box was 25 minutes, and it ran out with every section below written; the restated-test list was sampled, not walked file by file. Reviewed: [the part](../part-4-bin-is-a-directory-of-the-root-storage-and-exec-runs-an-entry-by-its-mark.md) at `60c6901e`, against [the spec](../spec.md)'s fourteen rulings, [the plan](../plan.md), part 2 as its lane `build/R2` holds it uncommitted, and part 3 as its lane `build/R3` holds it uncommitted, with the tree of `60c6901e` as the built tree.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

- 1, the start before the first call that can see `/bin`: holds against the spec's decision 9 in its rule; its failure path couples every unscoped read to a write's success (finding 1). READ.
- 2, only what differs is written: holds; the four fields it compares are the four part 3's `stored_tools` answers (part 3 decision 11). It says nothing of a path where a directory or an unmarked script the system wrote stands (finding 1). READ.
- 3, what an entry holds: holds; `shipped_catalogue` is `functools.cache`d at `src/vfs/catalogue.py:260`, so the hashes are once an interpreter as claimed. READ.
- 4, no start removes: holds the spec's decision 10. READ.
- 5, a read-only root is not written: holds against the map's promise; its meeting with decisions 7 and 8 is unstated (findings 3 and 4). READ.
- 6, many starts settle in the storage: holds on part 3's decision 13 and the race probe; the start's wait behind another writer is not costed (finding 5). READ.
- 7, `add_tool` stays plain: holds. READ.
- 8, `remove_tool` awaited, to the trash: holds part 3's decision 14; the refusal path raises `ConnectionError` for what is no connection failure, and a read-only root can never remove (finding 4). READ.
- 9, a tool removed elsewhere answers 127 at `exec`: holds, but a line in the same process still runs it (finding 3). INFERRED.
- 10, selection by the mark: holds part 3's mark and cap; `exec /bin` moves from the built `vfs.unsupported` "is a directory" (`src/vfs/base.py:3980-3982`) to `vfs.wrong_kind`, which the restated tests must carry. READ.
- 11, 126 and `vfs.unsupported`: holds the spec's decision 11; `ErrorKind.unsupported` exists (`src/vfs/result_errors.py:137`). READ.
- 12, the `PATH` lookup meets the same selection: the lookup's `exec_takes_input` is not carried (finding 2), and its reason "one selection by whichever route" does not hold for a word in the machine's tables (finding 3). READ.
- 13, a typed word reads no entry: holds part 2's one `rungs_at`. READ.
- 14 to 17, every read is the storage's, one index, edges at a file, `/bin` no view: hold the spec's decisions 2 and 7 and part 3's cap. READ.
- 18, a root that keeps no tool entries has no `/bin`: a side taken, consistent with itself; its effect on the suite's doubles is listed in part (finding 6). READ.
- 19 and 20, the suite: hold, with no switch, which keeps decision 2's "no treatment a file lacks". READ.

## Against parts 2 and 3 as their lanes hold them

- Part 2's lane removes `held_seams` from `src/vfs/tool_edges.py` (`git diff` in `build/R2`); part 4's Scope still names "`held_seams` for shipped words" to change (finding 7). EXECUTED.
- Part 3's lane declares `SupportsToolEntries` with `keep_tools` alone so far (`src/vfs/storage/protocol.py` in `build/R3`); `stored_tools`, `write_tools` and `ToolText` are named by its part file (decisions 9 to 12) and not yet in its tree. Part 4 is checked against the part file's names, which match. EXECUTED.
- Part 3's decision 2 clears the mark on a move and decision 14 keeps it through delete and restore; part 4's decision 8 and test `test_remove_tool_moves_the_entry_to_the_trash` rest on the second, and nothing in part 4 moves a marked row. READ.

## Scale and the production posture

- Per verb call: a call that can see `/bin` after its start costs one comparison in memory; `exec` at `/bin/<name>` adds one point read of the mark, bounded by the count of `exec` calls. Affordable. INFERRED.
- Per process start: one statement a budget slice, 112 paths in one; a fresh database writes 112 entries once. Affordable. READ.
- Per index visit: about 112 entries and the host's tools beside 10,000,000 files. Affordable. READ.
- Per lock: the start's write is costed as what others wait behind, not as what it waits behind. On a SQLite file a fresh process's start waits for the one writer lock, which a 10,000-file batch holds for its length, and every call of that process that can see `/bin`, `ls /` and every `PATH` lookup among them, waits on the start (finding 5). On Postgres, starts that write at a rollout bump the one `/bin` directory row through `parents=True`, so they serialise on it, one commit each; bounded and once a process. INFERRED.
- Per batch: no batch writes beneath `/bin`. READ.
- Both engines: nothing in the part needs a fact one engine lacks; `stored_tools` is chunked by `membership_budget`. READ.

## Security

- The mark is set by the system's `write_tools` alone, cleared by any move, and the cap holds every caller at `read` beneath `/bin`, so no caller can plant a script a typed word runs. READ.
- Decision 2 marks and overwrites any unmarked row at a catalogue path. A stored script the system wrote at `/bin/<name>` that a later version registers as a tool is overwritten silently, its text kept only as a version; benign, since only the system wrote either, and listed under finding 1. INFERRED.
- No other path to a marked row or to the start's write by a caller was found. INFERRED.

## Green under the coverage gate

- `exec_takes_input`'s `/bin` branch (`src/vfs/base.py:3848-3859`) and `answer_bin_takes_stdin` are neither removed nor restated; with `bin` out of the views the branch is dead and fails the 100% gate (finding 2). READ.
- `ManualVectors` keeps coverage through the restated `/mcp` vector tests (decision 15), so it is not left uncovered between parts 4 and 5. READ.

## Premortem

Six months on, the failure most likely to have happened: a host's Postgres role was read-mostly, or the system once wrote a directory at a name a later release registers as a tool; every process's start failed at its write, and since decision 1 answers every waiting call with the start's error and tries again on the next, `ls /`, every unscoped `glob`, `grep` and `search`, and every line's lookup of a word on `PATH` failed in every process until an operator found the row. A read had come to depend on a write succeeding. The second most likely: a line typed `shout` in a process whose peer had called `remove_tool("shout")` kept running it while `ls /bin` and `exec /bin/shout` said it was gone, and an operator who removed a dangerous tool believed it gone.

## Findings, most severe first

1. **High. A failed start fails every call that can see `/bin`, for as long as the failure lasts.** Decision 1 answers each waiting call with the start's errors and starts again at the next call; decision 2 writes over whatever stands at a catalogue path. Where the failure persists, a directory the system made at `/bin/<name>` (the write answers wrong kind), a database role or a replica that refuses writes, or a storage error at the write alone, `ls /`, `tree /`, unscoped `glob`, `grep` and `search`, every verb beneath `/bin` and every `PATH` lookup fail in every process, every call. This makes a read wait on and fail with a write, which `AGENTS.md`'s "A read never waits on a writer" refuses. What would satisfy: a start whose write fails logs one `WARNING` and lets its waiting calls be answered from what is stored, as decision 5 already does for a read-only root, with the next catalogue change or a bounded later call trying again; and decision 2 says what it does at a catalogue path where a directory or an unmarked script stands (skip with a warning, or write over). The text can answer it.
2. **Medium. `exec_takes_input` is not carried.** The line's lookup asks `exec_takes_input` before starting a word found on `PATH` (`src/vfs/shell/host_components.py:457`); its `/bin` branch dispatches on `view_name(full) == "bin"` to `answer_bin_takes_stdin` (`src/vfs/base.py:3848-3859`). With `bin` out of the views (decision 17) the branch is dead, which the coverage gate refuses, and every `/bin` path answers `True`, so a host tool reached by `PATH` in a pipeline gathers standard input it never reads. What would satisfy: decision 10's selection applied in `exec_takes_input` (a marked entry by its function's schema, an unmarked one as a script), `answer_bin_takes_stdin` restated or removed in Scope, and `tests/base/test_exec.py:260` named among the restated tests. The text can answer it.
3. **Medium. A line and `exec` answer differently for the same tool, against decision 12's reason.** By decision 13 a word in the machine's tables runs with no entry read; by decision 9 `exec /bin/shout` answers 127 after a peer's `remove_tool`; by decision 5 a tool added on a read-only root is never written, so `exec` answers 127 while a line runs it; by decision 18 `exec /bin/grep` answers 126 while a line runs `grep`. Decision 12's "one selection for a tool, by whichever route it is reached" is therefore not true of host tools a line holds in its tables. What would satisfy: the part states these cases, under decisions 9, 12 and 18 and in the how-to page, or a line's host words are taken from the stored entries; the first is the smaller change and keeps decision 13. The text can answer it; reading the entries for a line would be a new side and is the author's to take.
4. **Medium. `remove_tool` on a read-only root, and its error class.** Decision 5 makes a root whose map refuses `write` at `/bin` unwritten by the start; decision 8 has `remove_tool` delete as the system and, on any refusal but `not_found`, raise `ConnectionError` and keep the catalogue. On such a root `remove_tool` can never succeed, and a refusal by the map is reported as a connection failure. What would satisfy: on a root decision 5 leaves unwritten, `remove_tool` swaps the catalogue alone, as decision 8 already does under decision 18; and a refusal raises an exception that names it as a refusal (the class the built `add_tool` raises for a refused name, or a `vfs` error type), with `ConnectionError` kept for a transport failure. The text can answer it.
5. **Medium. The start's own wait is not costed on a SQLite file.** The cost table costs the start as a lock others queue behind. On a SQLite file the start waits for the one writer lock, which a 10,000-file batch holds for minutes, and every call of a fresh process that can see `/bin` waits on the start. What would satisfy: the cost row states it, and the remedy of finding 1 (calls answered from what is stored when the start cannot finish within the caller's deadline) bounds it; Postgres's serialisation of starts on the `/bin` directory row is stated beside it. The text can answer it.
6. **Low. The restated tests over the suite's doubles are listed in part.** Decision 18 makes `add_tool` raise and `exec` beneath `/bin` answer 126 on every double; the restated list names `tests/base/test_tools.py:514` and `:811` but not the other files that build a double beside a tool or a `/bin` path, `tests/test_sync.py`, `tests/base/test_saved_output.py` and `tests/mcp_servers/test_reply.py` among them (`grep` of `add_tool` and the doubles, EXECUTED). What would satisfy: the list says that every test over a double that adds a tool or reaches `/bin` is restated over `InMemoryStorage`, and decision 20's count is joined by a count of these. The text can answer it.
7. **Low. Scope names `held_seams`, which part 2 removes.** Part 2's lane deletes `held_seams` from `src/vfs/tool_edges.py`. What would satisfy: Scope drops it. The text can answer it.
8. **Low. The probe's "file that shares no word" shares two.** "What the code does today" says `/notes/zebra.md` shares no word with "count the lines of a file"; the probe wrote it as "the quantum zebra counts lines" (`probes/what_the_built_tree_answers_for_a_tool_that_the_rulings_reverse.py:95`), which shares "lines" and the stem of "count". What would satisfy: the claim restated, and `test_ls_tree_glob_grep_and_search_reach_bin_as_the_storage` written with a file that truly shares no word. The text can answer it.

## Checked and found clean

- Decisions 2, 3 and 10 against part 3's `stored_tools` fields, mark and cap. READ.
- The rights joint: a caller's rung at `/bin/<name>` is path-only, so moving rows from `/.vfs/bin` changes no rung (plan's joints, part 2's `rungs_at`). READ.
- `vfs.unsupported` exists and carries ENOTSUP's meaning. READ.
- No decision cites a spec number in what it asks to put in code; no new dependency; nothing grows with the corpus. READ.

## Not checked

- Part 3's `stored_tools` and `write_tools` are not yet in its lane's tree, so their statement counts were not run.
- Each restated test file was not opened; the list was sampled by `grep`.
- Whether `ExecRunner` reaches the kernel's `exec` in a pipeline stage and through `xargs` was not traced, as the part also says.

## Disposition

Answered on 2026-12-17 in the part's section "Answers to the review of 2026-12-17", all eight findings in the text and none by a ruling. 1: decision 1 bounds a call's wait on the start at one second and answers from what is stored when the start is slow or fails, with one warning and a retry after sixty seconds or a new catalogue; decision 2 writes over an unmarked file and skips a directory at a tool's path; choices 6 and 7. 2: decision 12 carries `exec_takes_input` and `answer_bin_takes_stdin` to the mark's selection, with a new test and `tests/base/test_exec.py:260` restated. 3: decision 13 lists where a line and `exec` differ, the how-to states it, a test pins it; choice 9. 4: `remove_tool` swaps the catalogue alone on a read-only root and raises `ValueError` for a refusal, `ConnectionError` for a storage failure; choice 8. 5: two cost rows, the start's own wait on both engines and a failed start. 6: the restated list names every file over a double and the build counts them. 7: Scope drops `held_seams`. 8: the claim is restated and the test's file shares no word.

## Verdict

Not yet: finding 1 makes every unscoped read depend on a write succeeding, and findings 2 to 5 leave the line's lookup, a read-only root's removal and the start's own wait unstated; all eight can be answered in the text, with no ruling needed.
