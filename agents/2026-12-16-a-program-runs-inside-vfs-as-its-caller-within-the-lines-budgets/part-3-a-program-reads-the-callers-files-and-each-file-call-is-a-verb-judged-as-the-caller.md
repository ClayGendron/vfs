# A program reads the caller's files, and each file call is a verb judged as the caller

A draft, written on 2026-12-16. It is not reviewed, and nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `e0e4d761`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 3 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Programs run inside vfs". It is written from decisions 4, 5, 7, 9 and 11 of [the Python guest](../2026-11-25-the-python-guest-runs-over-wasi-python-as-the-caller/spec.md), read as evidence of intent, and from wasiverse as built. A line marked READ was read in the named file. A line marked EXECUTED was run by one of four probes under [probes/part-3/](probes/part-3/), each beside its output: [what each program asks a provider for](probes/part-3/part_3_what_each_program_asks_a_handle_provider_for.py) (the first probe), [what `read`, `stat` and `ls` answer](probes/part-3/part_3_what_read_stat_and_ls_answer_a_provider_as_the_caller.py) (the second), [a prototype provider run by Python and Perl](probes/part-3/part_3_a_prototype_provider_over_vfs_verbs_run_by_python_and_perl.py) (the third), and [what a writable mount is sent for an open to write](probes/part-3/part_3_what_a_writable_handle_mount_is_sent_for_an_open_to_write.py) (the fourth).

## The outcome wanted

A program wasiverse runs reads the caller's files through one object, and that object answers every file call by a vfs verb called as the caller.

```
$ python3 -c "print(open('/work/a.txt').read())"   # one read of /work/a.txt as the caller
$ python3 -c "import os; print(len(os.listdir('/work/many')))"   # one stat, then one ls a page of 256
10000
$ python3 -c "open('/private/hidden.txt')"   # a file the caller holds nothing at
FileNotFoundError: [Errno 44] No such file or directory   # the same as a file that is absent
```

- **Each file call that needs the store is one verb call**, `read`, `stat` or `ls`, as the caller. Each is a policy step and a row of the call log beneath the row of the `exec` that started the run.
- **A read costs what the program reads.** A file is read a window of 1 MiB at a time, and a directory a page at a time. The end of a file, a `fstat` and a `close` cost no verb call.
- **A program learns what the caller's verbs would tell it, and nothing more.** A file the caller may not see answers `ENOENT`, exactly as an absent one does.
- **A file changed while a program reads it answers `ESTALE`.** A program never reads a body mixed from two versions.

No caller sees this until part 6 runs a word.

## Builds on

- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, drafted and not built, built first: the dependency on wasiverse, the package `src/vfs/programs/`, the marker `programs(*names)` and the tiers of its decision 27 (the provider is covered by direct calls with no program; `utils` and `jq` run end to end for reads).
- **wasiverse as built at `b79f2eb`**, relied on as it stands:
  - The handle protocol: `HandleFileProvider` with `open`, `read_at`, `write`, `set_size`, `set_flags`, `stat_handle`, `sync`, `close`, `readdir_page`, `stat_path`, `mkdir`, `unlink`, `rmdir`, `rename` (READ, `python/wasiverse/_types.py:139-170`), mounted by `HandleMount(provider, guest, writable=)` (`:193`). An optional method such as `readlink` is called with the raw request where the provider has one, and answers `ENOTSUP` where it has none (READ, `_mounts.py:1029-1031`).
  - Under `run_async` each method may be a coroutine; the adapter catches `Exception` and not `BaseException`, maps an `OSError` by its errno, records any other exception as a `FileFault` and answers `EIO` (READ, `_mounts.py:1092-1108`). A returned `Errno` member is answered as itself with no fault (READ, `:1035-1036`).
  - A `Stat` is `kind` (`file` or `dir`), `size` and `mtime_ns` (READ, `_types.py:113-119`; checked at `_mounts.py:107-119`).
  - A mount at `/` requires `root=False`, the default (READ, `_validate.py:116-119`).
- **wasiverse's specification 222**, reviewed and not built. Decision 14 is relied on, in short: "a provider never learns the directory; every path it receives is absolute". This part needs no change if 222's build differs: before 222 a relative name already reaches the provider absolute, resolved against `/` (EXECUTED by wasiverse's record, section 1), and after it, resolved against the run's directory.
- **Spec 5, on this branch**: the session's guard as a line's router (part 8 decision 27); the shell's `Router` protocol (`src/vfs/shell/invocation.py:91`); the root's reserved names (part 2; `src/vfs/paths.py:66-72`); the trash view (part 17).
- **[The plan](plan.md)**: its row for part 3 and the seams "Part 3 and part 4" and "Part 5 and parts 3, 4 and 6".

## What this part asks of wasiverse

1. **Stable inode numbers.** The handle adapter gives `fstat` an inode drawn from the call's sequence number, so two `fstat` calls of one open file disagree and neither matches `stat` of its path, and it gives each directory entry an inode drawn from its name alone, so `a.txt` in two folders has one inode (READ, `_mounts.py:1054`, `:1058`; EXECUTED, the fourth probe). A program that compares inodes, to tell whether two names are one file, is misled. vfs cannot set an inode through the protocol. While this is not met, this part does nothing: no program the probes ran read a wrong byte for it.

## Terms

The plan's terms hold: a program, a run, the provider, a file call, the line's budgets. This part adds five.

- **The read half**: the provider's answers to `open` for reading, `read_at`, `stat_handle`, `readdir_page`, `stat_path`, `close`, `set_flags`, `sync` and `readlink`. Part 4 adds the write half.
- **A handle**: the number the provider gives an open file or directory, from 1 upward within one provider.
- **A window**: the bytes of a file one `read` fetched, kept on its handle, with the byte offset it starts at.
- **The router**: the object the provider calls verbs on: the kernel, or a session's guard. Part 6 chooses which.
- **A charge**: one call of the function the provider is handed, made before each verb call, which part 5 makes.

## What the code does today

### vfs

- **`read` takes a byte range.** `range=(offset, length)` with `columns` naming one of `content` or `data`; a text range snaps outward to UTF-8 character edges, and each row stamps `range_start` and `range_length` (READ, `src/vfs/base.py:1859-1866`). EXECUTED, the second probe, part B: `(1048576, 4)` across a two-byte character answered `range_start` 1048575 and `range_length` 5; a range past the end answered length 0; `size_bytes` of a text file is its length in UTF-8 bytes. A ranged read also answers `version`, `vid`, `content_hash` and `updated_at` when asked (parts A and C).
- **One read cannot name both body columns with a range** (EXECUTED, part C: `vfs.invalid`). A bytes body asked for `content` answers its row with no body, and `data` with a range answers its bytes. `version=` cannot be combined with a range (part D: `vfs.invalid`).
- **`ls` pages.** `limit` and `after` list one page, `next_after` is set while rows may follow, and a key that names no child answers `vfs.invalid` (READ, `src/vfs/base.py:1972-2018`; EXECUTED, part E: 10,000 children in 40 pages of 256).
- **Each verb answers rights by kind.** For a named caller, a path held below `list` answers `vfs.not_found`, as an absent path does; a path held at `list` answers `stat` and `ls` with a bare row and `read` with `vfs.permission_denied`; a caller with no name below `read` answers `vfs.unauthenticated` at every path, present or absent; a directory answers `read` with `vfs.wrong_kind` (EXECUTED, part A).
- **The path gate.** `normalize_path` folds to NFC, strips blanks around each segment and resolves `.` and `..`; `validate_path` refuses control and format characters and a path over 1,024 or a segment over 255 UTF-8 bytes, each `vfs.invalid` (READ, `src/vfs/paths.py:584-651`; EXECUTED, part G). Names are case-sensitive.
- **The root's names** (EXECUTED, part F, as a named caller): `/` lists `bin`, `dev`, `mcp`, `trash` and the caller's own directories; `/dev` lists `null`, `stderr`, `stdin`, `stdout`; `/dev/null` reads empty; `/dev/stdin` answers `read` with `vfs.invalid`; `/proc` answers `vfs.not_found`; `/.vfs` answers `vfs.invalid`.
- **What a call costs** on SQLite, warm, for a named caller: a ranged read of 1 MiB, 3 statements; a `stat`, 3, or 4 for an absent path; an `ls` page of 256, 4 (EXECUTED, part I).
- **The shell's precedents.** A line reads a file by one whole `read` at its first open, pins the open to the version and hash it saw, and refuses a later chunk of another version (`OpenFileCache`, `src/vfs/shell/host_components.py:146-239`; `_Seen`, `:136`). A line lists a page of `LISTING_PAGE`, 1,000, rows at a time (`src/vfs/shell/host.py:198`). A line keeps read and listing refusals as warnings and not stat refusals (`src/vfs/shell/host.py:1031-1052`), in a `RefusalLog` of at most `LINE_FACTS`, 100 (`host_components.py:53`, `:82-133`). A verb's kind becomes a Unix error by one table (`_HOST_ERROR_TABLE`, `src/vfs/shell/invocation.py:57-69`), and `vfs.wrong_kind` reads `is_a_directory` where its data names a directory (`host_components.py:128-130`).
- **A call's row, its session and its `via` are context variables** (`src/vfs/call_ids.py:115-119`, `src/vfs/decisions.py:248`). EXECUTED, part H: a verb called from a coroutine sent from a plain thread's loop by `run_coroutine_threadsafe` had no parent; the same verb, run in a task made with `context=` a copy of the context taken inside the outer call, had the outer call as its parent.
- **`ErrorKind` has 30 members today** (`src/vfs/result_errors.py:125-166`); part 2 adds `vfs.unavailable.program`.

### wasiverse at `b79f2eb`, as programs use it

EXECUTED, the first probe, with a recording provider over an in-memory tree:

- **The path protocol reads whole and lists whole.** `sha256sum` of a 3 MiB file made one `read` of 3,145,728 bytes; 600 children made one `list`, kept and sliced (READ, `_mounts.py:785-830`), held against a staging limit (`:305-322`).
- **The handle protocol reads in ranges and lists in pages.** `sha256sum`, Python and Perl read a 3 MiB file as `read_at` calls of 65,536 bytes; Python's `open().read()` of a 13-byte file asked `read_at(0, 14)` then `read_at(13, 1)`; `rev` asked `(0, 13)` then `(13, 32)`. Every program asked `readdir_page` with `max_entries` 256 and passed back the cursor the provider gave.
- **Common acts.** A plain open is `open(path, access="ro")`; a directory, or a path ending `/`, adds `directory` or `folder_only`; `os.stat` and `os.path.exists` are one `stat_path` each; `du` asks `stat_path` twice a child; `realpath` asks `readlink` of each component; `pd.read_csv` made 16 `stat_path` calls of `/usr/...` and zoneinfo paths and 3 opens under `/sys/fs/cgroup` before the file's.
- **Paths arrive resolved.** `/work/./a.txt`, `/work//a.txt` and `/work/sub/../a.txt` each reached the provider as `/work/a.txt`.
- **A read-only mount is refused by wasiverse first.** Python's `open(path, "w")` and `os.mkdir` on a read-only `HandleMount` answered `EPERM` with no provider call (EXECUTED, the first and third probes).
- **An open to write sends no write of 0 bytes.** On a writable `HandleMount`, `open(path, "w")`, a write and a close arrived as `open(create, truncate, access="wo")`, one `write` of 5 bytes at offset 0, and `close(commit=True)` (EXECUTED, the fourth probe).
- **wasiverse serves some paths itself.** For Python, `/usr/local/lib` holds its library; for Perl, `/usr/local` and, where no mount is at `/dev`, a `/dev` holding `null`; for every program, an empty read-only `$HOME` at `/tmp/.home-<16 hex>` (READ, `_runner.py:414-434`, `:466-509`). EXECUTED: Perl opened `/dev/null` with no provider call.
- **Importing `Errno`, `HandleMount` and `Stat` loads no engine** (EXECUTED, the fourth probe).

## The problem

A program's reads must be the caller's reads, or a program is a way round a grant. They must also cost what they return: the plan assumes 1,500 runs a day of about 50 file calls each, beside 150,000 other verb calls. A provider that reads a whole body at every open turns `head` of a 1 GB file into a 1 GB fetch held in memory; one that lists a whole directory makes a directory of thousands of children one unbounded listing. One that loses the call's context makes 75,000 verb calls a day rows with no parent, judged with no line and filed under no turn.

## Decisions

### The shape

1. **The provider is a `HandleFileProvider` whose methods are coroutines, mounted by `HandleMount` at `/`.** Reason: the handle protocol hands the provider a range for each read and a page for each listing, where the path protocol reads a whole body at each open and a whole directory at each listing (EXECUTED). It also serves part 4: an open to write arrives as one open with its flags and no write of 0 bytes (EXECUTED). Coroutines, because verbs are coroutines of the file system's loop and the plan's seam has part 6 hop each call there. Mounted at `/`, a program's path is the vfs path. Precedent: the Python guest's decision 4 mounted one provider at `/`. Choice 1 gives the other side.
2. **The module is `src/vfs/programs/provider.py`, and the provider is `CallerFiles(router: Router, authority: Authority, *, charge: Callable[[], Errno | None])`.** `Router` is the shell's protocol (`src/vfs/shell/invocation.py:91`), which already names `read`, `stat` and `ls` with the arguments used here. The authority is fixed when the provider is made, and nothing a program sends changes it. Reason: one object per run, holding who the caller is and nothing else of the kernel; the plan's row says the provider calls the public verbs through the router it is handed and changes nothing of the kernel.
3. **`caller_mount(files: CallerFiles) -> HandleMount` returns `HandleMount(files, "/", writable=False)`.** Part 4 makes it `writable=True` when it adds the write half. Reason: until part 4, wasiverse itself refuses every open to write and every `mkdir` with `EPERM`, before any provider call (EXECUTED).
4. **The provider runs every verb in the context of the call that made it.** `__init__` takes `contextvars.copy_context()`. Each verb call is awaited as `asyncio.get_running_loop().create_task(coro, context=self._context.copy())`, on whatever loop runs the method. Part 6 makes the provider inside the call of `exec`, on the file system's loop. Reason: the call's row, its session and its `via` are context variables, and a coroutine sent across loops from a pool's thread does not carry them (EXECUTED, part H). A fresh copy for each call keeps one call's settings from leaking into the next. A cancel of the method cancels the task it awaits, so part 5's deadline reaches the verb.
5. **Each verb call is one policy step and one row of the call log, whose parent is the row of `exec`.** Its `via` is the `exec` call's own, held in the context: the line that ran the word, or `None` for a direct call. Through a session the router is the session's guard, so a program's reads are remembered as a line's are. Reason: the plan's choice 4; spec 5 part 8 decisions 8 and 21, where a script's verbs keep the call's `via` and sit beneath its row.
6. **The provider calls `charge()` once before each verb call it makes, and never otherwise.** A charge that returns an `Errno` is the file call's answer, and no verb is called. Part 5 makes the function and names the count and the errno; this part's tests hand a counting double. Reason: the plan's seam has parts 3 and 4 charge each file call and part 5 own every figure; a file call answered from memory touches no store and is not charged by this part.

### Each file call

7. **Each call of the protocol maps to at most one verb call:**

    | wasiverse calls | vfs does |
    |---|---|
    | `open` for reading, with neither `directory` nor `folder_only` | one `read` of the first window (decision 8) |
    | `open` with `directory` or `folder_only` | one `stat` (decision 9) |
    | `open` with `create`, `truncate`, `exclusive`, `append`, or `access` other than `"ro"` | `EROFS`, no verb; part 4 replaces it |
    | `read_at` inside the handle's window, or at or past the end | nothing (decision 10) |
    | `read_at` outside the window | one `read` of a window there (decision 10) |
    | `stat_handle`, `close`, `set_flags`, `sync` | nothing |
    | `readdir_page` | one `ls` of one page (decision 13) |
    | `stat_path` | one `stat` (decision 14) |
    | `readlink` | `EINVAL`, no verb (decision 17) |
    | `write`, `set_size`, `mkdir`, `unlink`, `rmdir`, `rename` | `EROFS`, no verb; part 4 replaces them |

    Reason: every answer that needs the store is a verb as the caller, and nothing else is.
8. **An open for reading is one `read` of the path with `READ_COLUMNS` and `range=(0, READ_WINDOW)`.** `READ_COLUMNS` is `{"content", "source", "size_bytes", "version", "content_hash", "updated_at"}`; `vid` comes with `version` (EXECUTED). A row of source `text` gives the handle a window of its content's UTF-8 bytes from `range_start`. A row of source `bytes` gives a handle with no window. `vfs.wrong_kind` whose data names a directory gives a directory handle, `Stat("dir", 0, 0)`. Any other refusal is the errno of decision 18. The handle's `Stat` is `Stat("file", size_bytes or 0, mtime_ns)`, where `mtime_ns` is `updated_at` in microseconds since the epoch in UTC, times 1,000, as the shell's `_micros` reads a time (`src/vfs/shell/host.py:1099`). Reason: one call answers whether the path is a file, its size, its version and, for the median file of 4 KB, its whole body (EXECUTED, the third probe: Python's read of a small file cost one verb call). Choice 2 gives the other side.
9. **An open with `directory` or `folder_only` is one `stat` with `STAT_COLUMNS`, `{"path", "kind", "size_bytes", "updated_at"}`.** A directory gives a directory handle with its `mtime_ns`. A file answers `ENOTDIR`. A refusal is decision 18's errno. Reason: a program that names a directory, or a path ending `/`, asks for no body.
10. **`read_at(handle, offset, max_bytes)` answers from the window, or fetches one window at `offset`.** A directory handle answers `EISDIR`. An `offset` at or past the size answers `b""` with no verb, so the end of a file costs nothing. A range the window covers is sliced from it. Otherwise one `read` asks the source's columns (`READ_COLUMNS`, or `DATA_COLUMNS`, the same with `data` for `content`) with `range=(offset, READ_WINDOW)`, and the window is replaced by its body from `range_start`. The answer is at most the bytes from `offset` to the window's end or the file's end, a short read POSIX allows and every program the probes ran loops on. Reason: a range costs what it returns (EXECUTED: Python's whole read of a 3 MiB file cost 4 verb calls, a seek and a read of 100 bytes 2, and a two-byte character across a window's edge read back unchanged).
11. **Every window must come from the version the open saw.** A fetched row whose `version` and `content_hash` are not the open's answers `ESTALE`, and the window is not replaced. Reason: one read must not mix two bodies; the shell's `_Seen` pins an open to its version and hash, since a version alone does not name a file (`src/vfs/shell/host_components.py:136-139`). EXECUTED, the third probe: a file rewritten after the first window answered Python `OSError` 72. Choice 5 gives the other side.
12. **`READ_WINDOW` is 1 MiB, and at most `HELD_WINDOWS`, 4, windows are kept at once in one provider.** Past four, the window used least recently is dropped; its handle keeps its version and size and fetches again when next read, under decision 11. Both are module constants, as `LISTING_PAGE` and `READING_BYTES` are of the shell, and neither is a line's budget. Reason: 1 MiB reads the deployment's median and mean file (4 KB; 0.3 to 0.7 MB) in one call; four windows bound the provider to about 4 MiB a run however many files are open, a figure part 5 counts in its memory product.
13. **`readdir_page(handle, cursor, max_entries)` is one `ls(path, after=cursor, limit=max_entries, columns=LIST_COLUMNS)`.** `LIST_COLUMNS` is `{"path", "kind"}`. Each row becomes `(name, "dir")` for a directory and `(name, "file")` otherwise; the next cursor is `str(next_after)`, or `None` when none is set. A cursor `ls` refuses answers `EINVAL`. A `max_entries` below 1 answers `EINVAL` with no verb. Nothing of a page is kept after it is answered. Reason: one page is one judged read, checked against the caller's rights afresh, as a line's listing is (EXECUTED: 10,000 children cost one `stat` and 40 `ls` calls).
14. **`stat_path(path, follow_symlinks=)` is one `stat` with `STAT_COLUMNS`, and `follow_symlinks` is not read.** The answer is `Stat("dir" or "file", size_bytes or 0, mtime_ns)`; a bare row has size and time 0. Reason: vfs keeps no links, so following one changes nothing.
15. **The handle's record is `Opened`, a dataclass with `slots=True`**: `path`, `kind`, `size`, `mtime_ns`, `version`, `vid`, `content_hash`, `source`, `window`, `window_start`. Part 4 reads `vid` and `version` from it to guard a write. An unknown handle answers `EINVAL`. Reason: the plan's seam requires that the version a path was read at reach the write.
16. **`close` drops the handle and its window, and reads `commit` for no read handle.** Part 4 decides what `commit` means for a write handle.
17. **`readlink(request)` answers `EINVAL`, "not a symbolic link", for every path, with no verb call.** Reason: no vfs path is a link; one answer for every path tells a program nothing about what exists. EXECUTED: `realpath` answered and `readlink` exited 1, as GNU's does for a file that is no link.

### The errno a program sees

18. **One table, `ERRNO_OF: Mapping[ErrorKind, Errno]`, gives the errno of a refused verb, and its key is `kind_family` of the first failure's kind.** Its 25 read rows:

    | vfs kinds | errno |
    |---|---|
    | `not_found` | `ENOENT` |
    | `wrong_kind` | `EISDIR` where the data's `kind` is `directory`, else `ENOTDIR` |
    | `unauthenticated`, `permission_denied`, `permission_denied.policy` | `EACCES` |
    | `invalid`, `invalid.unindexable_pattern`, `invalid.syntax` | `EINVAL`; `ENAMETOOLONG` where the normalized path is over 1,024 bytes or a segment over 255 |
    | `unaddressable` | `ENAMETOOLONG` |
    | `unsupported` | `ENOTSUP` |
    | `unrecognized` | `ENOSYS` |
    | `conflict`, `conflict.changed` | `ESTALE` |
    | `timeout` | `ETIMEDOUT` |
    | `cancelled` | `ECANCELED` |
    | `budget_exhausted`, `budget_exhausted.truncated`, `budget_exhausted.authority` | `EIO` |
    | `unavailable`, `unavailable.backend`, `unavailable.schema`, `unavailable.integrity`, `unavailable.program`, `internal`, `replayed` | `EIO` |

    `WRITE_KINDS` is the frozenset of the six kinds only a change answers: `exists`, `not_empty`, `read_only`, `busy`, `cross_mount`, `unavailable.in_doubt`. Part 4 moves each into the table with its errno. A kind in `WRITE_KINDS`, or a family `kind_family` cannot name, answers `EIO`. A test holds every member of `ErrorKind` in exactly one of the table and `WRITE_KINDS`, so a new kind fails it until it is placed. `replayed` is never a failure; its row keeps the table total. Reason: one drift-checked table, as the Python guest's decision 9 asked and `_HOST_ERROR_TABLE` does for a line; the errno comment beside each kind is the source (`src/vfs/result_errors.py:125-166`). The budget kinds answer `EIO` here because they are a verb's own budget; part 5's charge answers a run's file-call count with its own errno.
19. **A program sees the errno and nothing else of a refusal.** No message, path or data of a `ResultError` reaches it. So a named caller cannot tell an absent file from one it holds nothing at: both are `ENOENT` (EXECUTED, the third probe: `carol`, with no grant, saw `ENOENT` at five paths that hold a file, a directory and nothing). A file the caller may list and not read is `EACCES`, and `stat` shows it as a file of size 0, as the verbs answer. A caller with no name below `read` sees `EACCES` at every path. Reason: a program learns what the caller's own verbs would tell it.
20. **The provider keeps the refusals of `read` and `ls` as evidence, and not those of `stat`.** `CallerFiles.evidence` is a `RefusalLog` (`src/vfs/shell/host_components.py:82`) of at most `LINE_FACTS`. Part 6 decides whether a `Run` carries it. Reason: the line's rule (`src/vfs/shell/host.py:1031-1052`); a `stat` of an absent path is how a program asks whether it exists, and Python's start makes 16 of them.
21. **The provider raises nothing for a verb's answer.** It returns an `Errno` member, so wasiverse records no fault (READ, `_mounts.py:1035-1036`). An exception a verb raises is not caught: wasiverse records it as a `FileFault` and answers `EIO`, and part 6 decides what the caller is told. A `CancelledError` passes through, since wasiverse catches `Exception` alone.

### Paths

22. **A path reaches the verb as wasiverse sends it, and vfs's gate is the only path rule.** wasiverse resolves `.`, `..` and repeated slashes before the provider (EXECUTED), and a path ending `/` arrives with `folder_only`. A path not beginning `/` is given one. So the gate's rules hold for a program as for any caller: NFC folding, blanks stripped around a segment, case kept; a control or format character is `EINVAL`, an over-long path `ENAMETOOLONG` (decision 18); `/.vfs` is `EINVAL`. Reason: one path rule in vfs; a second, in the provider, could disagree with it.
23. **A program sees no symbolic link.** `stat_path` ignores `follow_symlinks` (decision 14) and `readlink` answers `EINVAL` (decision 17). Creating a link is not in the protocol's 14 calls.
24. **The root's reserved names answer a program as they answer its caller** (EXECUTED, part F and the third probe). `/bin` lists what the catalogue serves the caller (parts 6 and 7 add the wasiverse words); `/dev/null` reads empty; `/dev/stdin` is `EINVAL`, since a program's standard input is its descriptor 0 and no file; `/proc` is `ENOENT`; `/trash` holds deleted entries at their trash paths. The paths wasiverse serves itself (`/usr/local/lib` for Python, `/usr/local` and `/dev` for Perl, the empty `$HOME`) never reach the provider: for that program they hide the caller's files of the same names, and cost no verb call. Reason: the provider adds no rule of its own; what wasiverse serves holds no caller's data and is read-only.

### What a program is shown of a body

25. **A text file is shown as its content's UTF-8 bytes, and a bytes file as its stored bytes, and the program cannot tell them apart.** `size` is `size_bytes`, the UTF-8 length of a text body (EXECUTED). A bytes file costs one more `read`, since the open's read asked `content` (decision 8). Reason: a program reads bytes; the source is vfs's own record of how a body was written.
26. **No file is refused for its size.** A file larger than any window is read window by window, and a directory of any size page by page. What ends a long read is part 5's count of file calls, its deadline, or the program's own memory. Reason: no designed scale cap; the path protocol's staging limit is not in the handle protocol (READ, `_mounts.py:950-1108`).

## Cost

The multiplier is the verb call: about 150,000 a day, 20 a second at peak. The plan assumes 1,500 runs a day of 50 file calls each.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| A file call | per file call | at most one verb call, one policy step, one row; 3 or 4 statements (EXECUTED, part I) | the plan's 75,000 file calls a day are at most 75,000 verb calls, about 300,000 statements, all reads; at peak about 10 a second, 40 statements |
| Reading a file to its end | per file read | `ceil(size / 1 MiB)` reads, at least 1; the end, `fstat` and `close` cost none | the median 4 KB file, 1 read; Python's measured ratio of file calls to verb calls: 5 to 1, 53 to 4 for 3 MiB (EXECUTED) |
| A listing | per page of 256 | 1 `ls`, 4 statements, at most 256 rows | a directory of 10,000 children: 1 `stat` and 40 `ls` (EXECUTED) |
| `du` of a directory | per child | 2 `stat` calls (wasiverse's `du` asks twice) | 20,001 verb calls for 10,000 children; part 5's count ends it (choice 3) |
| Python's start with pandas | per run | 16 `stat` and 3 `read` calls of paths no caller stores (EXECUTED) | each `vfs.not_found`, 3 or 4 statements |
| Memory | per run | at most 4 windows of 1 MiB plus 3 bytes of snapping, and one page of names | about 4 MiB a run; part 5 multiplies by its count of runs alive |

- **A read never waits on a writer.** Each verb is its own read and commits on its own. A file changed between two windows answers `ESTALE` and waits for nothing.
- **No lock or transaction is held across a file call or a run**, and nothing is added to a write, an index pass or a rebuild.
- **No designed cap**: no size of file or directory is refused (decision 26).

## Security

A program is code a caller wrote, run as that caller.

- **What it can reach**: `read`, `stat` and `ls`, as the caller, through the router it was handed, and wasiverse's read-only library and home, which hold no caller's data. No host path: part 6 passes no grant and no `root`.
- **As whom**: the authority fixed when the provider was made (decision 2); a program sends paths and offsets, never an authority.
- **What stops it**: each verb's gate, the caller's rights, every policy (decision 5) and, through a session, its guard. It learns only an errno (decision 19). The provider's memory is bounded (decision 12); the count of its calls is part 5's.

## Left as it is

- **The kernel, the verbs, `Router` and `RefusalLog`.** The provider uses them as they are.
- **The shell's reading of files**, `OpenFileCache`, which reads a whole body at each open. A line's reads are not changed here.
- **The path rules.** A program meets vfs's, unchanged.

## Tests

Each is written and seen failing before its code, counts and never reads a clock. In `tests/programs/test_provider.py`, on a file system in memory, calling the methods directly with no program's files, a counting `charge` and, where named, a recording router:

- `test_open_of_a_text_file_is_one_read_of_its_first_window`: one `read`, its columns `READ_COLUMNS`, its range `(0, READ_WINDOW)`; the handle's `Stat` holds `size_bytes` and the time in nanoseconds.
- `test_reading_a_small_file_to_its_end_is_one_verb_call`: `open`, `stat_handle`, `read_at(0, 14)`, `read_at(13, 1)`, `close` of a 13-byte text with a two-byte character; one verb call, one charge, the bytes equal.
- `test_a_large_file_is_read_one_window_at_a_time`: a text of 3 MiB and 1 byte with a two-byte character across the first window's edge, read in `read_at` calls of 65,536; 4 reads, the bytes' digest equal; `marked slow`.
- `test_a_seek_far_into_a_file_reads_one_window_there`: `read_at(2_000_000, 100)` after the open; 2 reads.
- `test_a_bytes_file_is_read_from_its_data_column`: 2 reads, the second asking `DATA_COLUMNS`; the bytes equal.
- `test_a_file_changed_between_windows_answers_estale`: a write as another caller between two windows; `ESTALE`, the window unchanged.
- `test_a_window_that_gave_way_is_fetched_again_at_the_version_the_open_saw`: five handles read in turn; the first's next read is one more `read`, and after a rewrite it answers `ESTALE`.
- `test_opening_a_directory`: with `directory`, one `stat` and a directory handle; with neither flag, one `read`, `vfs.wrong_kind`, a directory handle; `read_at` on it `EISDIR`; a file opened with `folder_only` `ENOTDIR`.
- `test_a_listing_is_one_ls_a_page`: 10,000 children with `max_entries` 256; 40 `ls` calls, every name once in order, the last cursor `None`; a foreign cursor `EINVAL`; `max_entries=0` `EINVAL` with no verb; `marked slow`.
- `test_stat_path_is_one_stat_and_follows_no_link`: one `stat` for each value of `follow_symlinks`; a directory, a file, a bare row of size 0.
- `test_calls_answered_from_memory_make_no_verb_call_and_no_charge`: `stat_handle`, `close`, `set_flags`, `sync`, `readlink` and a read at the end; zero verb calls, zero charges.
- `test_each_verb_call_draws_one_charge_and_a_refused_charge_calls_no_verb`: a charge that answers `Errno.EDQUOT` on its third call; the third file call answers it and the router counts two verb calls.
- `test_the_write_half_answers_erofs_with_no_verb_call`: `open` to write, `write`, `set_size`, `mkdir`, `unlink`, `rmdir`, `rename`.
- `test_every_error_kind_is_in_the_errno_table_or_is_a_write_kind`: the union is `set(ErrorKind)` and the two are disjoint; 25 rows.
- `test_a_file_the_caller_cannot_see_answers_as_an_absent_one`: for a caller with `read` at `/work` and `list` at one file, a caller with nothing, and a caller with no name, `open` and `stat_path` of a file, a directory, a listed file, a hidden file and an absent path answer the errnos of decision 19; a policy that denies the `read` answers `EACCES`.
- `test_a_path_vfs_refuses_answers_einval_or_enametoolong`: a control character and `/.vfs`, `EINVAL`; a segment of 300 bytes and a path of 1,200, `ENAMETOOLONG`; `/work/ a.txt ` reads `/work/a.txt`.
- `test_each_file_call_is_a_step_and_a_row_beneath_the_call_that_made_the_provider`: the provider is made inside a logged call; its methods are sent from a plain thread's loop by `run_coroutine_threadsafe`; a recording policy is shown each step with that call as its row's parent and the call's `via`; the call log holds one row for each.
- `test_through_a_session_the_provider_reads_through_the_guard`: the router is a session's guard; a spy on the guard counts each verb, and the file system is called through it alone.
- `test_read_and_listing_refusals_are_kept_and_stat_refusals_are_not`.
- `test_the_mount_is_read_only_at_the_root`: `caller_mount` answers a `HandleMount` at `/` with `writable=False`.

In `tests/programs/test_provider_runs.py`, through `wasiverse.run_async` with `caller_mount`, since no `exec` of a word exists before part 6:

- `test_rev_reads_only_what_its_caller_can`, marked `programs("utils")`: `rev /work/a.txt` prints the reversed lines with one verb call; `rev` of a file the caller holds nothing at prints "cannot read", exits 1, and prints none of the file.
- `test_jq_reads_a_json_file`, marked `programs("jq")`: `jq .a /work/d.json` prints `41`.
- `test_python_reads_lists_and_stats_as_the_caller`, marked `programs("python")` and `slow`: the third probe's five paths as the three callers, the listing of 10,000, and the read of 3 MiB; output and verb-call counts as decision 19 and the Cost table give.

## Scope

In: `src/vfs/programs/provider.py` (`CallerFiles`, `caller_mount`, `Opened`, `READ_WINDOW`, `HELD_WINDOWS`, `READ_COLUMNS`, `DATA_COLUMNS`, `STAT_COLUMNS`, `LIST_COLUMNS`, `ERRNO_OF`, `WRITE_KINDS`, `errno_of`); `tests/programs/test_provider.py` and `tests/programs/test_provider_runs.py`. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and its CI is the gate.

Out:

- The write half, `writable=True`, `commit`, and the write rows of the table: part 4.
- The function `charge`, the count it draws on, its errno, the run's deadline, whether a verb in flight is shielded, and the count of runs alive: part 5.
- The call of `run_async`, the router it hands, the thread a run runs on and the hop of each method to the file system's loop, what a `Run` carries of `evidence` and of `Completed.files.faults`: part 6.
- A stat answered from a page just listed: choice 3.

## What the docs must say

- The docstrings of `provider.py`: each file call's verb, the window, the errno table, and that a program sees what its caller's verbs show. They name no spec.
- No page changes: no caller meets a program before part 6, whose page carries the errno table this part makes.

## Not checked

- The Postgres leg: statements were counted on SQLite only.
- `utils` and `jq` ran through `run_wasm` with a sync provider of the same shape, since their files here are not at their pinned bytes. The JavaScript program has never been built here.
- The third probe ran on the file system's own loop, with no thread hop; part H showed the context rule apart from it.
- Whether a program ever sends a cursor the provider did not give (`seekdir` to a stored cookie) was not run; `ls` answers such a cursor `EINVAL`.
- A file deleted between two windows, which `read` answers `vfs.not_found` and the program sees as `ENOENT`, was not run.
- A name over 255 bytes sent by a program was not run; the gate's answer to one was.
- `set_times`, which no read sends, was not run.

## Choices to confirm

1. **The protocol.** The side taken: the handle protocol, which reads in windows and lists in pages (decision 1). The other side is the path protocol, one whole read at each open and one whole listing, held against the run's memory, which part 4's write guard would then meet through a write of 0 bytes at each open to write.
2. **What an open reads.** The side taken: the first window, one `read` that answers the kind, size, version and the median file whole (decision 8). The other side is one `stat` at the open and the first `read` at the first `read_at`: two verb calls for every file read, and none of the body fetched for a file opened and never read.
3. **Every `stat` a verb.** The side taken: the plan's choice 4, so `du` of 10,000 children costs 20,001 verb calls (Cost). The other side answers a `stat_path` of a child from the page just listed, one judged `ls` for 256 children, which a policy on `stat` steps would then not see.
4. **The window.** The side taken: 1 MiB, four held (decision 12). A larger window costs fewer verb calls for large files and more memory a run.
5. **A file changed between windows.** The side taken: `ESTALE` (decision 11). The other side reads on in the new version, which can hand a program a body that never existed.

## One line

A program's files are one async handle provider mounted at `/`, whose every file call that needs the store is one `read` of a 1 MiB window, one `stat` or one `ls` page, called as the caller in the context of the `exec` that started it, pinned to the version it opened, and answered to the program as one errno from a drift-checked table, so a program learns exactly what its caller's verbs would show.
