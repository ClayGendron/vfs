# Every deletion of a path is listed in the trash and can be restored, the older ones under a dated name

A draft, written on 2026-12-21. It is not built. It was checked against `dev` at `29591618`, where every `path:line` below was read and every probe was run. It serves spec 7 of [the ten specs of 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md#7-a-files-history-is-complete-and-a-write-is-safe), "A file's history is complete and a write is safe", by a ruling of 2026-12-21 that takes the work that plan parked as "a restore that names a version" into 0.1.0. It was converted from an initial specification written outside this repository, "Keep Every Deletion of a Path Restorable in vfs", which named a deletion by an identifier passed in a new `deletion=` argument; that source was taken as evidence of the problem and not of the design. It supersedes the draft [a restore that names a vid brings back that deleted row](../2026-12-03-a-restore-that-names-a-vid-brings-back-that-deleted-row/spec.md). It rests on [the deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), all of whose landings are built, on a study of nine other systems in [prior-art.md](prior-art.md), and on six probes kept with their output in [probes/](probes/output.txt).

## The outcome wanted

A path can be deleted, written again and deleted again any number of times. Today only the newest of those deletions can be seen or brought back. After this work every one of them is listed in the trash, and every one can be read, restored or destroyed by a path. The application using vfs keeps nothing: no key, no identifier, no record of its own.

The newest deletion of `/a.md` stays at the trash path it has today, `/.vfs/trash/a.md`. Every older deletion is listed beside it under the same name with the time of its delete tacked on, in front of the extension: `/.vfs/trash/a~20261221T145912622302Z.md`. That dated path is permanent. It names the same deletion for as long as the deleted row exists, whatever is deleted or restored around it.

```text
delete  /a.md                      one row: path /a.md, deleted_at, trash_path /.vfs/trash/a~20261221T145912622302Z.md
write   /a.md, then delete it again
ls      /.vfs/trash                /.vfs/trash/a~20261221T145912622302Z.md   the older deletion
                                   /.vfs/trash/a.md                          the newest deletion
read    /.vfs/trash/a~20261221T145912622302Z.md      the older body
restore /a.md                      refused, vfs.invalid.ambiguous: two deletions lie at this path; data names the trash path that lists them
restore /.vfs/trash/a~20261221T145912622302Z.md      the older body is back at /a.md; the newer deletion is still in the trash
```

A restore that names the file's own path is asked which deletion is meant when more than one lies there, and is answered with a path from the listing. A restore of a path deleted once works as it does today.

## Builds on

- [A deleted row gives up its path](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), built on `dev`. Relied on: decision 1 (any number of deleted rows share a stored path), decision 7 (every lookup names its side, and a caller refused the newest row reaches the newest row it owns, by its own path only), decision 8 (a deleted row stays at the path it was deleted at), decision 9 (the restore ladder) and decision 17 (a trash-view row reports its trash path, and a result pairs rows by path alone). Departed from: decision 10 and one sentence of decision 9, named under Earlier decisions this reverses.
- [A row carries a vid and a change can require it](../2026-11-22-a-row-carries-a-vid-and-a-change-can-require-it/spec.md), built on `dev`. A vid stays a guard and selects nothing (decision 14).
- [One file is restored out of a deleted directory](../2026-11-24-one-file-is-restored-out-of-a-deleted-directory/spec.md), built on `dev`. A restore of a member at a dated path is that restore, on that member.
- [A rewind puts a session's files back](../2026-11-22-a-rewind-puts-a-sessions-files-back/spec.md), built on `dev`. Its restore steps name own paths and are held to vids where it holds them (`src/vfs/rewind.py:1337`, `:1341`); decision 14 keeps them as they are.
- [A deleted file is kept a year before it is destroyed for good](../2026-12-12-a-deleted-file-is-kept-a-year-before-it-is-destroyed-for-good/spec.md), specified on `dev` and not built (`SQLiteStorage` still defaults `trash_days` to 90). Nothing here depends on the period; the Cost section uses the year because it is the larger figure. Either order of build is sound.
- Part 17 of spec 5, "The trash is one view at `/trash`, and a deleted file is named there by its whole path", built on the open branch `a-tool-is-a-file-a-grant-names-and-exec-runs` and not on `dev`. Its decision 3 keeps the storage's trash address `/.vfs/trash/<stored path>` as it is and gives callers the address `/trash/<whole path from the root>`, mapped by two functions in `src/vfs/paths.py`. This spec is written in the storage's address throughout. The two meet in one place: the stamp of decision 2 sits inside the last name of the path, which part 17's mapping carries across untouched, and the row field of decision 8 holds a trash path, which the mapping must translate as it translates `path`. Neither waits for the other. Whichever lands second merges `src/vfs/paths.py` and adds one test that a dated address survives the mapping in both directions.

## Terms

- **Deletion**: one deleted row, as a caller meets it. A deleted root is a row a `delete` named; a member is a row deleted because it lay beneath one.
- **Stored path**: the path a row holds in the storage, `/a.md`. A deleted row keeps the stored path it was deleted at.
- **Plain trash path**: the trash head and the stored path, `/.vfs/trash/a.md`. It names the newest deleted row at the stored path, today and after this work.
- **Stamp**: the time of a delete written as `~` and 22 characters, `~20261221T145912622302Z`. It is UTC, to the microsecond, with no dot and no colon.
- **Dated name**: a name with a stamp in front of its extension, `a~20261221T145912622302Z.md`.
- **Dated trash path**: a trash path whose last name is dated. It names one deleted row for as long as that row exists.
- **Lookalike**: a stored name that already has the form of a dated name, because somebody wrote a file with that name.

## What the code does today

Read at `29591618` unless marked run. Run means a probe in [probes/](probes/output.txt), on an in-memory SQLite store.

- A delete stamps the root and every member with one `deleted_at`, and gives the root a `name_generation` so that the next row at the path does not collide (`src/vfs/storage/backends/database/trash.py:849`, `:1249`). Run (`p01.py`): the `deleted_at` on the row `delete` returns equals the `deleted_at` on the trash row to the microsecond.
- The newest deleted row at a path is the one ordered first by `deleted_at DESC, name_generation DESC` (`src/vfs/storage/backends/database/descent.py:523`). An index serves it: `ix_vfs_entries_trashed_path (path, deleted_at, name_generation)`, partial on deleted rows (`src/vfs/models/rows.py:529`).
- The trash view lists only that newest row. One term does it for `ls`, `tree`, `glob`, `grep` and `search`: `entry.c.id == _newest_id(entry, entry.c.path)` in `liveness_filters` (`descent.py:413`). Run (`p01.py`, `p02.py`, `p03.py`): after two deletions of `/a.md`, each of the five verbs shows one row, the second deletion.
- A point read at a trash path reads the newest deleted row and keys what it found by stored path (`src/vfs/storage/backends/database/point_reads.py:407` to `:425`). Run (`p01.py`): `read("/.vfs/trash/a.md")` returns the second body.
- A restore reaches the newest deleted row at each target, and a caller refused it reaches the newest row it owns (`descent.py:289`, `trash.py:911`). A vid given to it is compared after the row is reached (`trash.py:932`). Run (`p01.py`): `restore("/a.md", if_vid=<the vid the first delete returned>)` answers `vfs.conflict`; a plain `restore("/a.md")` brings back the second body, and only then does the trash show the first.
- Nothing a caller holds names the older deletion. The vid `delete` returns is the vid of the row before the delete, and the trash row has another (run, `p01.py`). `versions("/.vfs/trash/a.md")` answers `vfs.not_found` (run, `p01.py`).
- More than one layer drops the older row. Run (`p06.py`): with the newest-only term taken out for the length of the probe, `ls`, `glob`, `grep` and `search` still show one row at the path, because results are keyed by path further up (`src/vfs/storage/backends/database/listings.py:688`, `src/vfs/results/envelope.py:697`).
- A listing pages by a key that is a path, ordered by stored path, with a deleted row sorted just after a live row at the same stored path (`src/vfs/storage/backends/database/keyset.py:64`, `:206`, `:233`).
- A refusal already carries a trash path in its data: a `not_found` at an own path whose newest row is deleted carries `vfs.trashed`, `vfs.deleted_at` and `vfs.trash_path` (`descent.py:146`, `src/vfs/result_errors.py:31`), and the mount seam rebases `vfs.trash_path` beside `path` (`result_errors.py:552`).
- Three conformance tests pin the newest-only behaviour: `tests/support/storage_contract.py:1167`, `:1261` and `:1576`. One counted test pins the binds of the newest-only term: `tests/storage/database/test_reads.py:1844`.

## The problem

A path that is deleted, written again and deleted again holds two deleted rows, and vfs shows and restores only the second. The first cannot be listed, read, or brought back until the second has been restored or destroyed. A caller that wants the first has to restore the second, move it aside, and restore again; the session rewind does exactly that dance for its own files. An application with an Undo for each delete cannot build it: the second Undo restores the wrong file, and nothing `delete` returns names the right one.

This is not an edge. At the reference deployment 5,000 files are deleted a working day, and the design ceiling for one path is 1,000 deletions a day: an agent that rewrites a scratch file by delete and write produces it. With a deleted file kept a year, that one path holds about 365,000 deleted rows, of which one is reachable.

The initial specification asked for the fix as an identifier for each deletion, returned by `delete` and passed back in a new argument. Decided 2026-12-21: the application using vfs is not required to keep track of a key for a deletion. vfs manages its deletes and restores itself. That ruling removes the identifier: a deletion has to be something a caller can find by looking, which in vfs means a path.

## Decisions

1. **A deletion is named by a path, and by nothing else.** No verb gains an argument, and no identifier is handed out. Reason: the ruling of 2026-12-21 above, and the constitution, which forbids "hidden identifiers that callers must learn" (article 1.1) and requires that a row be fetched by "a path lookup ... never a hidden handle or opaque id" (article 1.3). Precedent: every one of the nine systems in [prior-art.md](prior-art.md) tells two deletions of one path apart by a time, a counter or an identifier the store already had, and none asks the application that deleted to keep a key. Departure: the source's `deletion=` argument on `restore`, `destroy`, `stat`, `read` and `versions` is not built.

2. **A dated name is the stored name with the stamp in front of its extension.** The stamp is `~`, then the delete time in UTC as `YYYYMMDD`, `T`, `HHMMSS`, six digits of microseconds, and `Z`: 23 bytes, for example `~20261221T145912622302Z`. The extension is the one `extract_extension` reads (`src/vfs/paths.py:759`): the text from the last dot, when that dot is not the first character. So `report.md` becomes `report~20261221T145912622302Z.md`, `a.tar.gz` becomes `a.tar~20261221T145912622302Z.gz`, and `Makefile`, `.bashrc` and a directory `d` have the stamp at the end. Two functions in `src/vfs/paths.py` own the form: `dated_name(name, deleted_at)` writes it and `split_dated_name(name)` reads it, returning the stored name and the time, or nothing when the name is not dated. A name is dated only when the 22 characters after its last `~` are a real time that writes back to the same characters; `a~20261341T000000000000Z.md` is a plain name. Reason: the time is the one fact that already tells two deletions of a path apart in the storage, to the microsecond, with an index on it; a path may hold `~`, digits and letters and may not hold a colon comfortably in a shell, so the form has no dot and no colon; the extension is kept so that a reader that judges a file by its extension still does. Precedent: `~` marks a kept copy in GNU's `name.~N~`; a time in the name is what HDFS and Nextcloud do; a suffix in front of the extension is what GLib (`a.2.tar.gz`) and Nextcloud's restore (`name (restored).ext`) do.

3. **A stamp is read in one place: the last name of a path under the trash head.** `address_of` (`src/vfs/paths.py:901`) gains the reading, and `Address` (`:870`) gains a third field, `deleted: datetime | None`, with `stored` holding the path with the stamp taken out. `/.vfs/trash/d/a~20261221T145912622302Z.md` is `Address("/d/a.md", True, <that time>)`. A stamp in a name that is not the last is not read. A stamp is never read in an own path: `/a~20261221T145912622302Z.md` is a live file with that name. A stamp is never read in a pattern: a new function `pattern_address_of(value)` returns what `address_of` returns today, and the call sites that hand `address_of` a pattern move to it. Reason: `address_of(...).stored` is what the gates, the rights and the busy guard read, in more than thirty modules; with the reading inside `address_of` every one of them judges a dated path at its true stored path without being changed, and a caller that forgets the new field reads the newest row, never a row at a wrong path.

4. **A dated trash path names the deleted row at that stored path whose `deleted_at` is that time.** The lookup is an equality on `(path, deleted_at)` on the deleted side, served by `ix_vfs_entries_trashed_path`. It names a root or a member alike: a member carries its root's `deleted_at`, so a file deleted with its directory has a dated path of its own. Where more than one row has that path and that time, it names the one with the highest `name_generation`. Reason: this is the lookup the 2026-12-03 ruling found missing for a vid ("no index leads from a vid to a row"); for a time the index exists. Run (`p04.py`): three deletions of `/a.md` have three distinct times, each `(path, deleted_at)` returns one row, a member is found at its root's time, and SQLite plans the lookup as `SEARCH vfs_entries USING INDEX ix_vfs_entries_trashed_path (path=? AND deleted_at=?)`.

5. **Two deletions of one path in one microsecond are shown one at a time.** The row with the higher `name_generation` has the dated path. The other is not listed and has no path of its own until the first is restored or destroyed; then it has the dated path. Reason: a path must name one row (constitution article 1.2). Such a pair needs two calls, a write between them, and clocks that disagree by exactly the interval between the calls, so the rule is there to be defined and tested, not to be met. Precedent: Nextcloud nudges the second deletion's time by a second and HDFS loops until a millisecond is free; both change the time recorded, and vfs's `deleted_at` is also what retention reads, so it is not changed here.

6. **The plain trash path names the newest deleted row, as today.** `stat`, `read`, `restore` and `destroy` at `/.vfs/trash/a.md` do what they do at `29591618`. Reason: the path a caller already holds keeps its meaning, and the newest deletion is the one most often wanted. Consequence: the newest row has two paths, the plain one, which moves to the next row when this one is restored or destroyed, and its dated one, which does not move.

7. **`stat`, `read`, `restore` and `destroy` at a dated trash path act on the row it names.** Each does to that row what it does today to the newest row at a plain trash path, by the same code and under the same judgement of rights: the dated path changes which row is reached and nothing about how it is judged. A restore of a dated root brings back that root and the rows deleted with it, down the ladder of decision 9 of the deletes spec, and leaves every other deletion of the path in the trash. A restore of a dated member is the restore of one file out of a deleted directory. A destroy of a dated root removes that root and its set; a destroy of a dated member answers as it does at a plain path (`trash.py:638`). A row returned by `stat` or `read` reports the path the caller named. A dated path that names no row, or a row the caller is not admitted to, answers as a plain trash path does today in the same case, and the two cases answer alike wherever they answer alike today. A dated path whose row has since been restored names no row. `restore` keeps its `to=`, `parents=`, `if_vid=` and `if_vids=`.

8. **Every row of the trash view, and every row `delete` returns, carries `trash_path`: the row's dated trash path.** It is a new optional field on `EntryRow` (`src/vfs/models/entry.py:548`), `None` on a live row. It is computed from the row's stored path and `deleted_at` where the row is observed, and costs no read. `Row.with_mount` and `without_mount` (`entry.py:405`, `:409`) rebase it beside `path`; a value that would pass `MAX_PATH_LENGTH` when rebased becomes `None`. Reason: the plain path of the newest row stops naming it when something newer is deleted, and the row should say what will keep naming it; and `delete` can then say where what it deleted went, which makes an exact Undo `restore(change.trash_path)` without the application having had to keep anything it was not handed. Precedent: `EdgeRow` rebases two paths (`entry.py:819`), and the refusal data key `vfs.trash_path` is rebased the same way (`result_errors.py:552`).

9. **`ls`, `tree` and `glob` in the trash view list every deleted row.** The newest row at a stored path is reported at its plain trash path. Every older row is reported at its dated trash path. The newest-only term of `liveness_filters` leaves these three verbs. In its place each fetched row carries one value, read by one seek on the same index: the `deleted_at` of the next newer row at its path, in `(deleted_at, name_generation)` order. Where that value is null the row is the newest and is reported plain. Where it equals the row's own `deleted_at` the row is the hidden one of decision 5 and is dropped. Otherwise the row is reported dated. The reported path is given to a row where it is fetched, and every map of the trash side that is keyed by path is keyed by the reported path. Reason: a ruling of direction on 2026-12-21, that each deletion of a path is listed with its date; reported paths stay unique, so set algebra, handed rows and paging keep working with no new field to pair on. Run (`p05.py`): the value reads as newest, older and tied on three deletions of one path and on a tie made by hand, and SQLite plans it as one `SEARCH ... USING COVERING INDEX ix_vfs_entries_trashed_path (path=? AND deleted_at>?)` a row, the seek the newest-only term makes today.

10. **The deletions of one path are listed oldest first, and the plain row last.** A trash listing is ordered by stored path, then by delete time ascending. The statement orders by `path, deleted_at, name_generation`, which is the order of the index, so no row is sorted. A page key is, as today, the path of the last row on the page as reported (`keyset.py:206`). A dated key resumes strictly after its `(stored path, delete time)`, written so that the index seeks it: `path >= :p AND (path > :p OR deleted_at > :t)`. A plain key resumes after every row at its stored path. The position `page_order` gives a deleted row (`keyset.py:233`) gains the stamp after the tie byte, and a plain path sorts after every stamp. Reason: the index is ascending in `deleted_at`, and neither engine walks an index ascending in one column and descending in the next. Run (`p05.py`): ordered newest first, SQLite adds `USE TEMP B-TREE FOR LAST 2 TERMS OF ORDER BY`, which sorts every deleted row at a path before it returns one, 365,000 rows at the design ceiling for a page of fifty; ordered oldest first the plan is the index alone, and the resumed page is a `SEARCH`. With the plain row last, a plain key is safe under change: a row restored between two pages moves no row across the key.

11. **`ls` and `tree` at a dated directory list what was deleted with it.** `ls("/.vfs/trash/d~20261221T145912622302Z")` lists the rows one level beneath `/d` that belong to that deletion, and `tree` lists them at every depth. The rows are those with the dated row's `trash_root_id` and a path beneath its stored path, read through `ix_vfs_entries_trash_root_path (trash_root_id, path)` (`rows.py:539`). Each is reported at its own trash path as decision 9 gives it, which is beneath `/.vfs/trash/d/` and not beneath the dated name. `ls` and `tree` at a plain trash directory list, as today, every deleted row beneath that stored path whichever deletion it belongs to, with decision 9's older rows now among them. Reason: a deleted directory has to be seen before one of two is chosen; one row keeps one reported path in every listing, so a union of two listings never holds a row twice. Run (`p05.py`): the read plans as `SEARCH ... USING INDEX ix_vfs_entries_trash_root_path (trash_root_id=? AND path>? AND path<?)`.

12. **A pattern in the trash view is matched against the stored path.** `glob("/.vfs/trash/**/*.md")` matches a deleted row by its stored path and reports it by decision 9. So `glob("/.vfs/trash/a.md")` lists every deletion of `/a.md`, and that is the listing the refusal of decision 13 points to. A stamp written in a pattern is ordinary text and matches a lookalike or nothing. Reason: this is what a pattern is matched against today; matching the reported name as well would make a pattern's answer depend on what else is deleted.

13. **A restore by own path is refused when more than one deletion lies there, and says where they are listed.** `restore("/a.md")` reads, for each own-path target, the two newest deleted rows at the path and the two newest the caller owns there, and keeps those the caller is admitted to, by the judgement `reached_deleted` applies today (`descent.py:289`). One row kept: it is restored, as today. None: today's refusal. More than one: the target is refused with a new kind, `vfs.invalid.ambiguous`, whose data is the trashed hint of `descent.py:146` for the newest kept row: `vfs.trashed`, `vfs.deleted_at` and `vfs.trash_path`, the plain trash path. Its entry in `KIND_CONTRACTS` reads: phrase "Ambiguous", retry class never, hint "List the path in data['vfs.trash_path'] with glob, then name one of its rows.", path "the path that names more than one entry". The detail is "more than one deletion lies at this path". The other targets of the call are treated as a call with one refused target treats them today. Reason: a ruling of direction on 2026-12-21, that a restore of a path with more than one deletion is asked which one is meant; a wrong restore of the newest is silent and looks like success, and a refusal costs one listing. The count is taken only over rows the caller is admitted to, so a caller is never told of a deletion it may not see. Four limited reads a target is the bound, whatever lies at the path. Precedent: `trash-restore PATH` in trash-cli lists the candidates with their dates and asks for one; no other system studied picks among several without being told. Departure: the sentence of decision 9 of the deletes spec that an own-path restore "puts the newest deleted root back" now holds only where one deletion is reached.

14. **A restore held to a vid is not asked, and a vid still selects nothing.** A target of `restore` that has a vid in `if_vid` or `if_vids` reaches the newest row as today and is compared with the vid as today. Reason: the ruling of 2026-12-03 stands ("A vid given to `restore` guards the row reached, and selects none"): a caller that names a vid has said which row it expects, and is refused with `vfs.conflict` when the newest is not it. The session rewind restores by own path held to a vid, and is not changed.

15. **`grep`, `search` and `versions` are left as they are, and refuse a dated path.** `grep` and `search` in the trash view keep the newest-only term and read the newest deleted row at each stored path. A dated trash path among their `paths` is refused with `vfs.invalid`, detail "a dated trash path is read with read". `versions` at any trash path answers `vfs.not_found` as today. Reason: `p06.py` shows that the text of an older deleted row is not found even with the newest-only term removed, so what stands between an older row and a search is not read yet; the refusal keeps a dated path from being answered with the newest row's text. The work is written as [its own spec](../2026-12-21-grep-and-search-in-the-trash-reach-every-deleted-row/spec.md), and versions as [another](../2026-12-21-the-versions-of-a-deleted-file-are-listed-at-its-trash-path/spec.md).

16. **A lookalike is reached by its dated path only.** A deleted row whose stored name already has the dated form is reported at its dated trash path even when it is the newest, because its plain trash path would be read as another row. Its name then carries two stamps, and the last is the one read: `a~20250101T000000000000Z~20261221T145912622302Z.md` is the row stored at `a~20250101T000000000000Z.md`. The trashed hint of `descent.py:146` gives such a row's dated path as `vfs.trash_path`. A live file with such a name is untouched: own paths are never read for a stamp. No name is refused at creation. Reason: the reading is then decided by the text alone and never by what happens to exist, and no rule is added to what a file may be called.

17. **No length is reserved; a row whose dated path would be too long is not listed while it is older.** A dated path is 23 bytes longer than the plain one. Where it would pass `MAX_PATH_LENGTH` (1,024 bytes, a stored path over 990) or its last name would pass `MAX_SEGMENT_LENGTH` (255 bytes, a name over 232), the row has no dated path: its `trash_path` is `None`, it is reported at its plain path while it is the newest, and while it is older a listing leaves it out and carries one `vfs.unaddressable` warning with the too-long path under `data["vfs.overflow"]["local_path"]`. Such a row is reached as every older row is reached today, by restoring or destroying what lies in front of it. Reason: the other choice lowers `MAX_STORED_PATH_LENGTH` to 990 and the longest name to 232 bytes for every write, a rule on live names for the sake of the trash. Precedent: a row too long to address through a mount is left out with this warning (`src/vfs/results/envelope.py:1094`).

18. **The trash history and retention are not changed.** A restore or a destroy at a dated path records the `entry_id` of the root it acted on in `vfs_trash_history_entries`, as every restore and destroy does (`rows.py:1009`). Retention already judges each root by its own `deleted_at`. Each gets one test.

19. **No table, column or index changes, and `SCHEMA_FORMAT_VERSION` stays 41.** Every read above is served by an index that exists. A database built at `29591618` is served without a migration, and its older deletions are listed from the first call. Reason: nothing new is stored; a dated path is a way of writing two columns the row already has.

20. **The work lands as three commits on one pull request, in this order.** First, the dated path: decisions 2 to 8 and 14 to 19, with the point verbs. Second, the listings: decisions 9 to 12. Third, the ask: decision 13. Each commit leaves the suite green. The ask lands last because its refusal points at a listing that must already show every deletion.

## Cost

Each line names the multiplier of the reference deployment it rides on.

- **A trash listing, per verb call.** One statement a page a stream, as today. Each fetched row costs one index seek for the value of decision 9, where the newest-only term costs one today. The order is the index's. A page of 50 at a path holding 365,000 deletions reads 51 rows. The trash head's `ls` reads every tombstoned root of the mount, as its docstring already says (`listings.py:722`); it now returns the older roots too, about 450,000 rows standing at the reference figures, a page at a time.
- **A point verb at a dated path, per verb call.** One equality seek a target, in the chunked driven statement that reads the newest row today (`descent.py:533`), with one more bind a target for the time. At 10,000 targets that is the same number of statements as today.
- **A restore by own path, per verb call.** At most four limited seeks a target where there are two today, in the same chunked statements. A restore is a person's act; a batch of 10,000 own paths is four driven statements a chunk.
- **A delete, per file write.** No statement is added. `trash_path` is arithmetic on two values the delete already holds.
- **Rebuild, index visit, corpus.** Nothing is added.
- **Locks.** None is added. No read waits on a writer. The listing reads committed rows as it does today.
- **Memory.** Nothing grows with the corpus. A refusal of decision 13 carries three small values.

## Left as it is

- The vid. It is compared and never taken apart, and it selects no row.
- The storage's trash head `/.vfs/trash`, the trash history tables, the retention pass and its period.
- The own-path fallback of decision 7 of the deletes spec: a caller refused the newest row reaches the newest it owns, by its own path only. A trash path, plain or dated, has no fallback, as today.
- `write`, `edit`, `move`, `copy` and `delete` at any trash path: refused as today, dated or not.
- `grep`, `search` and `versions` (decision 15).
- The session rewind. It keeps the steps by which it reaches a row buried under a newer deletion. Restoring by the dated path would shorten them, and is not needed for this work.
- `name_generation`. It still never leaves the storage.

## Tests

Written first, each seen failing. "Conformance" is a method of `tests/support/storage_contract.py`, which `tests/storage/test_conformance.py` runs on the memory store, on SQLite and on the Postgres leg (`VFS_TEST_POSTGRES_URL`); every conformance test below must pass on the Postgres leg before the pull request is marked ready, since no statement of this spec was run on Postgres in writing it. Counts are of statements issued or rows fetched, read from a spy on the session; no test reads a clock.

The dated name, in `tests/test_paths.py`:

- `test_a_dated_name_has_the_stamp_before_the_extension`: `report.md`, `a.tar.gz`, `Makefile`, `.bashrc`, `d`, and a name with multi-byte characters.
- `test_a_dated_name_reads_back_to_its_name_and_time`: every name above, written and read, returns the same name and the same time to the microsecond.
- `test_a_name_that_is_not_a_real_time_is_a_plain_name`: month 13, 21 characters, lower-case `z`, no `~`.
- `test_a_stamp_is_read_only_in_the_last_name_under_the_trash_head`: an own path, a middle name, and the last name.
- `test_a_pattern_is_never_read_for_a_stamp`: `pattern_address_of` on a dated text returns it whole.
- `test_the_last_stamp_of_a_lookalike_is_the_one_read`.

The point verbs, conformance:

- `test_a_dated_trash_path_reaches_the_row_deleted_at_that_time`: three deletions of `/a.txt`; `stat` and `read` at each dated path return each body, and each row reports the path named.
- `test_restore_at_a_dated_path_brings_back_that_deletion_and_leaves_the_others`: the middle of three; the row counts at the path before and after.
- `test_destroy_at_a_dated_path_removes_that_deletion_and_leaves_the_others`.
- `test_a_dated_path_reaches_a_member_of_a_deleted_directory`, and its restore brings back that one file.
- `test_restore_at_a_dated_directory_brings_back_what_was_deleted_with_it`: `/d` deleted twice with different members.
- `test_a_dated_path_that_names_no_row_is_not_found`: a time nothing was deleted at, and the time of a row since restored.
- `test_delete_reports_the_dated_trash_path_of_what_it_deleted`: the `trash_path` of the row `delete` returns equals the `trash_path` of the row `ls` shows, and `restore` of it brings that body back after a second deletion.
- `test_the_plain_trash_path_still_names_the_newest`: the existing `:1576` and the trash-path half of `:1167`, unchanged.
- `test_two_deletions_in_one_microsecond_are_shown_one_at_a_time`: the tie is made by setting one row's `deleted_at` through the host, as `:1198` reaches the host today.
- `test_a_lookalike_is_reported_at_its_dated_path`.
- `test_grep_and_search_refuse_a_dated_trash_path`, and `test_versions_at_a_dated_trash_path_is_not_found`.
- `test_two_deletions_of_one_path_expire_each_at_its_own_time`.

The listings, conformance:

- `test_the_trash_view_lists_every_deleted_row_the_older_ones_dated`: replaces `:1261`; `ls`, `tree` and `glob`, each row's path, `deleted_at` and `trash_path`, oldest first and the plain row last.
- `test_a_trash_listing_pages_through_the_deletions_of_one_path`: five deletions, `limit=2`; every row once, no row twice, each key the path of the last row shown.
- `test_a_restore_between_two_pages_loses_no_row_and_repeats_none`.
- `test_ls_of_a_dated_directory_lists_what_was_deleted_with_it`, and the same for `tree`.
- `test_a_literal_pattern_lists_every_deletion_of_its_path`.
- `test_a_union_of_two_trash_listings_holds_each_deletion_once`.
- `test_an_older_row_too_long_to_date_is_left_out_with_a_warning`: a 240-byte name deleted twice.

The ask, conformance:

- `test_restore_by_own_path_is_refused_when_two_deletions_lie_there`: replaces the own-path half of `:1167`; the kind, the three data keys, and that nothing was restored.
- `test_restore_by_own_path_restores_the_only_deletion`.
- `test_a_restore_held_to_a_vid_is_not_asked`: the newest row's vid restores it; an older row's vid answers `vfs.conflict`.
- `test_a_batch_restore_refuses_only_the_targets_with_two_deletions`: asserts what the other targets do against what a batch with one missing target does at `29591618`.

Rights, in `tests/storage/database/test_trash.py`:

- `test_a_dated_path_tells_a_refused_caller_nothing_a_plain_path_does_not`: the leak test. For a named caller with no right at the path, the answers of `stat`, `read`, `restore` and `destroy` at the dated path of a row that exists equal, field for field, their answers at a dated path that names no row.
- `test_the_ask_counts_only_rows_the_caller_is_admitted_to`: a caller that owns one of two deletions and is admitted to no other restores its own by own path and is not asked.
- `test_a_trash_listing_shows_a_caller_only_the_deletions_it_may_see`.

Counts, in `tests/storage/database/test_reads.py` and `test_trash.py`:

- `test_a_trash_listing_page_fetches_the_page_at_a_path_with_many_deletions`: 2,000 deletions of one path made through the host, `limit=50`; rows fetched is 51 and statements issued is one. Marked `slow`.
- `test_trashed_scan_arms_are_charged_the_binds_of_the_reading`: replaces `:1844`.
- `test_a_dated_lookup_of_10000_targets_is_one_statement_a_chunk`. Marked `slow`.
- `test_restore_by_own_path_reads_at_most_four_rows_a_target`: 10,000 own paths, two deletions each; statements issued equals four a chunk, and every target is refused. Marked `slow`.

Elsewhere:

- `tests/results/test_rows.py::test_trash_path_is_rebased_beside_path`, through `with_mount` and back, and to `None` on overflow.
- `tests/results/test_result_laws.py`: the existing law over `KIND_CONTRACTS` covers the new kind; `tests/shell/test_refusal_words.py` gains its word.
- `tests/storage/database/test_history.py::test_a_restore_and_a_destroy_at_a_dated_path_record_the_root_acted_on`.
- `tests/base/test_session_rewind.py` and `tests/base/test_session_rewind_files.py` pass unchanged.
- The pin on `SCHEMA_FORMAT_VERSION` passes unchanged, and the diff touches no table, column or index of `src/vfs/models/rows.py`.

## Scope

In, by path:

- `src/vfs/paths.py`: `dated_name`, `split_dated_name`, `dated_trash_path`, `pattern_address_of`; `Address.deleted`; `address_of`; the module docstring.
- `src/vfs/models/entry.py`: `EntryRow.trash_path` and its rebase.
- `src/vfs/result_errors.py`: `ErrorKind.ambiguous = "vfs.invalid.ambiguous"` and its contract.
- `src/vfs/storage/backends/database/descent.py`, `point_reads.py`, `reads.py`, `listings.py`, `keyset.py`, `trash.py`, `scope.py`, `addressing.py`: the lookup by time, the value of decision 9, the order and keys, the dated directory, the ask, the refusals of decision 15.
- `src/vfs/base.py`: the docstrings of `delete`, `restore`, `destroy`, `ls`, `tree`, `glob`, `stat` and `read`.
- The tests named above, and `tests/support/storage_contract.py`.

Out:

- `grep` and `search` over older deleted rows: [its own spec](../2026-12-21-grep-and-search-in-the-trash-reach-every-deleted-row/spec.md).
- `versions`, and `read(version=N)`, of a deleted file at its trash path: [its own spec](../2026-12-21-the-versions-of-a-deleted-file-are-listed-at-its-trash-path/spec.md).
- The caller's address `/trash/...`: part 17 of spec 5, on its branch.
- A list of candidates inside the refusal of decision 13. The refusal names where they are listed.
- A change to the session rewind.

What became of the source's ten requirements:

| Source requirement | Here |
|---|---|
| V1, `ls` of the trash lists both deleted roots | decision 9, by dated names and no new field |
| V2, `delete` returns what the listing shows | decision 8, `trash_path` |
| V3, a restore of one deletion leaves the others | decision 7 |
| V4, `destroy`, `stat`, `read`, `versions` on one deletion | decision 7 for the first three; `versions` is the second spec named above |
| V5, a call without the new argument behaves as at `29591618` | holds for every call at a trash path and every restore of a path deleted once; departs in decisions 9 and 13, both by the direction of 2026-12-21 |
| V6, an unknown or unseen deletion is `not_found` | decision 7, as the plain path answers today, with the leak test |
| V7, `grep` and `search` find every deleted root's text | not here: decision 15 and the first spec named above |
| V8, retention by each root's own delete time | decision 18, already so, one test |
| V9, the trash history records the deletion | decision 18, already so, one test |
| V10, no migration that rewrites rows | decision 19 |

## What the docs must say

- The docstrings of `restore`, `destroy`, `delete`, `ls`, `tree`, `glob`, `stat` and `read` in `src/vfs/base.py`: the dated trash path, `trash_path`, the order of a trash listing, and the refusal of decision 13 with what to do next.
- The `ErrorKind` docstring and the kind's contract in `src/vfs/result_errors.py`.
- The module docstring of `src/vfs/paths.py`: the dated name, and where it is read.
- `documentation/reference/glossary.md` and `glossary.json`: "dated trash path" and "deletion".
- `scripts/docs.sh check` is run, since docstrings change.

## Earlier decisions this reverses

- Decision 10 of [the deletes spec](../2026-11-24-a-deleted-row-gives-up-its-path/spec.md), "the trash view shows the newest deleted row at each path", for `ls`, `tree` and `glob`. It stays for `grep` and `search`. Its reason was that a listing's key is a path and showing every row "needs a resumption key that is not a path"; a dated path is a path, so the reason no longer holds.
- One sentence of decision 9 of the same spec: an own-path restore puts the newest deleted root back. It now does so only where one deletion is reached (decision 13).
- The draft [a restore that names a vid brings back that deleted row](../2026-12-03-a-restore-that-names-a-vid-brings-back-that-deleted-row/spec.md). Its goal is met by a path. The ruling it was written against stands.
- The conformance tests at `tests/support/storage_contract.py:1167` (its own-path half) and `:1261`, and the counted test at `tests/storage/database/test_reads.py:1844`.

## Not checked

- Postgres. No statement here was run on it; the container this was written in has no server. The equality on a `timestamptz`, the row-value comparison of decision 9, and the plans of the listing and of the dated directory are read from how SQLite plans them. The Postgres leg of the conformance suite is the check, and the counted tests count statements and rows on both engines.
- The code between a pattern and its rows for `glob` (`reads.py:975`, the path terms and the scope) was not read line by line. Decision 12 states what the tree's tests show a pattern does today; the test of a literal pattern is what holds it.
- How `tree` is drawn for a dated directory whose rows report paths beneath the plain name was not read in the renderer. The storage rows are what the tests pin.
- Whether any restore step of the session rewind is sent with no vid. Where one is, and two deletions lie at its path, it would meet the refusal of decision 13 and report it as it reports any refused step (`rewind.py:1116`). The rewind's own tests are required to pass unchanged.
- The shell: whether a word of the shell calls `restore` or `destroy`, and how it quotes `~` inside a word, was not read.
- The MCP wire adapter's projection of a row with a new field.
- Part 17's code on its branch. Only its spec was read.
- The project that wrote the source. Its Undo was not read; the claim that `restore(change.trash_path)` serves it is from the source's own description.
- Clocks. `deleted_at` is taken from the caller's process; two processes whose clocks disagree can make the newest row by time not the last one deleted. That is so today and is not changed.

## Choices to confirm

Each was settled on 2026-12-21 as a direction and not as a ruling, or is not settled by any ruling. The spec takes the side named and builds on it.

1. **Ask, or restore the newest and say so.** Taken: ask (decision 13). The other side restores the newest as today and adds a warning that names the trash path where older deletions lie. Asking is the side that never restores a file the caller did not mean; the other is the side that changes nothing for a caller that always wants the newest. The change between them is one branch in `trash.py` and two tests.
2. **The stamp in front of the extension, or at the end of the name.** Taken: in front (decision 2). At the end is simpler to read back and is what HDFS and Nextcloud do; in front keeps `*.md` and every reader of an extension working on a dated name.
3. **Oldest first, or newest first.** Taken: oldest first (decision 10), because the existing index serves it and a new one would be a schema change at 0.1.0. Newest first needs an index on `(path, deleted_at DESC)` and a format version of 42.
4. **`trash_path` as a field on the row, or only a function in `vfs.paths`.** Taken: the field (decision 8), so that an agent reading a row sees it. The function is there either way.
5. **The refusal names where to list, or carries the candidates.** Taken: it names the plain trash path (decision 13). Carrying up to a few candidates saves a call and needs a list of paths in error data rebased at every mount seam.
6. **`grep` and `search` over older rows now, or after.** Taken: after (decision 15), because what hides an older row's text from them was not found in writing this spec.
7. **No length reserved, or 23 bytes reserved at every write.** Taken: none reserved (decision 17).

## One line

Every deletion of a path is listed in the trash, the newest at the plain trash path and each older one under the same name with its delete time in front of the extension, each can be read, restored or destroyed by that path, a restore of an own path with more than one deletion is refused with where they are listed, and nothing is stored, migrated or kept by the application to make it so.
