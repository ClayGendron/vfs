# A folder on the disk is read into a database beside it, its progress is reported, and a later start brings in only what changed

A draft, written on 2026-12-08 and amended the same day to answer [its review](reviews/2026-12-08-spec-4-spec-review.md); nothing is built. It was checked against `dev` at `c6a16bb4`. The probes run for the amendment are kept under [experiments/08b-folder-read-in-amended](research/studies/experiments/08b-folder-read-in-amended/), since the first folder already holds sixteen files; a bare `08b/x.out` below is a file there. It is spec 4 of [the plan](plan.md): a new storage, `LocalStorage`, serves a folder on the disk, reads it into `.vfs/storage.db`, reports its progress as it runs, and at a later start brings in only the files that are new, changed or deleted on the disk. It rests on [study 08](research/studies/08-reading-a-folder-into-an-index-and-finding-what-changed.md), whose probes and outputs are kept under [experiments/08-folder-read-in](research/studies/experiments/08-folder-read-in/), and on two findings of [study 10](research/studies/10-writing-a-change-to-a-database-and-to-a-file.md). A bare `x.out` below is a file in that experiments folder, the output of the probe `x.py` beside it. In this spec a change made through vfs lands in the database alone. Writing it to the disk is [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md), and noticing a change on the disk while the server runs is [spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md).

## The outcome wanted

A program makes `LocalStorage(folder="/home/ada/handbook")` and a file system on it, and calls `await storage.scan()`. Every file under the folder is then a row: `policies/mfa.md` on the disk is `/policies/mfa.md` in the file system, and nothing above the folder has a path. The call reports how far it is while it runs, and answers with counts.

The program stops and starts again. The second `scan()` looks at every file on the disk without opening it, reads only the files whose size, time or identity moved, and answers `3 changed, 1 new, 0 deleted`. When nothing moved it writes nothing.

Three pages state the behaviour: [The MCP Server](../../documentation/reference/mcp-server.md) under "Serving a Folder", "Indexing Progress" and "What Is Read"; [the tutorial](../../documentation/tutorials/serve-a-folder-over-mcp.md), steps 1, 2 and 5; and [the explanation](../../documentation/explanation/how-vfs-is-served-over-mcp.md) under "Why a Served Folder Is Kept in a Database". How it is seen: the tests under Tests, and the tutorial's first two steps run by hand once spec 8 lands.

## Builds on

- `SQLiteStorage` and `DatabaseStorage`, built on `dev` (`src/vfs/storage/backends/sqlite.py:43-118`, `src/vfs/storage/backends/database/backend.py:126-219`). `LocalStorage` is a subclass and changes nothing in either.
- The storage's batch `write` and `delete`, built on `dev` (`backend.py:740-814`, `:883-905`), and its two index passes, `rebuild` and `refresh` (`backend.py:1312-1318`).
- vfs's glob language and the native glob set, built on `dev` (`src/vfs/pattern_matching/glob.py:1-33`, `src/vfs/native.py:106-128`).
- Nothing waits. No other spec of the plan has to land first. Specs 5, 6, 7 and 8 wait for this one, and what they rely on is listed in decision 34.
- Three later specs use what the amendment added, each in its own text. [Spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md)'s decision 11 passes `folds_case=self._folds_case` to `to_disk_path`, opens each parent from the folder down through `FolderOpener` (decision 12 here), and its decisions 22 and 35 map `DiskNameError` to a refusal before the commit, `invalid` for `forbidden` and `exists` for `spelling_taken` (decision 10 here); its decision 20 refuses a path that `forbidden_on_disk` refuses as it refuses a left-out path. Spec 6's decision 19 stands as written: where the platform has no execute bit the pass leaves the row's bit as it is (decision 18 here). [Spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md)'s decision 22 relies on `entered_directories` yielding a directory before it lists it (decision 24 here). [Spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md)'s decision 33 closes the trash of a newly left-out path, which its review raised: it purges the deleted rows a rule leaves out before any posture widens, and calls `left_out` with the keyword `directories` (decision 30 here); the pass of decision 28 is unchanged by it.
- Two keywords of the constructor are other specs' (decision 2): `write_files`, [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md)'s decision 33, and the owner floor that `LocalStorage` turns off for every served folder, [spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md)'s decision 31.

## Terms

- **The folder**: the directory on the disk that `LocalStorage` serves. To a caller it is `/`.
- **The state directory**: `.vfs` inside the folder. It holds the database and is never read into it.
- **The record**: one row for each path of what the disk showed the last time the path was read. It is not the file's row in `vfs_entries`, which is called **the row** here.
- **The pass**: one run of `scan`, which compares the folder with the records and brings the differences into the database. A pass over the whole folder and a pass over given paths are the same code.
- **Left out**: never read, by a rule: a name, a `.gitignore` line, an `exclude` line.
- **Skipped**: would be read, and cannot be: a link, a special file, a name the namespace cannot hold, a file that cannot be opened. A skipped path is counted, and it is never taken as deleted.
- **Settled**: said of a record whose file was last modified more than two seconds before the pass that took the record began. A record that is not settled is not trusted once.
- **A stride**: one step of the pass on a worker thread, which ends when a page of records is used up or a batch is full.

## What the code does today

1. There is no storage for a folder, no walker and no ignore rules. The Rust crate depends on no `ignore`, `globset` or `walkdir` (`crates/vfs-core/Cargo.toml`). The one way to get a folder in is a how-to page that walks it with `os.walk` and reads every file on every run (`documentation/how-to/load-a-folder-of-files.md:221-227`, `:235-256`).
2. `InMemoryStorage` is the precedent for a storage that is `SQLiteStorage` with its path fixed (`src/vfs/storage/backends/memory.py:40-87`). Storages are exported from `vfs` and `vfs.storage.backends` (`src/vfs/__init__.py:58-60`, `src/vfs/storage/backends/__init__.py:15`). No storage has a file system class of its own (`src/vfs/base.py:304-353`).
3. The database file is opened lazily from two places: the storage's first call (`src/vfs/storage/backends/database/engine.py:272-294`, `backend.py:1502`), and the kernel's records, whose place is read once when the file system is made (`backend.py:231-246`, `src/vfs/storage/protocol.py:831-844`). An empty path raises `ValueError` from the constructor (`sqlite.py:93-97`).
4. A write batch is atomic and a failed batch runs no statement (`src/vfs/storage/backends/database/writes.py:1-38`). A file that already holds its entry's body is answered `unchanged` and not written (`writes.py:167-230`). A create mints no version, and a replaced body is kept as a version under the replacing authority (`src/vfs/storage/backends/database/versions.py:1-36`).
5. One bad entry refuses the whole batch, and the refusal names the path in the way. Run: a file where a directory stands and a file beneath a file both gave `vfs.wrong_kind`, and a delete naming a path the database does not hold gave `vfs.not_found` (`g_write_answers.out`, cases 3, 4 and 8).
6. A row's `content_hash` is the SHA-256 of its bytes, text or not, as 64 hexadecimal characters (`src/vfs/models/version.py:80-93`, `src/vfs/models/rows.py:425`; run, `g_write_answers.out` case 5).
7. `normalize_path` folds to NFC and strips white space around a segment (`src/vfs/paths.py:530-552`); `validate_path` refuses control and format characters, a path over 1,024 bytes and a segment over 255 (`paths.py:41-44`, `:572-594`). An `Entry` normalizes its path when built and does not say so (run, `g_write_answers.out` case 10). `/.vfs` takes no write (`paths.py:888-915`).
8. Text is UTF-8 with no NUL in the two places the tree decides it (`src/vfs/shell/host.py:634-640`, `src/vfs/storage/editing.py:55-75`), and a text entry holding a NUL is refused (`src/vfs/models/entry.py:161-168`).
9. `refresh` refuses until a full pass has run and builds no segment, edge, flag or signal data (`src/vfs/storage/backends/database/maintenance.py:160-191`, `src/vfs/storage/backends/database/indexing.py:516-529`). Neither index pass reports progress. `grep` and `search` answer correctly for a file no index pass has seen (run, `f_index_steps.out`).
10. SQLite here is one writer under a write-ahead log with a five-second busy timeout (`src/vfs/storage/backends/database/dialects.py:475-486`). While a large batch is written, another write waits, and gives up after about 20 seconds (`sqlite.py:59-64`).
11. The system actor owns nothing, and a direct storage call that names no authority acts as it (`src/vfs/authority.py:239-242`, `:263-275`, `backend.py:1344-1346`).
12. The constitution names five primitives and says a storage's representation of an entry is an implementation detail (`context/standards/constitution.md:13`, `:36`). It says a long-running operation exposes progress and cancellation where the transport allows (`constitution.md:124`), that every public operation answers an `Outcome` (`constitution.md:85`), and that a storage's extension is a new named operation (`constitution.md:113`).

## The problem

1. **A folder cannot be served.** The plan's ruling is that `vfs serve` with nothing else serves the folder it is run in. Nothing in the tree maps a folder to a namespace, decides what is read, or keeps the database beside it.
2. **Reading everything again at every start is the wrong cost.** Handing 100,000 unchanged files to the storage's own unchanged test took 47 seconds and read 676 MB, and changed nothing (`c_write_rate.out`). A client gives a server it starts a limited time to become ready. At the reference deployment's 10,000,000 files the same start would be about 80 minutes.
3. **A timestamp alone misses changes.** On a coarse clock 1,994 of 2,000 same-size rewrites left size and time as they were (study 10, section 5). A design that trusts a stat needs the answer git has.
4. **One bad file must not stop a folder.** A batch is atomic, so one name the namespace cannot hold, one file where the database has a directory, or one unreadable file would refuse 5,000 good files with it.
5. **A first read is long and silent.** At 100,000 files the write took 102 seconds and the index pass 392 (`c_write_rate.out`). The constitution requires progress for an operation of that length, and the plan rules that the read shows it.
6. **Four later specs need fixed shapes.** The watcher hands paths to a pass, the write to the disk reads and writes the record, the config file sets what is left out, and the command draws the progress. Each needs a signature that does not move.

## Decisions

### The storage

1. **Decided 2026-12-08: `LocalStorage` is a subclass of `SQLiteStorage` that fixes the database's path, in a new package `src/vfs/storage/backends/local/`.** Every verb, capability and trait is `DatabaseStorage`'s. It adds one operation, `scan`, and the state it needs. The precedent is `InMemoryStorage` (today 2). Composition was weighed: a class that holds a `SQLiteStorage` and forwards every verb would repeat the storage protocol's whole surface to change none of it. The package's modules, this spec's and those specs 5, 6 and 7 add, are listed in decision 34.

2. **Decided 2026-12-08: the constructor is keyword-only and takes `folder`, `exclude`, and every argument `SQLiteStorage` takes but `path`, each with `SQLiteStorage`'s default.**

   ```python
   class LocalStorage(SQLiteStorage):
       def __init__(
           self,
           *,
           folder: str | os.PathLike[str],
           exclude: Sequence[str] = (),
           engine_arguments: Mapping[str, Any] | None = None,
           schema: str | None = None,
           name: str = "database",
           description: str | None = None,
           trash_days: int = 90,
           replay_hours: int = 24,
           grep_wall_seconds: float = WALL_TIME_BUDGET,
           search_wall_seconds: float = WALL_TIME_BUDGET,
           glob_wall_seconds: float = WALL_TIME_BUDGET,
           embedder: EmbeddingProvider | None = None,
           native_embedding: NativeEmbeddingConfig | None = None,
           embed_concurrency: int = EMBED_CONCURRENCY,
           embed_timeout_seconds: float = EMBED_TIMEOUT_SECONDS,
           ranker: Ranker | None = None,
           renderers: RendererRegistry | None = None,
           render_limits: RenderLimits | None = None,
           posture: Posture = "read_write",
       ) -> None: ...
   ```

   The default posture is `read_write`, which is the plan's ruling for a served folder and `SQLiteStorage`'s default (`sqlite.py:90`). Keeping every other default equal lets the test that holds the named storages to `DatabaseStorage`'s arguments take `LocalStorage` as one more row (`tests/storage/test_named_storages.py:219-239`).

   **Decided 2026-12-08: two later specs change this list, each in its own landing, and each is named here as theirs.**

   - [Spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) adds `write_files: bool = True` after `posture`, its decision 33: a storage built with `False` writes, renames and removes nothing outside `.vfs` and refuses every changing verb. A served folder is built with `write_files=not read_only`.
   - [Spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md) adds `owner_floor: bool = True` to `DatabaseStorage`, its decision 31. `LocalStorage` does not take it: its constructor passes `owner_floor=False` to `SQLiteStorage.__init__`, so no `LocalStorage` has the owner floor, and no caller can build a served folder with it on. Spec 7 adds that one argument to `storage.py` when it lands, and the named-storage test's row for `LocalStorage` then drops `owner_floor` as it drops `url`.

   The constructor of a served folder is therefore `LocalStorage(folder=folder, write_files=not read_only)`, and nothing else is passed.

3. **Decided 2026-12-08: `LocalStorage` is exported from `vfs` and from `vfs.storage.backends`, and there is no `LocalFileSystem`.** A file system on a folder is `VirtualFileSystem(storage=LocalStorage(folder=...))` or its async form, as for every other storage (today 2). A class that only saved that line would be a second way to do one thing.

   **Decided 2026-12-08: `vfs.__all__` gains six names, `LocalStorage`, `FolderInUseError`, `Scan`, `ScanReport`, `ScanSkips` and `ScanProgress`, and each is placed on one reference page.** The docs gate decides this, not taste. `scripts/docs.sh check` refuses an exported name that is on no API page or on two (`scripts/docs_export.py:521-535`), a page that pulls in a name `vfs.__all__` does not export (`:529-532`), and a public signature that names a type of the package no exported name reaches (`:538-558`). Only `vfs.__all__` is read (`:114-129`, `PACKAGE = "vfs"` at `:67`). `LocalStorage.scan` names `ScanProgress` and `Scan`, `Scan.report` names `ScanReport`, and `ScanReport.skipped` names `ScanSkips`, so all four must be exported from `vfs` as the other answers are (`Maintenance` is, `src/vfs/__init__.py:98`). `FolderInUseError` is raised by the constructor a caller writes, so it is exported beside the other errors. `LocalStorage.index` names `Maintenance`, already exported. No other name of this spec is reached from `vfs.__all__`: `SkipReason`, `Mapped`, `LeftOutRule`, `FolderOpener` and the constants live in `vfs.storage.backends.local`, which `vfs` does not export, and `glob_atoms` lives in `vfs.pattern_matching.glob`. The placement is:

   | Name | Page | Section |
   |---|---|---|
   | `LocalStorage` | `documentation/reference/python-api/storage.md` | a new section, "A Folder on the Disk", after the four storages, with `from vfs import LocalStorage` and `::: vfs.LocalStorage` |
   | `Scan`, `ScanReport`, `ScanSkips`, `ScanProgress` | `documentation/reference/python-api/results.md` | a new section, "What a Read of a Folder Returns", after "What an Index Pass Returns", with one import line and one `:::` line each |
   | `FolderInUseError` | `documentation/reference/python-api/errors.md` | the import block and `::: vfs.FolderInUseError` after `::: vfs.ValidationError` |

   No docstring this spec adds marks a `:term:` the glossary does not define, so `documentation/reference/glossary.md` and `glossary.json` are not changed; a term added to them would need its two entries in alphabetical order, which is a cost with no reader asking for it.

4. **Decided 2026-12-08: the constructor resolves the folder, makes the state directory, takes the folder's lock, and makes and empties the staging directory, in that order, and raises when any of the four cannot be done.** `folder` is resolved once with `os.path.realpath`, so a folder named through a symbolic link is served at its target. The work is in the constructor because the database file is opened lazily from two places, the storage's first call and the kernel's records (today 3), and the directory and the lock must come before both. No seam exists that runs before both, and the constructor is the one point that does. A storage's constructor already raises for an argument that cannot work (`sqlite.py:93-97`). The constructor opens no database connection.

   | Condition | Raised | Message |
   |---|---|---|
   | `folder` is not an existing directory | `ValueError` | `LocalStorage folder= must name a directory, and {folder!r} is not one` |
   | `.vfs` exists and is a symbolic link or not a directory | `ValueError` | `{folder!r} holds a .vfs that is not a directory; LocalStorage keeps its database in .vfs` |
   | `.vfs` cannot be made or written | `ValueError` | `LocalStorage cannot write {folder!r}/.vfs: {reason}` |
   | an `exclude` line does not compile | `ValueError` | `LocalStorage exclude= line {line!r} is not a pattern: {defect}` |
   | another process holds the folder | `FolderInUseError` | `{folder!r} is already served by another process (pid {pid}); one process serves a folder at a time` |
   | `.vfs/tmp` exists and is a symbolic link or not a directory, or cannot be made or emptied | `ValueError` | `LocalStorage cannot use {folder!r}/.vfs/tmp: {reason}` |

   `FolderInUseError` is new in `src/vfs/exceptions.py`, a subclass of `VFSError`. It is a state of the machine and not a wrong argument, so it is not a `ValueError`. It carries two attributes beside its message: `folder: str`, the resolved folder, and `pid: int | None`, the holder's process number read from `.vfs/lock`, or `None` where it cannot be read. A caller that words its own lines reads them and never parses the message; [spec 8](spec-8-vfs-serve-is-one-command.md) does (its decision 18). Where the holder's process number cannot be read, the words in brackets are left out of the message. When a later step raises, the steps before it are undone: the lock is released, and a `.vfs` the constructor made is left in place, empty. The four steps run before `SQLiteStorage.__init__`, which is called last with the path `.vfs/storage.db`; when it raises, the lock is released before the error leaves the constructor.

   **After the lock, the constructor learns once whether the folder's file system folds case.** One `os.lstat` of the state directory spelled `.VFS`: when it succeeds and `os.path.samestat` says it is the same directory as `.vfs`, the file system folds case, and `self._folds_case` is true; any `OSError` or a different directory makes it false. The answer is kept for the life of the storage object and is read by decision 10's `to_disk_path`. A private attribute and not a public member, because only the package's own code reads it.

   The fourth step is [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md)'s staging directory, landed here so that spec 6's build does not rewrite the constructor. Where a file is staged, and that the directory is emptied at construction, are spec 6's decisions 13 and 14. After the lock is taken, `.vfs/tmp` is made with `os.mkdir` and mode `0o700` when absent, and every name in it that is not a directory is removed with `os.unlink`: one listing, which finds nothing in this spec, since nothing here stages a file. The lock comes first because it says no other process is writing there (decision 8).

5. **Decided 2026-12-08: `LocalStorage` has six public members beyond `DatabaseStorage`'s: `folder`, `exclude`, `set_exclude`, `scan`, `index` and `entered_directories`.** `folder` is a property that returns the resolved folder as `str`. `exclude` is a property that returns the present lines as a tuple. `set_exclude(lines: Sequence[str]) -> None` replaces them, raises the `ValueError` of decision 4 for a line that does not compile and then changes nothing, and takes effect at the next pass. `scan` is decision 20, `index` decision 33, and `entered_directories` decision 24. `close()` closes the storage as today and then releases the lock.

   **The check of exclude lines is also a function that sets nothing.** `bad_exclude_line(lines: Sequence[str]) -> int | None`, in `src/vfs/storage/backends/local/ignore.py`, compiles every line and answers the 1-based position of the first that does not compile, or `None` when all do. `set_exclude` and the constructor call it before they keep any line, so it is the first half of `set_exclude` under a name. [Spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md) calls it to check a config file's lines before its apply writes anything (its decision 18), which a check that also sets cannot do. It costs this spec nothing: the compile runs once either way.

### The state directory

6. **Decided 2026-12-08: the database is `.vfs/storage.db`, and the layout of the state directory is fixed.** The file name is the plan's ruling. The names are constants in `src/vfs/storage/backends/local/layout.py`.

   | Path under the folder | Constant | What it is | Written by |
   |---|---|---|---|
   | `.vfs/` | `STATE_DIRECTORY = ".vfs"` | The state directory | the constructor, `os.mkdir` with mode `0o700` |
   | `.vfs/storage.db` | `DATABASE_NAME = "storage.db"` | The SQLite database: the storage's tables, the kernel's records, and the record table of decision 21 | the storage's first call |
   | `.vfs/storage.db-wal`, `.vfs/storage.db-shm` | | SQLite's own two side files while the database is open | SQLite |
   | `.vfs/lock` | `LOCK_NAME = "lock"` | An empty-bodied file held under an operating-system lock while a `LocalStorage` is open; it holds the holder's process number as text | the constructor |
   | `.vfs/tmp/` | `STAGING_DIRECTORY = "tmp"` | Where [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) stages a file before it renames it into place; the name and its use are spec 6's decision 13, landed here | the constructor, `os.mkdir` with mode `0o700`, emptied at each construction (decision 4) |
   | `.vfs/.gitignore` | `IGNORE_NAME = ".gitignore"` | Three lines, `/storage.db*`, `/lock` and `/tmp/`, which keep the database, the lock and the staging directory out of version control | the constructor, when the file is absent; never rewritten |
   | `.vfs/config.toml` | `CONFIG_NAME = "config.toml"` | [Spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md)'s file. `LocalStorage` neither reads nor writes it. The name is the plan's ruling, and specs 5 and 7 take it from here | a person |

   The ignore file names the database, the lock and the staging directory and not `*`, so that a team can commit `config.toml`. The reference page says the state directory holds such a file. Every constant is declared `Final`.

7. **Decided 2026-12-08: the state directory is made for its owner alone.** It is created with mode `0o700`. When the constructor finds a `.vfs` that holds no `storage.db` yet, it sets the directory's mode to `0o700`. A `.vfs` that already holds a database keeps the mode its owner gave it. The reason: the database holds the body of every file, including a file whose own mode lets nobody else read it, so the database must not be more readable than the most private file. Inside a directory nobody else can enter, the modes of the files do not matter, so none is set. On a platform whose `os.chmod` cannot express this, the call is made and its result is not checked.

8. **Decided 2026-12-08: one process holds a folder at a time, and a second is refused.** The constructor opens `.vfs/lock` with `os.open(path, O_RDWR | O_CREAT | O_CLOEXEC, 0o600)` and no truncation, and takes an exclusive lock without waiting: `fcntl.flock(descriptor, LOCK_EX | LOCK_NB)` where `fcntl` exists, and `msvcrt.locking(descriptor, LK_NBLCK, 1)` on Windows. Only once the lock is taken is the file truncated with `os.ftruncate(descriptor, 0)` and its process number written. An opener that is then refused has changed nothing, so it can read the holder's number for its message. On Windows the lock is taken on one byte at offset `LOCK_OFFSET: Final = 1 << 20`, in `layout.py`, after `os.lseek(descriptor, LOCK_OFFSET, os.SEEK_SET)`, and the descriptor is moved back to 0 with `os.lseek` before the number is written. The reason: `msvcrt.locking` locks the bytes at the descriptor's position, and a byte locked on Windows cannot be read by another process, so a lock on byte 0 would hide the number from the refused opener and `FolderInUseError.pid` would always be `None` there. A process number is at most 20 digits, far below the offset, and Windows locks a byte past the end of a file. The lock is released by `msvcrt.locking(descriptor, LK_UNLCK, 1)` after a seek to the same offset. The two calls are `_try_lock(descriptor) -> bool` and `_unlock(descriptor) -> None` in `layout.py`, laid out by platform as decision 12's last paragraph says. The operating system releases the lock when the process ends, however it ends, so a crash leaves no stale lock. A second `LocalStorage` on the folder, in another process or in the same one, raises `FolderInUseError`. The plan leaves this choice open. Refusing is the side that can be reversed: a refused case can be served later, and nothing will have been built on the refusal. Two processes sharing one database would work at the level of SQLite, and would put two watchers and two writers to the disk on one folder, which specs 5 and 6 would then have to design for. The cost is real and is under Choices to confirm: two client sessions in one folder cannot each start a server.

### The mapping between the folder and the namespace

9. **Decided 2026-12-08: a path under the folder is that path under `/`, with each name folded to NFC and nothing else changed.** `handbook/policies/mfa.md` is `/policies/mfa.md`. The separator is `/` on every platform. Case is kept as the disk lists it, and no case is folded: vfs is case-sensitive, and a disk that folds case cannot hold two names that differ by case, so the mapping from a listing of the disk is one to one either way. The other direction, a vfs path to a name on the disk, is not one to one on such a disk: `lstat` of `/README.md` finds `readme.md`. Decision 10 closes it, so that a path handed to the pass in another spelling never becomes a second row. Folding to NFC follows git's `core.precomposeUnicode` (study 08, section 2): a Mac file system hands back decomposed names, and without the fold every accented name would be left out.

10. **Decided 2026-12-08: a name is mapped only when the namespace would hold it unchanged.** After the fold, the path must equal `normalize_path` of itself and must pass `validate_path`. Otherwise the path is skipped. The check comes before any `Entry` is built, because an `Entry` would rename the path without notice (today 7). The module is `src/vfs/storage/backends/local/mapping.py`:

    ```python
    class Mapped(NamedTuple):
        path: Path | None          # the vfs path, or None when the name is skipped
        skipped: SkipReason | None

    def to_vfs_path(relative: str) -> Mapped: ...
    def to_disk_path(folder: str, path: Path) -> str: ...
    ```

    `relative` is a path under the folder as the operating system spells it. The full signature of the second function is:

    ```python
    def to_disk_path(
        folder: str,
        path: Path,
        listings: dict[str, list[str]] | None = None,
        *,
        folds_case: bool = False,
        flavour: ModuleType = os.path,
    ) -> str: ...

    class DiskNameError(ValueError):
        reason: Literal["forbidden", "spelling_taken"]
        segment: str                 # the segment of the vfs path that is refused
        on_disk: str | None          # for spelling_taken, the name the disk holds
    ```

    It joins the folder and the segments of `path`, one `flavour.join` a segment. A segment that is all ASCII is taken as it is: its NFC form is itself, so by decision 9 the disk spells it the same way, and no directory is listed for it. A segment that holds a character outside ASCII and is not found under its own spelling is looked up in a listing of its parent, and the first name, in byte order, whose NFC form is the segment is taken; where none is found the joined path is returned as it is. `listings` maps a directory on the disk to its sorted names; when it is given, a directory already in it is not listed again and a directory listed is added to it. The caller owns its life: [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) keeps one for a hop (its decision 11), and writes to the path this function returns. Without the ASCII rule, each of 10,000 creates in one directory would list that directory once, since a file not yet made is never found under its own spelling.

    **Decided 2026-12-08: a segment the operating system would read as something other than one name is refused, in both directions, on every platform.** `forbidden_on_disk(segment: str, *, windows: bool = IS_WINDOWS) -> bool`, in `mapping.py`, with `IS_WINDOWS: Final = os.name == "nt"`, answers true for:

    | Platform | A segment that is refused |
    |---|---|
    | every one | empty, `.` or `..`; holding NUL or `/` |
    | Windows, in addition | holding one of `< > : " \| ? * \` or a character below U+0020 (`WINDOWS_FORBIDDEN_CHARACTERS`); ending in `.` or a space, which Windows strips when it opens a name; a reserved device name, judged on the part before the first `.` with trailing spaces removed and case ignored: `CON`, `PRN`, `AUX`, `NUL`, `CONIN$`, `CONOUT$`, and `COM` or `LPT` followed by one of `0`-`9`, `¹`, `²`, `³` (`WINDOWS_DEVICE_STEMS`) |

    `validate_path` and `normalize_path` already refuse or resolve most of the first row (today 7); the row is checked again because the function is the last step before the disk. On Linux and macOS a `\` or a `:` is an ordinary character of a name and is kept: `/a\..\..\x` is the file `a\..\..\x` inside the folder. `to_disk_path` raises `DiskNameError(reason="forbidden")` for a refused segment, and after the join it checks `flavour.commonpath([folder, result]) == folder` and raises the same error when it does not hold, so that no rule left out of the table can send a path outside. `to_vfs_path` skips a listed name that `forbidden_on_disk` refuses as `name_forbidden`, so that every row the walk makes can be mapped back to its file. A pass over given paths skips such a path as `name_forbidden`, with its warning, and makes no `lstat` (decision 30). Run with `ntpath` and with `posixpath` on Linux, the probe's own copy of the rule refused every hostile path of the review (`a\..\..\x`, `C:\Windows\win.ini`, `C:`, `\\server\share\f`, `con`, `a:stream`, `a.`, `a `, `nul.txt`) on Windows, and over 13,146 paths of one and two segments drawn from 16 hostile characters, every path it accepted stayed inside the folder and was unchanged by `normpath`, on both flavours (`08b/h2_disk_names.out`). The device names agree with Python 3.13's `ntpath.isreserved` on 133 names but `COM0` and `LPT0`, which the rule also refuses and Python does not; the stricter side is taken, since a refused name costs one file that is skipped and counted. `ntpath.isreserved` is not used because it is absent before Python 3.13.

    **Decided 2026-12-08: on a file system that folds case, a vfs path is mapped to a disk name only when the disk spells it the same way.** Where `folds_case` is true, every segment, ASCII or not, is looked up in its parent's listing through `listings`. A name equal to the segment after NFC is taken. Failing that, a name whose NFC form's `str.casefold()` equals the segment's makes `to_disk_path` raise `DiskNameError(reason="spelling_taken", on_disk=name)`. Where neither is found the joined path is returned, as for a file not yet made. A pass over given paths takes `spelling_taken` to mean that the path is not on the disk: a record at that spelling is deleted, and nothing is read under it, since the disk's own spelling is its own vfs path, which the walk or its own given path brings in. So `/README.md`, handed to a pass while the disk holds `readme.md`, becomes no second row. `casefold` folds more than NTFS's table does (`ß` and `ss`), which is the stricter side: a write is refused where the disk might have taken it, and nothing is read twice. Where `folds_case` is false, the ASCII rule above stands. The flag is learned once at construction (decision 4); a Linux directory that folds case on its own (`chattr +F`) is not seen by it and is under Left as it is.

    `flavour` is a seam for the tests: `ntpath` passed on Linux runs the Windows arithmetic with no Windows machine. The `windows` argument of `forbidden_on_disk` follows it, `flavour is ntpath`.

11. **Decided 2026-12-08: a path that cannot be read is skipped, counted by its reason, and never fails a batch.** `SkipReason` is a `Literal` of ten words, declared in `src/vfs/results/scan.py`.

    | Reason | What is skipped | Kind of the warning |
    |---|---|---|
    | `name_not_utf8` | A name whose bytes are not UTF-8. Python hands it back holding a lone surrogate (`a_stat_fields.out`) | `vfs.invalid` |
    | `name_not_canonical` | A name that `normalize_path` would change after the fold: white space at an edge of a segment | `vfs.invalid` |
    | `name_forbidden` | A name `validate_path` refuses: a control or format character, a segment over 255 bytes, a path over 1,024; or a name `forbidden_on_disk` refuses on this platform (decision 10) | `vfs.invalid` |
    | `name_collides` | The second of two names in one directory that fold to the same name. The name that is already in NFC is kept; failing that, the first in byte order | `vfs.invalid` |
    | `symlink` | A symbolic link, to a file or a directory, inside the folder or out of it, whole or dangling; on Windows also a directory junction; and a file whose open the operating system refuses as a link, or whose handle names a place outside the folder (decision 12) | `vfs.unsupported` |
    | `special_file` | A FIFO, a socket or a device. One the listing shows is never opened; one swapped in after the listing is opened without blocking, seen by `fstat`, and closed unread (decision 12) | `vfs.unsupported` |
    | `too_large` | A file larger than the engine stores as one value (decision 19) | `vfs.unsupported` |
    | `unreadable` | A file that cannot be opened or read, or a directory that cannot be listed | `vfs.unavailable` |
    | `changing` | A file whose size or modification time differs between the start and the end of its read; a file or directory gone or replaced by another kind between the listing and its open; on Windows a file whose identity at the open is not the listing's (decision 12) | `vfs.unavailable` |
    | `refused` | An entry the storage's own write refused, for instance a file where the database holds a directory made through vfs (decision 27) | the storage's own |

    A skipped directory skips everything below it. An empty directory is not skipped: it becomes a directory in the file system.

12. **Decided 2026-12-08: a symbolic link is never followed and never read, wherever it points.** The page's sentence is about a link that points out of the folder. A link that points inside is not read either, for three reasons. A link to a directory inside makes the same files appear twice, or a cycle. vfs has no kind of entry for a link, so a link to a file could only be read as a copy of its target, and spec 6 would then write through the link or replace it. And ripgrep and git do the same by default: ripgrep does not follow links (`ripgrep/crates/ignore/src/walk.rs:589-590`), and git stores a link as a link. The kind of a path is read with `lstat` semantics, `DirEntry.is_symlink()` first.

    **Decided 2026-12-08: a file or directory of the folder is opened by one routine, which never follows a link, never blocks on a special file, and checks the kind on the open descriptor, not on the listing.** A listing says what a name was, and an open by path follows what the name is at the open. Run on Linux: a file listed as regular and then swapped for a link to a file outside the folder was read through by `open(path, "rb")`, which returned the outside bytes (`08b/h1_open_routine.out`, case 0, the review's probe 2). The routine is `FolderOpener`, in a new module `src/vfs/storage/backends/local/opening.py`, and [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) uses the same routine for the checks it makes before a write.

    ```python
    class Parent(NamedTuple):
        descriptor: int | None     # the directory's open descriptor where BY_DIRECTORY, else None
        path: str                  # its path on the disk, always

    class Opened(NamedTuple):
        descriptor: int | None     # open, blocking, close-on-exec; None when refused
        status: os.stat_result | None   # os.fstat of the descriptor
        refused: SkipReason | None      # "symlink", "special_file", "changing" or "unreadable"

    class FolderOpener:
        def __init__(self, folder: str) -> None: ...
        @property
        def root(self) -> Parent: ...
        def directory(self, parent: Parent, name: str, listed: os.stat_result) -> Opened: ...
        def file(self, parent: Parent, name: str, listed: os.stat_result) -> Opened: ...
        def close(self) -> None: ...
    ```

    `BY_DIRECTORY: Final = os.open in os.supports_dir_fd and os.stat in os.supports_dir_fd and os.scandir in os.supports_fd`, true on Linux and macOS and false on Windows (`08b/h1_open_routine.out`, line 2, for Linux). `listed` is the `lstat`-semantics status the listing gave the name. Every flag is taken with `getattr(os, name, 0)`.

    | Step | Linux and macOS (`BY_DIRECTORY`) | Windows |
    |---|---|---|
    | The folder | `os.open(folder, O_RDONLY \| O_DIRECTORY \| O_NOFOLLOW \| O_CLOEXEC)`, once a pass | its path; the folder's final path is read once a pass with `os.path.realpath(folder)` |
    | A listing | `os.scandir(parent.descriptor)`; a name's status is `DirEntry.stat(follow_symlinks=False)`, which is `fstatat` relative to the descriptor | `os.scandir(parent.path)`; a name is a link when `DirEntry.is_symlink()` or `is_junction` of its status, which reads `st_reparse_tag` equal to `stat.IO_REPARSE_TAG_MOUNT_POINT`, a junction |
    | A directory to enter | `os.open(name, O_RDONLY \| O_DIRECTORY \| O_NOFOLLOW \| O_CLOEXEC, dir_fd=parent.descriptor)`, then `os.fstat`: a directory, or the descriptor is closed and the name refused | no descriptor; after its listing, `os.lstat(path)` must still be a directory that is no reparse point, with the `st_dev` and `st_ino` of `listed`, or the listing is dropped and the name refused `changing` |
    | A file to read | `os.open(name, O_RDONLY \| O_NOFOLLOW \| O_NONBLOCK \| O_CLOEXEC, dir_fd=parent.descriptor)`, then `os.fstat`: `S_ISREG`, or the descriptor is closed unread and the name refused `special_file`; then `os.set_blocking(descriptor, True)` | `os.open(path, O_RDONLY \| O_BINARY \| O_NOINHERIT)`, then `os.fstat`: `S_ISREG` and the `st_dev` and `st_ino` of `listed`, or refused `changing`; then the handle's final path, `_final_path(descriptor)`, which calls `GetFinalPathNameByHandleW` through `ctypes` on `msvcrt.get_osfhandle(descriptor)`, compared with `ntpath.normcase`, must be at or below the folder's final path, or refused `symlink` |

    An `OSError` from an open is mapped by its errno: `ELOOP` and `EMLINK`, which the BSDs and macOS give for `O_NOFOLLOW` on a link, are `symlink`; `ENOENT` and `ENOTDIR` are `changing`, a name gone or replaced since the listing (Linux answers `ENOTDIR` for a directory swapped for a link, `08b/h1_open_routine.out` case 6); `ENXIO` and `EOPNOTSUPP`, a socket, are `special_file`; any other, `EMFILE` included, is `unreadable`. A refusal skips the name by decision 11 and keeps its record and its row, so nothing that cannot be opened is taken as deleted (decision 28). For a directory, everything below it is skipped with it.

    Run on Linux against the review's swaps, the routine refused a file swapped for a link with `ELOOP` and read nothing (case 1); returned at once for a file swapped for a FIFO and refused it `special_file` (case 2); refused a socket with `ENXIO` (case 4); refused a directory swapped for a link before it was entered (case 6); read through the held descriptor a file whose directory was swapped for a link after it was entered, and read the bytes inside, not the outside file (case 7); and left the descriptor blocking for the read (case 5). On Linux and macOS the routine does not compare the identity of a file with the listing's: a regular file opened with `O_NOFOLLOW` relative to a descriptor chain that starts at the folder is a file of the folder whatever its inode, and an editor's save by rename between the listing and the open is then read, not skipped (case 3). The record takes its fields from the `fstat` of the open descriptor, as decision 23 already says. On Windows there is no `dir_fd`, no `O_NOFOLLOW` and no `O_NONBLOCK`, and an open by path follows a link or a junction. The identity check catches a file swapped for a link, since the open then reaches another file (case 8, the same sequence run on Linux), and the final path of the handle catches a directory on the way swapped for a junction, which the identity of the file alone does not. Windows has no FIFO in a folder's namespace, and a device is reached only by a reserved name, which decision 10 refuses.

    **The walk holds one descriptor for each directory on the path from the root**, opened when it is entered and closed when the walk leaves it. A path of at most 1,024 bytes has at most 512 segments, so at most 512 are held; the reference shape's depth is 6 on average with a tail to 15. Where the process's limit on open files is reached, the open fails with `EMFILE` and the directory is skipped `unreadable`, its records kept. A directory moved out of the folder after it was entered is read where it now is, through its descriptor, for the rest of its listing; its files were inside the folder when the walk entered it, and the next pass deletes their rows.

    **Decided 2026-12-08: each call that exists only on Windows sits in one function of its module, defined under `if sys.platform == "win32":`, and those definitions are the package's only lines left out of coverage for the platform.** The calls are four: `msvcrt.locking` (decision 8), the reparse tag of a junction (`os.stat_result.st_reparse_tag` against `stat.IO_REPARSE_TAG_MOUNT_POINT`), and the handle's final path (`msvcrt.get_osfhandle` and `GetFinalPathNameByHandleW` through `ctypes.windll`). None of them exists on Linux (EXECUTED, `08b/m1_platform_gate.out` line 3, for the two `stat` names). Every test workflow runs on Linux (`.github/workflows/test.yml:32`, `:53`), coverage must reach 100% with no platform rule (`pyproject.toml:193-204`), and `ty` checks for the platform it runs on (`pyproject.toml:149-157` sets none). So the module holds two blocks, and the functions are the seams the tests replace:

    | Module | Under `if sys.platform == "win32":  # pragma: no cover - runs only on Windows` | Under `else:`, run on Linux and macOS |
    |---|---|---|
    | `layout.py` | `_try_lock(descriptor) -> bool` and `_unlock(descriptor) -> None` through `msvcrt.locking` at `LOCK_OFFSET` (decision 8) | the same two through `fcntl.flock` |
    | `opening.py` | `is_junction(status: os.stat_result) -> bool`, the reparse tag test; `_final_path(descriptor: int) -> str`, the handle's final path | `is_junction` answers false, since no other platform has a junction; `_final_path` raises `NotImplementedError`, since only the column by path asks for it and a test replaces it |

    **Decided 2026-12-08: `is_junction` is public in `opening.py`, with the same guarded body in both blocks, and is not added to `vfs.__all__`.** Spec 6's walk calls it from `disk.py` (its decision 11), and a `_`-prefixed function is a module's own helper (AGENTS.md, "File organization", item 5). No line of `context/standards/how-we-code.md` or `tests/lint/` forbids importing a private name across modules; the public name is taken as the cheaper side. `_final_path` stays private: only `opening.py` calls it.

    The exclusion follows the tree's own practice: a `# pragma: no cover` with its reason after a dash, on code the test process cannot reach (`src/vfs/models/vector.py:54`, an optional extra absent; `src/vfs/native.py:28`; `src/vfs/offload.py:321`, a forked child), matched by `pyproject.toml:198`; a `raise NotImplementedError` is excluded by `pyproject.toml:202`. No other line of the package carries a platform exclusion: every other step of the Windows column, the open by path, the `fstat` identity check, the `lstat` after a listing and the comparison of final paths, is plain Python and runs on Linux with `BY_DIRECTORY` replaced by false. `IS_WINDOWS` and `EXECUTE_BIT` stay values read with `os.name`, because both of their sides run on every platform through the tests that replace them. `ty` narrows a `sys.platform` comparison: run on Linux, as CI runs it, it checks the `else:` block and not the Windows block, and the same calls unguarded are four `unresolved-attribute` errors (EXECUTED, `08b/m1_platform_gate.out` lines 12-19). Coverage over the same layout, with the tree's two exclusion lines, is 100% (lines 7-11). The cost is that no gate runs or type-checks the Windows block; it is named under Not checked and under Choices to confirm.

### What is left out

13. **Decided 2026-12-08: four things are left out of the read: the state directory, version control's own directory, reserved temporary names, and what the folder's ignore rules name.**

    - A directory or file named `.vfs` or `.git`, at any depth. `LEFT_OUT_NAMES = frozenset({".vfs", ".git"})` in `layout.py`. A `.vfs` deeper in the folder is another served folder's database, and a `.git` that is a file is a work tree's pointer.
    - A name that begins with `TEMPORARY_PREFIX = ".vfs-tmp-"`, at any depth. Nothing in this spec writes one. The prefix is reserved here for the temporary files spec 6 writes, which study 10 asks for: in `.vfs/tmp`, and beside a target on another file system (spec 6, decisions 12 and 14). What the pass and the watcher leave out because of spec 6's staging is spec 6's rule, its decision 15, and it is met by this decision's two names with nothing added.
    - A path that a `.gitignore` file in the folder leaves out (decisions 15 and 16).
    - A path that an `exclude` line leaves out (decision 17).

    Every other file is read, a file whose name begins with a dot included. The page says the command reads every file but these, and a search tool's habit of hiding dot files is not a rule of the folder.

14. **Decided 2026-12-08: a directory that is left out is not entered.** Nothing below it is listed, judged or read. This is git's rule, and it is what makes `node_modules/` cost one line of the walk.

15. **Decided 2026-12-08: `.gitignore` semantics are built on vfs's own glob language, in `src/vfs/storage/backends/local/ignore.py`, with no new dependency.** Each line is translated to a vfs glob pattern and compiled once. The translation, in order:

    1. A trailing space that is not escaped is dropped. An empty line and a line that begins with `#` are no rule.
    2. A leading `!` makes the rule one that brings a path back.
    3. A trailing `/` makes the rule match directories alone.
    4. A line that holds a `/` other than the trailing one is matched against the path from the directory of its file; any other line is matched against the name. A leading `/` is dropped after this is decided.
    5. A backslash before one of `*?[]{}` becomes a class of that one character; before any other character it is dropped.
    6. `{` and `}` are literal, each written as a class of one character.
    7. `[^...]` becomes `[!...]`. A POSIX class name inside a class becomes its ranges: `alnum`, `alpha`, `digit`, `lower`, `upper`, `xdigit`, `space`, `punct`, in ASCII.
    8. `**` that is not a whole path component reads as `*`.

    A line that still does not compile is skipped, and the pass's answer carries one warning for it, `vfs.invalid`, at the path of its file, with the line number in `data`. The reason for building this and adopting neither library tried: on a table of 75 files and 33 rules, the `ignore` crate differed from git on 3 files and the Python package `pathspec` on 1, and the translation above differed on none (`e_gitignore_parity.out`). vfs's glob language is already anchored the way a `.gitignore` line is (`glob.py:786-790`). The `ignore` crate would add six crates to the extension for a walk that takes half a second in Python.

16. **Decided 2026-12-08: the ignore files that count are the `.gitignore` files inside the folder, the root's and every nested one, and no other.** Within one file the last matching line wins. A deeper file is judged before a shallower one. An ignore file above the folder, git's `info/exclude` and git's global file are not read: nothing above the folder exists to a caller, and the other two are settings of one person's git and not of the folder. The files apply whether or not the folder is a git repository. A `.gitignore` that is a symbolic link is not read. The `.gitignore` files are themselves read into the database like any file.

    One native glob set is built for each ignore file, one group a rule, at most 64 rules a set and as many sets as the file needs (`native.py:106-128`). A directory's listing is judged in one call a set. The set needs the atoms of a pattern, which `compile_glob` hides, so `pattern_matching/glob.py` gains one public function, `glob_atoms(pattern: str) -> list[GlobAtom]`, which returns what `_program(_canonical(pattern), recursive=True)` returns today (`glob.py:793-841`).

17. **Decided 2026-12-08: `exclude` lines are a second list in the same language, and they only leave out more.** They are judged as one ignore file at the root, on their own: a path is left out when the `.gitignore` files leave it out or the `exclude` lines do. A `!` line in `exclude` brings back only what an earlier `exclude` line left out, never what a `.gitignore` left out. The page calls them "further files to leave out". Spec 7 owns the config file and hands the lines to `set_exclude`.

### Text, bytes and size

18. **Decided 2026-12-08: a file is text when the whole of it decodes as strict UTF-8 and holds no NUL byte, and bytes otherwise.** It is read in binary with no translation, so a byte-order mark and carriage returns are kept, and the SHA-256 of the bytes read is the row's `content_hash` whichever it is (today 6). A text file becomes `Entry(path=..., content=..., kind="file", executable=...)` and any other `Entry(path=..., data=..., kind="file", executable=...)`. The kind is always stated, so a name never decides it. This is the rule the tree already has (today 8), and git's and ripgrep's NUL test with the UTF-8 test added (study 08, section 7). A file in another text encoding is bytes. `executable` is the owner's execute bit, `st_mode & 0o100`, which is the one bit git compares (`git/read-cache.c:462`).

    **Decided 2026-12-08: where the file system carries no execute bit, the pass leaves the row's bit as it is.** Such a file system is decided by the platform: `EXECUTE_BIT: Final = os.name != "nt"` in `opening.py`. Where it is false, the pass writes `Entry(..., executable=None)`. An update then keeps the row's own bit, since an unstated bit is `coalesce`d with the row's (`src/vfs/storage/backends/database/writes.py:1124-1126`), and a create stores false (`writes.py:1376`, `src/vfs/models/entry.py:137`). The record's `executable` is stored false there and takes no part in decision 23's comparison, so a bit set through vfs is neither cleared nor seen as a change. This is [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md)'s decision 19, "the bit lives in the row alone", stated from the side of the pass. A FAT or NTFS volume mounted on Linux or macOS reports the bit its mount options give, and that bit is read as it is; telling such a mount apart is under Choices to confirm.

19. **Decided 2026-12-08: no size is refused by design; a file over the engine's own cap for one value is skipped before it is read.** The cap is read once a pass, when the first file has to be read, with `PRAGMA compile_options` on the storage's connection: the number after `MAX_LENGTH=`, and 1,000,000,000 when the line is absent, which is SQLite's default (`g_write_answers.out` case 11). A file whose size on the disk is over it is skipped as `too_large`, by its size, without being opened. The storage would refuse it as `vfs.unsupported` after the engine did (`src/vfs/storage/backends/database/core.py:243-246`), and by then a gigabyte would be in memory and 5,000 files refused with it. The docstring of `scan` states the profile honestly: a file is held whole in memory, twice while it is decoded, and a batch holds up to 64 MiB of bodies or one file, whichever is larger. The direction it names is a body streamed into the database in pieces, which the storage's write path does not offer today. This is the engine's cap and not a vfs ceiling.

### The operation and its record

20. **Decided 2026-12-08: the pass is one operation, `scan`, and it answers a `Scan`.**

    ```python
    async def scan(
        self,
        paths: Sequence[str] | None = None,
        *,
        index: bool = True,
        progress: Callable[[ScanProgress], None] | None = None,
    ) -> Scan: ...
    ```

    With `paths=None` it compares the whole folder. With paths it compares each named path and what is below it (decision 30). `index` is decision 33 and `progress` decision 32. It is an administrative operation beside `rebuild`, `refresh` and `close`, outside the routed surface (`backend.py:1285`): no caller reaches it through the file system, and it checks no rights. That is the constitution's rule for a storage's extension: a new named operation, never an overload (today 12). The name is `scan` and not `sync`, because in this spec nothing flows from the database to the disk, and `sync` is already a module of the package (`src/vfs/sync.py`). When spec 6 lands, a pass begins, once it holds its lock, by settling the file writes that are owed; that step is spec 6's decision 28, and spec 6 adds it to `scan.py`. This spec's pass has no such step.

21. **Decided 2026-12-08: the record is a table of `LocalStorage`'s own in the same database, `vfs_local_files`, one row a path.** It is declared in `src/vfs/storage/backends/local/records.py` as a SQLAlchemy `Table` on a `MetaData` of its own.

    | Column | Type | Meaning |
    |---|---|---|
    | `path` | the type of `vfs_entries.path`, primary key | The vfs path |
    | `kind` | `String(1)`, not null | `f` for a file, `d` for a directory |
    | `size` | `BigInteger`, null for a directory | `st_size` |
    | `mtime_ns` | `BigInteger`, null for a directory | `st_mtime_ns` |
    | `inode` | `BigInteger`, null for a directory | `st_ino` |
    | `executable` | `Boolean`, not null | The owner's execute bit; false for a directory |
    | `content_hash` | `String(64)`, null for a directory | The SHA-256 of the bytes last read, in the form of `vfs_entries.content_hash` |
    | `settled` | `Boolean`, not null | Whether the record can be trusted by its stat alone (decision 23); true for a directory |

    The `MetaData` is `LOCAL_METADATA` in `records.py`, and every table of `LocalStorage`'s own is declared on it (decision 34). On SQLite the table is made `WITHOUT ROWID`, so a row is stored in the primary key's tree and a page of records is one range read. The primary key compares bytes, which for UTF-8 is the order of code points and the order Python compares `str` in. The table is in the storage's database and not a file of its own, so that one commit can change records, and so that a copy of `storage.db` is whole. A table the storage does not define is left alone by first touch, by a write and by a full index pass (`g_write_answers.out` case 12), as the kernel's tables already are (`sqlite.py:55-58`). `SCHEMA_FORMAT_VERSION` does not move (`src/vfs/models/rows.py:143`).

    The fields are Mutagen's set, and git's without the change time, the device, the owner and the group (study 08, sections 2 and 3). The change time is left out for three reasons: three of the four tools studied keep none; git has a switch to ignore it because crawlers and backup tools move it; and it does not survive a replace by rename, which is how spec 6 writes a file (study 10, section 5). The executable bit is in the record so that a `chmod`, which moves nothing else the record holds, is seen.

22. **Decided 2026-12-08: the record is none of the constitution's five primitives, and it is first-class nowhere.** It is not a Namespace or a Mount: it names and attaches nothing. It is not an Entry: an entry is the durable state of a path in the file system, and the record is a note about another system, the disk. It is not a Candidate: no verb returns it. It is not a Revision: a revision stamps an entry's public state, and the record changes when a file is touched with its content unchanged. It is a storage's private bookkeeping about its source, of the kind the constitution calls an implementation detail (today 12), like the columns of `vfs_entries` that no entry class carries (`rows.py:86-91`). So it has no path, no verb reads it, and no answer carries it. It can be deleted at any time: the next pass reads every file and writes records; a body the storage already holds is answered `unchanged`, and a row changed through vfs that the disk does not hold is replaced by the disk's body, with vfs's body kept as a version, as decision 31 says.

23. **Decided 2026-12-08: the disk is compared with the record, never with the row, and the stat is the shortcut while the hash is the rule.** For a file on the disk that is mapped and not left out:

    | The record | The file | What the pass does | Counted as |
    |---|---|---|---|
    | none | any | reads it, writes the entry, writes the record | `new` |
    | `f`, settled, and size, `mtime_ns`, `inode` and `executable` all equal | not opened | nothing | `unchanged` |
    | `f`, not settled or a field differs | read; the hash and `executable` equal the record's | writes the record alone | `unchanged` |
    | `f`, not settled or a field differs | read; the hash or `executable` differs | writes the entry, writes the record | `changed` |
    | `d` | a file | deletes the directory with what is below it, then as for no record | `new`, and the files below as `deleted` |
    | `f` | a directory | deletes the file, then writes the directory | the file as `deleted` |

    A directory on the disk with no record is written as `Entry(path=..., kind="directory")` and recorded with kind `d`; a directory that has a record costs nothing. A directory's own time is not recorded and not compared: it moves when a name is added or removed and not when a child's content changes (`a_stat_fields.out`), so it cannot stand in for a stat of each file.

    Comparing with the record and not the row is what lets a change made through vfs stand: the file on the disk is as the record says, so the pass does nothing, and the row keeps the body vfs gave it. The stat a record holds is taken with `os.fstat` on the descriptor decision 12's routine opened, before it is read, and a second `fstat` after the read must show the same size and time, or the file is skipped as `changing` and no record is written.

    **A record is settled when its file was modified more than `RACY_WINDOW_NS = 2_000_000_000` nanoseconds before the pass's reference time.** The reference time is taken once, at the start of a pass, from the file system and not from the process's clock: `os.utime` on `.vfs/lock` and then its `st_mtime_ns`. A file modified within two seconds of that time, or after it, gets a record that is not settled, and the next pass reads and hashes it whatever its fields say. This is git's answer to the same hole, with the lock file in the place of the index file (`git/Documentation/technical/racy-git.adoc:57-125`, `git/read-cache.c:492-516`). Two seconds is FAT's step, the coarsest found (study 08, section 3). The file system's own clock is used because on a coarse clock a file's time was earlier than the process's clock in 2,000 of 2,000 cases (study 10, section 5). The function is `file_system_now(lock_path: str) -> int` in `layout.py`, and a test replaces it.

### The pass

24. **Decided 2026-12-08: a pass over the whole folder walks the disk in the byte order of the vfs path and merges the walk with the records, read a page at a time in the same order.** The walk lists a directory with `os.scandir`, maps and judges its names, sorts them, and yields each directory twice in the order: once under its own name, as the directory itself, and once under its name followed by `/`, as what is below it. That is the order of the full paths as bytes, in which `/a/b-c` comes between `/a/b` and `/a/b/x`. The records are read with `SELECT ... WHERE path > :after ORDER BY path LIMIT 10000`, `RECORD_PAGE = 10_000`. Where the two streams agree on a path, the table of decision 23 applies. A path on the disk alone is new. A record alone is decision 28. The walk lists and enters through decision 12's routine. Memory is one page of records, one batch, one descriptor for each directory on the path from the root, and the sorted listing of each of those directories. The last grows with the largest directory and not with the folder: a directory of 1,000,000 names is about 100 MB of names. The direction, named in the docstring, is a listing sorted outside memory, in the Rust crate. Run as a sketch: 100,000 files and 10,000 directories were compared in 0.6 to 0.8 seconds with 11 selects, no row changed, no file read, and 7.5 MB held (`d_later_start.out`).

    **The directories the walk enters are handed out by one public method, so that a watcher holds no rule of its own.** `def entered_directories(self, below: str = "/") -> Iterator[str]` on `LocalStorage` yields, for each directory at or below the vfs path `below` that the walk would enter (mapped, not skipped and not left out, by decisions 10, 11, 13 and 14), its path under the folder as the operating system spells it. `below` itself comes first, as the empty string when it is the root. It yields nothing when `below` is left out, is not canonical, or is not a directory on the disk.

    **Decided 2026-12-08: `entered_directories` yields a directory before it lists that directory's names.** It is a generator, and it lists a directory only when the next item is asked for after that directory was yielded. So a caller that places a watch on each directory as it receives it has placed the watch before the listing: a name made in the directory after the watch sends an event, and a name made before it is in the listing. [Spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md)'s review asked for this order (its H1), and spec 5 relies on it. A directory is yielded once it is entered by decision 12's routine, so a directory swapped for a link at its open is not yielded. A directory that is yielded and then cannot be listed is skipped `unreadable` by the pass and yields nothing below it; the caller's watch on it is harmless. The order of the whole walk is the order of decision 24, depth first, each directory before what is below it. It is the walk of this decision with no `stat` of a file, no read of a record and no write: one `os.scandir` a directory, the judgement of the ignore rules a listing, and the sorted names of the directories on one path from the root in memory. It blocks, and is called off the event loop. [Spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md) places its watches from it (its decision 22). It costs this spec nothing: the walk it reuses is the count phase's (decision 32) with the files dropped.

25. **Decided 2026-12-08: the pass runs in strides, each on one worker thread, and the event loop does the SQL.** The loop fetches a page of records and hands it to a stride through `call_offloaded` on the process's pool (`src/vfs/offload.py:134-183`). The stride advances the walk against the page: it lists, stats, reads, hashes and decodes, and builds the entries. It ends when the page is used up or the batch is full. The loop then flushes the batch if it is full, reports progress, and starts the next stride.

    **Decided 2026-12-08: a batch is full when it holds `SCAN_BATCH_FILES = 5_000` paths, or when its bodies reach `SCAN_BATCH_BYTES = 64 * 1024 * 1024`; every path the batch acts on counts, and no list outlives the batch it belongs to.** A path counts once whatever it needs: an entry to write, a record to write, a delete, a range of records to remove, or several of these. So a path whose file only needs its record rewritten counts, and a path only to be deleted counts, and a pass that writes no entry at all still flushes every 5,000 paths. Without this, a pass where every file was touched, restored from a backup, or read on a file system that hands back a new inode at each mount would hold every record of the folder until its end, about 10,000,000 at the reference shape, and commit them in one transaction holding SQLite's writer for its length; a pass over a folder whose files were deleted one by one would do the same with its deletes. The lists the pass holds, each with its bound:

    | List | Bound |
    |---|---|
    | A page of records | `RECORD_PAGE` rows |
    | A batch's entries, records, deletes and ranges | `SCAN_BATCH_FILES` paths, each with at most one of each; bodies within `SCAN_BATCH_BYTES`, or one file |
    | A batch's dropped paths after a refusal (decision 27) | the batch's paths |
    | Warnings | `SCAN_WARNINGS` |
    | The walk's descriptors and listings | the directories on one path from the root (decision 24) |
    | A pass over given paths: the sorted paths, and their records | the caller's own sequence, sorted once; records fetched and compared `SCAN_BATCH_FILES` paths at a time (decision 30) |

    A record-only batch runs no delete and no write: steps 1 and 2 of decision 26 issue no statement when they have nothing, and step 3 is the batch's one commit. One thread, because reading and hashing 100,000 files took 2.0 seconds on one thread and 17.4 on four (`b_walk_100k.out`). The docstring names the direction for a larger folder: a kernel in `crates/vfs-core` that stats, reads and hashes off the interpreter lock.

26. **Decided 2026-12-08: a batch is three steps in a fixed order, each its own commit: the deletes, the writes, the records.**

    1. `SQLiteStorage.delete(self, paths=..., cascade=True, authority=Authority.system())` for every path of the batch that is gone, was left out, or changed kind.
    2. `SQLiteStorage.write(self, entries=..., parents=True, authority=Authority.system())` for every new or changed file and every new directory.
    3. One transaction through the storage's maintenance seam (`backend.py:1551-1558`) that removes the records of the paths deleted and inserts or replaces the records of every path read in the batch.

    The pass names the inherited methods and not `self.write` and `self.delete`. In this spec the two are the same call. [Spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) overrides the changing verbs to reach the disk (its decisions 2 and 3), and the pass writes what the disk already holds, so it must reach the database alone; naming the inherited methods now means spec 6 changes no line of the pass for it. The deletes come first so that a path that changed kind is gone before its new kind is written. The records come last so that a stop between any two steps is repaired by the next pass with no journal (decision 29). The batch size is 5,000 and not the ingest contract's 10,000 because a batch holds SQLite's one writer for its length: 3.9 to 4.9 seconds at 5,000 and 7.8 to 11.0 at 10,000, with files a second no worse (`f_index_steps.out`, `c_write_rate.out`).

    Nothing grows with the batch past a declared budget. The storage's write and delete chunk by their own budgets. The record statements are multi-row and are cut with `chunked()` by the parameter budget over the table's eight columns, 4,087 rows a statement at SQLAlchemy's 32,700, so a batch of 5,000 paths writes its records in two statements and one commit, and a removal by path is cut by `membership_budget(profile, parameter_budget)` (`src/vfs/storage/backends/database/dialects.py:685-692`, `:721`). A removal of everything below a directory is one statement over a range, `path >= :below AND path < :after`, where `:below` is the directory's path and `/` and `:after` is the directory's path and `0`, the character after `/`.

27. **Decided 2026-12-08: a refused batch is sent again without the paths its refusal names, at most `SCAN_RETRIES = 8` times.** A refused batch has run no statement (today 4), so sending it again costs its plan's reads alone. For a refused write, every entry at or below a path the errors name is dropped and counted as skipped, `refused`, and the storage's error is kept as a warning. A path dropped as `refused`, and every path below it, is dropped from the batch's records too: it gets no record and keeps any record it had, so the next pass reads it again. Otherwise the record would say the disk's bytes are in, they would not be, and every later pass would count the file `unchanged` while the disk holds it. For a refused delete, a path named `vfs.not_found` is already gone from the database, and its record is removed with the rest. A refusal that names no path of the batch, or the ninth refusal, ends the pass: the answer carries the refusal as its error and the counts so far, and the next pass resumes. Eight is the bound because one refusal names every path that offends, across both shapes of `vfs.wrong_kind` and for `vfs.not_found` (`g_write_answers.out` case 13), so a second refusal of one batch means a second class of fault, and the classes are few.

28. **Decided 2026-12-08: a recorded path that is gone from the disk, or is now left out, is deleted through the storage's own delete, which keeps the deleted row.** A file is deleted by its path. A directory is deleted once, with `cascade=True`, and the records below it are removed by one range statement after one count of the file records in the range. The deleted rows stay for `trash_days`. A path gone from the disk can be restored, as after any delete. A path that is now left out is deleted and stays in the trash: a restore is refused, `invalid` with reason `left_out`, while the path is left out ([spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md), decision 20); it can be restored once the line that leaves it out is gone; and `destroy` removes it. A directory deleted this way takes with it any file made through vfs below it that the disk never held; under spec 6 no such file exists. A path that is now left out is treated as a path that is gone, so that what a rule leaves out of the database is not in the database. The plan gives spec 7 the choice of whether an `exclude` line removes what was already read; this decision is the pass's one behaviour for every rule, and it is under Choices to confirm. On a served folder, [spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md)'s purge removes the deleted rows of a left-out path before any posture widens (its decision 33), so those rows cannot be read or restored once access opens; the pass itself is unchanged by it.

    **What cannot be examined is never taken as deleted.** A directory that cannot be listed, and a path whose `lstat` fails with anything but "no such file" or "not a directory", is skipped as `unreadable`, and its records and the records below it are kept. A folder that cannot be listed at its root refuses the pass with `vfs.unavailable`, detail `the folder cannot be listed: {reason}`, and nothing is deleted.

29. **Decided 2026-12-08: a pass can stop anywhere, and the next pass repairs it.** After a stop between the write and the records, the files have no record, or an old one: the next pass reads them again, the storage answers `unchanged`, and the records are written. After a stop between the delete and the records, the next pass deletes again, is told `vfs.not_found`, and removes the records (decision 27). A cancelled `scan` raises `CancelledError` at its next await, as any call on the storage does; a stride in flight finishes on its thread and its result is dropped (`offload.py`, the third law of a hop); a write that was in flight has landed whole or not at all. The pass adds no cleanup and keeps no journal. One pass runs at a time on a storage: `scan` holds an `asyncio.Lock`, `self._pass_lock`, and a second call waits for the first. No verb waits on that lock. A private reader, `LocalStorage._pass_running() -> bool`, answers `self._pass_lock.locked()`, so that a caller can learn a pass is running without waiting for it; [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) reads it so that a verb never joins that wait (its decision 23). Nothing in this spec reads it.

30. **Decided 2026-12-08: a pass over given paths is the same comparison, limited to those paths and what is below them.** Each path is an absolute vfs path. A path that is not canonical, by decision 10's test, refuses the whole call with `vfs.invalid` before any work. The folder is then checked as a whole pass checks it: one `os.scandir` of the folder, opened and closed without reading a name, and when it fails the call is refused with `vfs.unavailable`, detail `the folder cannot be listed: {reason}`, before any path is examined, and nothing is deleted (decision 28). Without it a path under a root that is gone answers "no such file" to its `lstat` and would be deleted. The paths are sorted, and a path below another given path is dropped. They are then taken `SCAN_BATCH_FILES` at a time: the records of a slice are fetched together, cut by `membership_budget`, never one statement a path, and the slice is compared before the next is fetched. A path with a segment that `forbidden_on_disk` refuses is skipped `name_forbidden` with no `lstat` (decision 10). Each other path is resolved with `to_disk_path`, with `folds_case=self._folds_case` and one `listings` cache for the pass; a `DiskNameError` of reason `spelling_taken` means the path is not on the disk. Its parent is reached from the folder down through decision 12's routine, one `FolderOpener.directory` a distinct ancestor, the descriptors of the ancestors shared by consecutive sorted paths kept open as the walk keeps them; it is then examined with one `os.stat(name, dir_fd=parent, follow_symlinks=False)`, or with `os.lstat` of its full path where `BY_DIRECTORY` is false. The listing cache keeps the listings of the directories on the path of the current given path only, and drops a listing when the sorted paths leave its directory, so it is bounded as the walk's listings are. A file is compared by the table of decision 23. A directory on the disk, or a path whose record is a directory, is compared as a subtree by decisions 24 to 28 over its range. A path that is not on the disk and has a record is deleted; one that has neither does nothing. A path at or below a name that is left out, or that the ignore rules leave out, is treated as left out; the rules are read from the `.gitignore` files of its ancestors, each read once a pass. Spec 5 hands the paths it gathered to this form.

    **That judgement is one public function of `ignore.py`, so that the write to the disk judges a path by the same code.**

    ```python
    LeftOutRule = Literal["name", "temporary", "gitignore", "exclude"]

    def left_out(
        folder: str,
        paths: Iterable[Path],
        exclude: Sequence[str],
        *,
        directories: Collection[Path] = (),
    ) -> dict[Path, LeftOutRule]: ...
    ```

    It answers, for each path that is left out, the first rule that leaves it out, in this order: `name` for a segment in `LEFT_OUT_NAMES`, `temporary` for a segment that begins with `TEMPORARY_PREFIX`, `gitignore` for a `.gitignore` inside the folder, `exclude` for an `exclude` line. A path that is not left out is not in the answer. It reads the `.gitignore` files of the paths' ancestors, each once a call, and compiles `exclude` once a call; it blocks and is called off the event loop.

    **Decided 2026-12-08: a path in `directories` is judged as a directory whatever the disk holds.** A rule that matches directories alone, a line that ends in `/` (decision 15), then applies to it. Every ancestor of a given path is a directory. Any other path is judged as a file. `left_out` reads no kind from the disk: the caller knows it, and a path that is gone from the disk has none to read. [Spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md) passes the paths whose deleted row is a directory (its decision 33), so that a `secrets/` line still leaves out a deleted directory the disk no longer holds. [Spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) passes the changed paths whose row is a directory (its decision 20). The pass over given paths calls it once a slice, after the slice's `stat`s, with the slice's directories, whose kind it knows from those `stat`s. [Spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) calls it for the paths a changing verb changes or makes live, the live paths below a directory it restores, copies or moves among them (its decision 20). It costs this spec nothing: the judgement exists for the pass either way.

31. **Decided 2026-12-08: the first read writes as the system actor, and a re-read adds history under the same actor.** Every file of a first read is a create: the row has no owner, so the posture decides who may reach it, and no version row is made. A file that changed on the disk is an update: the row's version rises by one and the body it replaced is kept as a version row with `actor: system`, `provenance: system` and no source identity (`g_write_answers.out` cases 5 to 7). A file whose content is the same and whose executable bit moved is an update with no version row. The system actor is the one the how-to page uses for a load (`documentation/how-to/load-a-folder-of-files.md:258-272`): the files of a folder belong to the folder and to no caller. When a file was changed through vfs and then changes on the disk, the disk's body is written and vfs's body is the version kept. That is the rule only until spec 6, which owns what happens when both sides changed: its decisions 22 to 26 replace these two sentences when it lands.

### Counts, progress and the index

32. **Decided 2026-12-08: the answer holds one report of counts, and progress is a callback that receives the same counts as they grow.** The types are in `src/vfs/results/scan.py` and are exported from `vfs.results`, where `"scan": Scan` joins the map of answers (`src/vfs/results/__init__.py:109`).

    ```python
    class ScanSkips(BaseModel):        # frozen; one count for each SkipReason, each defaulting to 0
        name_not_utf8: int = 0
        ...
        refused: int = 0

    class ScanReport(BaseModel):       # frozen
        first: bool                    # no record existed when the pass began
        files: int                     # files on the disk compared: new + changed + unchanged
        directories: int               # directories on the disk compared
        new: int
        changed: int
        deleted: int                   # file records removed because the file is gone or left out
        unchanged: int
        skipped: ScanSkips
        indexed: Literal["rebuild", "refresh"] | None   # the index pass that ran, if one did

    class Scan(Outcome):
        report: ScanReport | None = None

    class ScanProgress(BaseModel):     # frozen
        phase: Literal["count", "compare", "index", "done"]
        first: bool
        files_total: int | None
        files_done: int
        new: int
        changed: int
        deleted: int
        skipped: int
    ```

    `files_done` counts every file examined, read or skipped, so on a first read it reaches `files_total`. On a later pass `files_total` is the number of files the last pass recorded, which is an estimate when files were added or removed, and a display holds the share at 100%.

    The counts say what the pass found on the disk against its records, not what the database changed: a file found new whose body the database already held is still `new`. The page's line "checked 2,032 files against .vfs/storage.db: 3 changed, 1 new, 0 deleted" is `files`, `changed`, `new` and `deleted`. `Scan` has `ops=("scan",)`, no rows and no length, and its `merge` raises `TypeError`, as `Maintenance`'s does (`src/vfs/results/maintenance.py:91-99`). Each skipped path is a warning in `errors` with its path and `data={"reason": ...}`, for the first `SCAN_WARNINGS = 100`; past that the counts alone say it, so the answer stays bounded. A warning does not fail the answer.

    A callback and not a stream, because the caller that draws the progress is one function in the same process, and a callback needs no second task and no queue. It is called on the event loop, between strides, never from the worker thread. It is called once when each phase begins, once after each stride, and once at the end with `phase="done"` and the report's counts: at most once for every 10,000 files compared or 5,000 files read, never once a file. An exception it raises ends the pass and leaves `scan` as it is; what the pass had landed stays. How often the display is redrawn, and what it looks like, is spec 8's.

    **The total is known when the compare begins.** When no record exists, the pass first counts the files it will read, with the same walk and no `stat`: 0.12 seconds for 100,000 files warm and 0.75 cold, which also warms the walk that follows (`b_walk_100k.out`). The count phase reports after every `COUNT_STRIDE = 50_000` files with `files_total=None`. When records exist, the total is the number of file records, one `SELECT count(*)`, and the folder is walked once. For a pass over given paths, `files_total` is `None`.

33. **Decided 2026-12-08: with `index=True`, a pass that brought anything in ends with one index pass: `refresh` where an index can be refreshed, `rebuild` otherwise; and a pass that brought nothing in runs `rebuild` only when no index was ever published.** The choice between the two is one public operation of `LocalStorage`, `async def index(self) -> Maintenance`, an administrative operation beside `rebuild` and `refresh`, outside the routed surface. It makes the read `refresh` itself makes first, `refresh_refusal` (`src/vfs/storage/backends/database/indexing.py:516-529`, called at `src/vfs/storage/backends/database/maintenance.py:182`). When that answers a refusal, which it does before any full pass, for an index that holds no text, and after a change of index options (today 9), `index` answers `await self.rebuild()`; when it answers none, `index` answers `await self.refresh()`. No error is interpreted and no message is read. After the last batch, when `new + changed + deleted` is above zero, the pass calls `self.index()`. [Spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md) calls it on its own cadence after passes it ran with `index=False` (its decision 17), so that it does not copy the choice. When the pass brought nothing in and records exist, it reads the published epoch once (`current_epoch`, `src/vfs/storage/backends/database/indexing.py:489`), and runs `rebuild` when there is none. That is the start after a first read that was stopped before its index pass: without it the folder would stay unindexed until a file changed. A pass that found nothing and has an index runs no index pass and issues no write. A first read of an empty folder runs none. The errors of the index pass join the answer's errors as they are, so an index pass that fails makes the answer a failure whose report still holds the counts. With `index=False` no index pass runs and the epoch is not read, and the caller runs `index()` when it chooses; spec 5 uses this to keep its own cadence. Rows a later pass wrote and did not index, because it was stopped, are indexed by the next `refresh`, and are served from the scan until then.

    One full pass at the end, and not one pass a batch, because the two cost the same, 86.6 against 84.8 seconds for 20,000 files, and the incremental pass builds no segment, edge, flag or signal data (`f_index_steps.out`, today 9). Between the read and the index a search is correct and scans what the index does not cover (today 9), so nothing a caller sees is wrong in that window. The index pass reports no count of its own, so the progress has one event, `phase="index"`, when it begins, and the next event is `done`.

### Seams

34. **Decided 2026-12-08: these are the names, signatures and stored shapes the later specs rely on.**

    | Relied on by | Shape | Decision |
    |---|---|---|
    | 5, 6, 7, 8 | `LocalStorage(folder=..., exclude=(), ...)`, with spec 6's `write_files` and no `owner_floor` keyword; `.folder`; `FolderInUseError` and its `folder` and `pid` | 2, 4, 5, 8 |
    | 5, 6, 7 | The layout of `.vfs/`: `STATE_DIRECTORY`, `DATABASE_NAME`, `LOCK_NAME`, `STAGING_DIRECTORY`, `IGNORE_NAME` and its three lines, `CONFIG_NAME` | 6 |
    | 6 | `.vfs/tmp` made with mode `0o700` and emptied by the constructor after the lock is taken | 4 |
    | 5, 6 | `LEFT_OUT_NAMES`, `TEMPORARY_PREFIX` | 13 |
    | 5, 6 | `to_vfs_path(relative) -> Mapped`, `to_disk_path(folder, path, listings=None, *, folds_case=False, flavour=os.path) -> str`, `DiskNameError`, `forbidden_on_disk(segment, *, windows=IS_WINDOWS) -> bool`, `SkipReason` | 10, 11 |
    | 6 | `self._folds_case`, learned once by the constructor | 4, 10 |
    | 6 | `FolderOpener`, `Parent`, `Opened`, `BY_DIRECTORY`: the one routine that opens a file or directory of the folder, and its errno mapping; `is_junction(status: os.stat_result) -> bool`, the junction test of a listed status | 12 |
    | 6 | `EXECUTE_BIT`; where it is false the pass states no bit and the record's bit is not compared | 18 |
    | 6, 7 | `left_out(folder, paths, exclude, *, directories=()) -> dict[Path, LeftOutRule]` and `LeftOutRule` | 30 |
    | 7 | `set_exclude(lines)`, `exclude`, `bad_exclude_line(lines) -> int \| None`; what a newly left-out path becomes, whose deleted rows spec 7's purge removes before a widening | 5, 17, 28 |
    | 6 | The table `vfs_local_files` and its eight columns; `LOCAL_METADATA`; "settled"; `file_system_now` | 21, 23 |
    | 6 | The table `vfs_local_pending`, made with the record table by `_ensure_tables()`, with spec 6's two columns | 34 |
    | 5, 6, 7, 8 | `scan(paths=None, *, index=True, progress=None) -> Scan`; a pass over paths refuses `vfs.unavailable` when the folder cannot be listed | 20, 28, 30 |
    | 6 | The pass writes through `SQLiteStorage.write(self, ...)` and `SQLiteStorage.delete(self, ...)` | 26 |
    | 6 | `self._pass_lock` and `_pass_running() -> bool` | 29 |
    | 8 | `Scan`, `ScanReport`, `ScanSkips`, `ScanProgress` and when each event comes | 32 |
    | 5, 8 | Which index pass ends a pass, `index=False`, and `index() -> Maintenance` | 33 |
    | 5 | `entered_directories(below="/") -> Iterator[str]`, which yields a directory before it lists it | 24 |

    Each row a later spec relies on is built and tested here, so that no later spec rewrites code this spec lands. Two behaviours are the later specs' own and are not built here: the step that settles owed disk writes at the start of a pass (spec 6, decision 28, which edits `scan.py`), and the rule for a file changed through vfs and on the disk (spec 6, decisions 22 to 26, which replace the last two sentences of decision 31).

    **The tables.** The statements of the record table are made in `records.py` and run through two seams the storage already has: a read through `_rows` and a commit through `_execute_maintenance` (`backend.py:1511-1524`, `:1551-1558`). The tables are made by one private method, `LocalStorage._ensure_tables() -> None`: when a flag on the storage object says it has not yet run, one read of the schema, then `CREATE TABLE` for every table of `LOCAL_METADATA` that is absent, in one commit, and the flag is set. The first pass calls `self.first_touch()` (`backend.py:1288`) and then `_ensure_tables()`, so that the database's own settings and tables are made before any table of `LOCAL_METADATA`. [Spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md) calls it from the first changing call too (its decision 2). `LOCAL_METADATA` holds two tables: `vfs_local_files` (decision 21) and `vfs_local_pending`, the mark table whose shape is spec 6's decision 5, declared here in `src/vfs/storage/backends/local/pending.py` with the constant `PENDING_TABLE = "vfs_local_pending"` so that it is made from the first pass. Its shape, as spec 6's decision 5 states it: two columns, `path`, the type of `vfs_entries.path`, primary key, and `source`, the same type, null; `WITHOUT ROWID` on SQLite. A change of that shape in spec 6 is a change of this declaration, named in spec 6's Scope. Nothing in this spec reads or writes it; its statements are spec 6's. A later build that changes the record's columns gives the table a new name and drops the old one; the pass after it reads every file once and writes records alone.

    **The package.** `src/vfs/storage/backends/local/` holds every module of a served folder. Each file is made by one spec, and a later spec that edits a file names it under its own Scope.

    | Module | Made by | What it holds |
    |---|---|---|
    | `__init__.py` | 4 | The package's exports: `LocalStorage`; spec 5 adds `FolderWatcher`, spec 7 `FolderConfig` and `FOLDER_DENY_OPS` |
    | `storage.py` | 4 | `LocalStorage`; spec 6 adds the verb overrides and `write_files` (its decisions 32 and 33); spec 7 adds `owner_floor=False` to the call of `SQLiteStorage.__init__` (its decision 31) |
    | `layout.py` | 4 | The constants of decision 6, the lock with `LOCK_OFFSET`, `_try_lock` and `_unlock` (decisions 8 and 12), `file_system_now` |
    | `mapping.py` | 4 | `Mapped`, `to_vfs_path`, `to_disk_path`, `DiskNameError`, `forbidden_on_disk`, `IS_WINDOWS`, `WINDOWS_FORBIDDEN_CHARACTERS`, `WINDOWS_DEVICE_STEMS` |
    | `opening.py` | 4 | `FolderOpener`, `Parent`, `Opened`, `BY_DIRECTORY`, `EXECUTE_BIT`, `is_junction`, `_final_path` (decisions 12 and 18) |
    | `ignore.py` | 4 | The translation of decision 15, `bad_exclude_line`, `left_out`, `LeftOutRule` |
    | `records.py` | 4 | `LOCAL_METADATA`, the record table and its statements; spec 6 adds the statement that moves a range of records (its decision 21) |
    | `pending.py` | 4 | The mark table's declaration and `PENDING_TABLE`; spec 6 adds its statements (its decision 5) |
    | `walk.py` | 4 | The ordered walk, the count, and `entered_directories`' walk |
    | `scan.py` | 4 | The strides, the batches and their constants; spec 6 adds the opening settle (its decision 28) |
    | `disk.py`, `settle.py` | 6 | The file work and settle (its decisions 9 to 12 and 32) |
    | `watch.py`, `watch_source.py` | 5 | The watcher and its sources (its decisions 1, 7, 8 and 13) |
    | `config.py` | 7 | The config file and its apply (its decision 1) |

## Cost

The pass rides on no multiplier of the reference deployment's table as it stands: it runs once a start, and under spec 5 once for each path changed on the disk, which is the per-file-write multiplier at most. It adds nothing to a verb call, to an index visit or to a write made through vfs. Each figure below is one run on the machine study 08 names, and a figure for a larger folder is that run scaled in proportion, which is an estimate and is said to be.

**What each step costs.**

| Step | Count | Bound |
|---|---|---|
| List a directory | one `scandir` a directory, two on a first read | the directory's names, sorted, in memory |
| Enter a directory | one `os.open` with `O_DIRECTORY \| O_NOFOLLOW`, one `fstat` and one `close` a directory entered (decision 12); on Windows one `lstat` after its listing | one descriptor a directory on the path from the root |
| Stat a file | one `lstat` a file on the disk | none held |
| Read and hash | one open with `O_NOFOLLOW \| O_NONBLOCK`, two `fstat` and one read a file that is new, not settled, or whose stat moved; on Windows one final-path call more | 64 MiB of bodies or one file |
| Judge ignore rules | one native call a directory listing for each ignore file above it | 64 rules a set |
| Read records | one select for every 10,000 records | 10,000 rows in memory |
| Write a batch | about 100 statements whatever the batch holds: 31 for 3 files, 86 to 116 for 10,000; none when the batch holds no entry and no delete | 5,000 paths, whatever each needs; the storage's own chunks |
| Write records | one commit a batch; a statement for every 4,087 rows, so two for a full batch | 32,700 parameters |
| Fixed, once a construction | one `mkdir` of `.vfs/tmp` and one listing of it, which is empty in this spec | none held |
| Fixed, once a pass over given paths | one `os.scandir` of the folder opened and closed with no name read (decision 30); one read of each ancestor's `.gitignore`; one directory open a distinct ancestor; on a disk that folds case, one listing a distinct parent | the listings and descriptors on one path from the root |
| Fixed, once a construction, the case test | one `lstat` of `.VFS` | none held |
| Fixed, once a pass | three reads: the schema, the count of records, and the index's published epoch when nothing was brought in; when a file is read, the engine's cap, and when something was brought in, the read that chooses the index pass, up to three selects | |

**Three sizes.**

| | 3 files (the tutorial) | 100,000 files, 10,000 directories, 676 MB | 10,000,000 files, 1,000,000 directories (the reference shape) |
|---|---|---|---|
| First read: count | under a millisecond | 0.12 s warm, 0.75 s cold | 12 to 75 s, estimated |
| First read: write batches | 1 batch, 31 statements, 0.04 s | 110,000 paths / 5,000 = 22 batches, about 2,200 statements, 83 to 102 s at 979 to 1,200 files a second | 11,000,000 / 5,000 = 2,200 batches, about 220,000 statements, about 2.8 hours at 1,000 files a second, estimated for files of the median size |
| First read: record statements | 1 | 2 a batch, 44 in 22 commits | 2 a batch, 4,400 in 2,200 commits |
| First read: directories entered by the routine | 1 open, 1 `fstat` | 10,000 of each | 1,000,000 of each |
| First read: the full index pass | 113 statements, 0.2 s | 10,426 statements, 392 s at 255 files a second | about 10.9 hours at 255 files a second, estimated |
| Record table | under a page | 14.6 MB, 133 bytes a record | 11,000,000 × 133 = 1.46 GB |
| Database | 2.2 MB | 2.2 GB, 3.3 times the bodies | 3.3 times the bodies, estimated |
| Later start, nothing changed | 3 `lstat`, 1 + 3 selects, no write | 100,000 `lstat`, 11 + 3 selects, no write, 0.6 to 0.8 s warm, 2.3 s cold, 7.5 MB | 10,000,000 `lstat`, 1,100 + 3 selects, no write, 60 to 80 s warm and about 230 s cold, estimated |
| Later start, 0.5% changed | | 500 reads, 1 batch of about 100 statements, 1 record statement, one `refresh` | 50,000 reads, 10 batches, 20 record statements, one `refresh` |
| Later start, every file with a new inode and the same bytes | 3 reads, 1 record statement | 100,000 reads, 20 batches of records alone, 40 record statements in 20 commits, no `write`, 9.8 s cold for the reads; each commit held the writer 5 to 11 ms in a run of the record statements alone (`08b/h4_record_batch.out`) | 10,000,000 reads, 2,000 commits, 4,000 record statements, about 16 minutes cold for the reads, estimated; the writer is held about 10 ms at a time |

- **The arithmetic of the first read at 100,000 files.** 100,000 files and 10,000 directories are 110,000 paths; 110,000 / 5,000 = 22 batches. 22 × about 100 = 2,200 write statements. Each full batch's 5,000 records are 2 statements, since 5,000 > 4,087: 44 in all, in 22 commits. The 3-file and 0.5% cases hold under 4,087 records a batch, so 1 statement a batch. The write is 91 of the 102 seconds, and the index pass 392 of the 494: the disk is 1.3 seconds of it (`c_write_rate.out`).
- **The first read is bounded by the storage's write path and the index pass, which this spec does not change.** At the reference shape they come to about 14 hours on this machine. A folder of that size is not what `vfs serve` in a folder is for, and nothing here caps it: the pass is bounded in memory at every size, it can be stopped and resumed, and what it has read is served while it runs.
- **A later start cannot cost less than one `lstat` a file** without the operating system's help, which is what git's fsmonitor is (study 08, section 2) and what spec 5 owns.
- **Per lock.** The pass holds SQLite's one writer for one batch at a time: at most 5,000 files, measured at 3.9 to 4.9 seconds, for a batch of records alone 5 to 11 ms (`08b/h4_record_batch.out`), and for a pass over a handful of changed paths a few milliseconds. A read never waits on it: the database is in write-ahead mode (today 10). A write through vfs that arrives during a batch waits for it, inside the storage's five-second busy timeout and its four tries. No lock is held across a stride, a read of the disk, or a progress callback. The pass's own `asyncio.Lock` is waited on by another pass and by nothing else. The folder's lock is taken once and waited on by nobody: a second process is refused at once.
- **Memory.** One page of records, 10,000 rows. One batch: 5,000 paths with at most an entry, a record and a delete each, up to 64 MiB of bodies, twice while a body is decoded, or one file of up to the engine's cap. At most 100 warnings. One descriptor and one sorted listing for each directory on the path of the walk from the root. None of these grows with the folder, but the listings grow with the largest directory: the reference shape's tail reaches thousands of names, and a directory of 1,000,000 names is about 100 MB. The direction is a listing sorted outside memory in the Rust crate (decision 24). A pass over given paths also holds the caller's paths, sorted once; spec 5 hands at most 10,000.
- **Re-reads the stat cannot avoid.** A file touched with its content unchanged is read once and writes its record. A file modified within two seconds of a pass is read again at the next. A file dated in the future is read at every pass until its date passes. A file system that hands back a different inode at each mount makes every start read every file and write records alone: 9.8 seconds cold for 100,000 files (`b_walk_100k.out`), and no row changes. Those records are committed 5,000 at a time (decision 25), so the pass holds none of them past its batch.
- **The ignore rules.** Judging 100,000 paths against 28 rules as one native set took 0.30 seconds (`e_gitignore_parity.out`). In a walk the call is made once a directory listing.
- **The seams for later specs.** `index`, `entered_directories`, `left_out`, `bad_exclude_line`, `_pass_running` and the listing cache of `to_disk_path` add no statement and no file read to a pass; each is code a pass runs anyway, under a name. The mark table adds one `CREATE TABLE` to the first pass's one commit of tables, and one page of an empty table to the database. `FolderOpener` adds one `open`, one `fstat` and one `close` a directory entered, 1,000,000 at the reference shape once a pass, beside the `scandir` each of those directories already costs; spec 6's use of it is costed there. `forbidden_on_disk` is a scan of a segment's characters, run once a name the walk maps. `entered_directories` over the reference shape is the count phase's walk: one `scandir` for each of 1,000,000 directories, 12 to 75 seconds by decision 32's figure, run by spec 5 at its start and after a loss of events, never once a call.

## Left as it is

- `SQLiteStorage`, `DatabaseStorage`, the storage protocol and every verb. `LocalStorage` overrides none of them in this spec.
- The by-hand load in `documentation/how-to/load-a-folder-of-files.md`. It still works, for a database that is not beside its folder.
- The index passes and their lack of progress. A count inside `rebuild` belongs to the maintenance pipeline and is a spec of its own.
- A search with no embedder still carries its one warning that the lexical leg alone answered (`f_index_steps.out`). `LocalStorage` takes `embedder` and defaults to none, as `SQLiteStorage` does.
- A version made by the pass carries no source identity. Telling a change made on the disk from another system write would need the authority to carry one, and nothing here adds it.
- A folder that cannot be written cannot be served, because the database is beside it. The constructor refuses it (decision 4).
- A directory whose file system was unmounted reads as an empty directory, and the files below it are deleted from the database. The deleted rows are kept, and a later pass creates the files again when the directory is back.
- A schedule for the full index pass. After the first, `index()` runs `rebuild` only where `refresh` would be refused, so a folder served for a long time gains no segment, edge, flag or signal data for what changed. The daily full rebuild of AGENTS.md's reference table is a spec of its own, as spec 5 also states.
- A Linux directory that folds case on its own, made with `chattr +F` on ext4 or f2fs. The constructor's test of `.VFS` sees the folder's root alone, so below such a directory a given path in another spelling is found by its `stat` and can become a second row. Telling it apart needs a test a directory, `FS_IOC_GETFLAGS` through `fcntl.ioctl`, which nothing here pays for.
- A rename of a directory out of the folder while the walk is inside it: its remaining files are read through the descriptor where they now are (decision 12), and the next pass deletes them.
- Postgres. The plan's ruling is that the database is `.vfs/storage.db`, a SQLite file beside the folder. The record's statements are written in SQLAlchemy Core and cut by the profile's budgets, so nothing in them is SQLite's alone but `WITHOUT ROWID` and the read of the engine's cap.

## Tests

Every test is written and seen failing before the code it pins. Each folder is made under `tmp_path`. Statements are counted with `recorded(storage)` (`tests/support/statements.py:55`), and calls with a spy on the function named. No test reads a clock: a file's time is set with `os.utime`, and the reference time by replacing `file_system_now`.

`tests/storage/local/test_layout.py`:

- `test_a_folder_gets_a_state_directory_with_a_lock_and_an_ignore_file`: after construction `.vfs/` exists with mode `0o700`, `lock`, `tmp` and `.gitignore` are in it, `tmp` has mode `0o700`, the ignore file holds the three lines, and no `storage.db` exists yet.
- `test_the_staging_directory_is_emptied_at_construction`: a file left in `.vfs/tmp` is gone after a new construction, and a directory there is left.
- `test_a_staging_directory_that_is_a_symbolic_link_is_refused`: `ValueError`, and the lock is released.
- `test_the_layout_constants_are_the_decided_names`: the six constants of decision 6, `CONFIG_NAME` among them.
- `test_the_database_is_made_at_the_first_call_in_the_state_directory`.
- `test_an_ignore_file_already_there_is_left_as_it_is`.
- `test_a_state_directory_that_holds_a_database_keeps_its_mode`.
- `test_a_folder_that_does_not_exist_is_refused_and_nothing_is_made`: `ValueError`, and no engine is built.
- `test_a_folder_that_is_a_file_is_refused`.
- `test_a_state_directory_that_is_a_symbolic_link_is_refused`.
- `test_a_state_directory_that_is_a_file_is_refused`.
- `test_an_exclude_line_that_does_not_compile_is_refused_naming_the_line`, for the constructor and for `set_exclude`, which then keeps the lines it had.
- `test_a_folder_named_through_a_link_is_served_at_its_target`.

`tests/storage/local/test_lock.py`:

- `test_a_second_storage_on_one_folder_is_refused_naming_the_holder`: `FolderInUseError`, the message holds this process's number, `error.pid` is it, and `error.folder` is the resolved folder.
- `test_a_holder_whose_number_cannot_be_read_is_refused_with_no_pid`: the lock file's text replaced by bytes that are no number; `error.pid` is `None` and the message has no brackets.
- `test_a_closed_storage_frees_the_folder`.
- `test_a_process_that_was_killed_frees_the_folder`: a child process opens the folder and is killed; the parent then opens it.
- `test_a_refused_construction_holds_no_lock`.
- `test_a_refused_opener_leaves_the_holders_number_in_the_lock_file`: after a second construction is refused, the file still holds the first's process number.
- `test_the_windows_lock_byte_lies_past_any_process_number`: `LOCK_OFFSET` is greater than the length of the lock file's text for the largest 64-bit process number, so a lock at it never covers the number.
- `test_a_construction_whose_database_step_raises_releases_the_lock`: `SQLiteStorage.__init__` replaced to raise; a later construction succeeds.
- `test_file_system_now_touches_the_lock_and_answers_its_modification_time`: the lock file's time is set back with `os.utime`; the answer is not below it and equals the file's `st_mtime_ns` after the call.

`tests/storage/test_named_storages.py`:

- `test_a_named_storage_takes_every_argument_of_database_storage_with_its_default` gains the row `(LocalStorage, {"url"}, {"folder", "exclude"})`. Spec 7's landing adds `"owner_floor"` to its dropped set, and spec 6's adds `"write_files"` to its added set (decision 2).
- `test_local_storage_is_exported_where_the_storages_are`: from `vfs` and from `vfs.storage.backends`.

`tests/storage/local/test_mapping.py`, one test for each refusal and each rule of the mapping:

- `test_a_path_under_the_folder_is_that_path_under_the_root`.
- `test_a_decomposed_name_is_read_under_its_composed_form`.
- `test_to_disk_path_finds_a_decomposed_name_by_its_composed_form`, and lists the parent once, counted.
- `test_to_disk_path_lists_no_directory_for_an_ascii_segment`: 10,000 paths not yet on the disk in one directory, zero `scandir` calls.
- `test_to_disk_path_lists_a_directory_once_for_a_cache`: two non-ASCII names in one directory with one `listings`, one `scandir` call, and the directory is in `listings` after.
- `test_to_disk_path_refuses_a_segment_that_holds_a_separator_or_a_drive`, parametrized over `flavour=ntpath` and `flavour=posixpath` and run on every platform: each hostile path of `08b/h2_disk_names.py` raises `DiskNameError(reason="forbidden")` under `ntpath`; under `posixpath` the same paths map inside the folder.
- `test_every_path_to_disk_path_accepts_stays_inside_the_folder`: the probe's 13,146 paths of one and two segments, under both flavours; for each accepted result, `commonpath` with the folder is the folder and `normpath` changes nothing.
- `test_a_reserved_device_name_is_forbidden_on_windows_and_kept_elsewhere`: `con`, `nul.txt`, `COM¹`, `conin$`, `lpt0`, `a.`, `a ` refused with `windows=True`, accepted with `windows=False`.
- `test_a_listed_name_windows_cannot_hold_is_skipped_as_forbidden`: with `IS_WINDOWS` replaced by true, a file named `a:b` is skipped `name_forbidden` and has no row.
- `test_a_given_path_in_another_case_on_a_case_folding_disk_is_not_a_second_row`: with `_folds_case` set true by the seam and the disk holding `readme.md`, a pass over `/README.md` writes no row and reads no file, and `to_disk_path` raises `DiskNameError(reason="spelling_taken", on_disk="readme.md")`.
- `test_a_folder_on_a_case_sensitive_disk_does_not_fold`: `_folds_case` is false on the test's `tmp_path`, which keeps case, and a `.VFS` directory made beside `.vfs` does not change that.
- `test_two_names_that_differ_by_case_are_two_files`, where the temporary folder keeps case.
- `test_an_empty_directory_is_a_directory_in_the_file_system`.
- `test_a_name_that_is_not_utf8_is_skipped_and_counted`.
- `test_a_name_with_white_space_at_its_edge_is_skipped_and_counted`: no entry is written under the trimmed name.
- `test_a_name_holding_a_forbidden_character_is_skipped_and_counted`.
- `test_a_path_longer_than_the_namespace_takes_is_skipped_and_counted`.
- `test_two_names_that_fold_to_one_keep_the_composed_one`.
- `test_a_symbolic_link_to_a_file_inside_is_not_read`.
- `test_a_symbolic_link_out_of_the_folder_is_not_followed`: the target's body is in no row.
- `test_a_symbolic_link_to_a_directory_is_not_entered`: zero `scandir` calls on the target.
- `test_a_fifo_is_skipped_and_never_opened`: zero opens, by a spy on the reader.
- `test_a_file_swapped_for_a_link_after_its_listing_is_not_read`: a seam between the listing and the open replaces the file with a link to a file outside the folder; the outside body is in no row, the skip is `symlink`, and the record and row of the file are kept. Linux and macOS.
- `test_a_file_swapped_for_a_fifo_after_its_listing_is_skipped`: the same seam makes a FIFO; the pass returns, the skip is `special_file`, and no read of the FIFO ran. Linux and macOS.
- `test_a_directory_swapped_for_a_link_after_its_listing_is_not_entered`: the same seam on a directory; zero `scandir` of the link's target, and the records below the directory are kept.
- `test_a_file_replaced_by_rename_between_listing_and_open_is_read`: the seam renames another file over it; the new bytes are the row and the record holds the new inode.
- `test_the_opener_maps_each_errno_to_its_skip`: `os.open` replaced to raise `ELOOP`, `EMLINK`, `ENOENT`, `ENOTDIR`, `ENXIO`, `EOPNOTSUPP`, `EACCES` and `EMFILE` in turn; the answers are `symlink`, `symlink`, `changing`, `changing`, `special_file`, `special_file`, `unreadable`, `unreadable`, and each descriptor opened is closed.
- `test_the_opener_by_path_refuses_a_file_whose_identity_moved`: with `BY_DIRECTORY` replaced by false, the Windows sequence on a file swapped for a link after its listing answers `changing` and reads nothing; `_final_path` is replaced by a seam that answers a path outside the folder, and the answer is `symlink`.
- `test_the_opener_by_path_takes_a_junction_for_a_link`: with `BY_DIRECTORY` replaced by false and `is_junction` replaced to answer true for one listed directory, that directory is skipped `symlink`, zero `scandir` calls reach it, and its records are kept.
- `test_the_walk_holds_one_descriptor_a_directory_on_its_path`: on a tree twelve deep, the descriptors open at the deepest file are twelve plus the folder's, counted by a spy on `os.open` and `os.close`, and none is open after the pass.
- `test_a_file_that_cannot_be_read_is_skipped_and_its_row_is_kept`.
- `test_a_directory_that_cannot_be_listed_keeps_its_rows_and_records`.
- `test_a_file_over_the_engines_cap_is_skipped_before_it_is_opened`: the cap is replaced with a small one; zero opens of that file.
- `test_a_file_that_changes_while_it_is_read_is_left_for_the_next_pass`: the reader is wrapped to rewrite the file mid-read; no record is written; the next pass reads it.
- `test_a_file_where_the_database_holds_a_directory_is_skipped_and_the_rest_of_the_batch_lands`: `refused` is 1 and every other file is a row; the refused file has no record; after the directory is removed through vfs, a second pass counts the file `new` and writes its row.
- `test_each_skipped_path_is_one_warning_up_to_the_bound`: 150 skipped paths give 100 warnings and a count of 150.

`tests/storage/local/test_ignore.py`:

- `test_every_file_of_the_recorded_table_is_kept_or_left_out_as_git_did`: the 75 files and 33 rules of the study's probe, with git's answer recorded in `tests/fixtures/gitignore_parity.json`. git is not run by the test.
- `test_a_nested_ignore_file_is_judged_before_the_one_above_it`.
- `test_a_directory_left_out_is_not_entered`: zero `scandir` calls on it.
- `test_the_state_directory_and_git_directories_are_left_out_at_any_depth`.
- `test_a_reserved_temporary_name_is_left_out`.
- `test_a_file_whose_name_begins_with_a_dot_is_read`.
- `test_an_ignore_file_above_the_folder_is_not_read`.
- `test_an_ignore_file_applies_with_no_repository`.
- `test_an_ignore_line_that_does_not_compile_is_skipped_with_one_warning`.
- `test_an_exclude_line_leaves_out_more_and_cannot_bring_back_what_an_ignore_file_left_out`.
- `test_a_directory_listing_is_judged_in_one_call_for_each_ignore_file`: counted on the native set's `judge`.
- `test_bad_exclude_line_names_the_first_line_that_does_not_compile_and_sets_nothing`: the 1-based position, `None` for good lines, and the storage's `exclude` unchanged.
- `test_left_out_names_the_first_rule_for_each_path_left_out`: one case a rule, `name`, `temporary`, `gitignore` and `exclude`, and a path that is not left out is absent from the answer.
- `test_left_out_reads_each_ancestor_ignore_file_once_a_call`: counted opens.
- `test_left_out_agrees_with_the_walk`: with the parity table's directories passed as `directories`, every path of the table is left out by `left_out` exactly when the walk leaves it out.
- `test_left_out_judges_the_given_directories_as_directories_whatever_the_disk_holds`: with a line `secrets/` and nothing on the disk at `/secrets`, `left_out` answers `exclude` for it when it is in `directories` and leaves it out of the answer when it is not.

`tests/pattern_matching/test_glob.py`:

- `test_glob_atoms_are_the_atoms_the_compiled_program_was_built_from`.

`tests/storage/local/test_text_or_bytes.py`:

- `test_a_utf8_file_is_a_text_row_whose_hash_is_the_files`.
- `test_a_file_with_a_nul_is_a_bytes_row`.
- `test_a_file_that_is_not_utf8_is_a_bytes_row`.
- `test_a_byte_order_mark_and_carriage_returns_are_kept`.
- `test_a_name_with_no_extension_is_a_file`.
- `test_the_executable_bit_is_the_owners_bit`.
- `test_a_pass_on_a_platform_with_no_execute_bit_keeps_the_rows_bit`: with `EXECUTE_BIT` replaced by false, a row whose bit was set through vfs keeps it after its file's content changes on the disk and a pass runs; a file the pass creates has the bit false; a `chmod` on the disk alone is counted `unchanged`.

`tests/storage/local/test_scan.py`:

- `test_a_first_read_writes_every_file_as_the_system_actor_with_no_owner_and_no_version`.
- `test_a_first_read_ends_with_one_full_index_pass`: one call of `rebuild`, counted.
- `test_a_later_start_with_nothing_changed_issues_no_write`: a new storage object on a folder read before calls `first_touch()` before recording starts; the pass then issues no `INSERT`, `UPDATE`, `DELETE` or `CREATE`, opens no writer transaction, opens no file, calls no index pass, and its selects are the pages of records plus three: the schema, the count of records and the published epoch.
- `test_a_later_start_reads_only_the_files_whose_record_differs`: opens equal `new + changed`, counted.
- `test_a_changed_file_becomes_a_new_version_by_the_system_actor`.
- `test_a_touched_file_is_read_once_and_writes_no_row`: one open, one record statement, zero calls of `write`.
- `test_a_same_size_change_inside_the_window_is_found_at_the_next_pass`: a file dated within two seconds of the reference time is rewritten at the same size and time, and the next pass counts it `changed`.
- `test_a_file_modified_after_the_pass_began_is_not_settled`.
- `test_a_settled_record_is_trusted_by_its_stat`: zero opens.
- `test_an_executable_bit_that_moved_is_a_change_with_no_version_row`.
- `test_a_deleted_file_is_deleted_and_its_row_can_be_restored`.
- `test_a_vanished_directory_is_one_delete_and_one_range_statement`: counted.
- `test_a_file_that_became_a_directory_is_deleted_and_then_written`.
- `test_a_change_made_through_vfs_stands_while_the_disk_is_as_it_was`.
- `test_the_disk_wins_when_both_changed_and_the_replaced_body_is_a_version`. It pins decision 31's last two sentences, and spec 6 replaces it with its own test when it lands (spec 6, Tests).
- `test_a_file_deleted_through_vfs_and_then_on_the_disk_is_not_an_error`.
- `test_a_newly_left_out_file_is_deleted_from_the_database_and_kept_in_the_trash`: after an `exclude` line that leaves the file out, a pass deletes it; its row is in the trash and absent from the live tree. The refusal of its restore is spec 6's test.
- `test_a_pass_stopped_after_its_write_and_before_its_records_repairs_itself`: a fault is raised at the record step; the second pass writes records and no row; the third issues no write.
- `test_a_pass_stopped_after_its_delete_and_before_its_records_repairs_itself`.
- `test_a_refused_batch_is_sent_again_without_the_named_paths`: counted calls of `SQLiteStorage.write`.
- `test_a_ninth_refusal_ends_the_pass_with_the_refusal_and_the_counts`.
- `test_a_cancelled_pass_leaves_what_landed_and_the_next_pass_finishes`.
- `test_a_folder_that_cannot_be_listed_refuses_and_deletes_nothing`.
- `test_two_passes_at_once_run_one_after_the_other`: the second's first stride begins after the first's answer.
- `test_pass_running_is_true_only_while_a_pass_holds_its_lock`: false before, true at a stride held by a seam, false after.
- `test_the_pass_writes_through_the_inherited_methods`: a subclass that overrides `write` and `delete` to raise sees neither called by a pass that writes and deletes.
- `test_the_tables_are_made_once_by_the_first_pass`: both `vfs_local_files` and `vfs_local_pending` exist after the first pass with the column names and primary key of decisions 21 and 34, and a second pass on the same storage reads the schema zero times.
- `test_the_first_pass_runs_first_touch_before_it_makes_its_tables`: the order of the two calls, by spies.
- `test_a_later_pass_runs_the_incremental_index_pass_only_when_something_changed`.
- `test_a_pass_runs_the_full_index_pass_where_the_incremental_one_would_be_refused`: after the index options change, a pass that brings one file in calls `rebuild` once and `refresh` never.
- `test_a_first_read_stopped_before_its_index_pass_is_indexed_at_the_next_start`: the second pass brings nothing in, reads the epoch once, and calls `rebuild` once.
- `test_index_false_runs_no_index_pass`.
- `test_index_runs_rebuild_where_refresh_would_be_refused_and_refresh_otherwise`: one call of each, counted, and the answer is the one that ran.
- `test_a_pass_that_brought_something_in_calls_index_once`: counted on a spy of `index`.
- `test_a_failed_index_pass_fails_the_answer_and_keeps_the_report`.
- `test_the_report_counts_what_was_found`.
- `test_the_records_can_be_dropped_and_the_next_pass_writes_records_alone`.

`tests/storage/local/test_scan_paths.py`:

- `test_a_pass_over_one_file_stats_that_file_and_no_other`: one `stat` of a name, one directory open for each ancestor, zero `scandir`, counted.
- `test_a_pass_over_a_directory_compares_its_subtree`.
- `test_a_given_path_that_is_gone_and_recorded_is_deleted`.
- `test_a_given_path_never_seen_and_not_there_does_nothing`.
- `test_a_given_path_under_a_left_out_directory_is_not_read`.
- `test_a_given_path_that_is_not_canonical_refuses_the_call_before_any_work`: `vfs.invalid`, zero `lstat`.
- `test_many_given_paths_fetch_their_records_in_chunks`: the record selects for 2,000 paths are at most `ceil(2000 / budget)`.
- `test_a_given_path_under_another_is_compared_once`.
- `test_a_pass_over_paths_under_a_folder_that_cannot_be_listed_refuses_and_deletes_nothing`: the folder is renamed away; `vfs.unavailable`, zero `lstat`, every row and record still there.
- `test_entered_directories_yields_what_the_walk_enters_and_stats_no_file`: the root as the empty string first, a left-out directory and a symbolic link to a directory absent, zero `lstat` of a file, and a `below` that is left out yields nothing.
- `test_entered_directories_yields_a_directory_before_it_lists_it`: a spy on `os.scandir` records the calls; after each item is received and before the next is asked for, the yielded directory has not been listed; a directory made inside it at that moment is yielded later.
- `test_entered_directories_yields_nothing_for_a_below_that_is_not_canonical_or_not_on_the_disk`.
- `test_a_given_path_with_a_forbidden_segment_is_skipped_with_no_stat`: with `IS_WINDOWS` replaced by true, `/con.txt` is skipped `name_forbidden` and no `stat` runs.

`tests/storage/local/test_progress.py`:

- `test_a_first_read_counts_first_and_the_first_compare_event_holds_the_total`.
- `test_a_later_pass_takes_its_total_from_the_records_and_walks_once`: `scandir` calls equal the directories, counted.
- `test_events_come_once_a_stride_and_never_once_a_file`: for 1,000 files the events are at most a fixed number.
- `test_the_last_event_is_done_and_equals_the_report`.
- `test_the_callback_runs_on_the_event_loop`.
- `test_a_callback_that_raises_ends_the_pass_with_its_exception`.

`tests/storage/local/test_scan_scale.py`:

- `test_ten_thousand_files_are_read_in_two_batches`, marked `slow`: 10,000 files at the folder's root are 10,000 paths, two calls of `SQLiteStorage.write`, 10,000 records, and two record statements a batch.
- `test_ten_thousand_touched_files_are_recorded_in_two_batches`, marked `slow`: every file's time is moved with its bytes unchanged; the pass makes two record commits of 5,000, zero calls of `write`, and never holds more than 5,000 records, counted by a spy on the record statement's rows.
- `test_ten_thousand_deleted_files_are_deleted_in_two_batches`, marked `slow`: every file of 10,000 at the folder's root is removed from the disk; two calls of `SQLiteStorage.delete` of 5,000 paths each.
- `test_a_pass_over_twelve_thousand_given_paths_fetches_records_a_slice_at_a_time`: the record selects run in three slices of at most 5,000 paths, and no slice's fetch begins before the last slice's batch flushed.
- `test_a_later_start_over_ten_thousand_files_reads_two_pages_and_writes_nothing`, marked `slow`.
- `test_a_batchs_statements_do_not_grow_with_its_files`: the statements of a pass over 400 files and over 800 differ by no more than a fixed few.
- `test_the_walk_yields_paths_in_the_byte_order_of_the_records`: a tree with `b`, `b-c` and `b/x` is yielded in the order the table's primary key sorts.

`tests/results/test_scan.py`:

- `test_a_scan_round_trips_with_its_report`.
- `test_a_scan_is_not_merged`.

`tests/storage/test_conformance.py`:

- `TestLocalStorageConformance`, the storage contract over a `LocalStorage` on an empty folder, marked `slow`, since the contract is already proven on the SQLite file leg.

No Postgres leg: `LocalStorage` is SQLite by the plan's ruling, and nothing in `DatabaseStorage` changes. The gate is `scripts/ci.sh`, and `scripts/docs.sh check` since docstrings and exported names are added. Its coverage and `ty` legs run on Linux and pass over the Windows-only functions of decision 12's last paragraph, which carry the package's only platform exclusion; every other step of the Windows column is reached on Linux by the tests above that replace `BY_DIRECTORY`, `IS_WINDOWS`, `EXECUTE_BIT`, `is_junction` or `_final_path`.

## Scope

In:

- `src/vfs/storage/backends/local/`, the ten modules decision 34 lists as made by this spec: `__init__.py`, `storage.py` (`LocalStorage` with `index`, `entered_directories`, `_ensure_tables`, `_pass_lock` and `_pass_running`, and the staging directory of decision 4), `layout.py` (the six names of decision 6, the lock with `LOCK_OFFSET`, `_try_lock` and `_unlock`, `file_system_now`), `mapping.py` (`to_disk_path` with its listing cache, its disk-name rule and its case rule, `DiskNameError`, `forbidden_on_disk`), `opening.py` (`FolderOpener`, `Parent`, `Opened`, `BY_DIRECTORY`, `EXECUTE_BIT`, `is_junction`, `_final_path`), `ignore.py` (with `bad_exclude_line`, `left_out` and `LeftOutRule`), `records.py` (with `LOCAL_METADATA`), `pending.py` (the mark table's declaration and `PENDING_TABLE`), `walk.py` (the ordered walk, the count, and the walk of `entered_directories`), `scan.py` (the strides, the batches, the constants `SCAN_BATCH_FILES`, `SCAN_BATCH_BYTES`, `RECORD_PAGE`, `RACY_WINDOW_NS`, `SCAN_RETRIES`, `SCAN_WARNINGS`, `COUNT_STRIDE`).
- `src/vfs/results/scan.py`, and the exports in `src/vfs/results/__init__.py`.
- `src/vfs/exceptions.py`: `FolderInUseError`.
- `src/vfs/pattern_matching/glob.py`: `glob_atoms`.
- `src/vfs/__init__.py`: `LocalStorage`, `FolderInUseError`, `Scan`, `ScanReport`, `ScanSkips` and `ScanProgress` join `__all__` (decision 3). `src/vfs/storage/backends/__init__.py`: the export of `LocalStorage`.
- Three reference pages, placed by decision 3: `documentation/reference/python-api/storage.md` (`LocalStorage`), `documentation/reference/python-api/results.md` (the four scan types, and the table and sentence of What the docs must say item 10), and `documentation/reference/python-api/errors.md` (`FolderInUseError`). The five pages of the plan are not among them.
- The tests under Tests, and `tests/fixtures/gitignore_parity.json`.
- `tests/conftest.py`: `LocalStorage` joins the constructors whose time budgets a test defaults (`tests/conftest.py:73-82`).

Out:

- Watching the disk while the server runs, and how events become paths: [spec 5](spec-5-a-change-on-the-disk-reaches-the-database-while-the-server-runs.md).
- Writing a change made through vfs to the disk, what happens when both sides changed, the temporary files, the statements of the mark table, and the step that settles owed writes at the start of a pass: [spec 6](spec-6-a-change-through-vfs-is-written-to-the-file-on-the-disk.md).
- `.vfs/config.toml`, the posture table and `--read-only`: [spec 7](spec-7-a-config-file-sets-the-posture-of-a-served-folder.md).
- The command, what it prints, how the progress is drawn, and whether the first request waits for the read: [spec 8](spec-8-vfs-serve-is-one-command.md).
- Progress inside an index pass: the maintenance pipeline, in a spec of its own.
- A kernel in the Rust crate that walks, reads and hashes: named as the direction in `scan`'s docstring, and not built.
- A folder on Postgres.

## What the docs must say

The five pages of the plan are not edited by this spec; the three reference pages of item 9 are, and are in Scope. Each sentence below cannot be built as written, or leaves out something a reader will meet, and the wording after it can be built.

1. [The MCP Server](../../documentation/reference/mcp-server.md), "Serving a Folder": "A symbolic link that points out of the folder is not followed." Buildable: "A symbolic link is not followed and is not read, wherever it points."
2. The same section, the table's "A later start" row: "Files that are new, changed or deleted on the disk are brought in, and nothing else is read again." A file whose time moved with its content unchanged is read once to be compared, and a file changed within two seconds of the last check is read once more. Buildable: "Files that are new, changed or deleted on the disk are brought in. A file whose size, time and place on the disk are as they were is not opened."
3. "Indexing Progress": the bar is described as covering the whole of indexing, and the sample ends "indexed 2,032 files ... in 6.4s" right after the bar is full. The bar can count files as they are read into the database. The search index is built after that by a pass that reports no count, and it was four fifths of the time measured. Buildable: "The bar counts the files as they are read. When it is full the command builds the search index, which it reports on one line with no count, and on a first start that step takes most of the time."
4. "What Is Read": "The command reads every file under the folder except three kinds: the `.vfs` folder itself, a `.git` folder, and whatever a `.gitignore` file in the folder leaves out." Buildable: "The command reads every file under the folder except: a folder named `.vfs` or `.git` at any depth; whatever a `.gitignore` file inside the folder leaves out, the folder's own and any in a folder below it; and a file it cannot read as a file, which is a symbolic link, a device or socket, a file it has no permission to open, a file whose name VFS cannot hold, and a file larger than SQLite stores as one value, 1 GB. The files it could not read are counted in the report." A `.gitignore` above the folder and git's own exclude files are not read, and the page should say so in one sentence.
5. "What Is Read": "A file that is text is kept as text, and any other file is kept as bytes." Buildable as written once "text" is defined: "A file is text when all of it is UTF-8 and it holds no NUL byte."
6. "Serving a Folder": "It holds `storage.db`, a SQLite database with a row for each file, and a `.gitignore` that keeps the database out of version control." It also holds `lock`. Buildable: add "and a `lock` file that keeps a second server off the same folder".
7. The page says nothing about two servers on one folder. It must say: "One server serves a folder at a time. A second `vfs serve` in the same folder stops at once with a message that names the first."
8. [The tutorial](../../documentation/tutorials/serve-a-folder-over-mcp.md), step 2: "A later start reads only what changed." Buildable as written. The sample "indexed 3 files into .vfs/storage.db in 0.1s" is a sample; the write and the index pass for three files took 0.24 seconds here, before first touch.
9. `documentation/reference/python-api/storage.md` gains `LocalStorage`, `results.md` gains `Scan`, `ScanReport`, `ScanSkips` and `ScanProgress`, and `errors.md` gains `FolderInUseError`, each in the section decision 3 names, since an exported name on no page fails `scripts/docs.sh check`. The glossary is not changed (decision 3).
10. `results.md`, "The Answer of Each Verb": the row "`rebuild`, `refresh` | `Maintenance`" and the sentence "`rebuild`, `refresh` and `holds` are methods of a storage backend, and no verbs of the file system." leave out the two operations this spec adds. Buildable: the row reads "`rebuild`, `refresh`, `index` | `Maintenance`", a row "`scan` | `Scan` | the counts of what a read of a folder found, and its skips" follows it, and the sentence reads "`rebuild`, `refresh` and `holds` are methods of a storage backend, `scan` and `index` are methods of `LocalStorage`, and none is a verb of the file system."
11. [The MCP Server](../../documentation/reference/mcp-server.md), "What Is Read", under item 4's wording: on Windows a name that Windows reads as something other than that one name, a reserved device name such as `con.txt`, or a name ending in a dot or a space, is among the names VFS cannot hold. Buildable, one sentence: "On Windows, a name that Windows would open as a device or under another spelling, such as `con.txt` or a name ending in a dot, is not read."

## Not checked

- macOS and Windows. Every probe ran on Linux and ext4. The lock through `msvcrt`, `os.utime` on a locked file, a Mac file system's decomposed names and a case-folding disk were not run. Decision 12's routine ran on Linux alone (`08b/h1_open_routine.out`); its macOS column rests on Python's `os.supports_dir_fd` there and on `ELOOP` or `EMLINK` for `O_NOFOLLOW`, not run. Its Windows column was not run: `GetFinalPathNameByHandleW` through `ctypes`, `st_reparse_tag` of a junction from `DirEntry.stat`, and `os.fstat` filling `st_ino` and `st_dev` on Windows are read from Python's documentation, and only the identity check of the column was run, as the same sequence on Linux (case 8). Decision 10's Windows rule was run as arithmetic with `ntpath` on Linux (`08b/h2_disk_names.out`), not against a Windows file system. The case test of decision 4, `.VFS` against `.vfs`, was not run on a disk that folds case. The lock at `LOCK_OFFSET` was not run on Windows: that a byte locked by `msvcrt.locking` cannot be read by another process, and that a byte past the end of the file can be locked, are read from the Windows locking contract. The Windows block of decision 12's last paragraph is run, covered and type-checked by no gate, since every workflow runs on Linux; `ty --python-platform win32` passed on the probe's copy of the layout alone (`08b/m1_platform_gate.out` lines 20-23), not on the package.
- Whether SQLite's write-ahead log works for a folder on a network file system. SQLite's page on it was not reachable.
- A coarse clock on the probed machine. The two-second window rests on study 10's ramfs run and on rsync's manual.
- The translation of decision 15 beyond the 33 rules of the probe, and the native set with rules that match directories alone, which the probe judged in Python.
- A file that is not text, and a file over 262,144 bytes, through the write path. Every probed body was text.
- The storage conformance suite over a `LocalStorage`. No `LocalStorage` exists to run it on.
- Whether `Authority.system()` passes a posture of `read` or `none` at a path. The pass relies on it; the how-to page loads as the system actor and was read, and no posture was set in a probe.
- How many incremental index passes a search can sit on before a full pass is needed. The probe ran three.
- The time of first touch. Its 123 statements were counted.
- `tests/conftest.py`'s list of constructors was read at lines 73 to 82 only.
- Spec 8 was read where it names this spec, its decisions 14, 18 and 25. Specs 5, 6 and 7 were read after they were written, and the seams they need of this spec are decisions 4, 5, 6, 10, 24, 26, 29, 30, 33 and 34; their own decisions were read where they name this spec and not checked further.
- The writer time of a record-only batch was measured with the standard library's `sqlite3` on a table of the record's shape (`08b/h4_record_batch.out`), not through SQLAlchemy and the storage's maintenance seam.
- No test of the suite was run, and nothing was built.

## Choices to confirm

1. **Two processes on one folder.** Taken: the second is refused with `FolderInUseError` (decision 8). The other: both open the database, which SQLite allows, and specs 5 and 6 design for two watchers and two writers to the disk. Refusing can be lifted later without breaking a caller. Its cost is that two client sessions in one folder cannot each start a server over stdio; one HTTP server can serve both.
2. **A path that a rule newly leaves out is deleted from the database** (decision 28). The other: the row stays and is no longer compared, as a file git already tracks stays tracked. The plan gives the `exclude` half of this to spec 7, whose decision 33 keeps the deletion and purges the deleted rows a rule leaves out before any posture widens. Deleting loses nothing the disk does not hold, and the deleted row is kept until that purge.
3. **`LocalStorage` writes `.vfs/.gitignore`** with three lines (decision 6). The plan lists whether `.vfs` keeps itself out of version control under spec 8; the reference page already says the file is there, and the layout is this spec's. The other content: one line, `*`, which would also keep `config.toml` out.
4. **A symbolic link that points inside the folder is not read** (decision 12). The other: read a link to a file as a copy of its target. Reading it later is additive.
5. **The record holds no change time** (decision 21). The other: git's default, which also catches a same-size rewrite in place whose modification time was put back, and which reads every file again after a backup tool or a crawler has passed.
6. **A decomposed name is read under its composed form** (decision 9). The other: skip it, which leaves out every accented name on a Mac file system that decomposes.
7. **`.vfs`, `.git` and the reserved temporary prefix are left out at any depth, and dot files are read** (decision 13). The other for the first: the root's `.vfs` alone, as the page's words say.
8. **The disk wins when a file changed through vfs and on the disk** (decision 31), until spec 6's decisions 22 to 26 replace the rule. The other: keep vfs's body and skip the file with a warning.
9. **A batch is 5,000 files** (decision 26). The other: 10,000, the ingest contract's size, which holds the writer twice as long.
10. **`scan` runs the index pass itself by default** (decision 33). The other: `index=False` as the default, leaving the index to the caller.
11. **On Linux and macOS a file is not compared by identity at its open** (decision 12). The other: skip a file whose inode moved between the listing and the open as `changing`, which skips every editor save by rename that lands in that gap until the next pass. The descriptor chain and `O_NOFOLLOW` already keep the read inside the folder; adding the check later is additive.
12. **`COM0` and `LPT0` are refused on Windows** (decision 10). The other: follow Python 3.13's `ntpath.isreserved`, which takes them. Refusing costs a skipped file; taking a name Windows opens as a device would read a device.
13. **Case is compared with `str.casefold()` on a disk that folds case** (decision 10). The other: the file system's own table, NTFS's upcase table or APFS's, which folds less (`ß` and `ss` differ there). `casefold` refuses more and reads nothing twice; narrowing it later lets more writes through and breaks no row.
14. **The platform decides whether the file system has an execute bit** (decision 18): Windows has none, every other platform reads `st_mode`. The other: a test of each mount, which would also leave the bit alone on a FAT or NTFS volume mounted on Linux or macOS, at the cost of one probe file a folder and a rule for a folder that spans mounts.
15. **The case test of the folder's root stands for the whole folder** (decision 4). The other: a test a directory, which `chattr +F` on Linux needs and which costs an `ioctl` a directory entered.
16. **The Windows-only functions are left out of coverage and run by no gate** (decision 12, last paragraph). The other: a `windows-latest` leg in `.github/workflows/test.yml` that runs `tests/storage/local/` and `ty check --python-platform win32`, which would run the lock and the opener's Windows column for real. The exclusion follows the tree's practice for code the test process cannot reach; adding the leg later is additive.

## One line

`LocalStorage` is `SQLiteStorage` beside a folder, with one record a path of what the disk last showed, and one pass, `scan`, that walks the folder in path order against those records, reads only what moved, writes through the storage's own batches as the system actor, reports counts as it goes, and writes nothing when nothing changed.
