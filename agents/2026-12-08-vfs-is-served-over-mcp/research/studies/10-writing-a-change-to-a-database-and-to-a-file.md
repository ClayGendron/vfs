# 10: Writing a change to a database and to a file

Asked: how a change made through vfs (a write, an edit, a move, a copy, a delete, a restore, a mode change) should be written to `.vfs/storage.db` and to the file on the disk, with no transaction that spans both, while other programs go on changing the same files; and what the design must handle. [The plan](../../plan.md) gives the result to spec 6, with spec 4's record per file and spec 5's watcher as its neighbours. Read on 2026-12-08: the tree at `c6a16bb4` plus this work folder (`src/vfs/base.py`, `storage/protocol.py`, `offload.py`, `result_errors.py`, `paths.py`, and the commit, write, trash, topology, mode, version, replay and attempt modules under `src/vfs/storage/backends/database/`, cited below by file name alone); four clones, `git` (`dbf0ae4b`, GPL-2.0, cloned by another study), `syncthing` (`4c765892`, MPL-2.0), `rclone` (`7b2cb79d`, MIT) and `mutagen` (`6ccfeaaf`, MIT; its `sspl` directory was not read); and SQLite's `src/os_unix.c` at `d0f9199c` with CPython 3.13's `Doc/library/os.rst`, `Doc/library/tempfile.rst` and `Modules/posixmodule.c`, each fetched from `raw.githubusercontent.com`. Nine probes ran on one machine: Linux 6.18.44 x86_64, 4 cores, 16 GB, ext4 on a virtual disk mounted `relatime,nobarrier`, user 0, Python 3.13.18; the timestamp probe ran on tmpfs and ramfs as well. A bare `x.out` is an output in [experiments/10-write-through/outputs](experiments/10-write-through/outputs/), and its script is in [scripts](experiments/10-write-through/scripts/) beside it. "Another writer" below is any program other than vfs that changes the folder: an editor, a build, git.

## The answer

Commit the database first, write the file second, and write the record of what was last seen on the disk last. Then every stop between two steps leaves a state that one three-way comparison reads correctly, and the repair is the same act as the write. The database commit is the intent record: it is atomic with the change, durable, and it holds the body. Writing the file first is what git, Syncthing, Mutagen and rclone do, and they can because the content is already safe somewhere else; for vfs the database is that somewhere else. A storage subclass can do all of it from outside the transaction: it sees the arguments before the call and the changed rows after it, and nothing in between. The file is replaced whole through a temporary file and a rename, which is atomic and costs twelve system calls, and which drops the target's owner, extended attributes and hard links and its mode unless the mode is copied. A change on the disk that vfs has not seen is detected by comparing a stat record before the replace; a small window remains, and one Linux call closes it. vfs's own write is told from another writer's by the content hash of the row, with the stat record as the shortcut that avoids reading the file. Timestamps alone fail on a coarse clock: on ramfs 1,994 of 2,000 same-size changes were invisible.

## 1. How vfs commits a change today, and what a subclass sees

- **One place commits.** Every changing method of `DatabaseStorage` builds a closure over a session and hands it to `_mutate`, which opens the session, runs the closure, and commits only when the answer is a success. READ `backend.py:1634-1689`; the commit is `:1680`, through the guarded `commit` of `commits.py:63-79`. `write`, `edit` and `mkdir` reach it through `_execute_file_write` (`backend.py:1545-1549`); `delete`, `restore`, `move`, `copy`, `chmod` and an append through `_execute_topology` (`:1619-1632`). The kernel sends a batch as one call per mount and never sees a transaction. READ `base.py:2812-2826`, `:3158-3159`, `protocol.py:39-40`. One call commits whole or not at all at any batch size. READ `protocol.py:59-71`, `:137-156`.
- **Counts.** EXECUTED `a_commit_path.out`, on a `SQLiteStorage` in a temporary folder; commits are counted at the `mutate:before-commit` seam; statement counts include the rights reads and moved by up to six between two runs.

| Call | Statements | Commits | Rows answered |
|---|---|---|---|
| `write`, one new file | 29 | 1 | 1 `created` |
| `write`, overwrite | 23 | 1 | 1 `updated` |
| `write`, the body the file holds | 11 | 1 | 1 `unchanged` |
| `write`, stale `if_vid` | 17 | 0 | none; `conflict` with the `version` and `vid` there now |
| `edit` | 20 | 1 | 1 `updated` |
| `chmod` | 12 | 1 | 1 `updated` |
| `move` or `copy`, one file | 32, 30 | 1 | 1, the destination |
| `delete`, `restore`, one file | 14, 22 | 1 | 1 |
| `write`, 10,000 new files in 100 new directories | 58 | 1 | 10,000 |
| `write`, 10,000 overwrites | 33 | 1 | 10,000 |
| `write`, 9,999 good entries and one bad | 13 | 0 | none; `wrong_kind` |
| `delete`, then `restore`, of the directory of 10,000 | 18, 19 | 1 each | 1 each, the directory |

- **A precondition** is judged inside the transaction from its own snapshot, and a refusal commits nothing. READ `writes.py:197-201`, `staging.py:524`; EXECUTED above.
- **A request key sent again** is answered from the kept answer by a read, before any writer. READ `replays.py:312-346`. EXECUTED: no commit, the same rows, one `vfs.replayed` record. The answer is kept in the transaction of its change (`backend.py:146-148`). `chmod` takes no key (`backend.py:816-823`, `ops.py:116-121`).
- **A retry** restarts the whole closure, up to four attempts. READ `core.py:181-218`. EXECUTED: a `StaleSnapshot` staged at the `write:before-apply` seam ran the body twice and committed once. A commit whose outcome is unknown is not run again and answers `vfs.unavailable.in_doubt` (`commits.py:1-15`).
- **A cancelled write** on SQLite changes nothing unless its commit had begun, and then it has landed whole. READ `attempts.py:25-28`.
- **Delete and restore.** A delete stamps the row and removes nothing: the body, the version rows and the bit stay. READ `trash.py:4-12`. EXECUTED: the deleted body read back at `/.vfs/trash/d/b.txt`. A restore clears the stamp on the same row (`trash.py:31-39`); EXECUTED: version 5 became 7 and the bit was kept. `destroy` alone removes rows, and only deleted ones (`trash.py:41-52`).
- **Move and copy.** A move is the same row under a new parent, with the paths beneath it rewritten. A copy is new rows at version 1, without edges, carrying the bit. READ `topology.py:18-21`; EXECUTED: one entry id before and after the move, a new one on the copy, `executable` 1 on both.
- **The mode bit** is one boolean column, `vfs_entries.executable`. `chmod` adds one to the version and mints no version row. READ `models/rows.py:433`, `modes.py:3-11`.
- **History.** A replaced body is kept whole as a `vfs_versions` row in the same transaction. READ `versions.py:3-15`. No verb reads that table today: the mint writes it (`versions.py:154-156`), the purge deletes from it (`trash.py:833`), and a search of `src/vfs` found no other use. READ.
- **The hash of the file is known without reading it.** `content_hash` is the SHA-256 of the body's UTF-8 bytes and `size_bytes` their length. READ `models/version.py:80-88`.

What a subclass that overrides a changing method can see:

| Point | In hand | Not in hand |
|---|---|---|
| Before `super()` | The arguments: for `write`, every entry with its body; for `edit`, the edit operations; for the rest, paths or pairs | The body an edit or an append will produce; whether the call will be refused |
| Inside the transaction | Nothing. `_mutate`, the closures and the plan that holds staged bodies are private (`backend.py:1666-1681`, `writes.py:204`). The points around the commit are test seams whose handlers live in one process-wide dict (`commits.py:72-74`, `seams.py:32`) | Everything |
| After `super()` returns | The rows: `path`, `kind`, `status`, `version`, `vid`, and for a written file `content_hash` and `size_bytes` (`serialized.py:332-354`) | The body, for every verb but `write`; the rows beneath a directory |

EXECUTED `a_commit_path.out`: an edit's row has no `content`; a restore's has no hash; only `chmod`'s carries `executable`; a move or a copy answers the destination alone; a delete, restore, move or copy of a directory answers one row; a replayed answer arrives as a success with the same rows; a retried call is seen once.

## 2. Two stores, one change, no shared transaction

"The record" is spec 4's record per file of what was last seen on the disk. EXECUTED `f_orderings.out`: a real database, a dict standing in for the record, and a stop between the steps.

| Ordering | After a stop between the steps | What comparing record, row and file concludes |
|---|---|---|
| A. Database, then file | record v1, row v2, file v1 | Only the database moved: write the file from the row. The repair is the write itself |
| B. File, then database | record v1, row v1, file v2 | Only the disk moved: v2 is brought in as a change made on the disk, under the wrong caller, with no rights check, precondition or request key |
| C. File, then the database refuses a stale `if_vid` | record and row hold the rival's body, file v2 | The same reading as B. The refused body is on the disk, and the body it replaced is on no path |
| D. Temporary file, database, rename; stopped after the commit | as A, plus one temporary file | As A; the leftover is swept |
| E. The same, stopped before the commit | all three v1, one temporary file | Agreement; the leftover is swept |

- B and C also put on the disk a body the database has not admitted, which breaks the rule that rights are judged before anything is dispatched. INFERRED.
- In A and D the commit is the intent record. It is durable: the storage sets `PRAGMA synchronous = FULL` under WAL (`dialects.py:476`, `:486`), and the probe's storage declared `durability: full`. No intent table is needed, provided the record is written last. INFERRED from the table.
- The tree already has a second store written after a commit. `record_after` commits the kernel's record of a change that has landed, runs to its end out of the caller's cancellation, and on failure adds a warning to a result that stays a success. READ `kernel_store/store.py:253-268`, `attempts.py:150-167`.

How others order it:

| Tool | Order | Read at |
|---|---|---|
| git `checkout` | Every path is checked first and the whole command refused; working files are written; the index is written last, as `index.lock` renamed into place | `git/unpack-trees.c:2278-2323`, `:474`, `:2131`; `git/builtin/checkout.c:736`; `git/lockfile.h:9-14` |
| git `add`, `stash` | The object is stored first, then the index; a stash stores its commits before it cleans the working tree | `git/object-file.c:386`, `:506`; `git/builtin/stash.c:1689`, `:1708`, `:1730`, `:1781` |
| Syncthing | Temporary file; the file on the disk is compared with the database; rename; its database is updated last, in batches of up to 1,000 files or two seconds, after the changed directories are flushed | `syncthing/lib/model/folder_sendrecv.go:1705-1757`, `:1811-1826` |
| Mutagen | Staged file; the target is compared with a cache; swap; the ancestor (the last agreed state) is saved afterwards with only the changes that were applied | `mutagen/pkg/synchronization/core/transition.go:243-289`, `:691-711`; `mutagen/pkg/synchronization/controller.go:1377-1405` |
| rclone bisync | The listings of the prior run are the agreed state; a failed copy renames them `.lst-err`, which blocks every later run until a resync | `rclone/docs/content/bisync.md:900-906`, `:980-998` |

All of them write the file before their record. Each can, because the content is durable elsewhere first: the object store, the other device, the other side. For vfs the database is that place, so git's order maps onto it: object, working file, index becomes row, file, record. INFERRED.

SQLite's own source, on what a flush guarantees: it does not trust `fdatasync`, says `fsync` "does not work as advertised on many unix systems", uses `F_FULLFSYNC` where it exists, flushes the directory once after creating a journal, and flushes it after a delete when asked. READ `os_unix.c:3736`, `:3758`, `:3747-3750`, `:3819-3820`, `:3940-3942`, `:6567-6569`, `:6850-6856`.

## 3. Replacing a file whole

The routine: `tempfile.mkstemp` in the target's directory, write, flush, `os.fsync`, `os.replace`. EXECUTED `b_replace.out`, ext4.

| The target had | After the replace |
|---|---|
| Mode 0755 | 0600, unless the mode was copied onto the temporary file first. A new file is 0600, where `open` under umask 022 gives 0644 |
| Owner 1234, group 4321 | The writer's owner and group |
| An extended attribute | None |
| A second hard link | The other name keeps the old body; the target is a new inode with one link |
| A symlink as its last component | The link is replaced by a regular file and the file it pointed at is untouched. An in-place write follows the link |
| A symlinked directory on its way, pointing out of the folder | The file landed outside the folder |
| A reader with the file open or mapped | It goes on reading the old body. After an in-place truncate and write it reads the new one |
| Mode 0444, in a directory the writer may write | Replaced; an in-place write was refused |
| Mode 0666, in a directory the writer may not write | Refused with `EACCES`; an in-place write succeeded |
| A name of 255 bytes | Replaced, with a fixed-prefix temporary name; a temporary name of `<name>.tmp` failed with `ENAMETOOLONG` |

- Syncthing switches a long name to a hash for the same reason. READ `syncthing/lib/fs/tempname.go:31-53`.
- git does not rename over a working file: it unlinks and creates, "to get the new one with the right permissions". READ `git/entry.c:553-558`, `:89`.
- **Cost.** EXECUTED `h_syscalls.out`: twelve system calls with the mode copied and the directory flushed: `openat`, `fstat`, `write`, `stat`, `fchmod`, `fsync`, `fstat`, `close`, `rename`, then `openat`, `fsync`, `close` on the directory.
- **The directory flush.** A rename is durable only once its directory is flushed. Syncthing flushes each changed directory once per batch, before its database update (`folder_sendrecv.go:1817-1826`, `:1850-1852`). What skipping it risks here, INFERRED: after a power loss the old file is back while the record, written afterwards, describes the new one; the comparison reads "only the disk moved" and brings the old body in as a new change. Skipping the file's own flush risks the same with a short file. A process crash risks neither. The probed mount is `nobarrier`, so the price of a flush was not measured.
- **The standard library.** `mkstemp` opens with `O_EXCL` and `O_NOFOLLOW` at mode 0600. EXECUTED by reading `tempfile._mkstemp_inner`; READ `tempfile.rst:230-239`. `os.replace` is atomic on POSIX (`os.rst:2754-2760`) and is `MoveFileExW` with `MOVEFILE_REPLACE_EXISTING` on Windows (`posixmodule.c:5818`, `:5840`); `os.rename` there always fails on an existing target (`os.rst:2709`). `os.fsync` is `_commit` on Windows (`os.rst:1108-1111`), and neither file mentions `F_FULLFSYNC`. The library has no exchange and no no-replace rename; `os.link(temporary, target)` raises `FileExistsError` on an existing target and serves as a no-replace create. EXECUTED `i_window.out`.
- **Windows.** A rename over a file that another program holds open without `FILE_SHARE_DELETE` is refused with access denied; git retries, and asks for POSIX rename semantics where the system has them. READ `git/compat/mingw.c:2551`, `:2585`, `:2609-2616`. `os.replace` does neither, so it would raise `PermissionError`. INFERRED; not run.

## 4. A change on the disk racing a change through vfs

- **The facts that detect it.** EXECUTED `c_timestamps.out`, ext4:

| Act of another writer | Stat fields that move |
|---|---|
| In-place write | `mtime`, `ctime`, and `size` when the length changes |
| Atomic save (its own replace) | `mtime`, `ctime`, `ino` |
| Same-size change with the old `mtime` put back | `ctime` alone |
| `chmod` | `ctime`, `mode` |
| Rename, or a hard link added | `ctime` |
| Read | Nothing |

- Mutagen compares mode, modification time, size and file id (`transition.go:280-284`); git compares both times, owner, inode, size and mode (`git/Documentation/technical/racy-git.adoc:36-39`); Syncthing compares time within a window, size and permissions (`syncthing/lib/protocol/bep_fileinfo.go:471-481`).
- **The window.** EXECUTED `i_window.out`: a compare said unchanged, another writer wrote, the rename landed, and the other body was on no path. Mutagen names the same window and accepts it (`transition.go:708-711`, `:330-333`). Exchanging the two names with `renameat2(RENAME_EXCHANGE)` and then looking at what came out closed it: the file that came out did not match the record and still held the other body. That call is Linux-only and reached through `ctypes`. A writer that still holds the old inode open is covered by neither. INFERRED.
- **What others do.**

| Tool | The file is not as last seen | Both sides changed |
|---|---|---|
| git | Refuses the whole command before writing anything, naming the paths (`unpack-trees.c:177`) | Its merge; out of scope |
| Syncthing | Defers that file and asks for a rescan of it (`folder_sendrecv.go:76`, `:2148-2180`) | Keeps the local file as `<name>.sync-conflict-<date>-<time>-<device><ext>`, up to a cap (`:1726-1734`, `:1929-1958`, `:2277-2280`) |
| Mutagen | Fails that one transition, "modification detected" (`transition.go:285-287`) | Left unresolved unless no data would be lost, or one side always wins, by mode (`mode.proto:16-28`) |
| rclone bisync | Finds it at the next run; a file that changes during a run can be lost (`bisync.md:1150-1163`) | Keeps both, renamed `.conflict1` and `.conflict2`, by default (`:552-559`) |

- **Against what vfs has.** `if_vid` is judged against the row, so it protects a change on the disk only once that change is a row. Bringing the change in first turns a disk race into a row race, which vfs already answers with `conflict` and the `version` and `vid` there now (`result_errors.py:72-74`). INFERRED. Once brought in and then overwritten, the other writer's body is a `vfs_versions` row; it is kept, and no verb reads it back today (finding 1). The tools that make conflict copies have no history to keep the loser in.

## 5. Telling vfs's own write from another writer's

- **The events name no writer.** EXECUTED `d_events.out`, raw inotify: one replace is five events (`CREATE`, `MODIFY`, `CLOSE_WRITE` on the temporary name, then `MOVED_FROM` and `MOVED_TO` with one cookie), six with the mode copied; an in-place write is `MODIFY` and `CLOSE_WRITE`; `chmod` is `ATTRIB`. EXECUTED `e_watchfiles.out`, watchfiles 1.3.0: the replace of an existing file is reported as the temporary file added, the target added, the temporary file deleted; `chmod` is reported as modified.
- **The record that makes it a no-op.** An `fstat` of the temporary file, taken after the last write and before the rename, has the size, modification time, inode and mode the target has afterwards: 2,000 of 2,000. Its `ctime` does not survive the rename: 2,000 of 2,000 differed on ext4. EXECUTED `c_timestamps.out`. git takes its stat from the descriptor it wrote, too (`git/entry.c:118-126`, `:270-277`). A stat by name after the rename can describe another writer's file. INFERRED.
- **The hash is the rule and the stat is the shortcut.** A file whose stat equals the record costs one `lstat` and no read. A file whose stat differs is hashed, and a hash equal to the row's `content_hash` is still a no-op that refreshes the record. That also covers an event that arrives after the rename and before the record is written. INFERRED from findings 1 and 2.
- **Where the stat fails.** EXECUTED `c_timestamps.out`, `c_timestamps_tmpfs.out`, `c_timestamps_ramfs.out`:

| File system | Distinct `mtime` values over 5,000 new files | Same-size in-place writes, made right after the record was taken, that left the record equal |
|---|---|---|
| ext4, kernel 6.18 | 5,000; smallest step 18,834 ns | 0 of 2,000 |
| tmpfs | 5,000; smallest step 7,667 ns | 0 of 2,000 |
| ramfs | 15; every step 4 ms | 1,994 of 2,000 |

- On ramfs a file's `mtime` was earlier than the wall clock read before the write in 2,000 of 2,000 cases, by up to 7.7 ms. A test of "written after time T" against the process's clock is unsound.
- git's answer to this "racy" entry: an entry whose `mtime` is not older than the index file's own timestamp is not trusted and its content is compared, and its size is zeroed when the index is written. It compares against the index file's time, which comes from the same clock, and leaves nanoseconds out of the comparison by default on Linux. READ `racy-git.adoc:42-47`, `:83-102`; `git/read-cache.c:492-509`, `:2587`. Syncthing widens its window to two seconds on file systems it does not know, and keeps the time it meant beside the time the file system reported. READ `syncthing/lib/config/folderconfiguration.go:140-150`, `syncthing/lib/fs/mtimefs.go:43-45`, `:70-83`. rclone says a same-size, same-time change is not noticed (`bisync.md:971-978`).
- Why ext4 and tmpfs showed no racy entry on this kernel was not read in the kernel's source. An older kernel or another file system is assumed coarse.

## 6. What has no form on the disk, and what the disk has that vfs lacks

- **No form on the disk:** edges, grants, memberships and postures, version rows, deleted rows and the trash view, and each row's owner, media type, timestamps and text-or-bytes mark. The namespace's `/.vfs` is a tree no verb writes beneath, and the folder's `.vfs` directory is never read, so neither reaches the other. READ `paths.py:44`, `:905-914`; `documentation/reference/mcp-server.md:121`.
- **On the disk and not in vfs:** mode bits beyond one, owner and group, extended attributes, hard links, symlinks (a row is a file or a directory: `paths.py:38`), special files, files left out of the read (`.git`, what `.gitignore` names, `[files] exclude`), and names vfs cannot hold: a path is NFC-folded with each segment stripped, control characters are refused, a name is at most 255 bytes and a path 1,024. READ `paths.py:41-42`, `:543-544`, `:952-968`.
- **An empty directory has a form on both.** A directory is a row; `mkdir` answered one. EXECUTED `a_commit_path.out`.
- **Three consequences for a write.** A path that is left out has no row, so vfs judges it absent: a create there would replace a file vfs never saw, such as `.env`, or plant one, such as `.git/hooks/pre-commit`. INFERRED. A symlinked directory on the way leads out of the folder (finding 3). A directory's delete answers one row while the disk directory may hold files vfs never held.

| Verb | In the database | On the disk | The body comes from | To handle |
|---|---|---|---|---|
| `write`, new | A row at version 1 | Missing parents made; a no-replace create | The entry | A file at the path that vfs never saw; a left-out path |
| `write`, replace | Version plus one; the old body kept as a version row | Replace whole | The entry | `unchanged` writes nothing |
| `write`, append | The joined body, made in the transaction (`writes.py:371-375`) | Replace whole | A read after the commit | The cost grows with the file, as it does in the database (`writes.py:355-359`) |
| `edit` | The edited body, made in the transaction (`writes.py:316`) | Replace whole | A read after the commit | The row answered carries no body |
| `delete`, file | The row stamped; the body kept | Unlink, after the stat matches the record | None | Mutagen and Syncthing check before a removal too (`transition.go:321-336`, `folder_sendrecv.go:2182-2188`) |
| `delete`, directory | Every live row beneath stamped; one row answered | Unlink each file vfs held and remove each directory, deepest first | None | Files vfs never held stay, and so does their directory; never a recursive remove |
| `restore` | The stamp cleared on the same rows; one row answered, without a hash | A no-replace create for each file | A read after the commit, in pages for a directory | A directory of 10,000 is 10,000 file writes behind one row |
| `move` | The same row under a new path, version plus one; the destination answered | One `rename`, for a file or a whole directory | None | A rename replaces an unseen file or an empty directory at the destination; `EXDEV` across a mount; the record's key changes and its `ctime` moves |
| `copy` | New rows at version 1; no edges; the bit carried | New files written | A read after the commit | A copy made disk-to-disk would carry unseen changes and left-out files |
| `mkdir` | A row | `mkdir`, with parents | None | A directory already there is adopted; a file there is a conflict |
| `chmod` | One boolean, version plus one, no version row; takes no request key | `chmod` in place | None | Which bits one boolean sets; the event is `ATTRIB` and only `ctime` and `mode` move, so the record must hold the mode |
| `mkedge`, `rmedge`, the grant verbs, `destroy` | Rows | Nothing | | `destroy` acts only on rows already deleted |
| A batch of 10,000 | One transaction, 33 to 58 statements, 10,000 rows answered | 10,000 replaces at twelve calls each | The entries | Finding 8 |

## 7. Failure of the disk step

EXECUTED `b_replace.out`, `f_orderings.out`:

| Failure | `errno` | Raised when |
|---|---|---|
| No space: 2 MiB onto a 1 MiB tmpfs | `ENOSPC` | The temporary file is written; the target was untouched and no temporary file was left |
| A directory the writer may not write | `EACCES` | The temporary file is made |
| A path of 4,283 bytes | `ENAMETOOLONG` | The directories are made |
| A parent missing | `ENOENT` | The temporary file is made |
| A file where a directory is wanted | `ENOTDIR` | The temporary file is made |
| A directory where the file is wanted, empty or not | `EISDIR` | The rename, after the temporary file was written and flushed |
| A target on another file system | `EXDEV` | The rename |
| A NUL in the name | `ValueError`, not `OSError` | The rename; vfs refuses the name first |

- **Two classes.** `ENOENT`, `ENOTDIR` and `EISDIR` mean the disk is not what the database believed, the same condition as a stat that does not match. The rest mean the disk cannot take the file. INFERRED.
- **When it is raised decides what is left.** Everything but `EISDIR` and `EXDEV` surfaced before the rename. A temporary file staged before the commit turns those failures into a refusal with nothing changed. After the commit the row is ahead of the file and the record is unchanged, which reads "only the database moved" (finding 2, row A) until the file is written. The commit cannot be taken back: undoing it is a new write of the old body at a new version, read from a table no code reads, and it can fail too. INFERRED.
- **What the caller is told.** READ `result_errors.py:98-134`. `unavailable` names `ENOSPC` (`:127`). `read_only` is the kind for a place that refuses "whoever the caller is" (`:107`). `permission_denied` is about the caller, and its hint tells the caller to ask for access (`:106`, `:229-234`), which misdescribes a refusal by the operating system. `invalid` names `ENAMETOOLONG` (`:114`). `conflict` fits the first class; `wrong_kind` would describe a row that is a file as something else. For a change that has landed, the tree's precedents are a success carrying a warning (`kernel_store/store.py:263-267`) and the data key `in_doubt: true` (`result_errors.py:66-68`).
- **Back to agreement.** Spec 4's comparing pass, run for the failed paths, reads row A and writes the file. A keyed call sent again is a natural moment to run it, but the row may have moved on by then, so the repair writes what the row holds now, never what the kept answer describes. INFERRED. rclone's answer, blocking every later run until a resync (`bisync.md:980-998`), is too wide for one file.

## 8. Blocking

- **Today the tree hops for CPU, not for files.** `call_offloaded` runs work on one process pool of `os.cpu_count()` threads. READ `offload.py:95`, `:134-148`, `:170-181`. Its users are a write's measurement, inline below 100,000 bytes and one hop for the call above it (`backend.py:755`, `offload.py:184-196`, `models/version.py:60`), an edit's matching (`writes.py:316`), a keyed call's digests and its answer (`replays.py:307-309`, `:417`), and the grep and glob stages. The module lists every thread the tree starts and says there are no others (`offload.py:44-53`). A cancelled await abandons a running worker, which finishes (`offload.py:25-31`).
- **10,000 files of 4 KiB.** EXECUTED `g_batch.out`, on a shared machine where wall times moved fourfold between two runs; the hops and the stalls are the finding.

| Way | Hops | Longest loop stall, no flush / flush | Wall, no flush / flush |
|---|---|---|---|
| On the loop | 0 | 2,294 ms / 4,105 ms | 2.29 s / 4.11 s |
| One hop a file, in turn | 10,000 | 43.9 ms / 5.9 ms | 3.17 s / 6.00 s |
| One hop a file, all submitted at once | 10,000 | 371 ms / 217 ms | 2.49 s / 4.07 s |
| One hop for the batch | 1 | 5.1 ms / 7.2 ms | 1.89 s / 5.30 s |
| Chunks of 256 files, one thread | 40 | 5.0 ms / 4.0 ms | 1.99 s / 5.08 s |
| Chunks of 256 files, four threads | 40 | 11.7 ms / 2.3 ms | 1.46 s / 2.32 s |

- Submitting 10,000 closures at once stalls the loop by itself. One hop for the batch frees the loop and gives no point at which to stop, report or give the thread back. Chunks do both in 40 hops. Four threads is the whole pool on this machine, so a batch that takes them all holds every grep and read hop for its length. INFERRED from the pool's width.
- **Cancellation.** A cancel that lands between the commit and the file write leaves row A. Over stdio a cancel does land mid-call ([study 02](02-the-python-sdk.md), finding 8). The tree's answer for a second store is an attempt that runs to its end (`attempts.py:150-167`).
- **The writer lock.** SQLite has one writer per file, and a write behind it gives up after about twenty seconds. READ `sqlite.py:58-63`, `backend.py:142-144`. File writes made inside the transaction would hold that lock for two to five seconds per 10,000 files on this machine, more with real flushes. After the commit no lock is held. INFERRED from the walls above.
- **Bodies.** A `write` of 10,000 entries already holds every body. An edit, a restore and a copy read theirs back, which the version mint already does in pages bounded by bytes (`versions.py:21-27`, `offload.py:99`).

## What this means for spec 6

1. **The ordering: row, file, record.** Commit the database, write the file, then write the record. Every stop then reads as row A or as agreement, and the repair is the write (finding 2). For `write`, stage the temporary files before the commit, since the bodies are in hand and most disk failures then refuse the call with nothing changed (findings 1 and 7). For the verbs whose body is made in the transaction, read it back after the commit. The simpler alternative, every verb wholly after the commit, costs more failures that land after the change.
2. **Where it attaches.** Override each changing method of the storage: compare and stage before `super()`, finish after it. No hook inside the transaction is needed, and none exists (finding 1). The file step must be safe to run twice, because a replayed answer arrives as a success (finding 1).
3. **The replace routine.** `mkstemp` beside the target under one fixed prefix that specs 4 and 5 leave out; write; copy the target's mode, or give a new file `0o666` less the umask, with the executable bits as the row says; flush; `fstat`; rename; flush each changed directory once per batch; then write the record. Refuse a path that crosses a symlinked directory. Create with a no-replace form. Sweep leftover temporary files at start. Say in the documentation that a replace drops the owner, extended attributes and hard links (finding 3).
4. **The conflict rule: bring in first, then refuse once.** Before staging, `lstat` each target against the record. On a mismatch, or on a disk failure of the "not as believed" class, run spec 4's pass for those paths and refuse the call with `conflict`. The change on the disk is then a row, so `if_vid` and history apply to it (finding 4). This is what git, Syncthing and Mutagen do when a file is not as last seen. No conflict copies. Where the platform has an exchange, use it and treat a file that comes out changed as a change to bring in; elsewhere state the window. A plain overwrite of a brought-in change is recoverable only when a verb reads `vfs_versions`.
5. **The record that makes vfs's own write a no-op.** After the rename, store size, `mtime` in nanoseconds, inode and mode from the `fstat` taken before the rename, with the row's `content_hash` and `version`; no `ctime`. Spec 5's rule: a stat equal to the record is a no-op; otherwise hash, and a hash equal to the row refreshes the record and is a no-op. Guard the racy entry as git does: a record taken within the clock's step of its `mtime` is hashed once at its next comparison (finding 5).
6. **The per-verb table** of finding 6, with its three guards: left-out paths are refused, a directory is never removed recursively, and a copy is written from rows.
7. **The failure rule.** Before the commit: a refusal, nothing changed, `unavailable` for no space, `read_only` for a place the server may not write, `invalid` for a name the file system refuses, `conflict` for a disk that is not as believed. After the commit: the answer stays a success and carries one warning for each path whose file was not written; the paths go to the comparing pass; the row is never undone (finding 7).
8. **Blocking.** Always hop. Cut the file work into chunks by count and by bytes, run them in turn on one thread, and run the step to its end out of the caller's cancellation. Whether that thread is one of the shared pool or a new one listed in `offload.py` is a choice to take (finding 8).
9. **What a test can pin by counting.** Renames equal the rows answered `created` or `updated`, and are zero for `unchanged` and for a refused call, through a spy on the routine. Hops are at most the batch over the chunk size. Commits are one, at the `mutate:before-commit` seam. Read-back statements for an edit are one per page. A fault raised at staging leaves zero commits, zero changed files and zero temporary files. A fault raised between the commit and the rename leaves row A; the pass then writes exactly the missing files, and a second pass writes none. A staged stat mismatch gives `conflict`, zero renames, and one pass over exactly those paths. After vfs's own write, the pass over that path opens no file and writes no statement; with the record marked racy it hashes once. No clock is read.
10. **Two sentences of the accepted pages need a qualifier.** `documentation/reference/mcp-server.md:90` and `documentation/tutorials/serve-a-folder-over-mcp.md:135` say a client's change is made in the database and on the disk, so the two agree. That holds when the disk takes the file. Wording that can be built: "The change is made in the database and on the disk. If the disk refuses the file, the answer says so, and the server writes it when the disk allows."

## Not read or not checked

- macOS and Windows: nothing ran on either. Windows rests on git's source and CPython's; macOS on SQLite's use of `F_FULLFSYNC`. An exchange call on macOS was not read.
- SQLite's atomic-commit document: `www.sqlite.org` is outside the network policy. Its source file was read instead.
- The kernel's timestamp code, and what ext4 does to a renamed file that was not flushed before a power loss: not read, not run.
- The cost of a real flush: the mount is `nobarrier` on a virtual disk.
- FAT, network and case-insensitive file systems, and names that collide on them.
- rclone bisync's code: its document alone was read. How Syncthing treats the watcher events of its own writes was not read.
- Spec 4's record and pass do not exist yet; a dict stood in for the record, and its fields here are a proposal.
- Two servers on one folder, a Postgres-backed folder, an in-place append, reflink copies, and carrying extended attributes onto the temporary file.
- `EROFS`, `EDQUOT` and `EIO` were not produced.

## One line

Commit the row, replace the file through a temporary file checked against the stat record, write the record last, and let one three-way comparison of record, row and file repair every stop in between.
