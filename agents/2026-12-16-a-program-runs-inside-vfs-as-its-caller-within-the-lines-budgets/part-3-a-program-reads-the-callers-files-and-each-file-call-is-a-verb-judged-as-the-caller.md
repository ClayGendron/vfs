# A program reads the caller's files, and each file call is a verb judged as the caller

Not yet revised to [the plan](plan.md) of 2026-12-22, which stands where the two disagree: see "What changes in each part" there. This part is revised before it is built.

A draft, written on 2026-12-16. It was reviewed twice that day ([the review](reviews/part-3-spec-review.md)); this text answers each finding as the review's Disposition and its Round 2 say, and the write-ins of Round 2 are in it; decision 6 is new, and decisions 7 to 27 are the reviewed text's 6 to 26. Nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `e0e4d761`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. Its claims about wasiverse were read again on 2026-12-18 against wasiverse on `wasiverse-build` at `75c8eeb`, 266 commits later, by reading alone; no probe was run again, and the text has not been reviewed since. It is part 3 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Programs run inside vfs". It is written from decisions 4, 5, 7, 9 and 11 of [the Python guest](../2026-11-25-the-python-guest-runs-over-wasi-python-as-the-caller/spec.md), read as evidence of intent, and from wasiverse as built. A line marked READ was read in the named file. A line marked EXECUTED was run by one of four probes under [probes/part-3/](probes/part-3/), each beside its output: [what each program asks a provider for](probes/part-3/part_3_what_each_program_asks_a_handle_provider_for.py) (the first probe), [what `read`, `stat` and `ls` answer](probes/part-3/part_3_what_read_stat_and_ls_answer_a_provider_as_the_caller.py) (the second), [a prototype provider run by Python and Perl](probes/part-3/part_3_a_prototype_provider_over_vfs_verbs_run_by_python_and_perl.py) (the third), and [what a writable mount is sent for an open to write](probes/part-3/part_3_what_a_writable_handle_mount_is_sent_for_an_open_to_write.py) (the fourth); the review's two probes are named `review_*` where cited. Four names were changed on 2026-12-18, after the reviews, which use the earlier ones: the module `provider.py` is `caller_files.py` and its test files follow it, `Opened` is `OpenHandle`, `READ_WINDOW` is `WINDOW_BYTES`, and wasiverse's `Mount` is written `wasiverse.Mount` (decisions 2, 3, 13 and 16).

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
- **A read fetches what the program reads.** A file is read a window of 1 MiB at a time, and a directory a page at a time. The end of a file, a `fstat` and a `close` cost no verb call. Inside the engine a deep window of a large body still costs more than its own bytes; the Cost section states it per engine.
- **A program learns what the caller's verbs would tell it, and nothing more.** A file the caller may not see answers `ENOENT`, exactly as an absent one does.
- **A file changed while a program reads it answers `ESTALE`.** A program never reads a body mixed from two versions.

No caller sees this until part 6 runs a word.

## Builds on

- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, drafted and not built, built first: the dependency on wasiverse, the package `src/vfs/programs/`, the marker `programs(*names)` and the tiers of its decision 27 (the provider is covered by direct calls with no program; `utils` and `jq` run end to end for reads).
- **wasiverse as built at `b79f2eb`**, relied on as it stands, and read again at `75c8eeb`, where each holds as below:
  - The handle protocol: `HandleFileProvider` with `open`, `read_at`, `write`, `set_size`, `set_flags`, `stat_handle`, `sync`, `close`, `readdir_page`, `stat_path`, `mkdir`, `unlink`, `rmdir`, `rename` (READ, `python/wasiverse/_types.py:130-162` at `75c8eeb`; `:139-170` at `b79f2eb`). At `b79f2eb` it was mounted by `HandleMount(provider, guest, writable=)`; at `75c8eeb` `HandleMount` is removed, and one `Mount(provider, sandbox_path, writable=)` takes a provider that has a callable `read_at` as a handle provider (READ, `_types.py:175-189`; dispatched at `_mounts.py:1141-1145`). An optional method such as `readlink` is called with the raw request where the provider has one, and answers `ENOTSUP` where it has none (READ, `_mounts.py:1047-1050`).
  - Under `run_async` each method may be a coroutine; the adapter catches `Exception` and not `BaseException`, maps an `OSError` by its errno, records any other exception as a `FileFault` and answers `EIO` (READ, `_mounts.py:1110-1126`). A returned `Errno` member is answered as itself with no fault (READ, `:1053-1054`). The handle adapter's logic is the same at both commits; only its lines moved.
  - A `Stat` is `kind` (`file` or `dir`), `size` and `mtime_ns` (READ, `_types.py:103-109`; checked at `_mounts.py:110-121`).
  - A mount at `/` requires `root=False`, the default (READ, `_validate.py:116-119`).
- **wasiverse's specification 222**, reviewed, and built on `wasiverse-build` at `75c8eeb` by commit `a6ea535` (#151; `cwd=` is in `run`'s signature, `tests_wasiverse/public_api.txt`), though its status line still says it is not merged. Decision 14 is relied on, in short: "a provider never learns the directory; every path it receives is absolute". Its text at `75c8eeb` is the same, "No provider protocol changes", and its Landing notes record no difference from it (READ, `context/specifications/222-a-call-names-its-working-directory.md:24`, `:67-81`). This part needs no change: before 222 a relative name already reached the provider absolute, resolved against `/` (EXECUTED by wasiverse's record, section 1), and after it, resolved against the run's directory.
- **Spec 5, on this branch**: the session's guard as a line's router (part 8 decision 27); the shell's `Router` protocol (`src/vfs/shell/invocation.py:91`); the root's reserved names (part 2; `src/vfs/paths.py:66-72`); the trash view (part 17).
- **[The plan](plan.md)**: its row for part 3 and the seams "Part 3 and part 4" and "Part 5 and parts 3, 4 and 6".

## What this part asks of wasiverse

1. **Stable inode numbers.** The handle adapter gives `fstat` an inode drawn from the call's sequence number, so two `fstat` calls of one open file disagree and neither matches `stat` of its path, and it gives each directory entry an inode drawn from its name alone, so `a.txt` in two folders has one inode (READ, `_mounts.py:1054`, `:1058` at `b79f2eb`, `:1072`, `:1076` at `75c8eeb`, unchanged; EXECUTED at `b79f2eb`, the fourth probe). A program that compares inodes, to tell whether two names are one file, is misled. vfs cannot set an inode through the protocol. While this is not met, this part does nothing: no program the probes ran read a wrong byte for it.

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
- **`ls` pages** by `limit` and `after`, sets `next_after` while rows may follow, and answers a key that names no child `vfs.invalid` (READ, `src/vfs/base.py:1972-2018`; EXECUTED, part E).
- **Each verb answers rights by kind.** For a named caller, a path held below `list` answers `vfs.not_found`, as an absent path does; a path held at `list` answers `stat` and `ls` with a bare row and `read` with `vfs.permission_denied`; a caller with no name below `read` answers `vfs.unauthenticated` at every path, present or absent; a directory answers `read` with `vfs.wrong_kind` (EXECUTED, part A).
- **What a call costs** on SQLite, warm, for a named caller: 3 to 7 statements by the caller's grants and the depth of what exists (EXECUTED, part I and `review_what_a_caller_can_learn_through_the_verbs_a_provider_calls`, part 4); an `ls` page of 256, 4.
- **A read through a session leaves a stamp** on the kernel store for each file it returned, and a null stamp for each refused `vfs.not_found` or `vfs.wrong_kind` (READ, `src/vfs/session_guard.py:287-301`, `:653-662`; EXECUTED, `review_whether_decision_4s_context_carries_the_exec_row_across_a_thread`).
- **The shell's precedents.** A line reads a whole body at its first open, pinned to the version and hash it saw (`OpenFileCache`, `src/vfs/shell/host_components.py:146-239`; `_Seen`, `:136`); lists `LISTING_PAGE`, 1,000, rows a page (`src/vfs/shell/host.py:198`); keeps read and listing refusals, not stat refusals, in a `RefusalLog` of at most `LINE_FACTS`, 100 (`host.py:1031-1052`; `host_components.py:53`, `:82-133`); and maps a kind to a Unix error by one table (`src/vfs/shell/invocation.py:57-69`).
- **A call's row, its session and its `via` are context variables** (`src/vfs/call_ids.py:115-119`, `src/vfs/decisions.py:248`).
- **`ErrorKind` has 30 members today** (`src/vfs/result_errors.py:125-166`); part 2 adds `vfs.unavailable.program`.

### wasiverse at `b79f2eb`, as programs use it

EXECUTED, the first probe, with a recording provider over an in-memory tree, on a wheel built at `b79f2eb`; not run again at `75c8eeb`. The Python host was rewritten around the Rust front door between the two commits; the READ citations below are restated to `75c8eeb`, where reading finds each behaviour unchanged.

- **The path protocol reads whole and lists whole.** `sha256sum` of a 3 MiB file made one `read` of 3,145,728 bytes; 600 children made one `list`, kept and sliced (READ, `_mounts.py:775-832` at `75c8eeb`; `:785-830` at `b79f2eb`), held against a staging limit (`:156-167`, `:308-325`).
- **wasiverse counts every provider call.** Each call the adapter dispatches is recorded (`note_call`, `_mounts.py:1090`, `:1112`) and charged against `max_file_calls` in the core before the provider is asked (`crates/wasiverse-wasi-p1/src/syscalls/mod.rs:216-219`, `src/state.rs:461-471`; at `b79f2eb` the limit was also cited at `_runner.py:1039`, a file the front door replaced), whether the provider answers it from memory or not; an optional call the provider has no method for is counted too. Python's read of 3 MiB was 53 provider calls (EXECUTED at `b79f2eb`, the third probe).
- **The handle protocol reads in ranges and lists in pages.** `sha256sum`, Python and Perl read a 3 MiB file as `read_at` calls of 65,536 bytes, the core's `PREAD_CHUNK_BYTES` (READ, `crates/wasiverse-wasi-p1/src/types.rs:315`, `syscalls/fd/io.rs:192`, unchanged at `75c8eeb`, where `docs/wasiverse/sandbox.md:136` now states the same bound for a write); Python's `open().read()` of a 13-byte file asked `read_at(0, 14)` then `read_at(13, 1)`; `rev` asked `(0, 13)` then `(13, 32)`. Every program asked `readdir_page` with `max_entries` 256 and passed back the cursor the provider gave.
- **Common acts.** A plain open is `open(path, access="ro")`; a directory, or a path ending `/`, adds `directory` or `folder_only`; `os.stat` and `os.path.exists` are one `stat_path` each; `du` asks `stat_path` twice a child; `realpath` asks `readlink` of each component; `pd.read_csv` made 16 `stat_path` calls of `/usr/...` and zoneinfo paths and 3 opens under `/sys/fs/cgroup` before the file's.
- **Paths arrive resolved.** `/work/./a.txt`, `/work//a.txt` and `/work/sub/../a.txt` each reached the provider as `/work/a.txt`.
- **wasiverse serves some paths itself.** For Python, `/usr/local/lib` holds its library; for Perl, `/usr/local` and a `/dev` holding `null`, each where no grant covers it; at `b79f2eb`, for every program, an empty read-only `$HOME` at `/tmp/.home-<16 hex>` (READ, `_runner.py:414-434`, `:466-509` at `b79f2eb`). At `75c8eeb` these are made by the Rust front door, and only Python is given a home: an empty read-only folder at `/tmp/.home-wasiverse`, or the home a starting image names, where no grant covers `/tmp` and no root serves it (READ, `crates/wasiverse/src/program.rs:29`, `:344`, `:465-567`; `src/lower.rs:440-444`). The library and `/dev` mounts are uncounted against `max_file_calls` (`MountSpec::builtin`, `crates/wasiverse-wasi-p1/src/state.rs:61-68`), as `docs/wasiverse/sandbox.md:136` says of Python's own modules; Python's home is made by `MountSpec::new` (`program.rs:513-517`), which counts (`state.rs:51-58`), so a call into it would be charged. EXECUTED at `b79f2eb`: Perl opened `/dev/null` with no provider call.

## The problem

A program's reads must be the caller's reads, or a program is a way round a grant. They must also cost what they return: the plan assumes 1,500 runs a day of about 50 file calls each, beside 150,000 other verb calls. A provider that reads a whole body at every open turns `head` of a 1 GB file into a 1 GB fetch held in memory; one that lists a whole directory makes a directory of thousands of children one unbounded listing. One that loses the call's context makes 75,000 verb calls a day rows with no parent, judged with no line and filed under no turn.

## Decisions

### The shape

1. **The provider is a `HandleFileProvider` whose methods are coroutines, mounted at `/` by a `wasiverse.Mount`, which takes it as a handle provider since it has `read_at` (at `b79f2eb`, by `HandleMount`, removed at `75c8eeb`; `python/wasiverse/_types.py:175-189`).** Reason: the handle protocol hands the provider a range for each read and a page for each listing, where the path protocol reads a whole body and a whole directory (EXECUTED); and an open to write arrives as one open with its flags, with no write of 0 bytes (EXECUTED), which serves part 4. Coroutines, because verbs are coroutines of the file system's loop, where part 6 hops each call. Mounted at `/`, a program's path is the vfs path. Precedent: the Python guest's decision 4 mounted one provider at `/`. Choice 1 gives the other side.
2. **The module is `src/vfs/programs/caller_files.py`, and the provider is `CallerFiles(router: Router, authority: Authority, *, charge: Callable[[], Errno | None])`.** `Router` is the shell's protocol (`src/vfs/shell/invocation.py:91`), which names `read`, `stat` and `ls` with the arguments used here. The authority is fixed when the provider is made. Decided 2026-12-18: the module carries the class's noun, `caller_files.py`, where this text had `provider.py`, so the code has one noun for the object; "the provider" stays in prose as the word for the role wasiverse defines, and no class of vfs is named for it, since wasiverse's `FileProvider` is the path protocol decision 1 turns down. Reason: the plan's row has the provider call the public verbs through the router it is handed and change nothing of the kernel.
3. **`caller_mount(files: CallerFiles) -> wasiverse.Mount` returns `wasiverse.Mount(files, "/", writable=False)`, whose `serves_handles` is true.** Decided 2026-12-18: every module of `src/vfs` writes wasiverse's class qualified, as `wasiverse.Mount`, and none imports the bare name, because vfs has a public `Mount` of its own, a storage placed at a path of the namespace (`src/vfs/mounts.py:108`), and one word would otherwise name two things in one package; wasiverse's rename of `HandleMount` made the collision. Restated on 2026-12-18: at `b79f2eb` this was `HandleMount(files, "/", writable=False)`, and `HandleMount` is removed at `75c8eeb`, where `Mount`'s second field is `sandbox_path` (READ, `python/wasiverse/_types.py:175-189`). Part 4 makes it `writable=True` when it adds the write half. Reason: until part 4, wasiverse itself refuses every open to write and every `mkdir` with `EPERM`, before any provider call (EXECUTED at `b79f2eb`; not run again at `75c8eeb`, where the handle adapter itself checks no `writable` flag, `_mounts.py:953-1126`, and the refusal is the core's, READ at `crates/wasiverse-wasi-p1/src/syscalls/path.rs:403`, a file unchanged between the two commits).
4. **The provider runs every verb in the context of the call that made it.** `__init__` takes `contextvars.copy_context()`. Each verb call is awaited as `asyncio.get_running_loop().create_task(coro, context=self._context.copy())`, on whatever loop runs the method. Part 6 makes the provider inside the call of `exec`. Reason: the call's row, its session and its `via` are context variables, which a coroutine sent from a pool's thread does not carry (EXECUTED, part H; across a thread, a line and a session by `review_whether_decision_4s_context_carries_the_exec_row_across_a_thread`). A fresh copy a call keeps one call's settings from the next; a cancel of the method cancels the task it awaits. Decided 2026-12-18, a ruling: everything a program calls goes through the session of its `exec` and the public verbs, so that a rewind treats a program as it treats a line. This copy is what carries it: the session's label is one of the context's variables (`src/vfs/call_ids.py:103-185`), a handle binds it around each of its calls (`src/vfs/session.py:56-66`), and a change verb files its change under the label it finds bound (`src/vfs/base.py:5962-5969`). The provider binds no label and names no session; it calls the verbs of its router and nothing beneath them. Part 4's decision 26 states what a rewind then does.
5. **Each verb call is one policy step and one row of the call log, whose parent is the row of `exec`.** Its `via` is the `exec` call's own, held in the context: the line that ran the word, or `None` for a direct call. Reason: the plan's choice 4; spec 5 part 8 decisions 8 and 21, where a script's verbs keep the call's `via` and sit beneath its row.
6. **Through a session each `read` the provider makes is the guard's read and leaves its stamp, and a stamp is not evidence that the body was read whole.** The stamp is the file's `vid`, or null for a read refused `vfs.not_found` or `vfs.wrong_kind` (READ, `src/vfs/session_guard.py:653-662`). A line's stamp follows a whole read; a program's may follow one window. So this part keeps two facts on each `OpenHandle` (decision 16) for the writes a program makes itself: `vid`, the version every window came from, and `read_to`, the end of the bytes `read_at` has handed the program without a gap from offset 0, which is `size` once the program was handed every byte. Part 4 decides from them whether a write the program makes of a file it read only in part is held. A stamp a program's read left stands after the run, and a later change through the session is held to it as to a line's stamp, so it passes for a file the program opened and read in part. A rewind removes a program's stamps with the turn that left them, as it removes a line's, since a stamp is keyed by the session and the turn of the guard that left it (`src/vfs/session_guard.py:653-662`; the ruling of 2026-12-18, part 4 decision 26). Decided 2026-12-16: a line's stamp also follows what its code was handed, a whole fetch at the first open, not what the line printed, and the guard keys a change to a version and not to bytes. Reason: the plan's choice 6 has a program's reads remembered as a line's.
7. **A run meets two counts.** **The run's verb calls**: the provider calls `charge()` once before each verb call, and never otherwise; a charge that returns an `Errno` is the file call's answer, and no verb is called. **wasiverse's file calls**: every call the adapter dispatches to the provider, answered from memory or not, which wasiverse counts and limits by `max_file_calls`; wasiverse charges each call before the provider sees it, on the provider's mount and not on its own library mounts (at `75c8eeb` Python's home is counted, "What the code does today"), and the call that would pass the limit ends the run, with no errno to the program (`crates/wasiverse-wasi-p1/src/state.rs:461-471`, charged at `syscalls/mod.rs:216-219`, both unchanged at `75c8eeb`), while a refused charge answers one file call and the program goes on. Decided 2026-12-16: the plan's "charge each file call" is read as each file call that needs the store, since a charge stands for a verb call, its step and its row. Decision 8's table gives the ratio: about 16 file calls a MiB against 1 verb call for reads of 64 KiB (51 against 4 for 3 MiB and 1 byte), 1 against 1 for a `stat`, a page or a small file's open; so 10,000 as `max_file_calls` ends a read of one file at about 625 MiB. Part 5 sets a figure for each count and what is shown when either is reached; this part's tests hand a counting `charge`. Reason: the plan gives every figure to part 5, which then leaves neither count to a default.

### Each file call

8. **Each call of the protocol maps to at most one verb call, except an open of a view directory, which makes two (decision 9):**

    | wasiverse calls | vfs does |
    |---|---|
    | `open` for reading, with neither `directory` nor `folder_only` | one `read` of the first window (decision 9) |
    | `open` with `directory` or `folder_only` | one `stat` (decision 10) |
    | `open` with `create`, `truncate`, `exclusive`, `append`, or `access` other than `"ro"` | `EROFS`, no verb; part 4 replaces it |
    | `read_at` inside the handle's window, or at or past the end | nothing (decision 11) |
    | `read_at` outside the window | one `read` of a window there (decision 11) |
    | `stat_handle`, `close`, `set_flags`, `sync` | nothing |
    | `readdir_page` | one `ls` of one page (decision 14) |
    | `stat_path` | one `stat` (decision 15) |
    | `readlink` | `EINVAL`, no verb (decision 18) |
    | `write`, `set_size`, `mkdir`, `unlink`, `rmdir`, `rename` | `EROFS`, no verb; part 4 replaces them |
    | `set_times`, `symlink`, `link` | no method: wasiverse answers `ENOTSUP` with no provider call; `CallerFiles` has no attribute of these names, and part 4 decides `set_times` |

    Reason: every answer that needs the store is a verb as the caller, and nothing else is.
9. **An open for reading is one `read` of the path with `READ_COLUMNS` and `range=(0, WINDOW_BYTES)`.** `READ_COLUMNS` is `{"content", "source", "size_bytes", "version", "content_hash", "updated_at"}`; `vid` comes with `version` (EXECUTED). A row of source `text` gives the handle a window of its content's UTF-8 bytes from `range_start`. A row of source `bytes` gives a handle with no window. `vfs.wrong_kind` whose data names a directory gives a directory handle, `Stat("dir", 0, 0)`. A `vfs.wrong_kind` whose data names no `kind` is answered by one more verb, a `stat` of the path with `STAT_COLUMNS`, charged as any other: a directory gives a directory handle, anything else `ENOTDIR`. Today that is `/dev`, `/bin` and `/mcp`, where `/`, `/trash` and a stored directory name `directory` (EXECUTED, `review_whether_decision_4s_context_carries_the_exec_row_across_a_thread`). Any other refusal is the errno of decision 19. The handle's `Stat` is `Stat("file", size_bytes or 0, mtime_ns)`, where `mtime_ns` is `updated_at` in microseconds since the epoch in UTC, times 1,000, as the shell's `_micros` reads a time (`src/vfs/shell/host.py:1099`). Reason: one call answers the kind, size, version and, for the median 4 KB file, the whole body (EXECUTED, the third probe). Choice 2 gives the other side.
10. **An open with `directory` or `folder_only` is one `stat` with `STAT_COLUMNS`, `{"path", "kind", "size_bytes", "updated_at"}`.** A directory gives a directory handle with its `mtime_ns`. A file answers `ENOTDIR`. A refusal is decision 19's errno. Reason: a program that names a directory, or a path ending `/`, asks for no body.
11. **`read_at(handle, offset, max_bytes)` answers from the window, or fetches one window at `offset`.** A directory handle answers `EISDIR`. An `offset` at or past the size answers `b""` with no verb, so the end of a file costs nothing. A range the window covers is sliced from it. Otherwise one `read` asks the source's columns (`READ_COLUMNS`, or `DATA_COLUMNS`, the same with `data` for `content`) with `range=(offset, WINDOW_BYTES)`, and the window is replaced by its body from `range_start`. The answer is at most the bytes to the window's end or the file's end, a short read POSIX allows and every program the probes ran loops on. Reason: a range fetches what it returns (EXECUTED: a whole read of 3 MiB cost 4 verb calls, a seek and a read of 100 bytes 2, and a two-byte character across a window's edge read back unchanged); the engine's cost is the Cost section's.
12. **Every window must come from the version the open saw.** A fetched row whose `version` and `content_hash` are not the open's answers `ESTALE`, and the window is not replaced. Reason: one read must not mix two bodies; the shell's `_Seen` pins an open to its version and hash, since a version alone does not name a file (`src/vfs/shell/host_components.py:136-139`). EXECUTED, the third probe: a file rewritten after the first window answered Python `OSError` 72. Choice 5 gives the other side.
13. **`WINDOW_BYTES` (named `READ_WINDOW` until 2026-12-18, renamed to say its unit as `READING_BYTES` does) is 1 MiB, and at most `HELD_WINDOWS`, 4, windows are kept at once in one provider.** Past four, the window used least recently is dropped; its handle keeps its version and size and fetches again when next read, under decision 12. Both are module constants, as `LISTING_PAGE` and `READING_BYTES` are of the shell, and neither is a line's budget. Reason: 1 MiB reads the deployment's median and mean file (4 KB; 0.3 to 0.7 MB) in one call; four windows bound the provider to about 4 MiB a run however many files are open, a figure part 5 counts in its memory product.
14. **`readdir_page(handle, cursor, max_entries)` is one `ls(path, after=cursor, limit=max_entries, columns=LIST_COLUMNS)`.** `LIST_COLUMNS` is `{"path", "kind"}`. Each row becomes `(name, "dir")` for a directory and `(name, "file")` otherwise, where `name` is the last name of the row's path, as the shell's listing takes it (`src/vfs/shell/host.py:1052`); the next cursor is `str(next_after)`, or `None` when none is set. A cursor `ls` refuses answers `EINVAL`. A program holds only wasiverse's cookies, never a cursor (`crates/wasiverse-wasi-p1/src/state.rs:131-191`), so this answer is defensive. A `max_entries` below 1 answers `EINVAL` with no verb. Nothing of a page is kept after it is answered. Reason: one page is one read judged afresh, as a line's is (EXECUTED: 10,000 children cost one `stat` and 40 `ls` calls).
15. **`stat_path(path, follow_symlinks=)` is one `stat` with `STAT_COLUMNS`, and `follow_symlinks` is not read.** The answer is `Stat("dir" or "file", size_bytes or 0, mtime_ns)`; a bare row has size and time 0. Reason: vfs keeps no links, so following one changes nothing.
16. **The handle's record is `OpenHandle` (named `Opened` until 2026-12-18, renamed so that the type is a noun and carries the word of the term), a dataclass with `slots=True`**: `path`, `kind`, `size`, `mtime_ns`, `version`, `vid`, `content_hash`, `source`, `window`, `window_start`, `read_to`. `read_to` starts at 0; after each `read_at` whose `offset` is at or before it, it becomes the larger of itself and `offset` plus the length answered; it is `size` once the program was handed every byte. Part 4 reads `vid`, `version` and `read_to` from it (decision 6). An unknown handle answers `EINVAL`. Reason: the plan's seam requires that the version a path was read at reach the write.
17. **`close` drops the handle and its window, and reads `commit` for no read handle.** Part 4 decides what `commit` means for a write handle.
18. **`readlink(request)` answers `EINVAL`, "not a symbolic link", for every path, with no verb call.** Reason: no vfs path is a link; one answer for every path tells a program nothing about what exists. EXECUTED: `realpath` answered and `readlink` exited 1, as GNU's does for a file that is no link.

### The errno a program sees

19. **One table, `ERRNO_OF: Mapping[ErrorKind, Errno]`, gives the errno of a refused verb, and its key is `kind_family` of the first failure's kind.** Its 25 read rows: Part 14 adds three rows, `interrupt.denied` to `EACCES` and `interrupted` and `interrupt.cancelled` to `ECANCELED`, and one branch: a verb whose answer is interrupted sets the meter's `Stop.asked` (added on 2026-12-17 after the review of part 14).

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

    `WRITE_KINDS` is the frozenset of the six kinds only a change answers: `exists`, `not_empty`, `read_only`, `busy`, `cross_mount`, `unavailable.in_doubt`. Part 4 moves each into the table with its errno. A kind in `WRITE_KINDS`, or a family `kind_family` cannot name, answers `EIO`. A test holds every member of `ErrorKind` in exactly one of the table and `WRITE_KINDS`, so a new kind fails it until it is placed. `replayed` is never a failure; its row keeps the table total. Reason: one drift-checked table, as the Python guest's decision 9 asked and `_HOST_ERROR_TABLE` does for a line, from the errno comment beside each kind (`src/vfs/result_errors.py:125-166`). The budget kinds are a verb's own budget; part 5's charge answers the run's counts with its own errno.
20. **A program sees the errno and nothing else of a refusal.** No message, path or data of a `ResultError` reaches it. So a named caller that reads cannot tell an absent file from one it holds nothing at: both are `ENOENT`, and what a write onto such a name answers is part 4's (its Security) (EXECUTED, the third probe: `carol`, with no grant, saw `ENOENT` at five paths that hold a file, a directory and nothing). A file the caller may list and not read is `EACCES`, and `stat` shows it as a file of size 0, as the verbs answer. A caller with no name below `read` sees `EACCES` at every path. Reason: a program learns what the caller's own verbs would tell it.
21. **The provider keeps the refusals of `read` and `ls` as evidence, and not those of `stat`.** `CallerFiles.evidence` is a `RefusalLog` (`src/vfs/shell/host_components.py:82`) of at most `LINE_FACTS`. Part 6 decides whether a `Run` carries it. Reason: the line's rule (`src/vfs/shell/host.py:1031-1052`); a `stat` of an absent path is how a program asks whether it exists, and Python's start makes 16 of them. Python's start also opens three paths under `/sys/fs/cgroup` that no caller stores, so a run of `python` keeps those three refusals; part 6 decides whether a `Run` shows them.
22. **The provider raises nothing for a verb's answer.** It returns an `Errno` member, so wasiverse records no fault (READ, `_mounts.py:1053-1054` at `75c8eeb`; `:1035-1036` at `b79f2eb`). An exception a verb raises is not caught: wasiverse records it as a `FileFault` and answers `EIO`, and part 6 decides what the caller is told. A `CancelledError` passes through, since wasiverse catches `Exception` alone.

### Paths

23. **A path reaches the verb as wasiverse sends it, and vfs's gate is the only path rule.** wasiverse resolves `.`, `..` and repeated slashes before the provider (EXECUTED, the first probe), and a path ending `/` arrives with `folder_only`. A path not beginning `/` is given one. So the gate's rules hold for a program as for any caller: NFC folding, blanks stripped around a segment, case kept; a control or format character is `EINVAL`, a path over 1,024 or a segment over 255 bytes `ENAMETOOLONG` (decision 19); `/.vfs` is `EINVAL` (READ, `src/vfs/paths.py:584-651`; EXECUTED, the second probe, parts F and G). Reason: one path rule in vfs; a second, in the provider, could disagree with it.
24. **A program sees no symbolic link.** `stat_path` ignores `follow_symlinks` (decision 15) and `readlink` answers `EINVAL` (decision 18). Creating a link, `symlink` or `link`, is answered `ENOTSUP` by wasiverse, since the provider has no method of either name (decision 8).
25. **The root's reserved names answer a program as they answer its caller** (EXECUTED, part F and the third probe). `/bin` lists what the catalogue serves the caller (parts 6 and 7 add the wasiverse words); `/dev/null` reads empty; `/dev/stdin` is `EINVAL`, since a program's standard input is its descriptor 0 and no file; `/proc` is `ENOENT`; `/trash` holds deleted entries at their trash paths: a listing of `/trash` names each deleted entry by its whole trash path, so an entry deleted below a folder is a row deeper than a child, and the name a program is handed for it (decision 14), joined to `/trash`, answers `ENOENT`, while an entry deleted at the root is a child and answers (EXECUTED on 2026-12-17, [the trash probe](probes/part-3-trash/part_3_what_a_listing_of_the_trash_names_and_which_of_those_names_answer.py): `ls /trash` names `/trash/shared/gone.spec.js` and `/trash/top.spec.js`; `/trash/gone.spec.js` and `/trash/shared` answer `vfs.not_found`). A program that walks `/trash` meets what the shell's `find` prints there, a name that does not answer; a trash that lists as a tree is the kernel's to give, and the provider adds none. The paths wasiverse serves itself (`/usr/local/lib` for Python, `/usr/local` and `/dev` for Perl, the empty `$HOME`, at `75c8eeb` Python's alone, `/tmp/.home-wasiverse`) never reach the provider: for that program they hide the caller's files of the same names, and cost no verb call. Reason: the provider adds no rule of its own.

### What a program is shown of a body

26. **A text file is shown as its content's UTF-8 bytes, and a bytes file as its stored bytes, and the program cannot tell them apart.** `size` is `size_bytes`, the UTF-8 length of a text body (EXECUTED). A bytes file costs one more `read`, since the open's read asked `content` (decision 9). Reason: a program reads bytes; the source is vfs's own record of how a body was written.
27. **No file is refused for its size.** A file larger than any window is read window by window, and a directory of any size page by page. What ends a long read is either of the two counts of decision 7, part 5's deadline, or the program's own memory. Where an engine fact makes a long read costly, the Cost section states it and the work that removes it; no size is a limit of this part. Reason: no designed scale cap; the path protocol's staging limit is not in the handle protocol (READ, `_mounts.py:953-1126` at `75c8eeb`; `:950-1108` at `b79f2eb`).

## Cost

The multiplier is the verb call: about 150,000 a day, 20 a second at peak; the plan assumes 1,500 runs a day of 50 file calls each.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| A verb call | per file call that needs the store | one verb call, one policy step, one row; 3 to 7 statements by the caller's grants and the depth of what exists (EXECUTED by the spec's part I and the review's probe) | at most 75,000 verb calls a day, about 300,000 to 525,000 statements; at peak about 10 a second |
| A stamp through a session | per `read` | one stamp row put behind on the kernel store (decision 6) | at most one for each `read`; a Python start adds three null stamps |
| wasiverse's file calls | per provider call | counted by wasiverse whether answered from memory or not (decision 7) | about 16 a MiB read at 64 KiB a call; 53 for Python's read of 3 MiB against 4 verb calls (EXECUTED) |
| Reading a file to its end | per file read | `ceil(size / 1 MiB)` reads, at least 1; the end, `fstat` and `close` cost none | the median 4 KB file and the mean 0.3 to 0.7 MB file, 1 read |
| Five or more files read in turn | per `read_at` | one `read` of a window, since the window used least recently was dropped | 16 verb calls a MiB at 64 KiB a call instead of 1; part 5's count ends it; choice 4's larger window does not help |
| A listing | per page of 256 | 1 `ls`, 4 statements, at most 256 rows | a directory of 10,000 children: 1 `stat` and 40 `ls` (EXECUTED) |
| `du` of a directory | per child | 2 `stat` calls (wasiverse's `du` asks twice) | 20,001 verb calls for 10,000 children; part 5's count ends it (choice 3) |
| Python's start with pandas | per run | 16 `stat` and 3 `read` calls of paths no caller stores (EXECUTED) | each `vfs.not_found` |
| Memory in the provider | per run | at most 4 windows of 1 MiB plus 3 bytes of snapping; one page of names where `sort_readdir` is off, its default; one `OpenHandle` for each open handle, at most wasiverse's `max_open_files` (1,024 by default: READ at `b79f2eb` in `tests_wasiverse/public_api.txt:79`, whose "defaults" block is gone at `75c8eeb`, where the front door settles it and `docs/wasiverse/sandbox.md:134` states it), which part 5 sets | about 4 MiB, plus about 1.3 MiB at 1,024 handles of 1,024-byte paths; part 5 multiplies by its count of runs alive |

**Inside the engine a window is not free of the body's size.** Only the window leaves the database, but what the engine reads for it depends on the engine and the body's source (READ, `src/vfs/storage/backends/database/slices.py:25-37`):

| Body | Postgres | SQLite |
|---|---|---|
| bytes | only the chunks the window covers, since the column is `EXTERNAL`: a whole read of S bytes reads about S | the whole value, S bytes, loaded for every window |
| text, uncompressed or `pglz` (the default before Postgres 19) | a prefix of up to four times the window's end | the whole value for every window |
| text, `lz4` (the default from Postgres 19) | the whole compressed value fetched, decompressed to the window's end | the whole value for every window |

- **What a whole read then costs.** A body of S bytes read to its end in windows of W = 1 MiB costs about S²/2W of engine reads where a window reads a prefix (text on Postgres, up to four times that under `pglz`) and S²/W where it reads the whole value (every body on SQLite, and the compressed value fetched for each window under `lz4`): nothing beyond the window for the median 4 KB file and one window for the mean of 0.3 to 0.7 MB; for a 1 GiB text log on Postgres under `pglz`, 1,024 windows and between about 512 GiB and 2 TiB read inside the engine; on SQLite, 1,024 loads of 1 GiB, each held in the engine for its statement. One window costs no more than one whole `read` of the file costs any caller; the program pays it once a window. A bytes body on Postgres costs about S.
- **What bounds it**: decision 7's count of verb calls, one a window, and part 5's deadline. No size of file is refused: the engine fact makes a large text body costly, not impossible, and a bound on size would be a designed cap.
- **The work that makes it proportional, outside this part**: storing text `EXTERNAL` on Postgres as bytes are, so a deep text window reads only its chunks (named in `slices.py` itself); and on SQLite a slice that reads the value incrementally rather than loading it whole. Each is a storage change with its own cost, specified in [a work directory of its own](../2026-12-16-a-deep-text-window-reads-only-its-own-bytes/spec.md); neither is this part's.
- **A read never waits on a writer.** Each verb is its own read and commits on its own. A file changed between two windows answers `ESTALE` and waits for nothing.
- **No lock or transaction is held across a file call or a run**, and nothing is added to a write, an index pass or a rebuild. Through a session each `read` puts one stamp behind, which a writer of the kernel store takes later; no verb waits on it.
- **No designed cap**: no size of file or directory is refused (decision 27). Where `sort_readdir` is on, wasiverse holds a whole directory's names for the handle's life (READ, `syscalls/fd/dir.rs:155-188`), so the memory figure above holds only while the call part 6 makes leaves `sort_readdir` off, which part 6 decides; wasiverse also keeps one cursor, a path of at most 1,024 bytes, for each page of an open directory: 40 for 10,000 children.

## Security

A program is code a caller wrote, run as that caller.

- **What it reaches, as whom**: `read`, `stat` and `ls`, as the authority fixed when the provider was made (decision 2), and wasiverse's read-only library and home, which hold no caller's data; no host path, since part 6 passes no grant and no `root`. A program sends paths and offsets, never an authority.
- **What stops it**: each verb's gate, the caller's rights, every policy (decision 5) and, through a session, its guard. It learns only an errno (decision 20). The provider's memory is bounded (decision 13); the counts of its calls are part 5's.
- **A rights change is met at the next fetch.** A window fetched before a revoke stays readable through its handle until the handle closes or the window is dropped, at most `WINDOW_BYTES` bytes a handle and `HELD_WINDOWS` windows a run, as an open file outlives a change of its mode on POSIX; every fetch, `stat` and listing after the change is judged afresh (EXECUTED, `review_what_a_caller_can_learn_through_the_verbs_a_provider_calls`, part 5). The rights change waits on nothing a program holds.
- **A verb's cost can differ by what exists where the caller sees nothing**: 7 statements beneath a hidden directory, 5 beneath none (EXECUTED, the same probe, part 4). That is the verb's own, open to the caller without a program; a program can repeat it only up to part 5's count. A verb that costs the same whatever is hidden is work for the kernel, outside this part.

## Left as it is

- **The kernel, the verbs, `Router` and `RefusalLog`.** The provider uses them as they are.
- **The shell's reading of files**, `OpenFileCache`, which reads a whole body at each open. A line's reads are not changed here.
- **The path rules.** A program meets vfs's, unchanged.

## Tests

Each is written and seen failing before its code, counts and never reads a clock. In `tests/programs/test_caller_files.py`, on a file system in memory, calling the methods directly with no program's files, a counting `charge` and, where named, a recording router:

- `test_open_of_a_text_file_is_one_read_of_its_first_window`: one `read`, its columns `READ_COLUMNS`, its range `(0, WINDOW_BYTES)`; the handle's `Stat` holds `size_bytes` and the time in nanoseconds.
- `test_reading_a_small_file_to_its_end_is_one_verb_call`: `open`, `stat_handle`, `read_at(0, 14)`, `read_at(13, 1)`, `close` of a 13-byte text with a two-byte character; one verb call, one charge, the bytes equal.
- `test_a_large_file_is_read_one_window_at_a_time`: a text of 3 MiB and 1 byte with a two-byte character across the first window's edge, read in `read_at` calls of 65,536; 4 reads, the bytes' digest equal; `marked slow`.
- `test_a_seek_far_into_a_file_reads_one_window_there`: `read_at(2_000_000, 100)` after the open; 2 reads.
- `test_a_bytes_file_is_read_from_its_data_column`: 2 reads, the second asking `DATA_COLUMNS`; the bytes equal.
- `test_a_file_changed_between_windows_answers_estale`: a write as another caller between two windows; `ESTALE`, the window unchanged.
- `test_a_window_that_gave_way_is_fetched_again_at_the_version_the_open_saw`: five handles read in turn; the first's next read is one more `read`, and after a rewrite it answers `ESTALE`.
- `test_opening_a_directory`: with `directory`, one `stat` and a directory handle; with neither flag, one `read`, `vfs.wrong_kind`, a directory handle; `read_at` on it `EISDIR`; a file opened with `folder_only` `ENOTDIR`; `open` of `/dev` with neither flag is one `read` and one `stat`, and gives a directory handle.
- `test_a_listing_is_one_ls_a_page`: 10,000 children with `max_entries` 256; 40 `ls` calls, every name once in order, the last cursor `None`; a foreign cursor `EINVAL`; `max_entries=0` `EINVAL` with no verb; `marked slow`.
- `test_stat_path_is_one_stat_and_follows_no_link`: one `stat` for each value of `follow_symlinks`; a directory, a file, a bare row of size 0.
- `test_calls_answered_from_memory_make_no_verb_call_and_no_charge`: `stat_handle`, `close`, `set_flags`, `sync`, `readlink` and a read at the end; zero verb calls, zero charges. For a text of 3 MiB and 1 byte read to its end in `read_at` calls of 65,536, the calls made are 51 with the `open` and the read at the end, against 4 charges.
- `test_read_to_records_what_the_program_was_handed_without_a_gap`: after the open of a 3 MiB file `read_to` is 0; after `read_at(0, 14)` it is 14; after a seek to 2,000,000 and a read it is still 14; after reading on from 14 to the end it is the size.
- `test_each_verb_call_draws_one_charge_and_a_refused_charge_calls_no_verb`: a charge that answers `Errno.EDQUOT` on its third call; the third file call answers it and the router counts two verb calls.
- `test_the_write_half_answers_erofs_with_no_verb_call`: `open` to write, `write`, `set_size`, `mkdir`, `unlink`, `rmdir`, `rename`.
- `test_every_error_kind_is_in_the_errno_table_or_is_a_write_kind`: the union is `set(ErrorKind)` and the two are disjoint; 25 rows.
- `test_a_file_the_caller_cannot_see_answers_as_an_absent_one`: for a caller with `read` at `/work` and `list` at one file, a caller with nothing, and a caller with no name, `open` and `stat_path` of a file, a directory, a listed file, a hidden file and an absent path answer the errnos of decision 20; a policy that denies the `read` answers `EACCES`.
- `test_a_path_vfs_refuses_answers_einval_or_enametoolong`: a control character and `/.vfs`, `EINVAL`; a segment of 300 bytes and a path of 1,200, `ENAMETOOLONG`; `/work/ a.txt ` reads `/work/a.txt`.
- `test_each_file_call_is_a_step_and_a_row_beneath_the_call_that_made_the_provider`: the provider is made inside the body of an `exec` of an async host tool the test registers, run once directly, where each step's `via` is `None`, and once by a line that types the tool, where it is that line; its methods are sent from a plain thread's loop by `run_coroutine_threadsafe`; a recording policy is shown each step with that call as its row's parent and the call's `via`; the call log holds one row for each.
- `test_through_a_session_the_provider_reads_through_the_guard`: the router is a session's guard; a spy on the guard counts each verb, and the file system is called through it alone; the stamps put behind are one at the file's `vid` after a read of two windows of one file, and one null stamp after a refused read.
- `test_read_and_listing_refusals_are_kept_and_stat_refusals_are_not`: a refused `open`, a refused `readdir_page` and a refused `stat_path`; `evidence` holds two facts.
- `test_the_roots_reserved_names_answer_as_the_verbs_do`: `/dev/null` opens and reads `b""`; `/dev/stdin` `EINVAL`; `/proc` `ENOENT`; `/bin` and `/mcp` give directory handles; `/.vfs` `EINVAL`.
- `test_a_cancel_of_a_method_cancels_its_verb`: the method is sent from a plain thread's loop by `run_coroutine_threadsafe`, a policy holds the `read`, the sent future is cancelled; the verb's task ends cancelled and no task of it is left.
- `test_a_verbs_exception_passes_through_the_provider`: a router whose `read` raises `RuntimeError` makes `open` raise it, and one that raises `CancelledError` makes `open` raise that.
- `test_readlink_answers_einval_for_every_path`: a present, an absent and a hidden path, each `EINVAL`, zero verb calls.
- `test_the_mount_is_read_only_at_the_root`: `caller_mount` answers a `wasiverse.Mount` at `/` with `writable=False` whose `serves_handles` is true; and `test_no_module_imports_the_bare_name_mount_from_wasiverse`: no module of `src/vfs` holds `from wasiverse import` with `Mount` among its names.

In `tests/programs/test_caller_files_runs.py`, through `wasiverse.run_async` with `caller_mount`, since no `exec` of a word exists before part 6:

- `test_rev_reads_only_what_its_caller_can`, marked `programs("utils")`: `rev /work/a.txt` prints the reversed lines with one verb call; `rev` of a file the caller holds nothing at prints "cannot read", exits 1, and prints none of the file.
- `test_jq_reads_a_json_file`, marked `programs("jq")`: `jq .a /work/d.json` prints `41`.
- `test_python_reads_lists_and_stats_as_the_caller`, marked `programs("python")` and `slow`: the third probe's five paths as the three callers, the listing of 10,000, and the read of 3 MiB; output and verb-call counts as decision 20 and the Cost table give.

## Scope

In: `src/vfs/programs/caller_files.py` (`CallerFiles`, `caller_mount`, `OpenHandle`, `WINDOW_BYTES`, `HELD_WINDOWS`, `READ_COLUMNS`, `DATA_COLUMNS`, `STAT_COLUMNS`, `LIST_COLUMNS`, `ERRNO_OF`, `WRITE_KINDS`, `errno_of`); `tests/programs/test_caller_files.py` and `tests/programs/test_caller_files_runs.py`. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and its CI is the gate.

Out:

- The write half, `writable=True`, `commit`, and the write rows of the table: part 4.
- The figure of each count of decision 7, the function `charge`, what a program and a caller are shown when either count is reached, the run's deadline, whether a verb in flight is shielded, and the count of runs alive: part 5.
- The call of `run_async`, the router it hands, the thread a run runs on and the hop of each method to the file system's loop, what a `Run` carries of `evidence` and of `Completed.files.faults`: part 6.
- A stat answered from a page just listed: choice 3.
- Whether a write of a file a program read only in part is held: part 4, from the facts of decision 6.
- Proportional engine reads of a deep text window, and of any window on SQLite: a storage spec of its own (Cost).

## What the docs must say

- The docstrings of `caller_files.py`: each file call's verb, the window, the errno table, and that a program sees what its caller's verbs show. They name no spec.
- No page changes: no caller meets a program before part 6, whose page carries the errno table this part makes.

## Not checked

- The Postgres leg: statements were counted on SQLite only.
- The engine's reads for a deep window were not measured; the figures are the slicing module's own.
- `utils` and `jq` ran through `run_wasm` with a sync provider of the same shape, since their files here are not at their pinned bytes. The JavaScript program has never been built here.
- The thread hop was run with a host tool standing in for a word (`review_whether_decision_4s_context_carries_the_exec_row_across_a_thread`), not with a program.
- A file deleted between two windows, which `read` answers `vfs.not_found` and the program sees as `ENOENT`, was not run.
- A name over 255 bytes sent by a program was not run; the gate's answer to one was.
- `set_times`, which no read sends, was not run.
- The reading of 2026-12-18 at `75c8eeb` ran no probe again. Every EXECUTED line ran on a wheel built at `b79f2eb`. Between the two commits the Python host was rewritten around the Rust front door and the Python set was rebuilt (wasiverse's specifications 222, 223 and 228), so the counts a program's start makes (Python's 16 `stat` and 3 `read` calls with pandas, 53 provider calls for a 3 MiB read) and the flags each program sends were not measured again; the handle adapter and the core's file layer read the same at both commits. wasiverse's specification 222 records that, with a mount at `/`, `python.wasm` started without its snapshot asks the provider for `/usr/local/bin/python.wasm._pth`; whether the start a run uses by default asks it was not checked.
- The claim that a read-only mount's open to write is refused `EPERM` before any provider call was EXECUTED at `b79f2eb` and READ at `75c8eeb` in the core (`syscalls/path.rs:403`); not run again.

## Choices to confirm

1. **The protocol.** The side taken: the handle protocol (decision 1). The other side is the path protocol: one whole read at each open and one whole listing, held against the run's memory, and a write of 0 bytes at each open to write.
2. **What an open reads.** The side taken: the first window (decision 9). The other side is a `stat` at the open and a `read` at the first `read_at`: two verb calls for every file read, and nothing fetched for a file opened and never read.
3. **Every `stat` a verb.** The side taken: the plan's choice 4, so `du` of 10,000 children costs 20,001 verb calls (Cost). The other side answers a `stat_path` of a child from the page just listed, one judged `ls` for 256 children, which a policy on `stat` steps would then not see.
4. **The window.** The side taken: 1 MiB, four held (decision 13). A larger window costs fewer verb calls and fewer engine reads of a large text body (S²/2W and S²/W fall as W grows) and more memory a run; it does not remove the quadratic, which only the storage work of the Cost section does.
5. **A file changed between windows.** The side taken: `ESTALE` (decision 12). The other side reads on in the new version, which can hand a program a body that never existed.

## One line

A program's files are one async handle provider mounted at `/`, whose every file call that needs the store is one `read` of a 1 MiB window, one `stat` or one `ls` page, charged as one verb call and called as the caller in the context of the `exec` that started it, pinned to the version it opened, and answered to the program as one errno from a drift-checked table, so a program learns exactly what its caller's verbs would show.
