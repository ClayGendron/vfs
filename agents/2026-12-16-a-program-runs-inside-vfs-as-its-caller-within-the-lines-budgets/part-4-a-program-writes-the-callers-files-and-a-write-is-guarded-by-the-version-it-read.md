# A program writes the caller's files, and a write is refused if the file changed since the program read it

A draft, written on 2026-12-16. It was reviewed twice, on that day and the next ([the review](reviews/part-4-spec-review.md)); this text answers every finding as the review's Disposition and its Round 2 say, the write-ins of Round 2 are in it, and it adds one decision of the guard the plan's amended row for part 4 now gives it. Nothing is built. It was checked against the branch `claude/dreamy-clarke-8bngqn` at `3b86929b`, whose `src/` and `tests/` are those of spec 5's branch at `e47f0f02`, and against wasiverse on the branch `wasiverse-build` of `/home/user/wasi-python` at `b79f2eb`. Its claims about wasiverse were read again on 2026-12-18 against wasiverse on `wasiverse-build` at `75c8eeb`, 266 commits later, by reading alone; no probe was run again, and the text has not been reviewed since. It is part 4 of [the plan](plan.md) for spec 6 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "Programs run inside vfs", and adds the write half to the provider [part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md) makes. It is written from decision 7 of [the Python guest](../2026-11-25-the-python-guest-runs-over-wasi-python-as-the-caller/spec.md) and from wasiverse as built. A line marked READ was read in the named file. A line marked EXECUTED was run by one of four probes under [probes/part-4/](probes/part-4/), each beside its output: [what a writable handle provider is sent](probes/part-4/part_4_what_a_writable_handle_provider_is_sent_for_each_write.py) (the first probe), [what the change verbs answer](probes/part-4/part_4_what_write_mkdir_delete_and_move_answer_a_provider_as_the_caller.py) (the second), [a prototype write half run by Python and Perl over vfs's verbs](probes/part-4/part_4_a_prototype_write_half_over_vfs_verbs_run_by_python_and_perl.py) (the third), and [whether the amended guard loses an update](probes/part-4/part_4_whether_the_amended_guard_loses_an_update.py) (the fourth); the review's probes are named `review_*` where cited. Part 3's names changed on 2026-12-18, after the reviews, which use the earlier ones: `provider.py` is `caller_files.py` and its test files follow it, `Opened` is `OpenHandle`, and wasiverse's `Mount` is written `wasiverse.Mount` (part 3's decisions 2, 3 and 16).

## The outcome wanted

A program writes, makes, removes and renames the caller's files, each change one vfs verb called as the caller, and no change replaces a version the run never saw.

```
$ python3 -c "s=open('/work/a.txt').read(); open('/work/a.txt','w').write(s.upper())"
$ cat /work/a.txt                 # one read, one stat, one write as the caller; the write named the version read
ALPHA
$ python3 -c "
s=open('/work/a.txt').read()      # another caller rewrites a.txt here
f=open('/work/a.txt','w'); f.write(s.lower()); f.close()"
OSError: [Errno 72] Stale file handle   # nothing written; the other caller's text stands
```

- **A body is written once, whole, when the program closes or syncs the file.** Writes in between are held in memory. A program that runs out of fuel with a file open leaves nothing of that file.
- **Every write names, in the same verb call, the version the run last saw of its path.** A change by anyone else since then, another call of the same session included, refuses the write with `ESTALE`, and the store keeps what is there.
- **Each change commits by itself.** A program that writes three files and is refused at the third leaves two.

No caller sees this until part 6 runs a word.

## Builds on

- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, reviewed, not built, built first: `CallerFiles`, its context and charge (decisions 2, 4, 5, 7), the window and its pin (decisions 9 to 13), `OpenHandle` (decision 16), `ERRNO_OF` and `WRITE_KINDS` (decision 19), `evidence` (decision 21), the path rule (decision 23). This part amends some of them for a path the run changed, each named below.
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, not built: the marker `programs(*names)` and the tiers of its decision 27 (`awk` for a write end to end).
- **wasiverse as built at `b79f2eb`**, relied on as it stands, and read again at `75c8eeb`, where each holds: the handle protocol's write half (READ, `python/wasiverse/_types.py:130-162` at `75c8eeb`; `:139-170` at `b79f2eb`), mounted by a `wasiverse.Mount` whose provider has `read_at` now that `HandleMount` is removed (`_types.py:175-189`), an optional method called with the raw request (`_mounts.py:1047-1050`; `:1029-1031` at `b79f2eb`), and when `commit` is true or false (below; the core's file layer, `crates/wasiverse-wasi-p1/src/syscalls/`, is unchanged between the two commits, and `crates/wasiverse-core/src/step.rs` gained one line, at `:718`).
- **The kernel and spec 5, on this branch**: `write` (`src/vfs/base.py:2076-2151`), `delete` (`:2289-2333`), `mkdir` (`:2593-2613`), `move` (`:2729-2764`), the session's guard (`src/vfs/session_guard.py:228-720`), the gate's `normalize_path` (`src/vfs/paths.py:584-606`), the shell's body rule `_body` (`src/vfs/shell/host.py:1106-1111`).
- **[The plan](plan.md)**: its row for part 4 as amended after this part's review (one additive change to `src/vfs/session_guard.py`), the seams "Part 3 and part 4" and "Part 5 and parts 3, 4 and 6", choices 4 and 6, and the Cost rule "a program's writes ride the write multiplier".

## What this part asks of wasiverse

Nothing. Every behaviour below is built on what wasiverse does today.

## Terms

The plan's terms and part 3's hold. This part adds four.

- **A pending body**: the bytes a run has written to one path and not yet written to the store, held in the provider. One per path per run.
- **A commit**: the one `write` that sends a pending body to the store.
- **The run's record**: `CallerFiles.seen`, the version the run last saw of each file it opened, read wholly or in part, wrote, removed or renamed: a vid, or `absent`.
- **The guard of a commit**: what the run's record holds for the path, sent inside the commit as the verb's precondition.

## What the code does today

### wasiverse, as a writing program uses it

EXECUTED, the first probe, with a recording writable provider over an in-memory tree, run by Python and Perl through `run_async` and by `utils` through `run_wasm`, on a wheel built at `b79f2eb`; not run again at `75c8eeb`, where the READ citations below are restated and reading finds each behaviour unchanged:

- **An open to write is one `open` with its flags, and no write of 0 bytes.** `'w'` sent `create`, `truncate`, `access="wo"`; `'a'` sent `create`, `append`; `'r+b'` sent `access="rw"`; `'x'` sent `create`, `exclusive`. The plan's write of 0 bytes was the path protocol's; the handle protocol sends none.
- **Every write reaches the provider as it is made, at most 65,536 bytes a call, with its offset** (READ, `crates/wasiverse-wasi-p1/src/syscalls/fd/io.rs:353-354`, `src/types.rs:315`, unchanged at `75c8eeb`, where `docs/wasiverse/sandbox.md:136` now states it: "One write moves at most 64 KiB, and a larger one takes several calls", each a counted file call). A 100 MiB write was 1,600 calls; 1,000 unbuffered writes of 10 bytes were 1,000 calls; Python's buffered writes were one call at the close. wasiverse holds no body.
- **`close(handle, commit=)` says whether to keep the writes.** True at an explicit close, at a displaced descriptor, and at the end of a run that exited with any status, 0, 1 or 3 (EXECUTED; READ, `syscalls/fd/lifecycle.rs:170-185`, `:211-226`, `wasiverse-core/src/step.rs:899-913` at `75c8eeb`, `:898-912` at `b79f2eb`); false at a trap, a cancel and an abandoned open (EXECUTED out of fuel; READ, `step.rs:902-904`, `syscalls/path.rs:291-304`, `tests/crash_and_security.rs:1018`, at `75c8eeb`; `:901-903` and `:1016` at `b79f2eb`). The reply to a close at a run's end is discarded (`step.rs:557-572`).
- **The other calls.** `os.truncate` was an open and `set_size`; `os.fsync` `sync`; `os.makedirs` a `stat_path` up the tree and one `mkdir` a level; `rename`, `unlink` and `rmdir` one call each. Perl's `-pi` wrote an exclusive temporary file and renamed it over the file. `os.utime` sent `set_times`, `ENOTSUP` with no such method. `os.chmod` sent nothing. `ln` was `ENOTSUP` with no provider call. The handle mount does not buffer until a clean exit as `docs/wasiverse/security.md:20` said of virtual mounts at `b79f2eb`. At `75c8eeb` the page says instead that a writable mount holds the writes to each file the program has open, that they reach the provider when the program exits with any status, and that a stop at a limit, a cancel or a trap throws them away (`docs/wasiverse/security.md:22`; `docs/wasiverse/python.md:152`): what the probe saw. For a handle provider that holding is the provider's own, told by `commit`; wasiverse holds bodies only for a path provider (`python/wasiverse/_mounts.py:706-727`, `:860-896`).
- **Two handles of one path see one file**: `11` then `2` at offset 0 read back `21cdefgh`.

### vfs, as the change verbs answer

EXECUTED, the second probe and the review's, on SQLite in memory:

- **`write` guards.** A stale `if_vid` answers `vfs.conflict`; `if_absent` on a file `vfs.exists`; a vid at an absent path `vfs.not_found`; onto a directory `vfs.wrong_kind`; a missing parent `vfs.not_found`.
- **`delete` with `cascade=False`** removes a file and an empty directory alike, and refuses a full one `not_empty`. **`move`** onto a file needs `replace`; a directory never replaces (`exists`); across mounts `cross_mount`.
- **Through a session's guard**, a write is held to the session's stamp, a vid shared by every call of the session and moved by each; `SessionGuard.write`, `delete` and `move` take no `if_vid` (a `TypeError`). A program's change landed over a version it never saw when a zero-byte `read` or another call of the session moved the stamp (EXECUTED, `review_whether_a_program_can_lose_an_update_through_the_guard_and_the_record`, parts A and B). With `write_guard=False` nothing is held.
- **`stat`** answers `vid`, `version`, `content_hash`, `source` and `size_bytes` in one call and leaves no stamp (EXECUTED by the review).
- **Statements**, warm, for a named caller: a new 4 KB file with `if_vid="absent"` 23; an overwrite with its vid 17; `mkdir` 16; a `stat` 3 to 7.

## The problem

A program writes in chunks, at offsets, through several handles, and sometimes dies mid-file; vfs's `write` takes one whole body. Sent through as they arrive, a 100 MiB file is 1,600 versions and a trap leaves a half body. A write with no guard, or with one another call can move, silently erases a change made after the program read the file. Each such write rides the write multiplier, about 1,050,000 a day.

## Decisions

### What reaches the store, and when

1. **The write half holds each changed body in memory and writes it as one `write` at a close whose `commit` is true, or at a `sync`.** A `write` or `set_size` call changes the pending body and calls no verb. Reason: vfs has no ranged write, so one version a file closed, not one a chunk. Precedent: NFS's close-to-open rule; wasiverse's path adapter commits at a close with commit (READ, `crates/wasiverse-wasi-p1/src/fs.rs:845-851` at `75c8eeb`, `:818-824` at `b79f2eb`; the Python path adapter the same, `python/wasiverse/_mounts.py:879-896`).
2. **Nothing is written at an open.** An open that creates or truncates marks the pending body changed, and its commit writes the body, an empty one if nothing was written: `open(p, 'w').close()` makes an empty file, as `touch` does (EXECUTED, the third probe). Reason: no write of 0 bytes is a version of its own, as the plan asks.
3. **A close with `commit` false drops the handle's changes, and a body still pending when the run ends is dropped with the provider.** So a file closed before a trap stands, and the file held open at the trap is not written (EXECUTED, the third probe); a program that exits 3 with a file open has it written; a run part 5's deadline cancels writes nothing more. Reason: the `commit` flag is the protocol's statement of what the program meant to keep.
4. **Each change is its own verb call and commits on its own; nothing is undone when a run fails.** A program refused at its third file leaves the first two (EXECUTED, the third probe). The rows beneath the `exec` row (part 3 decision 5) and `evidence` (decision 21) show what landed. Reason: a transaction across a run would hold a lock for the run.
5. **One pending body serves every handle of the run on its path, and every read of that path by the run answers from it.** A second open, a `read_at`, a `stat_handle` and a `stat_path` of a path with a pending body answer from its bytes and size with no verb call. A read handle opened before the pending body answers from it from then on, its window dropped. After the pending body's last handle closes, each read handle of the path takes the version and hash of the run's last commit as its `OpenHandle`'s, so a later fetch is pinned to what the run wrote; if that last commit was refused, each read handle that answered from the pending body answers `ESTALE` from then on, since it showed bytes that never landed. Where the pending body ends with no commit because nothing changed, each read handle keeps its own `OpenHandle` and window as before. Where it is dropped by a close with `commit` false, each read handle that answered from it answers `ESTALE` from then on, as for a refused commit. A read handle that answered from a body `unlink` detached keeps reading that body until the handle closes, as an unlinked open file reads on POSIX. A read through any handle of an unfetched pending body fetches the base first, as decision 7 does for the write handle. Reason: two handles of one file see one file (EXECUTED, the first probe), a program reads back what it wrote (EXECUTED, the third probe: `3 abc`), and a reader is not refused by its own run's write.
6. **`CallerFiles` gains one keyword-only argument, `hold_bytes: int`: the most bytes the run's pending bodies hold at once.** A `write`, `set_size` or base fetch that would pass it answers the errno part 5's table names for it, `EFBIG` unless part 5 names another, and changes nothing. Part 5 sets the figure; part 6 passes it. A body `unlink` detached counts against `hold_bytes` until its last handle closes. Reason: an offset write at 10 GB would otherwise allocate 10 GB. Precedent: wasiverse's path adapter answers `EFBIG` at its staging limit (READ, `python/wasiverse/_mounts.py:719-721` at `75c8eeb`; `:715-718` at `b79f2eb`).
7. **A handle opened to write without `truncate` fetches the stored body whole the first time the program writes, reads or sets the size through it.** The fetch is part 3's windows (decisions 11 and 12), one charged `read` a MiB, pinned to the version and hash the open's `stat` saw, `ESTALE` if either moves, held against `hold_bytes`. A truncating open, a created file and a handle that only appends never fetch. Reason: a write in the middle of a file needs the bytes around it, and the commit sends them all.

### Each file call

8. **Each call of the write half maps to at most four verb calls:**

    | wasiverse calls | vfs does |
    |---|---|
    | `open` with `create`, `truncate`, `exclusive`, `append` or `access` other than `"ro"` | one `stat` with `WRITE_STAT_COLUMNS` (decision 9); none for a path with a pending body |
    | `write`, `set_size` | nothing; a base fetch where decision 7 needs one |
    | `sync`; `close` with `commit` true | one `write` where the pending body changed since its last commit, else nothing |
    | `close` with `commit` false | nothing |
    | `mkdir` | one `mkdir(path, parents=False, exist_ok=False)` |
    | `unlink`, `rmdir` | one `stat` with `{"kind", "version"}` and one `delete(path, cascade=False, if_vid=)` (decision 17) |
    | `rename` | one `move(old, new, replace=True, if_vid=, if_dest_vid=)`; or, from a file the run made, one `copy(old, new, replace=True, if_vid=, if_dest_vid=)` and one `delete(old, if_vid=)` where the record holds `new`'s vid, or first one `move` under `if_dest_vid="absent"` where it holds nothing, then the `copy` and the `delete` if that is refused `exists`; a pending `old` is committed first (decision 16) |
    | `set_times` | a handle, nothing; a path, one `stat` (decision 15) |
    | `symlink`, `link` | no method: wasiverse answers `ENOTSUP` with no provider call (EXECUTED) |

    Reason: every change that needs the store is one verb as the caller, and the rights are the verbs'.
9. **An open to write is one `stat` with `WRITE_STAT_COLUMNS`, `{"kind", "size_bytes", "version", "content_hash", "updated_at", "source"}`.** A directory answers `EISDIR`. A file with `exclusive` and `create` answers `EEXIST`. `not_found` with `create` gives a pending empty body and records `absent`; without `create`, `ENOENT`. Any other refusal is decision 19's errno. A file gives an unfetched pending body of its size, `Stat("file", size_bytes, mtime_ns)`. Reason: one call answers kind, size, vid and hash, and leaves no stamp (EXECUTED, the review's part A). A missing parent is learned at the commit, `ENOENT` at the close, since `not_found` does not say which segment is missing; choice 3 gives the other side.

### The guard

10. **The run's record, `seen: dict[str, Vid | Literal["absent"]]`, is keyed by `normalize_path(path)`, the gate's own function, so two spellings the gate takes for one path are one key.** A read open and a write open set the vid they saw, or `absent` at `not_found`; a whole-body commit sets the vid it made; a `delete` sets `absent`; a `move` sets its source `absent` and its destination the moved row's vid; a `copy` sets its destination the copied row's vid. Beside it, `made: set[str]`, keyed the same way, holds each file this run made: a path joins when a `write` or a `copy` of the run answers its row's `status` `created`, leaves at its `delete`, and follows a `move` to its destination; a `move` of a directory re-keys each path of `made` and of the record beneath it to the destination. An append's commit leaves the record as it was, since its vid covers bytes others may have added, as the session's guard also says (`src/vfs/session_guard.py:696-697`). `mkdir`, a `stat` and a listing set nothing, and the record never holds a directory, whose vid moves with its children. The pending bodies are keyed the same way; a path the gate refuses is answered by the verb, never keyed. Reason: the gate NFC-folds and strips blanks (`src/vfs/paths.py:584-606`) where wasiverse resolves only dots and slashes; the session's guard keys its stamps by the same function (`session_guard.py:734-738`). Part 14 sets the running run's `changed` at each commit, `delete`, `move` and `copy` that lands, is refused in doubt or raises; a `mkdir` does not set it; the write half reads nothing of it (added on 2026-12-17 after the review of part 14).
11. **Every commit, `delete` and `move` carries its guard inside the one verb call: a vid as `if_vid` (or `if_dest_vid`), `absent` as `if_absent=True`.** A store that holds anything else refuses it, and nothing is written. So the check and the change are one statement of the storage, and no other caller's change can fall between them. Reason: what `if_vid` is for (`src/vfs/base.py:2109-2115`).
12. **A write open whose `stat` sees other than the record answers `ESTALE` and opens nothing.** So a program that read a file and opens it to rewrite after another caller changed it is told at the open, before any work.
13. **No version the run did not see is ever replaced without the program being told.** A version is seen by a read, by the open that replaces it, or at the instant of the one guarded call that replaces it. Each case:
    - *A file read wholly or in part*: held to the version read. A vid names the whole file, so a change anywhere in it refuses; `read_to` plays no part, which answers what part 3's decision 6 leaves this part.
    - *A file opened to write and never read*: the guard is the vid the open's `stat` saw; the open is the program's explicit replacement of that version, and any later version refuses the close (EXECUTED, the fourth probe, case F).
    - *A file the program created*: the first commit carries `if_absent`; another caller who creates it first is refused to the program (EXECUTED, case G); later commits carry the vid the last made.
    - *A file another caller changed during the run*: before the program's open, `ESTALE` at the open; after it, `ESTALE` at the close or `sync` (EXECUTED, the third probe and the fourth's cases A and D).
    - *A file another call of the same session read or wrote*: the run's own vid still guards, so its commit is refused (EXECUTED, the fourth probe, cases B and B2).
    - *A file the program appended to*: the record stays at the version last read or written whole, so a later whole-body write is refused until the program reads the file again; an append alone is never refused (EXECUTED, cases C and C2: both appended lines kept).
    - *A file read again*: a read moves the record to what it sees, so a program refused `ESTALE` that reads again may write; bytes kept from the earlier read then erase what it read past, as for any caller of `if_vid`.
    - *A rename over, or `unlink` of, a file never read*: the one `move` or the `delete` carrying the `stat`'s vid replaces only the version present at that call, as POSIX `rename` and `unlink` do.
14. **A refused commit shows the program one errno at the close or the `sync`.** Python raises `OSError` from `close` (EXECUTED: `close 72`). At a refused close the pending body is dropped once no other handle holds it; at a refused `sync` the body and its guard stay, so every later commit of that path is refused too. A commit refused at the close wasiverse makes when a run ends reaches no program; decision 21 keeps it.
15. **`set_times` answers success and changes no time.** With a path it costs one `stat`: present, success; refused, decision 19's errno. vfs keeps no settable time. Reason: `shutil.copy2`, `copytree` and `cp -p` copy and then set times, and a refusal fails them after the copy landed (EXECUTED: `copy2 58`). Precedent: the shell's `touch` of an existing file (`src/vfs/shell/host.py:1070-1073`).
16. **`rename(old, new)` is one `move` with `replace=True`, or, where `old` is a file the run made, one `copy` with `replace=True` and one `delete` of `old`; each carries `if_vid` from the record of `old` and `if_dest_vid` from the record of `new`, sent only where the record holds it.** Amended 2026-12-17, from a fact part 8 found. A replacing `move` keeps the moved file's entry and puts the replaced file's entry in the trash with its versions, edges, owner and executable bit (`src/vfs/base.py:2752-2755`), so an edit in place by a temporary file, which is how `sed -i`, Perl's `-pi` and Python's `os.replace` write, left one version where the file had held two, the bit false, and the old file in `/trash` (EXECUTED, [the rename probe](probes/part-4-rename/part_4_what_a_copy_over_and_a_delete_leave_where_a_move_over_loses_the_entry.py), F). A replacing `copy` keeps the destination's entry and archives its displaced body as a version (`base.py:2817-2819`): the same edit left three versions, the bit true, and the temporary alone in `/trash`; a destination changed since the run read it was refused `conflict` with nothing changed; a body equal to the destination's answered `unchanged` and kept its vid (EXECUTED, the same probe, A, B and E). So: where `old` is in `made` and the record of `new` holds a vid, the rename is `copy(old, new, replace=True, if_vid=, if_dest_vid=)` and then `delete(old, cascade=False, if_vid=)`. Where `old` is in `made` and the record holds nothing for `new`, the rename is first `move(old, new, replace=True, if_vid=, if_dest_vid="absent")`, which onto a free path lands and leaves the trash empty and onto an occupied one is refused `exists` with nothing changed (EXECUTED, `probes/part-8/review_what_the_amended_rename_needs_and_answers_beside_the_move.py`, case 5); refused `exists`, it is the `copy`, with no `if_dest_vid`, and the `delete`; any other refusal answers the `rename` with its errno. A refused `copy` answers the `rename` with its errno and nothing is changed. Where the `copy` lands and the `delete` is refused, the `rename` answers 0, since `new` holds the body asked for, the refusal is kept in `evidence` (decision 21), and `old` stays in the record and in `made`. `new` joins `made` only where the copy's row says `created`. A run that ends between the two calls, at `verb_calls` or at its deadline, leaves the temporary in the same way; the next `sed -i` of that file removes it first. In every other case, `old` a directory, a file the run did not make, or `new` recorded `absent`, the rename is the one `move`, which keeps the moved file's entry as the kernel's `move` and a line's `mv` do. The two calls are not one transaction: between them another caller sees `old` and `new` holding the same body, and `new` is replaced in one statement, as POSIX asks of the destination. A `copy` carrying a vid never crosses mounts (`cross_mount`, `EXDEV`; `base.py:2823-2825`). In either form, a pending body at or beneath `old` is committed first, as a `sync`; a refused commit answers the `rename` with its errno and nothing is moved; where the commit lands and the `move` is refused, the `rename` answers the `move`'s errno, the committed body stands at `old`, and the pending body stays at `old` guarded by the vid the commit made; after the move it follows to `new`, whose children keep their vids (EXECUTED, the review's part E). One at or beneath `new` is detached (decision 17). A directory never replaces: `EEXIST`, where POSIX answers `EISDIR` or `ENOTEMPTY`. Across mounts `EXDEV`. A file renamed away and a temporary then renamed onto its path, as `sed -i.bak` and `perl -pi.bak` do, leave the file's entry with the backup: the second rename meets a record of `absent`. This is POSIX's outcome, and the difference from the shell's `sed -i.bak` is listed by part 8. The `copy` needs `contribute` on `new` (`src/vfs/ops.py:378`), the rung of a `write` over it, where the `move` needed `read_write`; the `delete` of a temporary the caller made needs no rung beyond ownership. On a mount that masks `delete`, the `copy` lands and the temporary stays. Reason: POSIX `rename` replaces a file, and Perl's `-pi` relies on it (EXECUTED, the third probe); the destination's guard keeps an in-place edit from erasing a change made after the program read the file (EXECUTED, the fourth probe, case H).
17. **`unlink` and `rmdir` each read the kind first.** A `stat` with `{"kind", "version"}`: `unlink` of a directory answers `EISDIR`, `rmdir` of a file `ENOTDIR`; then `delete(cascade=False)` with `if_vid` from the record, or from the `stat` where the record holds none. A record of `absent` that meets a file answers `ESTALE`. `unlink` of a path with a pending body deletes the stored file and detaches the body: its handles go on writing to memory and their close writes nothing, as an unlinked open file vanishes at its last close on POSIX. Reason: `delete` with `cascade=False` removes a file and an empty directory alike (EXECUTED).
18. **A handle that only appends commits one `write(append=True)` with no guard.** Its pending body is the appended bytes. A read, a `set_size` or a positioned write through it first fetches the base (decision 7) and turns it into a whole body with a guard. Reason: an append erases nothing (`src/vfs/base.py:2129-2136`), and the session's guard never holds one (`session_guard.py:324-327`).

### The errno a program sees

19. **Part 3's `WRITE_KINDS` moves into `ERRNO_OF`, and `WRITE_KINDS` is removed.** `exists` `EEXIST`; `not_empty` `ENOTEMPTY`; `read_only` `EROFS`; `busy` `EBUSY`; `cross_mount` `EXDEV`; `unavailable.in_doubt` `EIO`. The table then holds all 31 kinds. Three rules read the call: a refusal of a guard this provider sent, `conflict`, `conflict.changed`, or an `exists` answering `if_absent`, is `ESTALE`, except at the commit of an `exclusive` open, where `exists` is `EEXIST`; a `not_found` answering a commit or `move` that carried a vid is `ESTALE`, since the file the run saw is gone, while a missing parent under an `absent` guard stays `ENOENT`; an `in_doubt` commit leaves the record unchanged, so a later commit is refused `ESTALE` if the first landed, and never erases. Reason: one table, as part 3's decision 19 asks; a program told `EEXIST` for a file it opened with plain `'w'` would read it as its own mistake.
20. **Each verb of the write half draws one charge before it is called; a write into memory draws none.** Reason: part 3's decision 7. wasiverse still counts each provider call, so 100 MiB in calls of 64 KiB is 1,600 of its file calls and one verb call (EXECUTED at `b79f2eb`; at `75c8eeb` `docs/wasiverse/sandbox.md:136` states the 64 KiB bound and that each write counts); part 5 sets both figures.
21. **`evidence` also keeps every refused change**: a refused commit, `mkdir`, `delete`, `move` or `copy`. A `move` under `if_dest_vid="absent"` refused `exists`, which decision 16 follows with a `copy`, is not kept: it is the provider's own test of the destination, not a change the program was refused. Reason: a refusal at a run's end reaches no program (decision 14), and a line keeps its write refusals (`src/vfs/shell/host.py:1093`). Part 6 decides whether a `Run` carries it.

### Text, bytes and the bit

22. **A commit sends `content` when the bytes are valid UTF-8 and hold no NUL, and `data` otherwise.** A text file stays text and reads back as its text; a bytes file stays bytes, rendered later by `rebuild` (`src/vfs/base.py:2096-2097`); a program reads the same bytes back either way (part 3 decision 26). No write states `executable`, so a new file starts without the bit and an existing file keeps it (`src/vfs/base.py:2144-2147`); a program cannot set it, since wasiverse sends nothing for `chmod` (EXECUTED). A `move` keeps the moved file's bit (`src/vfs/base.py:2748-2750`); an editor that writes a temporary file and renames it over a file keeps the file's bit, since that rename is a `copy` and a `delete` (decision 16), except where the file was renamed away first, as `-i.bak` does, where the file's entry and bit go to the backup (decision 16). Reason: `data` that is UTF-8 is stored as bytes, and `content` with a NUL is refused (EXECUTED; `src/vfs/models/entry.py:173-175`); the shell's rule (`src/vfs/shell/host.py:1106-1111`).

### The router, and a write through a session

23. **`CallerFiles` takes `router: ProgramRouter`, and a session's guard is handed as `SessionRouter(guard)`.** `ProgramRouter` is a protocol in `caller_files.py`: part 3's `read`, `stat` and `ls`, and `write`, `mkdir`, `delete`, `move` and `copy` with the keywords decisions 8 and 16 send, as the kernel names them; the kernel satisfies it. `SessionRouter` forwards each verb to the guard with every keyword, `if_vid` and `if_dest_vid` included. Part 6 chooses which is handed. Reason: `Router.write` takes no `if_vid` (`src/vfs/shell/invocation.py:188-198`).
24. **`SessionGuard.write` and `delete` gain the keyword `if_vid`, and `move` and `copy` gain `if_vid` and `if_dest_vid`, each `None` by default, so no existing caller changes.** `copy` joined on 2026-12-17 with decision 16's amendment: the guard holds each destination a `copy` would replace (`src/vfs/session_guard.py:438-454`), a given `if_dest_vid` is checked against that stamp as below, and a given `if_vid`, the source's, is sent to the kernel as given; the drift test below treats `copy` as it treats `move`. Where one is given: with `write_guard` on, a path whose stamp holds another vid is refused `vfs.conflict.changed` and nothing is dispatched; a given `absent` meeting a stamp that holds a vid is refused the same way; otherwise the given vid is sent to the kernel in place of the stamp's. With `write_guard` off, the given vid is sent. A null stamp, or none, holds nothing, as today. The stamps the change leaves are the guard's as today. Reason: the session's stamp is shared by every call of the session and moved by each, so only the run's record names what the program read (EXECUTED, the review's parts A and B); the stamp check keeps a program as strict as a line of its session, and the kernel's check of the given vid inside the write makes the change and its guard one call (EXECUTED, the fourth probe: cases A, B, B2, C2, D and H refused, the other caller's bytes kept). `AsyncSession` and the sync `Session` are unchanged: `if_vid` and `if_dest_vid` on the guard are for a router inside vfs, and a caller of a session is held by its stamps alone, as today. Each keyword sits where the kernel's signature places it. `tests/test_params.py`'s `test_a_guarded_verb_takes_the_kernels_arguments_but_the_preconditions_it_fills` changes: for `write`, `delete`, `move` and `copy` the guard's shape is the kernel's without `if_vids` and `if_dest_vids`, and `AsyncSession`'s is the guard's without `authority`, `if_vid` and `if_dest_vid`; for every other guarded verb, as today (EXECUTED, `review_whether_the_guards_new_keywords_pass_the_signature_drift_test`: with the keywords added and the test as it is, it fails for all three verbs). This is the plan's one change outside `src/vfs/programs/`.
25. **No change carries a `request_key`, and `edit` is never called.** The provider sends each change once, and `edit` replaces text, not byte ranges.

## Decisions of part 3 this part amends

Decisions 9, 11, 12 and 15 and the Security bound change only for a path the run has changed; decisions 2, 3, 8, 16, 17, 19 and 21 change for every path, since they add the write half; nothing else of part 3 changes.

- **Decision 2**, the router is `Router`: now `ProgramRouter` (decision 23).
- **Decision 3**, `caller_mount` is read-only: now `wasiverse.Mount(files, "/", writable=True)`, written qualified as part 3's decision 3 rules (at `b79f2eb`, `HandleMount(files, "/", writable=True)`; `HandleMount` is removed at `75c8eeb`).
- **Decision 8**, the write rows answer `EROFS`: now decision 8's table here; an open to read of a path with a pending body calls no verb.
- **Decisions 9 and 11**, an open and a `read_at` read a window: for a path with a pending body, answered from it (decision 5).
- **Decision 12**, every window comes from the open's version: after the run's commit, the run's last commit's version and hash (decision 5).
- **Decision 15**, `stat_path` is one `stat`: for a path with a pending body, answered from it.
- **Decision 16**, `OpenHandle` records the read: its vid also sets the run's record (decision 10).
- **Decision 17**, `close` reads no `commit`: a write handle's close commits or drops by it (decisions 1 and 3).
- **Decision 19**, `WRITE_KINDS` answers `EIO`: moved into the table (decision 19 here).
- **Decision 21**, `evidence` keeps read and listing refusals: it also keeps refused changes.
- **Part 3's Security**, at most four windows readable after a revoke: plus the run's pending bodies, up to `hold_bytes`.

## Cost

The multipliers are the verb call, about 150,000 a day, and the file write, about 1,050,000 a day. The plan assumes 1,500 runs a day; this part adds the *assumption* that a run writes 10 files.

| What | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| A file a program writes | per file write | 2 verb calls, 2 steps, 2 rows: the open's `stat` (3 to 7 statements) and the commit (17 to 23 on SQLite, EXECUTED); a partial write in an existing file adds `ceil(size / 1 MiB)` reads | 15,000 files a day under the assumption, 1.4% of the day's writes; 30,000 verb calls |
| Through a session | per change | one stamp lookup, one stamp put behind (`session_guard.py:614-641`) | in proportion |
| A program writing 10,000 small files | per run | 20,000 verb calls (EXECUTED: 2,000 for 1,000); Python's 4 wasiverse file calls a file, 40,000; about 260,000 statements | at the line's default `verb_calls` of 10,000, the one count of the plan's choice 5, a run ends at about 5,000 new files; part 5 sets the figure; no designed cap |
| A pending body | per run | at most `hold_bytes`; at a text commit two more copies, the `str` sent and the UTF-8 bytes `write` encodes from it, at a bytes commit one (EXECUTED, `review_what_one_commit_of_a_large_body_holds_in_memory`, Python's allocations only); the engine's own copy is outside that count | four times `hold_bytes` for part 5's memory product: three measured in Python and one for the engine's bound copy of the body, not measured here |
| The run's record | per path opened or changed | one entry, a path and a vid | at most one a wasiverse file call |

- **The largest body is the engine's**: SQLite's 1,000,000,000 bytes (`SQLITE_LIMIT_LENGTH`, EXECUTED), Postgres's documented 1 GB a field. `hold_bytes` stands in front; no size is refused by design.
- **A program's 10,000 writes are 10,000 single writes, not the batch path**; a pipeline calls `write(entries)` itself.
- **An edit in place by a temporary file is four verb calls and one deleted row**: the temporary's `stat` and `write`, the `copy` and the `delete`, where a `move` made it three. The deleted row is the temporary's, held for the mount's `trash_days`; it rides the deletes row of the reference deployment, about 450,000 deleted rows standing, and how many edits in place a day programs make is not measured (part 8 gives `sed`'s share). The body is copied once more inside the storage. The direction that removes both is a kernel `move` that keeps the destination's entry, outside this work. A rename onto an occupied path the record does not hold is five verb calls.
- **A small change in a large file costs the whole file**, fetched, held and committed; the direction is a ranged write verb, outside this work.
- **No lock and no transaction is held across a run, and a read never waits on a writer**: a pending body is memory, and each commit one bounded statement.

## Security

A program is code a caller wrote, run as that caller.

- **What it reaches, as whom**: `write`, `mkdir`, `delete` and `move`, and `copy`, only for decision 16's rename, as the authority fixed when the provider was made (part 3 decision 2), judged by the verb's rights, every policy and, through a session, its guard. It cannot set the bit, grant, make an edge or reach a reserved name. It sends paths and bytes, never an authority.
- **What stops it**: the rung (`read` creates nothing; `add` overwrites only its own; `read_write` moves and deletes; EXECUTED); the guard, so it replaces no version it did not see, whatever another caller or another call of its session does (decision 13); `hold_bytes`; part 5's counts. It learns only an errno. A path under a prefix the caller holds nothing at answers `ENOENT` under every guard, as an absent one does (EXECUTED, the review's part D); a file the caller may not see in a directory it may write answers a create, a `move` or a `copy` onto it `EACCES` where a free name would land (EXECUTED, `probes/part-8/review_what_a_rename_onto_a_hidden_file_in_a_visible_directory_tells.py`), the kernel's answer to every caller that writes there, which a program neither widens nor hides.
- **A pending body**, up to `hold_bytes`, holds only bytes the program wrote or fetched as its caller; a second open of it is answered from memory with no policy step, so after a revoke those bytes stay readable through the run until the path's last handle closes, as an open file outlives a change of its mode on POSIX.

## Left as it is

The kernel's verbs; the read half of a path the run has not changed; a listing during a run, which shows the store.

## Tests

Each is written and seen failing before its code, counts and never reads a clock. In `tests/programs/test_caller_files_writes.py`, on a file system in memory, calling the methods directly with no program's files, a counting `charge` and a recording router:

- `test_an_open_to_write_is_one_stat_and_writes_nothing`: one `stat`, `WRITE_STAT_COLUMNS`; no `write`; `seen` holds the vid.
- `test_writes_reach_the_store_once_at_the_close`: 1,000 `write` calls of 10 bytes, then `close(commit=True)`; one `write` verb of 10,000 bytes, one charge for it.
- `test_a_close_without_commit_writes_nothing`: zero `write` verbs; the store unchanged.
- `test_an_empty_close_makes_an_empty_file_and_a_truncate_writes_an_empty_body`.
- `test_a_sync_commits_and_the_close_commits_again`: the second guarded by the vid the first made.
- `test_a_partial_write_fetches_the_base_and_writes_it_whole`: a 3 MiB file, 2 bytes at offset 2,000,000; 4 reads, 1 write, the bytes equal.
- `test_a_change_by_another_caller_refuses_the_close`: read, open to write, another caller's write, `close`; `ESTALE`, the other's body kept, one refused fact in `evidence`.
- `test_a_change_before_the_open_refuses_the_open`: `ESTALE`, no pending body.
- `test_a_file_read_in_part_is_held_to_its_version`: one `read_at` of 14 bytes of a 3 MiB file, a rewrite by another, a commit; `ESTALE`.
- `test_a_created_file_is_guarded_by_absence`: another caller makes it before the close; `ESTALE`; with `exclusive`, `EEXIST`.
- `test_a_file_removed_under_the_run_is_estale`: read, another caller's delete, commit; `ESTALE`.
- `test_an_append_leaves_the_record_and_a_later_rewrite_is_refused`: read, another caller's append, the program's append, a truncating open; `ESTALE`, both lines kept.
- `test_two_spellings_of_one_path_share_one_record`: read in NFD, another caller's write, open to write in NFC; `ESTALE`; `seen` holds one key.
- `test_two_handles_share_one_pending_body`: the first probe's `11` and `2`; no refusal; the store holds `21` and the rest.
- `test_a_pending_path_is_read_and_stated_from_memory`: a write, then `stat_path`, a read open and `read_at`; zero verb calls.
- `test_a_reader_opened_before_a_write_sees_the_write_and_is_not_refused`: a 3 MiB file opened to read, opened to write, 2 bytes written at 2,000,000 and closed, then the reader's `read_at(2_000_000, 2)`; the bytes written, no `ESTALE`; with the commit refused, the reader's next `read_at` `ESTALE`; (b) a reader before an `r+` open that writes nothing and closes: the reader's next fetch is one `read` at its own version; (c) a reader's `read_at` of an unfetched pending body: one fetch of the base, the stored bytes; (d) after `unlink`, the switched reader reads the detached bytes.
- `test_hold_bytes_refuses`: `hold_bytes=1024`; a write and a `set_size` past it answer `EFBIG`; the body unchanged.
- `test_append_commits_an_append_with_no_guard`: one `write(append=True)` carrying no `if_vid`.
- `test_mkdir_is_one_mkdir`: an existing name `EEXIST`, a missing parent `ENOENT`, one verb each; `seen` unchanged.
- `test_unlink_and_rmdir_read_the_kind`: `unlink` of a directory `EISDIR`, `rmdir` of a file `ENOTDIR`, each one `stat` and no `delete`; `rmdir` of a full directory `ENOTEMPTY`; `rmdir` of a directory the run made and emptied succeeds.
- `test_unlink_of_a_pending_path_detaches_its_body`: the close after the unlink writes nothing.
- `test_rename_replaces_and_carries_both_guards`: of a file the run did not make, one `move` with `replace=True`; a destination changed since the run read it, `ESTALE`; across mounts `EXDEV`.
- `test_rename_of_a_file_the_run_made_over_a_file_keeps_the_files_entry`: one `copy` with `replace=True` and one `delete`, counted; the file's `versions` grow by one, its executable bit and owner stand, and `/trash` holds the temporary alone; a destination changed since the run read it, `ESTALE`, and both files stand; onto a path recorded `absent`, one `move` and no `copy`; onto a path the record does not hold and nothing occupies, one `move` and no `copy`, and `/trash` empty; onto such a path a file occupies, one refused `move`, one `copy` and one `delete`, and `evidence` holds no fact of the refused `move`; onto a file the caller may not see in a directory it may write, `EACCES`, no `copy` after it, and that file unchanged; onto such a path under a prefix the caller holds nothing at, `ENOENT`, as for an absent one; a directory moved with a file the run made beneath it, then that file renamed over a file, is the `copy` and the `delete`; a refused `delete` after a landed `copy` answers 0 and is kept in `evidence`; across mounts `EXDEV` with nothing copied.
- `test_rename_commits_a_pending_source_first`: one `write` then the rename's calls; a refused commit moves and copies nothing.
- `test_set_times_succeeds_and_changes_nothing`: one `stat` for a path, none for a handle; `updated_at` unchanged; a hidden path `ENOENT`.
- `test_text_and_bytes`: UTF-8 sent as `content`; non-UTF-8 and UTF-8 with a NUL as `data`; no write states `executable`.
- `test_no_change_carries_a_request_key_and_edit_is_never_called`: across every test of this file.
- `test_every_error_kind_is_in_the_errno_table`: replaces part 3's test of the two sets; 31 rows; the three rules of decision 19.
- `test_each_change_is_a_step_and_a_row_beneath_the_exec`: part 3's test of context, for `write`, `mkdir`, `delete`, `move` and `copy`.
- `test_through_a_session_the_record_and_the_stamp_both_hold`: through `SessionRouter`: (a) the session read v1, another caller wrote v2, a truncating open and commit: `ESTALE`, v2 kept, the stamp still v1; (b) the program read v1, another caller wrote v2, another call of the session read v2, the commit: `ESTALE`; (c) with `write_guard=False`, a change between the open and the close: `ESTALE`.

In `tests/base/test_session_guard.py`:

- `test_a_given_vid_is_sent_and_a_differing_stamp_refuses`: for `write`, `delete`, `move` and `copy` (`if_vid` and `if_dest_vid`): with no stamp, the given vid reaches the kernel; with a stamp of another vid, `vfs.conflict.changed` and zero kernel calls; with `write_guard=False`, the given vid reaches the kernel; with no keyword, behaviour as today.

In `tests/programs/test_caller_files_write_runs.py`, through `wasiverse.run_async` with `caller_mount`:

- `test_awk_writes_a_file_as_its_caller`, marked `programs("awk")`: `awk 'BEGIN { print "x" > "/work/out.txt" }'` writes one file in one `write` verb; for a caller with `read`, the run exits non-zero and nothing is written.
- `test_python_rewrite_and_trap`, marked `programs("python")` and `slow`: the third probe's read-modify-write, refused close, three files and trap out of fuel; verb counts and store as it records.
- `test_perl_edits_in_place`, marked `programs("perl")`: `perl -pi -e s/a/b/` makes one temporary file, one `write`, one `copy` and one `delete`; the target's body changed and its earlier version is kept.

## Scope

In: `src/vfs/programs/caller_files.py` (the write half of `CallerFiles`, `hold_bytes`, `seen`, the pending body, `WRITE_STAT_COLUMNS`, `ProgramRouter`, `SessionRouter`, `caller_mount` writable, the write rows of `ERRNO_OF`); `src/vfs/session_guard.py` (the keywords of decision 24, `copy`'s among them); `tests/programs/test_caller_files.py` (its drift test and its `EROFS` test replaced), `tests/programs/test_caller_files_writes.py`, `tests/programs/test_caller_files_write_runs.py`, `tests/base/test_session_guard.py`. The pull request runs the test files it touches with `ruff check`, `ruff format --check` and `ty check`, and its CI is the gate. Also `tests/test_params.py`, the guard's signature drift test, as decision 24 says.

Out:

- The figure and errno of `hold_bytes`, both counts, the deadline and the memory product: part 5.
- The router handed, the call site, the thread hop and what a `Run` shows of `evidence`: part 6.
- A ranged write verb, and a proportional deep read: a storage spec of its own.

## What the docs must say

- The docstrings of `caller_files.py` say decisions 1, 3, 13, 15 and 22 in words; those of `SessionGuard.write`, `delete`, `move` and `copy` say decision 24. They name no spec.
- No page changes before part 6, whose page carries the errno table.

## Not checked

- `awk` was not run: it is not built here. `utils` ran through `run_wasm`.
- No Postgres leg; Postgres's 1 GB is its documented limit. A body past an engine's cap was not written, so the kind it answers is not known.
- A cancel by vfs's outer deadline was not run; decision 3 rests on wasiverse's own test of a cancel.
- The amended rule was run as verb calls in the order the decisions make them, with a sketch of the amended guard in the probe (the fourth probe), not with a program: cases A, B, B2, C, C2, D, E, F, G and H. The read handle's switch to a pending body (decision 5), a refused `sync`, and decision 16's pending source are reasoned, not run.
- The third probe ran on the file system's loop, with no thread hop and no session.
- The reading of 2026-12-18 at `75c8eeb` ran no probe again. Every EXECUTED line ran on a wheel built at `b79f2eb`. The handle adapter (`python/wasiverse/_mounts.py:953-1126`) and the core's file layer (`crates/wasiverse-wasi-p1/src/syscalls/`) read the same at both commits, so the flags of an open, the 64 KiB a write call and the `commit` rule are expected to hold; the Python host around them was rewritten around the Rust front door, and the Python set was rebuilt, so the counts of wasiverse file calls a Python write makes were not measured again.
- At `75c8eeb` a cancel of `run_async` while a provider call is awaited calls the run's `cancel` and raises at once (`python/wasiverse/_drive.py:230-236`), and the run is closed in a `finally` (`_run.py:263-266`); whether the core then sends `close(commit=False)` for each open handle, as its own test expects of a cancel (`crates/wasiverse-core/tests/crash_and_security.rs:1018`), or sends none, was not read to its end. Decision 3 holds either way, since a pending body is dropped with the provider.

## Choices to confirm

1. **How a write through a session is guarded.** The side taken: the run's vid is passed to the session's guard, which also refuses where its stamp differs (decision 24), as the plan's amended row gives. The other side relies on the session's stamp alone, which another call of the session moves (EXECUTED, the review's part B).
2. **When a body is written.** The side taken: at a close with commit and at a `sync`. The other side writes each chunk: a version a chunk, a half body after a trap.
3. **A missing parent.** The side taken: learned at the close (decision 9). The other side adds a `stat` of the parent at each open that creates: one more verb call a new file.
4. **`set_times`.** The side taken: success, no change (decision 15). The other side answers `ENOTSUP`, and `shutil.copy2` fails after its copy.
5. **What a rename over a file keeps.** The side taken, amended 2026-12-17: from a file the run made, the destination keeps its entry and gains a version, by a `copy` and a `delete` (decision 16). The other side is the one `move` for every rename, one verb call fewer, which puts the edited file's history, edges and executable bit in the trash at every edit in place.

## One line

A program's writes are held in memory, one body a path, and written as one `write` as the caller at each close or sync that keeps them, carrying in that same call the version the run last saw of the path, through the session's guard when there is one, so a change it did not see refuses the write with `ESTALE`; each change commits on its own, and a trap drops what was still open.
