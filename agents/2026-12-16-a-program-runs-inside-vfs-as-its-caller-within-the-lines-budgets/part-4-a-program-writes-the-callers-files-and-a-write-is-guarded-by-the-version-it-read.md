# A program writes the caller's files, and a write is refused if the file changed since the program read it

A draft, written on 2026-12-16 and rewritten on 2026-12-22 for the release of wasiverse 0.1.0. It is part 4 of [the plan](plan.md). It was built on 2026-12-22, and `## Built` holds the departures. It was reviewed twice on 2026-12-22 and amended for every finding, and the standing verdict of [the review](reviews/part-4-spec-review.md) is "Fit to build". It was checked against spec 5's follow-up branch, `spec-5-side-specs`, at `14eed554`, and against wasiverse 0.1.0, tag `wasiverse-v0.1.0`, commit `08726512`. READ marks a fact read in the named file. EXECUTED marks a fact run by a probe, each beside its output. The probes of this rewrite are under [probes/release-0.1.0/](probes/release-0.1.0/): *what programs send* is `what_each_program_sends_a_writable_handle_provider`, *what a refusal looks like* is `what_a_program_sees_when_a_write_is_refused`, and *the prototype* is `a_prototype_write_half_over_vfs_verbs`, a sketch of the decisions below over vfs's verbs, run by Python, `node`, `sed`, Perl, `awk` and `sqlite3`; and *the direct calls* is `what_the_write_half_answers_when_called_directly`, the same sketch called with no program.

## The outcome wanted

A program saves a file as any program does. The save is a vfs `write` as the caller, and it never erases a change the program did not see.

```
$ python3 -c "s = open('/work/a.txt').read(); open('/work/a.txt', 'w').write(s.upper())"
```

- **One saved file is one version.** A program that writes a file in a thousand pieces and closes it leaves one new version.
- **A lost update is refused.** Where another caller changed `/work/a.txt` after the program read it, the save fails with `ESTALE`, "Stale file handle", and the other caller's text stays.
- **Edits in place keep the file.** After `sed -i`, `perl -pi` or Python's `os.replace`, the file keeps its history, owner and executable bit.
- **The caller's rights hold.** A program changes only what its caller could change.
- **A save cut short is never kept.** Where a program could not write all of a file, the old file stays, and the caller of `exec` is told, whatever the program's status says.
- **What was saved stays, and what was open at a stop does not.** A run ended by a budget keeps the files it had closed. A file still open is as it was.
- **Through a session, a rewind puts a program's changes back.**

## Builds on

- **[Part 3](part-3-a-program-reads-the-callers-files-and-each-file-call-is-a-verb-judged-as-the-caller.md)**, not built, built first: `CallerFiles`, `caller_mount`, `OpenHandle`, `ERRNO_OF`, `WRITE_KINDS`, `errno_of`, `evidence`, `charge`, `windows` and the pinned window. Decisions of part 3 are cited as "part 3's decision N".
- **[Part 2](part-2-vfs-depends-on-wasiverse-and-a-programs-files-are-found-in-a-local-store.md)**, not built: the pinned dependency, the marker `programs(*names)`, and `shared_wasiverse()` in `src/vfs/programs/store.py`, through which every run is made.
- **[Part 5](part-5-a-run-is-bounded-by-the-lines-budgets.md)**, not built: it hands `hold_bytes`, 64 MiB by default, and names `EFBIG` as the answer past it. It cancels a run that passes a budget, and awaits a cancelled run that has made a verb call (its decision 20). So a commit in flight at the deadline has settled before `exec` answers, and `evidence` is whole when part 6 reads it. This part relies on both. The two parts can be written side by side.
- **The verbs**: `stat`, `write`, `delete`, `mkdir`, `move` and `copy` (`src/vfs/base.py:2120`, `:2303`, `:2516`, `:2820`, `:2971`, `:3038`), and the session's guard (`src/vfs/session_guard.py`).
- **wasiverse's handle protocol** (READ, `python/wasiverse/_types.py`, `HandleFileProvider`).

## Terms

The plan's terms and part 3's hold. This part adds four.

- **A pending body**: the bytes a run has written to one path and not yet written to the store. The provider holds it in memory, one a path.
- **A commit**: the one `write` that sends a pending body to the store.
- **The run's record**: the version the run last saw of each file it read or changed. It is a vid, or `absent`. A *vid* names one entry at one version, and vfs's verbs take one as a condition: `if_vid` for the file changed, `if_dest_vid` for the file replaced.
- **Append-only**: said of a pending body that holds only bytes added to the end.

## What is so today

What wasiverse sends (EXECUTED, *what programs send*):

- **An open to write is one `open` with its flags, and no write follows it.** `'w'` sends `create` and `truncate`; `'a'` sends `create` and `append`; `'x'` sends `create` and `exclusive`; `'r+'` sends `access="rw"`. A write of 0 bytes at the open is sent only to a provider that answers by path, which this one is not.
- **Bytes arrive as they are written, at most 65,536 a call.** 1 MiB is 16 calls. wasiverse holds no body for this kind of provider.
- **`close` carries `commit`.** It is true at each explicit close and at the end of a run that exits with any status, 3 or an uncaught exception included. It is false for each file still open when a run is stopped.
- **On a cancelled run, `close(commit=False)` reaches a plain function and never a coroutine.** A coroutine is closed without being run (READ, `python/wasiverse/_drive.py`; EXECUTED, *what a refusal looks like*). With a plain `close`, both open handles of a cancelled run were closed (EXECUTED, the prototype).
- **Editors save by a rename.** `sed -i` and `perl -pi` write a temporary file and rename it over the file.
- **`sqlite3` opens its database `rw` for a plain `select`** (EXECUTED in the review).
- **`shutil.copy2` sets times after its copy**, and `os.chmod` sends nothing.

What a program does with a refusal (EXECUTED, *what a refusal looks like*):

- **A refusal at the open is always seen.** Python raises, and `awk` exits 2.
- **A refusal at the close is often missed.** Python raises from `close` and from `with`. But `open(p, 'w').write(x)` with no name for the file prints a note and exits 0. `awk` prints a message and exits 0. `node`'s `writeFileSync` exits 0 and says nothing. Perl that checks neither `print` nor `close` exits 0 after a refused write, and its file is still closed with `commit` true (EXECUTED, the prototype).

What vfs answers:

- **`stat` can say whether the caller may write.** `can_write` is, for a file, whether an overwrite would pass, and for a directory, whether a new name may be created in it (`src/vfs/models/entry.py:555-561`).
- **A replacing `move` puts the replaced file in the trash**, with its history, owner and bit. **A replacing `copy` keeps the file's entry** and archives the old body as a version (`src/vfs/base.py:2995`, `:3060`). EXECUTED again on this tree, [the rename probe](probes/part-4-rename/part_4_what_a_copy_over_and_a_delete_leave_where_a_move_over_loses_the_entry.py).
- **An append can carry a condition too.** `write(append=True, if_vid=)` lands where the vid still holds and answers `vfs.conflict` where it does not, also at the rung `add` (EXECUTED in the review).
- **The session's guard takes no vid from its caller.** It fills one from the session's stamp, the version any call of the session last saw. So a program's write could land over a version only another call had read (EXECUTED again on this tree, [the guard probe](probes/part-4/review_whether_a_program_can_lose_an_update_through_the_guard_and_the_record.py)).

## The problem

A program reads a file, works, and writes it back. Another caller may write in between. A plain write would erase that change and tell no one.

vfs already refuses this for a caller that names the version it read. A program names no version: it only opens and closes files. So the provider must remember for it, and must send the version inside the one call that changes the file.

Three more things stand in the way. vfs has no write of a range, and each `write` is a version, so sixteen pieces must not become sixteen versions. A rename over a file would lose the file's history. And several programs never report a refused close, so whatever can be known at the open must be said there.

## Decisions

### What reaches the store, and when

1. **`CallerFiles` holds each changed body in memory and sends it as one `write`, at a close whose `commit` is true or at a `sync`.** `write` and `set_size` change the pending body and call no verb. Reason: one version for each file saved. Choice 2 gives the other side.
2. **Nothing is written at an open.** An open that creates or truncates marks the pending body as changed. If no bytes follow, the commit writes an empty body, so `open(p, 'w').close()` makes an empty file (EXECUTED, the prototype). This is the whole rule for the write of 0 bytes the plan speaks of.
3. **A close with `commit` false writes nothing.** A stopped or cancelled run therefore leaves every file it had closed and changes no file it held open (EXECUTED, out of fuel and cancelled). A commit in flight at a cancel is cancelled with its verb, and lands whole or not at all (part 5's decision 21). Nothing is written after that, and part 5 waits for that verb before `exec` answers.
4. **`close` is a plain `def`.** With `commit` false, or with nothing changed and no refused write, it finishes at once and returns `None`. Otherwise it returns the commit's coroutine, which wasiverse awaits. It drops the handle before it returns in both cases, and the body's place is let go even where the commit raises. `open`, `write`, `set_size`, `sync`, `mkdir`, `remove`, `rmdir`, `rename`, `set_times` and part 3's three are coroutines; `stat_handle` and `set_flags` stay plain. Reason: wasiverse drops a coroutine `close` when a run is cancelled, and the provider would keep its handles.
5. **Each change is one verb call and stands on its own. Nothing is undone when a run fails.** A program refused at its third file leaves the first two. Reason: a transaction held across a run would be a lock held across a run.
6. **One pending body serves every writing handle of the run on its path.**
    - The record is `PendingBody`, a dataclass with `slots=True`: `path`, `guard: Vid | Literal["absent"] | None`, `size`, `mtime_ns`, `source`, `data: bytearray | None`, `tail: bytearray | None`, `changed`, `exclusive`, `mixed`, `shown`, `failed: FailedWrite | None`, `can_write: bool`, `doubted: bool`, `writers`, the handles that write it, and `users` and `counted`, which say when its bytes stop counting toward `hold_bytes`. `data` is the whole body once it is held. `tail` is the unsent added bytes while the body is append-only, and `None` otherwise. `OpenHandle` gains `body: PendingBody | None` and `sink: bool`.
    - A second open to write of the path, and a `stat_path` of it, are answered from the pending body with no verb call. A second open with `create` and `exclusive` answers `EEXIST`. Its time is the store's until its first change, and then the time of its last change.
    - An open to read while the body is changed joins it, with no verb call. While the body is unchanged, an open to read is part 3's own.
    - At the body's first change, each read handle of the path whose own open saw the vid that is the body's guard joins it and drops its window, and the body is then `shown` (decision 7). Any other read handle keeps its window and its pin, so a fetch it needs answers `ESTALE`. Reason: one handle must never give bytes of two versions, which a program could then save as one body.
    - A joined handle reads that body until it closes, whether or not a commit lands.
    - **An append-only body becomes a whole one by a truncating open, a `set_size` or a write in the middle, and the run's record is looked at first.** Where the body is `mixed` (decision 15), or the record holds anything but the body's guard, the call answers `ESTALE` and changes nothing. A truncating open and a `set_size` to 0 make the same check on every pending body. A body detached from its path is not checked. A body whose guard is `None` never becomes whole: each of the three ways answers `ENOTSUP`, and so does a read through its handles. A truncating open of a body whose `stat` did not say `can_write` answers `EACCES`, so `PendingBody` keeps `can_write`; it is true for a file the run creates. Reason: an append is not held to the record at its open, so without this check a program that read a file, appended and then cut it would erase a change made in between (EXECUTED in the review). With it, each of the three ways is refused and the other caller's text stays (EXECUTED, the direct calls).
    - A pending body leaves the path when its last writing handle closes. The next open asks the store.

    Reason: two handles on one file must see one file, and a program must read back what it wrote (EXECUTED, the prototype).
7. **A body is held whole only once it is changed, and a writing handle that only reads holds windows.**
    - *Until the first change, and again once an append-only body has nothing unsent*, a read through a writing or joined handle is part 3's decision 11: one window at a time, held by the handle and counted among `HELD_WINDOWS`. A read at or past the body's size answers `b""` with no verb.
    - **The first window a program is shown of a body is the `router`'s `read`**, and marks the body `shown`. The version it answers is the one the body is held to from then on, in place of the one the open's `stat` saw: the guard becomes its vid, `size` its size, `source` its source, and `mixed` is cleared. The run's record becomes that vid. Through a session this read leaves the guard's stamp, as an open to read does, and the stamp names the version the program was given.
    - **Every other fetch is called on `windows`, never on `router`, and must be of the guard's version.** A row with another `vid`, `not_found` or `wrong_kind` answers `ESTALE`, and so does any read of a `mixed` body that was already `shown`. A first window refused `not_found` or `wrong_kind` is `ESTALE` too, and any other refusal is `errno_of`'s. Reason: such a fetch is refused to the program where the version has moved, and through the guard it would leave a stamp of a version nobody was shown.
    - *The whole body is gathered* at the first write in the middle, at a `set_size` other than 0, and at a read of an append-only body with unsent bytes. It takes the window the handle holds and fetches the others in turn, one charged `read` a MiB. A gather for a read is a read, so its first window follows the rule above and it sets the record. A gather for a change shows the program nothing: it is read on `windows` alone, at the version the guard names, and leaves the record as it is. A truncated or created body gathers nothing.

    Reason: `sqlite3` opens `rw` to answer a `select`, and a read must cost what it returns. A 3 MiB file opened `r+` and read in two places took 2 windows while the run could hold only 1 MiB (EXECUTED, the prototype). An edit through `r+`, in a session that had been shown an older version, reads the current body and lands; the same edit with nothing read is refused (EXECUTED, the prototype). A write in the middle needs the bytes around it, since the commit sends them all.
8. **`CallerFiles` gains the keyword `hold_bytes: int`, the most bytes its pending bodies hold together, and a body with a refused write is never saved.** The constructor is `CallerFiles(router: ProgramRouter, authority: Authority, *, charge: Callable[[], Errno | None], hold_bytes: int, windows: Router | None = None)`. `windows` is what every fetch of part 3's decision 11 calls `read` on, and is `router` where it is `None`; part 6 hands the file system itself there when `router` is a session's guard.
    - A `write`, `set_size` or gather that would pass `hold_bytes` answers `EFBIG` and changes nothing. `data` and `tail` both count, until the body's last handle closes, a joined reader's included.
    - **A `write` or `set_size` that is refused for any reason marks the body `failed`.** `FailedWrite` is a `NamedTuple` of `errno: Errno` and `fact: ResultError | None`, `None` for a refusal by `charge`, and the first refusal is the one kept. While the mark stands, every `write`, `set_size`, `sync` and committing `close` of the body answers that errno, and nothing reaches the store. So the file stays as it was at the last commit that landed.
    - A `set_size` to 0, or a truncating open, that succeeds clears the mark, since the program begins the body again.
    - **At the first `sync` or `close` refused by the mark, the fact joins `evidence`, each distinct fact once.** It is at the file's path. Its kind is `vfs.budget_exhausted` for `hold_bytes`, with data `{"budget": "hold_bytes", "limit": N}`; `vfs.conflict.changed` for `ESTALE`; and otherwise the kind of the refused fetch. Its message says the file was not saved, and why. A refusal by `charge` adds none, since the run then ends by its count and says so.

    Reason: a program that does not check its writes would otherwise close half a body over a good file and exit 0. EXECUTED (the prototype): Perl wrote 300,000 bytes over a file of 10 with 100,000 allowed, printed "saved" and exited 0; the 10 bytes stood, and one fact was kept. A write at offset 10 GB is refused in place of allocating 10 GB. No size is refused beyond the host's own figure.

### Opening to write

9. **An open to write is one `stat` with `WRITE_STAT_COLUMNS`, and it refuses there whatever can be known there.** An open is *to write* when it carries `create`, `truncate`, `exclusive` or `append`, or an `access` other than `"ro"`. The columns are `{"kind", "size_bytes", "version", "content_hash", "updated_at", "source", "can_write"}`. **An open to write of `/dev/null` comes first, and opens a sink with no verb call.** Its writes answer their full count, its reads `b""`, its size is 0, and its `set_size`, `sync` and `close` succeed and write nothing. With `create` and `exclusive` it answers `EEXIST`. For every other path the checks run in this order:

    | What the `stat` says | Answer |
    |---|---|
    | a directory | `EISDIR` |
    | a file, with `create` and `exclusive` | `EEXIST` |
    | a file, with `append` and without `truncate` | opens; `can_write` is not read |
    | a file the caller cannot overwrite | `EACCES` |
    | a file whose row has no vid | `ENOTSUP` |
    | a file at another version than the record holds, or where it holds `absent` | `ESTALE` |
    | any other file | opens |
    | `not_found`, without `create` | `ENOENT` |
    | `not_found`, with `create` | decision 10, then opens; `ESTALE` where the record holds a vid, but for an append, which opens |
    | any other refusal | part 3's `errno_of` |

    Reason: `node` and `awk` exit 0 when only the close is refused. An append needs less than an overwrite: at the rung `add` a caller may append to a file it may not replace (EXECUTED, the prototype). `can_write` is read as true only when it is `True`, so any other path of `/dev`, and any of `/bin`, answers `EACCES`. A mount whose storage issues no vid cannot be guarded, so its files are only read or appended to. Throwing output away is an ordinary thing for a program to do: Python, `awk` and `node` each wrote to `/dev/null` and exited 0 (EXECUTED, the prototype).
10. **An open that creates also asks for the parent folder once a run.** One `stat` of the parent answers `ENOENT` if it is missing, `ENOTDIR` if it is a file, and `EACCES` if `can_write` is not true. A folder that passes joins `folders: set[str]`, so 1,000 new files in one folder cost one more verb call in all (EXECUTED, the prototype). The set loses a path the run removes or renames, and all beneath it. Reason: the same as decision 9's. Choice 3 gives the other side.
11. **These checks only speak early. The commit decides.** Rights, a policy or the folder can change after the open, and then the close is refused.

### The guard

12. **The run's record is `seen: dict[str, Vid | Literal["absent"]]`, keyed by `normalize_path(path)`** (`src/vfs/paths.py:592`), as pending bodies, `made` and `folders` are. So two spellings that vfs takes for one path are one key. What sets it:

    | Event | The record becomes |
    |---|---|
    | an open for reading | the vid read |
    | a read through a writing or joined handle that asks the store | the body's guard, which the first such read may move (decision 7) |
    | an open for reading answered `not_found` | `absent` |
    | a commit of a whole body | the vid it made |
    | a commit of an append | the vid it made, where it was sent under the vid the record held or answered `created`; otherwise unchanged |
    | `remove` | `absent` |
    | `rename` of a file | `absent` at the old path, the new row's vid at the new |
    | an open to write, `stat_path`, a listing, `mkdir` | unchanged |

    The record holds no directory, because a directory's vid moves with its children.
13. **Every commit carries its guard inside the one `write`.** The guard is the vid that the open's `stat` saw, or `absent`. A first read through the handle moves it to the vid read (decision 7), and a commit to the vid it made. It is sent as `if_vid`, and `absent` as `if_vid="absent"`, never as `if_absent`, so that a session's stamp is looked up (decision 26). An append may drop it (decision 15). The storage checks and writes in one step, so no change can fall between the two.
14. **No version the program did not see is replaced without telling it:**
    - *A file read, wholly or in part*: held to the version read. A change anywhere in the file refuses.
    - *A file opened to write and never read*: held to the version present at the open. Opening with `'w'` is the program's own choice to replace that version.
    - *A file the program creates*: refused if another caller creates it first.
    - *A file changed during the run*: `ESTALE` at the open if the change came before it, and at the close or `sync` otherwise.
    - *A file read again*: held to the newer version. This is how a program recovers from `ESTALE`.
    - *A file renamed over or removed, and never read*: the version present at that one call is replaced, as POSIX does.
15. **An append is sent under the body's guard first, and sent again bare if another change came between.** An append must land, so it is never refused for a change by others, but for the one case of doubt below.
    - The first call is `write(append=True, if_vid=<the guard>)`. If it lands, no change came between. The guard becomes the vid it made, and so does the record where the record held the old guard.
    - If it is refused `conflict`, `conflict.changed` or `not_found` at the file's path, the body is marked `mixed`, and the append is sent once more with no vid. That first refusal is not kept in `evidence`. While `mixed`, later appends are sent once, with no vid, and the record and the guard stay.
    - Where the guard is `absent` or `None`, the append is sent once with no vid. If it answers `created`, the guard and the record become the vid it made. Otherwise the body is `mixed`.
    - After an append answered `in_doubt`, a later refusal under the guard is not sent again bare. It answers `ESTALE` and is kept in `evidence`, since the bytes may already be there. `doubted` marks such a body. An append of a body that has no vid or is `mixed` marks the body `failed` with `EIO` on `in_doubt`, since nothing can tell whether it landed, and so does one whose guard is `absent`. A first read never moves the guard of a doubted body, and answers `ESTALE` where it finds another version, or the bytes would be sent under a guard that lets them land twice.
    - After a landed append the tail is empty and `size` is the row's. A `mixed` body drops `data`, which no longer says what is stored.
    - An open with `exclusive` is never append-only, nor is one with `truncate`.

    Reason: only the storage can say whether another change came between. So a lone program that reads a log, appends to it and then rewrites, renames or removes it is never refused, and one that would erase another caller's line is refused with both lines kept (EXECUTED, the prototype, for each). Four appends in one open beside another caller's cost five writes (EXECUTED).
16. **A refused commit answers one errno, at the close or the `sync`.** After a refused `sync` the body and its guard stay, so the close is refused too. A body marked `failed` answers its errno instead (decision 8). After a refused close the body goes with its last writing handle. A program that ends with a file open is told nothing; `evidence` keeps the refusal (decision 23).

### The other changes

17. **`mkdir` is one `mkdir(path, parents=False, exist_ok=False)`.** An existing name is `EEXIST` and a missing parent `ENOENT`.
18. **`remove` and `rmdir` each make one `stat` with `{"kind", "version"}` and one `delete(path, cascade=False, if_vid=)`.** `remove` of a directory answers `EISDIR`, and `rmdir` of a file `ENOTDIR`. `remove` sends the record's vid, or the `stat`'s where there is none, and a record of `absent` that meets a file answers `ESTALE`. `rmdir` sends no vid. A pending body at a removed path is detached: its handles go on, and nothing more of it is written. Where that body was new and no commit of it was sent, or each was refused for certain, `remove` detaches it and calls no verb. Reason: `delete` takes a file and an empty directory alike, and programs count on the difference.
19. **`rename(old, new)` keeps the replaced file's entry when the run made the file it renames.** `made: set[str]` holds each file whose commit or `copy` answered `created`. A path leaves `made` when it is removed. After a `move` that lands, `new` is in `made` only if `old` was, and `old` leaves. After a `copy` that lands over a file, `new` stays as it was and `old` leaves. A pending body at `old` is committed first; if that is refused, its errno is the answer and nothing moves. Then:

    | `old` is in `made` | The record of `new` | Verb calls |
    |---|---|---|
    | no | a vid, or nothing | `move(replace=True)` |
    | no | `absent` | `move` without `replace`; `exists` answers `ESTALE` |
    | yes | a vid | `copy(replace=True)`, then `delete(old)` |
    | yes | `absent` | `move` without `replace`; `exists` answers `ESTALE` |
    | yes | nothing | `move` without `replace`; on `exists`, `copy(replace=True)`, then `delete(old)` |

    - Each `move` and `copy` carries `if_vid` from the record of `old`, and each that replaces carries `if_dest_vid` from the record of `new`, where the record holds one. The `delete` carries `if_vid`.
    - The first `move` never asks to replace. Reason: with `replace`, a caller who may write a file and not delete it is refused `vfs.permission_denied` before the `copy` is tried (EXECUTED, the prototype, at the rung `contribute`).
    - Where the `copy` lands and the `delete` is refused, the rename answers success, and `evidence` keeps the refusal. Reason: the file the program asked to change has changed. A stop between the two leaves the file changed and the renamed file still at `old`. A `delete` refused by `charge` is answered in the same way, and the run ends by its count.
    - A directory never replaces: `EEXIST`. Two mounts answer `EXDEV`. `old` and `new` of one key answer as `stat_path` does, and change nothing.
    - A pending body at `old`, or beneath a renamed directory, follows to its new path; at a renamed file it takes the new row's vid. A pending body at `new` is detached. Keys of `seen`, `made` and the pending bodies beneath a renamed directory follow it. Keys that stood at or beneath the new name are dropped first, and those of a renamed directory are dropped from the old name.
    - `sed -i.bak` and `perl -pi.bak` first rename the file itself away. So the entry, with its history and bit, goes to the backup, as an inode does on POSIX.

    Choice 5 gives the other side.
20. **`set_times(request)` succeeds and changes nothing.** With a handle it calls no verb. With a path it is one `stat`, whose refusal is the answer. `request["path"]` has no leading slash, so one is added. Reason: `shutil.copy2` and `cp -p` set times after a copy that has landed, and would otherwise fail. The shell's `touch` of an existing file does the same (`src/vfs/shell/host.py:1100`). Choice 4 gives the other side.
21. **There is no `symlink` or `link` method, no change carries a `request_key`, and `edit` is never called.** wasiverse answers the two links `ENOTSUP` itself (EXECUTED). Each verb call draws one `charge()` before it, as in part 3's decision 7; a write into memory draws none.

### The errno a program sees

22. **The six kinds of `WRITE_KINDS` join `ERRNO_OF`, and `WRITE_KINDS` is removed.** With part 3's 25 rows the table holds all 31 kinds.

    | vfs kind | errno | Python raises |
    |---|---|---|
    | `exists` | `EEXIST` | `FileExistsError` |
    | `not_empty` | `ENOTEMPTY` | `OSError` |
    | `read_only` | `EROFS` | `OSError` |
    | `busy` | `EBUSY` | `OSError` |
    | `cross_mount` | `EXDEV` | `OSError` |
    | `unavailable.in_doubt` | `EIO` | `OSError` |

    Three rules read the call that was refused, and come before the table:
    - `exists` answering a commit sent with `absent`, or answering a `move` onto a path recorded `absent`, is `ESTALE`. At the commit of an `exclusive` open it is `EEXIST`. Reason: a program that opened with plain `'w'` did not ask for a new file.
    - `not_found` is `ESTALE` where the fact's path is one the call sent a vid for, since the file the run saw is gone. At any other path, such as a missing folder a file is renamed into, it stays `ENOENT` (EXECUTED, the prototype).
    - After `in_doubt` the record and the guard stay as they were, and an append is not sent bare (decision 15). If the first commit did land, the next is refused, and nothing is erased or added twice.
23. **`evidence` keeps every refused change, and every body that was not saved because a write to it was refused** (decision 8): a refused commit, `mkdir`, `delete`, `move` or `copy`. It does not keep an append refused under its guard that is then sent bare. It does not keep the `move` refused `exists` that a `copy` then follows. A refusal made at the open keeps nothing unless the `stat` itself was refused and part 3's decision 21 keeps it, because the program is told. Refused changes and unsaved bodies are kept in a `RefusalLog` of their own, of `LINE_FACTS`, and `evidence` gives them before the refused reads. So a refused save is named however many reads were refused. Part 6 shows each fact as a warning of the `Run`. Reason: for `node`, `awk` and Perl that warning can be the only sign that a file was not saved. A file still open when a run is stopped adds nothing, since the run's own end says it was stopped.

### Text and bytes

24. **A commit sends `content` where the bytes are valid UTF-8 with no NUL, and `data` otherwise.** So a text file stays text, and the program reads back the bytes it wrote either way (EXECUTED, the prototype). No write names `executable`: a new file has no bit, and a file saved in place keeps its own.

### The router, and a session

25. **`CallerFiles` takes `router: ProgramRouter`, and a session's guard is handed to it as it is.** `ProgramRouter` is a protocol in `caller_files.py` naming `read`, `stat`, `ls`, `write`, `mkdir`, `delete`, `move` and `copy` with the keywords used above. `AsyncVirtualFileSystem` satisfies it, and so does `SessionGuard` with decision 26. The earlier text's `SessionRouter` is not made, since it would only forward. `windows` stays a `Router`, since only `read` is called on it (decision 8). Reason: `Router.write` names no `if_vid` (`src/vfs/shell/invocation.py:200`).
26. **`SessionGuard.write` and `delete` gain the keyword `if_vid`, and `move` and `copy` gain `if_vid` and `if_dest_vid`, each `None` by default** (`src/vfs/session_guard.py:311`, `:380`, `:406`, `:439`). A given vid belongs to the call's one path.
    - With `write_guard` on, a path whose stamp holds another vid is refused `vfs.conflict.changed`, and nothing is sent. A given `absent` that meets a stamp with a vid is refused the same way. A given vid is looked up for an append too, where an append with none is held to nothing, as today. Otherwise the given vid is sent in place of the stamp's.
    - With `write_guard` off, the given vid is sent.
    - With nothing given, the guard does what it does today. The stamps a change leaves are today's. A call given `if_absent` is held to no stamp, as today.
    - The stamp is met at the commit, not at the open, so for `node` and `awk` the warning is the only sign of this refusal.
    - A program that edits through `r+` and reads the file first is held to what it read, since that read is the guard's and moves the stamp (decision 7). One that writes in the middle and reads nothing is refused where the session was shown an older version, as a blind write is.

    So a program is held to both: what it read itself, and what its session was shown. A blind `open(p, 'w')` over a file that changed since the session read it is refused, and so is one over a file the session read and another caller deleted (EXECUTED, the prototype). `GuardedVerbs` gains the same keywords. `AsyncSession` and `Session` gain none.
27. **A program's changes are filed under the session and turn of its `exec`, with no code added.** A change verb files its change wherever the session's label is bound (`src/vfs/base.py:6718-6730`), and the handle binds it around `exec` (`src/vfs/session.py:55-66`). `rewind(before_turn=..., files=True)` then puts the changes back as it puts back a line's: all or none, and refused where another caller changed an entry since. EXECUTED with the sketched guard: a save by rename, a new folder and file, a removal and an append were each put back. A run is not a unit of its own in a rewind; its turn is.

## What this changes in part 3

Part 3 is built first and answers the write half `EROFS`. This part replaces those answers.

- **Decisions 2 and 3**: the router is `ProgramRouter`, `hold_bytes` joins the arguments beside `windows`, and `caller_mount` returns `wasiverse.Mount(files, "/", writable=True)`.
- **Decisions 8, 9, 11, 12, 15 and 16**: decision 6 says when an open, a `stat_path` or a read is answered from a pending body, and decision 7 when it is part 3's window. `OpenHandle` gains two fields.
- **Decisions 17, 19, 21 and 28**: `close` reads `commit`, `WRITE_KINDS` goes, `evidence` keeps changes, and the coroutines are those of decision 4.

## Cost

The multiplier is the file write, about 1,050,000 a day. The plan assumes 1,500 runs a day. This part adds the *assumption* that a run saves 10 files.

| What | Multiplier | Bound |
|---|---|---|
| A saved file | per file write | 2 verb calls, one `stat` and one `write`: 15,000 files and 30,000 calls a day, 1.4% of the day's writes |
| A file created | per folder a run creates in | one more `stat`, once |
| A read through a handle opened `rw` | per window | as part 3's: one `read` a MiB asked for, and nothing held whole |
| An append | per commit | one `write`; one more, once a body, beside another caller's change |
| A write in the middle of an old file | per file opened so | `ceil(size / 1 MiB)` reads and the whole body written again |
| A save by a temporary file | per edit | 4 verb calls when the run read the file, 5 when it did not, and one deleted row in the trash |
| 10,000 new small files | per run | about 20,000 verb calls; at part 5's default of 10,000 a run ends near 5,000 files |
| Pending bodies | per run | `hold_bytes`; up to four times that at the commit of a text body |
| The record | per path a run opens | one path and one vid |

- **`sqlite3` commits its whole database file at each `sync`.** One table and one row cost 26 verb calls and left two versions of the database (EXECUTED, the prototype). A large database edited this way is slow and fills its history. A write of a range would answer it, and is a storage spec of its own.
- **No lock or transaction is held across a run.** A pending body is memory, and each commit is one bounded call. No read waits on a program.
- **A program that writes 10,000 files makes 10,000 single writes.** A pipeline calls `write(entries)` itself.

## Security

- **What it reaches, as whom**: `write`, `mkdir`, `delete`, `move` and `copy`, as the authority fixed when the provider was made. Each is judged by the caller's rights, every policy and the session's guard. A program cannot set the executable bit, grant a right or name an authority.
- **What it learns**: an errno, never the text of a refusal. A path under a folder its caller holds nothing at is `ENOENT` when it opens it to write, as an absent one is (EXECUTED). In a folder the caller may write, a name that a hidden file holds is refused `EACCES`, where a free name would land. That is the verb's own answer to every caller (EXECUTED, [the hidden-file probe](probes/part-8/review_what_a_rename_onto_a_hidden_file_in_a_visible_directory_tells.py)).
- **A program that saves by a rename can show a file's text to the readers of its folder.** `sed -i` and `perl -pi` write the new text to a temporary file beside the file and rename it over. The temporary takes the folder's rights, not those of the file it replaces. Where a folder is open to a reader and one file in it is closed to that reader, the reader can read the temporary for the two or three verbs it stands, and then in the trash for as long as the trash keeps rows, since decision 19 ends it with a `delete` (EXECUTED with `sed`, `probes/release-0.1.0/who_can_read_what_an_edit_in_place_leaves`). A file written by hand beside a closed one is as open; what is new is that the program writes it unasked and the trash keeps it. Choice 6 holds the other side. Part 6's page says that a file closed to its folder's readers is changed with `edit`, `write` or `>`, or kept in a folder closed as it is.
- **A pending body outlives a revoke.** Up to `hold_bytes` of what the program wrote or fetched stays readable to that run until its handles close. Its commit is judged afresh.

## Left as it is

The kernel's verbs, `AsyncSession`, the shell's own writes, and reads of a path the run has not changed. A listing shows the store, so a new file is not listed until its first commit, though `stat_path` finds it.

## Tests

Each is written and seen failing before its code, counts calls and never reads a clock. The module's lines are covered by direct calls with no program's files, by part 2's decision 20. A test that reads a session's stamps drains the kernel's store first, since the guard puts them behind. In `tests/programs/test_caller_files_writes.py`, on a file system in memory, calling the methods directly with a counting `charge` and a recording router:

- `test_an_open_to_write_is_one_stat_and_writes_nothing`: `WRITE_STAT_COLUMNS`, one charge, `seen` unchanged.
- `test_an_open_to_write_refuses_what_the_stat_can_tell`: each row of decision 9's table, in its order; an append where `can_write` is false opens, and one that also truncates is `EACCES`; a row with no vid is `ENOTSUP`, and its append carries no vid.
- `test_dev_null_takes_any_write`: no verb call; every count full, size 0, `EEXIST` with `exclusive`; `/dev/zero` and `/bin/ls` are `EACCES`.
- `test_a_create_asks_for_its_folder_once`: 100 new files in one folder are 101 `stat`; a missing folder `ENOENT`, a file as the folder `ENOTDIR`, one the caller cannot create in `EACCES`; after `rmdir` of the folder it is asked again.
- `test_writes_reach_the_store_once_at_the_close`: 1,000 writes of 10 bytes are one `write` of 10,000 bytes and one charge.
- `test_a_close_without_commit_writes_nothing_and_is_plain`: it returns `None`, not an awaitable; the store is unchanged and no handle is left.
- `test_a_close_that_commits_lets_go_when_the_commit_raises`: a router that raises; no handle and no pending body are left.
- `test_an_empty_close_makes_an_empty_file`, and a truncating open with no write leaves an empty body.
- `test_a_sync_commits_and_the_close_commits_again`: the second carries the first's vid; with nothing changed between, the close writes nothing; a refused `sync` refuses the close.
- `test_a_partial_write_fetches_the_body_and_writes_it_whole`: 3 MiB, 2 bytes at 2,000,000; 3 reads, 1 write; `set_size` shorter and longer; a change between two windows is `ESTALE`.
- `test_a_writing_handle_that_only_reads_fetches_windows`: 3 MiB and `hold_bytes` of 1 MiB, opened `rw`, 100 bytes read at 0 and at 2 MiB; one `read` on `router` and one on `windows`, no body held, no `write` at the close; the record holds the vid; a rewrite before the first read is read as it now is, with its size; a rewrite between the two is `ESTALE`. A write after the first read fetches the held window no second time.
- `test_a_change_by_another_caller_is_estale`: before the open, before the close, and after a read of part of the file; the other's body stays; `evidence` holds the refused commit.
- `test_a_file_never_read_is_held_to_the_open`: a change after the open is `ESTALE`; a second open then succeeds.
- `test_a_file_read_again_may_be_written`.
- `test_a_created_file_is_guarded_by_absence`: another caller makes it first; `ESTALE`, and `EEXIST` with `exclusive`; a file found absent by a read and made since is `ESTALE` at the open.
- `test_a_file_removed_under_the_run_is_estale`.
- `test_an_append_moves_the_record_only_when_nothing_came_between`: a lone read and append, and then each of a truncating open, a `remove` and a `rename` succeeds; with another's append in between, each is `ESTALE` and both lines stay; two appends after a refused one are one `write` each; a first read after a refused one shows both lines, and a cut then lands; a file read as absent and made by an append may be rewritten; `evidence` is empty. With a router that lands the write and answers `in_doubt` to a `sync`, the close is `ESTALE`, kept in `evidence`, and the line stands once; the same for a `mixed` body, `EIO`.
- `test_an_append_only_body_is_held_to_the_record_before_it_is_made_whole`: a truncating open, `set_size` to 0 and to 3, and a write in the middle, with another caller's change between the read and the append open; `ESTALE` each time and the other's body stays; a body with no vid answers `ENOTSUP` to each way and to a read; a truncating open beside an append at the rung `add` is `EACCES`.
- `test_two_spellings_of_one_path_share_one_record`: read in NFD, written in NFC.
- `test_two_handles_share_one_pending_body`, and a second exclusive open is `EEXIST`.
- `test_a_pending_path_is_read_and_stated_from_memory`: no verb call.
- `test_a_reader_joins_the_body_at_the_first_change`: a handle opened before, one opened after, one before a truncation, one still open after a refused commit, and one whose open saw another version than the body's guard, which keeps its window and answers `ESTALE` past it.
- `test_hold_bytes_answers_efbig`: a write, a `set_size` and a fetch past it; the body unchanged; a detached body and a joined reader's body still count.
- `test_a_body_with_a_refused_write_is_never_saved`: a file of 10 bytes opened with `'w'`, one write that fits, one past `hold_bytes`, a small one, a `sync`, a close; `EFBIG` from the second on, no `write` verb, the 10 bytes stand, and one fact in `evidence`; the same where the refusal is an `ESTALE`; cut to 0 and written again it is saved, with nothing in `evidence`.
- `test_a_refused_save_is_named_after_a_hundred_refused_reads`: the refused save is the first fact of `evidence`.
- `test_mkdir_is_one_mkdir`: `EEXIST`, `ENOENT`, one verb each, `seen` unchanged.
- `test_remove_and_rmdir_read_the_kind`: `EISDIR`, `ENOTDIR`, `ENOTEMPTY`; a changed file `ESTALE`; `rmdir` of a folder the run filled and emptied succeeds.
- `test_remove_of_an_open_file_detaches_its_body`: a stored file is one `delete`; a new one never committed is no verb; the close writes nothing.
- `test_rename_makes_the_calls_of_its_table`: the five rows, by recorded verbs and guards; no first `move` carries `replace`; `evidence` holds no fact of the `move` a `copy` followed; a caller's file moved over one the run made is not in `made`, so its next rename is a `move`.
- `test_a_save_by_rename_keeps_the_files_entry`: versions grow by one, the owner and bit stand, only the temporary is in the trash; the same at the rung `contribute`; a destination changed since it was read is `ESTALE` and both files stand.
- `test_a_rename_commits_a_pending_source_first`: a refused commit moves nothing; a write after the rename lands at the new path.
- `test_a_rename_of_a_directory_carries_its_pending_bodies`: a body, a `made` path and a record beneath it follow it; a path recorded `absent` beneath the new name is forgotten.
- `test_other_answers_of_a_rename`: a refused `delete` after a landed `copy` succeeds and is kept in `evidence`; onto a directory `EEXIST`; across mounts `EXDEV`; into a missing folder `ENOENT`; a source or a destination that has gone `ESTALE`; onto a hidden file `EACCES`; onto itself no change.
- `test_set_times_succeeds_and_changes_nothing`: a relative path, a handle and a hidden path.
- `test_text_and_bytes`: UTF-8, UTF-8 with a NUL, and other bytes; no write names `executable`.
- `test_no_change_carries_a_request_key_and_edit_is_never_called`.
- `test_every_error_kind_is_in_the_errno_table`: 31 rows and the three rules; it replaces part 3's test of two sets.
- `test_each_change_is_a_step_and_a_row_beneath_the_exec`: for the five change verbs.
- `test_through_a_session_the_record_and_the_stamp_both_hold`: a blind overwrite of a file changed since the session read it; a file another call of the session read after the program did; a file the session read and another caller deleted, opened with `'w'`; and `write_guard=False` with a change between open and close; `ESTALE` each time.
- `test_an_edit_in_place_through_a_session_of_a_file_changed_since_it_was_read`: opened `r+`, read, written and closed; it lands, and one guard's `read` is counted; with nothing read, `ESTALE`.
- `test_a_later_window_of_a_writing_handle_leaves_no_stamp`: a rewrite between the first window and the second is `ESTALE`, the stamp names the version of the first, and the session's own write is refused `vfs.conflict.changed`.
- `test_a_rewind_puts_back_what_a_program_changed`: a truncating save, a new file, a `mkdir`, a save by rename, a removal and an append in turn 2; every path is as it was; another caller's later write refuses the whole rewind.

In `tests/programs/test_caller_files_write_runs.py`, through `shared_wasiverse().run_async` with `caller_mount`:

- `test_awk_writes_a_file_as_its_caller`, marked `programs("awk")`: one `write`; a caller who may only read is refused at the open, exit 2.
- `test_sed_and_perl_edit_in_place`, marked `programs("sed", "perl")`: one `write`, one `copy` and one `delete` each; the bit and the earlier version stand.
- `test_a_save_cut_short_keeps_the_old_file`, marked `programs("perl")`: `print` past `hold_bytes` with nothing checked; exit 0, the old bytes stand, one fact in `evidence`.
- `test_sqlite3_reads_a_database_larger_than_it_may_hold`, marked `programs("sqlite3")` and `slow`: a `select` with `hold_bytes` below the file's size prints its row, with no `write`.
- `test_python_saves_and_is_refused`, marked `programs("python")` and `slow`: read and rewrite, the same with another caller's write between, and `os.replace`.
- `test_a_stopped_run_keeps_what_it_closed`, marked `programs("python")` and `slow`: out of fuel and cancelled; no handle is left.
- `test_node_is_refused_at_the_open`, marked `programs("js")` and `slow`: a missing folder exits 1; a file changed before the close exits 0 with the refusal in `evidence`.

In `tests/base/test_session_guard.py`: `test_a_given_vid_is_sent_and_a_differing_stamp_refuses`, for the four verbs: no stamp, an equal one, another one, `absent` against a vid, an append with a vid, `if_absent` against a vid, which is sent as today, and `write_guard=False`. In `tests/test_params.py`, `test_a_guarded_verb_takes_the_kernels_arguments_but_the_preconditions_it_fills` holds that these four verbs lack only `if_vids` and `if_dest_vids`, and the others all four preconditions as today; one more assertion holds that `AsyncSession` names none.

## Scope

In: `src/vfs/programs/caller_files.py` (the write half of `CallerFiles`, `hold_bytes`, `PendingBody`, `FailedWrite`, `ProgramRouter`, `WRITE_STAT_COLUMNS`, the six rows of `ERRNO_OF`); `src/vfs/session_guard.py` (decision 26); the test files above; `tests/lint/test_code_shape.py`, where part 3's entry for `vfs.programs.caller_files` in `LAYERS`, on the rung of `vfs.caller_rights`, stands, since `ProgramRouter` is a protocol and nothing here imports the guard or the file system; and `tests/programs/test_caller_files.py`, whose tests of `EROFS`, of the read-only mount, of the two sets of kinds and of which calls are coroutines are replaced.

Out:

- The figure of `hold_bytes`, the counts, the deadline and the cancel: part 5.
- The call of `run_async`, which `router` and `windows` are handed, and showing `evidence`: part 6.
- A write of a range, and a `move` that keeps the entry it replaces: storage specs of their own.

## What the docs must say

The docstrings of `caller_files.py` say when a body is written, what is dropped at a stop, and what `ESTALE` means. Those of the four guard verbs say what a given vid does. Part 6's page tells a caller four things: the errno table; that a program told `ESTALE` should read the file again; that `awk`, `node` and Perl can exit 0 when a save was refused, so the warnings must be read; and that a rewind of the turn puts a program's changes back.

## Not checked

- Postgres. Every probe ran on SQLite in memory.
- The amended guard exists only as a sketch in the prototype. A mount that issues no vid, and a `delete` refused after a landed `copy`, were reasoned, not run.
- A cancel while a commit's own statement is in flight over vfs. A cancel with no verb in flight was run, and so was a cancel of a committing `close` over a provider with no store.
- The factor of four for a text commit: three copies were measured in Python on 2026-12-16 (EXECUTED, [the memory probe](probes/part-4/review_what_one_commit_of_a_large_body_holds_in_memory.py)), and one is allowed for the engine's.
- The kind that vfs answers for a body past an engine's largest value, about 1 GB on both.

## Choices to confirm

1. **How a write through a session is guarded.** The side taken: by the run's own record and the session's stamp together (decision 26). The other side uses the stamp alone and changes no guard, but another call of the session can move the stamp past what the program read.
2. **When a body is written.** The side taken: at the close or a `sync`. The other side writes each piece as it comes: a version for each 64 KiB, and half a file after a stop.
3. **Asking for the parent folder at a create.** The side taken: yes, once a folder a run. The other side saves that one `stat`, and `node` writing into a missing folder exits 0 with nothing saved.
4. **`set_times`.** The side taken: success with no change. The other side answers `ENOTSUP`, and `shutil.copy2` fails after its copy.
5. **What a rename over a file keeps.** The side taken: the file's entry, by a `copy` and a `delete`. The other side is one `move`, a call fewer, which puts the file's history, owner and bit in the trash at every edit in place.
6. **What becomes of the temporary file of a save by rename.** The side taken: a `delete`, so it goes to the trash as any deleted file does, and its text is readable there by the readers of its folder. The other side destroys a file that the run itself made once a `copy` has put its text in place: it closes the lasting half of the exposure and saves a deleted row for each such save. It needs vfs to destroy a row on a caller's behalf, which only the system actor may do today, so it is a ruling on rights and is not taken unasked.

## One line

A program's writes are held in memory and sent as one `write` as the caller when the file is closed or synced, carrying the version the program last saw, so a change it did not see is refused with `ESTALE` and never erased; a body with a refused write is never saved, and a stop drops only what was still open.

## Built

Built on 2026-12-22. Departures: an append opens a file that has gone since the run read it, where decision 9's table answered `ESTALE`, since decision 15 lets no append be refused for a change by others. The table says so now.

A body in doubt keeps its guard at a first read, and an append in doubt under the guard `absent` marks the body `failed` with `EIO` (decision 15). Either would otherwise send again bytes that may have landed. A whole body sent and answered `in_doubt` is doubted too, so `remove` asks the store before it says a new file is gone (decision 18). Only a save that lands ends the doubt: a later refusal ended it until [the code review](code-reviews/part-4-code-review.md), and `remove` then answered success over a file that stood. `test_a_new_file_in_doubt_and_then_refused_is_still_removed_from_the_store` holds it.

`PendingBody` has no `told`: the log of refused changes keeps one fact once, and a body begun again and refused again is named again (decisions 6 and 8, closed after the same review). `PendingBody` gained `users` and `counted`, its `writers` is a set of handles, and the `fact` of a `FailedWrite` is `None` for a refusal by `charge` (decisions 6 and 8).

A write of 0 bytes changes nothing and is not refused by `hold_bytes` or by a version. An open with `folder_only` of a file the run has changed is `ENOTDIR`.

Where a `delete` is refused after its `copy` landed, the record of the old name stays as it was, since the file is still there (decision 19). A handle open to read a renamed file keeps the window it holds, and one that never changed a removed file can read no more than its own; the docstrings of `rename` and `remove` say so.

`GuardedVerbs` named every keyword of the kernel's verbs already, so it gained none (decision 26). A given vid that the storage refuses is reworded `vfs.conflict.changed`, as a stamp's is, and with `write_guard=False` too.

`node` as built into wasiverse 0.1.0 has no `openSync`, so its test of a file changed before the close uses `writeFileSync`, with the other caller's write between the open's `stat` and the close.
