# The trash is one view at `/trash`, and a deleted file is named there by its whole path

A draft, written on 2026-12-15. It was not reviewed as a spec; built on 2026-12-16 in `0bcab1c4` and review-fix commit `e1fef4aa` (unified `/trash` view addressed by whole path across `src/vfs/base.py`, `src/vfs/listing.py`, `src/vfs/paths.py`, `src/vfs/fanout.py` and `src/vfs/results/`, pinned by `tests/base/test_trash_view.py` and `tests/storage/database/test_trash.py`). It is part 17 of [the plan](plan.md) for spec 5 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), and it has no source among the earlier directories: the ruling of 2026-12-15 on the root's layout made it, and [part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md) records that ruling. Unlike the parts before it, this one changes code that is built: the trash is on `dev`. Every claim about the tree below is read on the work branch, whose `src/` is that of `dev` at `c279eb26`. `dev` at `29591618`, which builds the session spec, was merged into the work branch as `e33b6af1`; this text was read again against the merged tree, a line cited with no commit named is of `c279eb26`, and what the merge changed is stated as of `29591618`: the counts of where the address is written, decisions 1 and 2 on the trash beneath `/tmp`, which add that every router-side reader of `beneath_tmp` is handed a seam address and that the mapping out runs after `with_folder_hint`, choice 1 on what the root's `destroy` already does on every mount, and "Left as it is" on retention. The restated decisions have not been reviewed. Part 2's layout probe was run again on the merged tree with the default in-memory storage, and its trash lines printed what they printed before. Every answer quoted from a run is from [part 2's layout probe](probes/part_2_what_the_root_answers_today_at_the_names_the_layout_reserves.py), whose [output](probes/part_2_layout_output.md) is beside it.

## The outcome wanted

An agent that deleted a file, in any mount, finds it again in one place, at the path it had with `/trash` in front:

```
$ rm /data/reports/q3.md
$ ls /trash/data/reports
q3.md
$ restore /trash/data/reports/q3.md
```

`ls /trash` shows what was deleted from the whole file system, laid out as the file system is. An agent does not need to know which mount a file was in, and a file system with five mounts has one trash. Nothing about where a deleted row is kept changes: it stays in the storage that held it, and a restore never moves a row between storages.

## Builds on

- **The trash view of a storage**, on `dev`: a deleted row stays at its own path with a tombstone, and `/.vfs/trash/<stored path>` in the storage's own coordinates addresses it (`src/vfs/paths.py:46-48`, `:842-881`). Nothing is stored at a trash path.
- **The router's handling of a trash path**, on `dev`: a path is routed to the mount that holds it, and the gate judges a trash path at the stored path it names (`gated_rel`, `src/vfs/mounts.py:773-776`).
- **`restore` and `destroy`**, on `dev` (`src/vfs/base.py:1525`, `:1675`): each takes a trash path, each refuses a path that is a mount point or holds one with `vfs.busy`, and `destroy` at a trash view's head runs the mount's retention pass.
- **The session work's readers of a trash path**, at `29591618`: `beneath_tmp` judges a trash path at the path it addresses, by `address_of(path).stored`, which strips the seam head `/.vfs/trash` alone (`src/vfs/paths.py:833-839` there). The router reads it on kernel paths in two places: `_route_grant` refuses a grant verb at or beneath `/tmp` on the caller's path before it routes (`src/vfs/base.py:3703-3704` there), and `with_folder_hint` adds the caller's folder to a refusal beneath `/tmp` in `_dispatch_entry`, on the root mount's answer before any path is rebased (`base.py:4710-4711`; `src/vfs/session_folders.py:132-152`, `:182-189` there).
- **What the root's `destroy` does beside its trash**, at `29591618`: after the retention pass it runs `_end_sessions`, which ends every session past `session_lifetime` (a year by default, `SESSION_LIFETIME`, `src/vfs/session_records.py:62` there), ends its folder beneath `/tmp`, removes its change records on every mount that keeps them, and ends each audience left with no session (`src/vfs/base.py:1283-1310`, `:1394-1420` there).
- **Retention beside the session folders**, at `29591618`, on a root storage that keeps them: a named caller's retention pass destroys no root beneath `/tmp` (`src/vfs/storage/backends/database/trash.py:709` there); the posture row at `/tmp` is left out of `posture_below_open`, so it does not refuse that pass (`trash.py:889-903` there); a session's deleted rows go only by the system's pass or by the purge of its ended folder, whatever `trash_days` says (`purge_slice`, `trash.py:811` there); and a delete, a restore and a destroy through a session write one change note for each entry they touch (`notes_of`, in `trash.py` there).
- **[Part 2](part-2-the-meta-root-is-a-directory-on-every-storage-and-agents-is-an-ordinary-name.md)**, drafted and not built: `/trash` is one of the root's views (decision 1), no face takes a path beneath a meta root (decision 4), a mutation beneath `/trash` is refused except `restore` and `destroy` (decision 8), `ls /` lists the view (decision 10), and a pattern verb that names no scope matches nothing inside it (decision 11).

## Terms

- **Trash path.** The face address of a deleted row: `/trash` and the row's whole path from the root of the file system. `/trash/data/c.md` names the deleted row `/c.md` of the storage mounted at `/data`.
- **Seam trash path.** The address a storage is handed for the same row: `/.vfs/trash/c.md`, in its own coordinates. It is what `dev` calls the trash path.
- **Head.** `/trash` itself. **A mount's head** is `/trash` and the mount's path: `/trash/data`.
- **Face, seam, view.** As part 2 defines them.

## What the code does today

Run on 2026-12-15 by part 2's layout probe, on the default file system with a second storage mounted at `/data`, after a delete in each.

- **Each mount has a trash of its own.** `ls /.vfs/trash` answered `/.vfs/trash/docs/a.md`. `ls /data/.vfs/trash` answered `/data/.vfs/trash/c.md` and `/data/.vfs/trash/deep/d.md`. `ls /.vfs/trash/data` and `stat /.vfs/trash/data/c.md` answered `vfs.not_found`: the root's trash knows nothing of a mount beneath it.
- **A pattern verb already merges the trash of two mounts when it is told both.** A `glob` of `**/*.md` scoped to `/.vfs/trash` and `/data/.vfs/trash` answered the three rows in one answer. With no scope it answered no deleted row.
- **`restore` takes the mount's own trash path.** `restore /data/.vfs/trash/c.md` answered `/data/c.md`.
- **`destroy` with no path is the root mount's retention pass.** It answered success and no row, and both listings stood, since nothing had aged. Its default is `/.vfs/trash` in `base.py:1677`, `sync.py:531`, `session.py:244`, `sync_session.py:214` and `steps.py:472`, and "the default path is the root mount's trash, and `/m/.vfs/trash` is the trash of the mount at `/m`" (`base.py:1675-1720`).
- **A mutation does not cross a mount.** `delete /top`, with a storage mounted at `/top/inner`, answered `vfs.busy`.
- **A path's length is counted from the root, and room for the head is kept.** A path of 1,013 bytes beneath `/data` was written, and one of 1,014 was refused "Path too long to store (max 1013 bytes, reserving '/.vfs/trash')" (`MAX_STORED_PATH_LENGTH`, `paths.py:50`).
- **Where the address is written down.** Twelve modules of `src/vfs/` outside `storage/` name the seam trash path or `TRASH_ROOT`: `paths.py`, `mounts.py`, `base.py`, `sync.py`, `session.py`, `sync_session.py`, `steps.py`, `cursor.py`, `result_errors.py`, `results/kinds.py`, `results/paging.py` and `shell/unavailable.py`. Under `tests/` the path is written 694 times in 72 files: 283 in `tests/storage/`, which calls a storage itself; 124 in `tests/support/`; and 287 in tests that go through a face or check a model. Seven documentation files and the README name it. At `29591618` there are thirteen modules: `src/vfs/session_folders.py` names it in its docstring's example, `beneath_tmp("/.vfs/trash/tmp/ann/s1/out.txt")` (`:11` there), and `paths.py` gains `beneath_tmp`, which reads a seam trash path (`:833-839` there). Under `tests/` the path is written 718 times in 81 files: 313 in `tests/storage/`, 132 in `tests/support/` and 273 elsewhere. The seven documentation files and the README are the same.

## The problem

A deleted file is found by knowing which mount it was in. That is a fact an agent is never otherwise asked for: every other path it names is routed for it. On a file system with a wiki, a tickets export and a drive each mounted, "where did the file go" has four answers, and `ls /.vfs/trash` shows one of them and gives no sign of the rest. The address also puts `.vfs` in a path an agent reads and types, which the ruling on the root's layout ended. The change must leave every row where it is and add no statement to a delete, a restore or a listing: at the reference deployment 5,000 files are deleted on a working day, about 450,000 deleted rows stand, and a read never waits on a writer.

## Decisions

1. **A deleted row's face address is `/trash` and its whole path.** Decided 2026-12-15. `trash_address` and `seam_trash_address` of `src/vfs/paths.py` are the pair that maps the two, given the mount table: `/trash/data/c.md` is the seam trash path `/.vfs/trash/c.md` of the mount at `/data`, and `/trash/docs/a.md` is `/.vfs/trash/docs/a.md` of the root mount. Every path a verb answers, every error's path, every key of a page and every path a policy or the call log is shown is the face address. The mapping out runs after `with_folder_hint` (`src/vfs/base.py:4710-4711` at `29591618`), which reads the seam addresses of the root mount's answer, so a refusal beneath `/trash/tmp/<owner's segment>/<id>` still names the caller's own folder. Reason: one rule an agent already knows, the path it deleted, and no mount to remember. Precedent: a desktop's trash keeps each volume's deleted files on that volume and shows one trash.
2. **A trash path is routed as the live path beneath it is.** The router strips the head, finds the mount of the rest as it finds the mount of any path, and hands that storage the seam trash path. So everything the router does for a live path it does for a trash path with the same code: the longest mount wins, a mask of the mount applies, and a policy is asked. Every router-side reader of `beneath_tmp` is handed a seam address, since `beneath_tmp` strips the seam head alone (`src/vfs/paths.py:833-839` at `29591618`). The grant route maps a face address beneath `/trash` to its seam address before its test (`src/vfs/base.py:3703` at `29591618`), so a grant verb at `/trash/tmp/...` is refused as one at `/.vfs/trash/tmp/...` is today. Reason: a second routing rule for the trash would be a second place for a mount change to be wrong, and a test of `/tmp` that read the face address would let a grant verb reach a session's folder.
3. **The storage and its seam are not changed.** A storage is handed `/.vfs/trash/<stored>` as today and answers as today, and `gated_rel` judges a trash path at its stored path as today. No table, no statement and no index changes, and a third party's storage needs nothing new. Reason: the row does not move, so nothing that reads rows has a reason to change. Built, and changed on 2026-12-21: no table and no index changed, but the reads of the trash side did. A path above a deleted row answered "Not found" unless a directory had been deleted there too, though `tree` and `glob` showed the row beneath it. Such a path is now a directory of the trash, shown as a bare name, to every caller who may list a deleted row beneath it and to no other. A miss in the trash asks one statement more, one a chunk where a call names many paths and one a part where a caller's rights are too many for one, and a listing of a trash directory reads its children by path from the deleted rows in its range. The statements of the live side are as they were.
4. **`ls /trash` lists what the root storage deleted and the mount points beneath `/`.** A mount's head is a directory of the view whether or not that mount holds a deleted row, shown to a caller as `ls /` shows the mount point. So a listing of `/trash` asks the root storage alone, and a listing of `/trash/data` asks the storage at `/data` alone. `tree /trash` walks each mount beneath it as `tree /` walks the live tree. Reason: a listing costs in proportion to what it returns; asking every mount whether it holds a deleted row, to decide whether to show its name, would be a statement to each on every `ls /trash`. Built, and changed on 2026-12-21: `ls /trash` still lists each deleted root at its own path and no directory above it, while `tree /trash` shows the directories above each row, as `tree /` does.
5. **A pattern verb scoped to the view fans out as the same scope on the live tree does.** `glob`, `grep` and `search` with a path at or beneath `/trash` are sent to each mount the live path beneath it would reach, each asked in its trash view, and merged as a fan-out is merged today. A verb that names no scope answers no deleted row, as today and by part 2's decision 11. Reason: run, a `glob` told both heads already merges two mounts; the head only saves the caller from naming each.
6. **`restore` and `destroy` take the face address, and neither crosses a mount.** `restore /trash/data/c.md` brings back `/data/c.md`. `to=` stays inside the row's mount, and `vfs.cross_mount` and `vfs.busy` are answered as today. `destroy /trash/data/c.md` destroys that row. `destroy` at a mount's head, `/trash/data`, runs that mount's retention pass. `destroy /trash`, which is the default, runs the root mount's pass and removes the kernel's own expired records, exactly as the default does today. A `destroy` of a path that is no trash address is `vfs.invalid`, with the trash address in the words, before `vfs.busy` is judged, even where a mount stands at that path: that the address is wrong holds whatever is mounted, so it is said first. Reason: every landed promise of the two verbs is kept by mapping the address and nothing else, and of two refusals the one that does not depend on the mount table is the more basic fact. It is choice 1.
7. **A deleted row of an outer storage beneath a mount point has no face address while the mount stands.** A row deleted from `/data/old.md` in the root storage before a storage was mounted at `/data` is named `/trash/data/old.md`, which decision 2 routes to the mount. It is reached again when the mount is removed, and the root's retention pass destroys it at its age whether or not it is reached. Reason: a live row beneath a mount point is hidden the same way, and `restore` of such a row is `vfs.busy` today. What is lost is `stat`, `ls` and `destroy` of it by name, which the old address allowed. It is choice 2.
8. **A face refuses the old address and says the new one.** By part 2's decision 4, every verb at `/.vfs/trash/<path>` or `/data/.vfs/trash/<path>` is `vfs.invalid`, with the face address in the words. No alias is kept. Reason: the design is unreleased, and two addresses for one row is the thing this part removes.
9. **The length a path may be stored at is unchanged.** `MAX_STORED_PATH_LENGTH` stays 1,013 bytes, counted from the root. A face address is 6 bytes longer than the path and a seam address at most 11, so both fit `MAX_PATH_LENGTH` for every path that is stored. The refusal's words change to "reserving room for its trash address". Reason: the seam still needs its 11 bytes, and loosening the bound by 5 would store paths whose seam address does not fit.
10. **A policy is shown a trash step at its face address, with the mount it reaches.** The reach of a step at a head is the root of the mount the head stands for: the root mount for `/trash`, the mount at `/data` for `/trash/data`. Reason: the rule on `dev` adds the mount's root to the reach of a listing of a trash head (`src/vfs/steps.py:910-923`); the mount is now read from the path. This is the question the review of part 2 raised as L5.
11. **The work lands as one pull request, after part 2's layout.** It carries `paths.py` (the two functions and the words of three refusals), the router's mapping in and out, the five defaults of `destroy`, the docstrings of `delete`, `restore` and `destroy`, part 2's decision 4, the face tests and the docs. `tests/storage/` and the storage conformance rows are not touched. It runs `scripts/ci.sh`, `scripts/docs.sh check` and the Postgres leg through the `db_test` skill. Reason: a commit in which a face refused the old address before the new one answered would lose the trash.

## Cost

| Addition | Multiplier | Arithmetic | Bound |
|---|---|---|---|
| The mapping of a trash path in | per verb call that names one, a part of about 150,000 a day | one prefix test and the mount lookup every path already has | constant |
| The mapping of a path out | per row, error, key and step that carries a trash path | string work on one path | constant |
| A mount's head in `ls /trash` | per listing of the head | the rows `ls /` already adds for mount points; no statement | the mount table |
| A fan-out scoped to the view | per such `glob`, `grep` or `search` | the statements the same scope costs on the live tree | one answer a mount, merged as today |

No statement is added to a delete, a restore, a destroy or a listing, and none grows with a batch: a `restore` of 10,000 trash paths maps 10,000 strings and is grouped by mount as today. No lock is taken. A read of the trash waits on no writer that it does not wait on today.

## Left as it is

- **Where a deleted row is kept**, its tombstone, its retention, `trash_days`, the retention pass and its slices, as `29591618` has them on a root that keeps session folders: a named caller's pass destroys no root beneath `/tmp`; the posture row at `/tmp` is left out of `posture_below_open`; a session's deleted rows go only by the system's pass or the purge of its ended folder; and a change through a session writes its change notes. Under this part those rows are shown at `/trash/tmp/<owner's segment>/<id>/...` to whoever may see them, and no rule about them changes.
- **The storage's own address**, `/.vfs/trash/<stored>`, and every test under `tests/storage/` and every storage conformance row that uses it.
- **Who may see, restore and destroy a deleted row**: the storage judges at the stored path, as today.
- **What `delete` reports**: the path that was deleted.
- **An unscoped read**, which answers no deleted row.

## Tests

Each is written first and seen failing, except those marked as a pin of behaviour that holds today. Counts and states, never clocks.

- `tests/test_paths.py`: `trash_address` and `seam_trash_address` are inverses over a table of mounts at `/`, `/data` and `/top/inner`; the head and each mount's head map to each storage's `/.vfs/trash`; a path of 1,013 bytes maps both ways inside `MAX_PATH_LENGTH`.
- `tests/base/test_trash_view.py`, new, on a root with storages at `/data` and `/top/inner` and a delete in each: `ls /trash` answers the root's deleted roots, `/trash/data` and `/trash/top`; `ls /trash/data` answers that mount's; `stat /trash/data/c.md` answers the deleted row at that path; `tree /trash` drained at limit 1 equals the whole listing; every path, key and error names `/trash`. Counted with the statement spy: `ls /trash` issues what `ls /.vfs/trash` issues today and nothing to another storage.
- The same file: `glob("**/*.md", paths=("/trash",))` answers the deleted rows of all three mounts, and of `/data` alone when scoped to `/trash/data`; an unscoped `glob`, `grep` and `search` answer none, a pin of behaviour that holds today.
- The same file: `restore /trash/data/c.md` answers `/data/c.md`; `restore` with `to=` in another mount is `vfs.cross_mount`; `destroy /trash/data/c.md` destroys that row; `destroy /trash/data` runs that mount's pass and `destroy()` the root's, with the kernel's records removed by the second alone.
- The same file, decision 7: a row deleted from `/data/old.md` in the root storage, then a storage mounted at `/data`: `ls /trash/data` answers the mount's rows alone, and after the mount is removed `stat /trash/data/old.md` answers the row.
- The same file, the old address: every verb at `/.vfs/trash/docs/a.md` and at `/data/.vfs/trash/c.md` is `vfs.invalid`, names the face address, and issues no statement.
- The same file, the grant route: on a root that keeps session folders, `grant`, `revoke`, `set_posture` and `grants` at `/trash/tmp/ann/c` and at `/trash/tmp` each answer `vfs.invalid` with the words "no right is stored at or beneath /tmp", for a session's handle and for the system, and issue no statement, as `tests/base/test_session_folder.py:207-231` at `29591618` pins for the live paths.
- The same file, the hint: a session of ann reads `/trash/tmp/ann/other/a.txt`, the deleted file of another session of ann; the refusal is `vfs.not_found` at that face address, its message ends "the temporary directory of this session is /tmp/ann/c", and its `data` holds `temp_path`.
- `tests/test_steps.py`: the reach of `ls /trash` is the root mount's root and of `ls /trash/data` the mount's, in place of the pin at `:509-513`.
- The face tests that name the old address, 273 mentions outside `tests/storage/` and `tests/support/` at `29591618`, are changed to the face address; a test that calls a storage itself keeps the seam address. The split is by what the test calls and is checked by running each file.

The gates: `scripts/ci.sh`; `scripts/docs.sh check`; the Postgres leg through the `db_test` skill.

## Scope

In: `src/vfs/paths.py`; `src/vfs/mounts.py` and `src/vfs/base.py` (the mapping in and out, the listing of the head, the defaults); `src/vfs/sync.py`, `src/vfs/session.py`, `src/vfs/sync_session.py` and `src/vfs/steps.py` (the default path and the reach); `src/vfs/cursor.py` and `src/vfs/results/paging.py` (a key that is a trash path); `src/vfs/result_errors.py`, `src/vfs/results/kinds.py` and `src/vfs/shell/unavailable.py` (words that name the address); `src/vfs/session_folders.py` (the example in its docstring); the tests named; and the documentation named below. No file under `src/vfs/storage/` is changed.

Out, and where each goes:

- `/trash` as a name of the root, its row in `ls /`, and the refusal of a write beneath it: part 2.
- A deleted script run from its trash path: part 8, which names the address this part gives.
- A session's deleted files beneath `/tmp`: the session spec, built at `29591618`, where `beneath_tmp` reads a seam trash path. Their face address is `/trash/tmp/<owner's segment>/<id>/...` by decision 1. The rule is not changed, because decision 2 hands every router-side reader of `beneath_tmp` a seam address and decision 1 maps out after `with_folder_hint`.
- A `destroy` that empties the trash of every mount in one call: not built. It is choice 1.

## What the docs must say

- The docstrings of `delete`, `restore` and `destroy` (`base.py:1456`, `:1525`, `:1675`) and their twins in `sync.py`, `session.py` and `sync_session.py`: the address, the head, a mount's head, and that the old address is refused.
- `documentation/reference/glossary.md` and `glossary.json`, the entry for the trash: one view at `/trash`, a row named by its whole path, kept in the storage that held it.
- `documentation/reference/access-levels.md`, `documentation/reference/call-log.md`, `documentation/reference/python-api/policies.md` and `documentation/reference/python-api/steps.md`: each path that names the trash.
- `README.md`: the trash line of the root's layout, with part 2's block.
- `documentation/reference/shell.md`: `ls /trash`, and that `rm` is undone from there.

## Earlier decisions this reverses

- **The landed address of the trash at a face**, `/.vfs/trash/<path>` in each mount, with the default of `destroy` and the words of three refusals (decisions 1, 6 and 8).
- **The landed reach of a step at a meta root** (`src/vfs/steps.py:910-923`, pinned at `tests/test_steps.py:509-513`), which is read from the head and no longer from a meta root (decision 10).
- **The landed reads of a deleted row of an outer storage beneath a mount point**, by name (decision 7).

## Not checked

- No test was run and nothing was built. The text has not been reviewed.
- Where the router turns a storage's own path into a path from the root, and in how many places, was not read; decision 1 needs the mapping out to be applied wherever that is done, and "string work on one path" assumes it is done once for each row.
- How `ls /` lists a mount point beside a storage's rows was not read to the line, so decision 4's "as `ls /` shows the mount point" names a behaviour the probe showed and not a function that was found.
- Whether a fan-out can be handed a trash scope for each mount without a change beneath the router was not read. The probe shows the merged answer when a caller names each head itself.
- What `stat` and `destroy` answer today at a deleted row of the root storage beneath a mount point was not run; decision 7's "which the old address allowed" is read from the docstrings, which refuse `restore` there and do not refuse the other two.
- The session work at `29591618` was read for its readers of a trash path, its retention and its `destroy`; the two new face tests of the grant route and the hint were not run.
- The counts of 694 at `c279eb26` and 718 at `29591618` are of the string `.vfs/trash` under `tests/`; how many of the 273 outside `tests/storage/` and `tests/support/` go through a face was not sorted file by file.

## Choices to confirm

1. **What `destroy /trash` empties.** The side taken: the root mount's trash and the kernel's own records, as the default does today, with each other mount emptied at its own head (decision 6). The other side runs the retention pass of every mount in turn, which is what "empty the trash" means on a desktop. It would not be the first destroy that reaches every mount: at `29591618` the root's `destroy` already removes the change records of each session it ends on every mount that keeps them (`src/vfs/base.py:1283-1310` there). It would be the first that destroys deleted rows in more than one mount.
2. **A deleted row of an outer storage beneath a mount point.** The side taken: it has no face address while the mount stands (decision 7). The other sides: refuse to mount over a path that holds deleted rows until they are restored or destroyed; or keep a second address for such rows.
3. **Whether a mount's head is listed when the mount holds no deleted row.** The side taken: it is, at no statement's cost (decision 4). The other side lists only a mount that holds one, which asks every mount on each `ls /trash`.

## One line

A deleted file is found at `/trash` and the path it had, whatever mount it was in; the row stays in the storage that held it under the address that storage has always used, and the router maps one to the other.
