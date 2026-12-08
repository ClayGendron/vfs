# A config file sets the posture of a served folder, a change to it reaches the running server, and `--read-only` refuses every changing verb

A draft, written on 2026-12-08 and amended the same day to answer [its review](reviews/2026-12-08-spec-7-spec-review.md). Nothing is built. It was checked against `dev` at `c6a16bb4`. It is spec 7 of [the plan](plan.md), which gives it the format of `.vfs/config.toml`, its checking, how a posture table becomes stored postures, how a change is applied to a running server, what a file that does not parse does, and the mechanism behind `--read-only`. It rests on [spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md) for `LocalStorage`, on the watcher of [spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md), and on thirteen probes that were run, kept with their output under [experiment 13](research/studies/experiments/13-config-and-read-only/sources.md).

## The outcome wanted

- A person writes `.vfs/config.toml` in a served folder. Its `[posture]` table says what everyone holds at each path, and its `[files] exclude` list leaves more files out of the database. This is [the reference page](../../documentation/reference/mcp-server.md), "The Config File".
- The person saves a change while the server runs. Within moments the next call is judged by the new file, with no restart. Seen in [the tutorial](../../documentation/tutorials/serve-a-folder-over-mcp.md), step 6: after the file is saved, `echo 'Passphrases are allowed.' >> /policies/passwords.md` answers `bash: line 1: /policies/passwords.md: Permission denied` with exit code 1, and the same line under `/runbooks` succeeds.
- A file that is broken changes nothing. The server keeps the access and the exclude lines it had and writes one log record that names the defect and never the file's contents.
- An entry taken out of the file stops applying. The file is the whole posture: nothing a past version of the file gave is left in force.
- The file is a ceiling. The caller of a served folder never holds more at a path than the file gives there: not on a file the caller wrote itself, and not on a deleted row in the trash.
- `vfs serve --read-only` refuses every verb that changes something, through the `cli` tool and through every verb tool, whatever the file says. The server still brings changes on the disk into the database.
- A grant made to a named principal by a host is never touched by the file.

## Builds on

- **The posture and the relabel, built on `dev`.** `set_posture` writes the everyone row and rewrites the labels below it (`src/vfs/storage/backends/database/backend.py:1223-1249`, `rights.py:1113-1143`, `labels.py:259-303`, `:335-390`). This spec adds a form of it that writes many rows in one transaction, and changes nothing in the single verb.
- **The mount's permission map and mask, built on `dev`.** `AsyncVirtualFileSystem(permissions=..., deny_ops=...)` (`src/vfs/base.py:311-312`, `:342-343`), `check_writable` (`src/vfs/permissions.py:293-339`) and `validate_deny_ops` (`src/vfs/mounts.py:188-210`). `--read-only` is these, with no new code in the kernel.
- **[Spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md), specified in this folder and not built.** The shapes relied on, by its decision numbers:
  - Decisions 1 to 5: `LocalStorage` is a `SQLiteStorage` on `.vfs/storage.db`; its constructor takes `exclude` and `posture="read_write"`; `folder` and `exclude` are properties; `set_exclude(lines)` replaces the lines, raises `ValueError` for a line that does not compile and then changes nothing, and takes effect at the next pass.
  - Decision 6: `STATE_DIRECTORY = ".vfs"` and `CONFIG_NAME = "config.toml"` in `layout.py`, and the row "`.vfs/config.toml` ... `LocalStorage` neither reads nor writes it".
  - Decision 17: exclude lines only leave out more, and are judged as one ignore file at the root.
  - Decisions 20, 29 and 32: `scan(paths=None, *, index=True, progress=None) -> Scan`; one pass runs at a time and a second call waits; `Scan.success` is false when a pass ended on a refusal.
  - Decisions 26 and 28: a pass writes and deletes through the storage as `Authority.system()`, and a path that is now left out is deleted through the storage's delete, which keeps the deleted row for `trash_days`.
  - Decision 5: a check of exclude lines that sets nothing, `bad_exclude_line(lines: Sequence[str]) -> int | None` in `src/vfs/storage/backends/local/ignore.py`, which returns the 1-based position of the first line that does not compile, and `None` when every line compiles. Decision 18 here says why a check that also sets is not enough.
  - Decision 30: `left_out(folder, paths, exclude) -> dict[Path, LeftOutRule]` in `ignore.py`, the one judgement of whether a path is left out, by every rule. Decision 33 here calls it for the paths of deleted rows.
  - The mapping between a name on the disk and a path in vfs, including a file system that folds case, and the one routine that opens a file on the disk safely, are spec 4's. Decision 3 here reads the config file by that routine.
  - **Changes spec 4 must make, by its decision numbers.** Decision 2: the constructor's list gains `owner_floor: bool = True`, which its own rule already requires once `SQLiteStorage` takes it (decision 31 here). Decision 30: `left_out` gains a keyword `directories: Collection[Path] = ()`, the paths it judges as directories whatever the disk holds, because a deleted directory may be gone from the disk (decision 33 here). Decision 28 and its Choice to confirm 2: the pass keeps deleting a newly left-out path through the storage's delete, unchanged; the deleted rows a rule leaves out are then purged by this spec's step 3 before any posture widens (decision 33 here), so decision 28's sentence "The deleted rows stay for `trash_days` and can be restored" gains "except where a change of the config file's exclude lines purges them first (spec 7, decision 33)". Nothing else in the pass changes.
- **[Spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md), specified in this folder at the same time and not built.** It was read where it names the config file. The shapes relied on, by its decision numbers:
  - Decision 8: `FolderWatcher(storage, *, on_config: Callable[[], Awaitable[None]] | None = None, ...)`.
  - Decision 9: `await watcher.start(progress=...)` places the watches, runs the first whole pass, and answers that pass's `Scan`.
  - Decision 25: the callable is awaited in the watcher's one task, 0.1 to 0.2 seconds after the last event on the file; after it returns the watcher places its watches again and runs no pass of its own; an exception out of the callable is logged and the watcher goes on. So a change to the file is one whole pass where the exclude lines changed, run by this spec's callable between lowering access and widening it (decision 18), and none where they did not. The watcher's task is inside the await for the whole of that pass.
  - Spec 5's review asks whether the watcher hands on, after the callable, the directories the new lines let in, as subtrees. If spec 5 decides so, that is a pass over given paths, not a whole pass; the count test here counts whole passes (`paths=None`) and is unchanged by it.
- **[Spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md), specified in this folder at the same time and not built.** It says of this spec that a server started read-only refuses every changing verb before the storage is reached; decision 26 makes that true. Its review found that the passes a read-only server still runs (decision 28 here) would finish file writes left owed by an earlier run. The plan's ruling, quoted: under read-only no file on the disk is written by vfs, including the step that finishes writes left owed by an earlier run, and those stay owed. Spec 6 owns that step (its decision 28) and decides how the storage is told to write no file; this spec owns the read-only setting and builds the storage the way spec 6 says when the option is on (decision 30).
- **[Spec 8](spec-8-vfs-serve-is-one-command.md)** takes the names of decision 30. The option `--read-only` itself, the exit code and what is printed are spec 8's. **A change spec 8 must make:** its decision 14, step 4, builds `LocalStorage(folder=folder, owner_floor=False)`, with spec 6's setting that writes no file when `--read-only` is on, because `FolderConfig` refuses a storage with the owner floor on (decisions 19 and 31). The `ValueError` it then raises names a defect of the command, not of the folder.
- **Build order.** After specs 4 and 5, as the plan orders: the test that counts the passes of a config change drives spec 5's `FolderWatcher` with its doubles. The code of this spec needs of spec 5 only the shape above.

## Terms

- **Posture.** The access everyone holds at a path and below it. It is stored as a row of `vfs_grants` whose principal is `*`, here called an everyone row. The deepest everyone row at or above a path decides (`src/vfs/storage/grants.py:169-179`).
- **Level.** One of the six words `none`, `list`, `read`, `add`, `contribute`, `read_write`, in rising order (`src/vfs/ops.py:147`, `src/vfs/storage/grants.py:85`).
- **The file's posture.** The map from path to level that a config file gives: its `[posture]` entries, and `/` at `read_write` when it names no `/`.
- **Restate.** To write an everyone row at a path with the level the path would take from the nearest path above it that the file names. A restated row changes no one's access.
- **Apply.** One run of reading the file, checking it, and making the stored postures and the exclude lines equal to it.
- **Defect.** One word that says why a file is broken, from the fixed list of decision 8.
- **The mask.** A mount's `deny_ops`: the verbs a mount does not offer to any caller.

## What the code does today

Each was read at `c6a16bb4`. "Run" means a probe under experiment 13 ran it, and the file named holds the output.

1. The six levels are `Rung = Literal["none", "list", "read", "add", "contribute", "read_write"]` (`src/vfs/ops.py:147`). `GRANT_LEVELS` is the set of them and `LEVEL_RANK` their order (`src/vfs/storage/grants.py:77`, `:85`). `set_posture` takes all six and refuses any other word with `vfs.invalid`. Run: `a_posture_basics.out` case 11.
2. A new storage holds one everyone row, `('*', '/', 'read_write')`, written by `system`. Run: `a_posture_basics.out` case 1. The posture of a storage is its constructor's `posture`, `read_write` by default.
3. One `set_posture` is 24 or 25 statements in 3 transactions: the transaction that writes the row and its mark, then one transaction for each chunk of the relabel, at most 50,000 rows a chunk (`dialects.py:80`). Setting the same level again costs the same 24 statements, 11 of them writes. Run: `a_posture_basics.out`.
4. A posture at a path that does not exist is stored, and a file made there later takes it. Run: `a_posture_basics.out`.
5. **No verb removes an everyone row.** `revoke(path, "*")` is refused with `vfs.invalid`, "'*' is not a grantable principal id" (`rights.py:159-161`, `:1458-1462`). Run: `a_posture_basics.out` case 8. A row deleted while its mark is pending would break the read of in-flight regions, which looks each marked path up in the posture rows (`src/vfs/storage/grants.py:369-387`).
6. Restating the inherited level at a path gives every caller what removal of the row would. `grants(path)` then lists the row. Run: `a_posture_basics.out` case 9.
7. A grant to a named principal is another row of the same table, keyed by principal and path (`src/vfs/models/rows.py:856`). A posture write does not touch it, and it widens what its holder may do above the posture. Run: `a_posture_basics.out` case 10.
8. The system actor passes every posture: it writes under `none` through the storage and under `read` through the file system. Run: `a_posture_basics.out`. A call on a storage that names no authority is the system actor (`backend.py:1343-1346`).
9. A grant write is one writer transaction that bumps the revision first (`backend.py:1440-1465`, `revision.py:56`). The relabel then runs one chunk a transaction (`backend.py:1467-1495`, `labels.py:366-390`). From the commit of the first transaction a reader is judged by the new rows, while marks are still pending. Run: `e_chunked_statements.out` case 3.
10. Two `set_posture` calls for the tutorial's change are 49 statements in 6 transactions, and between them a write under `/runbooks` is refused, which neither the old file nor the new one says. Run: `c_one_transaction.out` case 1.
11. A root mount built with `permissions="read"` refuses every verb in `WRITE_GATED_OPS`, 16 verbs, with `vfs.read_only`, for `local_mcp`, the anonymous caller and the system actor alike (`src/vfs/ops.py:69-71`, `:110-114`; `src/vfs/permissions.py:324`; `src/vfs/base.py:3014`, `:3058`). The shell prints `Permission denied` for it (`src/vfs/shell/invocation.py:56-63`). A direct call on the storage is not judged by the mount and still writes. The verbs the file system declares are unchanged. Run: `b_read_only.out`.
12. A mount built with `deny_ops` drops the masked verbs from what it declares and answers them `vfs.unsupported`, "operation 'write' is not declared by the storage mounted here" (`src/vfs/base.py:3046`). A mask may name any verb but a read and `grants` (`src/vfs/mounts.py:46`, `:188-210`). Run: `f_deny_ops.out`.
13. The shell has `grant` and `revoke` programs (`src/vfs/shell/programs.py:226-247`, `:295-302`). A caller that holds `read_write` on a whole subtree by the posture alone can grant itself `read_write` there, and that grant still lets it write after the posture there is lowered to `read`. Run: `j_grant_through_the_shell.out` case 4b.
14. `tomllib` is in the standard library of every Python vfs supports (`pyproject.toml:19`). It refuses a key or a table written twice. Its message can quote a key of the file. It refuses a byte-order mark. It gives a line and a column as attributes on Python 3.14 alone, and in the message's ending `(at line N, column M)` on all four. Run: `d_tomllib.out`, `d2_positions.out`.
15. On SQLite, while a posture transaction is open and not committed, a read, `ls`, `glob`, `grep`, `search` and `grants` return, for the system actor, a granted caller, a caller with the posture alone and the anonymous caller. An edit, a create, the pass's own create and a grant wait, and the two waiting writes of `local_mcp` were then judged by the new posture. Run: `h_who_waits.out`. SQLite has one writer, in WAL mode, with a busy timeout of 5 seconds (`dialects.py:466-486`).
16. The storage's administrative operations sit beside `rebuild`, outside the routed surface (`backend.py:1284-1318`). The constitution asks that an extension be a new named operation and that every public operation answer an `Outcome` ([constitution](../../context/standards/constitution.md), lines 85 and 113).
17. Module logs use `logging.getLogger(__name__)` and `%`-style arguments. Blocking work leaves the event loop through `call_offloaded(offload_pool(), ...)` (`src/vfs/offload.py:134`, `:170`).
18. **A named caller owns what it creates, and the owner floor outlives every posture.** A new row records `owner_for(authority)` (`src/vfs/authority.py:407-419`), which is the one subject's name for an authority with a single named subject, and `None` for the system actor, the anonymous caller and a set of subjects (`authority.py:264-275`). It is stamped on the two creating paths, `writes.py:1375` and `topology.py:538`, and an overwrite keeps it (`writes.py:1333-1337`). Rights are compiled with `owner_floor=not authority.is_anonymous` (`src/vfs/storage/backends/database/rights.py:389`), which gives each named member an owner arm (`src/vfs/storage/grants.py:595-641`), and `Rights.admits` passes a row whose `owner_id` is the member's after the label and the spans have refused it (`grants.py:485-499`). The owner also drives a second seek in the trash (`descent.py:272-300`, `rights.py:724`, `backend.py:1413`). No setting of a storage or a file system turns either half off; the anonymous caller is the only case. The page says the same: "An owner may always read, overwrite, edit, and delete their own file ... including `none`" (`documentation/reference/access-levels.md:48`). Run: `l_owner_floor_off.out`, first case: after `/runbooks` is set to `none`, `local_mcp` still reads, appends to, lists and removes the file it wrote there, reads it in `/.vfs/trash` and restores it. A storage keeps a caller's compiled rights in its cache until the caller's own grants change (`rights.py:360-392`), so a change of the floor made after a first call was not seen by that storage in the probe; a new storage on the same database saw it.
19. **A deleted row is judged by its label like a live one, and the relabel rewrites it.** A posture widened after a delete opens the deleted rows below it to `cat /.vfs/trash/...` and to `restore`. Run: `m_purge_closes_the_trash.out`, first case, where every row deleted under `none` is read and restored once the posture widens. `destroy` removes the newest deleted root at one trash path with its whole set (`backend.py:996-1011`, `trash.py:446-484`). The storage's own purge, `_purge`, removes every row a scope names across every family table, chunked by `membership_budget` and proved still deleted at each delete (`trash.py:774-811`). Run with a scope of deleted rows at named paths, it removed a member of a deleted set and left the rest of the set restorable (`m_purge_closes_the_trash.out`, second case). The deleted rows are indexed by path on their own side (`ix_vfs_entries_trashed_path`, `src/vfs/models/rows.py:504`).
20. **`tomllib` fails on a deeply nested file with `RecursionError`, not `TOMLDecodeError`.** Arrays 2,000 deep (4,004 bytes), inline tables 1,000 deep, and nested values at the 65,536-byte cap raise `RecursionError` on Python 3.11, 3.12, 3.13 and 3.14, on the main thread and on worker threads with the default and a 256 KiB stack, and never crash the interpreter. A table header of about 32,000 dotted keys at the cap raises `RecursionError` on 3.11, 3.13 and 3.14 and parses on 3.12. The deepest arrays parsed are 496, the deepest inline tables 330, on every version. Run: `k_parser_failures.out`.

## The problem

Nothing reads `.vfs/config.toml`, and six things stand between the page and the tree.

- **The page says a posture is removed, and no posture can be removed** (today 5). A design that deleted rows would have to change how readers treat a pending mark.
- **One call a posture shows a state neither file allows** (today 10). The tutorial's two-line change, applied as two calls, refuses a write under `/runbooks` for the length of a relabel.
- **A posture and an exclude line can stand for each other, so their order can leak.** A file that held `"/secrets" = "none"` and now holds `exclude = ["secrets/"]` with no entry opens `/secrets` if the posture is applied before the pass has removed the rows. The reverse change shows the files if the pass brings them in before the posture is written.
- **The caller of a served folder can keep access the file takes back** (today 13 and 18). The page says the caller "holds no grant" and so "holds exactly what everyone holds". The shell lets it make itself a grant, and the owner floor keeps every file it wrote open to it after the file closes the path.
- **A path left out is still in the trash.** The pass deletes a newly left-out path and keeps the deleted rows (spec 4, decision 28). Once the posture there widens, the caller reads them in `/.vfs/trash` and restores them (today 19). So the case above, a `none` replaced by an `exclude` line, leaks through the trash even when the order is right.
- **A file is saved in more than one write, or cut short.** A half that parses is a valid file, and an empty file is the default, the widest state there is (decision 9).

At the reference deployment a rights change is a person's act a few times a day, so the cost that matters is not the apply's own statements. It is who waits behind them, and that no read ever does.

## Decisions

### The file

1. **Decided 2026-12-08: the code is one new module, `src/vfs/storage/backends/local/config.py`, and its constants are declared there, but for the file's name.** `CONFIG_MAX_BYTES = 65_536`, `CONFIG_READ_TRIES = 3`, `CONFIG_SETTLE_SECONDS = 2.0` (decision 32), `DEFAULT_POSTURE: Posture = "read_write"`, `FOLDER_DENY_OPS = GRANT_WRITE_OPS`. The name is spec 4's `CONFIG_NAME = "config.toml"` in `layout.py` (spec 4, decision 6), which spec 5 also reads. The file's path is `os.path.join(storage.folder, STATE_DIRECTORY, CONFIG_NAME)`. Reason: the file belongs to a served folder, and spec 4's package is where a served folder lives.

2. **Decided 2026-12-08: the file is TOML, read with `tomllib`, as UTF-8 with one leading byte-order mark allowed, and at most 65,536 bytes.** The bytes are decoded with `utf-8-sig` and handed to `tomllib.loads`. Reason for `tomllib`: it is in the standard library of every supported Python, so no dependency is added (today 14). Reason for the mark: editors on Windows write one, and `tomllib` alone refuses it. Reason for the cap: the file is read whole and parsed on each change, and 65,536 bytes holds about 5,400 posture entries, far past a hand-written file; a 26 KB file parsed in 5 ms and a 520 KB file in 113 ms (`d_tomllib.out`). The cap bounds a file a person writes. It is no limit on the folder.

3. **Decided 2026-12-08: the file is read as a regular file, and a read that raced a write is taken again.** The file is opened by spec 4's one routine for opening a file on the disk safely, which spec 6 also uses; what this spec needs of it is stated here, and the build uses that routine for each step. The open uses `os.open` and the flags `O_RDONLY | O_CLOEXEC`, with `O_NOFOLLOW` and `O_NONBLOCK` where the platform has them. An open refused with `ELOOP`, or `EMLINK` where the platform reports that for a link, is the defect `not_a_file`. Where `O_NOFOLLOW` is absent, an `os.lstat` of the path before the open that is not a regular file is `not_a_file`, and the open's `os.fstat` must name the same device and inode as that `lstat`, or the defect is `changing`. On every platform the open's `os.fstat` must say it is a regular file, or the defect is `not_a_file`. At most `CONFIG_MAX_BYTES + 1` bytes are read. `os.fstat` is taken again after the read, and when its size or `st_mtime_ns` differs from the first, the read is taken again. The file is read at most `CONFIG_READ_TRIES` times in all; when the stat moved during each of them, the defect is `changing`. Reason: a named pipe at the path would block the server; a symbolic link is refused because spec 4 refuses a `.vfs` that is one, and allowing it later is additive; the second `fstat` is the cheap guard against a file written while it is read. It is no guard against a file saved in two writes; decision 32 is.

4. **Decided 2026-12-08: a file that is absent is the default, and a file that exists and cannot be read is broken.** `FileNotFoundError` on the open means no file: the posture is `/` at `read_write` and there are no exclude lines. Any other `OSError` is the defect `unreadable`. Reason: reading an unreadable file as absent would open the folder to `read_write`, which is the widest state there is.

5. **Decided 2026-12-08: the top level holds two tables, `posture` and `files`, and anything else is refused.** An unknown table, an unknown key in `[files]`, and a key at the top level are each the defect `unknown_key`. `posture` and `files` must each be a table; an inline table is a table. Reason: a misspelt `[postures]` passed over would leave the folder at the default while the person believes it closed, and a key from a later version that this version cannot honour may be one that narrows. Refusing is the reversible side: a later version can accept a name with no file breaking. nginx and Prometheus refuse a configuration they do not fully understand (experiment 13, `sources.md`). The other side is under Choices to confirm.

6. **Decided 2026-12-08: a `[posture]` key is an absolute vfs path, and it is checked in this order.**

   | Step | Rule | Defect |
   |---|---|---|
   | 1 | It holds none of `*?[]{}`. | `pattern_in_path` |
   | 2 | It is folded to NFC; one trailing `/` is dropped when the key is longer than `/`; the result begins with `/`, equals `normalize_path` of itself, and passes `validate_path` (`src/vfs/paths.py:530-552`, `:572-594`). | `not_a_path` |
   | 3 | It is not `/.vfs` and not below it (`METADATA_ROOT`, `src/vfs/paths.py:44`). | `reserved_path` |
   | 4 | No earlier key of the table gave the same path. | `duplicate_path` |

   So `"/runbooks"`, `'/runbooks'` and `"/runbooks/"` are one path, and a bare key such as `runbooks`, a relative key, a key with `..`, an empty segment, white space at an edge of a segment, a line break, or more than 1,024 bytes is no path. A path that does not exist yet is accepted, and so is a path that names a file. Reason for refusing pattern characters: the page says a key is a path, and a person who writes `"/logs/*"` expects a pattern; taking it as a literal name would silently protect nothing. Reason for accepting an absent path: a posture stored for one is honoured when the file appears (today 4), and the file is written before the folders it names. Reason for step 3: `/.vfs` is the namespace's own metadata root and no part of the folder. Run: `g_apply_end_to_end.out` cases 6 and 7.

7. **Decided 2026-12-08: a `[posture]` value is a string that is exactly one of the six levels.** The six are quoted from the tree: `none`, `list`, `read`, `add`, `contribute`, `read_write` (today 1). The comparison is exact, so `"Read"` is refused. A value that is not a string is `wrong_type`; a string that is no level is `unknown_level`. A key is checked before its value.

8. **Decided 2026-12-08: `[files]` holds one key, `exclude`, an array of strings with no line break, each a line in the language of spec 4's decisions 15 and 17.** A value that is not an array, or an element that is not a string or holds `\n` or `\r`, is `wrong_type`. A line that does not compile is `bad_pattern`, found by spec 4's `bad_exclude_line` (its decision 5). An absent key is no lines. The order of the lines is kept, because the last matching line wins. The defects, complete:

   | Defect | When | Place carried |
   |---|---|---|
   | `unreadable` | the open or the read raised an `OSError` other than "no such file" | none |
   | `not_a_file` | the path is a symbolic link, a directory or any other thing that is not a regular file | none |
   | `too_large` | more than 65,536 bytes | none |
   | `changing` | the file's stat moved during each of three reads | none |
   | `not_utf8` | the bytes do not decode | none |
   | `not_toml` | `tomllib` refused the text, a key or table written twice included, or failed in any other way, a `RecursionError` on a deeply nested file included (decision 10) | line and column, where known |
   | `unknown_key` | decision 5 | table and entry |
   | `wrong_type` | decisions 5, 7 and 8 | table, and entry where there is one |
   | `pattern_in_path`, `not_a_path`, `reserved_path`, `duplicate_path` | decision 6 | table and entry |
   | `unknown_level` | decision 7 | table and entry |
   | `bad_pattern` | an exclude line does not compile | table `files.exclude` and entry |

   An entry is the 1-based position of a key in its table, or of a line in the array, in the file's order, which `tomllib` keeps (`d_tomllib.out`). The first defect found ends the check.

9. **Decided 2026-12-08: an empty file, a file of comments, and a file of empty tables are valid and give the default.** With no entry for `/`, `/` is `read_write`, as the page says. With no file, the same. So a file that names only `"/hr" = "none"` gives `/` at `read_write` and `/hr` at `none`. One exception, for a running server: a file of no bytes, or of white space alone, found by `reload` or `finish` is not applied (decision 32). The way back to the default on a running server is to delete the file.

10. **Decided 2026-12-08: a broken file is one exception type, `ConfigError(VFSError, ValueError)`, in `src/vfs/exceptions.py`, and its text never holds anything from the file.**

    ```python
    ConfigDefect = Literal[
        "unreadable", "not_a_file", "too_large", "changing", "not_utf8", "not_toml", "unknown_key",
        "wrong_type", "pattern_in_path", "not_a_path", "reserved_path", "duplicate_path", "unknown_level", "bad_pattern",
    ]

    class ConfigError(VFSError, ValueError):
        defect: ConfigDefect
        table: str | None      # "", "posture", "files" or "files.exclude"; "" is the top level
        entry: int | None      # 1-based
        line: int | None
        column: int | None
    ```

    Its message is the defect's fixed words and then its place: `.vfs/config.toml: a value that is not an access level, in [posture], entry 2`, or `.vfs/config.toml: it is not TOML, at line 3, column 14`. It is raised `from None`, so the parser's own error, whose message can quote a key (today 14), is not chained. The line and the column come from the parser's `lineno` and `colno` where it has them, and otherwise from the two numbers at the end of its message, matched by `\(at line (\d+), column (\d+)\)\s*$`; when neither gives them, they are `None`. Only the two numbers are taken. The precedent for the base classes is `MountError(VFSError, ValueError)` (`src/vfs/exceptions.py:36`).

    **Every failure of the parser is `not_toml`.** `tomllib.loads` is called inside `except Exception`, and any exception it raises that is not a `TOMLDecodeError`, a `RecursionError` above all, is the defect `not_toml` with `line` and `column` both `None`, raised `from None`. Reason: a file of 4,004 bytes raises `RecursionError` on every supported Python, and a file at the cap of one long dotted header does so on three of the four and parses on the fourth (today 20). A bound by nesting depth was weighed and not taken: the dotted header fails with no bracket in it, so a count of brackets would miss it, and a depth rule would be a second grammar beside the parser's. The cap of decision 2 bounds the work: the deepest failure costs one parse of at most 65,536 bytes. A cancellation is no `Exception` and passes through. So `parse_settings`, `read_settings` and `load` raise `ConfigError` and nothing else for any content of the file, and `reload` logs a broken file and never "applied in part" for one.

11. **Decided 2026-12-08: what a file says is one frozen value, and reading it is two functions.**

    ```python
    @dataclass(frozen=True, slots=True)
    class Settings:
        postures: Mapping[str, Posture]   # always holds "/"
        exclude: tuple[str, ...]
        from_file: bool                   # False when no file exists

    def parse_settings(data: bytes) -> Settings: ...            # pure; raises ConfigError
    def read_settings(folder: str) -> Settings: ...             # blocking; raises ConfigError
    ```

    `parse_settings` is every check of decisions 2 and 5 to 9 but `bad_pattern`. `read_settings` is decisions 3 and 4 and then `parse_settings`. It is run off the event loop through `call_offloaded(offload_pool(), ...)` (today 17).

### From the file to stored postures

12. **Decided 2026-12-08: the file is the whole posture, and an entry the file no longer names is restated, never removed.** For every path that holds an everyone row and every path the file names, the row must hold `level_at(file's posture, path)`: the file's level for a named path, and for any other the level of the nearest path above it that the file names. Reason: no everyone row can be removed (today 5), a restated row gives every caller exactly what removal would (today 6), and it needs no change to how a reader treats a mark. Two differences from removal can be seen: `grants(path)` still lists the row, and the table keeps one row for each distinct path any version of the file named. A verb that removes a posture is a spec of its own, under Choices to confirm.

13. **Decided 2026-12-08: only the difference is written, and it is computed by two pure functions in `config.py`.**

    ```python
    def posture_difference(stored: Mapping[str, Posture], named: Mapping[str, Posture]) -> dict[str, Posture]: ...
    def posture_floor(stored: Mapping[str, Posture], named: Mapping[str, Posture]) -> dict[str, Posture]: ...
    ```

    For each path of `sorted({*stored, *named})`, with `want = level_at(named, path)` and `held = level_at(stored, path)`: `posture_difference` holds `path: want` where `stored.get(path) != want`; `posture_floor` holds `path: lower` where `lower` is the lower of `held` and `want` by `LEVEL_RANK` and `stored.get(path) != lower`. After the difference is written every path holds the file's level, and a second difference is empty. After the floor is written every path, named or not, holds the lower of what it held and what the file gives it. Writing the floor and then the difference ends in the same rows as writing the difference alone. Run over 200,000 pairs of posture maps on every path of a small tree: `i_floor_then_whole.out`. An unchanged file gives an empty difference and writes nothing.

14. **Decided 2026-12-08: `DatabaseStorage` gains two administrative operations, `postures` and `set_postures`, beside `rebuild`.**

    ```python
    async def postures(self) -> Grants: ...
    async def set_postures(self, *, postures: Mapping[Path, Posture]) -> Grants: ...
    ```

    They are outside the routed surface: no caller reaches them through a file system, and they take no authority, as `rebuild` takes none (today 16). `ANSWERS` gains `"postures": Grants` and `"set_postures": Grants` (`src/vfs/results/__init__.py:81-113`).

    - **`postures`** answers every everyone row in path order, each a `Grant` whose `principal_id` is `*`. It reads through `_rows` (`backend.py:1511`) in pages: `WHERE principal_id = '*' AND path_prefix > :after ORDER BY path_prefix LIMIT 1000`, `POSTURE_PAGE = 1_000` in `rights.py`. The unique key on principal and path makes each page one range read (`src/vfs/models/rows.py:856`). The whole set is held in memory, as the maintenance rebuild already holds it (`labels.py:487-501`).
    - **`set_postures`** writes every row of the mapping in one writer transaction through `_grant_write` (`backend.py:1440-1465`) as the system actor, then drives the relabels through `_settled` (`:1467-1495`) as `set_posture` does. Inside the transaction, after the revision bump: one stamp of the everyone principal (`revision.py:99-110`); the marks at these paths deleted and the everyone rows at these paths deleted, each cut by `membership_budget`; then the marks inserted and the rows inserted as multi-row statements cut by `rows_per_statement(parameter_budget, rows)` with `chunked()` (`dialects.py:685-692`, `:721`, `:728-735`). Each row is written with `granted_by` the system actor's name, the time, and the transaction's revision, which is what `_upsert_grant` writes for one row. The statements are in `rights.py` and `labels.py` beside the single forms. Each key is checked as `set_posture`'s path is and each value as its level is; one that fails refuses the whole call with `vfs.invalid` before any statement. An empty mapping answers at once with no statement. `set_postures` passes `"set_posture"` to `_grant_write` and to `_settled` (`backend.py:1456`, `:1478`), so its gate is `set_posture`'s rung and no entry is added to `VERB_RUNGS`; its answer is that of `_settled` with `ops` replaced by `("set_postures",)`: `Grants(ops=("set_postures",), grants=..., relabel=...)`.

    Reason for one transaction: a loop of the single statements inside one transaction is atomic too, and costs 9, 14, 25, 47 and 91 statements for 1, 2, 4, 8 and 16 postures, 6,003 for 1,000 (`c_one_transaction.out` case 5). The multi-row form is 8 recorded statements for 1, 3, 20, 1,000 and 5,000 postures, and it leaves the same rows, the same labels and the same answers to a caller as the single verb called once a posture (`e_chunked_statements.out` cases 1 and 4). Reason for `DatabaseStorage` and not `LocalStorage`: the statements use the grant write's own seam, the revision and the door lock a server engine declares, and the constitution asks for a new named operation (today 16).

15. **Decided 2026-12-08: the rows are written as the system actor, and an apply overwrites a posture a host set.** A served folder's postures are the file's and nothing else's. A posture a host wrote with `set_posture`, and the `posture=` a host passed to `LocalStorage`, are made equal to the file at the next apply. A host that wants postures of its own does not use `FolderConfig`. Reason: "the file is the whole posture" has no meaning if a row the file never named can stand; keeping such rows would need a record of which rows the file wrote, and refusing them would make an apply fail on a state the file cannot repair. Run: `g_apply_end_to_end.out` case 5.

16. **Decided 2026-12-08: a grant to a named principal is never read, written or removed by an apply.** Both operations of decision 14 name the principal `*` in every statement. A host's grants and memberships stay as they are through every apply, a broken file, a deleted file and `--read-only`. Run: `g_apply_end_to_end.out` cases 2 and 8, where a grant to `ada` is a row before and after and still lets `ada` write.

17. **Decided 2026-12-08: when the exclude lines do not change and the file widens no path, an apply is one read and at most one transaction, so no call sees a state that is neither the old file nor the new.** The stored rows are read with `postures`, `posture_difference` is computed, and when it is not empty it is written with one `set_postures`. The file widens no path when `posture_difference` equals `posture_floor` for the same two maps. When it widens one, decision 32 applies: the floor is written at once and the difference after the file has held still, so a call sees the old rows, then the floor, which is at or below both files on every path, then the new rows. The tutorial's change widens no path, since `/runbooks` keeps `read_write`, and is applied at once. A reader on a snapshot sees every old row or every new row. A writer that waited behind the transaction is judged by the new rows (today 15). While the relabel runs after the commit, the marks make every reader follow the new rows (today 9). Run for the tutorial's change: `g_apply_end_to_end.out` case 2.

### Applying

18. **Decided 2026-12-08: when the exclude lines change, an apply is four steps in a fixed order, and the widening comes last.**

    1. `set_postures(posture_floor(stored, named))`: every path drops to the lower of its old and new level.
    2. `storage.set_exclude(new lines)`.
    3. `storage.scan()`: a pass over the whole folder, with `index=True`; then, when the pass succeeded, the purge of decision 33: every deleted row that a rule now leaves out is removed for good.
    4. `set_postures(posture_difference(stored now, named))`: every path takes its new level.

    Steps 2 to 4 wait for the file to hold still, by decision 32; step 1 does not. Between the steps a path holds its old level or its new one, and never more than the lower of the two until the pass and the purge are done. After step 4 no row, live or deleted, lies at a path a rule leaves out. Reason for the order: a path the old file hid by a posture and the new file leaves out must lose its rows, live and deleted, before its posture opens, and a path the old file left out and the new file hides by a posture must be closed before its rows come in (The problem). Reason for the floor and not "write first what does not widen": writing only the entries that do not widen left some path below both files in 12.6% of 200,000 random pairs, for example a new `"/pub" = "read_write"` under a `/` that falls from `read` to `none` (`i_floor_then_whole.out`). Reason the lines must be checked before step 1 by a function that sets nothing, spec 4's `bad_exclude_line` (its decision 5): `set_exclude` also sets, and calling it before step 1 would put the new lines in force under the old postures, so that any pass that started then would bring in a newly included file before it is closed. The cost of the order: for the length of the pass, a path the new file opens stays at its old level.

    The lines count as changed whenever they differ from the lines the last whole pass known to this object finished under. At start none has, so the first apply always takes the four steps, with the watcher's first pass as step 3 (decision 19).

    **Step 3's pass is the one whole pass of a change to the file.** The watcher runs no pass after the callable returns (spec 5, decision 25), so a change of exclude lines is exactly one whole pass, this one, and a change that leaves the lines as they were is none. A pass the watcher ran after the callable would come after step 4 and could not hold the order; a pass it ran before would run under the old lines. The count is pinned by `test_a_config_change_through_the_watcher_is_one_pass_when_the_lines_change_and_none_otherwise` (Tests).

19. **Decided 2026-12-08: the object that applies the file is `FolderConfig`, in `config.py`, with three coroutines.**

    ```python
    class FolderConfig:
        def __init__(self, storage: LocalStorage, *, clock: Clock | None = None) -> None: ...
        async def load(self) -> None: ...
        async def finish(self, scan: Scan) -> None: ...
        async def reload(self) -> None: ...
    ```

    `Clock` is spec 5's protocol of two functions, `now` and `call_later` (its decision 12); `clock=None` means the running event loop's clock, as there. It is used for the wait of decision 32 alone.

    - **`load`** is steps 1 and 2 of decision 18 at start. It reads and checks the file, and raises `ConfigError` before anything is written. It writes the floor, then waits for the file to hold still where decision 32 says so, and then sets the exclude lines. A floor write that fails is raised through `raise_if_failed` (`src/vfs/exceptions.py:121-141`), and the lines are not set, because a first pass under the new lines and the old postures is the leak the order exists to prevent. It runs no pass. It is called once, before the first pass.
    - **`finish`** is the rest of step 3, the purge, and step 4, at start. It is given the answer of the first whole pass, which is step 3's pass and is run by spec 5's `watcher.start` (its decision 9), or by `storage.scan` where no watcher is used. It takes the lock of decision 20. It has three cases and no other:
      - The `Scan` succeeded and the storage's lines are still the ones `load` set: it runs the purge of decision 33 under those lines. When the purge succeeded, it records that a whole pass finished under the lines, and then applies as `reload` does. So it writes what was withheld, and it picks up a change saved while the pass ran. When the purge failed, it writes the part-way record of decision 25 and nothing else.
      - The `Scan` succeeded and the storage's lines are no longer those `load` set: a `reload` has run its own four steps since. `finish` records nothing and writes nothing.
      - The `Scan` failed: it writes the part-way record of decision 25 and nothing else.

      After a part-way record the next `reload` takes the four steps with a pass of its own. `finish` never raises an `Exception`.
    - **`reload`** is the callable the watcher awaits. It takes no argument, returns nothing and never raises an `Exception`; a cancellation passes through. It takes the lock, reads the file as it is at that moment, checks it, and runs decision 17 or decision 18, with the wait of decision 32. In decision 18 it runs step 3 itself, as `storage.scan()` and then the purge.

    The constructor does no work and opens nothing. It raises `ValueError("a served folder's storage is built with owner_floor=False")` when `storage.owner_floor` is true, so that no folder is served with the owner floor of decision 31 on. `FolderConfig` is exported from `vfs.storage.backends.local` and not from `vfs`: it is a part of serving a folder, and a host that builds its own file system has no use for it. Reason for three coroutines and not one that runs the first pass: spec 5 places its watches before the first pass so that no change falls between a comparison and the first event, and that pass is its to run. A `reload` that the watcher awaits before `finish` is called finds no pass recorded and takes the four steps with its own pass, which is slower and not wrong.

20. **Decided 2026-12-08: applies run one at a time, and a change that arrives during one is not lost.** `FolderConfig` holds one `asyncio.Lock`. A `reload` called while an apply runs waits for it and then reads the file afresh. A `reload` called while another is already waiting returns at once, because the one waiting will read the newest file. So any number of changes close together cost at most one apply after the one in flight, and the last state of the file is the one applied.

21. **Decided 2026-12-08: a broken file found by `reload` changes nothing.** The check is complete before the first statement: `read_settings`, then `bad_exclude_line`. No row is read or written, the exclude lines stay, and no pass runs. Run for 31 broken files, each with 0 statements and the rows unchanged: `g_apply_end_to_end.out` case 6. The server goes on with what it had until the file is saved again. This is what nginx, Prometheus and Caddy do with a configuration that fails on reload (experiment 13, `sources.md`).

22. **Decided 2026-12-08: a broken file found by `load` stops the start.** `load` raises `ConfigError`, and spec 8 turns it into the command's failure. Reason: the exclude lines are kept nowhere but the file, so a start has no "settings it had" to keep; serving with no lines would bring into the database what the file was leaving out. The other side is under Choices to confirm.

23. **Decided 2026-12-08: a file that is deleted is the default.** `reload` then sees no file: `/` goes to `read_write`, every other everyone row is restated to `read_write`, and the exclude lines become empty, by decision 17 or 18 as for any change. Run: `g_apply_end_to_end.out` case 8, three rows restated in 52 statements and 7 transactions.

24. **Decided 2026-12-08: an apply that fails part-way leaves access no wider than the file gives, and says so.** `set_postures` is one transaction, so a failed write has written nothing. When step 1 fails, nothing has changed, and the lines are not set. When step 3's pass fails or is refused, neither the purge nor step 4 is run: the floor and the new lines stay, and the next `reload`, or the next start, takes the four steps again. When the purge fails, step 4 is not run, and the same holds. When step 4 fails, the same. An apply waiting for the file to hold still (decision 32) has written the floor alone. In `reload`, an answer that failed and an exception from the storage are each logged by decision 25 and end the apply; at start, decision 19 says what `load` raises and what `finish` logs.

25. **Decided 2026-12-08: the log is the module's logger, `vfs.storage.backends.local.config`, and a record never holds a key, a value, a pattern or the parser's message.**

    | When | Level | Message and arguments |
    |---|---|---|
    | `reload` found a broken file | `ERROR` | `"%s; the settings in force are unchanged"`, the `ConfigError`'s text |
    | an apply ended part-way | `ERROR` | `".vfs/config.toml was applied in part (%s); access is no wider than the file gives, and the next change to the file or the next start finishes it"`, the error kind of the failed answer or the exception's type name |
    | `reload` or `finish` found a file of no bytes or of white space alone (decision 32) | `WARNING` | `".vfs/config.toml is empty; the settings in force are unchanged, and deleting the file returns to the default"` |
    | an apply wrote a row or changed the lines | `INFO` | `".vfs/config.toml applied: %d postures written, %d exclude lines, %d deleted rows purged"` |
    | an apply found nothing to change | `DEBUG` | `".vfs/config.toml read: nothing to change"` |

    One record an apply. Reason for `ERROR`: the access in force is not what the file on the disk says, and only the person can repair it. Reason for carrying a place and not the text: a posture key can be a path such as `/hr/layoffs-2027`, and a log is read by more people than the file (today 14).

### Read-only and the mount

26. **Decided 2026-12-08: `--read-only` is the root mount's permission map: the file system is built with `permissions="read"`.** Nothing is added to the kernel. The map is judged before the storage is reached and applies to every caller, the system actor included (today 11). It refuses the 16 verbs of `WRITE_GATED_OPS`: `write`, `edit`, `delete`, `restore`, `destroy`, `mkdir`, `mkedge`, `rmedge`, `move`, `copy`, `chmod`, `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`. The stored postures are not rewritten, so stopping the server and starting it without the option gives back exactly what the file says. Reason: it is the tree's own meaning of a read-only mount, it holds for the `cli` tool and for every verb tool because both reach the storage through the same gate, and no entry of the file can pass it because the file only writes postures, which the map does not read.

27. **Decided 2026-12-08: a refused call answers `vfs.read_only`, and the list of tools does not change.** A verb tool's answer fails with `vfs.read_only`, "Read-only: by the mount default". A shell line prints the program's usual refusal with `Permission denied` and exits 1: `bash: line 1: /policies/passwords.md: Permission denied` for a redirection, `grant: /policies: Permission denied` for a grant under the map alone. `chmod` prints `Operation not permitted`, and `sed -i` exits 4. Run: `b_read_only.out`. On a served folder the five grant-writing verbs are answered first by the mask of decision 29, with `vfs.unsupported`; the other eleven are answered by the map. The verbs stay listed, because the map changes no capability (today 11); the other mechanism, which would drop them from the list, is under Choices to confirm.

28. **Decided 2026-12-08: the file's postures and exclude lines still apply under `--read-only`, and the server's own passes still write.** A level below `read` in the file still hides a path. The pass, the apply and the relabel call the storage directly as the system actor, and a direct call is not judged by the mount (today 11, case 4 of `b_read_only.out`). So a file changed on the disk reaches the database, and a change to the config file is applied, with the option on. The purge of decision 33 runs under the option too: it removes deleted rows from the database and writes no file. No file on the disk is written by vfs under the option, including the step that finishes file writes left owed by an earlier run: those stay owed until a server starts without the option. That step is spec 6's (its decision 28), and spec 6 decides how the storage is told to write no file; decision 30 builds the storage that way when the option is on.

29. **Decided 2026-12-08: a served folder's mount masks the five grant-writing verbs, with or without `--read-only`.** `FOLDER_DENY_OPS = GRANT_WRITE_OPS`, which is `grant`, `revoke`, `set_posture`, `add_member` and `remove_member` (`src/vfs/ops.py:110`). The shell's `grant` line then answers `grant: /: operation 'grant' is not declared by the storage mounted here` and exits 1, and a write the posture allows still succeeds. Run: `j_grant_through_the_shell.out` cases 4c and 4d. Reason: the page says the caller of a served folder "holds no grant" and "holds exactly what everyone holds", and without the mask the caller can make itself a grant that outlives a posture the file takes back (today 13). The mask is the reversible side: lifting it later gives callers more and breaks nothing. A host's own grants, made through the storage or before the folder was served, are untouched (decision 16). It is under Choices to confirm. The mask closes the grant; the owner floor, which gives the same lasting access through ownership, is closed by decision 31.

30. **Decided 2026-12-08: these are the names spec 8 relies on.**

    | Name | Where | Use |
    |---|---|---|
    | `LocalStorage(folder=..., owner_floor=False)` | spec 4's constructor | the storage of every served folder (decision 31); under `--read-only` it also carries spec 6's setting that writes no file |
    | `FolderConfig(storage)` | `vfs.storage.backends.local` | one for each served folder; raises `ValueError` for a storage with the owner floor on |
    | `await config.load()` | the same | before the first pass; raises `ConfigError` for a broken file |
    | `await config.finish(scan)` | the same | after the first whole pass, with its answer |
    | `config.reload` | the same | the `on_config` of spec 5's `FolderWatcher` |
    | `ConfigError` | `vfs.exceptions` | `defect`, `table`, `entry`, `line`, `column`, and a text safe to print |
    | `FOLDER_DENY_OPS` | `vfs.storage.backends.local` | the `deny_ops` of the file system of a served folder |
    | read-only | `AsyncVirtualFileSystem(storage=storage, permissions="read" if read_only else "read_write", deny_ops=FOLDER_DENY_OPS)` | how the option is switched on |

    The order at start is: build `LocalStorage` with no `exclude`, no `posture`, `owner_floor=False`, and, under `--read-only`, spec 6's setting that writes no file; build the file system; `config = FolderConfig(storage)`; `await config.load()`; `watcher = FolderWatcher(storage, on_config=config.reload)`; `scan = await watcher.start(progress=...)`; `await config.finish(scan)`; serve. Where the watcher is not yet built, `scan = await storage.scan(progress=...)` stands in its place.

### The file is a ceiling

31. **Decided 2026-12-08: a storage can be built with no owner floor, `DatabaseStorage(..., owner_floor: bool = True)`, and the storage of a served folder is always built with it false.** The owner floor is vfs's rule that a named caller may read, overwrite, edit and delete a row it owns at any level (today 18). With `owner_floor=False` the storage applies one rule to every caller and every row, in three places:
    1. A row created through the storage records no owner. The two creating paths stamp `None` where they call `owner_for` today (`writes.py:1375`, `topology.py:538`), for every caller, the system actor's declared owner included.
    2. Rights are compiled with no owner arm for any caller: `owner_floor=storage.owner_floor and not authority.is_anonymous` at `rights.py:389`. So a row that already records an owner, written before by a host, gives its owner nothing beyond its grants and the posture.
    3. The owner seeks of the trash and of a listing are given `owner=None` (`backend.py:1413`, `rights.py:724`), so no statement looks for a caller's own row.

    `owner_floor` is a keyword of `DatabaseStorage.__init__` after `posture`, kept on the engine host beside the posture (`engine.py:174-192`), and read through a read-only property `owner_floor`. `SQLiteStorage` (`sqlite.py:90`) and `PostgresStorage` (`postgres.py:99`) take it with the same default, as `tests/storage/test_named_storages.py:226-239` requires, and so does `LocalStorage` by spec 4's decision 2. `InMemoryStorage` takes a subset of the arguments today and does not take it. The setting is fixed for the life of a storage and is not stored in the database: compiled rights are cached for the life of a storage (today 18), so a setting that could change would be honoured late.

    So on a served folder the caller holds at a path exactly what the posture and its own grants give there, and by decision 29 it holds no grant: exactly what everyone holds. A file the caller wrote is closed when the file closes its path, live and in the trash. Run: `l_owner_floor_off.out`, second case, with the setting emulated by patching the three places: after `/runbooks` is set to `none`, the caller's `cat`, append, `ls`, `mv` and `rm` there fail, `cat /.vfs/trash/runbooks/new.md` fails, and `restore` answers `vfs.not_found`; the rows the caller made record no owner. Third case: a row a named caller wrote earlier, opened by a storage with the floor off, is closed to it.

    Reason for a storage setting and not a rule inside the server: the floor is judged by the storage, so a setting of the storage is the one place that holds for the `cli` tool, every verb tool, the trash view and any later surface alike. Reason for both halves, recording and honouring: honouring alone would leave owners recorded that a later storage built with the default would honour again; recording alone would leave the owners a host recorded before. Reason for `FolderConfig` refusing a storage with the floor on (decision 19): the ceiling is this spec's promise, and a served folder built without the setting would break it silently. Reason for the default `True`: every other storage keeps the access-levels page's rule as it is. What the floor gave a caller of a served folder is given to no one: a file the caller writes is reached by everyone at the posture alone, the caller included, and its `chmod` needs `contribute` like any other file. The other side, keeping the floor and saying so on the page, is under Choices to confirm.

32. **Decided 2026-12-08: a half-written file never widens access: what can widen waits for the file to hold still, and a running server never applies an empty file.**

    - **What can widen.** The part of an apply past the floor: the difference where it differs from the floor (decision 17), and every change of the exclude lines, since a line taken out brings files in (steps 2 to 4 of decision 18). The floor itself only lowers, and is written at once from every read that passes the checks.
    - **Holding still.** The file holds still when a read made `CONFIG_SETTLE_SECONDS = 2.0` seconds after another, by the clock of decision 19, gives the same bytes and the same size, `st_mtime_ns` and inode from decision 3's `fstat`. An absent file holds still when both reads find no file, so a deleted file returns to the default (decision 23) after the same wait.
    - **`reload`, and the apply inside `finish`.** It reads and checks the file. A broken file is decision 21. A file of no bytes after the byte-order mark, or of white space alone, is not applied: one `WARNING` record (decision 25), nothing written. Otherwise it computes the floor and the difference. When the file widens no path and the lines are unchanged, decision 17 runs at once. When it can widen, the floor is written at once (no statement when it is empty), the clock is awaited for `CONFIG_SETTLE_SECONDS`, and the file is read again. The same bytes: the rest of the apply runs, decision 17's difference or steps 2 to 4 of decision 18. Other bytes: the apply begins again with the new read, whose floor is written at once. A broken or empty file at the second read: the floor written stays and nothing more is done, with the record of decision 25. There is no count of rounds: each round writes only a floor, and the loop ends when the file holds still.
    - **`load`.** At start the file was not seen to change, so the wait is taken only where the file may be mid-save: when its `st_mtime_ns` is later than the wall clock, `time.time_ns()` read once, less `CONFIG_SETTLE_SECONDS`. Then `load` writes the floor, waits and reads again as above, before it sets the lines. Otherwise it sets them at once. At start an empty file is the default (decision 9), since there are no settings in force to keep.

    So a file saved in two writes, or cut short, can lower access for a moment and cannot raise it, unless it stays half-written for two seconds. Take the case `echo '[posture]' > .vfs/config.toml` and then `echo '"/" = "none"' >> .vfs/config.toml`, over a file that held `"/" = "none"`. The truncation leaves an empty file, which is not applied. The first half is a valid file that gives `/` at `read_write`, which widens, so it waits; when the second write lands inside the wait, the bytes differ and the whole file is applied, and `/` never leaves `none`. When the two commands are typed more than two seconds apart, the first saved a file that held still, and it is applied as it was saved; no rule of time can tell that from a person's intent (Left as it is). Reason for two seconds: spec 5 already gathers an editor's burst into one call 0.1 to 0.2 seconds after its last event (its decision 25), so the wait is for a program that writes in pieces with pauses between, and two seconds is ten times the burst window while still short to a person who saved a file. Reason the narrowing part never waits: closing a path is the change a person needs at once, and the tutorial's change is one (decision 17). Reason an empty file is never applied by a running server: truncation is the first step of most saves in place, and deleting the file is a clear way back to the default. The cost of the wait is under Cost; the other sides are under Choices to confirm.

33. **Decided 2026-12-08: before any posture widens, every deleted row a rule leaves out beneath it is purged, so nothing the folder leaves out can be read or restored from the trash.**

    - **When.** In step 3 of decision 18, after the pass succeeded, over the whole trash. And in decision 17 and in `finish`, whenever the difference widens a path, over the deleted rows beneath each path that widens, before the difference is written. A change that widens nothing purges nothing.
    - **How.** `FolderConfig` reads the deleted paths in pages with `deleted_paths`, calls spec 4's `left_out(folder, paths, lines, directories=...)` on each page off the event loop through `call_offloaded`, passing the paths of the page whose deleted row is a directory as `directories`, and calls `purge_deleted` with the paths `left_out` names. Every rule counts: a name of `LEFT_OUT_NAMES`, the temporary prefix, a `.gitignore` and an `exclude` line. Each page is its own transaction.
    - **Two administrative operations of `DatabaseStorage`, beside `postures` and `set_postures` and like them outside the routed surface, with no authority taken.** `ANSWERS` gains `"deleted_paths": Rows[EntryRow]` and `"purge_deleted": Rows[Change]`.

      ```python
      async def deleted_paths(self, *, under: Path = ROOT, after: Path | None = None) -> Rows[EntryRow]: ...
      async def purge_deleted(self, *, paths: Sequence[Path]) -> Rows[Change]: ...
      ```

      `deleted_paths` answers at most `DELETED_PAGE = 1_000` distinct paths that hold a deleted row, at or below `under` and after `after`, in path order, one row a path with its `path` and a `kind` that is `directory` when any deleted row there is a directory and `file` otherwise. It is one statement, `SELECT path, MAX(CASE WHEN kind = 'directory' THEN 1 ELSE 0 END) FROM vfs_entries WHERE deleted_at IS NOT NULL AND path > :after AND (path = :under OR (path >= :under || '/' AND path < :under || '0')) GROUP BY path ORDER BY path LIMIT 1000`, a range on `ix_vfs_entries_trashed_path` (today 19). The second test is the range of the paths beneath `under`, `0` being the character after `/`; with `under` at `/` it is left out. `DELETED_PAGE = 1_000` is declared in `rights.py` beside `POSTURE_PAGE`.
      `purge_deleted` removes every deleted row at each of `paths`, every generation, with its versions, chunks and edges, through `_purge` (`trash.py:774-811`) with the scope `path IN (chunk) AND deleted_at IS NOT NULL` cut by `membership_budget` and the proof `tombstone_side(entry, trashed=True)`, in one topology transaction (`backend.py:1619-1632`). A live row at a path is never touched, by the proof. The rest of a deleted set stays restorable (today 19). The answer holds one `Change` a path that held a deleted row, observed as `destroy` observes a root (`trash.py:501`). An empty `paths` answers at once with no statement. A path that is not canonical refuses the whole call with `vfs.invalid` before any statement.
    - **The invariant.** After step 4, and after every widening, no deleted row lies at a path a rule leaves out beneath a path whose posture rose. With the pass, which deletes a live row a rule leaves out (spec 4, decision 28), no row of either kind does after step 4.

    Run: `m_purge_closes_the_trash.out`. Without the purge, after the widening `local_mcp` lists `secrets`, `old.secret` and `x.secret` in `/.vfs/trash`, reads `key.md` and `old.secret` there, and restores and reads all three. With the purge of the four paths the two lines leave out, emulated with the storage's own `_purge` and a stand-in for `left_out`, `cat` of each fails, `restore /secrets` and `restore /a/old.secret` answer `vfs.not_found`, `/b/x.secret` is not restored with `/b`, and `/a/keep.md` and `/b/y.md`, which no line leaves out, are restored as before.

    The options weighed, and why this one: the pass could destroy, not delete, what is newly left out (spec 4, decision 28); that removes the rows the pass deletes, and leaves the rows already in the trash at a path the new lines leave out, such as `/a/old.secret` in the probe, deleted earlier while `/a` was `none`. A deleted row could be judged under the posture now in force; that is the tree today, and it is the leak (today 19). A path left out could stay closed while it is left out; a posture names a path and a line is a pattern, so every read would judge patterns, a cost on each of 150,000 verb calls a day. The purge is the one that leaves no state a caller can reach that both the old and the new file deny: what the old file closed stays closed until the purge, and after it nothing the new file leaves out exists to be reached. It loses only vfs's own history of a file the folder now leaves out; the file on the disk is untouched. Reason for every rule and not `exclude` alone: a `.gitignore` line with a posture taken out in the same change leaks the same way, and "what a rule leaves out of the database is not in the database" (spec 4, decision 28) then holds of the trash too. The other sides are under Choices to confirm.

## Cost

Every figure below was counted with `tests/support/statements.py`'s recorder on SQLite, and each clock time is from one run on one machine and is asserted nowhere.

- **Per verb call (150,000 a day): nothing added, and on a served folder somewhat less.** No verb reads the file, the settings or a new row. Read-only and the mask are the mount's existing in-memory checks. With the owner floor off (decision 31) no owner arm is compiled, so a caller's rights carry no owner pieces and a read issues no owner branch and no owner seek in the trash: fewer predicates, never more. The setting is one boolean read where the rights are compiled.
- **Per file write, per index visit, per batch: nothing.** A created row stamps `None` where it stamped a name; the statement is the same.
- **Per change to the file: a person's act, a few times a day.**
  - The read of the file: one open, two `fstat`, at most 65,537 bytes, on a worker thread. Memory: the bytes and one dictionary of at most about 5,400 entries.
  - The read of the stored rows: one `SELECT` for each 1,000 everyone rows, in one read transaction. 2,503 rows were 3 selects (`g_apply_end_to_end.out` case 10). Memory: one row a path any version of the file named.
  - An unchanged file: 2 recorded statements, `BEGIN` and `SELECT`, and 0 writes (`g_apply_end_to_end.out` cases 1 and 3).
  - A changed file, k rows written: 8 statements in the posture transaction, then about 12 statements and one transaction for each row's relabel: 12 + 12k statements in 2 + k transactions. Measured 24, 48, 252, 12,012 and 60,012 statements for k of 1, 3, 20, 1,000 and 5,000 (`e_chunked_statements.out` case 4). The tutorial's change is 38 recorded statements with its read (`g_apply_end_to_end.out` case 2).
  - No statement grows past a budget. The deletes are cut at `membership_budget`. The inserts are cut by the parameter budget: 3 columns a mark is 10,900 rows a statement, 6 columns a row is 5,450, at SQLAlchemy's 32,700. A file at its cap is one or two statements of each.
  - The relabel is `set_posture`'s own and is not changed: a row at `/` rewrites every entry whose level changes, at most 50,000 rows a transaction, so 200 transactions at 10,000,000 files.
  - A second read of the file when a change can widen (decision 32), and a wait of 2 seconds inside the watcher's task, during which spec 5 gathers arrivals and runs no pass (its decision 25). So a change on the disk made in those two seconds reaches the database up to 2 seconds later than it would. Paid only by a change that widens or changes the lines, a few times a day at most; a change that only closes a path waits nothing. While a program keeps rewriting the file, one read and at most one floor transaction every 2 seconds, each only lowering access.
  - The purge (decision 33), when the lines change: one `deleted_paths` page of 1,000 paths a statement over the whole trash, one `left_out` call a page on a worker thread, and one `purge_deleted` transaction a page that names any path. At the reference deployment's 450,000 standing deleted rows that is at most 450 reads, 450 calls and 450 short transactions, beside a whole pass over 10,000,000 files that the same change already runs, so it adds well under a tenth of a whole pass's statements. Memory: one page of 1,000 paths. When a posture widens without a change of lines, the same over the deleted rows beneath the paths that widen alone. A widening of `/` reads the whole trash, as a change of lines does.
  - `purge_deleted` cuts its scope by `membership_budget` and `_purge` collects and deletes in rounds of that size (`trash.py:774-811`); no statement grows with the page. A page that names a directory of 100,000 deleted files names its 100,000 paths across 100 pages, so no one transaction holds more than 1,000 paths and the rows at them.
- **Per lock.** On SQLite the posture transaction holds the one writer from its first statement to its commit: 4.8 ms for 2 postures, 6.0 ms for 20, 18.2 ms for 1,000, 69.6 ms for 5,000 (`h_who_waits.out`). Each relabel transaction then holds it in turn, the longest 9 to 105 ms over the folders tried. Behind them wait: a write, an edit, a delete, the watcher's pass and a grant. Nothing else. **No read waits**: a read, a listing, a glob, a grep, a search and `grants` returned while the transaction was open, for every kind of caller (today 15). At the peak of about 20 calls a second, one in four of them a write, 5 writes a second times 0.005 seconds is 0.025 writes waiting on average behind a 5 ms transaction. No table lock is taken. On a server engine the grant write takes the lock its profile declares, as `set_posture` does; which calls wait behind that is measured in [the label memo](../../context/research/2026-11-14-a-mint-must-prove-its-label-against-a-posture-change-committed-inside-its-window.md) and is not changed.
- **Per corpus: one whole pass when the exclude lines change.** It is spec 4's pass and its cost is spec 4's. It is the price of the order of decision 18 and is paid a few times a day at most. Spec 5's watcher runs no pass of its own after the callable (its decision 25), so a change of lines costs one walk of the folder, and a change of postures alone costs none. At start no pass is added: the first pass is the one spec 5 already runs.
- **Per lock, added.** A `purge_deleted` transaction is a topology transaction and holds SQLite's writer for its length, as a `destroy` of the same rows does; at most 1,000 paths of deleted rows a transaction. A read takes no writer lock on SQLite in WAL mode, which today 15 measured for the posture transaction; for the purge it was not run, and its length at 1,000 paths was not measured (Not checked). It runs only before a widening, a few times a day.
- **The worst file.** A file at its cap that changes every entry writes about 5,400 rows: about 65,000 statements in about 5,400 short transactions, 84 seconds for 5,000 here. Access follows the new file from the first commit; the time is the labels catching up. A hand-written file names tens of paths.

## Left as it is

- **`set_posture`, `grant`, `revoke` and the relabel.** Nothing in them changes. No verb gains an argument.
- **A posture row is not removed** (decision 12). The rows a file once named stay, restated.
- **`exclude` is not a rule of access of the live namespace.** A path newly left out is deleted through the storage's delete by spec 4's pass (its decision 28), and before any posture widens the deleted rows a rule leaves out are purged (decision 33), so nothing left out is read or restored. Between the delete and the purge the floor is in force, which is at or below both files. A caller that the old file let restore a path, and that restores it in that window, brings back a live row the next pass deletes again; it reaches nothing the old file denied. A file that must not be read while it stays in the database is closed with a posture of `none`.
- **A file saved in two commands typed more than two seconds apart is two saves.** The first is applied as it was saved, once it has held still for `CONFIG_SETTLE_SECONDS` (decision 32); no rule of time can tell a pause inside a save from a person's intent. An editor that saves by writing a new file and renaming it never shows a half. The tutorial's `cat > .vfs/config.toml` writes the file in one short write after the truncation, which is not applied on its own.
- **The owner floor of every other storage.** `owner_floor` defaults to `True`, so a storage a host builds keeps the access-levels page's rule. Only the storage of a served folder turns it off (decision 31).
- **The mount of a file system a host builds.** `--db` and the `module:name` form serve a file system as the host made it. The mask and `FolderConfig` are for a served folder alone.
- **`update_mount` can loosen the map in process** (`src/vfs/base.py:492-557`; `b_read_only.out` case 5). No tool reaches it: it is no verb, no shell program names a mount (`src/vfs/shell/programs.py:295-302`), and [spec 2](spec-2-the-verbs-are-served-as-tools-at-a-second-address.md)'s test `test_a_never_served_verb_is_an_unknown_tool_at_both_addresses` holds the tool list.

## Tests

Written before the code. Counts are statements recorded by `tests/support/statements.py:55`, rows read back from the tables, and calls of a spied function. No test reads a clock.

`tests/storage/local/test_config.py`, the grammar and the two pure functions:

- `test_the_six_levels_are_the_tree_s`: each word of `GRANT_LEVELS` is accepted as a value, and the set of accepted words equals `GRANT_LEVELS`.
- `test_a_broken_file_names_its_defect_and_its_place`, parametrized over the 31 files of `g_apply_end_to_end.out` case 6, the three that need a disk (`unreadable`, `not_a_file` for a symbolic link, a directory and a named pipe, `changing`), a file whose second exclude line does not compile, which is `bad_pattern` in `files.exclude`, entry 2, and the two nested files of `k_parser_failures.out`, arrays 2,000 deep and inline tables 1,000 deep, each `not_toml` with no line and no column: the defect, the table, the entry, and the line and column where given. CI runs it on Python 3.11, 3.12, 3.13 and 3.14, the four the project supports.
- `test_any_failure_of_the_parser_is_not_toml`: `tomllib.loads` is made to raise `RecursionError`, then `ValueError`; each gives `ConfigError` with the defect `not_toml`, no line, no column and `__cause__` `None`. And a file of one table header of 32,000 dotted keys at the cap raises `ConfigError` and nothing else on every interpreter, whatever its defect (`not_toml` where the parser recurses too deep, `unknown_key` where it parses).
- `test_the_open_refuses_a_link_by_its_errno`: an open made to raise `OSError(ELOOP)`, and `OSError(EMLINK)`, is `not_a_file`; with `O_NOFOLLOW` taken away, a link at the path is `not_a_file` by the `lstat`, and a file whose inode differs between the `lstat` and the open's `fstat` is `changing`.
- `test_an_accepted_file_gives_its_settings`, parametrized over the 12 files of case 7: empty, comments alone, an empty table, a byte-order mark, carriage returns, a trailing slash, a literal-quoted key, a decomposed name, a path to a file, a path that does not exist, the page's example, inline tables.
- `test_no_entry_for_the_root_is_read_write` and `test_no_file_is_the_default`.
- `test_an_unreadable_file_is_broken_and_never_the_default`: `os.open` is made to raise `PermissionError`; the defect is `unreadable`.
- `test_a_read_that_raced_a_write_is_taken_again`: a staged `os.fstat` moves once; the file is read twice and accepted. Moved at every read, the defect is `changing` after exactly `CONFIG_READ_TRIES`, three, reads in all.
- `test_a_file_over_the_cap_is_refused_after_one_bounded_read`: at most `CONFIG_MAX_BYTES + 1` bytes are asked of `os.read`.
- `test_the_error_text_holds_nothing_from_the_file`: for every broken file, no key, value or pattern of the file is a substring of `str(error)`, and `error.__cause__` is `None`.
- `test_the_position_is_read_on_every_interpreter`: a parser error with `lineno` and `colno`, one with the ending alone, and one with neither.
- `test_the_difference_makes_every_path_hold_the_file_s_level`: every pair of posture maps over a seven-path tree with three levels, enumerated; after the difference, `level_at` equals the file's on every path of a thirteen-path set, and a second difference is empty.
- `test_the_floor_holds_every_path_at_the_lower_of_old_and_new`: the same pairs; and the floor followed by the difference ends in the rows of the difference alone.
- `test_an_unchanged_posture_has_an_empty_difference`.

`tests/storage/database/test_postures.py`, the two operations, each parametrized `[pytest.param(None, id="sqlite"), *ENGINE_LEGS]` so that it runs on the Postgres leg:

- `test_postures_lists_every_everyone_row_in_path_order_and_no_other`: with a grant to a named principal present.
- `test_postures_reads_a_page_at_a_time`: 2,500 rows are 3 selects.
- `test_set_postures_is_one_transaction_of_a_fixed_number_of_statements`: the posture transaction is 8 statements on SQLite for 1, 3 and 20 postures, and the count for 20 equals the count for 1 on each engine.
- `test_set_postures_leaves_what_set_posture_called_once_a_path_leaves`: the rows, the labels of every entry, and what a caller with the posture alone may read and write, are equal between two storages.
- `test_set_postures_is_all_or_nothing`: a failure staged at the insert leaves every row and no mark.
- `test_a_reader_follows_the_new_rows_while_marks_are_pending`.
- `test_set_postures_refuses_a_wrong_path_or_level_before_any_statement`, and `test_an_empty_mapping_issues_no_statement`.
- `test_set_postures_never_touches_a_named_grant`: the rows whose principal is not `*` are equal before and after.
- `test_statements_stay_inside_the_budgets`: with the parameter budget lowered, 40 postures are cut into more statements and the rows are the same.
- `test_set_postures_is_judged_as_set_posture_and_answers_as_itself`: a spy on `_grant_write` and `_settled` sees the op `set_posture`; `VERB_RUNGS` has no key `set_postures`; the answer's `ops` is `("set_postures",)`.
- `test_no_read_waits_on_an_open_posture_transaction`, on the server legs: with the transaction held open, a read, a search and an edit of an existing file each return, for the system actor, a named caller and the anonymous caller. On SQLite the same test asserts the reads return and the edit lands after the commit.

`tests/storage/database/test_purge_deleted.py`, the two trash operations of decision 33, each parametrized `[pytest.param(None, id="sqlite"), *ENGINE_LEGS]`:

- `test_deleted_paths_answers_each_deleted_path_once_in_order_and_no_live_one`: a path with two deleted generations is one row; a live row is in no page; a path with a deleted directory row is `directory`.
- `test_deleted_paths_reads_a_page_at_a_time_and_keeps_to_under`: 2,500 deleted paths are 3 pages of one statement each; with `under="/a"`, no path outside `/a` and no path `/ab`.
- `test_purge_deleted_removes_every_deleted_row_at_the_paths_and_no_live_one`: every generation, its versions and chunks are gone; a live row at the same path, and every row at another path, are equal before and after.
- `test_purge_deleted_leaves_the_rest_of_a_deleted_set_restorable`: a directory deleted with two files; one file is purged; `restore` of the directory brings back the other file alone.
- `test_purge_deleted_stays_inside_the_budget`: with `membership_budget` lowered to 10, 40 paths are cut into more statements and the rows left are the same.
- `test_purge_deleted_refuses_a_wrong_path_before_any_statement`, and `test_an_empty_purge_issues_no_statement`.

`tests/storage/database/test_owner_floor.py`, decision 31, each parametrized `[pytest.param(None, id="sqlite"), *ENGINE_LEGS]`:

- `test_the_owner_floor_is_on_by_default`: a named caller's write records its name, and the caller reads it after the posture there is set to `none`, as the access-levels page says.
- `test_with_the_owner_floor_off_a_created_row_records_no_owner`: `write`, `mkdir`, `copy`, `move`, and a write by the system actor that declares an owner, each by a named caller where it can, leave `owner_id` null on every row they create.
- `test_with_the_owner_floor_off_an_owned_row_gives_its_owner_nothing_more`: a row recorded as a caller's by a storage with the default, opened by a storage with the floor off, under a posture of `none`: `read`, `write` over it, `edit`, `delete`, `chmod`, `ls` of its directory, a read of its trash path and `restore` each fail for that caller; with the posture at `read`, the read passes and the write fails.
- The keyword on `SQLiteStorage` and `PostgresStorage` is held by the existing `tests/storage/test_named_storages.py::test_a_named_storage_takes_every_argument_of_database_storage_with_its_default`, which fails until both take it.

`tests/storage/local/test_config_apply.py`, `FolderConfig` on a `LocalStorage` in `tmp_path`, built with `owner_floor=False` and spec 5's `FakeClock` (`tests/support/folder_watch.py`):

- `test_the_tutorial_s_change_refuses_a_policy_and_allows_a_runbook`: after `reload`, the tutorial's line as `local_mcp` gives exactly `bash: line 1: /policies/passwords.md: Permission denied` and exit code 1, the entry is unchanged, and the runbook line exits 0.
- `test_an_unchanged_file_writes_nothing`: a second `reload` is 2 recorded statements and 0 writes.
- `test_a_change_is_seen_as_the_old_file_or_the_new_and_nothing_between`: a listener on the engine's commit reads the everyone rows on a second connection after every commit of the apply. For a change that widens no path, the distinct row sets seen are exactly the old one and then the new one. For a change that widens one, they are the old one, the floor, and the new one, and the floor is at or below both files on every path.
- `test_an_entry_taken_out_is_restated_to_the_level_above`, and `test_a_deleted_file_gives_the_default_back`.
- `test_a_host_s_posture_is_overwritten_at_the_next_apply`: a `set_posture` by a host, and in a second case `LocalStorage(..., posture="none")` with a file that names no `/`, after which `/` is `read_write`.
- **Leak**, `test_a_broken_file_never_widens_access`, parametrized over every broken file: applied over a strict file, it records 0 statements, the rows of `vfs_grants` are equal before and after, the exclude lines are equal to those before, no pass ran, and a write by `local_mcp` at a closed path is still refused. One case is a file whose first table is valid and opens `/` and whose last line is a syntax error.
- **Leak**, `test_a_posture_replaced_by_an_exclude_line_never_shows_the_path`: the old file holds `"/secrets" = "none"`, the new one `exclude = ["secrets/"]`. With the pass held at its first stride, a read under `/secrets` by `local_mcp` is refused. After the apply, `local_mcp`'s `cat /secrets/key.md` and `cat /.vfs/trash/secrets/key.md` exit 1, `ls -R /.vfs/trash` does not list `secrets`, the `restore` verb on `/secrets` and on `/secrets/key.md` answers `vfs.not_found`, and no row of `vfs_entries`, live or deleted, lies at or below `/secrets`.
- **Leak**, `test_an_older_deleted_row_a_new_line_leaves_out_is_purged_before_the_widening`: the probe's case, `/a` at `none` with `/a/old.secret` and `/a/keep.md` deleted earlier and a directory `/b` deleted with `/b/x.secret` and `/b/y.md`; the new file leaves out `*.secret` and names no posture. A spy records `purge_deleted` before the `set_postures` that widens. After the apply, `cat /.vfs/trash/a/old.secret` exits 1 and `restore` of `/a/old.secret` answers `vfs.not_found`; `restore /b` brings back `/b/y.md` and not `/b/x.secret`; `/a/keep.md` is restored.
- **Leak**, `test_a_widening_without_a_change_of_lines_purges_beneath_the_widened_path`: a `.gitignore` leaves out `x/` while `/x` is `none` and the pass has deleted its rows; the file then drops the `/x` entry. `deleted_paths` is called with `under="/x"`, `purge_deleted` with the paths under `/x` alone, and the trash and `restore` there fail for `local_mcp`.
- `test_a_failed_purge_withholds_the_widening`: `purge_deleted` made to fail; the second `set_postures` is not called, one `ERROR` record, and the next `reload` purges and widens. The mirror case, `test_an_exclude_line_replaced_by_a_posture_never_shows_the_path`, holds the pass the same way and asserts the files come in already closed.
- `test_the_steps_run_in_order_when_the_lines_change`: for a `reload`, spies record `set_postures`, the wait, `set_exclude`, `scan`, `deleted_paths`, `purge_deleted` where a path is left out, `set_postures`, and the first mapping is the floor.
- `test_a_failed_pass_withholds_the_widening_and_the_next_reload_finishes_it`.
- `test_a_broken_file_at_start_raises_before_any_statement`: `load` raises `ConfigError`, 0 statements are recorded and `set_exclude` is not called.
- `test_load_writes_the_floor_and_sets_the_lines_and_runs_no_pass`, and `test_finish_writes_what_was_withheld_only_after_a_pass_that_succeeded`: with a failed `Scan`, `finish` writes no row and one `ERROR` record.
- `test_finish_after_a_reload_that_set_other_lines_does_nothing`: a `reload` with new lines runs while the first pass is held; `finish` with that pass's successful `Scan` records nothing, and calls no `set_postures`, no `purge_deleted` and no `scan`.
- `test_a_reload_before_finish_runs_its_own_pass`: spies count one `scan` from the `reload`, and `finish` then writes nothing more.
- `test_a_config_change_through_the_watcher_is_one_pass_when_the_lines_change_and_none_otherwise`: a `FolderWatcher` with `on_config=config.reload`, spec 5's `FakeSource` and `FakeClock` (`tests/support/folder_watch.py`), after `start` and `finish`. A config arrival whose file changes the exclude lines gives exactly one call of `storage.scan` with `paths=None`, a whole pass, between the two `set_postures`, once the fake clock has passed the wait of decision 32; a config arrival whose file changes a posture alone gives zero such calls; and in neither case does the watcher make a call with `paths=None` after the callable returns. A call over given paths, if spec 5 hands on new directories that way, is not counted.
- `test_three_changes_close_together_cost_two_applies`: with the first apply held, two more `reload` calls are made; `read_settings` is called twice in all and the last file is the one applied.
- **Leak**, `test_a_file_in_two_writes_never_opens_the_folder`: the file holds `"/" = "none"`. It is truncated and `reload` runs: nothing is written, and one `WARNING`. `[posture]` alone is written and `reload` runs: no `set_postures` call widens, and `/` is `none`. The second line is written before the fake clock is advanced by 2 seconds; after the advance the file is read again, the bytes differ, and the apply begins again. A listener reads `/` as `none` after every commit.
- `test_a_widening_change_waits_for_the_file_to_hold_still`: a file that opens `/runbooks`: the floor is written at once, no further `set_postures` before the clock is advanced by `CONFIG_SETTLE_SECONDS`, and one after, with the file read twice.
- `test_a_narrowing_change_is_applied_at_once`: the tutorial's file over the default: one `set_postures`, with the clock never advanced.
- `test_an_empty_file_on_a_running_server_keeps_the_settings`: zero bytes, a byte-order mark alone, and white space alone; 0 statements, one `WARNING`, the lines unchanged. Deleting the file then gives the default.
- `test_load_waits_only_for_a_file_saved_just_now`: the file's modification time set with `os.utime` an hour ahead makes `load` read twice across an advance of the fake clock before `set_exclude`; set to the epoch, `load` reads once and sets the lines at once. No test reads a clock.
- `test_reload_never_raises`: a storage whose `set_postures` raises; `reload` returns and one `ERROR` record is written.
- `test_one_record_an_apply_and_nothing_of_the_file_in_it`: with `caplog`, the level and the count for a broken file, a change, and no change; no key, value or pattern of the file is in any record's message, `exc_text` or arguments.
- `test_a_named_grant_survives_every_apply`: a grant to `ada` is a row, and `ada` writes, after a change, an entry taken out, a broken file, a deleted file, and under read-only.

`tests/storage/local/test_served_mount.py`, read-only and the mask, on a file system built as decision 30 says:

- **Leak**, `test_read_only_refuses_every_changing_verb_to_every_caller`: each verb of `WRITE_GATED_OPS`, read from the set so that a verb added later is covered, for `local_mcp`, the anonymous caller and the system actor; each fails, and the rows of `vfs_entries` and `vfs_grants` are equal before and after. With the file's posture at `read_write` everywhere.
- **Leak**, `test_read_only_refuses_every_changing_shell_line`: a redirection, `rm`, `mv`, `cp`, `mkdir`, `touch`, `chmod`, `sed -i`, `edit`, `grant`, `revoke`, `mkedge`; each exits non-zero and the tables are unchanged; `cat` and `grants` exit 0.
- `test_a_refused_write_reads_permission_denied`: the tutorial's line gives the page's text.
- `test_read_only_keeps_the_list_of_verbs`: `fs.capabilities()` equals the storage's, less `FOLDER_DENY_OPS`.
- `test_the_pass_and_the_apply_still_write_under_read_only`: a file added on the disk is a row after `scan`, and a changed config file changes the rows.
- **Leak**, `test_the_caller_cannot_grant_itself_past_the_posture`: without read-only, `grant /runbooks local_mcp read_write` exits 1 and writes no row; after the file lowers `/runbooks`, the caller's write there is refused.
- `test_the_mask_is_the_grant_writing_verbs`: `FOLDER_DENY_OPS == GRANT_WRITE_OPS`.
- **Leak**, `test_a_file_the_caller_wrote_closes_with_the_posture`: `local_mcp` writes `/runbooks/new.md` and makes `/runbooks/d`; the file lowers `/runbooks` to `none`; the caller's `cat`, append, `ls /runbooks`, `mv` and `rm` there each exit non-zero and the row is unchanged; after the system deletes it, `cat /.vfs/trash/runbooks/new.md` exits 1 and `restore` answers `vfs.not_found`. With the file at `read` there, `cat` exits 0 and the append exits 1.
- `test_folder_config_refuses_a_storage_with_the_owner_floor_on`: `FolderConfig(LocalStorage(folder=tmp_path))` raises `ValueError`.
- `test_a_read_only_start_writes_no_file`: a write owed by an earlier run, and a storage built for `--read-only` as decision 30 says; after `load`, the first pass and `finish`, every file of the folder and its modification time are as before, and the write is still owed. Spec 6 pins its own setting; this test pins that the start uses it.

`bad_exclude_line` is pinned by spec 4's `test_bad_exclude_line_names_the_first_line_that_does_not_compile_and_sets_nothing` (spec 4, Tests).

## Scope

In:

- `src/vfs/storage/backends/local/config.py`, new: the constants, `Settings`, `parse_settings`, `read_settings`, `posture_difference`, `posture_floor`, `FolderConfig`, `FOLDER_DENY_OPS`.
- `src/vfs/storage/backends/local/__init__.py`, made by spec 4 (its decision 34): exports `FolderConfig` and `FOLDER_DENY_OPS`.
- `src/vfs/exceptions.py`: `ConfigError` and `ConfigDefect`.
- `src/vfs/storage/backends/database/backend.py`, `rights.py`, `labels.py`: `postures`, `set_postures`, `POSTURE_PAGE` and their statements.
- `src/vfs/storage/backends/database/backend.py`, `rights.py`, `trash.py`: `deleted_paths`, `purge_deleted`, `DELETED_PAGE` and their statements (decision 33).
- `owner_floor` (decision 31): `backend.py` (the keyword, the property, and `owner=` at `:1413`), `engine.py` (kept on the host), `rights.py` (`:389` and `:724`), `writes.py:1375`, `topology.py:538`, and the keyword on `sqlite.py` and `postgres.py`.
- `src/vfs/results/__init__.py`: the four rows of `ANSWERS`.
- The six test files above.

Out:

- `bad_exclude_line` and `CONFIG_NAME`: [spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md), decisions 5 and 6, built with it.
- The option `--read-only`, the exit code of a broken file at start, what is printed, and the order of the command's start: [spec 8](spec-8-vfs-serve-is-one-command.md), from decision 30.
- Noticing a change to the file, and the first whole pass: [spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md).
- The exclude language, the pass, what a path newly left out becomes in the live namespace, `left_out` and its `directories` keyword, and `owner_floor` on `LocalStorage`'s constructor: [spec 4](spec-4-a-folder-is-read-into-a-database-beside-it.md), decisions 2, 28 and 30.
- How the storage is told to write no file under `--read-only`, and the owed writes that then stay owed: [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md), decision 28.
- A verb that removes a posture row: a spec of its own, if decision 12 is overturned.
- Whether the `cli` tool offers `grant` and `revoke` for a file system a host builds: [spec 1](spec-1-serve-answers-mcp-over-stdio-and-http-each-call-as-its-caller.md).
- Grants and memberships in the file. The file sets what everyone holds and nothing for a name.
- The docs pages. They are not edited here.

## What the docs must say

The pages are not edited by this spec. Each sentence below cannot be built as written.

1. **[The reference](../../documentation/reference/mcp-server.md), line 146.** "The server watches the file, and a saved change applies to the next call." A call that arrives before the watcher has handed the change on is judged by the old file ([study 09](research/studies/09-watching-a-folder-for-changes.md), point 10). Buildable: "The server watches the file, and a saved change applies within moments."
2. **Line 146.** "A file that does not parse, or names a level that does not exist, changes nothing: the server keeps the settings it had and logs the error." At start there are no settings it had (decision 22). Buildable: the sentence as it is, followed by "At start, a config file with an error stops the command, which says where the error is."
3. **Line 148.** "Each time the file changes, the server sets the postures it lists and removes any it no longer lists." No posture can be removed (decision 12). Buildable: "Each time the file changes, the server sets the postures it lists, and a path it no longer lists goes back to the level of the nearest folder above it that is named."
4. **Line 143, the `[posture]` row.** "A key is a path in the served folder". It does not say how a key is written, and a pattern or a misspelt table would be read by a person as working. Buildable, added: "A key is an absolute path in quotes, such as `"/runbooks"`, and is not a pattern. A table or key the server does not know is an error."
5. **Line 144, the `[files] exclude` row.** It does not say what a new line does to files already read. Buildable, added: "After a change to this list the server checks the whole folder again, and access the file widens applies when that check is done. A file the list leaves out is also removed from the trash, so it cannot be restored through the server."
6. **Line 150.** "It serves the folder with every verb that changes something turned off". The verbs stay listed and each call is refused (decision 27). Buildable: "It refuses every verb that changes something, for every caller".
7. **Line 125.** "A folder is served to one caller, `local_mcp`, a principal of kind `service` that holds no grant. So it holds exactly what everyone holds". It is true only with the mask of decision 29 and with no owner floor (decision 31): without them the caller holds a grant it made itself, and every file it wrote, past the posture. The sentence stays as it is and is made true. Buildable, added: "In a served folder the shell's `grant` and `revoke` are refused, and no file has an owner, so a file the caller wrote is closed to it when the config file closes its path."
9. **[Access levels](../../documentation/reference/access-levels.md), line 48.** "A named caller owns each file it creates. An owner may always read, overwrite, edit, and delete their own file ... including `none`." Not true in a served folder (decision 31). Buildable: "A named caller owns each file it creates, except in a served folder, where no file has an owner." And line 52, "A file written by the system, or by a caller with no name, has no owner.", becomes "A file written by the system, by a caller with no name, or in a served folder, has no owner."
10. **[The reference](../../documentation/reference/mcp-server.md), line 146**, after item 2's sentence. An empty file on a running server changes nothing, and a change that gives more access waits for the file to stop changing (decision 32). Buildable, added: "An empty config file changes nothing on a running server; delete the file to go back to the default. A change that gives more access applies once the file has stayed the same for two seconds, so a file saved in pieces never opens more than you meant."
8. **[The tutorial](../../documentation/tutorials/serve-a-folder-over-mcp.md), line 163.** "The running server picks the change up as soon as you save the file." Buildable: "The running server picks the change up within moments of the save."

The tutorial's step 6 output, lines 170 to 172, is built as written. Run: `g_apply_end_to_end.out` case 2.

Docstrings: `FolderConfig`, `ConfigError`, `postures`, `set_postures`, `deleted_paths`, `purge_deleted` and the `owner_floor` keyword of `DatabaseStorage` each carry what their decision says, with no reference to this document. `set_postures` names its cost at a root posture over a large folder and the direction, a relabel that coalesces marks.

## Not checked

- **The Postgres leg.** `postures`, `set_postures`, the purge through `_purge` and the owner floor turned off were run on SQLite alone, as a sketch outside the tree. The door lock a server profile declares, and the multi-row statements on asyncpg, were not run. The tests name the leg.
- **`owner_floor` and the purge are emulated.** `l_owner_floor_off.py` patches the three places decision 31 names in the live tree; `m_purge_closes_the_trash.py` calls the storage's private `_purge` inside its private topology runner, and judges the two exclude lines with a stand-in, since spec 4's `left_out` is not built. The length of a `purge_deleted` transaction at 1,000 paths, and whether a read waits on it, were not measured.
- **The settle of decision 32 was not run.** It needs `FolderConfig` and spec 5's fake clock, neither built. The torn-save case of the review is reasoned from decision 9 and spec 5's burst window; the test `test_a_file_in_two_writes_never_opens_the_folder` pins it.
- **`LocalStorage` does not exist.** Every probe used `SQLiteStorage`. `set_exclude`, `scan` and the four steps of decision 18 were not run end to end; the two pure functions and each posture write were.
- **Spec 8 was read only where it names this spec**, its Builds on and its decision 14; it was written while this spec was amended. Specs 5 and 6 were read only where they name the config file, the callable, the first pass and read-only.
- **The reader's cost while thousands of marks are pending** was not measured. A reader builds its in-flight regions from the pending marks; 3 and 2 pending were run, 5,000 were not.
- **A relabel chunk of 50,000 rows on SQLite** was not timed. The folders tried held 10,000 files, so the longest chunk measured rewrote about 10,000 rows.
- **macOS and Windows.** `O_NOFOLLOW` and `O_NONBLOCK` where absent, an editor's in-place save, and a network file system were not tried.
- **nginx, Prometheus and Caddy** were read as one documentation file each at the commits `sources.md` names. No code of theirs was read.
- **The test suite was not run.** No file of `src/` or `tests/` was changed.
- **Whether `/.vfs` would be refused by the storage as a posture path** was not run. Decision 6 refuses it in the file.

## Choices to confirm

1. **An entry taken out is restated, not removed** (decision 12). The other: a storage verb that deletes an everyone row, and a change to how a pending mark is read. Taken: restating, which needs no change to the rights and can be replaced later.
2. **An unknown table or key is refused** (decision 5). The other: pass it over with a warning, for a file written for a later version. Taken: refusing, which can be relaxed with no file breaking.
3. **A pattern character in a posture key is refused** (decision 6). The other: take it as a literal name. Taken: refusing, which leaves room for patterns later.
4. **The file is capped at 65,536 bytes** (decision 2). The other: no cap, or a larger one.
5. **Read-only is the permission map, and the verbs stay listed** (decisions 26 and 27). The other: mask them with `deny_ops`, which drops them from the list and answers "not declared by the storage mounted here" where the tutorial's page says "Permission denied". Taken: the map, which matches the page.
6. **A served folder masks the grant-writing verbs** (decision 29). The other: leave them served, and accept that a caller's own grant outlives a posture the file takes back. Taken: the mask, which can be lifted later.
7. **An apply overwrites a posture a host set** (decision 15). The others: keep it, or refuse the apply.
8. **A broken file at start stops the start** (decision 22). The other: serve with the stored postures and no exclude lines, and log.
9. **A change to the exclude lines runs a whole pass with the index** (decision 18). The other: `index=False` and leave the index to the next pass that brings something in.
10. **A file not applied is logged at `ERROR`** (decision 25). The other: `WARNING`.
11. **`postures` and `set_postures` are operations of `DatabaseStorage`** (decision 14). The other: private to `LocalStorage`, which would leave the Postgres leg untested and the statements outside the grant write's seam.
12. **A symbolic link at `.vfs/config.toml` is refused** (decision 3). The other: follow it.
13. **The lines are checked by spec 4's `bad_exclude_line` before step 1** (decision 18; spec 4, decision 5). The other: call `set_exclude` first and put the old lines back when the floor write fails, which is safe only while no pass can start during an apply. Taken: the check that sets nothing, which holds whoever calls.
14. **The callable runs the one whole pass a change of exclude lines needs**, and the watcher runs none after it (decision 18; spec 5, decision 25). The other: the watcher's own pass after the callable, which comes after the widening and cannot hold the order. Taken: the pass inside the callable, one walk a change of lines.
15. **A served folder's storage has no owner floor** (decision 31). The other: keep the floor, and say on the reference page that a file the caller writes stays the caller's to read, overwrite and delete after the config file closes its path, with the access-levels page as it is. Taken: no floor, which keeps the reference page's "holds exactly what everyone holds" true and makes the file a ceiling. It is not cheap to reverse for rows already written: a file written with the floor off records no owner, so turning the floor on later gives those files to no one.
16. **With the floor off, a created row records no owner, as well as no owner being honoured** (decision 31). The other: keep recording the caller's name for attribution and only not honour it. Taken: record none, because a later storage built with the default would honour a recorded owner again.
17. **Before any widening, every deleted row a rule leaves out beneath it is purged** (decision 33). The others: the pass destroys, not deletes, what is newly left out, which leaves older deleted rows at those paths open; a path left out stays closed while left out, which needs a pattern judged on every read. And within the side taken, the other: purge only what an `exclude` line leaves out, not a `.gitignore` or a name. Taken: every rule, the narrower state. The loss is vfs's history of files the folder leaves out; the files on the disk are untouched.
18. **What can widen waits for the file to hold still for two seconds, and a running server never applies an empty file** (decision 32). The others: apply every valid file at once, as first written, and accept that a save in pieces can open the folder for a moment; or a longer or shorter wait; or treat an empty file as the default, as at start. Taken: the wait for widening alone and the empty file refused, which can only delay access, never give more, and can be relaxed later with no file breaking.
19. **At start the wait is taken only for a file whose modification time is within two seconds of the wall clock** (decision 32). The other: wait at every start, which adds two seconds to each. Taken: the time test, whose failure on a clock that is far behind the file's would only add a wait.

## One line

`.vfs/config.toml` is read strictly, its posture table is made the whole stored posture in one transaction that writes only what differs and restates what the file no longer names, a broken file changes nothing and is logged without its contents, a change of exclude lines lowers access, runs a pass, purges what the folder leaves out from the trash and only then widens, a change that can widen waits for the file to hold still, the caller of a served folder owns nothing and holds no more than the file gives, and `--read-only` is the root mount's permission map beside a mask that keeps the caller from granting to itself.
