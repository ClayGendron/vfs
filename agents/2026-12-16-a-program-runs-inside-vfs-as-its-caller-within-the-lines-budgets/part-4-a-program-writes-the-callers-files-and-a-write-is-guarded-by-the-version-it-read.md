# A program writes the caller's files, and a write is refused if the file changed since the program read it

A draft, written on 2026-12-16. It is not reviewed, and nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `3b86929b`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. It is part 4 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Programs run inside vfs", and adds the write half to the provider [part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) makes. It is written from decision 7 of [the Python guest](../2026-11-25-the-python-guest-runs-over-wasi-python-as-the-caller/spec.md), read as evidence of intent, from wasiverse as built and from the plan's probe. A line marked READ was read in the named file. A line marked EXECUTED was run by one of three probes under [probes/part-4/](probes/part-4/), each beside its output: [what a writable handle provider is sent](probes/part-4/part_4_what_a_writable_handle_provider_is_sent_for_each_write.py) (the first probe), [what the change verbs answer](probes/part-4/part_4_what_write_mkdir_delete_and_move_answer_a_provider_as_the_caller.py) (the second), and [a prototype write half run by Python and Perl over vfs's verbs](probes/part-4/part_4_a_prototype_write_half_over_vfs_verbs_run_by_python_and_perl.py) (the third).

## The outcome wanted

A program writes, makes, removes and renames the caller's files, each change one vfs verb called as the caller, and no change silently erases one it did not see.

```
$ python3 -c "s=open('/work/a.txt').read(); open('/work/a.txt','w').write(s.upper())"
$ cat /work/a.txt                 # one read, one write as the caller; the write named the version read
ALPHA
$ python3 -c "
s=open('/work/a.txt').read()      # another caller rewrites a.txt here
f=open('/work/a.txt','w'); f.write(s.lower()); f.close()"
OSError: [Errno 72] Stale file handle   # nothing written; the other caller's text stands
```

- **A body is written once, whole, when the program closes or syncs the file.** Writes in between are held in memory. A program that runs out of fuel with a file open leaves nothing of that file.
- **Every write names the version the run last saw of its path.** A change by anyone else since then refuses the write with `ESTALE`, and the store keeps what is there.
- **Each change commits by itself.** A program that writes three files and is refused at the third leaves two.

No caller sees this until part 6 runs a word.

## Builds on

- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, reviewed, not built, built first: `CallerFiles`, its context and charge (decisions 2, 4, 5, 7), the window and its version pin (decisions 9 to 13), `Opened` with `vid`, `version` and `read_to` (decisions 6, 16), `ERRNO_OF` and `WRITE_KINDS` (decision 19), `evidence` (decision 21), the path rule (decision 23). Its decision 6 leaves this part whether a write of a file read in part is held; decision 8 leaves `set_times`; decision 17 leaves `commit`.
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, not built: the marker `programs(*names)` and the tiers of its decision 27 (`awk` for a write end to end).
- **wasiverse as built at `b79f2eb`**, relied on as it stands: the handle protocol's write half (`write`, `set_size`, `sync`, `close(commit=)`, `mkdir`, `unlink`, `rmdir`, `rename`; READ, `python/wasiverse/_types.py:139-170`), an optional method called with the raw request (`_mounts.py:1029-1031`), and when `commit` is true or false (below).
- **Spec 5 and the kernel, on this branch**: `write` with `if_vid`, `if_absent`, `append`, `executable` (`src/vfs/base.py:2076-2151`); `delete` (`:2289-2333`); `mkdir` (`:2593-2613`); `move` (`:2729-2764`); the session's guard (`src/vfs/session_guard.py:228-345`); the shell's body rule `_body` (`src/vfs/shell/host.py:1106-1111`).
- **[The plan](plan.md)**: its row for part 4, the seams "Part 3 and part 4" and "Part 5 and parts 3, 4 and 6", choices 4 and 6, and the Cost rule "a program's writes ride the write multiplier".

## What this part asks of wasiverse

Nothing. Every behaviour below is built on what wasiverse does today.

## Terms

The plan's terms and part 3's hold. This part adds four.

- **A pending body**: the bytes a run has written to one path and not yet written to the store, held in the provider. One per path per run.
- **A commit**: the one `write` that sends a pending body to the store.
- **The run's record**: `CallerFiles.seen`, the version the run last saw of each path it opened, wrote, removed or renamed: a vid, or `absent`.
- **The guard of a commit**: what the run's record holds for the path, sent with the commit as the verb's precondition.

## What the code does today

### wasiverse, as a writing program uses it

EXECUTED, the first probe, with a recording writable provider over an in-memory tree, run by Python and Perl through `run_async` and by `utils` through `run_wasm`:

- **An open to write is one `open` with its flags, and no write of 0 bytes.** `open(p, 'w')` sent `create`, `truncate`, `access="wo"`; `'a'` sent `create`, `append`; `'r+b'` sent `access="rw"`; `'x'` sent `create`, `exclusive`. The plan's write of 0 bytes was the path protocol's; the handle protocol sends none (part 3 decision 1).
- **Every write reaches the provider as it is made, at most 65,536 bytes a call, with its offset.** One `fd_write` is capped to `PREAD_CHUNK_BYTES` (READ, `crates/wasiverse-wasi-p1/src/syscalls/fd/io.rs:353-354`, `src/types.rs:315`). A 100 MiB write was 1,600 calls of 65,536 bytes; 1,000 unbuffered writes of 10 bytes were 1,000 calls; Python's buffered writes of the same were one call at the close. wasiverse holds no body. Each call is one of wasiverse's file calls.
- **`close(handle, commit=)` says whether to keep the writes.** `commit` was true at an explicit close, at the end of a run that exited 0, 1 (an uncaught exception) or 3, and at `os._exit(0)` with the file open; false at a trap out of fuel. READ: true at a close and a displaced descriptor (`syscalls/fd/lifecycle.rs:170-185`, `:211-226`); at a run's end, true only for an exit (`wasiverse-core/src/step.rs:898-912`); false for an abandoned open (`syscalls/path.rs:291-304`). The reply to a close at a run's end is discarded (`step.rs:557-572`).
- **`docs/wasiverse/security.md:20` does not hold for a handle mount.** It says writable virtual mounts buffer changes until a clean exit. A handle provider is sent each write as it happens, and one that applies them keeps them after a trap; only the `commit` flag tells it otherwise.
- **The other calls.** `os.truncate(p, n)` was an open with `access="wo"` and `set_size`; `f.truncate(n)` was `set_size`; `os.fsync` was `sync`; `os.makedirs` asked `stat_path` up the tree and one `mkdir` a level; `os.rename` and `os.replace` of a file or a directory were one `rename`; `os.remove` one `unlink`; `os.rmdir` one `rmdir`. Perl's `-pi` opened the file to read, opened a temporary file in the same folder with `create` and `exclusive`, wrote it, closed it, and renamed it over the file. Perl's `open '>'` asked `stat_path` first. `os.utime` sent `set_times`, which a provider with no such method answers `ENOTSUP`; `shutil.copy2` copied the file and then failed at its `set_times` with 58. `os.chmod` sent nothing and raised nothing. `ln` and `ln -s` were answered `ENOTSUP` by wasiverse with no provider call.
- **Two handles of one path see one file.** Two `r+b` handles wrote `11` and `2` at offset 0; a read after both closes saw `21cdefgh`.

### vfs, as the change verbs answer

EXECUTED, the second probe, on SQLite in memory, for `ann` holding `read_write` at `/work`, `read` at `/readonly`, `add` at `/addonly`:

- **`write` guards.** `if_vid` stale: `vfs.conflict` with the current `version` and `vid`; `if_vid="absent"` or `if_absent` on a file: `vfs.exists`; a vid at an absent path: `vfs.not_found`; onto a directory: `vfs.wrong_kind`, data `kind` `directory`; a parent missing: `vfs.not_found`. The same body again answers `unchanged` at its version.
- **Rights.** `read` creates and overwrites nothing (`permission_denied`). `add` creates, overwrites its own, appends to another's, and neither overwrites nor deletes another's (`permission_denied`). A caller holding nothing is `not_found` at a hidden file; anonymous is `unauthenticated`. The rungs are a ladder, so every rung that writes reads (`src/vfs/ops.py:334-339`); only a policy can let a caller write a path it cannot read.
- **Names.** A write, `mkdir` or `delete` at `/bin/x`, `/dev/null`, `/dev/x`, `/trash/...`, `/proc/x`, `/.vfs/x`, `/mcp/x`, `/`, a control character or a 300-byte segment answers `vfs.invalid`; `/work/a.txt/` writes `/work/a.txt`.
- **`mkdir`**: an existing directory or a file there, `exists`; a parent missing, `not_found`.
- **`delete` with `cascade=False`**: a non-empty directory, `not_empty`; an empty directory and a file are both deleted, so `delete` alone cannot tell `unlink` from `rmdir`.
- **`move`**: onto a file without `replace`, `exists`; with `replace`, done; to a free name with `replace=True`, done; a directory never replaces, `exists`; across mounts, `cross_mount`; a stale source vid, `conflict`.
- **Text and bytes.** `data` that is valid UTF-8 is stored as source `bytes`; `content` holding a NUL is `vfs.invalid` (READ, `src/vfs/models/entry.py:173-175`). An append of non-UTF-8 to a text file makes it bytes. `executable=True` sets the bit; a later write stating nothing keeps it.
- **Through a session's guard.** After the guard's read and another caller's change, the guard's write answers `vfs.conflict.changed`; after a fresh read, it writes; its own write leaves the stamp its next write is held to. A path read as absent and then made by another caller is overwritten by a plain write and refused `exists` by `if_absent=True`. `SessionGuard.write` takes no `if_vid` (a `TypeError`). With `write_guard=False`, a write after another's change lands.
- **Statements**, warm, for a named caller: a new 4 KB file with `if_vid="absent"` 19; an overwrite with its vid 17; `mkdir` 16; `read` with `range=(0, 0)` 3, which answers `vid`, `version`, `size_bytes` and `source` with an empty body.
- **SQLite's largest value** in this build is 1,000,000,000 bytes (`SQLITE_LIMIT_LENGTH`).

## The problem

A program writes the way POSIX lets it: in chunks, at offsets, through several handles, and sometimes dies mid-file. vfs's `write` takes one whole body. Sent through as they arrive, a 100 MiB file is 1,600 versions and a trap leaves a half body. A write with no guard silently erases a change another caller made after the program read the file, which is the lost update the plan's promise forbids. At the reference deployment each program's write rides the write multiplier, about 1,050,000 file writes a day, and must stay one bounded statement under a guard.

## Decisions

### What reaches the store, and when

1. **The write half holds each changed body in memory and writes it as one `write` at a close whose `commit` is true, or at a `sync`.** A `write` or `set_size` call changes the pending body and calls no verb. Reason: vfs has no ranged write, so a whole body is the only thing a `write` can send; a commit at the close makes one version a file closed, not one a chunk. Precedent: NFS's close-to-open rule, where a client flushes at `close` and `fsync` and reports a write's failure there; wasiverse's own path adapter commits a dirty body at a close with commit (READ, `crates/wasiverse-wasi-p1/src/fs.rs:818-824`).
2. **Nothing is written at an open.** An open that creates or truncates marks the pending body changed, and its commit writes the body, an empty one if nothing was written. So `open(p, 'w').close()` makes an empty file, as `touch` does, and truncating an existing file to nothing writes an empty body (EXECUTED, the third probe). Reason: the plan asks that no write of 0 bytes be a version of its own; under the handle protocol none is sent, and an open's own effect lands with its commit.
3. **A close with `commit` false drops the handle's changes, and a body still pending when the run ends is dropped with the provider.** wasiverse closes with commit false at a trap and an abandoned open, and true at every exit whatever its status (READ and EXECUTED, above). So a file a program closed before it ran out of fuel stands, and the file it held open at the trap is not written (EXECUTED, the third probe: `kept.txt` written, `lost.txt` absent); a program that exits 3 with a file open has that file written. A run part 5's deadline cancels writes nothing more. Reason: the `commit` flag is the protocol's statement of what the program meant to keep.
4. **Each change is its own verb call and commits on its own; nothing is undone when a run fails.** A program that writes three files and is refused at the third leaves the first two (EXECUTED, the third probe). The caller learns what landed from the rows beneath the `exec` row (part 3 decision 5) and from `evidence` (decision 21); part 6 decides what a `Run` shows. A program's `unlink`, `rmdir` and overwritten bodies go to the trash or to history and can be restored (`src/vfs/base.py:2300-2309`). Reason: a transaction across a run would hold a lock for the run, which the plan forbids.
5. **One pending body serves every handle of the run open on its path, and the read half answers that path from it.** A second open, a `read_at`, a `stat_handle` and a `stat_path` of a path that holds a pending body answer from its bytes and size, with no verb call; a read open of it is no `read`. A listing (`readdir_page`) shows the store alone, so a file made and not yet closed is not in it. Reason: two handles of one file must see one file, as POSIX gives (EXECUTED, the first probe), and a program that flushes and reads back must see its bytes (EXECUTED, the third probe: `3 abc`). This is the one change to how the read half answers, and only for a path the run has changed itself.
6. **`CallerFiles` gains one keyword-only argument, `hold_bytes: int`: the most bytes the run's pending bodies hold at once.** A `write`, `set_size` or base fetch (decision 7) that would pass it answers `EFBIG` and changes nothing. Part 5 sets the figure and counts it in its memory product; part 6 passes it. Reason: an offset write at 10 GB would otherwise allocate 10 GB; the plan gives every figure to part 5. Precedent: wasiverse's path adapter answers `EFBIG` at its staging limit (READ, `python/wasiverse/_mounts.py:715-718`).
7. **A handle opened to write without `truncate` fetches the stored body whole, the first time the program writes, reads or sets the size through it.** The fetch is part 3's windows (decisions 11 and 12): one charged `read` a MiB, `ESTALE` if the version moves between windows, held against `hold_bytes`. A truncating open, a created file and a handle that only appends never fetch. Reason: a write in the middle of a file needs the bytes around it, and the commit sends them all.

### Each file call

8. **Each call of the write half maps to at most two verb calls:**

    | wasiverse calls | vfs does |
    |---|---|
    | `open` with `create`, `truncate`, `exclusive`, `append` or `access` other than `"ro"` | one `read` of the path, `READ_COLUMNS`, `range=(0, 0)` (decision 9); none for a path with a pending body |
    | `write`, `set_size` | nothing; a base fetch where decision 7 needs one |
    | `sync` | one `write` where the pending body changed since its last commit, else nothing |
    | `close`, `commit` true | one `write` where it changed, else nothing |
    | `close`, `commit` false | nothing |
    | `mkdir` | one `mkdir(path, parents=False, exist_ok=False)` |
    | `unlink` | one `stat` with `{"kind", "version"}` and one `delete(path, cascade=False, if_vid=)` (decision 17) |
    | `rmdir` | one `stat` with `{"kind", "version"}` and one `delete(path, cascade=False, if_vid=)` |
    | `rename` | one `move(old, new, replace=True, if_vid=, if_dest_vid=)` (decision 16) |
    | `set_times` | a handle, nothing; a path, one `stat` (decision 15) |
    | `symlink`, `link` | no method: wasiverse answers `ENOTSUP` with no provider call (EXECUTED) |

    Part 3's `EROFS` rows are replaced, and `caller_mount` returns `HandleMount(files, "/", writable=True)`. Reason: every change that needs the store is one verb as the caller, and the rights are the verbs', not the mount's.
9. **An open to write is one `read` with `range=(0, 0)`.** A directory answers `EISDIR`. A file with `exclusive` and `create` answers `EEXIST`. `not_found` with `create` gives a pending empty body and records `absent`; without `create`, `ENOENT`. Any other refusal is decision 19's errno. A file gives a pending body of its size, unfetched, `Stat("file", size_bytes, mtime_ns)`. Reason: one call of three statements answers kind, size and vid (EXECUTED), and through a session it is the guard's read (decision 23). A missing parent is learned at the commit, `ENOENT` at the close, since `not_found` does not say which segment is missing; choice 3 gives the other side.

### The guard

10. **The run's record, `seen: dict[str, Vid | Literal["absent"]]`, is set by each open, read or write, and by each change.** A read open and a write open set the vid they saw, or `absent` at `not_found`; a commit sets the vid it made; a `delete` sets `absent`; a `move` sets its source `absent` and its destination the moved row's vid. A `stat` and a listing set nothing. Reason: the plan's row asks for "the record of the version each path was read at in a run"; this is it, kept beside part 3's `Opened`, whose `vid` it takes.
11. **Every commit carries the guard of its path: a vid as `if_vid`, `absent` as `if_absent=True`.** A store that holds anything else refuses it, and nothing is written. Reason: `if_vid` exists to "read a file, change it and write it back without erasing a change made in between" (`src/vfs/base.py:2109-2115`); the record extends that to every path the run saw.
12. **A write open whose `read` sees other than the record answers `ESTALE` and opens nothing.** So a program that read a file, and opens it to rewrite after another caller changed it, is told at the open. Reason: the open's read would otherwise move the record, and through a session the stamp, past the version the program's bytes came from.
13. **Each case the guard meets:**
    - *A file the program created in this run*: the first commit carries `if_absent`; each later one the vid the last made. Another caller who creates or changes it in between is refused to the program.
    - *A file opened to write and never read*: the guard is the vid the open saw, so a change between the open and the close refuses the close. The program never saw an earlier version, so nothing before its open is lost.
    - *A file read only in part*: held to the version the part came from, exactly as a file read whole. `read_to` plays no part. Reason: a vid names the whole file, so a change anywhere in it refuses the write; and part 3's decision 6 settles that a stamp keys a version and not bytes. This answers what part 3's decision 6 leaves.
    - *A file another caller changed during the run*: before the program's open, `ESTALE` at the open (decision 12); after it, `ESTALE` at the close or `sync` (EXECUTED, the third probe: `close 72`, the other caller's text kept).
    - *A file the same program changed through a second handle*: one pending body (decision 5), so no refusal; each handle's commit sends both handles' bytes and moves the record (EXECUTED, the third probe).
14. **A refused commit shows the program one errno at the close or the `sync`, and keeps nothing it can lose silently.** Python raises `OSError` from `close` (EXECUTED). At a refused close the pending body is dropped once no other handle holds it. At a refused `sync`, the body and its guard stay, so every later commit of that path is refused too. A commit refused at the close wasiverse makes when a run ends reaches no program, since wasiverse discards that reply; decision 21 keeps it.
15. **`set_times` answers success and changes no time.** With a path it costs one `stat`: present, success; refused, decision 19's errno. vfs keeps no settable time: `updated_at` is set by a change. Reason: `shutil.copy2`, `copytree` and `cp -p` copy and then set times, and a refusal fails them after the copy landed (EXECUTED: `copy2 58`, the copy written). Precedent: the shell's `touch` of an existing file succeeds and changes nothing (`src/vfs/shell/host.py:1070-1073`). Choice 4 gives the other side.
16. **`rename(old, new)` is one `move` with `replace=True`, `if_vid` from the record of `old` and `if_dest_vid` from the record of `new`, each sent only where the record holds it.** A pending body at or beneath `old` is committed first, as a `sync`, and after the move follows to `new`; one at or beneath `new` is detached (decision 17). A directory never replaces: `exists`, `EEXIST`, where POSIX answers `EISDIR` or `ENOTEMPTY`. Across mounts, `EXDEV`, which `shutil.move` and `mv` answer by copying. Reason: POSIX `rename` replaces a file; Perl's `-pi` and every write-then-rename editor rely on it (EXECUTED, the third probe); the destination's guard keeps an in-place edit from erasing a change made after the program read the file.
17. **`unlink` and `rmdir` each read the kind first.** A `stat` with `{"kind", "version"}`: `unlink` of a directory answers `EISDIR`, `rmdir` of a file `ENOTDIR`; then `delete(cascade=False)` with `if_vid` from the record, or from the `stat` where the record holds none. A record of `absent` that meets a file answers `ESTALE`. `unlink` of a path with a pending body deletes the stored file and detaches the body: its handles go on writing to memory and their close writes nothing, as an unlinked open file vanishes at its last close on POSIX. Reason: `delete` with `cascade=False` removes a file and an empty directory alike (EXECUTED).
18. **A handle that only appends commits one `write(append=True)` with no guard.** Its pending body is the appended bytes. A read, a `set_size` or a positioned write through it first fetches the base (decision 7) and turns it into a whole body with a guard. Reason: concurrent appenders each keep what they added (`src/vfs/base.py:2129-2136`), so an append erases nothing; the session's guard never holds an append (`src/vfs/session_guard.py:324-327`).

### The errno a program sees

19. **Part 3's `WRITE_KINDS` moves into `ERRNO_OF`, and `WRITE_KINDS` is removed.** `exists` `EEXIST`; `not_empty` `ENOTEMPTY`; `read_only` `EROFS`; `busy` `EBUSY`; `cross_mount` `EXDEV`; `unavailable.in_doubt` `EIO`. The table then holds all 31 kinds, and part 3's drift test asserts that. Two rules read the call: a refusal of a guard this provider sent, `conflict` or an `exists` answering `if_absent` or an `absent` destination guard, is `ESTALE`, except at the commit of an `exclusive` open, where `exists` is `EEXIST`; an `in_doubt` commit leaves the record unchanged, so a later commit is refused `ESTALE` if the first landed, and never erases. Reason: one table, as part 3's decision 19 asks; a program told `EEXIST` for a file it opened with plain `'w'` would read it as its own mistake.
20. **Each verb of the write half draws one charge before it is called; a write into memory draws none.** Reason: part 3's decision 7, where a charge stands for a verb call. wasiverse still counts each call of the provider, so 100 MiB written in calls of 64 KiB is 1,600 of its file calls and one verb call (EXECUTED); part 5 sets both figures.
21. **`evidence` also keeps every refused change**: a refused commit, `mkdir`, `delete` or `move`. Reason: a refusal at a run's end reaches no program (decision 14), and a line keeps its write refusals (`src/vfs/shell/host.py:1093`). Part 6 decides whether a `Run` carries it.

### Text, bytes and the bit

22. **A commit sends `content` when the bytes are valid UTF-8 and hold no NUL, and `data` otherwise.** A text file stays text and is read back as its text; a bytes file stays bytes, and vfs renders its text later (`src/vfs/base.py:2096-2097`); a program reads the same bytes back either way (part 3 decision 26). No write states `executable`, so a new file starts without the bit and an existing file keeps it (`src/vfs/base.py:2144-2147`); a program cannot set it, since wasiverse sends nothing for `chmod` (EXECUTED). A `move` keeps the moved file's bit (`src/vfs/base.py:2748-2750`), so an editor that writes a temporary file and renames it leaves the target without a bit it held; the caller sets it again with `chmod`. Reason: `data` that is UTF-8 is stored as bytes, and `content` with a NUL is refused (EXECUTED); the shell's rule (`src/vfs/shell/host.py:1106-1111`), with the NUL the model refuses.

### Through a session

23. **`CallerFiles` takes `router: ProgramRouter`, and a session's guard is handed as `SessionRouter(guard)`.** `ProgramRouter` is a protocol in `provider.py`: part 3's `read`, `stat` and `ls`, and `write`, `mkdir`, `delete` and `move` with the keywords decision 8 sends, as the kernel names them; the kernel satisfies it. `SessionRouter` forwards each verb to the guard, drops `if_vid` and `if_dest_vid`, and keeps `if_absent`. Part 6 chooses which is handed. Reason: `SessionGuard.write`, `delete` and `move` take no `if_vid` and send the session's stamp in its place (EXECUTED: `TypeError`; READ, `src/vfs/session_guard.py:310-436`). With `write_guard` on, that stamp is the run's record: every open and base window is the guard's read and stamps the vid it saw; every change leaves the stamp of what it made (`session_guard.py:664-707`); decision 12 refuses an open that would move the stamp past the record; `if_absent` passes the guard to the kernel (EXECUTED). So a program's change through a session is held as a line's is, by the plan's choice 6. Choice 1 gives the other side.
24. **With the session's `write_guard` off, the session's setting holds.** The provider's own check at the open (decision 12) still refuses a file changed since the run read it; a change made by another between the program's open and its close is not refused, as no change of that session is (EXECUTED: the write landed). Reason: a session made with `write_guard=False` asked that its changes be sent as written (`session_guard.py:240-241`).
25. **No change carries a `request_key`, and `edit` is never called.** The provider sends each change once, and `edit` replaces text, not byte ranges.

## Cost

The multipliers are the verb call, about 150,000 a day, and the file write, about 1,050,000 a day. The plan assumes 1,500 runs a day; this part adds the *assumption* that a run writes 10 files.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| A file a program writes | per file write | 2 verb calls, 2 steps, 2 rows: the open's `read` (3 statements) and the commit (17 to 19 on SQLite, EXECUTED); a partial write in an existing file adds `ceil(size / 1 MiB)` reads | 15,000 files a day under the assumption, 1.4% of the day's writes; 30,000 verb calls |
| Through a session | per change | one stamp lookup and one stamp put behind (`session_guard.py:614-641`) | in proportion |
| A program writing 10,000 small files | per run | 20,000 verb calls; Python's 4 wasiverse file calls a file (open, `stat_handle`, write, close; EXECUTED), 40,000; about 220,000 statements | part 5's two counts end it well before; no designed cap |
| A pending body | per run | at most `hold_bytes`; at a commit one more copy, the `str` or `bytes` sent; a body at or past `MEASURE_OFFLOAD_BYTES` is hashed off the loop (`src/vfs/offload.py:253-271`) | about twice `hold_bytes`, counted by part 5 |
| The run's record | per path opened or changed | one entry, a path and a vid | at most one a wasiverse file call |
| A 100 MiB file | per write | 1,600 wasiverse file calls, 1 verb call; the probe's process grew 211 MiB | `hold_bytes` and part 5's count |

- **The largest body a commit can carry is the engine's**: SQLite's 1,000,000,000 bytes (EXECUTED), Postgres's 1 GB a field (its documented limit, not run). Part 5's `hold_bytes` is the bound in front of both; an engine's cap is external, so no size is refused by design.
- **A program's 10,000 writes are not the batch path.** A batch of 10,000 is about ten statements in chunks; a program's are 10,000 single writes, in proportion to the files written. A pipeline writing that many files calls `write(entries)` itself.
- **A small change in a large file costs the whole file**: a fetch of every window (part 3's engine cost per window), the whole body held, and a commit of it. That is what a verb with no ranged write forces; the direction is a ranged write verb, outside this work.
- **No lock and no transaction is held across a run, and a read never waits on a writer.** A pending body is memory, not a lock; each commit is one bounded statement that commits on its own, and waits on nothing a program holds.

## Security

A program is code a caller wrote, run as that caller.

- **What it reaches, as whom**: `write`, `mkdir`, `delete` and `move`, as the authority fixed when the provider was made (part 3 decision 2), judged by the verb's rights, every policy and, through a session, its guard. It cannot set the bit, grant, make an edge or reach a reserved name (`vfs.invalid`, `EINVAL`). It sends paths and bytes, never an authority.
- **What stops it**: the rung (`read` creates nothing; `add` overwrites only its own; `read_write` moves and deletes; EXECUTED); the guard, so it erases no change it did not see; `hold_bytes`, so its memory is bounded; part 5's counts. It learns only an errno; a hidden path answers `ENOENT` at the close, as an absent one does (EXECUTED: `not_found` for a caller holding nothing).
- **What a run can damage is restorable**: a delete goes to the trash and an overwrite keeps its version row (`src/vfs/base.py:2300-2309`).
- **A trap writes nothing more**: what the program held open is dropped (decision 3).

## Left as it is

- **The kernel's verbs and the session's guard.** Decision 23 adapts the guard inside `src/vfs/programs/`; choice 1 names the change to the guard this part does not make.
- **The read half**, but for a path the run holds a pending body for (decision 5).
- **A listing during a run**: it shows the store, not pending bodies.

## Tests

Each is written and seen failing before its code, counts and never reads a clock. In `tests/programs/test_provider_writes.py`, on a file system in memory, calling the methods directly with no program's files, a counting `charge` and a recording router:

- `test_an_open_to_write_is_one_read_and_writes_nothing`: `open` with `create` and `truncate`; one `read`, range `(0, 0)`; no `write`; `seen` holds the vid.
- `test_writes_reach_the_store_once_at_the_close`: 1,000 `write` calls of 10 bytes, then `close(commit=True)`; one `write` verb of 10,000 bytes, one charge for it.
- `test_a_close_without_commit_writes_nothing`: writes, then `close(commit=False)`; zero `write` verbs; the store unchanged.
- `test_an_empty_close_makes_an_empty_file_and_a_truncate_writes_an_empty_body`.
- `test_a_sync_commits_and_the_close_commits_again`: two `write` verbs; the second guarded by the vid the first made.
- `test_a_partial_write_fetches_the_base_and_writes_it_whole`: a 3 MiB file, `write` of 2 bytes at offset 2,000,000; 4 reads, 1 write, the bytes equal.
- `test_a_change_by_another_caller_refuses_the_close`: read, open to write, another caller's write, `close`; `ESTALE`, the other's body kept, one refused fact in `evidence`.
- `test_a_change_before_the_open_refuses_the_open`: read, another caller's write, open to write; `ESTALE`, no pending body.
- `test_a_file_read_in_part_is_held_to_its_version`: one `read_at` of 14 bytes of a 3 MiB file, a rewrite by another, then a commit; `ESTALE`.
- `test_a_created_file_is_guarded_by_absence`: open with `create` of an absent path, another caller makes it, `close`; `ESTALE`; with `exclusive`, `EEXIST`.
- `test_two_handles_share_one_pending_body`: the first probe's `11` and `2`; one commit at each close; no refusal; the store holds `21` and the rest.
- `test_a_pending_path_is_read_and_stated_from_memory`: a write, then `stat_path`, a read open and `read_at`; zero verb calls.
- `test_hold_bytes_refuses_with_efbig`: `hold_bytes=1024`; a write past it and a `set_size` past it answer `EFBIG`; the body unchanged.
- `test_append_commits_an_append_with_no_guard`: one `write(append=True)` carrying no `if_vid`.
- `test_unlink_and_rmdir_read_the_kind`: `unlink` of a directory `EISDIR`, `rmdir` of a file `ENOTDIR`, each one `stat` and no `delete`; `rmdir` of a full directory `ENOTEMPTY`.
- `test_unlink_of_a_pending_path_detaches_its_body`: the close after the unlink writes nothing.
- `test_rename_replaces_and_carries_both_guards`: one `move` with `replace=True`; a destination changed since the run read it, `ESTALE`; across mounts `EXDEV`; a pending source committed first.
- `test_set_times_succeeds_and_changes_nothing`: one `stat` for a path, none for a handle; `updated_at` unchanged; a hidden path `ENOENT`.
- `test_text_and_bytes`: UTF-8 sent as `content`; non-UTF-8 and UTF-8 with a NUL as `data`; no write states `executable`.
- `test_every_error_kind_is_in_the_errno_table`: replaces part 3's test of the two sets; 31 rows; the two rules of decision 19.
- `test_each_change_is_a_step_and_a_row_beneath_the_exec`: part 3's test of context, for `write`, `mkdir`, `delete` and `move`.
- `test_through_a_session_the_router_drops_vids_and_the_guard_holds`: `SessionRouter` over a spied guard; no `if_vid` reaches it; a change by another after the program's read answers `ESTALE` from `vfs.conflict.changed`; with `write_guard=False`, the open check alone refuses.
- `test_the_mount_is_writable`: `caller_mount` answers `writable=True`.

In `tests/programs/test_provider_write_runs.py`, through `wasiverse.run_async` with `caller_mount`:

- `test_awk_writes_a_file_as_its_caller`, marked `programs("awk")`: `awk 'BEGIN { print "x" > "/work/out.txt" }'` writes one file in one `write` verb; for a caller with `read`, the run exits non-zero and nothing is written.
- `test_python_rewrite_and_trap`, marked `programs("python")` and `slow`: the third probe's read-modify-write, refused close, three files, and trap out of fuel; verb counts and store as it records.
- `test_perl_edits_in_place`, marked `programs("perl")`: `perl -pi -e s/a/b/` makes one temporary file, one `write`, one `move`; the target's body changed.

## Scope

In: `src/vfs/programs/provider.py` (the write half of `CallerFiles`, `hold_bytes`, `seen`, the pending body, `ProgramRouter`, `SessionRouter`, `caller_mount` writable, the write rows of `ERRNO_OF`); `tests/programs/test_provider.py` (its drift test and its `EROFS` test replaced), `tests/programs/test_provider_writes.py`, `tests/programs/test_provider_write_runs.py`. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and its CI is the gate.

Out:

- The figure of `hold_bytes`, both counts, the deadline and the memory product: part 5.
- The router handed, the call site, the thread hop and what a `Run` shows of `evidence`: part 6.
- A `SessionGuard` that takes the caller's vid: choice 1.
- A ranged write verb, and a proportional deep read: a storage spec of its own.

## What the docs must say

- The docstrings of `provider.py`: a body is written at its close or sync, guarded by the version the run last saw; a trap drops what was open; `set_times` changes nothing; a program cannot set the bit. They name no spec.
- No page changes before part 6, whose page carries the errno table.

## Not checked

- `awk` was not run: it is not built in this environment. `utils` ran through `run_wasm`.
- No Postgres leg: statements were counted on SQLite; Postgres's 1 GB is its documented limit, not run. A body past an engine's cap was not written, so the kind it answers is not known.
- A cancel by vfs's outer deadline was not run; decision 3 rests on wasiverse's own test of a cancel (READ, `crates/wasiverse-core/tests/crash_and_security.rs:899-1017`).
- The prototype ran on the file system's loop, with no thread hop, and not through a session; the guard's answers were run directly (the second probe).
- The JavaScript program has never been built here.

## Choices to confirm

1. **How a program's change is guarded through a session.** The side taken: `SessionRouter` relies on the session's stamp, which equals the run's record while `write_guard` is on (decisions 23 and 24), and stays inside `src/vfs/programs/` as the plan's row requires. The other side: `SessionGuard.write`, `delete` and `move` take the caller's `if_vid` and refuse where it and the stamp differ, so a program is guarded under `write_guard=False` too; that is a change to `src/vfs/session_guard.py`, outside this part.
2. **When a body is written.** The side taken: at a close with commit and at a `sync`. The other side writes each chunk as it arrives: a version a chunk, and a half body after a trap.
3. **A missing parent.** The side taken: learned at the close (decision 9). The other side adds a `stat` of the parent at each open that creates: one more verb call a new file.
4. **`set_times`.** The side taken: success, no change (decision 15). The other side answers `ENOTSUP`, and `shutil.copy2` fails after its copy.

## One line

A program's writes are held in memory, one body a path, and written as one `write` as the caller at each close or sync that keeps them, guarded by the version the run last saw of the path so a change it did not see refuses the write with `ESTALE`; each change commits on its own, and a trap drops what was still open.
