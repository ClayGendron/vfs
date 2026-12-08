# A change made through vfs on a served folder is written to the file on the disk, so the database and the disk agree and a person's own tools see the change

A draft, written on 2026-12-08, and amended the same day to answer [its review](reviews/2026-12-08-spec-6-spec-review.md), whose first verdict was "Not yet" with three Highs, and again to answer its second round. Nothing is built. It was checked against `dev` at `c6a16bb4`. It is spec 6 of [the plan](plan.md): a write, edit, move, copy, delete, restore, mkdir or mode change made through vfs on a `LocalStorage` lands in the database and in the file on the disk. It rests on [study 10](research/studies/10-writing-a-change-to-a-database-and-to-a-file.md), whose probes are kept under [experiments/10-write-through](research/studies/experiments/10-write-through/), on [study 09](research/studies/09-watching-a-folder-for-changes.md) and [study 08](research/studies/08-reading-a-folder-into-an-index-and-finding-what-changed.md), and on six probes of its own, kept with their outputs under [experiments/12-disk-write-seam](research/studies/experiments/12-disk-write-seam/), and five more run for the amendments, under [its folder `amend`](research/studies/experiments/12-disk-write-seam/amend/). A bare `x.out` below is a file in that folder, the output of the probe `x.py` beside it; `amend/x.out` is in its `amend` folder; `10/x.out` is the file `x.out` of study 10, under [experiments/10-write-through/outputs](research/studies/experiments/10-write-through/outputs/). It stands on [spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md), which is specified and not built, and it replaces one rule of spec 4, named under "Earlier decisions this reverses".

## The outcome wanted

A client calls `write` on `/policies/mfa.md` through a served folder. When the call answers, the row holds the new body and `policies/mfa.md` on the disk holds the same bytes. A person's editor, `git diff` and `cat` show the change. The next check of the folder against the database finds nothing to do.

The same holds for the other seven changing verbs. An `edit` replaces the file whole. A `delete` removes the file, and the deleted row keeps its bytes. A `restore` writes the file back. A `move` renames the file or the directory. A `copy` writes the new files. A `mkdir` makes the directory. A `chmod` sets or clears the file's execute bits.

A person saves the file in an editor a moment before the client's call. The call is refused once with `vfs.conflict`, the person's bytes are read into the database, and the client reads them and tries again. The person's bytes are never replaced unseen.

The disk is full when the file is written. The call still answers success, because the database took the change, and the answer carries one warning that says the file was not written and why. A shell line through the `cli` tool prints that warning on its standard error and exits 0. The file is written by the next check of the folder, or by the next change to that path.

A server started with `--read-only` writes no file on the disk, not even one an earlier run left owed. Those writes stay owed until a server without the option starts.

The process is killed between the database's commit and the file's rename. At the next start the file is written from the row, unless a person changed the file in between, in which case the person's bytes are read in and vfs's body is the version beneath them.

Three pages state the behaviour: [The MCP Server](../../documentation/reference/mcp-server.md) under "Serving a Folder", [the tutorial](../../documentation/tutorials/serve-a-folder-over-mcp.md) at step 4, and [the explanation](../../documentation/explanation/how-vfs-is-served-over-mcp.md) under "Why a Served Folder Is Kept in a Database". How it is seen: the tests under Tests, and the tutorial's step 4 run by hand once spec 8 lands.

## Builds on

- `DatabaseStorage` and `SQLiteStorage`, built on `dev`. Every changing method hands a closure to `DatabaseStorage._mutate`, which commits once on success (`src/vfs/storage/backends/database/backend.py:1634-1689`).
- The process pool for blocking work, built on `dev`: `call_offloaded` and its laws (`src/vfs/offload.py:16-36`, `:134-148`, `:170-181`).
- The classified error and the warning that leaves success as it was, built on `dev` (`src/vfs/result_errors.py:149-163`, `:556-602`).
- `run_to_its_end`, built on `dev`: an awaited step that a cancelled caller cannot stop half way (`src/vfs/storage/backends/database/attempts.py:150-167`).
- The named seam for a test that must stop a call at a point, built on `dev` (`src/vfs/storage/backends/database/seams.py:41-52`, `:64-71`).
- The shell's host, built on `dev`: every changing request of a line is one verb call in `_Host._mutate` (`src/vfs/shell/host.py:587-618`), a refusal becomes one of eight host errors by `_HOST_ERROR` (`host.py:119-127`, `:621-631`), and a refusal is kept as a fact of the line (`host.py:440-447`). A builtin prints a verb's facts through `report` (`src/vfs/shell/invocation.py:260-284`); `report` skips every warning that is not a cut (`:276-278`), and `reason` prints the detail for a kind with no `strerror` text (`:292-304`).
- The keys of an error's `data` that more than one module reads are named constants of `src/vfs/result_errors.py` (`:31-35`, `TRASHED_KEY` and its neighbours), re-exported by `vfs.results.kinds` (`src/vfs/results/kinds.py:16-38`).
- [Spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md), specified and not built. The shapes relied on, by spec 4's decision number:
  - Decision 1: `LocalStorage` is a subclass of `SQLiteStorage` in the package `src/vfs/storage/backends/local/`.
  - Decision 4: the constructor resolves the folder with `os.path.realpath`, makes the state directory, takes the folder's lock, and then makes `.vfs/tmp` with mode `0o700` and empties it, in that order. The last step is this spec's decisions 13 and 14, landed in spec 4.
  - Decision 6: the state directory is `.vfs/`, with `storage.db`, `lock`, `tmp` and a `.gitignore` of three lines, `/storage.db*`, `/lock` and `/tmp/`, written when absent and never rewritten; the names are constants in `layout.py`, `STAGING_DIRECTORY = "tmp"` among them.
  - Decision 2: the constructor's arguments. This spec adds one, `write_files: bool = True` (decision 33 here), in `storage.py` when it lands; spec 4's decision 2 names it as this spec's, as its decision 20 names the opening settle. The same decision states that `LocalStorage` takes no `owner_floor` and passes `False` (spec 7, decision 31), so a served folder is built `LocalStorage(folder=folder, write_files=not read_only)`.
  - Decision 8: one process holds a folder at a time.
  - Decision 9, quoted as it stands: "Case is kept as the disk lists it, and no case is folded: vfs is case-sensitive, and a disk that folds case cannot hold two names that differ by case, so the mapping from the disk is one to one either way." The mapping, a file system that folds case included, is spec 4's to decide. Decision 35 here says what a write does when the disk resolves a name to a file spelled otherwise, and it holds whatever spec 4 decides for its own pass over given paths.
  - Decision 10: `to_disk_path(folder, path, listings=None, *, folds_case=False, flavour=os.path) -> str` gives the disk path of a vfs path. Where `folds_case` is false it lists a parent only for a segment that holds a character outside ASCII; where it is true it looks every segment up in its parent's listing. A `listings` the caller keeps lists each directory once. It raises `DiskNameError`, a `ValueError` whose `reason` is `forbidden` for a segment `forbidden_on_disk(segment)` refuses or a result outside the folder, and `spelling_taken`, with the disk's name in `on_disk`, where the disk folds case and holds the name under another spelling. `self._folds_case`, learned once by the constructor (spec 4's decision 4), is the value passed. Decisions 11, 20, 22 and 35 here use these and decide no mapping of their own.
  - Decision 12: a link is never followed. `FolderOpener`, with `Parent`, `Opened` and `BY_DIRECTORY`, is spec 4's one routine that opens a directory or a file of the folder: no link followed, no wait on a special file, the kind checked on the open descriptor, and one mapping from errno to a refusal. The walk of decision 11 here opens each parent through `FolderOpener.directory` from `FolderOpener.root` down, and settle opens a file to hash it and to change its mode through `FolderOpener.file`, relative to its parent (decisions 11 and 12 here).
  - Decision 11: the reasons a file is skipped, and their warning kinds.
  - Decision 13: `LEFT_OUT_NAMES = {".vfs", ".git"}`, and `TEMPORARY_PREFIX = ".vfs-tmp-"`, a name prefix the read leaves out and reserves for this spec.
  - Decision 18: text is strict UTF-8 with no NUL byte, read as bytes with the byte-order mark and the carriage returns kept; `executable` is `st_mode & 0o100`, and where the file system carries no execute bit, as on Windows, the pass leaves the row's bit as it is.
  - Decision 20: `scan(paths=None, *, index=True, progress=None) -> Scan`.
  - Decision 21: the record table `vfs_local_files`, one row a path, with the columns `path`, `kind` (`f` or `d`), `size`, `mtime_ns`, `inode`, `executable`, `content_hash` and `settled`.
  - Decision 23: the disk is compared with the record, never with the row; a record is trusted by its stat alone when it is settled; `file_system_now(lock_path)` reads the file system's own clock by touching `.vfs/lock`.
  - Decision 26: a batch of the pass is `SQLiteStorage.delete(self, ...)`, then `SQLiteStorage.write(self, ..., authority=Authority.system())`, then the records. The pass names the inherited methods, so it reaches the database alone once this spec overrides the verbs (decision 3 here).
  - Decision 28: a recorded path gone from the disk is deleted through the storage's delete, which keeps the deleted row.
  - Decision 29: one pass runs at a time under an `asyncio.Lock`, `self._pass_lock`, and no verb waits on that lock; `LocalStorage._pass_running() -> bool` answers whether a pass holds it.
  - Decision 30: a pass over given paths; and `left_out(folder, paths, exclude, *, directories=()) -> dict[Path, LeftOutRule]` in `ignore.py`, the judgement of whether a path is left out, which answers `name`, `temporary`, `gitignore` or `exclude` for each path left out and reads the `.gitignore` files of the paths' ancestors.
  - Decision 32: `Scan.errors` holds at most `SCAN_WARNINGS = 100` warnings.
  - Decision 34: record statements are built in `records.py` and run through `_rows` and `_execute_maintenance` (`backend.py:1511-1524`, `:1551-1558`); `LocalStorage._ensure_tables()` makes every table of `LOCAL_METADATA` that is absent, once a storage object, and is called by the first pass; `vfs_local_pending`, whose shape is decision 5 here, is declared on that metadata in `pending.py` by spec 4, so it is made with the record table.
- Spec 4 is not edited by this spec, and every seam above is built and tested in spec 4, so that this spec's build changes no line spec 4 lands for them. Two of spec 4's behaviours are changed by this spec when it lands, and Scope names the files:
  - Decision 20: `scan` begins, once it holds its lock, by settling the marks in its range, and the warnings of that step join `Scan.errors` (decision 28 here). This spec adds the step to `scan.py`.
  - Decision 31: its last two sentences, the rule for a file changed on both sides, are replaced by decisions 22 to 26 here, and its test `test_the_disk_wins_when_both_changed_and_the_replaced_body_is_a_version` by this spec's (Tests).
- [Spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md), a unit of this plan written at the same moment, specified and not built. It was read where it names this spec. Its decision 23 drops every event under a name in `LEFT_OUT_NAMES`, which covers `.vfs/tmp`, and every name with `TEMPORARY_PREFIX`; its decision 24 tells vfs's own write by spec 4's record alone. Both agree with decision 15 here, which is the rule. Its product is a hint, a set of paths handed to `scan`, by the plan's seam. Its decision 29 states that a verb never waits for a running pass, as decision 23 here decides. Spec 5 starts no pass for a mark: a mark left by a failed write is settled by the next pass over its path, or by the next whole pass, spec 5's safety pass (its decision 19) at the latest (decision 28 here).
- [Spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md), a unit of this plan written at the same moment, read where it names this spec. A server started read-only refuses every changing verb before the storage is reached (its decision 26), and its passes still run (its decision 28). Each pass begins with the settle of decision 28 here, so the mount alone does not keep the files untouched: the storage is also told to write no file, by decision 33 here, `LocalStorage(..., write_files=False)`. Spec 7 owns the setting and quotes decision 33; its decision 30's start order builds the storage with `write_files=not read_only`.
- [Spec 8](spec-8-vfs-serve-is-one-command.md), a unit of this plan. Its start pass is the repair of decision 28. It builds the storage with `LocalStorage(folder=folder, write_files=not read_only)` (its decision 14, step 4; decision 33 here).

## Terms

- **The row**: the entry in `vfs_entries` at a path, with its body in the database.
- **The record**: spec 4's row of `vfs_local_files` at a path: what the disk held when vfs last saw it.
- **The mark**: a row of this spec's table `vfs_local_pending` at a path. It says the row was changed through vfs and the disk has not yet been made to agree.
- **A changing verb**: one of `write`, `edit`, `delete`, `restore`, `mkdir`, `move`, `copy` and `chmod`.
- **The look**: the comparison of the disk with the record made inside the verb's transaction, before the commit.
- **The disk step**: the work after the commit that writes, renames or removes files and then writes the records.
- **Settle**: the one routine that does the disk step. The verb runs it, the next pass runs it, and the next start runs it.
- **As recorded**: a path whose `lstat` agrees with its record. With no record, nothing is at the path. With a file record, a regular file with the record's size, modification time and inode. With a directory record, a directory.
- **The pass**: spec 4's `scan`. To **bring in** a path is to run the pass over it, so that the database holds what the disk holds.
- **The staging directory**: `.vfs/tmp`, where a file is written before it is renamed onto its target.
- **Left out**: a path spec 4's read does not bring in: `.vfs`, `.git`, a name that begins with the temporary prefix, and what the ignore rules or `exclude` name.

## What the code does today

1. Each changing method builds a closure and hands it to `_mutate` (`backend.py:740-814` for `write`, `:816-843` `chmod`, `:845-881` `edit`, `:883-922` `delete`, `:924-994` `restore`, `:1035-1068` `mkdir`, `:1070-1081` `move`, `:1083-1093` `copy`). `_mutate` looks up a kept answer for a request key first (`:1669-1671`), runs the closure on a session (`:1676`), and commits only when the answer is a success (`:1677-1680`).
2. The rights of the caller are judged inside the closure, in the transaction (`backend.py:776-781`). No method of the storage judges rights without running the verb.
3. On SQLite each attempt of a call runs in a task of its own (`attempts.py:93`, and `core.py:181-218`). A task copies the context variables of the task that started it, so a value set around `super()` is seen inside the attempt.
4. Run, `a_attach.out`: a subclass that overrides `_mutate` and wraps the closure can insert rows of its own on the same session, and they commit with the verb's rows. The commit count stays 1 and the statement count rises by 1, for one path or for 10,000. A write that is answered `unchanged`, a refused write, and a replayed keyed call leave no such row. An attempt that was retried ran the wrapped closure twice and left one set of rows.
5. Run, `a_attach.out`: a call answers a row for each path it changed, with three gaps. A `move` and a `copy` answer the destination alone. A `delete` or a `restore` of a directory answers one row, the directory. A `write` with `parents=True` that makes two directories answers one row, the file.
6. A body is not in the entries row: bodies are in `vfs_content` and `vfs_blobs` (`src/vfs/models/rows.py:408-411`). Run, `f_read_back.out`: one `read` that names the columns `content`, `data`, `content_hash`, `kind` and `executable` answers `content` for a row that holds text and `data` for a row that holds bytes, and a path with no live row is a `vfs.not_found` error on that path alone. Text comes back with its carriage returns.
7. Run, `a_attach.out`: a `read` of 10,000 files by path is 2 to 8 statements, a `stat` of 10,000 paths is 2 statements, and a `tree` read in pages of 2,000 is 3 statements a page.
8. A deleted row stays at its path with a mark of deletion, and `restore` clears it (`src/vfs/storage/backends/database/trash.py:1-52`). `destroy` acts on deleted rows (`backend.py:996-1033`).
9. A move never replaces what stands at its destination, and a move of a directory rewrites the path of every row below it in the same transaction (`src/vfs/storage/backends/database/topology.py:1-26`, `:396`, `:447`; `src/vfs/base.py:1513`).
10. `chmod` sets one bit, `executable`, on a file's row. It makes one more version number and no version row, and answers `unchanged` when the bit already holds (`src/vfs/storage/backends/database/modes.py:1-13`, `rows.py:433`). It takes no request key (`backend.py:816-843`). A `write` that does not state the bit keeps the row's bit (`src/vfs/storage/backends/database/writes.py:635-641`).
11. `/.vfs` in the namespace takes no change: the path is refused before a storage is reached (`src/vfs/paths.py:888-915`).
12. The kinds an error can carry are a closed set (`result_errors.py:42-137`). `read_only` means the target takes no change, whoever the caller is (`:107`). `conflict` means the target is not in the state the call required (`:119`). `unavailable` names a full disk as one of its causes (`:127`). `unsupported` may be produced only by the capability check (`:61-62`). `invalid` and `internal` must carry a detail (`:553`).
13. A storage declares that its atomic unit is the call (`src/vfs/storage/protocol.py:59-71`, `:129`, `:137-156`).
14. A call that succeeded and whose follow-up step failed is answered as a success with a warning (`src/vfs/kernel_store/store.py:253-268`).
15. Blocking work is hopped to the process pool, one unit of work a hop, and a hop is bounded by `CONTENT_BYTE_BUDGET`, 32 MiB (`offload.py:95-99`, `:170-181`).
16. Run by study 10, `10/b_replace.out`: a file made by `mkstemp` has mode `0600`; a replace by rename drops the target's owner, extended attributes and hard links; a rename onto a symbolic link replaces the link; a rename through a directory that is a symbolic link lands outside the folder; a file of mode `0444` is replaced without complaint.
17. Run by study 10, `10/i_window.out`: a routine that compares and then renames loses a change made between the two.
18. Run by study 09, [`7_self_write.out`](research/studies/experiments/09-watching-a-folder/out/7_self_write.out): a file staged under `.vfs/tmp` and renamed onto its target raises one event outside `.vfs`, a `MOVED_TO` at the target; staged beside its target it raises five. The stat taken from the open temporary file equals the target's stat after the rename.
19. Run, `amend/h3_shell_today.out`, a `SQLiteStorage` whose `write` and `edit` add a warning or answer a `conflict`, through `fs.cli` as a named caller: a redirection whose write answers success with a warning prints nothing and exits 0, and the line keeps no fact of it; the `edit` builtin does the same. A redirection refused `conflict` prints `bash: line 1: /conflict/a.md: Invalid argument` and exits 1; the `edit` builtin prints the refusal's own words, by `reason` (`invocation.py:292-304`). A redirection refused by a posture of `read` prints `bash: line 1: /locked/a.md: Permission denied`, the tutorial's sample.
20. Run, `amend/m2_parent_swap.out`, on ext4 and tmpfs: a routine that checks a parent once and then names full paths replaces, removes, makes, removes a directory and changes a mode outside the folder when the parent is swapped for a link after the check. The same calls made relative to a descriptor of the parent, opened segment by segment with `O_DIRECTORY | O_NOFOLLOW`, land inside the folder in all five; a link standing at the walk is refused with `ENOTDIR`. `os.supports_dir_fd` holds `open`, `stat`, `mkdir`, `rename`, `unlink` and `rmdir` here.
21. Run, `amend/h1_order.out`, on ramfs, tmpfs and ext4, 2,000 tries each, a same-size save in place made straight after each rename: with the clock read after the rename, ramfs settled 2 records over the save's bytes behind an equal stat, and 329 with one reading after a chunk of 512 renames. With the clock read before the rename, none was. With the staged file's time set to a reading taken before it was staged, less one nanosecond, every record was settled and none was wrong, on all three.
22. Run, `amend/h4_link_on_the_way.out`, on ext4, a walk that opens each segment with `O_DIRECTORY | O_NOFOLLOW` after an `fstatat` with no link followed, and maps an open's errno as spec 4's `FolderOpener` does (`ENOENT` and `ENOTDIR` to `changing`, spec 4's decision 12): the open of a link on the way fails with `ENOTDIR`, so a look that opens every segment takes the path as changed, and after a bring-in that changes nothing the second look does the same; a client was answered `unavailable` on each of three tries, for a link to a directory outside the folder, one inside it, and a dangling link. A look that refuses a segment whose `fstatat` status is a link, before the open, answered `wrong_kind` after one look on every try.

## The problem

1. **A change through vfs reaches the database alone.** Under spec 4 a `write` to a served folder changes a row. The file on the disk keeps its old bytes, and the next pass reads the old bytes back in as a change. The three pages promise the opposite.
2. **Two stores share no transaction.** A database commit and a file rename cannot be made one act. Whatever order is chosen, a stop between the two leaves them apart, and something must bring them back together without losing either side's bytes.
3. **A person is writing the same files.** An editor saves by renaming a new file over the old. A rename from vfs a moment later replaces the person's save. Nothing in the tree compares the disk with what vfs last saw before it writes.
4. **vfs's own write looks like a person's.** A file vfs wrote has a new size, time and inode. Unless the record is set to what was written, the next pass reads every such file again: 1,050,000 reads a day at the reference deployment, each to learn nothing.
5. **The disk can refuse.** A full disk, a directory without write permission, a read-only file system, a name the file system will not take. The database has already committed when the disk says no.
6. **The cost rides on the write multiplier.** A file write is about 1,050,000 a day: 50,000 single-file writes in working hours and a nightly 1,000,000 in batches of 10,000. A round trip or a thread hop a file adds a million of each. A batch of 10,000 must stay a bounded number of statements and hops.
7. **Some of what vfs holds has no file, and some of what a file has vfs does not hold.** Edges, grants, versions and deleted rows have no form on the disk. Mode bits beyond one, owners, extended attributes and links have no form in vfs. Each needs a stated rule, or a replace quietly drops it.

## Decisions

### Where the change attaches

1. **Decided 2026-12-08: eight verbs reach the disk, and nothing else does.**

   | Method of the storage | Reaches the disk | Why |
   |---|---|---|
   | `write`, `edit`, `delete`, `restore`, `mkdir`, `move`, `copy`, `chmod` | yes | Each changes a row that is a file or a directory on the disk |
   | `destroy` | no | It removes a deleted row for good (today 8). A deleted row has no file, by decision 21 |
   | `mkedge`, `rmedge` | no | An edge has no form on the disk (decision 29) |
   | the grant, posture and membership verbs (`backend.py:1166-1318`) | no | Rights have no form on the disk (decision 29) |
   | every read | no | A read changes nothing |

   The list is study 10's recommendation 2, taken. The reason for naming each verb and not hooking the one commit seam alone is that a subclass sees a call's arguments only in the verb's own method, and a `move` answers no source (today 5).

2. **Decided 2026-12-08: `LocalStorage` overrides the eight verbs and the one runner that commits, `_mutate`, and a context variable joins the two.** Each verb override is three lines: it hands the inherited method and its arguments to one private coroutine, `_through_disk`. The work, in order:

   | Step | Where | What runs |
   |---|---|---|
   | 1 | before `super()` | Spec 4's `_ensure_tables()` (its decision 34; decision 5 here). A `DiskCall` is made and set in the context variable `_DISK_CALL`. For `move`, the `DiskCall` holds the source of each destination, read from `operations` |
   | 2 | inside `super()`, inside the transaction, after the verb's own body has succeeded | The `_mutate` override finds the `DiskCall`, clears its `marked`, `changed` and `refusal`, takes the changed paths from the answered rows, and, on a storage built with `write_files=False`, answers decision 33's refusal. Otherwise it runs the look (decisions 20 and 22) and inserts the marks (decision 6). A refusal here is answered in place of the result, so `_mutate` commits nothing (today 1) |
   | 3 | after `super()` answers a refusal the look made | The paths the look found changed are brought in (decision 23), and the refusal is answered |
   | 4 | after `super()` answers success with marks | `await seam("local:after-commit")`, then `run_to_its_end(self._settle(marked))` (decision 9). Paths the disk step kept are brought in (decision 26). The warnings are added to the answer |
   | 5 | always | The context variable is reset in a `finally` |

   `DiskCall` is a private class of `storage.py` with four fields: `sources: dict[Path, Path]`, `marked: list[Path]`, `changed: list[Path]` and `refusal: list[ResultError]`. The `_mutate` override does nothing but call `super()._mutate` when `_DISK_CALL` is unset. The context variable reaches the attempt because the attempt's task copies the caller's context (today 3); the same mechanism carries the attempt's own mark (`attempts.py:93`). Run, `a_attach.out`: with this shape the marks commit with the rows, a refused, `unchanged` or replayed call leaves none, and a retried attempt leaves one set. The wrapped closure clears the three lists before it runs the look, so a retried attempt leaves one set in the `DiskCall` as it leaves one set of marks.

   The look and the marks run inside the transaction and after the body for three reasons. The rights gate runs inside the body (today 2), so a caller without rights is refused before the disk is looked at and learns nothing about it. A replayed call and a call refused by the database cost no look. And the answered rows say which paths changed, which the arguments alone do not: an entry answered `unchanged` owes nothing.

   The verb waits for its disk step. The call answers after the file is written, so the sentence "the agent's change is in your file" is true when the tool call returns.

3. **Decided 2026-12-08: a call made with no `DiskCall` owes no disk work, and the pass and settle make their calls that way.** The pass writes what the disk already holds, so it calls `SQLiteStorage.write(self, ...)` and `SQLiteStorage.delete(self, ...)`, the inherited methods. Settle reads rows through `SQLiteStorage.stat`, `SQLiteStorage.read` and `SQLiteStorage.tree` as the system actor. Run, `a_attach.out`: a write made past the override leaves no mark. Spec 4's decision 26 already names the inherited methods, so the pass needs no change for this.

4. **Decided 2026-12-08: no verb gains an argument, an answer type or a capability, and the storage's atomic unit stays the call.** The constitution allows an extension only as a new named operation (`context/standards/constitution.md:113`); this spec adds none. The atomic unit speaks of rows (today 13): the rows of a call commit together or not at all, as before. The files follow the rows, one at a time, and decision 8 says what a stop leaves. The conflict mode the constitution asks every write path to declare (`constitution.md:122`) is, against the disk, reject on conflict: decision 23.

### The mark

5. **Decided 2026-12-08: the mark is a table of `LocalStorage`'s own, `vfs_local_pending`, in the same database.** It is declared in `src/vfs/storage/backends/local/pending.py` on `LOCAL_METADATA`, the `MetaData` spec 4's record table uses. The declaration and `PENDING_TABLE` are landed by spec 4 (its decision 34), so that the table is made from spec 4's first pass; the shape below is decided here, and this spec adds the table's statements to `pending.py`.

   | Column | Type | Meaning |
   |---|---|---|
   | `path` | the type of `vfs_entries.path`, primary key | The vfs path whose row is ahead of the disk |
   | `source` | the same type, null | For a move, the path the row was moved from; null for every other verb |

   On SQLite the table is `WITHOUT ROWID`, as the record table is. A mark at a path covers the path and, when the path is or was a directory, everything below it. Spec 4's `_ensure_tables()` makes both tables when absent: one read of the schema and one commit, once in the life of a storage object, remembered in a flag (spec 4, decision 34). Spec 4's first pass calls it, and the first changing call calls it here (decision 2).

   The alternative was no table: find the paths that owe disk work by comparing every record with its row at each start. That is one row read a record, 10,000,000 at a start of the reference deployment. The mark makes a start cost one statement when nothing is owed.

6. **Decided 2026-12-08: a mark is written in the verb's transaction and removed in the commit that writes the record.** The insert is one statement for each `parameter_budget // 2` paths, an upsert that leaves a standing mark's `source` as it is when the new one is null. It runs through the session the verb's body used, so it commits or rolls back with the row. Settle removes the mark and writes the record in one commit through `_execute_maintenance`. A mark therefore stands exactly while the row may differ from the disk for a reason vfs made.

### The order of the two stores

7. **Decided 2026-12-08: the order is the row with its mark, then the file, then the record.** Study 10's section 2 compared the orders, and its recommendation 1 is taken in this form. The database goes first because it is the store that can refuse: rights, preconditions, a request key, a full batch. A file written first would have to be undone when the database refused. The record goes last because it is the claim "the disk holds this", and it must not be durable before the file is.

   One part of recommendation 1 is not taken: staging a `write`'s bytes on the disk before the commit. It would put a caller's bytes on the disk before the caller's rights are judged (today 2). It would stage entries that are then answered `unchanged` or replayed. And it covers `write` alone: `edit`, `restore` and `copy` make their bodies inside the transaction, so a second order would be needed for them, and the table of decision 8 would double. The cost of not staging is that a full disk is found after the commit; decision 27 answers that case.

8. **Decided 2026-12-08: every point a call can stop at leaves a state that settle repairs, and none loses a person's bytes.** Run as a sketch, `d_orderings.out`; the columns are what stands after the stop.

   | Stopped | Mark | Row | File | Record | What repairs it, and to what |
   |---|---|---|---|---|---|
   | Before the commit | none | old | old | old | Nothing to repair. The call was answered a failure or never answered |
   | After the commit, before any file work | yes | new | old | old | Settle writes the file from the row and the record |
   | After the temporary file is written, before the rename | yes | new | old | old | The constructor empties the staging directory (decision 14). Settle writes the file |
   | After the rename, before the record's commit | yes | new | new | old | Settle finds the stat differs from the record and the file's hash equals the row's. It writes the record and no file |
   | After the record's commit | none | new | new | new | Agreement |
   | Part way through a batch | on the rest | new | new for the chunks done | new for the chunks done | Settle does the rest |
   | After the commit, and another writer saved the file before the repair | yes | vfs's | the other writer's | old | The file is kept and brought in. The row holds the other writer's bytes and vfs's body is the version beneath (decision 26) |
   | After the commit of a delete, before the unlink | yes | deleted | old | old | Settle removes the file and the record |
   | After a power loss that kept the record's commit and lost the rename | none | new | old | new | The next pass sees a stat that differs from the record and brings the old file in as a change on the disk. vfs's body is the version beneath. Decision 17's flushes exist to prevent this state |

   In `d_orderings.out` a second repair after each case wrote and removed nothing.

   One more state follows the record's commit: a person saves the file in place after vfs's rename, with the same size. The record holds the time vfs gave the staged file, which is below a reading of the file system's clock taken before the file was staged (decision 18). The save gets a time from the same clock at or after that reading, so its stat differs from the record, and the next pass reads it. Run, `amend/h1_order.out`: 0 of 2,000 records were settled over a save's bytes behind an equal stat, on ramfs, tmpfs and ext4, against 2 and 329 on ramfs under the draft's order.

### Settle

9. **Decided 2026-12-08: one routine, `_settle`, does every disk step, and it works in chunks of a declared size under one lock.** It lives in `src/vfs/storage/backends/local/settle.py`:

   ```python
   async def settle(storage: LocalStorage, paths: Sequence[Path] | None) -> Settled: ...

   @dataclass(frozen=True, slots=True)
   class Settled:
       warnings: list[ResultError]
       kept: list[Path]
   ```

   `LocalStorage._settle(paths)` calls it. With `paths`, it settles the marks at those paths. With `None`, it settles every mark, read in pages of spec 4's `RECORD_PAGE` in path order. It never calls `scan`. The work for each chunk of at most `DISK_CHUNK_FILES = 64` paths, under `self._disk_lock`, an `asyncio.Lock` of the storage:

   0. On a storage built with `write_files=False`, settle returns `Settled([], [])` before any statement or file call, and every mark stands (decision 33).
   1. The marks among the chunk's paths: one select. A path with no mark is dropped. A chunk with no mark ends here, which is what a second run costs.
   2. The records at those paths and at their sources: one select.
   3. The rows: `SQLiteStorage.stat` as the system actor. A path answered `vfs.not_found` has no live row.
   4. The chunk is cut where the sum of the rows' `size_bytes` passes `DISK_CHUNK_BYTES = CONTENT_BYTE_BUDGET`, 32 MiB. A file larger than the budget is a piece of its own.
   5. For each piece, the bodies are read back: one `SQLiteStorage.read` naming `content`, `data`, `content_hash`, `kind` and `executable` (today 6).
   6. One hop, `call_offloaded`, runs the piece's file work: `disk.apply(folder, items) -> Applied` in `src/vfs/storage/backends/local/disk.py`, a plain function that touches no database. It makes the comparison of decision 10 and runs the routine of decision 12.
   7. `await seam("local:after-files")`, then one commit through `_execute_maintenance`: the records of the paths done are upserted or removed, and the marks of the paths done and of the paths kept are removed. A path whose file work failed keeps its mark.

   A mark on a directory is settled in pages: `SQLiteStorage.tree` pages of `TREE_PAGE_ROWS = 2_000` rows below a directory that has a row, and pages of `RECORD_PAGE` records below a directory that has none. Each page's paths go through steps 4 to 7. The directory's mark is removed in the last page's commit, so a stop part way leaves the mark and the next run does only what is left: a file already written is found as recorded with a record that holds the row's hash, and is skipped.

   The body is always read back from the database inside the lock, and never carried from the verb's arguments. The file then holds what the database holds at the moment the file is written. When two calls change one path, whichever settles first writes the later row, and the second finds no mark. Carrying the bodies in hand would save one read a chunk and would need a rule for which of two bodies is newer; it is named as a later saving, and is under Choices to confirm.

   One chunk runs at a time on a storage, so a storage uses at most one thread of the process pool for file work and one for a look. Study 10's section 8 measured four threads at 2.32 s against one at 5.08 s for 10,000 flushed files (`10/g_batch.out`), on a disk that ignores a flush. One thread is taken because the pool's `OFFLOAD_WORKERS` threads are shared with every read's decode (`offload.py:95`), and a nightly batch must not take them all. It is under Choices to confirm.

   The chunk is 64 files so that `_disk_lock` is held for well under a second on a disk that honours a flush. Every figure measured here is from ext4 mounted without barriers, which ignores a flush: 151 µs a flushed file at the median (`c_flush.out`), so a chunk of 64 holds the lock about 30 ms there. At 2 to 10 ms a flush, an assumption until it is measured, a chunk of 64 holds it 0.13 to 0.64 s; a chunk of 512, the draft's, would hold it 1 to 5 s, and a single-file write behind the nightly batch would wait that long. The measurement that must be made before the flush and the chunk are final is named under Not checked.

   `kept` is bounded: when more than `DISK_WARNINGS = 100` paths below one marked directory are kept, the directory's own path stands for them.

10. **Decided 2026-12-08: settle compares three things, the row, the record and the disk, and the disk is touched only when it is as recorded.** For a path whose row is a file:

    | The disk | The row against the record | What settle does |
    |---|---|---|
    | Nothing there, no record | | The parents are made (decision 11), the file is written new, the record is written, the mark removed |
    | As recorded | Same hash, same bit | The mark is removed. Nothing is written |
    | As recorded | Same hash, the bit differs | `os.chmod` in place by decision 16. The record's `executable` is set. No file is replaced |
    | As recorded | The hash differs | The file is replaced whole by decision 12. The record is written |
    | A regular file, not as recorded, whose bytes hash to the row's hash | | The record is written from an `lstat` taken before the bytes were read and checked again after. No file is written |
    | Anything else: a changed file, a file where none was recorded, no file where one was recorded, a symbolic link, a directory, a special file | | The disk is kept. The mark is removed. The path is returned in `kept` with a `vfs.conflict` warning (decision 26) |

    For a path with no live row:

    | The record | The disk | What settle does |
    |---|---|---|
    | A file | As recorded | `os.unlink` after a second `lstat`. The record is removed |
    | A file | Not as recorded | The disk is kept. The record stays for the pass. The path is returned in `kept` |
    | A directory | | The removal of decision 21's directory row |
    | None | Nothing there | The mark is removed |
    | None | Something there | The disk is kept. The path is returned in `kept` |

    For a path whose row is a directory: a directory on the disk is recorded; nothing on the disk is made with `os.mkdir` and recorded; anything else is kept and returned in `kept`. A mark with a `source` is settled by decision 21's move rows first.

    "As recorded" for a file whose record is not settled also needs the file's bytes to hash to the record's hash. The file is opened by spec 4's safe open, relative to its parent's descriptor (decision 11), read in pieces of 1 MiB and hashed with SHA-256 before it is replaced or removed. A settled record is trusted by its stat, which is what spec 4's decision 23 means by settled. The hash is the rule and the stat is the shortcut, as study 10's recommendation 5 says; it is taken.

    The hash is made only when the record's `mtime_ns` is below a reading of the file system's clock taken before the hash, step 2 of decision 12. A save in place after that reading then gets a later time, and the second look of decision 12 sees it. A record whose time is not below the reading describes a file changed within the clock's last step, where a same-size save after the hash could keep the recorded time. Such a path is not replaced or removed: its mark stays, and the call carries decision 27's warning `just_changed`, retryable. The next settle writes it. Run, `amend/h1_order.out`, part 2, on ramfs, a coarse clock: with no such guard 1,988 of 2,000 same-size saves made after the hash were replaced unseen; with it, none was, and 1,997 paths were left owed. In that probe each file was written the instant before the hash; a file last saved longer ago than one step of the clock passes the guard. On tmpfs and ext4 no path was left owed and no save was missed.

    A path that is left out when settle reaches it, by decision 20's judgement, loses its mark and gets no disk work.

11. **Decided 2026-12-08: a disk path is resolved once a file inside the hop, parents that are missing on the disk are made, and every call that changes the disk is made relative to a descriptor of its parent, opened from the folder down with no link followed, so that a write lands inside the folder whatever is swapped while it runs.** `to_disk_path(folder, path, listings, folds_case=self._folds_case)` is called with a cache of directory listings that lives for one hop. On a disk that does not fold case it lists a parent only for a segment that holds a character outside ASCII, which is the only case where the disk's spelling can differ from the namespace's there; on a disk that folds case it looks every segment up in its parent's listing, once a directory a hop through the cache (spec 4's decisions 9 and 10). Without the ASCII rule, each of 10,000 creates in one directory would list the directory, 10,000 listings of a directory that grows to 10,000 names. A `DiskNameError` it raises is mapped, never caught as a failure of the disk: `forbidden` is refused before the commit as decision 22's `name_forbidden`, and `spelling_taken` as decision 35's `name_taken`; in settle, for a path below a directory the call moved or copied, they are decision 27's `name_refused` and `name_taken`.

    **The walk.** At the start of a hop, `disk.py` makes one `FolderOpener(folder)` (spec 4's decision 12) and takes its `root`; the folder itself was resolved by `realpath` in the constructor (spec 4's decision 4). Each directory below it is opened one segment at a time from the folder down with `FolderOpener.directory(parent, segment, listed)`, where `listed` is `os.stat(segment, dir_fd=parent.descriptor, follow_symlinks=False)`, which opens with `O_DIRECTORY | O_NOFOLLOW` relative to the parent and checks the kind on the open descriptor. `.vfs/tmp` is opened the same way. Before `FolderOpener.directory`, a segment whose `listed` status is a symbolic link (`stat.S_ISLNK`), or on Windows a junction, by spec 4's `is_junction(listed)` in `opening.py` (its decision 12), which reads the reparse tag under its platform guard and answers false elsewhere, is refused `symlink` by the walk itself, as spec 4's walk skips a listed link before it opens one; an `ENOTDIR` or `ELOOP` from the open, a link swapped in after that `stat`, is spec 4's `changing` and is refused as changed. The check reads the `listed` status the walk already takes, so it adds no system call. On Linux an `O_DIRECTORY | O_NOFOLLOW` open of a link fails with `ENOTDIR`, which spec 4's mapping answers `changing` (its decision 12), so without the check a link standing on the way would be answered as a changed file on every try. So no link on the way is ever followed. In the look a refusal is judged as decision 22 says; in settle the path is kept by decision 26. Run, `amend/h4_link_on_the_way.out`: a write below a link standing on the way, to a directory outside, to one inside or dangling, was answered `unavailable` after two looks on each of three tries when every segment was opened, and `wrong_kind` after one look with the check; a real directory swapped for a link after its `stat` was answered `wrong_kind` after the bring-in's second look; nothing outside the folder changed in any case. Every call of the routine and of the move and delete tables names a single name relative to a descriptor: `os.lstat(name, dir_fd=parent)`, `os.open(name, ..., dir_fd=staging)`, `os.replace(temporary, name, src_dir_fd=staging, dst_dir_fd=parent)`, `os.rename(name, other, src_dir_fd=parent, dst_dir_fd=other_parent)`, `os.unlink(name, dir_fd=parent)`, `os.mkdir(name, dir_fd=parent)`, `os.rmdir(name, dir_fd=parent)`. A file is opened to be hashed, or to have its mode changed with `os.fchmod`, by spec 4's safe open relative to its parent's descriptor, and the `fstat` of the open descriptor must show a regular file with the record's inode. A descriptor holds the directory it opened, so a parent renamed away and replaced by a link after the open still receives the call, inside the folder. Run, `amend/m2_parent_swap.out`: by path, after a check made once, a replace, an unlink, a mkdir, an rmdir and a chmod each landed outside the folder when the parent was swapped for a link; relative to descriptors, all five landed inside it, and a link standing at the walk refused the walk.

    The descriptors held at once are the stack from the folder to the current parent. Settle takes a chunk's paths in path order, so the stack is closed back to the shared ancestor and opened down again as the paths move: at most one descriptor a segment of the deepest path in the hop, plus the folder's and the staging directory's two. The reference deployment's depth has a mean of 6 and a tail of 12 to 15; the namespace's 1,024-byte path bounds it at 512. Every descriptor is closed when the hop ends, in a `finally`.

    A parent directory that is not on the disk is made with `os.mkdir` relative to the descriptor above it, shallowest first, opened as the next segment, and recorded as a directory in the same commit. A `write` with `parents=True` answers no row for the directories it makes (today 5), so they are found here and not from the answer. The same holds when a person removed the directory on the disk and the pass has not yet seen it: the directory is made again.

    The look, before the commit, reaches each distinct parent by the same walk through `FolderOpener`, which refuses a link present at the look (decision 22); the walk of the hop after the commit is what holds after it. What remains: a parent directory that a person moves out of the folder while a hop holds its descriptor receives the hop's call where the person moved it. No link is followed, and the next pass finds the path gone. On Windows, `os.supports_dir_fd` is empty; decision 19 says what runs there.

### The routine that replaces a file

12. **Decided 2026-12-08: a file is created or replaced by these steps, in this order, on a worker thread.** `parent` and `staging` are the descriptors of decision 11, and `name` and `temporary` are single names. Run, `e_syscalls.out`: the trace of one replace in the draft's order was twelve system calls; the amended order below drops the chunk's clock reading after the renames and the directory's open and close, and adds a clock reading and a time stamp a file. Run, `b_routine_ext4.out`, `b_routine_tmpfs.out`, `b_routine_ramfs.out`: 2,000 replaces on each file system left no temporary file, and the stat of the open temporary file equalled the target's stat after the rename in 2,000 of 2,000.

    | Step | Call | What it is for | Skipped where, and what that risks |
    |---|---|---|---|
    | 1 | `os.lstat(name, dir_fd=parent)` | The first look of the routine: decision 10's judgement is made on this result | Never |
    | 2 | `file_system_now(lock_path)`, spec 4's reading of the file system's clock: `os.utime` on `.vfs/lock`, then its `st_mtime_ns` | The reading `now` that step 3 is guarded by and step 6 stamps from (decisions 10 and 18) | A target on another file system (decision 14): its clock is not the lock's |
    | 3 | For a replace or a removal under a record that is not settled: the guard of decision 10, then spec 4's safe open of `name` relative to `parent`, the hash in pieces of `HASH_PIECE_BYTES`, and the close | "As recorded" by the hash (decision 10) | A settled record, and a path with no record |
    | 4 | `os.open(temporary, O_WRONLY \| O_CREAT \| O_EXCL \| O_NOFOLLOW \| O_CLOEXEC, 0o666, dir_fd=staging)`, or `0o777` for a new file whose row is executable | The temporary file, in the staging directory (decision 13). `O_EXCL` refuses a name already taken; `O_NOFOLLOW` refuses a link planted at the name | `O_NOFOLLOW` and `O_CLOEXEC` are absent on Windows; the staging directory is the owner's alone, so the risk is a link planted by the owner |
    | 5 | `os.write`, repeated until every byte is written | The body | Never |
    | 6 | `os.utime(descriptor, ns=(now - 1, now - 1))` | The file's time is set below the reading of step 2, so the record is settled at once and any later save gets a later time (decision 18) | A target on another file system: the file keeps the time its writes gave it, and its record is never settled |
    | 7 | `os.fchmod(descriptor, mode)`, for a replace only | The target's mode, with the row's bit applied (decision 16) | A new file: the kernel has applied the process's umask. Windows: decision 19 |
    | 8 | `os.fsync(descriptor)` | The bytes and the time are on the device before the rename can be (decision 17) | Never on a file. Skipping it risks a file of no bytes after a power loss, under a record that says it is whole |
    | 9 | `os.fstat(descriptor)` | The stat that is recorded (decision 18) | Never |
    | 10 | `os.close(descriptor)` | | Never |
    | 11 | `os.lstat(name, dir_fd=parent)` | The second look: the result must equal step 1's in type, size, modification time and inode, or both must find nothing. Otherwise the temporary file is removed and the path is kept (decision 25) | Never |
    | 12 | `os.replace(temporary, name, src_dir_fd=staging, dst_dir_fd=parent)` | The atomic replace, inside the directory the walk opened | Never |
    | 13 | `os.unlink(temporary, dir_fd=staging)`, ignoring a missing file | After any failure of steps 4 to 12 | Never |
    | 14 | `os.fsync(parent)` on the descriptor the walk holds | Once a chunk for each directory the chunk changed: the rename is on the device (decision 17) | Windows, where a directory cannot be flushed this way. The risk is a rename lost in a power loss, which decision 8's last row repairs |

    The temporary file's name is `TEMPORARY_PREFIX + f"{os.getpid()}-{n}"`, where `n` counts up in the process. The routine does not use `tempfile.mkstemp`: it makes mode `0600` (today 16) and a random name, and the mode here must come from the umask.

    Two things study 10's recommendation 3 named are not taken. An exchange of the two names, `renameat2` with `RENAME_EXCHANGE`, would close the window of decision 25, and Python has no call for it and only Linux has the system call (`10/i_window.out`). A create that cannot replace, by `os.link`, needs hard links, which not every file system has, and closes the window for a create alone. Both are named as the direction for a kernel in the Rust crate. The window is stated with its size in decision 25.

13. **Decided 2026-12-08: a file is staged in `.vfs/tmp`, and the state directory's layout gains that one name.** `STAGING_DIRECTORY = "tmp"` joins the constants of `layout.py`. The constructor makes `.vfs/tmp` with mode `0o700`. The ignore file `.vfs/.gitignore` is written with a third line, `/tmp/`. All three are landed by spec 4 (its decisions 4 and 6), so that this spec's build does not rewrite the constructor or the layout. A `.vfs/.gitignore` written by an earlier build is not rewritten, as spec 4 decides; no such build has shipped.

    The staging directory is used and not the target's own directory for three reasons. A watcher sees one event at the target for a staged write, and five when the temporary file is beside the target (today 18); study 09's recommendation 8 allows the staging directory for this reason. A person's tools never see a half-written file among their own. And a stop leaves the leftover in one place, where the constructor can remove it without walking the folder. The rename is atomic because `.vfs` is inside the folder and so, in the common case, on the folder's file system.

14. **Decided 2026-12-08: the constructor empties the staging directory, and a target on another file system is staged beside itself.** After the lock is taken, the constructor removes every file in `.vfs/tmp`. The lock says no other process is writing there (spec 4's decision 8). Spec 4 lands the sweep in its constructor (its decision 4). It is study 10's sweep of leftovers, taken.

    A directory inside the folder can be a mount point. `disk.apply` compares `st_dev` of each distinct parent with `st_dev` of `.vfs/tmp`, once a hop. Where they differ, the temporary file is made in the target's own directory under the same name. Spec 4's decision 13 already leaves that prefix out of every read. A leftover there is removed when settle next writes a file in that directory: a name with the prefix whose process number is not this process's is unlinked. A record of a file on another file system is never written as settled, because the lock's clock is another file system's: steps 2 and 6 are skipped there. A rename between two file systems inside the folder fails with `EXDEV`; for a move, that is settled by the third row of decision 21's move table, the source as a path with no live row and the destination as a path with a row, each by decision 10, and never retried as a rename.

15. **Decided 2026-12-08: the watcher and the pass leave out the staging directory and every name with the temporary prefix, and vfs's own write is told from a person's by the record alone.** This is the seam the plan fixes with spec 5, and this decision is the one statement of the rule. It is met by spec 4's two names and adds none: `.vfs/tmp` is below `.vfs`, which is in `LEFT_OUT_NAMES`, and a file staged beside its target (decision 14) begins with `TEMPORARY_PREFIX` (spec 4, decision 13). The pass leaves both out by spec 4's decision 13. Spec 5 puts no watch on `.vfs/tmp` and drops an event on either, by passing those two names to its crate (spec 5, decision 23). No list of paths vfs is writing is kept or shared. vfs's own write reaches a watcher as one event at the target. The pass that follows finds the file as recorded, because the record was set to the stat of the file that was renamed there, and does nothing. Run, `b_routine_ext4.out`: the stat of the open temporary file, step 9, was the target's stat after the rename, step 12, in 2,000 of 2,000.

    One benign race remains. A pass that examines a path between the rename and the record's commit sees a stat that differs from the old record. It reads the file, the storage answers `unchanged` because the row already holds those bytes, and the pass writes the same record settle is about to write. The cost is one read and no write.

16. **Decided 2026-12-08: vfs carries one bit, the disk nine, and the rule between them widens and narrows the execute bits to where the read bits are.**

    | Case | Mode of the file after the write |
    |---|---|
    | A new file, row not executable | `0o666` less the umask: `-rw-r--r--` under a umask of 022 |
    | A new file, row executable | `0o777` less the umask: `-rwxr-xr-x` |
    | A replace, and the row's bit equals the file's owner execute bit | The target's `st_mode & 0o777`, unchanged |
    | A replace or a `chmod`, row executable, file not | `mode \| ((mode & 0o444) >> 2)`: execute is granted to whoever can read |
    | A replace or a `chmod`, row not executable, file is | `mode & ~0o111`: every execute bit is cleared |

    Run, `b_routine_ext4.out`: a `0640` file replaced with the bit unstated stays `-rw-r-----`, made executable is `-rwxr-x---`, cleared is `-rw-r-----`, and a `0700` file stays `0700`. The rule is `chmod +x` and `chmod -x` as a shell applies them to the classes that can read. The set-user, set-group and sticky bits are not copied to the new file. Mode bits themselves stay out of what vfs models, as the constitution rules (`constitution.md:101`): the row carries one bit, and the disk's other bits are kept where they stand and never read into a row.

17. **Decided 2026-12-08: every file is flushed before its rename, and every changed directory once a chunk before the record's commit.** The record's commit is durable: SQLite here runs with `synchronous = FULL` (`src/vfs/storage/backends/database/dialects.py:476`). A record that outlives its file's bytes is the one state in decision 8 that brings old bytes back as if a person had written them. The flushes keep the file ahead of the record. Run, `c_flush.out`, on ext4 mounted without barriers, 10,000 files of 4,096 bytes in 100 directories, one thread: with no flush 0.43 s; with each file flushed 4.38 s; with the changed directories also flushed once a chunk 4.66 s, 2,147 files a second. The flush of a file took 151 µs at the median and 8.3 ms at the worst. On macOS `os.fsync` does not force the drive's own cache; `F_FULLFSYNC` is not used, as SQLite does not use it by default, and the risk is the last row of decision 8 after a power loss. These figures are from a disk that ignores a flush, and every figure built on them in decision 9, decision 31 and Cost says so. What a flush costs where the device honours it is not measured; Not checked names the run that must be made before this decision is final. Flushing stays the decision until then, because it is the side that can be dropped later without a repair: a file flushed that need not have been costs time, and a file not flushed that should have been costs a person's bytes after a power loss. Skipping the flushes is the other side of this decision and is under Choices to confirm.

18. **Decided 2026-12-08: the record of a file vfs wrote is the stat of the open temporary file, the row's hash, and `settled`; the file's time is set below a reading of the file system's clock taken before the file was staged, so that no change made after vfs's own write can be recorded as vfs's own.** `size`, `mtime_ns` and `inode` come from step 9's `fstat`. A rename changes none of the three. `executable` is the owner execute bit of the mode the routine set. `content_hash` is the row's `content_hash`, read with the body in the same read. Spec 4's record keeps no change time, and a rename moves the change time, so nothing more is needed (study 08, sections 2 and 3; study 10, section 5). The record table needs no new column.

    `settled` is true when `mtime_ns < now`, where `now` is step 2's reading of `file_system_now`, taken for each file before it is staged. Step 6 sets the staged file's time to `now - 1`, after its last write and before its flush, and the file system stores that time or, where its clock is coarser, a lower one. So the test holds for every file vfs writes on the folder's file system. The reasoning: any write to the target after the rename is made after `now` was read, and gets a time from the same clock at or after `now`, so it cannot carry the recorded time. A write to the target before the rename is a write to the file the rename replaces, which the second look of step 11 catches or decision 25 states. The draft read the clock once a chunk after the renames, and a same-size save in place between a rename and that reading could share the recorded time and be trusted for good.

    Run, `amend/h1_order.out`, 2,000 tries on each of ramfs, tmpfs and ext4, a same-size save in place made straight after each rename. The draft's order settled 2 records on ramfs over the save's bytes behind an equal stat, and 329 with one reading a chunk of 512. The clock read before the rename and the true time kept settled none wrongly, and settled 1 of 2,000 single files on ext4 and tmpfs, since the staged file's time and the reading fell in the same step of the clock. The stamped time settled 2,000 of 2,000 on all three, in single files and in chunks of 512, and none wrongly.

    The cost to a person's tools is that a file vfs wrote carries the time vfs began staging it, earlier than its last byte by the time the bytes took to write: microseconds for a file of the median 4 KB, tens of milliseconds for a body of 32 MiB. A build tool that compares times sees the file as written that much earlier. The other side, the true time with the reading before the rename, leaves almost every single-file write unsettled, so the next pass reads it again; it is under Choices to confirm.

    What remains: a save that carries the recorded time exactly, with the same size, in place. Two things can make one. The system clock set back past the reading between the rename and the save, by an administrator or a time daemon stepping it. Or a tool that sets a file's time by hand (`touch -d`, `rsync --times --inplace`) to that same value. Nothing short of reading the file at every pass closes it, which is the cost spec 4's settled record exists to avoid; git's index has the same limit (`git/Documentation/technical/racy-git.adoc`, as spec 4's decision 23 cites).

    A record that is not settled, which vfs now writes only for a file on another file system, costs one read of the file at the next pass, which hashes it, finds the record's hash, and settles it (spec 4's decision 23). Spec 4's own test for a pass is a two-second margin. That margin applied here would leave every file vfs writes unsettled, since each is written within two seconds of the reading, and the next pass would read all of them: 1,050,000 file reads a day. The strict test is taken for vfs's own writes, and spec 4's rule for the pass stands. It is under Choices to confirm.

19. **Decided 2026-12-08: on Windows the same routine runs with four steps changed, and a target held open is a failed write that is retried, never a loop.** `O_NOFOLLOW` and `O_CLOEXEC` are taken with `getattr(os, name, 0)`, and `os.O_BINARY` is added. Steps 7 and 14 are skipped. `os.supports_dir_fd` and `os.supports_fd` are empty there, so the walk of decision 11 runs through `FolderOpener`'s Windows column (spec 4, decision 12), by full paths: each parent is reached once a hop by its path and refused as `symlink` when it is a link or a junction, and as `changing` when its identity is not the one its `lstat` gave, and a file is opened through `FolderOpener.file`, whose final path must lie inside the folder; a refused path keeps its mark; step 6 stamps the temporary file by its path in `.vfs/tmp` after step 10 closes it, and the stat recorded is an `os.stat` of that path taken after the stamp. On Windows a parent swapped for a junction after that check is followed, and the window is stated; closing it needs calls relative to an open directory handle, which Python does not offer there, and is named as the direction for the Rust crate. The execute bit is left out of every comparison of decision 10, because spec 4 reads it as false there: the bit lives in the row alone. `os.replace` raises `PermissionError` when another program holds the target open without sharing; that is decision 27's `in_use`, the mark stays, and the next settle writes the file. The routine holds no retry loop, because a loop on a worker thread holds the disk lock for as long as a person's editor is open. Nothing here was run on Windows.

### Each verb

20. **Decided 2026-12-08: a path that is left out takes no change through vfs, and the call is refused before the commit.** The paths judged are the changed paths of the call, a move's sources, and every live path below a directory the call restored, copied or moved, as the table below says, each by `left_out(folder, paths, exclude, directories=...)` in spec 4's `ignore.py` (spec 4, decision 30), with `directories` the judged paths whose row is a directory, so that a line ending in `/` leaves out a directory the call makes, which answers a rule name for each path that is left out: `name` for `.vfs` or `.git` at any depth, `temporary` for a name with the temporary prefix, `gitignore`, or `exclude`. It is the pass's own judgement, so a path the pass leaves out and a path this spec refuses are the same set. It runs on the worker thread with the look, because it reads `.gitignore` files. The refusal is `classified(ErrorKind.invalid, path, detail=..., data={"reason": "left_out", "rule": rule, FILE_ON_DISK_KEY: "refused"})` with the detail "this path is left out of the served folder, so it takes no change through VFS".

    **A name the disk cannot hold is refused at the same point and in the same way.** A path with a segment that spec 4's `forbidden_on_disk` refuses on this platform, such as `con.txt` or a name ending in a dot on Windows, is one the pass skips as `name_forbidden` and never reads (spec 4, decisions 10 and 11). `to_disk_path` raises `DiskNameError` with reason `forbidden` for it, and decision 22 refuses it `vfs.invalid` with `reason: name_forbidden` before the commit, as a left-out path is refused. So a row the pass could never map back to a file is never made through vfs.

    The reason is agreement. A file written to a left-out path would stand on the disk with a row the next pass removes (spec 4's decision 28), or a row would stand with no file. Neither store could then be said to agree with the other. `invalid` is the kind because the path is one this storage cannot hold; `unsupported` belongs to the capability check alone (today 12). The other side, a row in the database with no file, is under Choices to confirm.

    **Every path a call makes live is judged, so no verb leaves a live row at a left-out path.** The paths judged, by verb:

    | Verb | Paths judged |
    |---|---|
    | `write`, `edit`, `mkdir`, `chmod`, `delete` | Each path the call changed, from the answered rows (decision 2) |
    | `restore` of a file | The restored path |
    | `restore` of a directory | The directory, and every live path below it once the body has run |
    | `copy` | The destination; for a directory, every live path below the destination |
    | `move` | The source and the destination; for a directory, every live path below the destination |

    A parent that a `write` or `mkdir` with `parents=True` makes is not answered (today 5) and is not judged on its own: `left_out` judges every ancestor of a given path as a directory (spec 4's decision 30), so a file below a left-out directory is itself left out and refused. **The live paths below every directory the call restored, copied or moved are read together, never one directory at a time.** They are read on the verb's session after the body; every live row there was made live by the call, since a restore needs its site empty and a move or a copy its destination. Each directory is given the range `(directory + "/", directory + "0")`, and the ranges are merged by the tree's `normalise` (`src/vfs/storage/grants.py:255-264`), as `live_beneath` merges them (`src/vfs/storage/backends/database/authorized.py:370`), so no range lies inside another. `normalise` sorts the ranges by their lower bound and joins a range that starts inside the one before it; two directories' ranges are either one inside the other or apart, and never touch, since a lower bound ends in `/` and an upper bound in `0`. So a directory below another of the call's directories gives no arm of its own, whatever sorts between them. Decided 2026-12-08: the merge is `normalise` as it is, and not a drop that compares each directory with the last one kept, because `-` sorts below `/`: sorted, `/a`, `/a-b`, `/a/x` puts `/a-b` between the other two, that drop keeps `/a/x`, and the rows below `/a/x` are read and judged twice (run, `amend/h6_one_bound.out`, case (h): 7 rows with 2 twice by that drop, 5 rows each once by `normalise`). The merged ranges are cut into chunks of `arm_budget(profile, parameter_budget, 2)` ranges, 200 on SQLite (`src/vfs/storage/backends/database/dialects.py:697-714`). A chunk is read in pages. Each page is one statement, built afresh from `after`, the last path the chunk's previous page read, the empty string on its first page. **Each arm carries one lower bound and one upper bound on `path`, and no other term on it:** `SELECT path, kind FROM vfs_entries WHERE deleted_at IS NULL AND path > :lo_n AND path < :hi_n`, with `:hi_n` the directory followed by `0`, and `:lo_n` the greater of `after` and the directory followed by `/`, worked out in Python before the statement is built. An arm whose `:hi_n` is at or below `after` is left out of the statement: its directory was read to its end. The arms are joined by `UNION ALL` under one `ORDER BY path LIMIT :page`, with `:page` `TREE_PAGE_ROWS`. The chunk is done when a page answers fewer than `TREE_PAGE_ROWS` rows, or when no arm is left. Decided 2026-12-08: one lower bound an arm, because SQLite starts an arm's index seek at one of its lower bounds and filters by the other; with the page key written as a second bound it started at the key, the empty string on a first page, so every arm read the live-path index from its first entry, and a select's work grew with the rows that sort before its directories (run, `amend/h6_one_bound.out`, below). Python orders `str` by code point, which is the byte order of UTF-8 that SQLite's `BINARY` collation compares on `path` (`src/vfs/models/rows.py:175-183`), so the greater bound worked out in Python is the greater bound SQLite seeks from. This is the shape the tree already uses to seek below many directories in one call: `live_beneath` gives each directory the range `(path + "/", path + "0")`, and `_least_inside` gives each arm that one lower bound and one upper bound and joins the arms by `UNION ALL`, chunked by `arm_budget` (`src/vfs/storage/backends/database/authorized.py:350-371`, `:467-476`); `restore` calls it once for all its directories (`src/vfs/storage/backends/database/trash.py:409-412`). No `IN` list appears; the arm budget is itself bounded by `membership_budget` (`dialects.py:708`), and it also keeps a chunk under SQLite's expression depth of 1,000 and its 500 arms of a compound select. The paths read are gathered across directories and chunks into pages of `TREE_PAGE_ROWS`. Each full page, and the last, is judged by one `left_out` call in one hop, with `directories` the page's directory rows, and the first path left out refuses the whole call by the same refusal, naming that path. For D directories with N live paths below them that is at most ceil(D / 200) + ceil(N / 2,000) selects and ceil(N / 2,000) hops. The rows below are not marked one by one: the directory's mark covers them (decision 5).

    Run, `amend/h5_pages.py` and `.out`, on a `SQLiteStorage` of the live tree filled through its own `write`, with a sibling file beside each directory so that rows lie between the ranges: one directory of one file, 1 select and 1 page judged either way; 100 directories, 100 selects and 100 pages one at a time, 1 and 1 together; 10,000 directories, 10,000 and 10,000 one at a time, 50 selects and 5 pages together; a directory of 4,001 files, 3 and 3 either way. SQLite plans the joined arms as a merge of 200 index range seeks on `ix_vfs_entries_live_path`. That probe's arms carried the page key as a second lower bound, so its step counts are set by the rows before the key; `amend/h6_one_bound.out` counts the statement as now stated. The other form, the ranges joined by `OR` in one `WHERE`, was refused at 1,100 ranges ("Expression tree is too large (maximum depth 1000)"), and at 200 ranges SQLite planned it as one seek from `:after` to the end of the index, about six times the work of the merge in a table of 24,001 rows and growing with the table; so a chunk of `membership_budget // 2` ranges joined by `OR` is not taken.

    Run, `amend/h6_one_bound.py` and `.out`, SQLite 3.53.1, the statement above built by SQLAlchemy Core on a file whose tables are the tree's own, made by `build_vfs_tables()` and `create_all` (`src/vfs/models/rows.py:412-520`, the live-path index at `:501`). The file held 259,976 live rows under 12,127 directories: `/big` with 100,004 rows below it and 10,000 deleted rows among them, 100,000 live rows that sort before `/big`, and 12,000 directories of 1 to 8 rows each with a sibling file between each two. The work was counted exactly, in SQLite virtual-machine steps, by a progress handler called at every step on the engine's own warmed connection; no clock was read. In every case the rows answered were exactly the live paths below the directories, each once, in order, with and without `ANALYZE`, checked against a plain Python filter over every live row that keeps a path one of whose ancestors is a directory of the call, which shares no step with the merge it checks; a third, small file held `/a`, `/a-b`, `/a/x` and the rows below them for case (h), and every arm was planned as `SEARCH vfs_entries USING INDEX ix_vfs_entries_live_path (path>? AND path<?)` under a merge. After `ANALYZE`:

    | Case | Rows | Selects | Steps | Most in one select |
    |---|---|---|---|---|
    | (a) 1 directory | 5 | 1 | 94 | 94 |
    | (b) 200 directories, one chunk | 366 | 1 | 35,578 | 35,578 |
    | (c) 10,000 directories | 18,300 | 50 | 1,778,900 | 35,578 |
    | (d) `/big`, paged to its end | 100,004 | 51 | 802,686 | 16,052 |
    | (e) a directory of 4,001 rows, then 199 small directories in its chunk; the page boundaries fall inside the first | 4,365 | 3 | 157,512 | 138,486 |
    | (e2) `/big`, then 199 small directories in its chunk | 100,368 | 51 | 8,542,634 | 170,135 |
    | (f) `/a/sub` of 5 rows, before `/m` of 4,001; its arm left out once the key passed it | 4,006 | 3 | 44,264 | 28,110 |
    | (f) the same, its arm kept with `:lo_n` the key, an empty seek | 4,006 | 3 | 56,404 | 28,110 |
    | (g) a directory and one below it, one arm | 4 | 1 | 86 | 86 |
    | (h) `/a`, `/a-b`, `/a/x` in one call, merged by `normalise` into 2 arms, no planner statistics | 5 | 1 | 208 | 208 |
    | (h) the same, each directory compared with the last kept only: 3 arms, the 2 rows below `/a/x` twice | 7 | 1 | 350 | 350 |

    The same 18 runs on a second file with 300,000 more live rows and 100,000 more deleted rows, all outside the directories read, gave the same steps and the same selects in every run. The arm with the key as a second lower bound, on its first page: about 1,096,000 steps for (a), 200,439,000 for (b) and 518,000 for (d) on the first file, and 2,596,000, 500,440,000 and 1,518,000 on the second; its work grows with the table. A select's work is set by its rows and its arms: about 8 steps a row with one arm, and up to about 85 a row when 199 arms follow the one the rows come from, since each row passes the merge of every arm after it. So a select of 2,000 rows and 200 arms takes at most about 170,000 steps, whatever the size of the table. An arm the key has passed costs no row and one level of the merge for every row of the page, 12,140 steps over two pages in (f); it is left out. The read runs on SQLite alone: `LocalStorage` is a SQLite storage, and a folder on Postgres is outside this spec (Left as it is; spec 4's decision 1), so no Postgres plan was asked for.

    This closes the restore of a deleted row at a path a rule newly leaves out. The pass deletes such a path and keeps the deleted row in the trash (spec 4's decision 28). On a served folder, spec 7's purge, run with `live=True` after the pass that applies a change of the config file's exclude lines, removes every row at a left-out path, live or deleted, each page in its own transaction, and a widening of a posture purges the deleted rows a rule leaves out beneath it first (spec 7's decision 33). A `.gitignore` line changed on the disk, with no change of the config file, starts no purge of its own, and the deleted row stays in the trash for `trash_days`. A `restore` of that path while the rule stands, or of a directory deleted earlier whose set holds it, is refused `invalid` with `reason: left_out`, and the row stays deleted. Once the line that leaves the path out is gone, the same `restore` passes and writes the file. `destroy` removes the row at any time. This reverses one sentence of spec 4's decision 28, as Earlier decisions this reverses states.

    **A directory refused this way is refused whole, as the tree's `restore` refuses today.** `restore` answers every refusal of a call before it clears any tombstone (`trash.py:413-428`), a directory with one live row beneath its site is refused `exists` whole (`trash.py:409-412`), and a set is cleared whole by its root's id, never in part (`trash.py:702-716`); a row inside a deleted set is restored only through its root (`trash.py:31-34`). So a `restore /b` whose set holds `/b/x.secret`, left out, and `/b/y.md`, not left out, answers `vfs.invalid` with `data={"reason": "left_out", "rule": rule, FILE_ON_DISK_KEY: "refused"}` naming `/b/x.secret`, and every row of the set stays deleted, `/b/y.md` included. The detail of this refusal, for a path below the directory named in the call, adds: "the directory is restored whole or not at all; remove the line that leaves this path out, or read the other files from the trash and write them back". The ways out: each row of the set stays readable in `/.vfs/trash` and can be written back at its path; the set is restorable whole once the line is gone, or once spec 7's purge has removed the left-out rows from it. A restore that brings back part of a set would need a change to the trash verbs, and it is the other side of Choice 21. A `.gitignore` inside a restored, copied or moved directory is not where `left_out` reads it when the call is judged: a restore's was removed with the directory, and a copy's or a move's is not yet at the destination. Its rules leave out the same paths relative to it before the call and after, and the rows below were live under them, so they newly leave out nothing; only the rules of the destination's ancestors and `exclude` can, and those are read.

    A `delete` of a directory makes nothing live. It leaves the left-out files below it on the disk (decision 21). A `move` of a directory carries the left-out files below it on the disk, which have no row, and they stay left out at the destination unless an ancestor's rule there differs, in which case the next pass reads them in.

21. **Decided 2026-12-08: each verb's work on the disk is this table.** "The look" is decision 22. "Written" means by the routine of decision 12.

    | Call | The look passes when | The disk step | The record after |
    |---|---|---|---|
    | `write` of a new file | Nothing is at the path | Missing parents made; the file written | A file record; a directory record for each parent made |
    | `write` or `edit` of a file that exists | The file is as recorded and writable | The file replaced whole | The file record |
    | An entry answered `unchanged` | Not looked at | None, and no mark | Unchanged |
    | `delete` of a file | The file is as recorded and writable | `os.unlink` after a second `lstat` | Removed. The deleted row keeps the bytes |
    | `delete` of a directory | A directory is at the path | Two sweeps of the records below, in pages of `RECORD_PAGE`. First, ascending: each file that is as recorded is unlinked, and each that is not is kept. Second, descending, so that a directory comes after everything in it: `os.rmdir` on each directory. Never a recursive removal | Removed for each file unlinked and each directory removed |
    | `restore` of a file | Nothing is at the path | The file written from the row | A file record |
    | `restore` of a directory | Nothing is at the path, or a directory | The directory made; each file below, by `tree` pages, written from its row | A record for each |
    | `move` of a file | The source is as recorded and writable; nothing is at the destination | One `os.rename(source, destination)` after a second `lstat` of both; then decision 10 at the destination, in case the row changed since | The source's record moved to the destination: same size, time and inode |
    | `move` of a directory | The source is a directory; nothing is at the destination | One `os.rename` of the directory. Everything in it travels, including what is left out | One statement rewrites the path of every record in the source's range |
    | `copy` of a file | Nothing is at the destination | The file written from the new row, not copied from the source file | A file record |
    | `copy` of a directory | Nothing is at the destination | The directory made; each file below, by `tree` pages, written from its row | A record for each |
    | `mkdir` | Nothing is at the path, or a directory with no record, which is adopted | `os.mkdir`, with missing parents | A directory record |
    | `chmod` | The file is as recorded and writable | `os.chmod` in place by decision 16; no replace, so the inode and the time stay | The record's `executable` |
    | A `write` whose parent directory is missing on the disk | As for a new file | The parents are made with `os.mkdir`, shallowest first (decision 11) | A directory record for each |
    | A batch | Every changed path passes; one that does not refuses the whole call, as the unit is the call | In chunks of `DISK_CHUNK_FILES`; a path whose file work fails is its own warning and the others are written | For each path done |
    | A batch that mixes new files, replaced files and entries answered `unchanged` | Each changed path by its own row above | Each by its own row above; the `unchanged` entries owe nothing | Each by its own row above |

    A directory that `os.rmdir` finds not empty stays on the disk. It holds files vfs does not carry: left-out files, or files a person added. Its record is removed, the call carries one `vfs.not_empty` warning for it, with `data={"reason": "not_empty", FILE_ON_DISK_KEY: "left"}`, and the next pass finds a directory with no record and writes its row again. The alternative, refusing the delete before the commit, needs the whole subtree listed on the disk inside the transaction; it is under Choices to confirm.

    A move is one rename and not a write and a delete, for three reasons: it is one system call for a directory of any size; it keeps the inode, the owner, the mode and the extended attributes, which a replace drops; and it carries the files vfs does not hold. When the plain rename cannot be made, settle reads the state:

    | The source on the disk | The destination on the disk | What settle does |
    |---|---|---|
    | As recorded | Nothing | The rename |
    | Nothing | A file with the source record's size, time and inode, or a directory where the source was one | The rename is taken as done, as after a stop. The records are moved |
    | As recorded | The source itself, found under the destination's spelling: the disk resolves a name that differs from the source's only in case (decision 35) | The rename, which changes the spelling on the disk |
    | Anything else, or a rename that fails with `EXDEV` | Anything else | No rename. The source is settled as a path with no live row and the destination as a path with a row, each by decision 10, a directory by pages |

    The statement that moves a directory's records is `UPDATE vfs_local_files SET path = :destination || substr(path, length(:source) + 1) WHERE path = :source OR (path >= :source || '/' AND path < :source || '0')`. It is one statement with two values whatever the size of the directory. The character `0` is the one after `/`, so the range is exactly the paths below the source. It rewrites one record a file below, as the database's own move rewrites one row a file below in its transaction (today 9).

    A file below a moved directory that a person had changed travels with the directory. The next pass finds it at its new path with a stat that differs from its record and brings it in there.

### The race with a person

22. **Decided 2026-12-08: before the commit, the disk at each changed path is compared with the record, and a path that is not as recorded stops the call.** The look runs in the `_mutate` override after the verb's body, in `disk.look(folder, items) -> Looked`:

    1. Two selects on the verb's session for each chunk of `membership_budget` paths: the records at the changed paths, and the marks already standing at them. For the directories a `restore`, `copy` or `move` made live, all of them together, the pages of decision 20: one select of up to 200 directories' ranges, each arm with one lower bound, the greater of the page key and its directory's, joined by `UNION ALL` a page of `TREE_PAGE_ROWS` live paths, the paths gathered across directories into pages of `TREE_PAGE_ROWS`, each page judged by `left_out` in a hop of its own before step 2.
    2. One hop for each `LOOK_CHUNK_PATHS = 4_096` paths. For each path: the left-out judgement of decision 20, `to_disk_path` with `folds_case` (decision 11), and one `os.stat(name, dir_fd=parent.descriptor, follow_symlinks=False)`. For each distinct parent, or its nearest ancestor that exists: one `FolderOpener.directory` open from the folder down, the descriptors of ancestors shared by consecutive paths kept open, and `os.access(parent, os.W_OK | os.X_OK)`. On a disk that folds case, `to_disk_path` lists each parent once a hop through the `listings` cache, and its `spelling_taken` is decision 35's case.
    3. The judgement, in this order. A path for which `to_disk_path` raises `DiskNameError` with reason `forbidden` is refused `vfs.invalid` with `data={"reason": "name_forbidden", FILE_ON_DISK_KEY: "refused"}` and the detail "this name cannot be a file on this disk". A path that is left out is refused `vfs.invalid`. A path for which `to_disk_path` raises `DiskNameError` with reason `spelling_taken` is refused by decision 35. A path with a directory on its way that the walk refuses as `symlink`, a listed link (decision 11), or that `FolderOpener` refuses as `symlink` or `special_file`, is refused `vfs.wrong_kind`, with the detail of decision 23's second row, and nothing is brought in; one `FolderOpener` refuses as `changing` or `unreadable` is changed, as below. A path with a standing mark passes: vfs's own write is still owed there, and settle judges it. A path that is as recorded passes, and so does a directory on the disk where the call made a directory row. A path that passes and whose file has no owner write bit, or whose parent the server cannot write to, is refused `vfs.read_only`. Every other path is changed.

    The look compares the stat and never reads a file: it runs while the database's one writer is held. An unsettled record whose stat matches is hashed later, by settle, before the file is replaced (decision 10). The look catches every `OSError` of its own, because `_mutate` would classify one as a failure of the database (`backend.py:1685-1686`).

    What is looked at is each path the call changed and each source of a move. What is below a directory is not looked at on the disk before the commit: that would cost a stat a file under the writer. Below the directories the call restored, copied or moved, each live path is judged by `left_out` alone, by decision 20's pages read across all of them together: at most ceil(D / 200) + ceil(N / 2,000) selects and ceil(N / 2,000) hops for D directories and N paths below them, and no `stat`. It is judged file by file in settle, where a file that is not as recorded is kept.

23. **Decided 2026-12-08: a call that finds a changed path is refused once with `vfs.conflict`, the path is brought in, and the client's next call sees the person's bytes.** The refusal is one error a changed path: `classified(ErrorKind.conflict, path, detail=..., data={"reason": "disk_changed", FILE_ON_DISK_KEY: "changed"})`, the key of decision 34. `_mutate` rolls the call back. `_through_disk` then brings the changed paths in with `self.scan(paths=changed, index=False)` and looks at them once more, outside any transaction. The detail then says which case holds:

    | After the bring-in | Kind | Detail |
    |---|---|---|
    | The path is as recorded | `conflict` | "the file on the disk changed since VFS last read it; it has been read in, so read it and try again" |
    | A symbolic link or a special file is at the path, or a link is on the way to it, as when a directory was swapped for a link after the first look's `stat` | `wrong_kind` | "a symbolic link stands at this path on the disk, and VFS writes through no link", or "something that is neither a file nor a directory stands at this path on the disk" |
    | Anything else: the pass skipped the file | `unavailable` | "the file on the disk could not be read in", followed by the pass's own warning for the path |

    `_through_disk` reads `_pass_running()` and enters `scan` with no await between the two, so a pass that starts between them cannot make the verb wait; spec 4's `scan` takes its lock before its first await. When a pass is already running, spec 4's `_pass_running()` is true (its decision 29) and `_through_disk` does not wait for it: the refusal is answered at once with the detail "the file on the disk changed since VFS last read it; it is being read in, so try again". Spec 4's sentence "No verb waits on that lock" stays true. A pass holds its lock for as long as a walk of the folder takes, which is not a wait a verb may join.

    The person's bytes stay readable in two steps. After the bring-in they are the live row, which every read answers. After the client's second call replaces them they are a version row under the system actor (spec 4's decision 31). No verb reads a version row back today; the bytes are kept, and reading them is the work of a later spec.

    This is study 10's recommendation 4, taken: bring in first, refuse once, make no conflict copies. The refusal is made whether or not the call named a `vid`: a call with no precondition is refused too. Letting such a call replace the file would make the disk's last writer lose without notice, which the constitution forbids (`constitution.md:122`). It is under Choices to confirm.

24. **Decided 2026-12-08: three shapes of the disk are refused before the commit with a kind of their own.**

    | The disk | Kind | Why |
    |---|---|---|
    | A symbolic link at the path, or on the way to it | `wrong_kind` | A rename onto a link replaces the link, and a write through a linked directory lands outside the folder (today 16). vfs follows no link (spec 4's decision 12) |
    | A directory where the call writes a file, or a file where it makes a directory | `conflict` first, by decision 23; after the bring-in the row is a directory, and the client's next call is refused `wrong_kind` by the database itself | The database's own rule then holds, with no second rule here |
    | A file with no owner write bit, or a parent directory the server cannot write to | `read_only`, with the detail "the file on the disk is write-protected" or "the directory on the disk takes no change from this server" | A rename replaces a `0444` file without complaint (today 16). A person who protected a file meant it to stay. `read_only` says the target takes no change whoever asks (today 12) |

    There is no check of free space before the commit. A free-space reading is stale when the write happens, and decision 27 handles the full disk.

25. **Decided 2026-12-08: the routine looks a second time just before the rename, and what remains is a window of two system calls.** Step 11 of decision 12 repeats step 1's `lstat` after the temporary file is whole. A file that changed during the staging is kept. A change that lands after step 11 and before step 12 completes is replaced by the rename and is gone from the disk. Run, `b_routine_ext4.out`, 2,000 replaces: the time from the second look to the end of the rename was 8.6 µs at the least, 79 µs at the median, 406 µs at the 99th percentile and 4.1 ms at the worst; on tmpfs the median was 7.4 µs. The same window stands between the second `lstat` and an `os.unlink` or an `os.rename`. It is the one state in this spec where a person's bytes can be lost, and it is stated on the reference page (What the docs must say). Closing it needs the exchange of decision 12, which is named there as the direction.

    On a file system whose clock is coarse, a same-size save in place within one step of the clock keeps a file's time, so a stat alone would not see it. Two rules keep the window at two system calls there too. A settled record's time is below a reading already taken, so any save after that reading has a later time (decision 18). And a record that is not settled is hashed only when its time is below a reading taken just before the hash; otherwise the path is left owed (decision 10). Without the second rule, a same-size save between the hash and the second look was replaced unseen in 1,988 of 2,000 tries on ramfs (`amend/h1_order.out`, part 2); with it, in none.

26. **Decided 2026-12-08: when a row changed through vfs and the file changed on the disk are found after the commit, the disk is kept and the row follows it.** This replaces spec 4's rule for the same state, with the same winner and a stated path to it. It arises three ways: a change in the time between the look and settle, a stop after the commit followed by a person's save, and a hash that differs under an unsettled record. Settle does not write the file. It removes the mark and returns the path in `kept`. `_through_disk` brings the kept paths in when no pass is running; otherwise the running pass or the next one does. The pass writes the disk's bytes as the system actor, and the body vfs had committed becomes the version beneath (spec 4's decision 31). The call is answered success, since its change was committed, with one warning a path: `classified(ErrorKind.conflict, path, severity=Severity.warning, detail="the change is in the database as an earlier version; the file on the disk had changed and was kept", data={"reason": "disk_kept", FILE_ON_DISK_KEY: "kept"})`.

    The disk is kept because the file is the copy a person can see and is editing. Replacing it would lose bytes nobody was told about; keeping it loses nothing, since vfs's body is a version row. The other sides, the row wins or a conflict copy beside the file, are under Choices to confirm.

### A failed disk step

27. **Decided 2026-12-08: a disk step that fails after the commit leaves the call a success with a warning a path, leaves the mark, and never undoes the row.** The database has committed and may already have been read by another caller, so the row stands. The precedent is the kernel's record after a commit (today 14). Each warning is `classified(kind, path, severity=Severity.warning, retryable=..., detail="the change is in the database, and the file on the disk was not written: " + cause, data={"reason": reason, FILE_ON_DISK_KEY: "not_written"})`. For a delete the detail says "was not removed", and the key's value is `"not_removed"`. The key is decision 34's, by which a shell line prints the warning.

    | The cause | `errno` | Kind | `reason` | Retryable | How it is repaired |
    |---|---|---|---|---|---|
    | No space, or over quota | `ENOSPC`, `EDQUOT` | `unavailable` | `no_space` | yes | The next settle, once there is space |
    | Permission denied | `EACCES`, `EPERM` | `read_only` | `not_writable` | no | The next settle, once a person grants the permission |
    | A read-only file system | `EROFS` | `read_only` | `read_only_file_system` | no | The next settle, once it is writable |
    | A name too long for the file system | `ENAMETOOLONG` | `invalid` | `name_too_long` | no | Never by itself: the mark stands until the row is moved or deleted |
    | A name the file system refuses | `EINVAL`, `EILSEQ`; and spec 4's `DiskNameError` of reason `forbidden` for a path below a directory the call moved or copied | `invalid` | `name_refused` | no | The same |
    | The target is in use | `EBUSY`, `ETXTBSY`, and `PermissionError` from `os.replace` on Windows | `unavailable` | `in_use` | yes | The next settle |
    | The disk is not as it was believed, a link on the way included | `ENOENT`, `ENOTDIR`, `EISDIR`, `ENOTEMPTY`, `EEXIST`, `ELOOP` | `conflict` | `disk_kept` | no | Not a failure to retry: the path is kept and brought in, by decision 26 |
    | The file changed within the clock's last step (decision 10) | none: the guard of step 3 | `unavailable` | `just_changed` | yes | The next settle, once the clock has moved |
    | The disk holds the name under another spelling (decision 35) | none: spec 4's `DiskNameError` of reason `spelling_taken` | `exists` | `name_taken` | no | The next settle once the other file is gone, or when the row is moved or deleted |
    | Anything else | `EIO` and the rest | `unavailable` | `io` | yes | The next settle |

    A full disk is `unavailable` because the kind names it (today 12). A call carries at most `DISK_WARNINGS = 100` of these warnings; past that, one more warning with no path says how many more paths were not written. The rule is study 10's recommendation 7, taken. A path the file system will never take, a name too long or refused, keeps its mark and warns on every settle; that is the honest state of a row with no possible file, and the row stays readable through vfs.

28. **Decided 2026-12-08: three things bring the two stores back to agreement: the constructor, every pass, and the next change to the path.** The constructor empties the staging directory (decision 14). Every `scan` begins, once it holds its lock, by calling `_settle`: with `None` for a pass over the whole folder, and with the marks at or below its paths for a pass over given paths. The paths settle kept join the pass's own paths, and settle's warnings join `Scan.errors` within spec 4's cap. This spec adds the step to spec 4's `scan` in `scan.py` when it lands (Scope); spec 4's decision 20 names it as this decision's. Spec 8's start pass is therefore the repair after a crash. The retry after a failed write is the next pass over the path, or the next whole pass, spec 5's safety pass at the latest; spec 5 starts no pass for a mark. The third is a changing call that names a marked path: it passes the look, marks the path again, and settles it.

    None of the three writes a file on a storage built with `write_files=False` (decision 33): the constructor's sweep of `.vfs/tmp` still runs, since it is inside the state directory, and the settle that begins each pass returns at once with every mark standing.

    A replayed call, answered from its request key, changes nothing and settles nothing: its first run already left the mark, and the pass is its repair. A library caller with no watcher and no start pass repairs by calling `scan()`, which is the one public way and needs no new name.

### What has no form

29. **Decided 2026-12-08: six things vfs holds have no form on the disk, and none is written there.**

    | In vfs | On the disk |
    |---|---|
    | An edge | Nothing. `mkedge` and `rmedge` change the database alone |
    | A grant, a posture, a membership | Nothing. The disk's own permissions are not changed by a rights verb |
    | An earlier version of a file | Nothing. The file is the live version |
    | A deleted row | No file. `delete` removes the file, the deleted row keeps the bytes for `trash_days`, and `restore` writes the file back |
    | A row's owner, version number, `vid` and kept answers | Nothing |
    | The index: chunks, postings, embeddings | Nothing |

    No sidecar file is written beside a file to carry any of these. The database beside the folder is where they live, which is the explanation page's answer to why a served folder has a database at all.

30. **Decided 2026-12-08: eight things the disk has are not carried by vfs, and the rule for each is stated.**

    | On the disk | The rule |
    |---|---|
    | Mode bits beyond the owner's execute bit | Kept where they stand across a replace (decision 16); never read into a row |
    | The owner and the group of a file | A replaced file belongs to the server's user. A moved file keeps its owner |
    | Extended attributes and access-control lists | Dropped by a replace (today 16); kept by a move |
    | Hard links | A replace gives the path a new inode; the file's other names keep the old bytes |
    | A symbolic link | Never read, never written through (decision 24) |
    | A special file: a device, a socket, a pipe | Never read, never replaced |
    | A left-out file | Never written (decision 20). It travels with a directory that is moved and stays when its directory is deleted |
    | A name the namespace cannot hold | Never read (spec 4's decision 10), so never written |

    A file's change time and its inode number are not kept across a replace either; nothing in vfs reads them except the record, which is rewritten.

### Bounds and names

31. **Decided 2026-12-08: every budget this spec adds is a named constant.**

    | Constant | Value | Module | What it bounds |
    |---|---|---|---|
    | `STAGING_DIRECTORY` | `"tmp"` | `layout.py`, landed by spec 4 (its decision 6) | The staging directory's name |
    | `PENDING_TABLE` | `"vfs_local_pending"` | `pending.py`, landed by spec 4 (its decision 34) | The mark table's name |
    | `LOOK_CHUNK_PATHS` | `4_096` | `disk.py` | Paths looked at in one hop |
    | `DISK_CHUNK_FILES` | `64` | `settle.py` | Paths settled in one hop and one commit, and so the files flushed while `_disk_lock` is held |
    | `DISK_CHUNK_BYTES` | `CONTENT_BYTE_BUDGET` | `settle.py` | Bytes of bodies in memory for one hop |
    | `HASH_PIECE_BYTES` | `1_048_576` | `disk.py` | Bytes read at a time when a file on the disk is hashed |
    | `TREE_PAGE_ROWS` | `2_000` | `settle.py` | Rows read in one `tree` page below a marked directory, and live paths judged in one page below a directory a call restored, copied or moved (decision 20) |
    | `DISK_WARNINGS` | `100` | `settle.py` | Warnings a call carries, and kept paths below one directory |
    | `FILE_ON_DISK_KEY` | `"vfs.file_on_disk"` | `src/vfs/result_errors.py`, re-exported by `vfs.results.kinds` | The `data` key by which a shell line knows a fact names the file on the disk (decision 34) |

    Statements over many paths are cut by `membership_budget(profile, parameter_budget)` and the shared `chunked` helper (`dialects.py:685-692`, `:721`), and the mark's insert by `parameter_budget // 2`. A chunk of 64 files holds the disk lock for about 30 ms at the rate measured on a disk that ignores a flush, and for 0.13 to 0.64 s at an assumed 2 to 10 ms a flush, and makes 157 commits for a batch of 10,000. A larger chunk holds the lock longer; a smaller one makes more commits. The value is to be set again from the measurement Not checked names.

32. **Decided 2026-12-08: the code is two new modules and four changed ones of spec 4's package, and three named seams let a test stop a call.** `disk.py`, new, holds `look`, `apply`, the routine and the error mapping; it imports no SQLAlchemy and runs only on a worker thread. `settle.py`, new, holds `settle`, `Settled` and the chunking. `pending.py`, whose table spec 4 declares, gains the mark table's statements. `storage.py` gains the eight overrides, `_through_disk`, the `_mutate` override, `DiskCall`, `_DISK_CALL`, `_settle`, `_disk_lock`, and the constructor's keyword `write_files` with its property (decision 33); it calls spec 4's `_ensure_tables` and `_pass_running` (spec 4, decisions 29 and 34). `scan.py` gains the opening settle (decision 28), and `records.py` the statement that moves a range of records (decision 21). Outside the package, three modules change for decision 34: `src/vfs/result_errors.py` and `src/vfs/results/kinds.py` gain `FILE_ON_DISK_KEY`, and `src/vfs/shell/host.py` and `src/vfs/shell/invocation.py` print what carries it. No name is exported from `vfs`. The seams, in the form of `seams.py`: `local:after-commit`, awaited after `super()` answers and before settle; `local:after-files`, awaited after a chunk's hop and before its record commit; `local:before-bring-in`, awaited before a refused call's paths are brought in. A stop between the temporary file and the rename is inside a worker thread, where no seam can be awaited; a test places it by making `os.replace` raise through pytest's `monkeypatch`. In the same way a test places a parent swapped for a link, or a save in place, between two steps of the routine, by wrapping the call of the step that follows; and it replaces `file_system_now` and the parent's listing where a clock step or a disk that folds case is wanted. A docstring or a comment in these modules gives its reason in words and names no document.

### Answers to the review

33. **Decided 2026-12-08: `LocalStorage` takes `write_files: bool = True`, and a storage built with `False` writes, renames and removes nothing outside `.vfs`, and leaves every owed write owed.** The keyword joins the constructor's keyword-only arguments; it is stored as `self._write_files` and read by a property, `write_files`, that sets nothing. This spec adds it in `storage.py` when it lands; spec 4's decision 2 lists the constructor's arguments and names it as this spec's. Spec 8 builds the storage with `write_files=not read_only`, and spec 7, which owns the read-only setting, quotes this decision. The reference page's row for `--read-only`, "Serve the folder with no writing at all" (`mcp-server.md:52`), is read to cover the step that finishes writes left by an earlier run; docs item 11 names the sentence that says so.

    | On a storage with `write_files=False` | What runs |
    |---|---|
    | A changing verb that changed a path | Refused inside the transaction, after the verb's body, so after the rights gate, and before the look: `classified(ErrorKind.read_only, path, detail="this served folder writes no file, so it takes no change through VFS", data={"reason": "files_not_written", FILE_ON_DISK_KEY: "refused"})`. Nothing commits, no mark is made, the disk is not looked at |
    | A verb answered `unchanged`, refused by the database, or replayed | As on any storage: no look, no mark |
    | `_settle`, from a verb, a pass or a start | Returns `Settled([], [])` before any statement or file call (decision 9, step 0). Every mark stands |
    | A pass | Runs as spec 4 decides, as spec 7's decision 28 keeps it under read-only, and writes the database alone. A marked path whose file is as recorded is left: the row keeps vfs's body and the write stays owed. A marked path whose file changed on the disk is brought in: the row follows the disk and vfs's body is the version beneath, and the mark stays |
    | The constructor | Unchanged: it makes `.vfs/tmp` and empties it, inside the state directory, which holds the database the pass writes |
    | A later storage on the folder with `write_files=True` | Its first pass settles every mark. A path the read-only run brought in is found as recorded with the row's hash, and its mark is removed with no file written (decision 10, second row) |

    Under `--read-only` the mount refuses every changing verb before the storage is reached (spec 7's decision 26), so the refusal in the table is for a library caller that builds the storage itself. It is the stricter side: a change a storage cannot write to its file is refused, not committed as a row ahead of its file. The other side, committing the row with a mark that a later storage writes, is under Choices to confirm.

34. **Decided 2026-12-08: a shell line prints each warning and each refusal that names the file on the disk, as `bash: PATH: DETAIL` on standard error, and a success stays exit 0.** Run today, `amend/h3_shell_today.out` (today 19): a redirection whose write carries a warning prints nothing, and one refused `conflict` prints only "Invalid argument". The changes:

    - `src/vfs/result_errors.py` gains `FILE_ON_DISK_KEY: Final = "vfs.file_on_disk"`, beside `TRASHED_KEY`, and `vfs.results.kinds` re-exports it. Every refusal and every warning that `LocalStorage` makes about the disk carries it in `data`, with one of six values: `"refused"` (decisions 20, 22, 24 and 33, and decision 35's refusal), `"changed"` (decision 23's three rows), `"kept"` (decision 26), `"not_written"` and `"not_removed"` (decision 27), and `"left"` (decision 21's directory that is not empty). The rollup past `DISK_WARNINGS` carries `"not_written"`.
    - `src/vfs/shell/host.py`: `_Host` gains `notes: list[str]`. In `_mutate`, after the verb answers, each error of the answer, refusal or warning, whose `data` holds `FILE_ON_DISK_KEY` is kept as a fact of the line by `keep`, and its line `f"{SHELL_NAME}: {path}: {invocation.reason(fact)}\n"` is added to `notes` when `keep` keeps the fact; `keep` now answers `bool`, true when it kept a fact it had not kept before, so a line holds at most `LINE_FACTS` notes (`host.py:147`, `:440-447`). A refusal still answers its host error, so the machine prints its own line and the program exits as it does today; a success still answers `("done", None)`. `run_line` appends the notes to `stderr` after each round of answers and empties them, so a note stands just before what the machine prints next.
    - `src/vfs/shell/invocation.py`: `report` prints and keeps a warning whose `data` holds the key, as it prints a cut, and does not count it as trouble, so the `edit` builtin prints it and exits 0.
    - A warning without the key is not printed, as today: the planner and engine advisories a write can carry (`src/vfs/storage/backends/database/engine.py:372`) stay out of a line's output.

    For a redirection refused because the file changed on the disk the line then prints:

    ```text
    bash: /policies/mfa.md: the file on the disk changed since VFS last read it; it has been read in, so read it and try again
    bash: line 1: /policies/mfa.md: Invalid argument
    ```

    and exits 1. For a write the disk could not take it prints `bash: /policies/mfa.md: the change is in the database, and the file on the disk was not written: no space left on the device` and exits 0. A refusal by rights carries no key, since the look never runs for it (decision 2), so the tutorial's sample, `bash: line 1: /policies/passwords.md: Permission denied`, is unchanged (today 19). The machine's own words are not changed: a new host error such as "Stale file handle" needs a change to the shell's crates and their wire (`crates/vfs-shell/src/machine/mod.rs:251-276`, `crates/vfs-shell-wasm/src/wire.rs:158-169`), and is under Choices to confirm.

35. **Decided 2026-12-08: a write whose name the disk resolves to a file spelled otherwise is refused `vfs.exists`, and a move that only changes the spelling of its source is a rename.** vfs is case-sensitive (spec 4's decision 9, quoted under Builds on). The default file systems of macOS and Windows fold case. On such a disk `os.lstat` of `readme.md` finds `README.md`. Spec 4 owns the rule that tells it: the constructor learns once whether the folder folds case, and on such a disk `to_disk_path` looks each segment up in its parent's listing and raises `DiskNameError(reason="spelling_taken", on_disk=name)` where the disk holds the name only under another spelling (spec 4's decisions 4 and 10). This spec keeps no listing check of its own; it maps the error. Windows's habit of dropping a trailing dot or space is spec 4's `forbidden_on_disk`, refused by decision 20 here.

    | The call | What the look does |
    |---|---|
    | A `write`, `copy`, `restore` or `mkdir` at `/readme.md`, where the disk holds `README.md` | `spelling_taken` with `on_disk` `README.md`: refused `classified(ErrorKind.exists, path, detail="the disk already holds a file whose name differs from this one only in case, and it does not tell the two apart", data={"reason": "name_taken", "on_disk": "README.md", FILE_ON_DISK_KEY: "refused"})`. Nothing is brought in, and nothing commits |
    | A `move` of `/a.md` to `/A.md`, where `on_disk` is the source's own name and the file there is the source's own file, by its record's inode | Passes. Settle renames the file, which changes its spelling on the disk (decision 21's move table) |
    | A path that has a record | No error: the record's path is the disk's spelling, which the pass took from a listing (spec 4's decision 24), so `to_disk_path` finds it under its own spelling |

    Settle calls `to_disk_path` the same way at step 1 of decision 12, and a `spelling_taken` there is decision 27's `name_taken`: the mark stands and the row stays readable. On a disk that does not fold, `folds_case` is false and the error is never raised, so the rule refuses nothing and lists no directory for an ASCII name. A Linux directory that folds case on its own (`chattr +F`) is not seen by spec 4's test of the folder's root and is under spec 4's Left as it is; this spec adds no second test for it. No file system that folds case could be mounted here: the kernel lacks `CONFIG_UNICODE` (`amend/m3_no_casefold.out`), so the rule is pinned by tests that set `_folds_case` true through spec 4's seam and replace the listing.

## Cost

Each line names the multiplier of the reference deployment it rides on. The file-system figures were measured on one machine, on ext4 mounted without barriers, which ignores a flush, and are in `c_flush.out` and `b_routine_ext4.out`. Every time and every lock hold below that rests on a flush says which it is: measured there, or an assumption of 2 to 10 ms a flush for a device that honours one. The assumption stands until the run that Not checked names is made.

**Per file write, a single-file call: 50,000 a working day, 100,000 at the ceiling.**

| Added | Count | Bound |
|---|---|---|
| Statements inside the verb's transaction | 3: the records at the path, the marks at the path, the mark's insert | A `write` is 23 to 29 statements today (`10/a_commit_path.out`); the commit count stays 1 (`a_attach.out`) |
| Hops inside the transaction | 1, the look: one `stat` of the target relative to its parent, one `FolderOpener.directory` open, `fstat` and close for each segment of the parent's path, and an `access` of its parent, about 20 system calls at the mean depth of 6 | `LOOK_CHUNK_PATHS` |
| Statements after the commit | 8: marks 1, records 1, `stat` 2, `read` 2, the record's upsert 1, the mark's delete 1 | One chunk |
| Commits after the commit | 1, the record's | One a chunk |
| Hops after the commit | 1 | One a chunk |
| System calls for the file | 12: the routine of decision 12, two of them the clock's reading and one the stamp | Fixed |
| System calls for the hop | The walk: one open and one close for the folder, `.vfs`, `tmp` and each of the target's parents, 18 at the mean depth of 6; one flush of the parent | One a hop |

A day of single-file writes adds 50,000 × 11 = 550,000 statements, 50,000 commits, 100,000 hops and about 50,000 × 31 = 1,550,000 system calls. At the four-times peak that is about 7 writes a second, so 7 more commits a second, each a flush of the write-ahead log. The file's own flush is 151 µs at the median measured, 2 to 10 ms assumed.

**Per batch of 10,000 files: 100 a night.**

| Added | Count | Bound |
|---|---|---|
| Statements inside the transaction | 3, on the 58 a batch of 10,000 creates runs today (`10/a_commit_path.out`): 10,000 paths are under the membership budget, and 20,000 values are under the parameter budget | `membership_budget`; `parameter_budget // 2` for the insert |
| Look hops | 3, of 4,096 paths | `LOOK_CHUNK_PATHS` |
| Time the look holds the one writer | About 10,000 `lstat` calls: 39 to 55 ms at the rate study 09 measured, 393 to 545 ms for 100,000 (study 09, section 5), plus any wait for a thread of the shared pool | Another write waits that much longer; a read does not wait |
| Chunks after the commit | 157, of 64 files | `DISK_CHUNK_FILES`, `DISK_CHUNK_BYTES` |
| Statements after the commit | 157 × 8 = 1,256 | |
| Commits after the commit | 157, each a flush of the write-ahead log: 0.3 to 1.6 s a batch assumed | |
| Hops after the commit | 157 | |
| System calls | About 121,000: twelve a file, and for each chunk the walk's opens and closes where the paths change directory and one flush for each directory changed | |
| Time of the file work | 4.66 s measured, of which 4.2 s is the flushes; 0.43 s with no flush; 20 to 100 s assumed on a device that honours a flush | |
| Memory | The bodies of one piece: at most 32 MiB, or one file larger than that; the descriptors of one path from the folder down | `DISK_CHUNK_BYTES`; the path's depth |
| Rows of `vfs_local_pending` | 10,000 inserted and 10,000 removed; the table is empty between calls | |

A night of 100 batches is 466 s of file work measured, 2.2% of the six-hour window, and 7 minutes of that is flushing. At an assumed 2 to 10 ms a flush it is 2,000 to 10,000 s, 33 minutes to 2.8 hours, 9% to 46% of the window, on one thread. The answer to a batch of 10,000 comes about 4.7 s later than it does without the disk, measured, and 20 to 100 s later, assumed. Four threads, the direction named in decision 9, would divide the file work by about 2.2 (`10/g_batch.out`).

**Per verb call that reads: 150,000 a day.** Nothing is added. A read takes no lock of this spec, runs no statement of this spec, and touches no file.

**Per shell line that changes a file.** One look at each answered error's `data` for `FILE_ON_DISK_KEY`, in memory, and one appended line for each that holds it, bounded by the line's `LINE_FACTS`, 100 (`host.py:147`). No statement and no file call.

**Per index visit: 11,000,000 a day.** Nothing is added to an index pass.

**Per pass.** One select of the marks in the pass's range, which answers nothing when nothing is owed. What is saved is larger: the pass after vfs's own write finds each file as recorded and reads none. Without the record set to what was written, the pass would read every file vfs wrote, 1,050,000 files a day. Without the stamped time of decision 18, with the clock read before the rename, about 50,000 single-file writes a day would be read again, since 1 of 2,000 was settled at once on ext4 (`amend/h1_order.out`).

**Per pass on a storage that writes no file.** Nothing: settle returns before its first statement (decision 33).

**Per corpus, at a start.** One listing of `.vfs/tmp`, which is empty after a clean stop, and one select of marks. No statement over the whole record table.

**A name the disk resolves otherwise (decision 35).** On a disk that folds case, spec 4's `to_disk_path` lists each parent on the path once a hop through the `listings` cache, so a chunk of 10,000 creates in one directory lists it once. On a disk that does not fold, an ASCII name lists nothing. The largest directory of the reference shape holds thousands of names, listed once.

**Per lock.**

| Lock | Held for | Who waits behind it |
|---|---|---|
| SQLite's one writer | One look longer than today: one hop for a single file, 3 hops and 39 to 55 ms for 10,000. For the directories a call restored, copied or moved, one select of up to 200 directories' ranges and one hop a page of 2,000 paths below them, all the call's directories read together (decision 20): 5 hops for 10,000 directories of one file, 500 for a directory of 1,000,000 rows. Each select visits the rows it answers and none that sort before them, at most about 170,000 SQLite steps a select whatever the size of the table (`amend/h6_one_bound.out`). `_disk_lock` is not held while pages are judged, since it is taken after the commit. The hop runs on the shared pool of `OFFLOAD_WORKERS = os.cpu_count()` threads (`offload.py:95`), and when every thread is busy with a read's decode, a pass's stride or a settle hop, the look waits for one while the writer is held. A settle hop holds one thread for one chunk | Another write, and every settle commit. No read: the database runs under a write-ahead log (`dialects.py:486`) |
| `_disk_lock`, one a storage | One chunk: its statements, its hop and its commit. About 30 ms for 64 files at the 2,147 a second measured; 0.13 to 0.64 s at 2 to 10 ms a flush assumed | Another changing call's disk step, and a pass's opening settle. A single-file write behind a nightly batch waits for at most one chunk, since the lock is taken chunk by chunk. No read takes it |
| Spec 4's pass lock | Not taken by a verb | Nobody new: decision 23 answers at once when a pass runs |

No table lock is taken. No lock is held for a batch's body: the writer is released at the commit, before any file is written. `_disk_lock` is held for file work, which is more than a commit; it is held by one chunk at a time, and a chunk is sized to keep the hold under a second where a flush is honoured.

**A directory.** A move of a directory is one rename and one statement that rewrites one record a file below, beside the database's own rewrite of one row a file below. A delete, a restore or a copy of a directory of N files is N file operations in chunks of 64, read by pages of 2,000 rows or 10,000 records; no step holds more than a page in memory.

**The directories a call restores, copies or moves: the paths below are judged by `left_out` (decision 20).** The directories of one call are read together. For D directories with N live rows below them, at any depth: at most ceil(D / 200) + ceil(N / 2,000) selects and ceil(N / 2,000) hops inside the transaction, each select a merge of at most 200 index range seeks on the live-path index that stops at 2,000 rows, and at most one page of 2,000 paths in memory, plus the rows of one select. Each seek starts at its directory or at the page key, whichever is later (decision 20), so a select visits its own rows and none that sort before them: at most about 170,000 SQLite steps a select at 2,000 rows and 200 arms, about 8 a row with one arm, and the same count whatever the size of the table (run, `amend/h6_one_bound.out`: the same steps in 18 of 18 runs with 300,000 more live rows and 100,000 more deleted rows outside the directories read). With the key as a second lower bound, the first select of 200 directories took about 200,439,000 steps for 366 rows, and 500,440,000 on the larger file. Each hop matches 2,000 paths against the rules in memory and reads the `.gitignore` of each distinct ancestor directory, an open that finds nothing for a directory not yet on the disk: at the reference shape's 6 to 12 files a directory, about 170 to 330 opens a page. A batch of 10,000 directories of one file each: 50 + 5 = 55 selects at most and 5 hops, against 10,000 selects and 10,000 hops when each directory is read alone (run, `amend/h5_pages.out`: 50 selects and 5 pages; 10,000 and 10,000 alone). A directory of 1,000,000 live rows below it, the size a top-level directory of the reference deployment can reach: 1 + 500 = 501 selects at most and 500 hops, about 8,000,000 SQLite steps for the selects alone and at most about 85,000,000 when 199 other directories share its chunk (500 × 170,000), about 85,000 to 165,000 opens of `.gitignore` names, and 1,000,000 paths matched, all while SQLite's one writer is held. The database's own move, copy or restore of those rows holds the writer for the same N rows, and the judgement adds to that hold, unmeasured (Not checked). A `restore` is set-based today, a handful of statements for 10,000 targets (`trash.py:14-17`), and the judgement adds ceil(D / 200) + ceil(N / 2,000) to it; a `move` or a `copy` already runs several statements for each pair (`src/vfs/storage/backends/database/topology.py:199-211`), and the judgement adds none a pair. Another write waits that much longer; a read does not wait. The time of a page was not measured (Not checked). A call on a file adds nothing: its answered row is the one path judged, as before. It rides on directory restores, copies and moves, which the reference deployment does not count; a single-file write, a batch of files and every read add nothing.

**A conflict.** One pass over the changed paths, at spec 4's cost for a pass over given paths. It rides on a person's save meeting a client's write on the same file, not on any multiplier above.

## Left as it is

- The row's shape. No column is added to `vfs_entries`, and the record table keeps its eight columns.
- The verbs' signatures and answers, and the facade (`src/vfs/base.py:3181-3243`). A caller on another storage sees no change.
- The database's own refusals. A move still never replaces what is at its destination, and a write to a directory's path is still the database's `wrong_kind`.
- Postgres. `LocalStorage` is a SQLite storage; a folder on Postgres is out of spec 4's scope and of this one's.
- `DatabaseStorage._mutate` itself. The override wraps the closure and changes no line of the runner.
- The version rows. A replaced body is kept as it is today, and nothing here reads one back.

## Tests

Every test is written and seen failing before the code it pins. Each is under `tests/storage/local/`, on SQLite, with a folder under `tmp_path`. There is no Postgres leg: `LocalStorage` has none. A fixture `disk_calls`, in `tests/storage/local/conftest.py`, wraps `os.replace`, `os.rename`, `os.unlink`, `os.rmdir`, `os.mkdir`, `os.chmod`, `os.fchmod`, `os.utime`, `os.open` and `os.fsync` as `disk.py` sees them, counts each, records the path or the name and the descriptor each was called with, and by default replaces the flush with the count alone. Statements are counted with `recorded` (`tests/support/statements.py:55`). No test reads a clock.

`test_disk_routine.py`, the routine with no database:

- `test_the_routine_makes_its_system_calls_in_the_decided_order`: the clock's reading and the stamp come before the flush, and no reading follows the rename
- `test_every_call_that_changes_the_disk_names_one_name_relative_to_a_descriptor`: every recorded call of a replace, a move, a delete, a mkdir and a chmod carries `dir_fd`, `src_dir_fd` or `dst_dir_fd`, or is `os.fchmod` on a descriptor
- `test_a_parent_swapped_for_a_link_after_the_walk_receives_the_write_inside_the_folder`, one case each for a replace, an unlink, a mkdir, an rmdir and a chmod: the wrapped call before the step renames the parent away and puts a link to a directory outside `tmp_path`'s folder in its place; the outside directory is byte for byte as before, and the call landed in the renamed parent
- `test_a_link_on_the_way_at_the_walk_keeps_the_path_and_writes_nothing`
- `test_the_descriptors_held_are_one_path_deep_and_all_closed`: across a chunk of 64 paths in 8 directories of depth 3, the open descriptors never exceed the depth plus 3, and none is open after the hop
- `test_a_failure_at_each_step_leaves_no_temporary_file`, one case a step from 2 to 9
- `test_a_new_file_takes_its_mode_from_the_umask`
- `test_a_replace_keeps_the_mode_and_applies_the_bit`, one case a row of decision 16's table
- `test_the_recorded_stat_is_the_targets_stat_after_the_rename`
- `test_a_change_during_staging_is_caught_by_the_second_look`: the counted flush changes the target, and the target keeps the change
- `test_a_target_on_another_device_is_staged_beside_itself_and_is_never_settled`
- `test_a_stale_temporary_file_beside_a_target_is_removed`
- `test_each_error_number_maps_to_its_kind_and_reason`, one case a row of decision 27's table

`test_disk_attach.py`, where the change attaches:

- `test_a_write_adds_three_statements_and_no_commit_to_its_transaction`
- `test_an_unchanged_write_leaves_no_mark_and_touches_no_file`
- `test_a_refused_write_leaves_no_mark_and_touches_no_file`
- `test_a_replayed_call_runs_no_look_and_touches_no_file`
- `test_a_retried_attempt_marks_once`: and the `DiskCall` holds one set of marked paths after the retry
- `test_a_caller_without_rights_is_refused_before_the_disk_is_looked_at`: the leak test; `disk.look` is called 0 times and the refusal is the database's own
- `test_the_pass_writes_through_the_inherited_method_and_owes_no_disk_work`
- `test_destroy_an_edge_and_a_grant_touch_no_file`
- `test_the_tables_are_made_once_by_the_first_changing_call`

`test_disk_verbs.py`, one counted test a verb; each asserts the bytes or the absence on the disk, that the record equals `os.lstat`, that the mark table is empty, and the count of each file operation:

- `test_write_creates_the_file_with_one_replace`
- `test_write_replaces_the_file_whole`
- `test_edit_replaces_the_file_with_the_edited_body`
- `test_delete_unlinks_the_file_and_the_deleted_row_keeps_the_bytes`
- `test_restore_writes_the_file_back`
- `test_move_of_a_file_is_one_rename_and_keeps_the_inode`
- `test_move_of_a_directory_is_one_rename_and_one_record_statement`
- `test_a_left_out_file_travels_with_a_moved_directory`
- `test_copy_writes_the_new_file_from_the_row`
- `test_copy_of_a_directory_writes_each_file_below`
- `test_mkdir_makes_the_directory_and_adopts_one_already_there`
- `test_chmod_changes_the_mode_in_place_and_replaces_nothing`
- `test_a_write_whose_parent_is_missing_on_the_disk_makes_and_records_the_parents`
- `test_delete_of_a_directory_removes_files_then_directories_and_never_recurses`
- `test_a_directory_that_still_holds_left_out_files_stays_and_warns_not_empty`
- `test_restore_of_a_directory_writes_every_file_below`
- `test_a_mixed_batch_writes_only_what_changed`
- `test_text_is_written_as_its_bytes_with_carriage_returns_and_a_byte_order_mark`
- `test_a_bytes_row_is_written_as_its_bytes`

`test_disk_own_write.py`, vfs's own write told from a person's:

- `test_the_pass_after_each_verb_writes_nothing_and_opens_no_file`, one case a verb: zero statements that write, zero file opens
- `test_a_record_is_settled_when_the_clock_has_moved_past_the_file`: `file_system_now` replaced to answer a fixed reading; the recorded `mtime_ns` is the reading less one, and the record is settled
- `test_a_write_after_the_rename_and_before_any_later_reading_leaves_the_record_unequal_to_the_disk`: the wrapped `os.replace` writes the same number of bytes in place into the target after the rename, with its time set at the reading; the next pass, `file_system_now` replaced, reads the file and brings the save in
- `test_an_unsettled_record_changed_within_the_clock_step_is_left_owed_with_just_changed`: a record whose `mtime_ns` equals the replaced reading; no hash is made, no file is replaced, the mark stands, and the call carries the warning
- `test_a_target_on_another_device_is_neither_stamped_nor_settled`
- `test_an_unsettled_record_is_hashed_once_by_the_next_pass_and_then_settled`
- `test_a_staged_write_leaves_no_temporary_file_and_adds_one_name_to_the_folder`

The staging directory, its mode, its sweep and the ignore file's third line are pinned by spec 4's `test_a_folder_gets_a_state_directory_with_a_lock_and_an_ignore_file` and `test_the_staging_directory_is_emptied_at_construction` (spec 4, Tests), where they land.

`test_disk_ordering.py`, a failure injected at each point of decision 8:

- `test_a_stop_after_the_commit_is_repaired_by_the_next_pass`: the seam `local:after-commit` raises
- `test_a_stop_after_the_temporary_file_is_swept_at_the_next_start_and_repaired`: a leftover in `.vfs/tmp` and a standing mark, then a new storage
- `test_a_stop_after_the_files_writes_the_record_and_no_file_on_repair`: the seam `local:after-files` raises
- `test_a_stop_part_way_through_a_batch_leaves_marks_on_the_rest`
- `test_a_move_across_a_mount_point_is_settled_without_a_second_rename`: `os.rename` made to raise `EXDEV`; the source and the destination are settled by decision 10, and `os.rename` is called once
- `test_a_stop_after_a_delete_commits_removes_the_file_on_repair`
- `test_a_stop_part_way_through_a_directory_keeps_its_mark_and_the_repair_does_the_rest`
- `test_a_stop_after_a_rename_is_read_as_done_by_the_inode`
- `test_a_second_repair_writes_and_removes_nothing`, one case for each test above
- `test_a_person_saving_before_the_repair_keeps_the_file_and_the_row_follows`: the row holds the person's bytes and vfs's body is a version row
- `test_a_cancelled_call_finishes_its_disk_step`
- `test_a_start_with_no_marks_costs_one_statement`

`test_disk_race.py`, the race with a person:

- `test_a_file_changed_on_the_disk_refuses_the_call_once_and_is_brought_in`
- `test_the_second_call_succeeds_and_the_persons_bytes_are_a_version_row`
- `test_a_call_with_no_vid_is_refused_too`
- `test_a_refusal_while_a_pass_runs_does_not_wait_for_it`: the seam `local:before-bring-in` is never reached, and the call answers while the pass lock is held
- `test_a_pass_cannot_start_between_the_check_and_the_bring_in`: a task waiting to start a pass is scheduled before the refusal; the bring-in's `scan` holds the lock first, and the verb does not wait on the lock
- `test_a_change_between_the_look_and_settle_keeps_the_file`: a handler on `local:after-commit` saves the file
- `test_a_same_stat_change_under_an_unsettled_record_is_caught_by_the_hash`
- `test_a_path_with_a_standing_mark_passes_the_look`
- `test_two_calls_on_one_path_leave_the_later_body_in_the_file`
- `test_a_file_changed_below_a_deleted_directory_is_kept`
- `test_a_deleted_file_changed_on_the_disk_is_kept_and_its_row_returns`

`test_disk_refusals.py`, one a refusal; each asserts no commit, no mark, and a disk that did not change:

- `test_a_left_out_path_is_refused_invalid`, one case a rule: `.git`, the temporary prefix, a `.gitignore` line, an `exclude` line
- `test_a_move_to_a_left_out_destination_is_refused`
- `test_a_copy_to_a_left_out_destination_is_refused`
- `test_a_restore_of_a_file_a_rule_newly_leaves_out_is_refused_and_the_row_stays_deleted`: `/secrets/key.md` written and deleted through vfs, then a root `.gitignore` line `secrets/` put on the disk; `restore` answers `vfs.invalid` with `reason: left_out`, the row is still deleted, no file is at the path, and no mark stands
- `test_a_newly_left_out_file_is_restored_once_the_line_is_gone`: `/a.md` read in by a pass, then an `exclude` line `a.md` and a pass, which deletes the row (spec 4's decision 28); `restore` answers `vfs.invalid` with `reason: left_out`; the line removed, the same `restore` succeeds, the file holds the row's bytes, and the mark table is empty
- `test_a_restore_of_a_directory_whose_set_holds_a_path_a_rule_newly_leaves_out_is_refused`: `/b` deleted with `/b/x.secret` and `/b/y.md`, then an `exclude` line `*.secret`; `restore /b` answers `vfs.invalid` naming `/b/x.secret`, its detail names the way out, both rows stay deleted, `/b/y.md` is readable in `/.vfs/trash`, and once the line is removed the same `restore` brings back both
- `test_a_move_and_a_copy_of_a_directory_with_a_path_below_that_lands_left_out_are_refused`: an `exclude` line `/dst/private/`; a `move` and a `copy` of `/src`, which holds `private/a.md`, to `/dst` each answer `vfs.invalid` naming `/dst/private/a.md`; no commit, no mark, the disk unchanged
- `test_the_paths_below_a_directory_are_judged_in_pages`, marked `slow`: a `restore` of a directory of 4,001 files; 3 selects of `vfs_entries` below it and 3 `left_out` calls, none given more than 2,000 paths
- `test_a_restore_of_10000_directories_judges_the_paths_below_in_pages_across_directories`, marked `slow`: 10,000 directories of one file each deleted, then restored in one call; 5 `left_out` calls for the paths below, none given more than 2,000 paths, beside the 3 of the look's hops for the 10,000 restored directories themselves, at most ceil(10,000 / `arm_budget(profile, parameter_budget, 2)`) + 5 = 55 selects of `vfs_entries` below them, and no select with more than 200 arms
- `test_the_read_below_directories_does_not_visit_rows_before_them`, marked `slow`: two storages, one with 20,000 and one with 40,000 live files `/a/fNNNNN.md` written in batches of 10,000, which sort before `/r`; in each, 200 directories `/r/dNNN` of one file each deleted, then restored in one call. A `before_cursor_execute` listener records each select of decision 20's read with its parameters, and each is run again after the call on a plain `sqlite3` connection to the storage's file, its schema loaded first, with a progress handler called at every step, as `tests/storage/database/test_rights.py:1331-1352` counts a verb's selects. It asserts: one such select, of 200 arms; each arm with exactly one `path >` term and one `path <` term; its 200 rows; the same step count on the two storages; and at most 200 × (200 rows + 200 arms) = 80,000 steps, against about 35,600 measured for this shape (`amend/h6_one_bound.out`, case b) and about 20,000,000 the arm with the key as a second lower bound would take with 20,000 rows before it (about 5 steps a row that sorts before, an arm, in the same output: 200,439,000 steps for 200 arms with about 200,000 live rows before them)
- `test_a_directory_the_page_key_has_passed_is_left_out_of_the_next_select`, marked `slow`: `/a/sub` of 5 files and `/m` of 4,001 files deleted, then restored in one call; 3 selects of decision 20's read, the first with 2 arms and the next two with 1, the `/m` arm's lower bound on the second and third the last path the select before read
- `test_a_move_of_100_directories_judges_the_paths_below_together`: one `move` of 100 directories of one file each; 1 `left_out` call for the paths below, beside the look's own for the sources and destinations, and 1 select of `vfs_entries` below the destinations
- `test_a_directory_below_another_of_the_call_is_read_once_when_a_sibling_sorts_between`: `/a` with `/a/f.md` and `/a/x/y/z.md`, and `/a-b` with `/a-b/g.md`; `/a/x` deleted, then `/a` and `/a-b`, then all three restored in one call; 1 select of decision 20's read, with 2 arms; 1 `left_out` call for the paths below, whose paths are `/a-b/g.md`, `/a/f.md`, `/a/x`, `/a/x/y` and `/a/x/y/z.md`, each once
- `test_a_write_below_a_left_out_directory_with_parents_is_refused`: an `exclude` line `build/`; `write` of `/build/out/a.md` with `parents=True` answers `vfs.invalid`, and no directory is made on the disk
- `test_a_symbolic_link_at_the_target_is_refused_wrong_kind_and_is_not_replaced`
- `test_a_symbolic_link_on_the_way_is_refused_and_nothing_lands_outside_the_folder`: one case each for a link to a directory outside the folder, one inside it, and a dangling link; the answer is `vfs.wrong_kind`, no bring-in runs (`scan` called 0 times), `disk.look` is called once, and the directory outside is byte for byte as before
- `test_a_directory_swapped_for_a_link_after_the_looks_stat_is_refused_wrong_kind_after_the_bring_in`: the wrapped `FolderOpener.directory` swaps the directory for a link before its first open; the open's `ENOTDIR` is taken as changed, `scan` is called once, `disk.look` twice, and the answer is `vfs.wrong_kind`
- `test_a_special_file_at_the_target_is_refused_wrong_kind`
- `test_a_directory_where_a_file_is_wanted_is_brought_in_and_then_refused_by_the_database`
- `test_a_write_protected_file_is_refused_read_only`
- `test_a_directory_the_server_cannot_write_to_is_refused_read_only`
- `test_a_look_that_raises_is_a_refusal_and_not_a_database_failure`

`test_disk_failures.py`, the disk step failing after the commit:

- `test_a_failed_file_write_answers_success_with_a_warning_and_keeps_the_mark`, one case a cause of decision 27
- `test_a_failed_write_is_written_by_the_next_pass`
- `test_a_failed_write_is_written_by_the_next_change_to_the_path`
- `test_one_failed_path_in_a_batch_does_not_stop_the_others`
- `test_more_than_100_failures_are_rolled_into_one_warning`
- `test_a_target_in_use_keeps_its_mark_and_is_not_retried_in_a_loop`

`test_disk_read_only.py`, a storage that writes no file (decision 33):

- `test_a_storage_that_writes_no_file_leaves_the_owed_marks_and_touches_no_file`: marks left by a stopped call on a storage with `write_files=True`; a new storage with `write_files=False` and a `scan()`; zero calls of `os.replace`, `os.rename`, `os.unlink`, `os.mkdir`, `os.rmdir`, `os.chmod`, `os.fchmod` and `os.utime` on a path outside `.vfs`, every mark stands, and each file holds its old bytes
- `test_a_storage_that_writes_no_file_refuses_every_changing_verb`: each of the eight, `vfs.read_only` with the reason `files_not_written`, zero commits, no mark, and `disk.look` called 0 times
- `test_a_caller_without_rights_on_a_storage_that_writes_no_file_is_refused_by_the_database`: the refusal is the database's own
- `test_a_file_changed_on_the_disk_under_an_owed_mark_is_brought_in_and_the_mark_stays`
- `test_an_owed_write_is_finished_by_the_next_storage_that_writes_files`: the file then holds the row's bytes and the mark table is empty
- `test_a_mark_whose_file_was_brought_in_settles_with_no_write`: after the case before it, a storage with `write_files=True`; zero `os.replace`, an empty mark table

`test_disk_shell.py`, what a line through `fs.cli` prints (decision 34):

- `test_a_failed_file_write_is_printed_by_a_shell_line_and_exits_0`: `os.replace` made to raise `ENOSPC`; `echo x > /a.md` prints `bash: /a.md: the change is in the database, and the file on the disk was not written: ...` on standard error, exits 0, and the line keeps one fact
- `test_a_changed_file_refuses_a_shell_redirection_with_the_words_read_it_and_try_again`: standard error holds the refusal's words and then `Invalid argument`, and the line exits 1
- `test_the_edit_builtin_prints_a_failed_file_write_and_exits_0`
- `test_a_kept_file_is_printed_by_a_shell_line`: the `disk_kept` warning of decision 26
- `test_a_refusal_by_rights_prints_the_tutorials_line_alone`: a posture of `read` on `/policies`; `echo x >> /policies/passwords.md` prints exactly `bash: line 1: /policies/passwords.md: Permission denied` and exits 1

`tests/shell/test_host.py`, beside the host's own tests, on a stub storage whose `write` adds a warning:

- `test_a_warning_that_names_the_file_on_the_disk_is_printed_and_the_line_exits_0`
- `test_a_warning_without_the_file_key_is_not_printed`
- `test_notes_past_the_line_facts_are_not_printed`: 101 failed writes in one line print 100 notes

`test_disk_case.py`, a name the disk resolves otherwise (decision 35), with `_folds_case` set true through spec 4's seam and `os.lstat` and the listing replaced to answer as a disk that folds case does:

- `test_a_write_whose_name_differs_only_in_case_from_a_file_on_the_disk_is_refused_exists`: no commit, no mark, no bring-in, the disk unchanged
- `test_a_move_that_changes_only_the_case_of_its_source_renames_the_file`
- `test_a_name_found_taken_by_settle_keeps_its_mark_with_name_taken`
- `test_on_a_disk_that_does_not_fold_the_rule_lists_nothing_for_a_create`: zero listings for 1,000 creates in one directory
- `test_a_name_that_to_disk_path_refuses_is_refused_invalid_before_the_commit`: with `forbidden_on_disk` in `mapping.py` replaced by one that answers as with `windows=True`, a `write` of `/con.txt` and of `/a.` is refused `vfs.invalid` with `reason: name_forbidden` and `FILE_ON_DISK_KEY` `"refused"`; no commit, no mark, no file call. `IS_WINDOWS` is not the seam: `to_disk_path` passes `windows=flavour is ntpath` (spec 4's decision 10), so a replaced `IS_WINDOWS` does not reach it
- `test_a_directory_the_call_makes_is_judged_as_a_directory_by_left_out`: with an `exclude` line `build/`, `mkdir /build` is refused `left_out`

`test_disk_scale.py`:

- `test_a_batch_of_10000_files_is_bounded`, marked `slow`: 3 statements more in the transaction, 3 look hops, 157 file hops, 157 record commits, 10,000 files on the disk, 10,000 counted flushes, an empty mark table, and a next pass that writes nothing
- `test_10000_creates_in_one_directory_never_list_it`
- `test_a_directory_of_10000_files_is_deleted_in_pages`, marked `slow`: no statement names more than a page of paths

Spec 4's test `test_the_disk_wins_when_both_changed_and_the_replaced_body_is_a_version`, in `tests/storage/local/test_scan.py`, is removed and replaced by `test_a_person_saving_before_the_repair_keeps_the_file_and_the_row_follows`. Spec 4's `test_a_change_made_through_vfs_stands_while_the_disk_is_as_it_was`, in the same file, stays true and gains one assertion: the file holds the change. Spec 4's `test_a_newly_left_out_file_is_deleted_from_the_database_and_restorable` is renamed by spec 4 to `test_a_newly_left_out_file_is_deleted_from_the_database_and_kept_in_the_trash` and asserts only the delete and the trash; the refusal of the restore and the restore once the line is gone are this spec's two tests above, in `test_disk_refusals.py`.

## Scope

In:

- `src/vfs/storage/backends/local/disk.py`, `settle.py`: new.
- Files spec 4 makes, edited here (spec 4, decision 34, "The package"):
  - `storage.py`: the eight overrides, `_through_disk`, the `_mutate` override, `DiskCall`, `_DISK_CALL`, `_settle`, `_disk_lock`, and the constructor's keyword `write_files` with its property (decision 33).
  - `pending.py`: the mark table's statements, beside the declaration spec 4 lands.
  - `scan.py`: in `scan`, the opening settle of decision 28 after the pass lock is taken, its kept paths joined to the pass's paths and its warnings to `Scan.errors`.
  - `records.py`: the statement that moves a range of records (decision 21).
  - `tests/storage/local/test_scan.py`: spec 4's test of decision 31 removed, and one assertion added to another (Tests).
- Not edited here, because spec 4 lands them for this spec: `layout.py` (`STAGING_DIRECTORY`, the third line of the ignore file), the constructor's staging directory and sweep, `mapping.py` (`to_disk_path`'s cache of listings), `ignore.py` (`left_out`), the pass's calls of the inherited `write` and `delete`, `_ensure_tables`, `_pass_running`, and the mark table's declaration.
- Outside the package, for decision 34: `src/vfs/result_errors.py` and `src/vfs/results/kinds.py` (`FILE_ON_DISK_KEY`), `src/vfs/shell/host.py` (`notes`, `keep`'s answer, the print in `_mutate` and `run_line`), `src/vfs/shell/invocation.py` (`report`).
- The tests under Tests, `tests/storage/local/conftest.py`, and the three nodes added to `tests/shell/test_host.py`.

Out:

- Noticing a change on the disk while the server runs: [spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md).
- `--read-only` and the posture of a served folder: [spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md).
- The command and its start pass: [spec 8](spec-8-vfs-serve-is-one-command.md).
- Reading an earlier version back through a verb: a spec of its own.
- An exchange of names or a create that cannot replace, in the Rust crate: named in decision 12 as the direction, and not built.
- Keeping a replaced file's owner, extended attributes and hard links.
- More than one thread of file work for a storage.
- A new host error of the shell's machine, such as "Stale file handle" for a changed file: a change to `crates/vfs-shell` and `crates/vfs-shell-wasm`, named under Choices to confirm.
- Calls relative to an open directory handle on Windows, and the exchange of names: the Rust crate's.
- A folder on Postgres.
- The documentation pages: named under What the docs must say, and not edited here.

## What the docs must say

1. [The MCP Server](../../documentation/reference/mcp-server.md), line 90, the table row "A client writes, moves or deletes a file | The change is made in the database and on the disk." It cannot be built as written: three cases are exceptions. Buildable: "The change is made in the database and then in the file on the disk. If the file cannot be written, because the disk is full or the folder is write-protected, the call still succeeds, its answer carries a warning, and VFS writes the file at its next check. Through the `cli` tool the warning is printed on the line's standard error, and the line still exits 0."
2. The same page, line 83, "**The disk and the database are kept in step, in both directions.**" The heading stands. It needs four limits stated beneath the table, each one sentence:
   - "If a file changed on the disk after VFS last read it, a client's change to that file is refused once: VFS reads your version in, and the client reads it and tries again."
   - "A path that VFS does not read, such as one under `.git` or one a `.gitignore` leaves out, cannot be changed or restored through VFS while it is left out; once the line that leaves it out is gone, a file deleted that way can be restored."
   - "VFS keeps a file's content and whether it is executable. A file it replaces keeps its permission bits, and loses its extended attributes and its other hard-linked names."
   - "A save that lands in the instant VFS is moving its own copy into place, well under a millisecond in the runs measured, is replaced by VFS's copy."
3. The same page, line 81, on what `.vfs` holds. Add: "and a `tmp` folder, where VFS writes a file before moving it into place".
4. The same page, line 79, "A symbolic link that points out of the folder is not followed." Add: "Nothing is written through a symbolic link: a change to a path where a link stands is refused, and a folder replaced by a link while VFS writes into it is not followed. On Windows, a folder replaced by a link or a junction in the instant VFS writes into it can be followed."
5. The same page, line 121, "What Is Read". Add the second limit of item 2 there too, or a link to it.
6. The same page, near line 315, the list of verbs with `chmod`. Add: "On a served folder, `chmod` sets or clears the file's execute permission for everyone who can read the file."
7. The same page, under "Serving a Folder". Add: "A file deleted through VFS is removed from the disk and kept in the database, and `restore` writes it back. Links between files, permissions granted in VFS and earlier versions live in the database alone."
8. [The tutorial](../../documentation/tutorials/serve-a-folder-over-mcp.md), line 135, "**The agent's change is in your file.** VFS wrote it to the database and to the disk, so the two agree." Buildable as written for the run the tutorial shows. The limits are the reference page's.
9. [The explanation](../../documentation/explanation/how-vfs-is-served-over-mcp.md), line 21, "An edit an agent makes is written to the database and to the file". Buildable as written. Line 23, on the rest of the disk: add "and a write never follows a symbolic link out of the folder".
10. The docstring of `LocalStorage`: the order of the two stores in two sentences; that a failed file write is a warning on a successful call; that file work for one storage runs on one thread, in chunks, with each file flushed, and that more threads are the direction where a measured batch needs them; that a file vfs writes carries the time vfs began staging it; and that `write_files=False` writes nothing outside `.vfs`, refuses every changing verb, and leaves owed writes owed. The docstring of `scan`: that a pass begins by finishing the file writes that are owed, unless the storage writes no file.
11. The same page, line 52, the row "`--read-only` | off | Serve the folder with no writing at all, whatever its config file says." Buildable with one sentence added: "Changes a client made before the server was restarted with this option stay in the database, and reach their files at the next start without it." Line 150 is spec 7's to word (its What the docs must say, item 6). Spec 7 owns the option and these lines; the sentence is this spec's because the owed writes are.
12. The same page, under "Serving a Folder", beside the limits of item 2. Add: "On a disk that does not tell names apart by case, as macOS and Windows do not by default, a client cannot create a file whose name differs from an existing file's only in case; it can rename a file to change only its case."

## Earlier decisions this reverses

- Spec 4's decision 31, its last two sentences, and its choice to confirm 8: "the disk wins when both changed", stated there to hold only until this spec. Decisions 22 to 26 here replace it. The winner is the same, the disk. What changes is that the state is prevented where it can be, by the look, refused once to the client where it is found before the commit, and reported as a warning where it is found after.
- Spec 4's decision 28, its sentence that the deleted rows of a newly left-out path can be restored, as after any delete, and its test `test_a_newly_left_out_file_is_deleted_from_the_database_and_restorable`. Under this spec a `restore` there is refused while the path is left out (decision 20), is allowed once the line that leaves it out is gone, and `destroy` removes the row. Spec 4 now states it so, and its test is `test_a_newly_left_out_file_is_deleted_from_the_database_and_kept_in_the_trash`.
- Spec 4's sentence in decision 29, "No verb waits on that lock", is kept, and is no longer true by construction: decision 23 here keeps it true by answering at once.
- Study 10's recommendation 1, in the part that stages a `write` before the commit, and its recommendation 3, in the exchange and the create that cannot replace, are not taken; decisions 7 and 12 give the reasons. A study recommends and does not decide, so these are departures and not reversals.

## Not checked

- Nothing was run on macOS or on Windows. Decision 19 and the macOS sentence of decision 17 are from the platforms' documented behaviour.
- The flush was measured on ext4 mounted without barriers, which ignores a flush. Before decisions 9, 17 and 31 are final, `c_flush.py` is to be run where a flush is honoured: ext4 with barriers on a solid-state drive with a volatile write cache and on one with power-loss protection, APFS on macOS with `os.fsync`, and NTFS on Windows. Each run records the median, the 99th percentile and the worst of one file's flush, the time of 10,000 files in 100 directories, and the hold of `_disk_lock` for a chunk of 64. `DISK_CHUNK_FILES` is then set so the hold stays under one second, and the flush is kept or dropped on its measured cost. Until then the 2 to 10 ms a flush used in Cost is an assumption.
- A network file system and a FAT file system were not run. A file system that folds case could not be mounted: the kernel here lacks `CONFIG_UNICODE`, so ext4's and tmpfs's case folding refuse to mount, and no FAT driver is loaded (`amend/m3_no_casefold.out`). Decision 35's rule rests on a documented behaviour, an `lstat` that finds a file under another spelling, and is pinned by tests that replace the listing.
- The descriptor walk of decision 11 was run on Linux, ext4 and tmpfs (`amend/m2_parent_swap.out`). On macOS, `os.supports_dir_fd` and `O_NOFOLLOW` with `O_DIRECTORY` were not run.
- The shell's print of decision 34 is not built; `amend/h3_shell_today.out` shows today's output, which it changes.
- Spec 4 was being amended at the same time as this amendment; its decision 9 is quoted as it stood at 21:22 on 2026-12-08. Its decisions 4, 10, 12 and 30 were read after its amendment, and decisions 11, 19, 20, 22 and 35 here were brought to them: `folds_case`, `DiskNameError`, `forbidden_on_disk`, `FolderOpener` and `left_out`'s `directories` are used as spec 4 states them. None is built, and the walk through `FolderOpener` in a hop was not run.
- A mount point inside the folder was not run. Decision 14's staging beside the target is unmeasured.
- Spec 8 was read where it names this spec. Specs 5 and 7 were read only at the lines that name this spec, after the decisions here were written. Spec 5's decision 29 now states what decision 23 here decides: a verb never waits for a running pass.
- `destroy` was read (`backend.py:996-1033`) and not run: that it never removes a live row with a file is taken from the code.
- That a refusal answered from inside the wrapped closure leaves no kept answer under a request key was read from `_mutate` (`backend.py:1669-1680`) and not run.
- Whether a test or a contract closes the set of keys an error's `data` may carry for `conflict` and `invalid` was not read; decisions 20, 23, 26 and 27 add `reason` and `rule`.
- How an answer is rebuilt with more warnings was read at one precedent (`store.py:253-268`) and not at the answer type.
- The time of a `tree` page and a `read` for a restore or a copy of 10,000 files was counted in statements and not timed.
- The time a look of 10,000 paths holds the writer is study 09's rate applied, not a run of the look.
- The time of one `left_out` page of 2,000 paths below a restored, copied or moved directory (decision 20) was not measured; it is costed in opens and paths, not in time. The statements of decision 20's read were counted and planned on SQLite (`amend/h5_pages.out`), and the statement as now stated was run on a file of the tree's own tables with up to 559,977 live rows, its work counted in the engine's own steps (`amend/h6_one_bound.out`); it was run through SQLAlchemy Core on a plain engine, not inside a `restore`, a `copy` or a `move`, and on SQLite 3.53.1 alone, whose planner chose the live-path index for each arm with and without `ANALYZE`. Postgres was not run, since `LocalStorage` has no Postgres leg. The database's own hold of the writer for a restore, a move or a copy of a directory of 1,000,000 rows, to which the judgement adds, was not run.
- The walk's refusal of a listed link (decision 11) was run as a probe that maps errno as spec 4's `FolderOpener` states it (`amend/h4_link_on_the_way.out`), on ext4 alone; `FolderOpener` is not built, and the Windows junction check was not run.
- No test was run, and nothing is built. The sketches in `a_attach.py` and `d_orderings.py` are probes on `SQLiteStorage`, not the code this spec describes.

## Choices to confirm

1. **Every file and every changed directory is flushed** (decision 17). The other: no flush, 4.2 s less for each 10,000 files measured on a disk that ignores a flush, and 20 to 100 s less assumed where one is honoured, at the price of old bytes returning after a power loss. Flushing is the side that can be dropped later without a repair; the run Not checked names decides it.
2. **The body is read back from the database for the disk step** (decision 9). The other: carry the bodies from the call, one read less a chunk, with a rule for two calls on one path.
3. **A call that meets a changed file is refused even when it named no `vid`** (decision 23). The other: a call with no precondition replaces the file, and the person's bytes survive only as a version row.
4. **A refused call brings the changed path in before it answers, unless a pass is running** (decision 23). The other: answer at once always and leave the bring-in to the watcher.
5. **When both sides changed after the commit, the disk is kept** (decision 26). The others: the row is written over the file, or a conflict copy is made beside it.
6. **A left-out path is refused** (decision 20). The other: the change lands in the database alone, with a row that has no file.
7. **A write-protected file is refused `read_only`, for every verb including `chmod`** (decision 24). The other: replace it, as a rename can.
8. **A directory that still holds files vfs does not carry stays on the disk after a delete, with a warning** (decision 21). The other: refuse the delete before the commit, which needs the subtree listed inside the transaction.
9. **No exchange of names and no create that cannot replace; the window is stated** (decisions 12 and 25). The other: a kernel in the Rust crate that closes it on Linux.
10. **One thread of file work for a storage** (decision 9). The other: four, 2.32 s against 5.08 s for 10,000 files in study 10's run, taken from a pool every read shares.
11. **A chunk is 64 files** (decisions 9 and 31), so that `_disk_lock` is held under a second where a flush costs up to 10 ms. The others: 512, the draft's, 20 commits a batch and a hold of 1 to 5 s assumed; or 256, as study 10 measured.
12. **The mark is written by overriding `_mutate` under a context variable** (decision 2). The other: a commit of the marks before `super()`, one more commit a call and a mark for calls that are then refused.
13. **A file vfs writes is stamped with a reading of the file system's clock taken before it was staged, less one nanosecond, and its record is settled** (decision 18). The others: the true time, with the clock read after staging and before the rename, which is as safe and leaves about 1 single-file write in 2,000 settled on ext4, so the next pass reads about 50,000 files a day again; or spec 4's two-second margin, which makes the next pass read every file vfs wrote.
14. **A move is a rename on the disk** (decision 21). The other: a write at the destination and a removal at the source, which keeps nothing of the file but its bytes.
15. **A storage that writes no file refuses every changing verb `read_only`** (decision 33). The other: commit the row with a mark that a later storage writes, which keeps a library caller's change and leaves the row ahead of its file for as long as the storage runs. Refusing is the stricter side, and allowing later is additive.
16. **A shell line prints only the warnings and refusals that carry `FILE_ON_DISK_KEY`** (decision 34). The other: print every warning of a changing verb, which also prints the engine's advisories on writes. Widening later is additive.
17. **The shell's host prints the words of a disk refusal as a note beside the machine's own line, which still says "Invalid argument" for a changed file** (decision 34). The other: a new host error in the shell's crates, such as "Stale file handle", which changes `crates/vfs-shell` and its wire.
18. **An unsettled record changed within the clock's last step is left owed with `just_changed`** (decision 10). The other: replace it after the hash, which on a coarse clock lost 1,988 of 2,000 same-size saves made after the hash (`amend/h1_order.out`).
19. **A name the disk resolves to a file spelled otherwise is refused `exists` before the commit, and a case-only move is a rename** (decision 35). The other: let the look find the path changed and refuse `conflict`, which brings in nothing at the path's own spelling and refuses the client's retry the same way.
20. **Every call that changes the disk is relative to a descriptor of its parent, opened from the folder down with no link followed** (decision 11). The other: the draft's `realpath` check once a hop and calls by full path, which landed outside the folder in five of five operations when a parent was swapped after the check (`amend/m2_parent_swap.out`).
21. **A directory restored, copied or moved with a live path below it that a rule leaves out is refused whole** (decision 20). The tree's own `restore` refuses a set whole when one part of it is refused (`trash.py:409-419`), and this takes the same side; the caller is told the way out (decision 20). The others: judge the directory alone and let the next pass delete the rows below, which leaves a live row at a left-out path until that pass, or until spec 7's purge, run with `live=True` after a pass that applies a change of lines, removes it; or restore the set and leave the left-out rows deleted, which needs a restore that clears part of a set, a change to the trash verbs. Refusing is the stricter side, and allowing later is additive.

## One line

A changing verb on a served folder commits its rows with a mark, then replaces, renames or removes the files on a worker thread in chunks, then writes the record that makes the next pass find nothing to do; a file that changed on the disk is never written over but read in, and a file that could not be written is a warning on a successful call, printed by a shell line, and is written by the next pass; every call is made relative to a descriptor opened from the folder down, a file vfs writes is stamped below a clock reading taken before it was staged, and a storage built to write no file leaves owed writes owed.
