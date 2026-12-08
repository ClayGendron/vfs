# 10: Writing a change to a database and to a file

Asked: how a change made through vfs (write, edit, move, copy, delete, restore, mode change) should be written to `.vfs/storage.db` and to the file on the disk, with no transaction spanning both, while other programs change the same files. [The plan](../../plan.md) gives the result to spec 6. Read on 2026-12-08: the tree at `c6a16bb4`, cited by path under `src/vfs/` and by file name alone for `storage/backends/database/`; clones of git (`dbf0ae4b`, GPL-2.0), Syncthing (`4c765892`, MPL-2.0), rclone (`7b2cb79d`, MIT) and Mutagen (`6ccfeaaf`, MIT), cited clone name first; SQLite's `os_unix.c` at `d0f9199c` and CPython 3.13's `os.rst`, `tempfile.rst` and `posixmodule.c`. Nine probes ran on Linux 6.18.44 x86_64, 4 cores, ext4 mounted `relatime,nobarrier`, user 0, Python 3.13.18. A bare `x.out` is in [outputs](experiments/10-write-through/outputs/) and its script in [scripts](experiments/10-write-through/scripts/). "The record" is spec 4's record per file of what was last seen on the disk. "Another writer" is any program other than vfs that changes the folder.

## The answer

Commit the database first, write the file second, write the record last. Every stop between two steps then leaves a state that one comparison of record, row and file reads correctly, and the repair is the write itself. The commit is the intent record: atomic with the change, durable, holding the body. A storage subclass can do it all from outside the transaction: it sees the arguments before the call and the changed rows after it. The file is replaced whole through a temporary file and a rename: atomic, twelve system calls, dropping the target's owner, extended attributes, hard links and, unless copied, its mode. A change vfs has not seen is found by comparing a stat record before the replace. vfs's own write is told apart by the row's content hash, with the stat record as the shortcut. Timestamps alone fail on a coarse clock, where 1,994 of 2,000 same-size changes were invisible.

## 1. How vfs commits a change today, and what a subclass sees

- **One place commits.** Every changing method hands a closure over a session to `_mutate`, which runs it and commits only on success. READ `backend.py:1634-1689`, commit at `:1680`, guarded by `commits.py:63-79`. The kernel sends a batch as one call per mount and never sees a transaction (READ `base.py:2812-2826`, `:3158-3159`), and a call commits whole or not at all (READ `storage/protocol.py:59-71`).
- **Counts.** EXECUTED `a_commit_path.out`, on a `SQLiteStorage`; commits are counted at the `mutate:before-commit` seam.

| Call | Statements | Commits | Rows answered |
|---|---|---|---|
| `write`: a new file, an overwrite, the body the file holds | 29, 23, 11 | 1 each | 1: `created`, `updated`, `unchanged` |
| `write`, stale `if_vid` | 17 | 0 | none; `conflict` with the `version` and `vid` there now |
| `edit`, `chmod`, `move`, `copy`, `delete`, `restore` of one file | 20, 12, 32, 30, 14, 22 | 1 each | 1; the destination for a move or a copy |
| `write`: 10,000 new files, then 10,000 overwrites | 58, 33 | 1 each | 10,000 |
| `write`, 9,999 good entries and one bad | 13 | 0 | none; `wrong_kind` |
| `delete`, `restore` of that directory of 10,000 | 18, 19 | 1 each | 1, the directory |

- **Precondition, resend, retry, cancel.** A precondition is judged inside the transaction. READ `writes.py:197-201`. A request key sent again is answered from the kept answer (READ `replays.py:312-346`); EXECUTED: no commit, the same rows, one `vfs.replayed` record. `chmod` takes no key. READ `ops.py:116-121`. A retry restarts the whole closure (READ `core.py:181-218`); EXECUTED: the body ran twice and committed once. A cancelled write changes nothing unless its commit had begun, and then has landed whole. READ `attempts.py:25-28`.
- **Delete, restore, move, copy.** A delete stamps the row and removes nothing; a restore clears the stamp on the same row. READ `trash.py:4-12`, `:31-39`; EXECUTED: the deleted body read back at `/.vfs/trash/d/b.txt`. A move is the same row under a new parent; a copy is new rows at version 1, carrying the bit. READ `topology.py:18-21`.
- **Mode, history, hash.** The bit is one boolean column, and `chmod` adds one to the version. READ `models/rows.py:433`, `modes.py:3-11`. A replaced body is kept whole as a `vfs_versions` row (READ `versions.py:3-15`), and a search of `src/vfs` found no verb that reads that table. `content_hash` is the SHA-256 of the body's bytes, so the file's hash is known without reading the file. READ `models/version.py:80-88`.

What a subclass that overrides a changing method can see:

| Point | In hand | Not in hand |
|---|---|---|
| Before `super()` | The arguments: for `write`, every entry with its body; for `edit`, the operations; for the rest, paths | The body an edit or an append will produce; whether the call will be refused |
| Inside the transaction | Nothing: `_mutate` and the plan holding staged bodies are private (`backend.py:1666-1681`, `writes.py:204`); the points around the commit are test seams in one process-wide dict (`commits.py:72-74`, `seams.py:32`) | Everything |
| After `super()` returns | The rows: `path`, `kind`, `status`, `version`, `vid`, and for a written file `content_hash` and `size_bytes` (`serialized.py:332-354`) | Every body but a `write`'s; the rows beneath a directory |

EXECUTED `a_commit_path.out`: an edit's row has no content; a restore's has no hash; a replayed answer arrives as a success with the same rows; a retried call is seen once.

## 2. Two stores, one change, no shared transaction

EXECUTED `f_orderings.out`: a real database, a dict standing in for the record, and a stop between the steps.

| Ordering | After the stop | What comparing record, row and file concludes |
|---|---|---|
| A. Database, then file | record v1, row v2, file v1 | Only the database moved: write the file from the row |
| B. File, then database | record v1, row v1, file v2 | Only the disk moved: v2 is brought in as a change made on the disk, with no rights check, precondition or request key |
| C. File, then the database refuses a stale `if_vid` | file v2 | As B; the refused body is on the disk, and the body it replaced is on no path |
| D. Temporary file, database, rename; stopped after the commit | as A, plus a temporary file | As A; the leftover is swept |
| E. The same, stopped before the commit | all v1, plus a temporary file | Agreement; the leftover is swept |

- In A and D the commit is the intent record, and it is durable: `PRAGMA synchronous = FULL` under WAL (READ `dialects.py:476`, `:486`). No intent table is needed if the record is written last. INFERRED.
- The tree already writes a second store after a commit: `record_after` runs to its end out of the caller's cancellation, and on failure adds a warning to a result that stays a success. READ `kernel_store/store.py:253-268`, `attempts.py:150-167`.

How others order it (READ). git `checkout` checks every path and refuses the whole command, writes the working files, and writes the index last, as `index.lock` renamed into place (`git/unpack-trees.c:2278-2323`, `git/builtin/checkout.c:736`, `git/lockfile.h:9-14`). Syncthing writes a temporary file, compares the file on the disk with its database, renames, and updates the database last, in batches, after flushing the changed directories (`syncthing/lib/model/folder_sendrecv.go:1705-1757`, `:1811-1826`). Mutagen compares the target with a cache, swaps a staged file in, and saves the ancestor (the last agreed state) last (`mutagen/pkg/synchronization/core/transition.go:243-289`, `mutagen/pkg/synchronization/controller.go:1377-1405`). rclone bisync treats the prior run's listings as the agreed state, and a failed copy renames them `.lst-err`, blocking every run until a resync (`rclone/docs/content/bisync.md:900-906`, `:980-998`).

Each writes the file before its record because the content is durable elsewhere first; for vfs the database is that elsewhere. git's order, object, working file, index, maps onto row, file, record. INFERRED. SQLite's source says `fsync` "does not work as advertised on many unix systems", and it flushes the directory after creating a journal. READ `os_unix.c:3758`, `:3940-3942`.

## 3. Replacing a file whole

The routine: `tempfile.mkstemp` in the target's directory, write, `os.fsync`, `os.replace`. EXECUTED `b_replace.out`, ext4.

| The target had | After the replace |
|---|---|
| Mode 0755 | 0600, unless the mode was copied onto the temporary file; a new file is 0600 too |
| Owner 1234, group 4321; an extended attribute | The writer's owner and group; no attribute |
| A second hard link | The other name keeps the old body |
| A symlink as its last component | The link is replaced by a regular file; an in-place write follows the link |
| A symlinked directory on its way, pointing out of the folder | The file landed outside the folder |
| A reader with the file open or mapped | It goes on reading the old body |
| Mode 0444, in a directory the writer may write | Replaced; an in-place write was refused |
| A name of 255 bytes | Replaced under a fixed-prefix temporary name; `<name>.tmp` failed with `ENAMETOOLONG` |

- **Cost.** EXECUTED `h_syscalls.out`: twelve system calls with the mode copied and the directory flushed.
- **The flushes.** A rename is durable only once its directory is flushed; Syncthing flushes each changed directory once per batch (READ `folder_sendrecv.go:1817-1826`). Skipping it risks, after a power loss, the old file under a record that describes the new one, which the comparison brings in as a new change. INFERRED.
- **The standard library.** `mkstemp` opens with `O_EXCL` at mode 0600 (READ `tempfile.rst:230-239`). `os.replace` is atomic on POSIX (READ `os.rst:2754-2760`) and is `MoveFileExW` with `MOVEFILE_REPLACE_EXISTING` on Windows (READ `posixmodule.c:5818`, `:5840`). It has no exchange and no no-replace rename; `os.link(temporary, target)` raises `FileExistsError` and serves as a no-replace create. EXECUTED `i_window.out`. On Windows a rename over a file another program holds open without `FILE_SHARE_DELETE` is refused, and git retries. READ `git/compat/mingw.c:2609-2616`.

## 4. A change on the disk racing a change through vfs

- **What detects it.** EXECUTED `c_timestamps.out`. An in-place write moves `mtime` and `ctime`; an atomic save also the inode; a same-size change with the old `mtime` put back, `ctime` alone; `chmod`, `ctime` and the mode. Mutagen compares mode, modification time, size and file id (READ `transition.go:280-284`); git adds `ctime` and owner (READ `git/Documentation/technical/racy-git.adoc:36-39`).
- **The window.** EXECUTED `i_window.out`: a compare said unchanged, another writer wrote, the rename landed, and the other body was on no path. Mutagen names this window and accepts it (READ `transition.go:708-711`). Exchanging the two names with `renameat2(RENAME_EXCHANGE)`, then checking what came out, closed it: that file did not match the record and still held the other body. The call is Linux-only, through `ctypes`.
- **What others do** (READ). git refuses the whole command before writing, naming the paths (`git/unpack-trees.c:177`). Syncthing defers that file and asks for a rescan (`folder_sendrecv.go:2148-2180`); when both sides changed it keeps the local file as `<name>.sync-conflict-<date>-<time>-<device>` (`:1726-1734`, `:2277-2280`). Mutagen fails that transition, "modification detected" (`transition.go:285-287`). rclone bisync finds it at the next run and keeps both, renamed `.conflict1` and `.conflict2` (`bisync.md:552-559`).
- **Against what vfs has.** `if_vid` is judged against the row, so it protects a change on the disk only once that change is a row. Bringing it in first turns a disk race into a row race, which vfs answers with `conflict` (`result_errors.py:72-74`). Once overwritten, the other writer's body is a `vfs_versions` row, which no verb reads today. INFERRED.

## 5. Telling vfs's own write from another writer's

- **The events name no writer.** EXECUTED `d_events.out`, raw inotify: one replace is five events, `CREATE`, `MODIFY`, `CLOSE_WRITE` on the temporary name, then `MOVED_FROM` and `MOVED_TO`; `chmod` is `ATTRIB`. EXECUTED `e_watchfiles.out`, watchfiles 1.3.0: a replace is the temporary file added, the target added, the temporary file deleted.
- **The record that makes it a no-op.** An `fstat` of the temporary file before the rename has the size, `mtime`, inode and mode the target has afterwards, in 2,000 of 2,000; `ctime` differed in 2,000 of 2,000. EXECUTED `c_timestamps.out`. git takes its stat from the descriptor it wrote (READ `git/entry.c:118-126`). A stat by name after the rename can describe another writer's file. INFERRED.
- **The hash is the rule and the stat is the shortcut.** A stat equal to the record costs one `lstat` and no read. Otherwise the file is hashed, and a hash equal to the row's `content_hash` is still a no-op that refreshes the record. That covers an event arriving before the record is written. INFERRED.
- **Where the stat fails.** EXECUTED `c_timestamps.out`, `c_timestamps_tmpfs.out`, `c_timestamps_ramfs.out`:

| File system | Distinct `mtime` values over 5,000 new files | Same-size writes right after the record that left it equal |
|---|---|---|
| ext4, kernel 6.18 | 5,000; smallest step 23,595 ns | 0 of 2,000 |
| tmpfs | 5,000; smallest step 7,667 ns | 0 of 2,000 |
| ramfs | 15; every step 4 ms | 1,994 of 2,000 |

- git's guard for this "racy" entry: one whose `mtime` is not older than the index file's own timestamp is not trusted, and its content is compared. READ `racy-git.adoc:83-102`, `git/read-cache.c:492-509`. On ramfs a file's `mtime` was earlier than the wall clock read before the write in 2,000 of 2,000 cases, so the process's clock is no substitute.

## 6. What has no form on the disk, and what the disk has that vfs lacks

- **No form on the disk:** edges, grants and postures, version rows, deleted rows. The namespace's `/.vfs` takes no mutation. READ `paths.py:44`, `:905-914`.
- **On the disk and not in vfs:** mode bits beyond one, owner, extended attributes, hard links, symlinks (a row is a file or a directory: `paths.py:38`), files left out of the read, and names vfs cannot hold: a path is NFC-folded, a name is at most 255 bytes and a path 1,024. READ `paths.py:41-42`, `:543-544`.
- **Consequences.** A left-out path has no row, so vfs judges it absent: a create there would replace a file vfs never saw, such as `.env`, or plant one, such as `.git/hooks/pre-commit`. A directory's delete answers one row while the disk directory may hold files vfs never held. INFERRED.

| Verb | On the disk | The body comes from | To handle |
|---|---|---|---|
| `write`, new | Parents made; a no-replace create | The entry | A file there that vfs never saw; a left-out path |
| `write`, replace | Replace whole | The entry | `unchanged` writes nothing |
| `write` as an append; `edit` | Replace whole | A read after the commit; the body is made in the transaction (`writes.py:371-375`, `:316`) | The row answered carries no body |
| `delete`, file | Unlink, once the stat matches the record | None | Mutagen checks before a removal too (`transition.go:321-336`) |
| `delete`, directory | Unlink each file vfs held, then each emptied directory, deepest first | None | Files vfs never held stay; never a recursive remove |
| `restore` | A no-replace create for each file | A read after the commit, in pages | 10,000 file writes behind one row |
| `move` | One `rename`, for a file or a directory | None | It replaces an unseen file at the destination; `EXDEV`; the record's key changes |
| `copy` | New files written | A read after the commit | A disk-to-disk copy would carry unseen changes |
| `mkdir` | `mkdir`, with parents | None | A directory there is adopted; a file there is a conflict |
| `chmod` | `chmod` in place | None | Only `ctime` and the mode move, so the record holds the mode |
| `mkedge`, `rmedge`, grant verbs, `destroy` | Nothing | | |

## 7. Failure of the disk step

- **What was raised, and when.** EXECUTED `b_replace.out`, `f_orderings.out`. `ENOSPC` came from the write to the temporary file, with the target untouched and nothing left. `EACCES` (a directory the writer may not write), `ENOENT` (a parent missing) and `ENOTDIR` came from making the temporary file. `ENAMETOOLONG` came from making the directories. `EISDIR` (a directory where the file is wanted) and `EXDEV` came from the rename.
- **Two classes.** `ENOENT`, `ENOTDIR` and `EISDIR` mean the disk is not what the database believed, the same condition as a stat that does not match. The rest mean the disk cannot take the file. INFERRED.
- **Staging decides what is left.** Everything but `EISDIR` and `EXDEV` surfaced before the rename, so a temporary file staged before the commit turns those failures into a refusal with nothing changed. After the commit the row is ahead of the file: row A of finding 2. The commit cannot be taken back; undoing it is a new write that can fail too. INFERRED.
- **What the caller is told.** READ `result_errors.py:98-134`. `unavailable` names `ENOSPC`; `invalid` names `ENAMETOOLONG`; `read_only` is a place that refuses "whoever the caller is"; `permission_denied` is about the caller, and its hint says to request access (`:229-234`). For a change that has landed, the precedents are a success carrying a warning (`kernel_store/store.py:263-267`) and the data key `in_doubt: true` (`result_errors.py:66-68`).
- **Back to agreement.** Spec 4's comparing pass, run for the failed paths, reads row A and writes what the row holds now. INFERRED.

## 8. Blocking

- **Today the tree hops for CPU, not for files.** `call_offloaded` runs work on one pool of `os.cpu_count()` threads. READ `offload.py:95`, `:134-148`, `:170-181`. Its users are a write's measurement (`backend.py:755`), an edit's matching (`writes.py:316`) and a keyed call's digests (`replays.py:307`). The module says the tree starts no other thread (`offload.py:44-53`), and that a cancelled await abandons a running worker, which finishes (`:25-31`).
- **10,000 files of 4 KiB, flushed.** EXECUTED `g_batch.out`; wall times moved fourfold between runs on the shared machine, so hops and stalls are the finding.

| Way | Hops | Longest loop stall | Wall |
|---|---|---|---|
| On the loop | 0 | 4,105 ms | 4.11 s |
| One hop a file, all submitted at once | 10,000 | 217 ms | 4.07 s |
| One hop for the batch | 1 | 7.2 ms | 5.30 s |
| Chunks of 256 files, one thread | 40 | 4.0 ms | 5.08 s |
| Chunks of 256 files, four threads | 40 | 2.3 ms | 2.32 s |

- One hop for the batch gives no point at which to stop or give the thread back; chunks do. Four threads is the whole pool here, so a batch that takes them holds every grep and read hop. INFERRED.
- **Cancellation.** A cancel between the commit and the file write leaves row A, and over stdio a cancel does land mid-call ([study 02](02-the-python-sdk.md), finding 8). The tree's answer is an attempt that runs to its end (`attempts.py:150-167`).
- **The writer lock.** SQLite has one writer per file, and a write behind it gives up after about twenty seconds. READ `storage/backends/sqlite.py:59-64`, `backend.py:142-144`. File writes inside the transaction would hold that lock for seconds per batch. INFERRED.

## What this means for spec 6

1. **The ordering: row, file, record.** Every stop reads as row A or as agreement, and the repair is the write (2). For `write`, stage the temporary files before the commit: the bodies are in hand, and most disk failures then refuse the call with nothing changed (1, 7). For verbs whose body is made in the transaction, read it back after the commit.
2. **Where it attaches.** Override each changing method: compare and stage before `super()`, finish after it. The file step must be safe to run twice, because a replayed answer arrives as a success (1).
3. **The replace routine.** `mkstemp` beside the target under one fixed prefix that specs 4 and 5 leave out; write; copy the target's mode, or give a new file `0o666` less the umask, with the executable bits as the row says; flush; `fstat`; rename; flush each changed directory once per batch. Refuse a path that crosses a symlinked directory. Create with a no-replace form. Sweep leftovers at start. Document that a replace drops the owner, extended attributes and hard links (3).
4. **The conflict rule: bring in first, then refuse once.** Before staging, `lstat` each target against the record. On a mismatch, or a disk failure of the "not as believed" class, run spec 4's pass for those paths and refuse the call with `conflict`. The change is then a row, so `if_vid` and history apply. No conflict copies. Use an exchange where the platform has one (4).
5. **The record that makes vfs's own write a no-op.** Size, `mtime` in nanoseconds, inode and mode from the `fstat` before the rename, with the row's `content_hash` and `version`; no `ctime`. A stat equal to the record is a no-op; otherwise hash, and a hash equal to the row refreshes the record. A record taken within the clock's step of its `mtime` is hashed once at its next comparison, as git does (5).
6. **The per-verb table** of finding 6, with three guards: a left-out path is refused, a directory is never removed recursively, and a copy is written from rows.
7. **The failure rule.** Before the commit, a refusal with nothing changed: `unavailable` for no space, `read_only` for a place the server may not write, `invalid` for a name the file system refuses, `conflict` for a disk not as believed. After the commit, the answer stays a success with one warning per path not written; those paths go to the comparing pass; the row is never undone (7).
8. **Blocking.** Always hop. Cut the file work into chunks by count and by bytes, run them in turn, and run the step to its end out of the caller's cancellation. Whether the thread is one of the shared pool or a new one listed in `offload.py` is a choice to take (8).
9. **What a test can pin by counting.** Through a spy on the routine, renames equal the rows answered `created` or `updated`, and are zero for `unchanged` and for a refused call. Hops are at most the batch over the chunk size. Commits are one, at the `mutate:before-commit` seam. A fault at staging leaves zero commits and zero temporary files. A fault between the commit and the rename leaves row A; the pass writes exactly the missing files, and a second pass writes none. After vfs's own write, the pass opens no file. No clock is read.
10. **Two accepted sentences hold only when the disk takes the file.** `documentation/reference/mcp-server.md:90`: "The change is made in the database and on the disk." `documentation/tutorials/serve-a-folder-over-mcp.md:135`: "VFS wrote it to the database and to the disk, so the two agree." After a commit whose file write fails, the two differ until the pass runs (7).

## Not read or not checked

- macOS and Windows: nothing ran on either; Windows rests on git's source and CPython's.
- SQLite's atomic-commit page: `www.sqlite.org` is outside the network policy; its source file was read instead.
- The kernel's timestamp code, why ext4 showed no racy entry, and what ext4 does to an unflushed renamed file after a power loss.
- The cost of a real flush; FAT, network and case-insensitive file systems.
- rclone bisync's code, and Mutagen's `sspl` directory.
- Spec 4's record and pass do not exist; a dict stood in, and the record's fields here are a proposal.
- Postgres, two servers on one folder, and `EROFS`, `EDQUOT` and `EIO`. No test file was run.

## One line

Commit the row, replace the file through a temporary file checked against the stat record, write the record last, and let one comparison of record, row and file repair every stop in between.
