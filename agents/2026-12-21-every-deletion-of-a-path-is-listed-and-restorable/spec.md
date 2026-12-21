# Every deletion of a path is listed in the trash and can be restored, the older ones under a dated name

A draft, written on 2026-12-21 and amended the same day to answer [its review](reviews/2026-12-21-spec-review.md), whose Disposition says what became of each finding. It is not built. It was checked against `dev` at `29591618`, where every `path:line` below was read and every probe was run. It serves spec 7 of [the ten specs of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md#7-a-files-history-is-complete-and-a-write-is-safe), "A file's history is complete and a write is safe", by a ruling of 2026-12-21 that takes the work that plan parked as "a restore that names a version" into 0.1.0. It was converted from an initial specification written outside this repository, "Keep Every Deletion of a Path Restorable in vfs", which named a deletion by an identifier passed in a new `deletion=` argument; that source was taken as evidence of the problem and not of the design. It supersedes the draft [a restore that names a vid brings back that deleted row](../2026-12-03-a-restore-that-names-a-vid-brings-back-that-deleted-row/spec.md). It rests on [the deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), all of whose landings are built, on a study of nine other systems in [prior-art.md](prior-art.md), and on six probes kept with their output in [probes/](probes/output.txt).

## The outcome wanted

A path can be deleted, written again and deleted again any number of times. Today only the newest of those deletions can be seen or brought back. After this work every one of them is listed in the trash, and every one can be read, restored or destroyed by a path. The application using vfs keeps nothing: no key, no identifier, no record of its own.

The newest deletion of `/a.md` stays at the trash path it has today, `/.vfs/trash/a.md`. Every older deletion is listed beside it under the same name with the time of its delete tacked on the end: `/.vfs/trash/a.md~20261221T145912622302Z`. That dated path does not move. From this work on it names the same deletion for as long as the deleted row exists, whatever is deleted or restored around it.

```text
delete  /a.md                      one row: path /a.md, deleted_at, trash_path /.vfs/trash/a.md~20261221T145912622302Z
write   /a.md, then delete it again
ls      /.vfs/trash                /.vfs/trash/a.md~20261221T145912622302Z   the older deletion
                                   /.vfs/trash/a.md                          the newest deletion
read    /.vfs/trash/a.md~20261221T145912622302Z      the older body
restore /a.md                      refused, vfs.invalid.ambiguous: more than one deletion lies at this path; data says how to list them
restore /.vfs/trash/a.md~20261221T145912622302Z      the older body is back at /a.md; the newer deletion is still in the trash
```

A restore that names the file's own path is asked which deletion is meant when more than one lies there, and is answered with a path from the listing. A restore of a path deleted once works as it does today.

## Builds on

- [A deleted row gives up its path](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), built on `dev`. Relied on: decision 1 (any number of deleted rows share a stored path), decision 7 (every lookup names its side, and a caller refused the newest row reaches the newest row it owns, by its own path only), decision 8 (a deleted row stays at the path it was deleted at), decision 9 (the restore ladder) and decision 17 (a trash-view row reports its trash path, and a result pairs rows by path alone). Departed from: decision 10 and one sentence of decision 9, named under Earlier decisions this reverses.
- [A row carries a vid and a change can require it](../2026-11-22-a-row-carries-a-vid-and-a-change-can-require-it/spec.md), built on `dev`. A vid stays a guard and selects nothing (decision 15).
- [One file is restored out of a deleted directory](../2026-11-24-one-file-is-restored-out-of-a-deleted-directory/spec.md), built on `dev`. A restore of a member at a dated path is that restore, on that member.
- [A listing comes back a page at a time](../2026-11-21-a-listing-comes-back-a-page-at-a-time/spec.md), built on `dev`. The kernel cuts a page by the order of the reported path (`src/vfs/results/paging.py:49`, `src/vfs/cursor.py:231`); decision 11 gives the kernel and the storage one order.
- [A rewind puts a session's files back](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), built on `dev`. Its restore steps name own paths and are held to vids where it holds them (`src/vfs/rewind.py:1337`, `:1341`); decision 15 keeps them as they are.
- [A deleted file is kept a year before it is destroyed for good](../2026-12-12-a-deleted-file-is-kept-a-year-before-it-is-destroyed-for-good/spec.md), specified on `dev` and not built (`SQLiteStorage` still defaults `trash_days` to 90). Nothing here depends on the period; the Cost section uses the year because it is the larger figure. Either order of build is sound.
- Part 17 of spec 5, "The trash is one view at `/trash`, and a deleted file is named there by its whole path", built on the open branch `a-tool-is-a-file-a-grant-names-and-exec-runs` and not on `dev`. Its decision 1 makes every path a verb answers the caller's address `/trash/<whole path from the root>`, its decision 3 keeps the storage's address `/.vfs/trash/<stored path>` as it is, its decision 8 has a face refuse the storage's address, and its decision 9 keeps `MAX_STORED_PATH_LENGTH` at 1,013. This spec is written in the storage's address throughout. Neither waits for the other. Whichever lands second does four things: it merges `src/vfs/paths.py`; it maps `EntryRow.trash_path` and the data keys `vfs.trash_path` and `vfs.trash_pattern` to the caller's address wherever it maps `path`; it rewords part 17's statement of what `delete` reports, and its decision 9, to decision 18 here; and it adds the face test named under Tests, a `delete` followed by `restore(change.trash_path)` and the ask followed to its listing, through `AsyncVirtualFileSystem` on a storage mounted at `/data`.

## Terms

- **Deletion**: one deleted row, as a caller meets it. A deleted root is a row a `delete` named; a member is a row deleted because it lay beneath one.
- **Stored path**: the path a row holds in the storage, `/a.md`. A deleted row keeps the stored path it was deleted at.
- **Plain trash path**: the trash head and the stored path, `/.vfs/trash/a.md`. It names the newest deleted row at the stored path, today and after this work.
- **Stamp**: the time of a delete written as `~` and 22 characters, `~20261221T145912622302Z`. It is UTC, to the microsecond, with no dot and no colon.
- **Dated name**: a name that ends in a stamp and is longer than the stamp, `a.md~20261221T145912622302Z`.
- **Dated trash path**: a trash path whose last name is dated. It names one deleted row.
- **Lookalike**: a stored name that is itself a dated name, because somebody wrote a file with that name.

## What the code does today

Read at `29591618` unless marked run. Run means a probe in [probes/](probes/output.txt), on an in-memory SQLite store.

- A delete reads the clock once (`src/vfs/storage/backends/database/trash.py:245`) and stamps the root and every member with that `deleted_at`, and gives the root a `name_generation` so that the next row at the path does not collide (`trash.py:849`, `:1249`). Run (`p01.py`): the `deleted_at` on the row `delete` returns equals the `deleted_at` on the trash row to the microsecond.
- The newest deleted row at a path is the one ordered first by `deleted_at DESC, name_generation DESC` (`src/vfs/storage/backends/database/descent.py:523`). An index serves it: `ix_vfs_entries_trashed_path (path, deleted_at, name_generation)`, partial on deleted rows (`src/vfs/models/rows.py:529`). A second index holds every deleted row by time alone, `ix_vfs_entries_deleted_at` (`rows.py:523`).
- The trash view lists only that newest row. One term does it for `ls`, `tree`, `glob`, `grep` and `search`: `entry.c.id == _newest_id(entry, entry.c.path)` in `liveness_filters` (`descent.py:413`). Run (`p01.py`, `p02.py`, `p03.py`): after two deletions of `/a.md`, each of the five verbs shows one row, the second deletion.
- A point read at a trash path reads the newest deleted row and keys what it found by stored path (`src/vfs/storage/backends/database/point_reads.py:407` to `:425`). Run (`p01.py`): `read("/.vfs/trash/a.md")` returns the second body.
- A restore reaches the newest deleted row at each target, and a caller refused it reaches the newest row it owns (`descent.py:289`, `trash.py:911`). A vid given to it is compared after the row is reached (`trash.py:932`). Run (`p01.py`): `restore("/a.md", if_vid=<the vid the first delete returned>)` answers `vfs.conflict`; a plain `restore("/a.md")` brings back the second body, and only then does the trash show the first.
- Nothing a caller holds names the older deletion. The vid `delete` returns is the vid of the row before the delete, and the trash row has another (run, `p01.py`). `versions("/.vfs/trash/a.md")` answers `vfs.not_found` (run, `p01.py`).
- More than one layer drops the older row. Run (`p06.py`): with the newest-only term taken out for the length of the probe, `ls`, `glob`, `grep` and `search` still show one row at the path, because results are keyed by path further up (`src/vfs/storage/backends/database/listings.py:688`, `src/vfs/results/envelope.py:697`).
- A listing pages by a key that is a path. The storage orders by stored path, with a deleted row just after a live row at the same stored path (`src/vfs/storage/backends/database/keyset.py:64`, `:206`, `:233`). The kernel cuts and sorts every page again by its own reading of the reported path, a stored path and a side (`src/vfs/results/paging.py:49` to `:79`, `src/vfs/cursor.py:209` to `:234`).
- A step's reach, which a host policy judges, takes the original of a trash address by `strip_trash_head` and not by `address_of` (`src/vfs/steps.py:921`).
- A creating verb refuses a path over `MAX_STORED_PATH_LENGTH`, 1,013 bytes, "so that deleting the entry always produces a valid trash path" (`src/vfs/paths.py:50`, `:913` to `:924`).
- A refusal already carries a trash path in its data: a `not_found` at an own path whose newest row is deleted carries `vfs.trashed`, `vfs.deleted_at` and `vfs.trash_path` (`descent.py:146`, `src/vfs/result_errors.py:31`), and the mount seam rebases `vfs.trash_path` beside `path` (`result_errors.py:552`).
- A database whose stored format version is not the code's is refused with "re-provision the mount" (`src/vfs/storage/backends/database/engine.py:656`). The version is 41 (`rows.py:150`).
- Three conformance tests pin the newest-only behaviour: `tests/support/storage_contract.py:1167`, `:1261` and `:1576`. One counted test pins the binds of the newest-only term: `tests/storage/database/test_reads.py:1844`.

## The problem

A path that is deleted, written again and deleted again holds two deleted rows, and vfs shows and restores only the second. The first cannot be listed, read, or brought back until the second has been restored or destroyed. A caller that wants the first has to restore the second, move it aside, and restore again; the session rewind does exactly that dance for its own files. An application with an Undo for each delete cannot build it: the second Undo restores the wrong file, and nothing `delete` returns names the right one.

This is not an edge. At the reference deployment 5,000 files are deleted a working day, and the design ceiling for one path is 1,000 deletions a day: an agent that rewrites a scratch file by delete and write produces it. With a deleted file kept a year, that one path holds about 365,000 deleted rows, of which one is reachable.

The initial specification asked for the fix as an identifier for each deletion, returned by `delete` and passed back in a new argument. Decided 2026-12-21: the application using vfs is not required to keep track of a key for a deletion. vfs manages its deletes and restores itself. That ruling removes the identifier: a deletion has to be something a caller can find by looking, which in vfs means a path.

## Decisions

1. **A deletion is named by a path, and by nothing else.** No verb gains an argument, and no identifier is handed out. Reason: the ruling of 2026-12-21 above, and the constitution, which forbids "hidden identifiers that callers must learn" (article 1.1) and requires that a row be fetched by "a path lookup ... never a hidden handle or opaque id" (article 1.3). Precedent: every one of the nine systems in [prior-art.md](prior-art.md) tells two deletions of one path apart by a time, a counter or an identifier the store already had, and none asks the application that deleted to keep a key. Departure: the source's `deletion=` argument on `restore`, `destroy`, `stat`, `read` and `versions` is not built.

2. **A dated name is the stored name with the stamp on its end.** The stamp is `~`, then the delete time in UTC as `YYYYMMDD`, `T`, `HHMMSS`, six digits of microseconds, and `Z`: 23 bytes, for example `~20261221T145912622302Z`. `report.md` becomes `report.md~20261221T145912622302Z`, and `Makefile`, `.bashrc`, `notes.~1~` and a directory `d` are dated the same way. Two functions in `src/vfs/paths.py` own the form. `dated_name(name, deleted_at)` writes it; the time is written in UTC, a value with no zone read as UTC and a value with one converted, as `as_utc` does (`src/vfs/storage/backends/database/cutoffs.py:27`). `split_dated_name(name)` reads it and returns the stored name and the time, or nothing. A name is dated when, and only when, its last 23 bytes are `~` and 22 characters that are a real time and write back to the same characters, and the name is longer than 23 bytes. So `a.md~20261341T000000000000Z` is a plain name, and so is a name that is a stamp and nothing else. The reading takes one stamp off the end and never looks further in. Reason: the time is the one fact that already tells two deletions of a path apart in the storage, with an index on it; the form has no dot and no colon, so it needs no quoting in a shell; and a rule that reads only the end of a name reads every name one way, whatever the name holds. The review ran the first draft of this decision, which put the stamp in front of the extension, against `report.md~`, `notes.~1~` and `a.b~c`, and each was misread. Precedent: HDFS and Nextcloud put the delete time on the end of the name, and `~` marks a kept copy in GNU's `name.~N~`.

3. **A stamp is read in one place: the last name of a path under the trash head.** `address_of` (`src/vfs/paths.py:901`) gains the reading, and `Address` (`:870`) gains a third field, `deleted: datetime | None`, with `stored` holding the path with the stamp taken off. `/.vfs/trash/d/a.md~20261221T145912622302Z` is `Address("/d/a.md", True, <that time>)`. A stamp on a name that is not the last is not read. A stamp is never read in an own path: `/a.md~20261221T145912622302Z` is a live file with that name. A stamp is never read in a pattern: a new function `pattern_address_of(value)` returns what `address_of` returns today. Three kinds of call site change, and the build changes each as written here.
   - The call sites handed a pattern move to `pattern_address_of`: `src/vfs/storage/backends/database/addressing.py:52` and `src/vfs/storage/backends/database/scoped_gate.py:95`. `src/vfs/storage/backends/database/backend.py:1931` is handed its targets or each pattern's literal prefix through one argument today; it takes them as two, and reads each with its own function.
   - The reach of a step reads `address_of`: `_trash_original` (`src/vfs/steps.py:921`) takes the stored path of a trash address from it, so a host policy that refuses a step reaching `/app/.env` refuses the step at the plain and at the dated trash path alike.
   - The reads of the deleted side take `Address` values and not strings: `newest_deleted`, `reached_deleted` (`descent.py:262`, `:289`) and `rows_by_path` with a deleted side. A caller cannot hand them a stored path and drop the time, and the type gate fails a call that tries.
   Reason: `address_of(...).stored` is read at 30 call sites in 17 modules, by the gates, the rights and the busy guard among them; with the reading inside `address_of` each of those judges a dated path at its true stored path without being changed. The one mistake that would do harm, a lookup that forgets the time and acts on the newest row, which for `destroy` cannot be undone, is closed by the third change and not left to care.

4. **A dated trash path names the deleted row at that stored path whose `deleted_at` is that time.** The lookup is an equality on `(path, deleted_at)` on the deleted side, served by `ix_vfs_entries_trashed_path`. It names a root or a member alike: a member carries its root's `deleted_at`, so a file deleted with its directory has a dated path of its own. Reason: this is the lookup the 2026-12-03 ruling found missing for a vid ("no index leads from a vid to a row"); for a time the index exists. Run (`p04.py`): three deletions of `/a.md` have three distinct times, each `(path, deleted_at)` returns one row, a member is found at its root's time, and SQLite plans the lookup as `SEARCH vfs_entries USING INDEX ix_vfs_entries_trashed_path (path=? AND deleted_at=?)`.

5. **A delete stamps a time later than every delete time already in the mount.** Before it stamps, a delete reads the newest `deleted_at` among the mount's deleted rows, one seek on `ix_vfs_entries_deleted_at` inside its own transaction, and stamps the later of the clock and that time plus one microsecond. The time stamped is the time the rows carry, the time `delete` reports, and the time the trash history records. Reason: a dated path must name one deletion, and two deletions of one path must not share a time. A coarse clock makes them share one: Python 3.11 and 3.12 on Windows read a clock that ticks about every 15.6 milliseconds, and a delete, a write and a delete of one path fit inside a tick. With this rule no two deletions made one after the other in a mount share a time, on any clock, and the newest row by time is the last one deleted even where two hosts' clocks disagree. The cost is one seek a delete call, whatever the call deletes. Precedent: Nextcloud nudges a colliding time by a second and HDFS loops until a millisecond is free. One window is left open and is defined by decision 6: on Postgres, two transactions that overlap can read the same newest time; they can only share a path where one deletes a member the other deleted alone and the file was written between, inside the overlap, with clocks that agree to the microsecond.

6. **Where two rows have one path and one time all the same, they are shown one at a time.** This can hold for rows deleted before this work, or through the window of decision 5. The row with the higher `name_generation` has the dated path. The other is not listed and has no path of its own until the first is restored or destroyed; then the dated path names it. This is the one case in which a dated path comes to name another row. Reason: a path must name one row (constitution article 1.2); the case is defined and tested so that no build has to guess it.

7. **The plain trash path names the newest deleted row, as today.** `stat`, `read`, `restore` and `destroy` at `/.vfs/trash/a.md` do what they do at `29591618`. Reason: the path a caller already holds keeps its meaning, and the newest deletion is the one most often wanted. Consequence: the newest row has two paths, the plain one, which moves to the next row when this one is restored or destroyed, and its dated one, which does not move.

8. **`stat`, `read`, `restore` and `destroy` at a dated trash path act on the row it names.** Each does to that row what it does today to the newest row at a plain trash path, by the same code and under the same judgement of rights: the dated path changes which row is reached and nothing about how it is judged. A restore of a dated root brings back that root and the rows deleted with it, down the ladder of decision 9 of the deletes spec, and leaves every other deletion of the path in the trash. A restore of a dated member is the restore of one file out of a deleted directory. Two targets of one `restore` that would come back at one path are answered in request order, the second `vfs.exists`, as the ladder answers today (`trash.py:358`). A destroy of a dated root removes that root and its set; a destroy of a dated member answers as it does at a plain path (`trash.py:638`). A row that `stat`, `read` or `destroy` returns for a target reports the path the caller named and carries `trash_path`. A dated path that names no row, or a row the caller is not admitted to, answers as a plain trash path does today in the same case. A dated path whose row has since been restored names no row. `restore` keeps its `to=`, `parents=`, `if_vid=` and `if_vids=`.

9. **Every row of the trash view, and every row `delete` returns, carries `trash_path`: the row's dated trash path.** It is a new optional field on `EntryRow` (`src/vfs/models/entry.py:548`), so a `Change`, a `Node`, a `GrepHit` and a `SearchHit` of the trash view carry it too; it is `None` on a live row. It is computed from the row's stored path and `deleted_at` where the row is observed, and costs no read. `Row.with_mount` and `without_mount` (`entry.py:405`, `:409`) rebase it beside `path`; a value that would pass `MAX_PATH_LENGTH` when rebased becomes `None`. Reason: the plain path of the newest row stops naming it when something newer is deleted, and the row should say what will keep naming it; and `delete` can then say where what it deleted went, which makes an exact Undo `restore(change.trash_path)` without the application having had to keep anything it was not handed. Precedent: `EdgeRow` rebases two paths (`entry.py:819`), and the refusal data key `vfs.trash_path` is rebased the same way (`result_errors.py:552`).

10. **`ls`, `tree` and `glob` in the trash view list every deleted row.** The newest row at a stored path is reported at its plain trash path. Every older row is reported at its dated trash path. The newest-only term of `liveness_filters` leaves these three verbs. In its place each fetched row carries one value, read by one seek on the same index: the `deleted_at` of the next newer row at its path, in `(deleted_at, name_generation)` order, among all rows whoever may see them. Where that value is null the row is the newest and is reported plain. Where it equals the row's own `deleted_at` the row is the hidden one of decision 6 and is dropped. Otherwise the row is reported dated. The reported path is given to a row where it is fetched, and every map of the trash side that is keyed by path is keyed by the reported path. A caller is shown the rows it may list today, each at the path this rule gives it. So a caller that owns the older of two deletions and may not see the newer is shown its own row dated, and is answered at the plain path as it is today. It learns from this that something newer was deleted at a path whose name it already holds, and nothing of what, when or by whom. That is accepted: the same caller learns the same fact today, when the plain trash path refuses it and its own path restores its row; and the other reading, a plain path that names a different row for each caller, would break decision 7. Reason: a ruling of direction on 2026-12-21, that each deletion of a path is listed with its date; reported paths stay unique, so set algebra, handed rows and paging keep working with no new field to pair on. Run (`p05.py`): the value reads as newest, older and tied on three deletions of one path and on a tie made by hand, and SQLite plans it as one `SEARCH ... USING COVERING INDEX ix_vfs_entries_trashed_path (path=? AND deleted_at>?)` a row, the seek the newest-only term makes today.

11. **A listing has one order, and the kernel and the storage read it from one function.** `listing_order(path)` is new in `src/vfs/paths.py`. It ranks a reported path by its stored path, then live before deleted, then, among the deleted rows of one stored path, by delete time ascending, with the plain trash path after every dated one. `keyset.page_order` (`keyset.py:233`), the path reading of `src/vfs/results/paging.py` (`:49` to `:79`, `:101` to `:111`, `:145`) and `cursor._order_key` (`src/vfs/cursor.py:231`) become that function, read in the coordinates of the mount that holds the path, as a page key is read today. Reason: the kernel cuts and sorts every page by its own reading of the reported path, and a reading that knows no time puts `a.md` before `a.md~<stamp>` where the storage puts it after. The review ran it: six rows in the storage's order, paged by two through the kernel, reach the caller as three. One function cannot disagree with itself.

12. **The deletions of one path are listed oldest first, and the plain row last.** The statement orders by `path, deleted_at, name_generation`, which is the order of the index, so no row is sorted. A statement holds one side of the tombstone: a chunk of glob arms that spans both sides, one statement ordered by `(path, name_generation)` today (`keyset.py:170`), is issued as two streams, one a side, each in its own index's order, merged by `listing_order`. A page key is, as today, the path of the last row on the page as reported (`keyset.py:206`). A dated key resumes strictly after its `(stored path, delete time)`, written so that the index seeks it: `path >= :p AND (path > :p OR deleted_at > :t)`. A plain key resumes after every row at its stored path. So `after=<the plain trash path of a name>` skips whatever is left of that name's deletions, and a caller may write that key by hand to pass a name deleted many times; the docstrings of `ls`, `tree` and `glob` say so, and the warning a trash listing carries when it is cut at its row ceiling (`listings.py:172`) says "page past a name with after=<its plain trash path>" where it says "narrow the path" today. Reason: the index is ascending in `deleted_at`, and neither engine walks an index ascending in one column and descending in the next. Run (`p05.py`): ordered newest first, SQLite adds `USE TEMP B-TREE FOR LAST 2 TERMS OF ORDER BY`, which sorts every deleted row at a path before it returns one, 365,000 rows at the design ceiling for a page of fifty; ordered oldest first the plan is the index alone, and the resumed page is a `SEARCH`. Newest first without a sort needs the index rebuilt as `(path, deleted_at DESC, name_generation DESC)`, which is a new format version, and a database at another format version is refused until it is provisioned again (`engine.py:656`); the source requires that a database built at `29591618` be served as it stands. With the plain row last, a plain key is safe under change: a row restored between two pages moves no row across the key.

13. **`ls` and `tree` at a dated directory list what was deleted with it.** `ls("/.vfs/trash/d~20261221T145912622302Z")` lists the rows one level beneath `/d` that belong to that deletion, and `tree` lists them at every depth. The rows are those with the dated row's `trash_root_id` and a path beneath its stored path, read through `ix_vfs_entries_trash_root_path (trash_root_id, path)` (`rows.py:539`). Each is reported at its own trash path as decision 10 gives it, which is beneath `/.vfs/trash/d/` and not beneath the dated name. `ls` and `tree` at a plain trash directory list, as today, every deleted row beneath that stored path whichever deletion it belongs to, with decision 10's older rows now among them. Reason: a deleted directory has to be seen before one of two is chosen; one row keeps one reported path in every listing, so a union of two listings never holds a row twice. Run (`p05.py`): the read plans as `SEARCH ... USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=? AND path>? AND path<?)`.

14. **A pattern in the trash view is matched against the stored path, and a restore by own path that finds more than one deletion is refused with the pattern that lists them.** `glob("/.vfs/trash/**/*.md")` matches a deleted row by its stored path and reports it by decision 10; a stamp written in a pattern is ordinary text. `restore("/a.md")` reads, for each own-path target, the two newest deleted rows at the path, and, for a named caller and only where those two are not both kept, the two newest the caller owns there; it keeps those the caller is admitted to, by the judgement `reached_deleted` applies today (`descent.py:289`). One row kept: it is restored, as today. None: today's refusal. More than one: the target is refused with a new kind, `vfs.invalid.ambiguous`. The other targets of the call are treated as a call with one refused target treats them today. The refusal's data holds four keys. `vfs.trashed` and `vfs.deleted_at` are those of the newest kept row. `vfs.trash_path` is the path that names that row: its plain trash path, or its dated one where the name is a lookalike (decision 17). `vfs.trash_pattern` is new: the plain trash path of the target with every glob character escaped by `escape_glob` (`src/vfs/pattern_matching/glob.py:155`), so that `glob` of it lists every deletion of that one stored path and nothing else, whatever characters the name holds; it is rebased at a mount seam as `vfs.trash_path` is (`result_errors.py:552`). The kind's entry in `KIND_CONTRACTS` reads: phrase "Ambiguous", retry class never, hint "Restore data['vfs.trash_path'] for the newest deletion, or list every deletion with glob of data['vfs.trash_pattern'] and restore one by its path.", path "the path that names more than one entry". The detail is "more than one deletion lies at this path". `src/vfs/exceptions.py` maps the kind to `ValidationError`, as it maps `ErrorKind.syntax` (`:85`). The two newest are one driven statement a chunk where the profile's `target_seek` is `lateral`, with `LIMIT 2`, and two where it is the scalar join, at offsets 0 and 1 (`descent.py:533`). Reason: a ruling of direction on 2026-12-21, that a restore of a path with more than one deletion is asked which one is meant; a wrong restore of the newest is silent and looks like success, and a refusal costs one listing. The count is taken only over rows the caller is admitted to, so a caller is never told by this refusal of a deletion it may not see. Four limited reads a target is the bound, whatever lies at the path. Precedent: `trash-restore PATH` in trash-cli lists the candidates with their dates and asks for one; no other system studied picks among several without being told. The review ran the first draft's pointer, a glob of the trash path as it stands, and it found nothing for a file named `a[1].md`. Departure: the sentence of decision 9 of the deletes spec that an own-path restore "puts the newest deleted root back" now holds only where one deletion is reached.

15. **A restore held to a vid is not asked, and a vid still selects nothing.** A target of `restore` that has a vid in `if_vid` or `if_vids` reaches the newest row as today and is compared with the vid as today. Reason: the ruling of 2026-12-03 stands ("A vid given to `restore` guards the row reached, and selects none"): a caller that names a vid has said which row it expects, and is refused with `vfs.conflict` when the newest is not it. The session rewind restores by own path held to a vid, and is not changed.

16. **`grep`, `search` and `versions` are left as they are, and refuse a dated path.** `grep` and `search` in the trash view keep the newest-only term and read the newest deleted row at each stored path. A hit reports the path decision 10 gives its row, which is plain except for a lookalike, and carries `trash_path`. A dated trash path among their `paths` is refused with `vfs.invalid`, detail "a dated trash path is read with read", whether or not its row is the newest; a deleted lookalike is searched by a pattern over its parent. `versions` at any trash path answers `vfs.not_found` as today. Reason: `p06.py` shows that the text of an older deleted row is not found even with the newest-only term removed, so what stands between an older row and a search is not read yet; the refusal keeps a dated path from being answered with the newest row's text. The work is written as [its own spec](../2026-12-21-grep-and-search-in-the-trash-reach-every-deleted-row/spec.md), and versions as [another](../2026-12-21-the-versions-of-a-deleted-file-are-listed-at-its-trash-path/spec.md).

17. **A lookalike is reached by its dated path only.** A deleted row whose stored name is itself a dated name is reported at its dated trash path even when it is the newest, because its plain trash path would be read as another row. Its name then ends in two stamps, and the last is the one read: `a.md~20250101T000000000000Z~20261221T145912622302Z` is the row stored at `a.md~20250101T000000000000Z`. The trashed hint of `descent.py:146` gives such a row's dated path as `vfs.trash_path`. A live file with such a name is untouched: own paths are never read for a stamp. No name is refused at creation for its form. Reason: the reading is then decided by the text alone and never by what happens to exist. A lookalike is easy to make: `restore` of a dated path with `to=` the dated name makes one.

18. **Every write keeps room for the stamp.** `MAX_STORED_PATH_LENGTH` becomes `MAX_PATH_LENGTH` less the trash head and the stamp, 990 bytes, and a new `MAX_STORED_NAME_LENGTH` is `MAX_SEGMENT_LENGTH` less the stamp, 232 bytes. The creating verbs refuse a path over the first or a last name over the second where they refuse a path over 1,013 bytes today (`paths.py:924`, `:976`), and a `move` or a `restore` refuses a rewritten path the same way (`trash.py:1063`). So every row written from this work on has a valid dated trash path. A row stored before it that is longer has none: its `trash_path` is `None`, it is reported at its plain path while it is the newest, and while it is older a listing leaves it out and carries one `vfs.unaddressable` warning a stored path a page, with the plain trash path under `data["vfs.overflow"]["local_path"]` and the number of rows left out under `data["vfs.overflow"]["rows"]`. No such row can be made again, so their number only falls. Reason: this is the rule the tree already keeps for the trash head, 11 bytes of every path "so that deleting the entry always produces a valid trash path", carried to the dated path; and it is the side that can be undone, since a limit that proves too tight is loosened without breaking a caller, and a limit added later breaks every name already longer. Precedent: a row too long to address through a mount is left out with this warning (`src/vfs/results/envelope.py:1094`).

19. **The trash history and retention are not changed.** A restore or a destroy at a dated path records the `entry_id` of the root it acted on in `vfs_trash_history_entries`, as every restore and destroy does (`rows.py:1009`). Retention already judges each root by its own `deleted_at`. Each gets one test.

20. **No table, column or index changes, and `SCHEMA_FORMAT_VERSION` stays 41.** Every read above is served by an index that exists. A database built at `29591618` is served without a migration, and its older deletions are listed from the first call. Reason: nothing new is stored; a dated path is a way of writing two columns the row already has.

21. **The work lands as three commits on one pull request, in this order.** First, the dated path: decisions 2 to 9 and 15 to 20, with the point verbs, the delete's stamp, the trashed hint and the reach of a step; decisions 17 and 18 land here for the point verbs and the hint. Second, the listings: decisions 10 to 13, with what a listing does with a lookalike and with a row too long to date. Third, the ask: decision 14. Each commit leaves the suite green. The ask lands last because its refusal points at a listing that must already show every deletion.

## Cost

Each line names the multiplier of the reference deployment it rides on.

- **A trash listing, per verb call.** One statement a page a stream, as today; a chunk of arms that spans both sides is two streams where it is one. Each fetched row costs one index seek for the value of decision 10, where the newest-only term costs one today. The order is the index's. A page of 50 at a path holding 365,000 deletions reads 51 rows. The trash head's `ls` reads every tombstoned root of the mount, as its docstring already says (`listings.py:722`); it now returns the older roots too, about 450,000 rows standing at the reference figures, a page at a time.
- **The length of a listing, per verb call.** A listing now holds every deletion, so it is as long as the directory's deletions and no longer as long as its names. At the design ceiling one name holds 365,000 rows: a caller that walks its directory 50 rows a page turns 7,300 pages inside that name, and an unpaged call is cut at its row ceiling inside it. The cost of each page is still the page's. The way past is the plain key of decision 12, one call. This is the price of listing every deletion in the directory's own listing, and it is choice 8 under Choices to confirm.
- **A point verb at a dated path, per verb call.** One equality seek a target, in the chunked driven statement that reads the newest row today (`descent.py:533`), with one more bind a target for the time. At 10,000 targets that is the same number of statements as today.
- **A restore by own path, per verb call.** At most four limited seeks a target where there are two today, in the same chunked statements: one or two statements a chunk for the two newest, by engine, and as many again for a named caller refused one of them.
- **A delete, per file write.** One seek is added a delete call, on `ix_vfs_entries_deleted_at`, whatever the call deletes: 5,000 a day. It is a read and takes no lock. `trash_path` is arithmetic on two values the delete already holds.
- **A write, per file write.** Two comparisons of length where there is one today.
- **Rebuild, index visit, corpus.** Nothing is added.
- **Locks.** None is added. No read waits on a writer. The listing reads committed rows as it does today.
- **Memory.** Nothing grows with the corpus. A refusal of decision 14 carries four small values.

## Left as it is

- The vid. It is compared and never taken apart, and it selects no row.
- The storage's trash head `/.vfs/trash`, the trash history tables, the retention pass and its period.
- The own-path fallback of decision 7 of the deletes spec: a caller refused the newest row reaches the newest it owns, by its own path only. A trash path, plain or dated, has no fallback, as today.
- `write`, `edit`, `move`, `copy` and `delete` at any trash path: refused as today, dated or not.
- `grep`, `search` and `versions` (decision 16).
- The session rewind. It keeps the steps by which it reaches a row buried under a newer deletion. Restoring by the dated path would shorten them, and is not needed for this work.
- `name_generation`. It still never leaves the storage.
- A page of a `glob` over both sides of the tombstone, which loses a row on `dev` today when it is drained a row at a time. Decision 11 gives the kernel the order that repairs it; the defect and its test are [a spec of their own](../2026-12-21-a-glob-over-both-sides-of-the-tombstone-pages-without-losing-a-row/spec.md), built with this work or before it.

## Tests

Written first, each seen failing. "Conformance" is a method of `tests/support/storage_contract.py`, which `tests/storage/test_conformance.py` runs on the memory store, on SQLite and on the Postgres leg (`VFS_TEST_POSTGRES_URL`); every conformance test below must pass on the Postgres leg before the pull request is marked ready, since no statement of this spec was run on Postgres in writing it. Counts are of statements issued or rows fetched, read from a spy on the session; no test reads a clock.

The dated name, in `tests/test_paths.py`:

- `test_a_dated_name_has_the_stamp_on_its_end`: `report.md`, `a.tar.gz`, `Makefile`, `.bashrc`, `d`, `report.md~`, `notes.~1~`, `a.b~c`, `x.`, a name with a 40-character extension, and a name with multi-byte characters.
- `test_a_dated_name_reads_back_to_its_name_and_time`: every name above, written and read, returns the same name and the same time to the microsecond; a time with no zone, a UTC time and a time in another zone that are one instant write one name.
- `test_a_name_that_does_not_end_in_a_real_stamp_is_a_plain_name`: month 13, 21 characters, lower-case `z`, no `~`, a stamp and nothing else, a stamp in the middle of a name, a stamp in front of an extension.
- `test_a_stamp_is_read_only_in_the_last_name_under_the_trash_head`: an own path, a middle name, and the last name.
- `test_a_pattern_is_never_read_for_a_stamp`: `pattern_address_of` on a dated text returns it whole.
- `test_the_last_stamp_of_a_lookalike_is_the_one_read`.
- `test_a_creating_verb_keeps_room_for_the_stamp`: a 990-byte path and a 232-byte name pass, and one byte more of either is refused.
- `test_listing_order_ranks_live_then_dated_oldest_first_then_plain`: also `a.md`, `a.md.bak`, `a.mdz` and `a.md` with a multi-byte character after it, each with two deletions, so that the order is shown not to be the order of the strings.

The delete's time, in `tests/storage/database/test_trash.py`:

- `test_two_deletes_of_one_path_at_one_clock_reading_have_two_times`: the clock is held still by a patch; a delete, a write and a delete give two `deleted_at` a microsecond apart, two `trash_path`, and each restores its own body.
- `test_a_delete_reads_the_newest_delete_time_in_one_statement`: 10,000 roots in one call, one statement on the newest delete time. Marked `slow`.
- `test_a_delete_behind_a_later_delete_time_is_stamped_after_it`: the clock is set an hour back.

The point verbs, conformance:

- `test_a_dated_trash_path_reaches_the_row_deleted_at_that_time`: three deletions of `/a.txt`; `stat` and `read` at each dated path return each body, and each row reports the path named and carries `trash_path`.
- `test_restore_at_a_dated_path_brings_back_that_deletion_and_leaves_the_others`: the middle of three; the row counts at the path before and after.
- `test_destroy_at_a_dated_path_removes_that_deletion_and_leaves_the_others`: the oldest of three, with the newest still readable after; and the row `destroy` returns reports the path named.
- `test_a_dated_path_reaches_a_member_of_a_deleted_directory`, and its restore brings back that one file.
- `test_restore_at_a_dated_directory_brings_back_what_was_deleted_with_it`: `/d` deleted twice with different members.
- `test_two_dated_targets_of_one_restore_at_one_path_are_answered_in_order`.
- `test_a_dated_path_that_names_no_row_is_not_found`: a time nothing was deleted at, and the time of a row since restored.
- `test_delete_reports_the_dated_trash_path_of_what_it_deleted`: the `trash_path` of the row `delete` returns equals the `trash_path` of the row `ls` shows, and `restore` of it brings that body back after a second deletion.
- `test_the_plain_trash_path_still_names_the_newest`: the existing `:1576` and the trash-path half of `:1167`, unchanged.
- `test_two_rows_at_one_path_and_time_are_shown_one_at_a_time`: the tie is made by setting one row's `deleted_at` through the host, as `:1198` reaches the host today; the dated path names the higher generation, then the other once the first is destroyed.
- `test_a_lookalike_is_reported_at_its_dated_path`, by `stat`, `ls`, `grep`, `search` and the trashed hint; and `test_a_restore_to_a_dated_name_makes_a_lookalike_that_is_still_reached`.
- `test_grep_and_search_refuse_a_dated_trash_path`, newest or not, and `test_versions_at_a_dated_trash_path_is_not_found`.
- `test_two_deletions_of_one_path_expire_each_at_its_own_time`.

The listings, conformance:

- `test_the_trash_view_lists_every_deleted_row_the_older_ones_dated`: replaces `:1261`; `ls`, `tree` and `glob`, each row's path, `deleted_at` and `trash_path`, oldest first and the plain row last.
- `test_a_trash_listing_pages_through_the_deletions_of_one_path`: five deletions, `limit=2`; every row once, no row twice, each key the path of the last row shown.
- `test_a_plain_key_written_by_hand_skips_the_rest_of_a_name`.
- `test_a_restore_between_two_pages_loses_no_row_and_repeats_none`.
- `test_a_glob_over_both_sides_pages_with_three_deletions_beside_a_live_row`: drained at `limit=1`, equal to the unpaged listing.
- `test_ls_of_a_dated_directory_lists_what_was_deleted_with_it`, and the same for `tree`.
- `test_a_union_of_two_trash_listings_holds_each_deletion_once`.
- `test_an_older_row_too_long_to_date_is_left_out_with_one_warning_a_path`: 200 deletions of a 240-byte name made through the host, `limit=50`; one warning, with the count.

The kernel's order, in `tests/base/test_listing_cursor.py`:

- `test_a_trash_listing_with_dated_rows_drains_whole_through_the_facade`: three deletions of `/a.md`, one of `/a.txt` and two of `/Makefile`, on the root and on a storage mounted at `/data`; `ls`, `tree` and `glob` drained at `limit=1` and `limit=2` equal the unpaged listing, row for row and in its order.
- `test_ls_and_tree_of_a_dated_directory_answer_through_the_facade`.
- `test_delete_then_restore_of_its_trash_path_through_the_facade_under_a_mount`, and `test_the_ask_is_followed_to_its_listing_through_the_facade_under_a_mount`: the face tests the meeting with part 17 names.

The ask, conformance:

- `test_restore_by_own_path_is_refused_when_two_deletions_lie_there`: replaces the own-path half of `:1167`; the kind, the four data keys, and that nothing was restored.
- `test_the_pattern_of_the_ask_lists_every_deletion_of_that_path_alone`: for `a[1].md`, `what?.md`, `st*r.md` and a lookalike, each beside a sibling the unescaped pattern would match.
- `test_the_trash_path_of_the_ask_restores_the_newest`.
- `test_restore_by_own_path_restores_the_only_deletion`.
- `test_a_restore_held_to_a_vid_is_not_asked`: the newest row's vid restores it; an older row's vid answers `vfs.conflict`.
- `test_a_batch_restore_refuses_only_the_targets_with_two_deletions`: asserts what the other targets do against what a batch with one missing target does at `29591618`.

Rights:

- `tests/storage/database/test_trash.py::test_a_dated_path_tells_a_caller_with_no_right_nothing`: the leak test. For a named caller with no right at the path, the answers of `stat`, `read`, `restore` and `destroy` at the dated path of a row that exists equal, field for field, their answers at a dated path that names no row.
- `test_a_caller_that_owns_the_newest_alone_learns_nothing_of_the_older`: the same four verbs at the older row's dated path answer as at a dated path that names no row, and its listing shows one row, plain.
- `test_a_caller_that_owns_the_older_alone_reaches_it_by_its_dated_path`: it is shown its row dated, reaches it there, and is answered at the plain path as it is at `29591618`.
- `test_the_ask_counts_only_rows_the_caller_is_admitted_to`: a caller that owns one of two deletions and is admitted to no other restores its own by own path and is not asked.
- `tests/test_steps.py::test_a_step_at_a_dated_trash_path_reaches_the_stored_path`.
- `tests/base/test_policies.py::test_a_policy_on_a_name_refuses_its_plain_and_its_dated_trash_path_alike`: a policy that refuses any step reaching `/app/.env`; `read`, `stat`, `restore` and `destroy`.

Counts and plans, in `tests/storage/database/test_reads.py`, `test_trash.py` and `test_schemas.py`:

- `test_a_trash_listing_page_fetches_the_page_at_a_path_with_many_deletions`: 2,000 deletions of one path made through the host, `limit=50`; rows fetched is 51 and statements issued is one. Marked `slow`.
- `test_the_trash_listing_plans_hold_no_sort`: as `tests/storage/database/test_schemas.py:404` pins a plan today, for the listing of the deleted side, its resumed page, the dated lookup and the dated directory; no `TEMP B-TREE` and no `SCAN` on SQLite, and on the Postgres leg no `Sort` and no `Seq Scan`.
- `test_trashed_scan_arms_are_charged_the_binds_of_the_reading`: replaces `:1844`.
- `test_a_dated_lookup_of_10000_targets_is_one_statement_a_chunk`. Marked `slow`.
- `test_restore_by_own_path_reads_at_most_four_rows_a_target`: 10,000 own paths, two deletions each, by a named caller that owns none; at most two statements a chunk on the Postgres leg and four on SQLite, and every target is refused. Marked `slow`.

Elsewhere:

- `tests/results/test_rows.py::test_trash_path_is_rebased_beside_path`, through `with_mount` and back, and to `None` on overflow; `tests/results/test_results.py::test_the_trash_pattern_of_a_refusal_is_rebased_beside_its_trash_path`.
- `tests/results/test_result_laws.py`: the existing law over `KIND_CONTRACTS` covers the new kind. `tests/shell/test_refusal_words.py` pins that the kind is a child of `invalid` and has a contract, as `:410` does for `syntax`. `tests/test_package.py`: the kind raises `ValidationError`.
- `tests/storage/database/test_history.py::test_a_restore_and_a_destroy_at_a_dated_path_record_the_root_acted_on`.
- `tests/base/test_session_rewind.py` and `tests/base/test_session_rewind_files.py` pass unchanged.
- The pin on `SCHEMA_FORMAT_VERSION` passes unchanged, and the diff touches no table, column or index of `src/vfs/models/rows.py`.

## Scope

In, by path:

- `src/vfs/paths.py`: `dated_name`, `split_dated_name`, `dated_trash_path`, `pattern_address_of`, `listing_order`; `Address.deleted`; `address_of`; `MAX_STORED_PATH_LENGTH`, `MAX_STORED_NAME_LENGTH` and the creating verbs' check; the module docstring.
- `src/vfs/models/entry.py`: `EntryRow.trash_path` and its rebase.
- `src/vfs/result_errors.py`: `ErrorKind.ambiguous = "vfs.invalid.ambiguous"`, its contract, `TRASH_PATTERN_KEY` and its rebase. `src/vfs/exceptions.py`: its exception.
- `src/vfs/results/paging.py` and `src/vfs/cursor.py`: the order of decision 11.
- `src/vfs/steps.py`: `_trash_original`.
- `src/vfs/storage/backends/database/descent.py`, `point_reads.py`, `reads.py`, `listings.py`, `keyset.py`, `trash.py`, `scope.py`, `addressing.py`, `scoped_gate.py`, `backend.py`: the lookup by time, the delete's stamp, the value of decision 10, the order and keys, the dated directory, the ask, the refusals of decision 16, the call sites of decision 3.
- `src/vfs/base.py`: the docstrings of `delete`, `restore`, `destroy`, `ls`, `tree`, `glob`, `stat` and `read`.
- The tests named above, and `tests/support/storage_contract.py`.

Out:

- `grep` and `search` over older deleted rows: [its own spec](../2026-12-21-grep-and-search-in-the-trash-reach-every-deleted-row/spec.md).
- `versions`, and `read(version=N)`, of a deleted file at its trash path: [its own spec](../2026-12-21-the-versions-of-a-deleted-file-are-listed-at-its-trash-path/spec.md).
- The caller's address `/trash/...`: part 17 of spec 5, on its branch.
- A list of candidates inside the refusal of decision 14. The refusal names the pattern that lists them.
- A change to the session rewind.

What became of the source's ten requirements:

| Source requirement | Here |
|---|---|
| V1, `ls` of the trash lists both deleted roots | decision 10, by dated names and no new field |
| V2, `delete` returns what the listing shows | decision 9, `trash_path` |
| V3, a restore of one deletion leaves the others | decision 8 |
| V4, `destroy`, `stat`, `read`, `versions` on one deletion | decision 8 for the first three; `versions` is the second spec named above |
| V5, a call without the new argument behaves as at `29591618` | holds for every call at a trash path and every restore of a path deleted once; departs in decisions 10 and 14, both by the direction of 2026-12-21, and in decision 18's shorter longest name |
| V6, an unknown or unseen deletion is `not_found` | decision 8, as the plain path answers today, with the leak tests |
| V7, `grep` and `search` find every deleted root's text | not here: decision 16 and the first spec named above |
| V8, retention by each root's own delete time | decision 19, already so, one test |
| V9, the trash history records the deletion | decision 19, already so, one test |
| V10, no migration that rewrites rows | decision 20 |

## What the docs must say

- The docstrings of `restore`, `destroy`, `delete`, `ls`, `tree`, `glob`, `stat` and `read` in `src/vfs/base.py`: the dated trash path, `trash_path`, the order of a trash listing, the plain key that skips a name, and the refusal of decision 14 with what to do next: restore `vfs.trash_path` for the newest, or list with `vfs.trash_pattern`.
- The `ErrorKind` docstring and the kind's contract in `src/vfs/result_errors.py`.
- The module docstring of `src/vfs/paths.py`: the dated name, where it is read, and the two lengths a write keeps room for.
- `documentation/reference/glossary.md` and `glossary.json`: "dated trash path" and "deletion".
- `scripts/docs.sh check` is run, since docstrings change.

## Earlier decisions this reverses

- Decision 10 of [the deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), "the trash view shows the newest deleted row at each path", for `ls`, `tree` and `glob`. It stays for `grep` and `search`. Its reason was that a listing's key is a path and showing every row "needs a resumption key that is not a path"; a dated path is a path, so the reason no longer holds.
- One sentence of decision 9 of the same spec: an own-path restore puts the newest deleted root back. It now does so only where one deletion is reached (decision 14).
- The limit of 1,013 bytes on a stored path (`paths.py:50`) becomes 990, and a last name is limited to 232 bytes where it is limited to 255 (decision 18). Part 17's decision 9, on its branch, restates the 1,013.
- The time a delete stamps is no longer always the clock's (decision 5).
- The draft [a restore that names a vid brings back that deleted row](../2026-12-03-a-restore-that-names-a-vid-brings-back-that-deleted-row/spec.md). Its goal is met by a path. The ruling it was written against stands.
- The conformance tests at `tests/support/storage_contract.py:1167` (its own-path half) and `:1261`, and the counted test at `tests/storage/database/test_reads.py:1844`.

## Not checked

- Postgres. No statement here was run on it; the container this was written in has no server. The equality on a `timestamptz`, the seek of decision 10, the `LIMIT 2` under a lateral join, where a null `deleted_at` sorts, and the plans of the listing and of the dated directory are read from how SQLite plans them. The Postgres leg of the conformance suite and the plan pins are the check.
- The window of decision 5 on Postgres was reasoned and not run.
- The Windows clock. The 15.6 millisecond tick is from the review's reading and was not run; decision 5 does not depend on its size.
- The code between a pattern and its rows for `glob` (`reads.py:975`, the path terms and the scope) was not read line by line. Decision 14 states what the tree's tests show a pattern does today; the test of the ask's pattern is what holds it.
- How `tree` is drawn for a dated directory whose rows report paths beneath the plain name was not read in the renderer. The storage rows and the facade test are what pin it.
- Whether any restore step of the session rewind is sent with no vid. Where one is, and two deletions lie at its path, it would meet the refusal of decision 14 and report it as it reports any refused step (`rewind.py:1116`). The rewind's own tests are required to pass unchanged.
- The MCP wire adapter's projection of a row with a new field.
- Part 17's code on its branch. Only its spec was read.
- Whether any row of a real database is longer than decision 18's limits.
- The project that wrote the source. Its Undo was not read; the claim that `restore(change.trash_path)` serves it is from the source's own description.

## Choices to confirm

Each was settled on 2026-12-21 as a direction and not as a ruling, or is not settled by any ruling. The spec takes the side named and builds on it.

1. **Ask, or restore the newest and say so.** Taken: ask (decision 14). The other side restores the newest as today and adds a warning that carries the same data. Asking is the side that never restores a file the caller did not mean; the other is the side that changes nothing for a caller that always wants the newest. The change between them is one branch in `trash.py` and two tests.
2. **The stamp on the end of the name, or in front of the extension.** Taken: on the end (decision 2), because a rule that reads only the end of a name is right for every name with no further rule. In front of the extension keeps `report~<stamp>.md` ending in `.md` for a reader that judges a file by its name; it needs a longer rule, a name being dated only if writing the stamp back into the shorter name gives the same name, and the review's misread names are its test.
3. **Oldest first, or newest first.** Taken: oldest first (decision 12), because the index that exists serves it. Newest first needs the index rebuilt in descending order and format version 42, at no added cost to a write, and a database built before it must be provisioned again.
4. **`trash_path` as a field on the row, or only a function in `vfs.paths`.** Taken: the field (decision 9), so that an agent reading a row sees it. The function is there either way.
5. **The refusal names how to list, or carries the candidates.** Taken: it carries a pattern (decision 14). Carrying up to a few candidates saves a call and needs a list of paths in error data rebased at every mount seam.
6. **`grep` and `search` over older rows now, or after.** Taken: after (decision 16), because what hides an older row's text from them was not found in writing this spec.
7. **Room for the stamp kept at every write, or none kept.** Taken: kept (decision 18): the longest stored path falls from 1,013 to 990 bytes and the longest name from 255 to 232. It is the side that can be loosened later without breaking a caller. The other side keeps today's limits and leaves an older deletion of a longer name out of every listing.
8. **Every deletion in the directory's own listing, or the newest there and the rest listed by path.** Taken: every deletion (decision 10), by the direction of 2026-12-21. The other side keeps a directory's trash listing one row a name, as today, and lists the deletions of one name only through the pattern of decision 14; a name deleted 1,000 times a day then costs its directory's listing nothing, where here it costs 7,300 pages or one hand-written key.

## One line

Every deletion of a path is listed in the trash, the newest at the plain trash path and each older one under the same name with its delete time on the end, each can be read, restored or destroyed by that path, a restore of an own path with more than one deletion is refused with the pattern that lists them, and nothing is stored, migrated or kept by the application to make it so.
