# What the review of the tool branch ruled, and what it left

Written on 2026-12-22 against the work branch `a-tool-is-a-file-a-grant-names-and-exec-runs`. The review read every line of code the branch adds to `dev` at `6d7d7138`. What had one right answer was mended on the branch, each with a test that failed first. What had two or more was ruled, and the rulings are built. What is older than the branch, or would change what a caller is promised, is listed under "Choices to confirm", and none of it is built.

## The outcome wanted

Each ruling the review needed is on record with its reason. Each fault it saw and did not mend is stated with what it does today, so that none is found twice.

## Builds on

- [The tool design](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/spec.md) and [the rebuild that stores a tool's manual](../2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/spec.md), both built on this branch.
- [How many lines and tools run at once](../2026-12-22-how-many-lines-and-tools-run-at-once/spec.md), which holds the two rulings about places.

## Terms

- **Posture**: the level everyone holds at a path. **Grant**: a level one principal holds at a path. A grant only adds to a posture.
- **Tool head**: `/bin` or `/mcp` of a root storage that keeps tools. No caller but the system holds more than `read` beneath one.
- **Seal**: the posture of `none` that the storage writes at `/home` before the first home is made.

## Decisions

Each was decided and built on 2026-12-22.

1. **A grant at `/` looks past a posture of `read` in a tool head.** Before, a posture at `/bin`, which the guides tell a host to set, stopped every named admin from granting at `/`: a tool head is held at `read`, and any posture in it below `read_write` counted as a place the admin does not hold. A grant at `/` can add nothing where a posture already gives `read` in a tool head, so such a row is no hole. A row below `read` still refuses, because a grant at `/` would open a tool the host closed. A revoke only narrows, so for a revoke no row in a tool head is a hole. The posture at `/tmp` had the same effect and has the same answer (`b414c50a`).
2. **A grant made before the seal is the host's to mind, and the guide to homes says so.** On an open root a caller may grant itself `read_write` at `/`, and that grant still reads every home after the seal. The guide says to close the root, and to read its grants, before homes are used (`b414c50a`). A home held by its owner and the system alone was not taken: it would end a host's own way to share.
3. **A home is made in a transaction of its own, before the write that wants it.** Making a home raises the version of the `/home` row, and Postgres holds that row's lock to the end of the transaction. Made inside the write, it held every other caller's first write for the length of a batch: beside 4,000 files a one-file write took 3 s and ended after the batch. Now it ends first and no wait on a lock is seen. A write that is then refused leaves an empty home, as `mkdir` by its owner would (`80eeac49`).
4. **A tool with bytes in a model is refused by `add_tool`,** which names the field, unless the model sets `ser_json_bytes` and `val_json_bytes` to `base64`. Its schema promised base64 and its function was handed the text of the base64 (`bf07d3ba`).
5. **`Base64Bytes` is refused by `add_tool`,** in favour of `bytes`, which is base64 on the wire already. It was decoded twice (`02901120`).
6. **A call's arguments are weighed before they are checked,** and refused with status 137 where checking them could take more than `TOOL_CHECK_BYTES`, 256 MiB by estimate. Pydantic collects every error before it can be asked how many there are, so 7.2 MB of empty strings took 1.1 GB. A list of 200,000 values, 10,000 records of ten fields and one text of 60 MB all pass; the worst peak measured is 433 MB (`421c3e8a`).
7. **`close()` waits for a connection it had already dropped,** and raises `TimeoutError` where that connection outlives `close_timeout`, as it does for the others (`d3e20335`).
8. **A closed storage stays closed until its host starts it.** A read under way as `close()` ran opened the storage again and left its files behind (`c6dd0f10`).
9. **`ServerOwner.walk_now` stays,** though only tests call it.
10. **A failed `Run` whose status its tool did not set answers 1,** not 0 (`e136e86f`).
11. **A right is refused at `/dev` and `/proc`,** where none is asked and one stored would do nothing (`4f163e0a`).
12. **A path above a deleted row is a directory of the trash,** a bare name, to the system, a named caller and anonymous alike, and only where the caller may list a deleted row beneath it (`bccdef57`).

## What the code does today, of what is left

The first four and the twelfth were run by [a probe](probes/what_is_left_does_today.py), whose [output](probes/output.md) is beside it. The others were seen in the review.

1. **A program of the shell reads a file its own group is still writing, and misses what is held.** `{ echo alpha; grep -r alpha . >&2; } > out.txt` finds nothing, and bash finds the line. A stored script or a tool started the same way does see it, since `b07dcdb6`. It is on `dev`.
2. **`grants` tells a hidden file from an absent one** where the caller may see the directory: it answers `not_found` for the hidden one and succeeds for the absent one. `stat` answers both alike. It is on `dev`.
3. **`grep` over files named one by one costs about 1.5 ms a file,** and at 8,000 of them stops at its time budget with no row and a warning. It is older than the branch.
4. **One word of JSON is read whole before it is weighed.** A word of 57 MiB for a list parameter is refused with 137 and took 1.4 GB first. The arguments of a connected server's tool are not weighed at all, since vfs does not check them.
5. **A `PATH` of 100,000 short directories stalls the event loop for about 3 s,** inside the one `stat` that a lookup sends. A `PATH` of wide words no longer does (`c2b45799`).
6. **The lines of a pipe that are still alive hold what they have read.** Ten of them held 73 MiB. A program left early holds nothing (`dc39a318`).
7. **A loop that writes a file and starts a script each turn writes a version of the file each turn,** which is what lets the script read it. A loop of 100 turns wrote 101 versions, and 2 before `b07dcdb6`.
8. **A refused search at `/mcp` tells an anonymous caller less than one over stored files,** where a directory above the root is closed and the root is not.
9. **Anonymous `tree /` names a directory above a deep row that `ls`, `glob` and `stat` do not show it.**
10. **The blocking `VirtualFileSystem.close()` is final.** Where it raises `TimeoutError`, a second call returns at once and waits for nothing.
11. **CI does not run `cargo test -p vfs-core --features python --lib`,** the tests of the binding.
12. **A tool its host has just added is "Not found" while its entry is still being written.** A call waits one second on the start that writes the manuals of `/bin`, and is then answered from what is stored. On a new database, or for a tool new to this process's code, nothing is stored yet: `exec` answers 127, `vfs.not_found`, not retryable, and a line says `command not found`. The process holds the function all the while. The start is slow where another writer holds the one writer lock of a SQLite file, as a batch does for its length. The how-to guide states the one second and not this answer. A run of the suite on a loaded machine met it (`tests/conftest.py` now leaves that wait unbounded, as it does every other budget a test does not name).
13. **A `glob` in the trash may walk every deleted row on SQLite.** Statistics taken while nothing is deleted count no row in either index of the deleted rows, and a delete does not refresh them. The planner then breaks the tie by which index was made last, and `glob` of `/trash/d/**` read `ix_vfs_entries_deleted_at` whole in place of the range beneath `/d` in `ix_vfs_entries_trashed_path`. The statement and both indexes are as on `dev`. `ls`, `tree` and `stat` in the trash had the same fault on this branch for a named caller, and are now held to the path index by a hint.

## Scope

In: the record of the rulings. Out: every item of the section above, until it is ruled, and what the review mended, which is in the branch's own commits.

## Not checked

- Decision 3 on any Postgres but 16, and with a batch of 10,000 files.
- Decision 6 against a deployment's own tools: 256 MiB was chosen from the sizes above.
- Whether any host relied on a model's `bytes` arriving as text.

## Choices to confirm

1. **Whether a program of the shell reads what its group holds.** Recommended: write out what is held before each such program starts, as before a script. It is one call in `resolve_and_execute`. Its price is a version of the file for each turn of a loop that both writes and runs one.
2. **What `grants` answers at an absent path.** Recommended: `not_found`, as `stat` does, so that both answer alike. The other side, a success at both, would hide a mistyped path from an admin.
3. **Whether a word of JSON has a bound before it is read.** Recommended: a bound on a word's bytes for a list or an object, well under the 57 MiB above.
4. **Whether a connected server's arguments are weighed.** Recommended: no, while vfs only passes them on.
5. **What `exec` answers for a tool this process holds and has not stored yet.** Recommended: `vfs.unavailable`, retryable, with words that say the tool is still being stored. Rights are judged at the stored entry, so the call cannot run before it stands. The other side, a longer wait, holds every first call that can see `/bin` behind a batch.
6. **How a `glob` in the trash is held to the path index.** Recommended: the hint, where every arm of the statement names a range. SQLite refuses a statement whose hinted index it cannot use, and an `OR` of patterns with no range may be one. The other side is an order for the two indexes when the tables are made, which mends every statement at once and rests on how the planner breaks a tie.
7. **Items 3 and 5 to 11.** Recommended: left until one is met in use, but for item 11, which is one line in the workflow.

## One line

Twelve rulings with their reasons, all built, and thirteen things left as they are, each with what it does today.
