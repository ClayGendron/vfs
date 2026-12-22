# Spec review: a program writes the caller's files, and a write is refused if the file changed since the program read it

Round 1 of at most 2, 2026-12-22, by a fresh reading that had no part in the text. The text read is [part 4](../part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md) in the working tree, not yet committed, judged against [the plan](../plan.md) and the texts of the same day of parts [3](../part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md), [5](../part-5-a-run-is-bounded-by-the-lines-budgets.md) and [6](../part-6-exec-of-a-wasiverse-word-runs-it-as-the-caller-and-a-line-can-type-the-word.md). The tree was read at `d1594fb9`. No summary, reasoning or expected verdict was offered. This file replaces the review of the text of 2026-12-16, which git holds and which was not read. The box was 45 minutes and every step was reached inside it. The probes, run outside the repository on SQLite in memory and wasiverse 0.1.0 at `08726512`, were these: the saved prototype's provider called directly, for an append by a lone caller, two versions behind one handle, a directory rename and a file moved over one the run made; the same provider with its one comparison of record and guard switched off, as the decisions read; Python, `awk`, Perl and `node` writing to `/dev/null` and Python appending to a file it had read; six programs over a provider that refuses writes past a byte count; and the verbs themselves with a vid, with `absent`, at a missing parent, and appending text to bytes and bytes to text. Labels: EXECUTED means it was run for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Is anything stated about what programs send, or when a write reaches the provider, false?** No. The saved outputs show what the section says, and the wasiverse source agrees (READ, `python/wasiverse/_handle_mount.py`, `_types.py`). A handle provider gets no write of 0 bytes at an open, so the plan's remark on it holds for a path provider only (READ). Two facts are missing: `sqlite3` opens a database `rw` for a plain `select` (EXECUTED, H4), and Perl exits 0 after a refused write and then closes with `commit` true (EXECUTED, H3).
2. **Can a program do what its caller could not, or erase another caller's change?** Rights: no path was found, since every change is a public verb as the caller. Another's change: yes, on the append path. A program that read a file, appends to it and then cuts it, or opens it again with `'w'` while the append is open, erases a change made in between, as the decisions are written (EXECUTED, H2). One handle can also show bytes of two versions, and the mixture can be saved (EXECUTED, M4). Rename over a file, truncate, a file made and removed in one run, and a cancelled or stopped run hold (READ; the saved prototype).
3. **Is the guard decided for every case, and does a rewind put back everything?** Not for a file the run itself appended to: a lone program is refused its own next save (EXECUTED, H1). Not for `absent` through a session, where two decisions disagree (EXECUTED, M3). The rewind holds for every kind of change the prototype made (READ, its saved output), with no gap found.
4. **Is every refusal mapped to one thing, and is a failed save always visible to the caller of `exec`?** No. A write refused `EFBIG` is followed by a commit of the part that was held, and neither `evidence` nor Perl's status says so (EXECUTED, H3). A rename into a missing folder is mapped to `ESTALE` (EXECUTED, M1).
5. **Does a write cost in proportion, and is a lock or a transaction held?** No lock or transaction is held across a file call or a run (READ). A write costs what the text says. A read through a handle opened `rw` does not: it costs the whole file (H4).
6. **Do the changes to existing code keep every caller's behaviour?** Yes. The keywords are new, keyword-only and `None` by default. The one place that builds a guard is `src/vfs/base.py:1322`, and the drift test that must change is named (READ, `tests/test_params.py:211-220`). The test's comparison with `AsyncSession` must also leave the new names out, which the text's "one more assertion" covers.

## Decisions, one line each

- 1, one `write` at a commit: holds (READ, the saved prototype).
- 2, nothing written at an open: holds.
- 3, no write where `commit` is false: holds; a verb cancelled before its commit changes nothing and one after has landed whole (READ, `src/vfs/storage/backends/database/attempts.py:20-27`).
- 4, `close` is plain: holds against `_drive.py` and `_handle_mount.py` (READ).
- 5, each change stands alone: holds.
- 6, one pending body: a second open skips the check of the record (H2), and a reader of another version joins (M4).
- 7, a body fetched whole: right for a write, wrong for a read (H4), and its fetch overwrites the record (H2).
- 8, `hold_bytes`: the refusal is decided, what follows it is not (H3).
- 9, one `stat` at an open: holds, but for `can_write` of `None` (M2) and an append that also truncates (L4).
- 10, the folder asked once: holds.
- 11, the commit decides: holds.
- 12, the record: an append leaves it behind the run's own change (H1); a directory rename leaves old keys (L2).
- 13, the guard in the one `write`: how `absent` is sent disagrees with decision 26 (M3).
- 14, no unseen version replaced: the aim is right and is not met on the append path (H2).
- 15, an append has no guard: erases nothing itself, and is the root of H1 and H2.
- 16, one errno for a refused commit: holds; a refused write is not covered (H3).
- 17, `mkdir`: holds.
- 18, `remove` and `rmdir`: hold, but for a file the run appended to (H1).
- 19, `rename`: the calls hold; `made` goes stale (L1), and a stop between the `copy` and the `delete` is not said (L3).
- 20, `set_times`: holds; the path has no leading slash (READ, the saved output).
- 21, no links, no key, no `edit`: holds.
- 22, the errno table: one of its three rules is too wide (M1).
- 23, `evidence`: misses `EFBIG` (H3).
- 24, `content` or `data`: holds. An append of half a character to a text file lands as bytes and the next half joins it, and text appended to a bytes file lands (EXECUTED).
- 25, `ProgramRouter`: holds; `Router.write` names no `if_vid` (READ, `src/vfs/shell/invocation.py:200-210`).
- 26, the guard's keywords: right, but for `absent` (M3).
- 27, filed under the turn: holds (READ, `src/vfs/base.py:6718-6730`, `src/vfs/session.py:55-66`).

## Acceptance criteria, countable as written

- The tests of `test_caller_files_writes.py` each name a node and a count, a call or an errno. None reads a clock.
- `test_an_append_has_no_guard_and_leaves_the_record` pins the defect of H1, since it would pass with no other caller. It must be changed with the decision.
- `test_hold_bytes_answers_efbig` stops at the refusal and never closes the file (H3).
- `test_other_answers_of_a_rename` has no case of a missing folder at the new path (M1).
- The runs of `test_caller_files_write_runs.py` name their programs, markers and counts. No run opens a file `rw` and only reads it (H4).
- The guard's test and the drift test are named and countable.

## The diagram and the scope

- The diagram: none is asked. The spec template of `agents/` has no such section, and the text says in tables what a diagram would show.
- The scope is one landing: one new half of one module, one amendment to one guard, and their tests. It is green at its end.
- The dependencies: parts 2 and 3, not built, are named and built first. Part 5 is named and hands `charge` and `hold_bytes` under the same names. Part 6 calls `CallerFiles(router, who, charge=, hold_bytes=)`, `caller_mount(files)` and `evidence`, all as this text has them (READ). No name differs. One seam is open: `evidence` is part 6's only source of warnings, so what this part leaves out of it is never shown (H3).

## Scale and the production posture

- No statement grows with a batch: each commit is a single-path `write`. No `IN` list is added.
- The record, `made` and `folders` hold one path each, bounded by the run's 10,000 verb calls.
- Pending bodies are bounded by `hold_bytes`, a host's figure and not a designed cap.
- A write in the middle fetches and sends the whole body. The text says so and names a write of a range as the direction.
- A read through a writable handle fetches the whole body for any byte of it. The text does not say so as a cost (H4).
- No read waits on a program, and no lock is held for longer than one commit.

## Constitution and CLAUDE.md checks

- The five primitives: the text composes Entry and Revision through public verbs and adds no sixth.
- `assert`, numpy, a pure-Python fallback, imports and counting in place of a clock: nothing in the text departs from the rules.
- Nothing is wider than the caller: the authority is fixed when the provider is made.
- No open question stands in the text. Two choices are nonetheless left to the build: M2 and M3.

## Premortem

- A nightly log script reads its log, appends a line and rotates it by a rename. It fails with "Stale file handle" on a file nobody else touched. This is H1.
- A program writes 70 MiB over a good report. The report is now its first 64 MiB, the status is 0 and there is no warning. This is H3.
- `sqlite3 sales.db "select ..."` works until the database passes 64 MiB, then every query fails. This is H4.

## Findings, most severe first

### H1. A program that appends to a file it has read is refused its own next save, with no other caller

[Decision 12](../part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md) leaves the record unchanged at a commit of an append. The record then names the version before the run's own append. EXECUTED with one caller only: Python that read `log`, appended a line and opened it with `'w'` got `ESTALE` at the open; the same with `os.replace('log', 'log.1')` was refused `vfs.conflict`; `remove` was refused too, and so was `set_size` after the run's own synced append. By the same rule a file read as absent, then made by an append, is refused at the next open with `'w'` (INFERRED). An append does take `if_vid`, also at the rung `add` (EXECUTED), so the storage can say whether another change came between.

Fix text, in place of the first sentence of decision 15: "An append commits `write(append=True)` with `if_vid` set to the body's guard. If it lands, no change came between: the guard becomes the vid it made, and so does the record where the record held the old guard. If it is refused `conflict` or `not_found`, it is sent once more with no vid, as an append must land. The body is then marked `mixed`: later appends are sent with no vid, the record and the guard stay, and any write in the middle or cut of that body answers `ESTALE`. Where the guard is `absent` the append is sent with no vid. If it answers `created`, the guard and the record become the vid it made; otherwise the body is `mixed`. The first refusal is not kept in `evidence`."

In decision 12's table: "a commit of an append | the vid it made, where it was sent under the vid the record held or answered `created`; otherwise unchanged". `PendingBody` gains `mixed: bool`. The Cost table gains "an append beside another caller's | one more `write`, once a body". The test `test_an_append_has_no_guard_and_leaves_the_record` becomes `test_an_append_moves_the_record_only_when_nothing_came_between`: a lone read, append and each of a truncating open, a `remove` and a `rename` succeed; with another's append in between, each is `ESTALE` and both lines stay; two appends after a refused one make one `write` each.

### H2. An append-only body becomes a whole one with no look at the record, and erases another caller's change

Decision 9 opens an append without comparing the record, which is right for an append. Decision 6 then answers a second open of the path from the pending body "with no verb call", and decision 7 says a `set_size` or a write in the middle fetches the body and "sets the run's record". Neither says that the record is compared first. The prototype does compare it, in a method no decision describes. With that method switched off, as the text reads (EXECUTED): a program read a file, another caller replaced its body, and the program opened it to append, cut it to 0 and wrote back what it had read. The commit landed and the other caller's text was gone, with nothing refused. A second open with `'w'` while the append was open did the same. A build that follows the text loses the update the title promises to refuse.

Fix text, a new bullet of decision 6: "A pending body that is append-only becomes a whole body by a truncating open, a `set_size` or a write in the middle. Each answers `ESTALE`, and changes nothing, where the record holds anything but the body's guard. A truncating open of any other pending body makes the same check. A body detached from its path is not checked." In decision 7, in place of "The fetch sets the run's record": "A fetch made for a read sets the run's record; one made for a change does not, since the check of decision 6 has passed or the record is empty." A test: `test_an_append_only_body_is_held_to_the_record_before_it_is_made_whole`, for the three ways, with another caller's change between the read and the append open; `ESTALE` each time and the other's body stays.

### H3. After a write is refused `EFBIG`, the part that was held is saved over the file, and nothing need tell the caller

Decision 8 answers `EFBIG` and changes nothing in the body. The program then closes the file, `commit` is true, the body is changed, and decision 1 sends it. EXECUTED over a provider that refuses writes past 100,000 bytes: Perl printing 300,000 bytes with no check of `print` exited 0, printed "saved", and closed with `commit` true over the first 65,536. Python and `node` exited 1 and still closed with `commit` true over 65,536. So under decisions 1 and 8 a good file is replaced by the beginning of its new body, as one new version (INFERRED). `EFBIG` is no refusal of a verb, so decision 23 keeps nothing, and part 6 has nothing to show.

Fix text, added to decision 8: "A `write` or `set_size` refused `EFBIG`, or refused because its fetch was, marks the body `failed` with that errno. While it is marked, a `sync` and a close that commits answer that errno and write nothing, and the store keeps the file as it was. A `set_size` to 0 or a truncating open that succeeds clears the mark. The first mark of a body adds one fact to `evidence`: `vfs.budget_exhausted` at the path, saying the file was not saved because the run held `hold_bytes` of unwritten files." `PendingBody` gains `failed: Errno | None`. Decision 23 then reads "every refused change, and every body marked `failed`". A test: `test_a_body_with_a_refused_write_is_never_saved`: a file of 10 bytes opened with `'w'`, one write that fits, one past `hold_bytes`, a close; `EFBIG`, no `write` verb, the 10 bytes stand, and one fact in `evidence`.

### H4. A file opened `rw` cannot be read without fetching all of it, so a large database cannot be queried

Decision 7 fetches the whole body at the first "read through a handle opened without `truncate`", and decision 8 counts it against `hold_bytes`. `sqlite3` opens its database `rw` for a plain `select` (EXECUTED: one `ro` open, then one `rw`). So each query reads the whole database, and at 64 MiB by default every query answers `EFBIG`. Python's `r+` and `a+` are the same. With part 3 alone the same query reads windows. The reference deployment asks that a read cost in proportion to what it returns.

Fix text, in decision 7, in place of "or read through a handle opened without `truncate`": "or read once it has been changed. Until then a read through a writing handle is part 3's decision 11: one pinned window at a time, held by the handle and counted among `HELD_WINDOWS`, pinned to the version and the hash that the open's `stat` saw, `ESTALE` if either moves. The first such read sets the run's record to that vid. At the first change every handle of the body drops its window and reads the body." In the Cost table: "A read through a handle opened `rw` | per window | as part 3's". A test: `test_a_writing_handle_that_only_reads_fetches_windows`: a 3 MiB file and `hold_bytes` of 1 MiB, opened `rw`, 100 bytes read at 0 and at 2 MiB; two `read` verbs, no body held, no `write` at the close.

### M1. A rename into a missing folder answers `ESTALE`

Decision 22 turns `not_found` into `ESTALE` for any call that carried a vid. Decision 19 puts `if_vid` on every `move` and `copy`. A `move` with a vid into a folder that is not there answers `not_found` at the folder's path (EXECUTED: path `/work/no`, target `/work/no/x`, for `move`, a replacing `move` and `copy`). So `os.replace('t', 'no/x')` would say "Stale file handle" and a program would read again and never succeed. The storage names the file itself where the file is gone, at the source, at the destination and at a `write` (EXECUTED).

Fix text: "`not_found` is `ESTALE` where the fact's path is a path the call sent a vid for, since the file the run saw is gone. At any other path, such as a missing folder, it stays `ENOENT`." Add a rename into a missing folder, `ENOENT`, to `test_other_answers_of_a_rename`.

### M2. What a write to `/dev/null` does is not decided, and as sketched it is refused

`stat` of `/dev/null` answers a file with `can_write` of `None` and no vid, and `write` refuses it `vfs.invalid` (EXECUTED). Decision 9's table has no row for `None`, and `PendingBody.guard` has no value for it. The prototype answers `EACCES`: `open(os.devnull, 'w')` raised in Python, `awk` with `> "/dev/null"` exited 2, and `node` exited 1 (EXECUTED). Perl never asks, since wasiverse serves its `/dev`. Throwing output away is an ordinary thing for a program to do.

Fix text, a first row for decision 9: "An open to write of `/dev/null` opens a sink with no verb call. Its writes answer their full count, its reads `b""`, its size is 0, and its close and `sync` write nothing. With `create` and `exclusive` it answers `EEXIST`." And below the table: "`can_write` is read as true only when it is `True`, so any other path of `/dev` and `/bin` answers `EACCES`." A test: `test_dev_null_takes_any_write`, no verb call.

### M3. Whether `absent` is held to a session's stamp is decided two ways

Decision 13 sends `absent` as `if_absent=True`. Decision 26 says a given `absent` that meets a stamp with a vid is refused. The guard looks up no stamp for `if_absent` (READ, `src/vfs/session_guard.py`, `write`: `[] if append or if_absent else files`), and a write so sent landed where a stamp held a vid (EXECUTED). A session's own blind `write` at the same path was refused `vfs.conflict.changed` (EXECUTED). So a file a line of the session read, and another caller then deleted, is made again by a program and not by a line, and the test of "`absent` against a vid" would pass on the guard while no program ever sends it.

Fix text, in decision 13: "`absent` is sent as `if_vid="absent"`, never as `if_absent`, so that a session's stamp is looked up." The storage answers `exists` to it, as to `if_absent` (EXECUTED), so in decision 22 "`exists` answering `if_absent`" becomes "`exists` answering `absent`". In decision 26 add: "A call given `if_absent` is held to no stamp, as today." `test_through_a_session_the_record_and_the_stamp_both_hold` gains the case: a file the session read, deleted by another caller, opened with `'w'` by a program; `ESTALE` at the close.

### M4. One read handle can give bytes of two versions, and the mixture can be saved

Decision 6 joins every read handle of the path to the pending body at its first change. An open to append is not held to the record, so the body may stand on a later version than the handle's window. EXECUTED: a handle gave `v1-AAAA`, another caller replaced the body, the run opened the file to append, and the same handle went on with `-BBBB`. The fetch had set the record to the new version, so the program then cut the file and saved `v1-AAAA-BBBB` over it. Part 3's decision 12 says one read must not mix two bodies.

Fix text, in decision 6: "A read handle joins only a body whose guard is the vid its own open saw. Any other keeps its window and stays pinned to its version, and a fetch it needs answers `ESTALE`." Add that handle to `test_a_reader_joins_the_body_at_the_first_change`.

### L1. `made` keeps the name of a file that is no longer the run's

A file the run made at `tmp`, then replaced by `os.replace('u', 'tmp')`, leaves `tmp` in `made`, though the entry there is now the caller's own `u`. A later rename of `tmp` over a third file made a `copy` and a `delete`, which put that entry and its history in the trash (EXECUTED). "Follows a rename" may also be read as adding the name of a file a `copy` replaced.

Fix text: "After a `move` that lands, `new` is in `made` only if `old` was. After a `copy` that lands over a file, `new` stays as it was and `old` leaves."

### L2. A renamed directory leaves old keys of the record at its new name

A path read as absent at `/work/d2/f`, and then filled by renaming `/work/d1` to `/work/d2`, is refused `ESTALE` at the next open to write, with no other caller (EXECUTED on the prototype, which moves no keys, for a file whose old name the record does not hold).

Fix text, after "Keys of `seen` and `made` beneath a renamed directory follow it": "Keys that stood at or beneath the new name are dropped first. Those of a renamed directory are dropped from the old name."

### L3. A stop between the `copy` and the `delete` of a save is not said

The rename is two calls. A deadline, a cancel or a spent count between them leaves the target changed and the temporary file standing. Nothing is lost.

Fix text, in decision 19: "A stop between the two leaves the file changed and the renamed file still at `old`. A `delete` refused by `charge` is answered as any refused `delete` here, and the run ends by its count."

### L4. An open that appends and also truncates skips the check of `can_write`

The row for `append` comes before the row for `EACCES`. With `truncate` the open replaces the body, so the refusal comes only at the close, which some programs miss.

Fix text: the row reads "a file, with `append` and without `truncate`". Decision 15 adds "nor is one with `truncate`" to its last sentence.

### L5. A mount whose storage issues no vid is not decided

Such a mount refuses a call that requires a vid with `unsupported` (READ, `src/vfs/base.py`, `write`). Its files would open, and every save would be refused at the close.

Fix text, a row of decision 9 before the last file row: "a file whose row has no vid | `ENOTSUP`, but for an append, which is sent with no vid".

### L6. A save refused by the session's stamp is always told at the close

A blind `open(p, 'w')` over a file that changed since the session read it passes the open, since `stat` does not carry the stamp. `node` then exits 0. The warning is the only sign, which decision 23 provides.

Fix text, in decision 26: "The stamp is met at the commit, not at the open, so for `node` and `awk` the warning is the only sign of this refusal."

## Checked and found clean

- What the section "What is so today" says of each program, against the saved outputs; the exit statuses of a refused open and close; `set_times` with a path that has no slash.
- Every `path:line` of the text that was opened at `d1594fb9`: the six verbs of `base.py`, `paths.py:592`, `entry.py:555`, `host.py:1100`, `invocation.py:200`, `session.py:55` and `base.py:6718`.
- The order of the `move` and the `copy`, and the reason the first `move` never asks to replace (READ, the saved prototype at `add` and `contribute`).
- A cancelled verb lands whole or not at all (READ, `attempts.py:20-27`). A cancel inside a program's commit was not run; the text says the same.
- Text and bytes in an append, both ways round (EXECUTED).
- Notes, with no change asked: `awk` sent one file call for each `print`, so its bound on lines written is wasiverse's count of file calls, which part 5 sets at 160,000. A file against a directory at a rename is `EEXIST` from the verb, both ways round (EXECUTED).
- Not reached: Postgres; a renamed directory with an open body beneath it, run by a real program; the memory of a commit; the older probes under `probes/part-4/`, which were not run again.

## Disposition

Answered 2026-12-22 in [part 4](../part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md). EXECUTED names the two probes run again over the amended rules, on SQLite in memory: *the prototype*, `probes/release-0.1.0/a_prototype_write_half_over_vfs_verbs`, and *the direct calls*, `probes/release-0.1.0/what_the_write_half_answers_when_called_directly`.

- H1: fixed with the fix text, in decisions 12 and 15. A body whose store issues no vid is also sent bare, and a second refusal under the guard covers `conflict.changed`, which a session's stamp gives. EXECUTED, the prototype: a lone read and append, then a rewrite, a rename and a removal, each succeed; four appends beside another's are five writes.
- H2: fixed with the fix text, in decisions 6 and 7. EXECUTED, the direct calls: `set_size` to 0 and to 3, a write in the middle and a truncating open are each `ESTALE`, and the other caller's text stays.
- H3: fixed in decisions 8, 16 and 23, wider than the fix text in two ways and later in one. Any refused `write` or `set_size` marks the body, not only `EFBIG` and a refused fetch, since a lost middle write leaves a wrong body whatever refused it. Later writes answer the errno too, so nothing more is gathered. The fact is added at the first refused `sync` or `close` and not at the mark, since a program that cuts the file to 0 and writes it again has saved it, and a fact saying otherwise would be false. EXECUTED, the prototype with Perl and Python, and the direct calls.
- H4: fixed in decision 7, with two changes to the fix text. The vid alone is the pin, since a vid names one entry at one version. And the first window shown is the router's read and moves the guard to the version it answers, where the fix text pins it to the open's `stat`; later windows go through part 3's `windows`. That is the seam [part 3's review](part-3-spec-review.md) hands to this part: without it an edit through `r+` in a session could be refused for ever. EXECUTED, the prototype: 3 MiB opened `r+` and read in two places is two `read` calls with 1 MiB allowed; the edit in a session lands; a change between two windows is `ESTALE` and the session's own write is then refused.
- M1: fixed with the fix text, in decision 22. EXECUTED, the prototype: `ENOENT`.
- M2: fixed with the fix text, in decision 9. EXECUTED, the prototype: Python, `awk` and `node` exit 0 with no verb call.
- M3: fixed with the fix text, in decisions 13, 22 and 26. EXECUTED, the prototype: a blind write of a file the session read and another caller deleted is refused `conflict.changed`.
- M4: fixed with the fix text, in decision 6. EXECUTED, the direct calls: a reader of the older version keeps its own bytes, and a reader of the newer one sees the append.
- L1: fixed with the fix text, in decision 19. EXECUTED, the direct calls: the second rename is one `move`.
- L2: fixed with the fix text, in decision 19, which also names the pending bodies. EXECUTED, the direct calls, with a file open beneath the folder.
- L3: fixed with the fix text, in decision 19.
- L4: fixed with the fix text, in decisions 9 and 15.
- L5: fixed with the fix text, in decision 9. Not run: no storage at hand issues no vid.
- L6: fixed with the fix text, in decision 26.

## Round 2

2026-12-22, the last round, on the text as amended in the working tree and on parts 3, 5 and 6 as they then stood. The box was 25 minutes and was not reached. `what_the_write_half_answers_when_called_directly` was run again and gave its saved output line for line (EXECUTED). `a_prototype_write_half_over_vfs_verbs` was not run again whole; its code and saved output were read, and its provider was called directly for four new cases: an append whose first answer is `in_doubt`, a truncating open beside an append at the rung `add`, a cut of a body whose `stat` gave no vid, and a cut after the run's own append with another caller's write between (EXECUTED).

### The earlier findings

- H1: closed. A guarded append is sent first and a bare one follows only a refusal; a cut after the run's own append is still refused where another caller wrote since (EXECUTED).
- H2: closed. The check is now in decision 6, for each way a body becomes whole.
- H3: closed. Both departures are right. A lost middle write leaves a wrong body whatever refused it, so every refusal must mark it. A fact added at the mark would be false for a program that begins the body again, and a close with `commit` true follows each run that ends by itself, so the fact is not missed there.
- H4: closed. The vid alone is a sound pin, since it names one entry at one version. L7 is the one case with no vid. The first window through `router` is the seam part 3's review hands over, and decision 7 answers it: the guard and the record move together to a version the program was in fact shown, and a gather for a change moves neither.
- M1, M2, M3 and M4: closed.
- L1, L2, L3 and L6: closed.
- L4 and L5: closed for a first open. L7 is what is left of both for a second one.

### The seams

- Part 3: the constructor, `windows`, `OpenHandle` and the pin agree. Decision 7 replaces the `content_hash` half of part 3's pin only for a body, where the vid carries it.
- Part 5: `hold_bytes`, `EFBIG` with the run going on, and the awaited cancel agree with decisions 3 and 8.
- Part 6: `CallerFiles(router, who, windows=windows, charge=meter.charge, hold_bytes=budget.hold_bytes)` agrees. It leaves out of `evidence` only refused reads and listings beneath four folders of a host, so no refused change is hidden.

### New findings

None is High or Medium. Each is a write-in, most severe first.

#### L7. A second open, or a cut, of a body opened to append skips two checks of the open

[Decision 6](../part-4-a-program-writes-the-callers-files-and-a-write-is-guarded-by-the-version-it-read.md) answers a second open from the pending body, and an append's open read neither `can_write` nor the lack of a vid. Where the file's row has no vid, a `set_size` to 0 passes, since the record is empty, and the commit is sent with `if_vid=None`: another caller's change was erased (EXECUTED, with a `stat` that hid the vid; no storage at hand issues none). At the rung `add` a second open with `'w'` succeeded and was refused only at the close (EXECUTED), which `node` does not report.

Fix text, added to decision 6's bullet on an append-only body: "A body whose guard is `None` never becomes whole: each of the three ways answers `ENOTSUP`, and so does a read through its handles. A truncating open of a body whose `stat` did not say `can_write` answers `EACCES`, so `PendingBody` keeps `can_write`; it is true for a file the run creates." Both cases join `test_an_append_only_body_is_held_to_the_record_before_it_is_made_whole`.

#### L8. An append whose answer is `in_doubt` can be added twice

A `sync` answered `unavailable.in_doubt` leaves the guard as it was. If the append had landed, the close sends it under the old guard, is refused `conflict`, takes the run's own append for another caller's, and sends it bare. The line stood twice (EXECUTED: `one|mine|mine|`). Decision 22 says that the next commit is refused, which is false for an append.

Fix text, added to decision 15: "After an append answered `in_doubt`, a later refusal under the guard is not sent again bare. It answers `ESTALE` and is kept in `evidence`, since the bytes may already be there." `PendingBody` gains `doubted: bool`. In decision 22: "After `in_doubt` the record and the guard stay as they were, and an append is not sent bare (decision 15)." An append of a body that has no vid or is `mixed` marks the body `failed` with `EIO` on `in_doubt`, since nothing can tell whether it landed. The case joins `test_an_append_moves_the_record_only_when_nothing_came_between`, with a router that lands the write and answers `in_doubt`; the line stands once.

#### L9. A refused save past the hundredth refusal is counted and not named

`evidence` is one `RefusalLog` of 100 facts, and later ones are only counted (READ, `src/vfs/shell/host_components.py`, `RefusalLog.keep`). A `node` program that meets 100 files it may not read, and then has a save refused, exits 0 with no warning that names the file.

Fix text, added to decision 23: "Refused changes and unsaved bodies are kept in a `RefusalLog` of their own, of `LINE_FACTS`, and `evidence` gives them before the refused reads." A test: `test_a_refused_save_is_named_after_a_hundred_refused_reads`.

#### L10. Part 6's page names two of the three programs

Part 4 now says that `awk`, `node` and Perl can exit 0 when a save was refused. Part 6's list for the page says `awk` and `node`.

Fix text, for part 6: "that `awk`, `node` and Perl can exit 0 when a save was refused, so the warnings must be read".

Disposition of round 2, on 2026-12-22: L7, L8 and L9 were applied with their fix text, and L10 in part 6.

## Verdict

**Fit to build.** 2026-12-22, on the text as amended in the working tree. Round 1 stood at "Not yet: H1, H2, H3 and H4, with M1 to M4", and each is closed. Nothing High or Medium stands. L7 to L10 are write-ins, each with its text.
