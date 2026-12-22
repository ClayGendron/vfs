# A program reads the caller's files, and each file call is a verb judged as the caller

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for the release of wasiverse 0.1.0. It is part 3 of [the plan](plan.md). It was built on 2026-12-22. It was reviewed twice on 2026-12-22 and amended, and the review's standing verdict is "Fit to build"; [the review](reviews/part-3-spec-review.md) holds each finding and what was done about it. It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file; a wasiverse path is given from the root of its repository. EXECUTED marks a fact run by one of three probes under [probes/release-0.1.0/](probes/release-0.1.0/): [what programs ask a handle provider for](probes/release-0.1.0/what_programs_ask_a_handle_provider_for.py) ([output](probes/release-0.1.0/what_programs_ask_a_handle_provider_for.txt)), "the first probe", [a sketch of this part's provider run by real programs](probes/release-0.1.0/a_read_provider_over_vfs_verbs_run_by_real_programs.py) ([output](probes/release-0.1.0/a_read_provider_over_vfs_verbs_run_by_real_programs.txt)), "the second probe", and [the same sketch before and after the review](probes/release-0.1.0/windows_the_trash_and_the_sessions_stamp_after_the_first_review.py) ([output](probes/release-0.1.0/windows_the_trash_and_the_sessions_stamp_after_the_first_review.txt)), "the third probe".

The numbers of decisions 1 to 27 are those of the earlier text, since the other parts cite them. Decision 28 is new.

## The outcome wanted

A program wasiverse runs reads the caller's files through one object. That object answers every file call by a vfs verb called as the caller.

```
$ jq .a /work/d.json                                             # two opens, so two reads as the caller
41
$ python3 -c "import os; print(len(os.listdir('/work/many')))"   # one stat, then one ls for each 256 names
10000
$ python3 -c "open('/private/hidden.txt')"                       # a file the caller holds nothing at
FileNotFoundError: [Errno 44] No such file or directory: '/private/hidden.txt'
```

- **Each file call that needs the store is one verb call as the caller**, with its policy step and its row of the call log.
- **A read fetches what the program reads**: a file a window of 1 MiB at a time, and a directory a page at a time.
- **A program learns what the caller's verbs would tell it, and nothing more.**
- **A program never reads a body mixed from two versions.** A file changed while it is read answers `ESTALE`.

No caller sees this until part 6 runs a word.

## Builds on

- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, built first: the dependency, the package `src/vfs/programs/`, the process's one `Wasiverse` behind `shared_wasiverse()` in `src/vfs/programs/store.py`, the kind `vfs.unavailable.program` and the test marker `programs(*names)`.
- **[The plan](plan.md)**: a provider call runs on the caller's loop in the caller's context, so vfs has no pool, no loop of its own and no hop between threads.
- **Spec 5 as built on `spec-5-side-specs`**: the shell's `Router` protocol (`src/vfs/shell/invocation.py:101`), the session's guard (`src/vfs/session_guard.py`) and the root's reserved names (`src/vfs/paths.py:66`).

## Terms

The plan's terms hold. This part adds four.

- **A handle**: the number the provider gives an open file or directory.
- **A window**: the bytes of a file that one `read` fetched, kept on its handle.
- **The router**: the object the provider calls verbs on, the file system itself or a session's guard. Part 6 chooses which.
- **A charge**: one call of the function the provider is handed, made before each verb call. Part 5 makes the function.

## What is so today

### wasiverse 0.1.0

- **It offers two protocols.** A provider with a `read_at` method answers by handle, and any other by path (READ, `python/wasiverse/_types.py:425-429`). By path, a body is read whole and held at each open, and a folder is listed whole. By handle, a read asks a range and a listing asks a page of 256 names (EXECUTED, the first probe).
- **Its names are not those the earlier text used.** `Mount(source, sandbox_path, writable=)` replaces `HandleMount`, and a mount says what it serves in `kind`, `"handles"` here. `open` takes `folder_only` and no `directory`. `unlink` is `remove` (READ, `_types.py:181-219`, `:366-422`).
- **Each call runs on the caller's loop, on its thread and in its context** (EXECUTED, both probes). A run makes one file call at a time.
- **A method may be a coroutine or a plain function** (READ, `python/wasiverse/_handle_mount.py:346-352`). A cancelled run still closes its open handle, from code that cannot wait: a `close` that returned a coroutine never ran, and a plain one did (EXECUTED).
- **What each answer becomes** (EXECUTED, the first probe): a returned `Errno` is the program's errno and is no fault. A bare `FileNotFoundError()` is `ENOENT` and a bare `PermissionError()` is `EACCES`. An `OSError` with no number, any other exception, and an answer of a wrong shape, such as a time before 1970, are `EIO` and a recorded fault.
- **`stat` and `fstat` of one file give one inode number** (EXECUTED), so the earlier text's ask of wasiverse is met.
- **The sizes programs read in differ widely** (EXECUTED): 65,536 bytes a call, 16 file calls for each MiB, for Python, `sha256sum`, `perl`, `rg` and `node`'s `readFileSync`; 4,096, 256 for each MiB, for a module `node` imports; and 1,024, 1,024 for each MiB, for `awk` and `sed`. wasiverse counts each one.
- **Some names never reach the provider** (EXECUTED; READ, `crates/wasiverse-wasi-p1/src/path.rs:166-190`). A name with a colon, a backslash or a NUL, a name Windows reads as a device, such as `aux.py`, and a name that ends in a dot or a space answer `EINVAL`. vfs holds such files, and a listing shows them.

### vfs

- **`read` takes a byte range**, `range=(offset, length)`, with `columns` naming one of `content` and `data`. A text range snaps outward to character edges, and a row gives `range_start`, `version`, `vid`, `content_hash`, `size_bytes` and `updated_at` (READ, `src/vfs/base.py:2054-2095`).
- **A range over a whole body is checked against its hash, and a proper part of one is not** (READ, the same docstring; EXECUTED: `range_verified` was true for a small file's first window).
- **`ls` pages** by `limit` and `after` (READ, `src/vfs/base.py:2195-2230`). A listing can succeed cut short, with a `vfs.budget_exhausted.truncated` fact and no `next_after` (READ, `src/vfs/cursor.py:204-212`).
- **`ls /trash` answers a row for each thing deleted, at any depth**, in the order of the whole path: `/trash/src`, `/trash/src-old/a.py`, `/trash/src.txt`, `/trash/src/old.py`. `stat` and `ls` of `/trash/src` answer a directory and its children, as for any folder (EXECUTED, the third probe).
- **`read` of a directory answers `vfs.wrong_kind`**, whose data names the kind `directory` at `/`, `/trash`, `/bin` and a stored directory, and names none at `/dev` and `/mcp` (EXECUTED).
- **A read through a session leaves a stamp** at the `vid` of the file it answered, whatever its caller does with the answer, or a null stamp where nothing was there (READ, `src/vfs/session_guard.py:288-305`, `:666-675`).

## The problem

A program's reads must be the caller's reads, or a program is a way round a grant. They must also cost what they return. A provider that reads a whole body at each open turns `head` of a 1 GB file into a fetch of 1 GB.

## Decisions

### The shape

1. **The provider answers by handle and is mounted once, at `/`.** Reason: only the handle protocol gives a range for each read and a page for each listing. Mounted at `/`, a program's path is the vfs path. Choice 1 gives the other side.
2. **The module is `src/vfs/programs/caller_files.py`, and the provider is `CallerFiles(router: Router, authority: Authority, *, charge: Callable[[], Errno | None], windows: Router | None = None)`.** `Router` is the shell's protocol. `windows` is what every fetch of decision 11 calls `read` on, and is `router` where it is `None`. Part 6 hands the file system itself there when `router` is a session's guard, and decision 6 says why. The authority is fixed when the provider is made. One provider serves one run and is dropped with it. Reason: the provider needs the public verbs alone, and a run's state must not reach the next run.
3. **`caller_mount(files: CallerFiles) -> wasiverse.Mount` returns `wasiverse.Mount(files, "/", writable=False)`.** Part 4 makes it writable. Until then wasiverse refuses each change with `EPERM` before any provider call (EXECUTED). Every module of `src/vfs` writes `wasiverse.Mount` in full and none imports the bare name. Reason: vfs has a public `Mount` of its own (`src/vfs/mounts.py:108`).
4. **Each verb is awaited directly, in the task and the context the file call arrives in.** The provider copies no context, makes no task and names no loop. So a verb's parent row, its session and its line are those of the `exec` that awaits the run. A run made inside an `exec` gave rows beneath that `exec`, with the line's `via` when a line typed the word and with the session and turn when a session called it (EXECUTED, the second probe). Part 6 awaits the run inside the call of `exec`, or in a task started there, which copies the context. Reason: the release already calls the provider where the caller waits.
5. **Each verb call is one policy step and one row of the call log, whose parent is the row of `exec`.** A path vfs's own path rule refuses makes no policy step, as for any caller (EXECUTED: 28 verb calls, 25 steps, for three such paths). Reason: a policy can then deny one read.
6. **Through a session the `read` of an open is the guard's and leaves its stamp, at the version the program is shown. A later window is the file system's own `read`, in the same context**, so it has its step and its row under the session and leaves no stamp. Reason: a window that finds another version is refused to the program, and a stamp of it would let the session overwrite a version nobody was shown. EXECUTED (the third probe): with later windows read through the guard, a file changed between two windows answered `ESTALE` and the session's next write landed over the other caller's text; with them read from the file system the same write was refused `vfs.conflict.changed`, and both reads were rows of the session and its turn. A stamp names a version and not the bytes shown, so it also stands for a file read in part. For part 4, a handle keeps the `vid` its open saw. A rewind removes a program's stamps with the turn that left them, as a line's. Reason: a program is treated as a line is, and the provider adds no rule.
7. **A run meets two counts, and part 5 sets both.** *The run's verb calls*: the provider calls `charge()` once before each verb call and never otherwise. A charge that returns an `Errno` is the file call's answer, and no verb is called. *wasiverse's file calls*: wasiverse counts every call to the mount, answered from memory or not, and the call past `max_file_calls` ends the run with no errno (EXECUTED: "out of file calls"). It also counts a name it refuses itself (EXECUTED). The two differ by the size a program reads in: 1 verb call against 16 file calls for a MiB read by Python, and against 1,024 for a MiB read by `awk` or `sed`. At part 5's 160,000, `awk` ends in a file of about 156 MiB, after 157 verb calls, so for `awk` and `sed` the count of file calls is met first. Reason: a charge stands for a step and a row, and a file call answered from memory costs neither.

### Each file call

8. **Each call of the protocol makes at most one verb call, with two exceptions.** An open refused `vfs.wrong_kind` with no kind named makes two: `/dev`, `/mcp` and a path below a device. A page left with no name may ask `ls` again until it has one (decision 14).

    | wasiverse calls | vfs does |
    |---|---|
    | `open` for reading | one `read` of the first window (decision 9) |
    | `open` with `folder_only` | one `stat` (decision 10) |
    | `read_at` inside the held window, or at or past the end | nothing |
    | `read_at` outside the window | one `read` of the window that holds it (decision 11) |
    | `readdir_page` | one `ls` of one page (decision 14) |
    | `stat_path` | one `stat` (decision 15) |
    | `stat_handle`, `close`, `set_flags`, `sync` | nothing |
    | `readlink` | `EINVAL`, nothing asked (decision 18) |
    | `open` with `create`, `truncate`, `exclusive`, `append`, or an `access` other than `"ro"`; `write`, `set_size`, `mkdir`, `remove`, `rmdir`, `rename` | `EROFS`, nothing asked; part 4 replaces them |
    | `set_times`, `symlink`, `link` | no such method, so wasiverse answers `ENOTSUP`; part 4 decides `set_times` |

9. **An open for reading is one `read` with `READ_COLUMNS` and `range=(0, WINDOW_BYTES)`.** `READ_COLUMNS` is `{"content", "source", "size_bytes", "version", "content_hash", "updated_at"}`; `vid` comes with `version`.
    - A row whose `source` is `bytes` gives a handle with no window. Any other row with a body gives a handle whose window is the body's UTF-8 bytes from `range_start`. A row with no body gives a handle with no window.
    - `vfs.wrong_kind` whose data names `directory` gives a directory handle, `Stat("dir")`. One whose data names no kind is asked again by one charged `stat`: a directory there gives a directory handle, any other row `ENOTDIR`, and a refusal its errno. The handle's time is 0 where the first refusal names the directory, since it carries none, and the `stat`'s where one was asked. So `fstat` of a folder opened this way differs from `stat` of its path. A program that opens a folder to list it sends `folder_only` and gets the real time.
    - Any other refusal is decision 19's errno.
    - Where `size_bytes` is `None` and the row has a body, the size is the end of the window if the window is shorter than `WINDOW_BYTES`, and otherwise the open answers `EIO`; so does a bytes file with no size. A row with no size, no body and another source, as a device, has size 0. Reason: a size of 0 would hide a body that is there.
    - A file's `Stat` is `Stat("file", size, mtime_ns)`. `mtime_ns(stamp: datetime | None) -> int` gives `updated_at` in microseconds since 1970 UTC, times 1,000, and 0 for no time or an earlier one, since wasiverse takes a negative time as a fault.

    Reason: one call answers the kind, the size, the version and, for the median file of 4 KB, the whole body. Choice 2 gives the other side.
10. **An open with `folder_only` is one `stat` with `STAT_COLUMNS`, `{"path", "kind", "size_bytes", "updated_at"}`.** A directory gives a directory handle, and a file answers `ENOTDIR`. Reason: a program that names a folder asks for no body.
11. **`read_at(handle, offset, max_bytes)` answers from the window, or fetches the one window that holds `offset`.**
    - A directory handle answers `EISDIR`. An `offset` at or past the size answers `b""` with no verb.
    - Where the window holds the byte at `offset`, the answer is a slice of it, at most `max_bytes` and at most to the window's end. A short read is lawful, and each program run asked again: Python, `awk`, `node`, `perl`, `sed`, `rg` and `sha256sum` (EXECUTED).
    - Otherwise one `read` with `range=(offset - offset % WINDOW_BYTES, WINDOW_BYTES)`, called on `windows`, replaces the window. It asks `READ_COLUMNS`, or `DATA_COLUMNS`, the same with `data` in place of `content`, for a bytes file.
    - A fetched window that does not hold the byte at `offset` answers `EIO`. Reason: an empty answer before the end would tell the program the file ends there.

    Reason for the start: a window that starts at the offset asked never holds the bytes before it, so a file read backward would fetch 1 MiB for each step. EXECUTED (the third probe): 3 MiB read backward by Python took 49 `read` calls with windows at the offset and 8 with windows on a multiple, and forward it took 3 either way. 3 MiB with a two-byte character across a window's edge read back with the right hash (the second probe).
12. **Every window must come from the version the open saw.** A fetched row whose `version` or `content_hash` differs answers `ESTALE`. So does a fetch refused `vfs.not_found` or `vfs.wrong_kind`, since the file the open saw is gone from that path or from the caller's sight. The window is not replaced. Any other refusal is decision 19's errno. Where a storage names no version and no hash, the size and the time are compared in their place; a storage that gives no time either cannot tell two bodies of one size apart, and its windows are read as they come. Reason: one read must not mix two bodies, and a version alone does not name a file (`_Seen`, `src/vfs/shell/host_components.py:143`). EXECUTED for a rewritten file. Choice 4 gives the other side.
13. **`WINDOW_BYTES` is 1 MiB, and a provider holds at most `HELD_WINDOWS`, 4, windows at once.** Past four, the window used least recently is dropped, and its handle fetches again under decision 12. Both are module constants. Reason: 1 MiB holds the deployment's median file and its mean of 0.3 to 0.7 MB in one call, and four windows bound a run's bytes however many files it opens. **Windows and the facts on a handle are all that one run remembers.** A second open of a path, a second `stat` and a second listing each ask again, and a refusal is not remembered. So `jq` reads its file twice (EXECUTED), and a rights change is met at the next call.
14. **`readdir_page(handle, cursor, max_entries)` is one `ls(path, after=cursor, limit=max_entries, columns=LIST_COLUMNS)`.** `LIST_COLUMNS` is `{"path", "kind"}`. A file handle answers `ENOTDIR`. Reason: one page is one read judged afresh (EXECUTED: 10,000 names cost one `stat` and 40 `ls`).
    - Each row becomes the first name of its path below the folder listed, as `normalize_path` spells that folder, since a row's path is in that spelling, with `"dir"` where the path goes deeper than that name or the row is a directory, and `"file"` otherwise. The next cursor is `str(next_after)`, or `None`. Nothing of a page is kept. A folder that a file has replaced since its open answers `ENOTDIR`, since `ls` of a file gives the file's own row.
    - A page with a `vfs.budget_exhausted.truncated` fact and no `next_after` answers `EIO`, and the fact is kept as evidence. Reason: a program cannot see a warning, and would take the listing as whole.
    - **`/trash`, and the trash of a mount such as `/trash/data`, list rows deeper than their children, and each is given as a tree, each name once.** The provider carries the names already given that begin the last one, such as `src` while `src-old` and `src.txt` pass, and leaves out a row whose first name is one of them. It drops from the end each that does not begin the row's name. They travel in the cursor, after a NUL, which no path holds: `"/trash/src.txt\0src\0src.txt"`. So the provider keeps nothing, and a cursor sent twice gives one answer. Reason: `/trash/src` and `/trash/src/old.py` do not stand together in the order, so comparing a name with the one before it alone gives `src` twice.
    - A page of such a folder that ends in a path deeper than its first name has the cursor `/trash/<name>/` with `\U0010ffff` after it, which is past every path below that name. Reason: a folder of 100,000 deleted files is then one page of the listing and not 391.
    - Where a page of any folder leaves no name and there is a cursor, the provider asks for the next page, with a charge of its own, until there is a name or no cursor. Reason: wasiverse ends a listing at a page with no names (READ, `crates/wasiverse-wasi-p1/src/state.rs:205-211`).

    EXECUTED (the third probe): 607 deleted files, 600 of them below one folder, were 7 names in 2 `ls` calls; each answered `stat`, a walk found all 607, and `du` gave its total. As first written, 602 of the names answered no `stat` and `du` stopped at the first.
15. **`stat_path(path, follow_symlinks=)` is one `stat` with `STAT_COLUMNS`, and `follow_symlinks` is not read.** A row held at `list` shows size 0 and time 0. Reason: vfs keeps no links.
16. **The handle's record is `OpenHandle`, a dataclass with `slots=True`**: `path: str`, `kind: Literal["file", "dir"]`, `size: int`, `mtime_ns: int`, `version: int | None`, `vid: Vid | None`, `content_hash: str | None`, `source: str | None`, `window: bytes`, `window_start: int`. Handles count from 1 and are never used again in one provider. An unknown handle answers `EBADF`.
17. **`close` drops the handle and its window.** `commit` is not read here; part 4 gives it a meaning for a file open to write.
18. **`readlink(request)` answers `EINVAL` for every path, and no verb is called.** Reason: no vfs path is a link, and one answer for every path says nothing of what exists.

### The errno a program sees

19. **One table, `ERRNO_OF: Mapping[ErrorKind, Errno]`, gives the errno of a refused verb.** `errno_of(fact: ResultError, path: str) -> Errno` looks up `kind_family(fact.kind)` for the first failure. Its 25 rows:

    | vfs kinds | errno | Python raises |
    |---|---|---|
    | `not_found` | `ENOENT` | `FileNotFoundError` |
    | `wrong_kind` | `EISDIR` where the data's `kind` is `directory`, else `ENOTDIR` | `IsADirectoryError`, `NotADirectoryError` |
    | `unauthenticated`, `permission_denied`, `permission_denied.policy` | `EACCES` | `PermissionError` |
    | `invalid`, `invalid.unindexable_pattern`, `invalid.syntax` | `EINVAL`; `ENAMETOOLONG` where the path is over 1,024 bytes or a name in it over 255 | `OSError` |
    | `unaddressable` | `ENAMETOOLONG` | `OSError` |
    | `unsupported` | `ENOTSUP` | `OSError` |
    | `unrecognized` | `ENOSYS` | `OSError` |
    | `conflict`, `conflict.changed` | `ESTALE` | `OSError` |
    | `timeout` | `ETIMEDOUT` | `TimeoutError` |
    | `cancelled` | `ECANCELED` | `OSError` |
    | `budget_exhausted`, `budget_exhausted.truncated`, `budget_exhausted.authority` | `EIO` | `OSError` |
    | `unavailable`, `unavailable.backend`, `unavailable.schema`, `unavailable.integrity`, `unavailable.program`, `internal`, `replayed` | `EIO` | `OSError` |

    The lengths are measured on `normalize_path(path)` (`src/vfs/paths.py:592`). `WRITE_KINDS` is the frozenset of the six kinds only a change answers: `exists`, `not_empty`, `read_only`, `busy`, `cross_mount` and `unavailable.in_doubt`; part 4 moves each into the table. A kind in `WRITE_KINDS`, or one `kind_family` cannot name, answers `EIO`. A test holds each of the 31 members of `ErrorKind` (30 at `src/vfs/result_errors.py:125-166` and part 2's one) in exactly one of the two, so a new kind fails it until it is placed. Reason: one table that cannot drift, taken from the errno written beside each kind.
20. **A program sees the errno and nothing else of a refusal.** No message, path or data of a `ResultError` reaches it. A named caller cannot tell an absent file from one it holds nothing at: both are `ENOENT`. A file it may list and not read is `EACCES`. A caller with no name is `EACCES` wherever its verbs answer `vfs.unauthenticated` (EXECUTED, for three callers and five paths). Reason: a program learns what the caller's own verbs would tell it.
21. **`CallerFiles.evidence -> list[ResultError]` gives the refusals worth telling the caller**, from a `RefusalLog` of at most `LINE_FACTS`, 100 (`src/vfs/shell/host_components.py:58`, `:89`). A refused `read` or `ls` is kept. A refused `stat` is kept unless `is_stat_miss` names it. A `vfs.wrong_kind` that became a directory handle is not kept, and an `ESTALE` of decision 12 is kept as the shell keeps its own. Part 4 keeps refused changes and unsaved bodies in a second `RefusalLog` of `LINE_FACTS`, and `evidence` gives those facts before these. Part 6 decides what a `Run` shows. Reason: it is the line's rule (`src/vfs/shell/host.py:1060-1078`; `is_stat_miss`, `src/vfs/shell/invocation.py:433`). Some programs open files at their start that no caller stores: `rg` opens `/etc/gitconfig`, `sqlite3` opens `/dev/urandom` and pandas opens three paths under `/sys/fs/cgroup` (EXECUTED), so their runs keep those refusals.
22. **The provider returns an `Errno` for every refusal and raises none.** So wasiverse records no fault for a verb's answer. An exception that a verb raises is not caught: wasiverse records it as a `FileFault` and the program sees `EIO`. A `CancelledError` passes through, since wasiverse catches `Exception` alone. Reason: a fault then always means that vfs itself broke, and part 6 logs it.

### Paths

23. **A path reaches the verb as wasiverse sends it, and the provider adds no path rule.** wasiverse resolves a relative name, `.` and repeated slashes. It looks up each name a `..` climbs out of, one `stat` each (EXECUTED). vfs's own path rule then holds as for any caller. The names wasiverse refuses itself, listed above, are out of a program's reach: `/work/10:30.log` was listed and could not be opened (EXECUTED). The provider cannot change this, since it is never asked. The ask below would. A program that stops at its first error stops there: `du` of a folder that holds such a name exits 1 with no total, and `/bin` holds one, `:` (EXECUTED, the third probe). Part 6's page says so.
24. **A program sees no symbolic link**, by decisions 15 and 18.
25. **The root's reserved names answer a program as they answer its caller** (EXECUTED). `/bin/ls` reads its manual, `/dev/null` reads empty, `/dev/stdin` is `EINVAL` and `/proc` is `ENOENT`. A listing of `/trash` names each deleted entry's first folder as a directory, so a walk reaches every deleted file by its whole trash path. One kind is out of a walk's reach: where a deleted file and a deleted folder had one path, `/trash` names the file, and what was deleted below the folder answers only by its whole trash path. The paths wasiverse serves itself never reach the provider and hide the caller's files there for that program: `/usr/local/lib` and `/tmp/.home-wasiverse` for Python, `/usr/local` and `/dev` for Perl (READ, `crates/wasiverse/src/program.rs:526-640`).

### What a program is shown of a body

26. **A text file is shown as its content's UTF-8 bytes and a bytes file as its stored bytes**, and the program cannot tell them apart. A bytes file costs one `read` more, since the open asked `content`.
27. **No file is refused for its size and no directory for its count of names.** What ends a long read is a count of decision 7, part 5's deadline or the program's own memory.

### Plain functions

28. **`open`, `read_at`, `readdir_page` and `stat_path` are coroutines, and every other method is a plain `def`.** Reason: wasiverse closes the handles of a cancelled run from code that cannot wait, and drops a coroutine it is given there (EXECUTED). Part 4's `close` keeps this rule where `commit` is false, and may return an awaitable where it is true.

## What vfs asks of wasiverse

**Let a mount say that its provider joins no path onto a host folder, so that the names Windows would misread reach it.** Until then a program cannot open a vfs file such as `2026-12-22T10:00.log` or `aux.py`. This part does nothing in its place, and does not wait.

## Cost

The multiplier is the plan's 75,000 file calls a day. It is a ceiling here, since calls answered from memory make no verb call.

| What | Multiplier | Bound |
|---|---|---|
| A verb call | per file call that needs the store | one step, one row, 3 to 5 statements on SQLite for the grants the probe made (EXECUTED); at most 75,000 calls and 375,000 statements a day |
| Reading a file to its end | per open | `ceil(size / 1 MiB)` reads, at least 1; a read at the end costs none |
| A file read at scattered places, as `sqlite3` reads a database | per place outside the held window | one `read` of 1 MiB for a page of 4 KiB; 31 rows by an index of a 10.8 MB file cost 44 `read` calls and 44 MiB (EXECUTED); on SQLite each loads the whole body. Part 5's count and deadline end it. The direction is a window that starts small after a jump and grows while the program reads on |
| A listing | per page of 256 | one `ls`, 4 statements; 10,000 names are 40 |
| A listing of `/trash` | per page of 256, and per name deleted below | at most one `ls` more for each first name that has rows below it |
| `du` of a folder | per name | 2 `stat` (EXECUTED); 10,000 names are 20,001 verb calls, which part 5's count ends |
| `rg` over a folder | per folder | 24 `stat`, 2 `read` and 1 `ls` for a folder of one file (EXECUTED) |
| A pandas script from the image | per run | 4 `read` calls, 3 of them of absent paths (EXECUTED) |
| More than four files read in turn | per `read_at` | one `read` each time, since the window was dropped; part 5's count ends it |
| A stamp, through a session | per `read` | one row, put behind; no verb waits on it |
| Memory | per run | four windows of 1 MiB, and one small record for each open handle, at most part 5's `max_open_files` |

- **Inside the engine a window of a large body costs more than its own bytes** (READ, `src/vfs/storage/backends/database/slices.py:26-39`). SQLite loads the whole value for each window. Postgres reads only the window's chunks of a bytes body. For text it reads a prefix of up to four times the window's end under `pglz`, or the whole compressed value under `lz4`. So a text body of S bytes read to its end costs about S²/2W to S²/W of engine reads for windows of W bytes: nothing extra for a file under 1 MiB, and 1,024 loads of 1 GiB for a 1 GiB log on SQLite. The count of verb calls and the deadline bound it. The change that makes it proportional is [a storage spec of its own](../2026-12-16-a-deep-text-window-reads-only-its-own-bytes/spec.md).
- **A read waits on no writer, and no lock or transaction is held across a file call or a run.** Nothing is added to a write, an index pass or a rebuild.

## Security

- **What it reaches, as whom**: `read`, `stat` and `ls`, as the authority fixed when the provider was made. A program sends paths and offsets, never an authority. It reaches no host path, since part 6 passes no grant and no `root`.
- **A rights change is met at the next fetch.** A window fetched before a revoke stays readable through its handle until it is dropped, at most 4 MiB a run, as an open file outlives a change of mode on POSIX.
- **The statements of a verb can differ by what a hidden path holds**: 5 at a hidden file and 4 at an absent one (EXECUTED). That is the verb's own, open to the caller without a program. A program can repeat it only up to part 5's count.

## Left as it is

The kernel, the verbs, `Router`, `RefusalLog`, the path rules, and the shell's own reading of files, which reads a whole body at each open.

## Tests

Each is written and seen failing before its code, counts calls and never reads a clock. In `tests/programs/test_caller_files.py`, on a file system in memory, calling the methods directly with no program, a counting `charge` and a recording router:

- `test_an_open_is_one_read_of_the_first_window`: the columns, the range, and a `Stat` of `size_bytes` and nanoseconds.
- `test_a_small_file_read_to_its_end_is_one_verb_call_and_one_charge`: `open`, `stat_handle`, two `read_at`, `close`.
- `test_a_large_file_is_read_one_window_at_a_time`, marked `slow`: 3 MiB and 1 byte, a two-byte character across an edge, read 65,536 bytes a call; 4 reads, 4 charges, the digest equal; read again 1,024 bytes a call, still 4.
- `test_a_seek_reads_the_one_window_that_holds_it`: the range asked starts at a multiple of `WINDOW_BYTES`; `test_a_bytes_file_is_read_from_its_data_column`, 2 reads.
- `test_a_file_read_backward_reads_each_window_a_bounded_number_of_times`: 3 MiB, 65,536 bytes a call, at most two `read` calls for each window.
- `test_a_later_window_is_asked_of_windows`: two recording routers; the open is the first's and every later window the second's, a bytes file's first body among them; with no `windows`, all are the first's.
- `test_a_file_changed_between_windows_answers_estale`: rewritten, deleted, replaced by a directory, and its grant revoked; `ESTALE` each time, and the held window still answers.
- `test_a_window_without_the_byte_asked_for_answers_eio`: a router whose second read holds no body.
- `test_a_fifth_window_drops_the_one_used_least_recently`: the first handle's next read is one more `read`.
- `test_nothing_but_windows_is_remembered`: two opens, two stats and two listings of one path are six verb calls, and an absent path asked twice is two.
- `test_a_file_with_no_size`: a router's row with a short body and no size opens at the body's length; one with a full window, and a bytes row, `EIO`; a row with no body, 0.
- `test_opening_a_directory`: with `folder_only`, one `stat` and its time; without, one `read` and time 0; `/dev` without, one `read` and one `stat`; `/dev/null/x`, the same two and `ENOTDIR`; `read_at` on the handle `EISDIR`; a file with `folder_only` `ENOTDIR`.
- `test_a_listing_is_one_ls_a_page`, marked `slow`: 10,000 names at 256 a page, 40 `ls`, each name once.
- `test_a_listing_cut_short_answers_eio`: a router's page with the truncated fact and no `next_after`; the fact is in `evidence`.
- `test_a_listing_of_the_trash_is_a_tree`: 600 files deleted below one folder; two of one name in different places; `/src/old.py`, `/src-old/a.py`, `/src.txt` and then `/src` deleted; at 2 and at 256 names a page, each name once, every listed name answers `stat`, a cursor sent twice gives one page, and the `ls` calls and charges are counted and equal.
- `test_stat_path_is_one_stat`: a directory, a file and a file held at `list`, for each value of `follow_symlinks`; a time before 1970 is 0.
- `test_calls_answered_from_memory_make_no_verb_call_and_no_charge`: `stat_handle`, `close`, `set_flags`, `sync`, `readlink`, a read at the end.
- `test_a_refused_charge_is_the_answer_and_calls_no_verb`.
- `test_the_write_half_answers_erofs_with_no_verb_call`.
- `test_every_error_kind_is_in_the_errno_table_or_is_a_write_kind`: 25 and 6, disjoint; an unknown child of a known kind takes its parent's row.
- `test_a_file_the_caller_cannot_see_answers_as_an_absent_one`: a caller with grants, one with none and one with no name, at a file, a directory, a listed file, a hidden file and an absent path; a policy's denial is `EACCES`.
- `test_a_path_vfs_refuses_answers_einval_or_enametoolong`.
- `test_the_roots_reserved_names_answer_as_the_verbs_do`: the paths of decision 25.
- `test_each_file_call_is_a_step_and_a_row_beneath_its_exec`: an async tool of the test makes the provider and calls it; run by `exec`, by a line, where each step's `via` is that line, and by a session, where each row names the session and turn and the file has one stamp.
- `test_a_later_window_leaves_no_stamp`: through a session, with the guard as `router` and the file system as `windows`, a file rewritten between two windows answers `ESTALE`, the stamp still names the version opened, and the session's own write is refused `vfs.conflict.changed`.
- `test_evidence_keeps_refused_reads_and_listings_and_not_stat_misses`: with the directory open that is not kept and the `ESTALE` that is.
- `test_a_verbs_exception_passes_through`: `RuntimeError` and `CancelledError`.
- `test_only_the_four_calls_that_ask_the_store_are_coroutines`.
- `test_the_mount_is_read_only_at_the_root`: `kind` is `"handles"`; and `test_no_module_imports_the_bare_name_mount_from_wasiverse`.

In `tests/programs/test_caller_files_runs.py`, through `shared_wasiverse().run_async` with `caller_mount`:

- `test_jq_reads_a_json_file`, marked `programs("jq")`: prints `41` with two verb calls and no fault.
- `test_awk_reads_a_large_file_by_windows`, marked `programs("awk")` and `slow`: 3 MiB in 3 verb calls.
- `test_a_word_reads_only_what_its_caller_can`, marked `programs("utils")`: `rev` of a hidden file exits 1, prints none of it, and records no fault.
- `test_a_cancelled_run_cancels_its_verb_and_closes_its_handle`, marked `programs("awk")`: a router holds the `read` of a second window; the cancel reaches that `read`, and the provider then holds no handle.
- `test_python_reads_lists_and_stats_as_the_caller`, marked `programs("python")` and `slow`: the five paths of the second probe as its three callers, in one script each.

## Scope

In: `src/vfs/programs/caller_files.py`, holding `CallerFiles`, `caller_mount`, `OpenHandle`, `mtime_ns`, `errno_of`, `ERRNO_OF`, `WRITE_KINDS`, `WINDOW_BYTES`, `HELD_WINDOWS`, `READ_COLUMNS`, `DATA_COLUMNS`, `STAT_COLUMNS` and `LIST_COLUMNS`; `tests/lint/test_code_shape.py`, where `vfs.programs.caller_files` joins the rung of `vfs.caller_rights` in `LAYERS`, above `vfs.shell`, whose router and refusal log it uses, and below the catalogue and the file system; the two test files, and `tests/support/caller_files.py`, the recording router and the counting charge they share.

Out:

- Every change to a file, and what a write does with `vid`: part 4.
- The figure of each count, the function `charge`, the deadline and the count of runs alive: part 5.
- The call of `run_async`, which `router` and which `windows` are handed, and what a `Run` shows of `evidence` and of faults: part 6. It leaves `sort_readdir` off, since with it on wasiverse holds a whole directory's names (READ, `crates/wasiverse-wasi-p1/src/syscalls/fd/dir.rs:151-188`).
- What an errno a policy's question answers: part 14, which adds its rows to `ERRNO_OF`.
- The engine's reads of a deep window: the storage spec named under Cost.

## What the docs must say

The docstrings of `caller_files.py` say which verb each file call is, what a window is, and that a program sees what its caller's verbs show. No page changes here, since no caller meets a program before part 6. Part 6's page carries the errno table and the names a program cannot open.

## Not checked

- Postgres. Statements were counted on SQLite alone, and the engine's reads of a deep window were read, not measured.
- A file moved between two windows. A rewrite was run here, and a delete and a revoke by the review.
- The write half's `EROFS`, which no program meets on a read-only mount.
- A listing of `/trash` on Postgres. Its paths are kept in byte order there too (READ, `src/vfs/models/rows.py:192-197`).

## Choices to confirm

1. **The protocol.** The side taken: by handle. The other side answers by path: less code, one whole read an open and one whole listing.
2. **What an open reads.** The side taken: the first window. The other side is a `stat` at the open and a `read` at the first `read_at`, two verb calls for every file read and no body fetched for a file opened and never read.
3. **Every `stat` a verb.** The side taken: yes, as the plan's choice 3. The other side answers a `stat` from the page just listed, which saves one call a name and hides the `stat` from a policy.
4. **A file changed between windows.** The side taken: `ESTALE`. The other side reads on in the new version, and can hand a program a body that never existed.

## One line

A program's files are one handle provider mounted at `/`, each of whose calls that needs the store is one `read` of a 1 MiB window, one `stat` or one `ls` page, awaited where the call arrives and so judged and logged as the caller's own, pinned to the version it opened, and answered as one errno from a table that cannot drift.

## Built

Built on 2026-12-22. Departures: a page left with no name is passed over in every folder and not in `/trash` alone, with a charge for each `ls` (decisions 8 and 14), since wasiverse ends any listing at such a page; no ordinary folder is known to give one.

A listing cuts each row's name by the folder's canonical spelling, and answers `ENOTDIR` for a folder that became a file while it was open (decision 14). By the spelling as sent, a folder named in another Unicode form gave wrong names.

A folder opened without `folder_only` whose refusal names no kind, `/dev` or `/mcp`, has the time of the `stat` that was asked (decision 9).

The trash of a mount, such as `/trash/data`, is given as a tree as `/trash` is (decision 14, closed after [the code review](code-reviews/part-3-code-review.md)). `ls` of it answers rows at every depth, so each name was listed once for each file deleted below it. `test_a_listing_of_a_mounts_trash_is_a_tree` holds it.

A storage that names no version and no hash is held to the size and the time its open saw (decision 12, closed after the same review). `test_a_file_with_no_version_and_no_hash_is_held_to_its_size_and_time` holds it.
