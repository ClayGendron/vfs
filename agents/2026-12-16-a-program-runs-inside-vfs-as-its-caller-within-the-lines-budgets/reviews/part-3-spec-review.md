# Spec review: a program reads the caller's files, and each file call is a verb judged as the caller

Round 1 of at most 2, 2026-12-22, by a fresh reading that had no part in the text. The text read is [part 3](../part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) as rewritten that day, over the tree at `spec-5-side-specs`. It was judged against [the plan](../plan.md), [part 2](../part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md), and [part 4](../part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md), [part 5](../part-5-a-run-is-bounded-by-the-lines-budgets.md) and [part 6](../part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md) as they stood that morning. No summary, reasoning or expected verdict was offered. This file replaces the review of the text of 2026-12-16, which git holds; its findings were not read. The box was 45 minutes and every step was reached inside it.

What was run, on wasiverse 0.1.0, SQLite, Linux x86_64 and Python 3.13, outside the repository: the part's second probe again, whose output was the same line for line; its sketch of the provider under `python3`, `node`, `perl`, `sqlite3`, `rg`, `sed`, `du` and `sha256sum` over files of 3 to 11 MB; a file changed, deleted, revoked and lowered to `list` between two windows; the same change through a session, followed by the session's own write; listings of `/trash` with files deleted below folders; a page with no name and a cursor; paths that are not normal; steps and rows of the call log for ten calls, with and without a session; and the import ladder of `tests/lint` over the module's imports. Labels: EXECUTED means it was run for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Is anything stated about 0.1.0's provider protocol, or about what programs ask, false?** Nothing stated is false. The protocol's names, the choice by `read_at`, the read-only refusals, the errno table and the names refused before the provider all held (READ, `python/wasiverse/_handle_mount.py`, `_types.py`; EXECUTED). One rule is left out and matters: a page with no names ends the listing, cursor or not (READ, `crates/wasiverse-wasi-p1/src/state.rs:205-211`; EXECUTED, a third page was never asked for). It binds any page the provider filters (M2). The item under Not checked about short reads can be closed: `node`, `perl`, `sed`, `rg`, `sqlite3` and `sha256sum` each read on past the end of a window with a right answer (EXECUTED).
2. **Can a program learn of anything its caller could not learn by the verbs?** No path was found. A held window answered after a revoke, as the Security section says; the next fetch was refused, and a deleted file and a revoked one gave the same `vfs.not_found`, so the same `ESTALE` (EXECUTED). A file lowered to `list` gave `EACCES`, which its caller's `read` gives too. A path climbing out of a hidden name and one climbing out of an absent name were both `ENOENT` (EXECUTED). A name below a hidden file and one below an absent name were both `ENOENT` (EXECUTED). The converse fails in one place: a listing of `/trash` tells a program something untrue (M2).
3. **Is every refusal mapped to one thing the program sees?** Every kind has one errno, and the count of 25 and 6 is right against `src/vfs/result_errors.py`. Two answers that are not refusals are left to the build: a listing that succeeds and is cut short (L1), and a body whose size is not given (L2).
4. **Does a read cost in proportion to what it returns?** A read from start to end does, but for the engine's cost of deep text, which the text names with its future direction. A directory does. A program that stats every name costs two verb calls a name, which is stated and settled. A read that does not run forward does not: 41 windows of 1 MiB for the 31 rows of one indexed query of a SQLite file, and one window for each 64 KiB of a file read backward (EXECUTED, M3).
5. **Does every file call take its step and its row exactly once?** Yes. Reads, stats and listings, of present, absent, refused and reserved paths, each gave one step and one row, the same with a session and without. A path the path rule refuses gave no step and one row in both (EXECUTED). `/dev` costs two of each, as stated.

## Decisions, one line each

- 1, by handle at `/`: holds.
- 2, the module and its constructor: holds, but for the router of later windows (H1) and the module's rung (M1).
- 3, `caller_mount`: holds.
- 4, awaited in place: holds (EXECUTED).
- 5, one step and one row: holds (EXECUTED).
- 6, the guard's stamp: does not hold after `ESTALE` (H1).
- 7, two counts: holds; its figure is out of step with part 5 (L6).
- 8, at most one verb call: false for a path below a device (L4), and it must give way to M2.
- 9, an open reads the first window: holds; the size not given (L2) and a directory's time (L3) are left open.
- 10, `folder_only`: holds.
- 11, a window at the offset asked: right for a forward read alone (M3).
- 12, pinned to the open's version: holds (EXECUTED for a rewrite, a delete and a revoke).
- 13, 1 MiB and four windows: holds; nothing else is remembered.
- 14, a page of a listing: does not hold at `/trash` (M2); a cut listing is not decided (L1).
- 15, `stat_path`: holds.
- 16, `OpenHandle`: `read_to` has no user (L5).
- 17 and 18, `close` and `readlink`: hold.
- 19, the errno table: holds.
- 20, the errno alone: holds (EXECUTED).
- 21, `evidence`: holds.
- 22, an `Errno` is returned and never raised: holds (READ).
- 23, paths: holds; what an unopenable name does to a walk is not said (L7).
- 24, no links: holds.
- 25, the reserved names: states the fault of M2 and leaves it.
- 26 and 27, bodies and sizes: hold.
- 28, plain functions: holds.

## Acceptance criteria, countable as written

Every test names a file and a function, and each asserts a count, an errno, a digest or a status; none reads a clock. `test_a_file_changed_between_windows_answers_estale` should gain the session's stamp (H1). `test_the_roots_reserved_names_answer_as_the_verbs_do` would pin the fault of M2 as written. `test_a_seek_reads_one_window_there` should gain a read backward (M3). No test names the import ladder (M1); `tests/lint` holds it already.

## The diagram and the scope

- The diagram: none. The template of `agents/` asks for none, so this is a note.
- The scope: one landing, one module and two test files, green at its end once M1 is answered.
- Dependencies: part 2, being built; spec 5 on `spec-5-side-specs`. Part 4 replaces the tests this part writes for the write half, and says so.

## Scale and the production posture

- Windows are bounded at 4 MiB a run, handles by part 5's 1,024, and evidence by 100. No statement grows with input: each verb takes one path.
- No size or count is a cap by design. The cost of deep text is named honestly, and its arithmetic is right (READ, `src/vfs/storage/backends/database/slices.py`).
- No lock and no transaction is held across a file call.
- The missing row of the Cost table is the read that does not run forward (M3).

## Constitution and AGENTS.md checks

- Article 1: the part composes the Namespace, the Entry and the Mount and adds no sixth thing. A path in a program is the vfs path.
- Article 1.3 says that a null field is never the truth of an attribute. A `size_bytes` that is null becomes 0. For a `stat` that is forced by the protocol. For an open that holds a body it hides the body (L2).
- No numpy, no kernel in Python, imports at the top, no `assert` as a check.
- The layering in `tests/lint/test_code_shape.py` is broken as written (M1).

## Premortem

1. A caller's work was overwritten after a program was told `ESTALE`, and the session's guard had let it through. This is H1.
2. A walk of `/` by `du` or a script failed on every file system with a deleted file, or read the wrong deleted file. This is M2.
3. A query of a stored SQLite file of 1 GB moved gigabytes from the database and met the count of verb calls. This is M3.

## Findings, most severe first

### High

**H1. After `ESTALE`, the session's guard lets the caller overwrite the version nobody was shown** ([decisions 6 and 12](../part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)). The guard leaves a stamp for every `read` that answers a row (`src/vfs/session_guard.py:288-305`, `:666-675`). A later window that finds a new version is thrown away, and its stamp stays, at the new `vid`. EXECUTED: a program opened a file of 3 MiB through a session, another caller rewrote it, and the next window answered `ESTALE`; the session then wrote the file, and the write landed over the other caller's text. With no second window the same write was refused `vfs.conflict.changed`. So the read that detects the change is what disarms the guard, for any file over 1 MiB. Part 4's decision 26 does not close it, since the later write is the session's own and carries no `vid`.

Fix text, run as given here: the write was then refused `vfs.conflict.changed`, and both reads were still rows of the session and its turn (EXECUTED).

- Decision 2, the constructor: "`CallerFiles(router: Router, authority: Authority, *, charge: Callable[[], Errno | None], windows: Router | None = None)`. `windows` is what every fetch of decision 11 calls `read` on, and is `router` where it is `None`. Part 6 hands the file system itself there when `router` is a session's guard."
- Decision 6, in place of its first two sentences: "Through a session the `read` of an open is the guard's and leaves its stamp, at the version the program is shown. A later window is the file system's own `read`, in the same context, so it has its step and its row under the session and leaves no stamp. Reason: a window that finds another version is refused to the program, and a stamp of it would let the session overwrite a version nobody was shown."
- Tests: "`test_a_later_window_leaves_no_stamp`: through a session, a file rewritten between two windows answers `ESTALE`, the stamp still names the version opened, and the session's own write is refused `vfs.conflict.changed`."
- Part 6's decision 8 then makes `CallerFiles(router, who, windows=<the file system>, ...)`.

### Medium

**M1. `caller_files.py` cannot import what it names from the rung part 2 gives `vfs.programs`.** Part 2 puts the package on the rung of `vfs.results`. This part takes `Router`, `RefusalLog`, `LINE_FACTS` and `is_stat_miss` from `vfs.shell`, eleven rungs above, and an import under `TYPE_CHECKING` is judged too. EXECUTED on the ladder's own function: three faults, for `vfs.shell.host_components`, `vfs.shell.invocation` and `vfs.results.kinds`. The scope does not list the lint file, so the build would settle the layer in silence. What closes it: the sentence below, which gave no fault when run.

Fix text, in Scope: "`tests/lint/test_code_shape.py`, where `vfs.programs.caller_files` joins the rung of `vfs.caller_rights` in `LAYERS`, above `vfs.shell`, whose router and refusal log it uses, and below the catalogue and the file system."

**M2. A listing of `/trash` gives a program names that are wrong, and one of them can open another file** ([decisions 14 and 25](../part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)). `ls /trash` answers rows at every depth, and the last name of each is handed on as if it stood in `/trash`. EXECUTED: with `/top.txt` and `/work/top.txt` both deleted, a script that listed `/trash` got `top.txt` twice and read the first file's text both times, with no error. `du -s /trash` stopped at the first name that was not there, exit 1, with no total; so would any walk from `/` that stats names, once one file has been deleted below a folder. The deployment has about 450,000 deleted rows standing. The verbs already serve the way down: `/trash/work` is a directory to `stat` and to `ls` (EXECUTED). What closes it: a rule for a row that is no child of the folder listed, and a test of it.

Fix text, for decision 14, in place of "Each row becomes the last name of its path with `"dir"` or `"file"`" and of "Nothing of a page is kept": "Each row becomes the first name of its path below the folder listed, with `"dir"` where the path goes deeper than that name or the row is a directory, and `"file"` otherwise. Only `/trash` lists rows deeper than its children. A name equal to the one before it is left out, and the first name of a page is compared with that of the cursor, so nothing of a page is kept. Where that leaves a page with no name and a cursor, the provider asks for the next page, with a charge of its own, until there is a name or no cursor, since wasiverse ends a listing at a page with no names (`crates/wasiverse-wasi-p1/src/state.rs:205-211`)." Decision 8's sentence then names a second exception, a page of `/trash`. Decision 25 becomes: "A listing of `/trash` names each deleted entry's first folder as a directory, so a walk reaches every deleted file by its whole trash path." Test: "`test_a_listing_of_the_trash_is_a_tree`: 600 files deleted below one folder and two of one name in different places; each name once, every listed name answers `stat`, and the calls are counted." Run so, 602 deleted files were three names, a walk found all 602, and `du` gave its total (EXECUTED).

**M3. A read that does not run forward fetches 1 MiB for each few kilobytes, and the Cost table does not say so** ([decision 11](../part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)). A window starts at the offset asked, so a step backward by any amount is always outside it. EXECUTED: 3.4 MB read backward 64 KiB at a time cost 53 `read` calls, where forward it costs 4. An indexed query of a 10.8 MB SQLite file that answered 31 rows cost 41 `read` calls and as many MiB for 83 file calls. On SQLite each of those loads the whole body inside the engine. `sqlite3` is one of the nine programs, and a query is its ordinary use. Two things close it. First, start each window on a multiple of its size: the backward read fell from 53 calls to 11 with one window a handle, and forward reads kept their count (EXECUTED). Second, say the cost that is left, since aligning did not lower the count of a query, 44 calls against 41.

Fix text, for decision 11: "Otherwise one `read` with `range=(offset - offset % WINDOW_BYTES, WINDOW_BYTES)` replaces the window. Reason: a window that starts at the offset asked never holds the bytes before it, so a file read backward would fetch 1 MiB for each step." For the Cost table: "| A file read at scattered places, as `sqlite3` reads a database | per place outside the held window | one `read` of 1 MiB for a page of 4 KiB; 31 rows by an index cost about 40 `read` calls and 40 MiB (EXECUTED); on SQLite each loads the whole body. Part 5's count and deadline end it. The direction is a window that starts small after a jump and grows while the program reads on |". Test: "`test_a_file_read_backward_reads_each_window_a_bounded_number_of_times`: 3 MiB, 65,536 bytes a call, at most two `read` calls for each window."

### Low

**L1. A listing that succeeds and was cut short is not decided.** `ls` can answer its rows with a `vfs.budget_exhausted.truncated` warning and no `next_after`, when its time runs out while it skips a covered mount (READ, `src/vfs/cursor.py:204-212`). The program would take the listing as whole. Fix text, for decision 14: "A page with a `vfs.budget_exhausted.truncated` fact and no `next_after` answers `EIO`, and the fact is kept as evidence. Reason: a program cannot see a warning, and would take the listing as whole."

**L2. A file whose size is not given reads as empty.** `size_bytes or 0` makes the size 0, and decision 11 then answers `b""` at offset 0 although the window holds the body. `/dev/null` is the only such row vfs itself serves, and it gives 0 to `read` (EXECUTED); the shell allows for another storage's (`src/vfs/shell/scripts.py:153`). Fix text, for decision 9: "Where `size_bytes` is `None` and the row has a body, the size is the end of the window if the window is shorter than `WINDOW_BYTES`, and otherwise the open answers `EIO`."

**L3. An open folder has two times.** An open without `folder_only` gives `Stat("dir")`, time 0, while `stat_path` gives the folder's own, so `os.fstat` and `os.stat` of one folder differ. Fix text, for decision 9: "Its time is 0, since the refusal carries none, so `fstat` of a folder opened this way differs from `stat` of its path. A program that opens a folder to list it sends `folder_only` and gets the real time."

**L4. The second verb call of an open is not for `/dev` and `/mcp` alone.** `/dev/null/x` is refused `vfs.wrong_kind` with no kind named (EXECUTED), so decision 9 asks `stat` for it too. Fix text, for decision 8: "but for an open refused `vfs.wrong_kind` with no kind named, which makes two: `/dev`, `/mcp` and a path below a device."

**L5. `read_to` is written, kept and tested for nobody.** Part 4 as rewritten says "part 3's `read_to` is not used" (its decision 13). Fix text: remove `read_to` from decisions 6 and 16 and from Scope, and remove `test_read_to_is_the_end_of_what_was_handed_without_a_gap`.

**L6. The figure for `awk` is not the one part 5 sets.** Part 5 hands `max_file_calls` 160,000, not wasiverse's 10,000. Fix text, for decision 7: "At part 5's 160,000, `awk` ends in a file of about 156 MiB."

**L7. One name a program cannot open stops some programs for the whole folder.** `du` of a folder that holds `10:30.log` exited 1 and printed no total (EXECUTED). Every file system has such a name, the shell word `/bin/:`, so `du -s /` fails everywhere. `rg` went on and exited 2; Python met `EINVAL` at that name alone. Fix text, for decision 23: "A program that stops at its first error stops there: `du` of a folder that holds such a name gives no total, and `/bin` holds one, `:`. Part 6's page says so."

## Checked and found clean

- The four seams with part 5 agree: `charge` and its `EDQUOT`, `hold_bytes` as part 4's addition, the count of open files, and about 5 MiB of windows a run. The seams with part 6 agree: `caller_mount`, `evidence`, `sort_readdir` left off.
- Every errno the table names is one of wasiverse's 23 (EXECUTED).
- A paged `ls` of 3,000 names of which two are visible gave both on one page, with no empty page (EXECUTED).
- A text window whose edge falls inside a character, and a change of version, read as stated (EXECUTED, the second probe again).
- Two spellings of one accented name both open the file and have two inode numbers (EXECUTED). A note: a program that compares inodes takes them for two files.
- A revoke to `list` between windows is `EACCES` and not `ESTALE`. Both are refusals the caller's own `read` would give. A note.
- Runs of pandas and `rg` keep refusals of paths no caller stores, three for each pandas run. Decision 21 says so. A note for part 6, whose `Run` shows them.
- The rulings on the shared `/bin`, one step for each file call and the fork for each run were not reopened.
- Not reached: Postgres, macOS and Windows. The engine's reads of deep text were read, not measured.

## Disposition

Answered on 2026-12-22 in the text of part 3. "The third probe" is [windows, the trash and the session's stamp after the first review](../probes/release-0.1.0/windows_the_trash_and_the_sessions_stamp_after_the_first_review.py) ([output](../probes/release-0.1.0/windows_the_trash_and_the_sessions_stamp_after_the_first_review.txt)).

- H1: taken. Decision 2 has `windows`, decision 6 the rule and its reason, and `test_a_later_window_leaves_no_stamp` and `test_a_later_window_is_asked_of_windows` hold it. Run both ways by the third probe. Part 6's decision 8 must hand the file system over as `windows`, and part 4's fetch of a whole body uses it too.
- M1: taken as given, in Scope.
- M2: taken, with one rule changed. Leaving out a name equal to the one before it still gives a name twice, since `/trash/src-old` and `/trash/src.txt` stand between `/trash/src` and `/trash/src/old.py`. Decision 14 carries in the cursor the names given that begin the last one. It also skips to the end of a folder's rows, so a folder of many deleted files is one page. Run by the third probe.
- M3: taken as given: decision 11, the Cost row with the third probe's count of 44, and the test.
- L1: taken as given, decision 14, with a test.
- L2: taken, decision 9, with a test. A bytes file with no size answers `EIO` too, since its open holds no body to measure.
- L3: taken as given, decision 9.
- L4: taken as given, decision 8.
- L5: taken. `read_to` and its test are gone.
- L6: taken, decision 7. The measured file calls for each MiB are stated beside it: 16 for most programs, 1,024 for `awk` and `sed`.
- L7: taken as given, decision 23. Run by the third probe.

## Round 2

2026-12-22, the last round. The amended text of part 3 was read again beside its third probe, whose script and output were READ and not run again. What was run for this round: the third probe's own provider over a `/trash` of 148 rows made at random from names that begin one another, at 1, 2, 3, 7 and 256 names a page; a deleted file and a deleted folder of one path; a second file system mounted at `/data`; and part 4's prototype of its write half and guard, over a file changed since the session last read it. The other parts were read as they stood in the working tree, where part 4 is still being changed.

- H1: closed. Decisions 2 and 6 and two tests carry the rule, and part 6 hands over `windows`. One consequence falls on part 4, below.
- M1: closed. Part 5 and part 6 name rungs of their own above it.
- M2: closed, by the new rule. The rule given in round 1 was wrong: it gave a name twice where `src-old` stands between `src` and what is below `src`. The names carried are enough, because in the order of paths every row between two rows of one first name begins with that name. At every page size each of 12 names came once and none was missing (EXECUTED). A mounted file system's deleted files came as one folder, `data`, and the walk went down it (EXECUTED). A cursor with a NUL passed through wasiverse (READ, the third probe: Python's listing of two pages).
- M3: closed. The start of a window, the Cost row and the test are there, and the figures agree with the third probe.
- L1, L2, L3, L4: closed.
- L5: closed. `read_to` is in no decision, test or scope.
- L6, L7: closed.

### New findings

**High**: none. **Medium**: none against part 3.

**L8. A deleted file that shares its path with a deleted folder's is out of a walk's reach, not out of reach** ([decision 25](../part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)). With `/z` and `/z/y.txt` both deleted, `stat` and `read` of `/trash/z/y.txt` answered (EXECUTED). It is a write-in and needs no round. Fix text: "One kind is out of a walk's reach: where a deleted file and a deleted folder had one path, `/trash` names the file, and what was deleted below the folder answers only by its whole trash path."

### A seam for part 4

**With `windows`, an edit in place through a session is refused though the program read the current body.** It would be a Medium of part 4, and no sentence of part 3 has to change for it. Part 4's fetch of a whole body (its decision 7) is read past the guard, so it leaves no stamp, and its decision 26 refuses a given `vid` that is not the stamp's. EXECUTED with part 4's prototype: the session read a file, another caller changed it, and a program opened it `r+`, read the new body and wrote it back. The close answered `ESTALE`, and so did the same program run again, since nothing it does moves the stamp. With one plain `open(path).read()` before it, the write landed. `sqlite3` opens its file to write in this way (INFERRED). H1's reason does not hold for a body the program was given whole.

Fix text, for part 4's decision 7: "The first window of a fetch made for a read is the `router`'s `read`, so through a session it leaves its stamp, and the version it answers is the one the handle and its guard are held to from then on, in place of the one the open's `stat` saw. The handle's size becomes that version's. Every later window is read on `windows` and must be of that version. A fetch made only for a write in the middle or `set_size` shows the program nothing, so all its windows are read on `windows`, at the version the `stat` saw." Test, for part 4: "`test_an_edit_in_place_through_a_session_of_a_file_changed_since_it_was_read`: opened `r+`, read, written and closed; it lands, and one guard's `read` is counted."

Disposition of round 2, on 2026-12-22: L8's sentence was written into decision 25, and the seam was handed to part 4's amendment.

## Verdict

**Fit to build.** 2026-12-22, on the text as amended in the working tree. Round 1 stood at "Not yet: H1, M1, M2 and M3", and each is closed. Nothing High or Medium stands against part 3. L8 is a write-in, and the seam is part 4's to answer.
