# A listing at a mount point answers as ls does and asks each mounted root once

A draft, written on 2026-12-25 against `dev` at `0b0dbfda`. It was reviewed twice on 2026-12-25; every finding of [the review](reviews/part-6-spec-review.md) is answered in the text. Nothing is built. It is part 6 of [the plan](plan.md), which cuts the second half of spec 9 of [the ten specs that stand before 0.1.0](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md). Its sources name no story of [the roadmap](../../context/standards/roadmap.md), and it closes no criterion alone. It serves story H6, a call whose time is bounded, by cutting and bounding the calls that part 7 then times. It is converted from [a listing at a mount point is read again](../2026-11-21-a-listing-at-a-mount-point-is-read-again/spec.md) (the defects source) and [a page asks no mounted root whose row it does not hold](../2026-12-04-a-page-asks-no-mounted-root-whose-row-it-does-not-hold/spec.md) (the page source). It rests on the listing rule and the listing cursor, both built on `dev`, and on no other part of the plan.

Claims carry a label. EXECUTED means a probe ran. READ means the code was read at `0b0dbfda`. INFERRED means neither. The probes are [what each verb answers at a mount point](probes/part-6/what_each_verb_answers_at_a_mount_point_output.md) (the answers probe), [what a page asks of the mounted roots](probes/part-6/what_a_page_asks_of_the_mounted_roots_output.md) (the pages probe) and [a trial of the decisions](probes/part-6/a_trial_of_the_decisions_output.md) (the trial), which put the decisions below into a scratch copy of the tree and ran both probes and chosen tests against it. A fourth probe, [what the first review found](probes/part-6/what_the_first_review_found_output.md) (the review probe), ran the cases of the review on an amended trial and on `dev`. The [patch of the amended trial](probes/part-6/the_amended_trial.patch) replaces [the first](probes/part-6/a_trial_of_the_decisions.patch). A fifth probe, [what a drain loses beneath a failed mount](probes/part-6/what_a_drain_loses_beneath_a_failed_mount_output.md) (the drain probe), ran the cases of the second review and 800 random mount tables on the amended trial with [a fix](probes/part-6/the_fix_after_the_second_review.patch) on top (the fixed trial), then without it and on `dev`. The amended trial and the fix together hold every decision as it stands below. They show that the decisions fit the code. They are evidence and not the code to land: they have few docstrings and no new tests.

## The outcome wanted

- **One path is one entry, whichever verb reads it.** `ls`, `tree`, `glob`, `stat`, `read` and `locate` agree that a mount point, and every directory above one, is a directory that is there.
- **A path a listing shows is never called missing.** A caller who sees `/a` in `ls("/")` and reads it is told that it is a directory. A caller who mistypes a name beneath it is told which name is missing.
- **A caller whose listing is refused learns no mount name**, from a row or from an error record.
- **Draining a listing asks each mounted root for its row once**, however many pages it takes.
- **A listing over 200 mounts opens at most 16 calls on mounted storages at one time**, for one path or for a batch.
- **A storage that wraps the file system it is mounted in ends in a refusal, for every verb.**

```text
                                    before                              after
ada: read("/a"), above a mount      not_found at /a                     wrong_kind: directory, at /a
ada: stat("/a/nope")                not_found at /a                     not_found at /a/nope
anonymous: glob("**"), closed root  refused, and names /closed          refused, and names /
tree("/", limit=4), 2 mounts        45 pages, 90 questions of roots     45 pages, 2 questions of roots
```

## Builds on

- **The listing rule, built on `dev`**: `MountListing` in `src/vfs/listing.py`, whose rules are in [the mounts page](../../documentation/maintainers/mounts.md), "What a listing shows at a mount point".
- **The listing cursor, built on `dev`**: `src/vfs/cursor.py`, and the frontier rule in `src/vfs/results/paging.py:49-80`.
- **The trash view, built on `dev`**: `trash_held`, `trash_inside` and `trash_points` of `MountListing`.
- **No sibling part.** Part 7 is built after this one and times the calls that decisions 13 and 14 leave. Decision 13 says where its timer stands, and decision 14 where its gate on `tree` does.

The plan gives this part `MOUNTED_ROOTS_AT_ONCE = 16`, `src/vfs/gathering.py`, and the choice of the roots a page asks, in `cursor.py`.

## Terms

The plan's terms hold. This part adds six.

- **Road**: a directory that lies strictly above a mount point (`MountListing.above`). `/home` and a caller's own home are roads for that caller too (`MountListing.home_roads`).
- **Point**: a mount point or a road. The mount table alone says that a point is there and is a directory.
- **Bare row**: a row with only `path` and `kind`, made by `bare_directory`.
- **Head**: the row a listing shows at a mount point, read by `stat` of the mounted root (`MountListing._heads`).
- **Holder**: the mount that stores the directory a path stands in. For a mount point it is the deepest mount strictly above it.
- **Region**: what a mount failed to list. It is the whole mount, or what lies beneath one path in it.

## What the code does today

### The listed defects, each run again

The defects source lists its defects against an older tree. Each was run on `0b0dbfda`. The sections named are those of the answers probe.

| Defect in the source | On `dev` now | Here |
|---|---|---|
| A `glob` record names a mount the caller may not list | Holds. EXECUTED, section 1. `grep` and `search` do the same. | 11 |
| A named root of `glob` that is a mount point shows a row of any kind, and one beside a failure | Holds. EXECUTED, section 2. | 6 |
| Such a root is asked twice when an ancestor is named, and two answers merge to a row with no version | Holds. EXECUTED: two questions, version `None`. | 6 |
| The limit does not count a row a probe supplied | Holds. READ: `listing.py:624` cuts the mount points alone. It costs questions and changes no row, since the verb cuts again (`base.py:3295`). | 7 |
| After a region fails, a stored row for a road in it comes back | Holds. EXECUTED, section 3. | 10 |
| After a region fails, a named root's probe puts its row back | Not a defect. The caller named that path, and its own `stat` answered. | 10 |
| A storage applies `max_count` before the hidden rows are dropped | Holds. EXECUTED, section 4: with two rows hidden and two visible, `max_count=2` gives none, and no record says so. | 8 |
| A storage builds every candidate before it applies the limit | Gone. READ: a `max_count` streams (`reads.py:520`, `:628-638`). | none |
| A call reaches a storage that `remove_mount` handed back and that was closed | Harmless. EXECUTED, section 9: a closed storage answers `vfs.unavailable.backend`, so its mount shows bare with a warning. | none |
| Over rows in hand, `glob` and `grep` read the mount table as it is when they ask | Gone. READ: neither verb takes rows in hand (`base.py:3190-3205`), and one copy of the table serves a call. | none |
| In `tree`, a mount whose holder failed loses its row, and the rows beneath it are listed | Holds. EXECUTED, section 5: `/box/road/m/f.md` is listed, and `/box/road/m` is not. | 9 |
| A storage whose `tree` returns its own root gives two rows at the mount point | Holds. EXECUTED, section 5. | 2 |
| `stat` of a missing path beneath a hidden road names the road as missing | Holds. EXECUTED, section 6. | 5 |
| `read` of a road says `not_found` | Holds. EXECUTED, sections 6 and 8, for `/home` and a caller's own home too. | 4 |
| `locate` and `stat` report a file where a road was replaced by one | Holds. EXECUTED, section 7. `ls`, `tree` and `read` do too. | 2, 3, 4 |
| `read`, the verbs that change something and `locate` take no hop | Holds. EXECUTED, section 10: 60 entries into the storage and no end. | 12 |
| The trash listing loses deleted rows beneath a mount path | Settled. READ: they are hidden until the mount is removed, by decision, and `tests/base/test_trash_view.py:220` pins it. | none |
| Every mounted root of a listing is asked at once | Holds. EXECUTED by the pages probe: 200 in flight for `ls` and `glob`, 400 for `tree`. | 13 |
| The cost over mounts is not measured on a server engine | Done. EXECUTED by the pages probe on Postgres 16: the questions are those of SQLite. | none |

### What a page asks

- EXECUTED by the pages probe, on SQLite and on Postgres alike, over two mounts of 20 files each beside 20 files in the root:

| Listing | Pages | Questions of each root |
|---|---|---|
| `tree("/")`, `limit=4` | 45 | 45 |
| `ls("/")`, `limit=2` | 4 | 4 |
| `ls("/")`, `limit=1` | 8 | 8 |
| `glob("**")`, `limit=4` | 45 | 45 |
| `glob("**/*.md")`, `limit=4` | 15 | 0 |

- READ: the cursor wraps the paged verb alone and passes every other call through (`cursor.py:130-138`). So the `stat` of a mounted root never meets the key, and the frontier rule drops its row afterwards.

## The problem

Three things are wrong, and they have one cause: the rule of what stands at a mount point is applied in some verbs and not in others.

- **An agent is told a thing that is not so.** `ls` shows `/a`, and `read("/a")` says that nothing is there. The agent then creates it, or gives up.
- **A refusal leaks a name.** The rule since the listing work is that a caller refused at `/` learns no mount. `glob`, `grep` and `search` name each mount in their records.
- **A page pays for what it does not return.** At the reference deployment a read must cost in proportion to its answer. Draining a listing of `p` pages over `m` mounts costs `p × m` questions, each a transaction on another storage, where `m` would do.

## Decisions

### 1. The full reading the defects source asks for is done here, and the build starts from its findings.

The source's decision 1 puts one fresh reading of the rule before any fix. It was done for this spec, over `listing.py`, `cursor.py` and the listing paths of `base.py`, and the code was run. It confirmed the table above and added four findings:

- `grep` and `search` name hidden mounts as `glob` does (decision 11).
- `ls("/a")` of a road replaced by a file lists `/a` inside itself (decision 2).
- `/home` and a caller's own home are roads that `read` calls missing (decision 4).
- A mount point whose holder is hidden, and not failed, still shows (decision 9).

The build does no further reading before it starts. Its code review is the next one. Each decision below has its test written first, as Tests says.

### 2. One function drops every stored row that the mount table contradicts.

`MountListing._uncovered` (`listing.py:869`) is applied to every answer of `ls`, `tree` and `glob` before a point's row is added. It drops:

- a row at the mount's own path, since a listing never lists its own root and the head answers there. This ends the exception `row.path == mount.path`, and with it the early return for a mount with none beneath it;
- a row at a deeper mount's path, as today;
- a row at a road whose `kind` is not `directory`.

The row the table knows then takes the place, because `ls`, `tree` and `glob` already add a bare row for each point that has none. `ls` and `tree` of a road that a file replaced therefore list what lies beneath it, and not the file. The test is on `above`, so a home that a file replaced keeps its row, because a home is a road for one caller and not for the table. The cost is one or two lookups a row, on rows already in hand.

**The cursor drops a storage's own root too, before it cuts a page.** On `dev` a drain at `limit=1` over a storage that lists its own root never ends: the key stays at the mount point, and such a key starts the mount again (`src/vfs/paths.py:417`). So `_asked` leaves out a row at `/` or at the head of the trash, in the storage's own coordinates, from an answer that the kernel pages. A storage that pages itself keeps its own root out, as both databases vfs ships do (READ, `src/vfs/storage/backends/database/reads.py:802`, `:1008`). EXECUTED by the drain probe: 172 of 800 drains over random tables with such storages stood still on `dev`, and none of 1,600 on the fixed trial.

`tree` over the trash is left as it is. It lists no head of a mounted root, and its rows lie under `/trash`.

### 3. `stat` and `locate` treat the root of a storage as a road.

The path `/` inside a mount joins the special targets of `listed` for `stat`, whatever the mount, and the test in `located` (`listing.py:641`). `_with_roads` (`listing.py:969`) then decides, and gains one rule: a row at one of its roads whose kind is not `directory` becomes the bare row. So for a point:

| What the storage says | `stat` | `locate(exists=True)` |
|---|---|---|
| a directory | its row | exists, `directory` |
| another kind, no row, or `not_found` | a bare row | exists, `directory` |
| any other failure, a refusal among them | the failure | `note` |

The last line differs from `ls` by design. `ls` was asked about the directory above, so it shows the name and a warning. `stat` was asked about this one entry, and its failure is the answer, as `stat` of a dead network mount fails on Linux while its parent lists it. A `stat` with many paths is still one call for each mount.

`_with_roads` works on the kernel's own paths, so the road it is given for `/` is the mount's path, `rel.with_mount(mount.path)`, and not `rel`.

### 4. `read` of a point answers `wrong_kind`, and never `not_found` or a body.

A new method, `MountListing.read`, stands beside `tree`. `_dispatch_read` (`base.py:6450`) calls it for `read`. It makes the one storage call and corrects the answer for each point that was named:

- a `not_found` raised for the point becomes `wrong_kind("directory", point)`, the error a storage gives for a directory it can see (`src/vfs/results/envelope.py:114`), with the mount as its `source`;
- a row at the point is dropped, and the same error is added;
- a point with neither row nor error gets the error once;
- any other failure stands, so an anonymous caller on a closed storage is still told `vfs.unauthenticated`;
- when a fatal error can be tied to no target, by the test of `_raised_for` (`listing.py:1014`), the answer stands as the storage gave it.

The points are the roads of the mount, its trash roads, the caller's home roads, and the mount's own root. The rule covers `path`, `paths`, `range` and `version` alike. `wrong_kind` tells the caller no more than `ls` and `stat` already tell the same caller.

### 5. A miss beneath a road names the first part that is missing beneath it.

A storage names the first missing part of a path. For a caller who holds nothing on a road, that is the road itself, which every listing shows. `called` (`listing.py:328`) corrects a fatal `not_found` whose path is a road and whose target lies strictly beneath it. The new path is the child, on the way to the target, of the deepest road above the target. The target stays in `data["vfs.target"]` when it is not that path. Every other field of `data` is dropped, since a trash hint was about the road. The trash view of a road counts as a road here, so a miss beneath `/trash/a` names `/trash/a/nope`. EXECUTED by the review probe for `stat`, `read` and `ls`.

It applies to `ls`, `stat`, `tree` and `read`, and to the `stat` that probes the roots of a search. It does not apply to a verb that changes something, where the missing part is the parent that the caller must make.

Nothing leaks. EXECUTED by the trial: a caller who holds nothing is told `/a/nope` for a name that is not there and `/a/real` for one that is hidden, in the same words, so the two cannot be told apart.

### 6. A named root of `glob` that is a mount point is judged and headed as any mount point is.

`_glob_dispatches` hands `root_probes` only the named roots that are no mount point. `matched` (`listing.py:531`) gains a last argument, `gates: GlobGates | None = None`, the name-arm gates that the probe uses today. It judges each named mount point by them, in the time budget it already has, and joins those that pass to the points it keeps. One that also lies beneath another named root is one row.

So `_headed` gives it its row: from a successful answer with a directory, or bare. It is asked once in a call, and the limit counts it. A `stat` that fails becomes a warning beside the bare row, as in `ls`, and no longer fails the call. The mount's own `glob` still does, because the caller named that mount and it is merged plainly (`base.py:5692`). A named mount point whose storage cannot answer `stat` adds no warning that it could not be checked, because the table says that it is there.

A named mount point is never hidden by a failed region, since its name came from the caller. `grep` and `search` keep their probes as they are: they return no row from one.

### 7. `glob` asks a mounted root only for a row that `max_count` can still hold.

`shown` (`listing.py:582`) counts the distinct paths that the probes gave, then adds kept points in order until `max_count` distinct paths are in hand. The rows of the answer do not change.

### 8. A storage is asked for `max_count` plus the number of mounts beneath it, and a cut that remains is said.

The plan rules this in place of a second question. `globbed` (`listing.py:350`) sends `max_count + len(self.beneath(mount.path))`. The number sent is `max(max_count, min(sum, c))`. Here `c` is the smaller of `current_row_ceiling()` and `current_verb_ceilings().glob_max_count`, and the sum itself when neither is set. Each of the two has its reason. A storage reports the row ceiling when it is less than the number asked for (`reads.py:646-659`), so a larger number would report it for a call that stayed under it. The verb ceiling follows the call into a storage that wraps a kernel, and `glob` there refuses a larger `max_count` (`base.py:3265`). EXECUTED by the review probe: at the ceiling such a mount gives its row, as on `dev`.

The sum covers the covered directory of each mount, of which there is one. It does not cover many stray rows beneath a mount point, which another file system on the same database can write. So when the storage gave as many rows as it was asked for, and fewer than `max_count` are left after the drop, the answer carries one record. Its kind is `truncated`, its severity `warning`, its path and source the mount's path, and its detail: "max_count may have been spent on entries that a mount hides; page the glob with limit to be sure of every match". The record can stand where nothing was cut, when the storage held exactly the number asked for. A page never loses such a row, because its key goes past the hidden subtree (`cursor.py:183`).

`globbed` counts the rows given through a small wrapper of `ask`, and still makes its call through `called`. That keeps the one place where part 7 times a call. The final cut to `max_count` stays in the verb.

### 9. In a region that failed, a point shows only when a mount at or beneath it gave a row.

A point is in a failed region when a mount on its chain of holders failed there. The walk starts at the point. It takes the holder, asks whether the point lies in a region of that holder, and goes on from the holder's own mount point. It ends as "not in a region" at a named root or a told point. Today only the direct holder is asked (`listing.py:492`, `:900`), so a mount beneath a hidden mount shows.

A point is **told** when a mount at or beneath it gave at least one row. A row counts as the storage gave it, before decision 2 drops any. A row at the mount's own root does not count, and neither does one that `called` hides beneath a deeper mount. So the stored directory beneath a deeper mount counts, and so does a file that replaced a road. The caller can list a mount that gives such a row, so showing the points above it tells nothing that `ls` of that mount does not. Without the rule, `tree` lists a file whose directories are missing. In `tree`, a mount's own `tree` answer says whether it gave a row. In `glob`, its `glob` answer does, and `globbed` notes it before it drops anything.

**On a page, each point at or above the key is told too.** A storage gives only the rows after the key, so the rows that told a point on an earlier page are not in hand. The key stands for them: rows are in path order, so a point still to come beneath a told directory shares that directory with the key. A key that the caller made up tells only the names the caller typed. A mount named so is still judged by its own answer. EXECUTED: after a key beneath a mount that refuses the caller, no name beneath that mount is shown. After one beneath a mount that answers, the names shown are those `ls` of it shows.

Both rules are needed. EXECUTED by the drain probe: with both, none of 3,200 drains at limits 1 and 2 over 800 random tables lost, added or repeated a row, or gave other records than the whole listing. Without the first, 22 lost a row, and without the second, 16. Then a drain past a dead mount leaves out a live mount beneath it, with no record that says so.

The walk stops at a told point, so a mount that gave no row still shows when the mount that holds it succeeded and is told. `ls` of that holder shows it to the same caller.

**One set of told points serves one call.** In `tree` it is a local set, which starts from the key. In `glob`, `_glob_dispatches` makes the set, starts it from the key, and hands it to each `globbed` as `told: set[Path]`, by name and required. `globbed` adds the mount and every directory above it. The set goes on to `shown` as `told`, and on `_Dispatches` as a last field, `told`, empty for `grep` and `search`, so `_route_fanout` gives it to `disclosed` with the points it works out itself. A module function of `listing.py`, `up_to_key(after)`, gives the points of the key.

**A miss at a mount's own root is no failure when mounts lie beneath it.** Such a `not_found` says only that the caller holds nothing there. `shown` recovers it for `glob`, as `tree` recovers it today (`_recovered`): it makes no region and leaves no record. It is recovered only when every failure of the answer is a `not_found` raised for the mount's root or for no path. This holds for a mount the caller named too, so `glob` beneath `/a` succeeds where `tree("/a")` does. EXECUTED: on `dev` `tree` shows `/a/r/m` there and `glob` hides it with a warning. On the amended trial both show it.

`_barred` holds the walk and takes the set of told points, and `tree` and `glob` both call it. For `tree` the region of a failed mount is the whole mount, and roads are judged as mount points are. So `tree("/")` and `glob("**")` show the same points.

The other side drops the rows of the mounts beneath a failed one, as a walk with `ls` would never reach them. It is not taken. A dead mount would then hide the files of a live one, and part 7 promises what the others gave.

### 10. A stored row at a road in a failed region is dropped with the point.

`shown` also returns the answers of the mounts, less each row at a road that decision 9 hides. A row of a road that comes with the failure of its region is not trusted, as at a mount point. `_route_fanout` merges what `shown` returns, so its `settle` step gives back the named answers and the mounts' answers. The row that a probe gives for a named road is kept, as `stat` of that road would give it.

`tree` drops the same rows from the answer of each failed mount, by the same helper, before it adds its own roads. EXECUTED: when `/a` fails and hands back a row for its road `/a/r`, both verbs leave `/a/r` out, and both show it bare when a mount beneath it gave a row.

### 11. A record names a mount only where a listing would show its name.

One filter serves all four listing verbs. A new method, `MountListing.disclosed(errors, regions, told)`, drops each error record whose `source` lies in a mount that a refusal hides, the records of skipped mounts among them. `_route_fanout` applies it after the merge of `glob`, `grep` and `search`. `MountListing.tree` applies it to its merged errors and its skip records before it returns. EXECUTED by the review probe: on `dev` a `tree` over a mount that refuses the caller names both a mount beneath it that is down and one that cannot answer `tree`. On the amended trial it names neither, whole or on any page of a drain.

- **Only a denial hides**: `not_found`, `permission_denied` and `unauthenticated`, the set `_DENIALS`. A storage that is down hides nothing, because the caller is not refused and a lost record would hide a gap.
- **A `not_found` that decision 9 recovers makes no region**, for `grep` and `search` too. `ls` shows the mounts beneath such a mount, so a record may name them. `grep` and `search` keep that record itself, as today.
- **The regions** come from the failures as they were before the merge, each on the mount that is its `source`. In `tree` they are the mounts whose own `tree` was denied, each as a whole. A failure whose `source` is no mount of the table, such as one of the `/mcp` view, makes no region.
- **A record stays** when its mount is told (decision 9), when it is at or above a root the caller named, the path of a `tree` among them, or when no denial lies on its chain of holders. The record of the root itself always stays.

The filter runs after the merge and never before. Dropping a mount's failure before the merge would make that mount look answered, and the refusal of the root would become a warning.

**A page needs one step more, and the cursor has it.** On a page whose key lies past a mount, that mount is not asked again, so its refusal is not in hand. The skip record of a mount beneath it is still made on every page, and would name it. So `served` (decision 15) drops each record of severity `info` whose source lies at or beneath a mount that the key has passed. An earlier page has given such a record when the caller may have it. EXECUTED: without this step a `tree` drained at `limit=1` tells a hidden name three times, and with it never.

### 12. Every verb that reaches a storage by a path takes one hop.

`_dispatch_read` and `_dispatch_entry` take one for every verb, and `_probe_location` takes one for `locate`. The refusal is today's, `budget_exhausted` with no path. `locate` returns no envelope, so it says the refusal's message in `note`. A search still takes its hop in `_route_fanout`, and its calls on storages go through `MountListing` and take none. The calls the kernel makes for itself through `_call_storage` take none, because a loop always goes through a verb.

One thing changes for a host: `hop_budget=0` now refuses `read` and `write` as it refuses `ls` today. `add_mount` beneath a file system built with zero raises `MountError`, since it makes the mount point through `mkdir`. The number is how many kernels a call may pass through, so zero serves nothing. `exec` counts its own depth apart, and that does not change.

### 13. One listing has at most 16 calls in flight on mounted storages.

`MOUNTED_ROOTS_AT_ONCE: Final = 16` is a module constant of `listing.py` and no argument, as the plan rules. One `asyncio.Semaphore` is made for each verb call. It is shared by the heads and the deeper `tree` calls of one `tree`, because a bound on the heads alone would leave 200 `tree` calls at once. The call on the storage that was addressed is not counted.

**A batch is one listing.** `listed` takes `turns: asyncio.Semaphore | None = None`, makes one when it is given none, and hands it to every directory of the batch. Paths that lie in different mounts are listed by different calls of `listed`. So `_dispatch_grouped_paths` makes the semaphore once for `ls` and hands it to each through `_dispatch_grouped_slot` and `_dispatch_read`. It is never put into the arguments of a `_PlanSlot`, which the admission of a call reads. One `ls` therefore has 16 calls in flight on mounted roots, however many paths it names. EXECUTED: `ls` of ten directories in two mounts, with 20 mounts each, has 200 in flight on `dev` and 16 on the amended trial. The `ls` of each named directory on the storage that holds it is an addressed call and is not counted. A `stat` or a `read` of many paths is no listing: it is one call for each mount and is not bounded here.

- **The slot is taken outside `called`**, in one small method that waits for a slot and then makes the coroutine. So the timer of part 7, which stands in `called`, starts when a mount is asked and not while the call waits its turn. The gate of part 7 (decision 14) takes one slot for the root, gives it back, and then takes one for the `tree`. A listing that is cancelled leaves no coroutine that was made and never run.
- **No deadlock.** The slots belong to one verb call, and a call that holds one never waits for another. A storage that wraps a kernel makes slots of its own.
- **The branches of `glob`, `grep` and `search` are not bounded here.** Each mount they reach is asked once for its rows, by design.

### 14. A page is cut first, and then only the mount points on it are asked.

The page source proposes two tests, against the key and against the frontier. A simpler rule does the same and is exact. The listing puts a bare row at each mount point. The frontier rule cuts the page. The mounted roots whose bare rows are still on the page are asked, and their rows take the place. A mount point is on one page of a drain, so each root is asked once. A test against the frontier alone would ask again for a point that `limit` cuts off the end of a page.

- `listed`, `tree` and `shown` take `bare: bool = False`, which leaves the heads out. `listed` and `tree` also take `after: Path | None = None`, the key of the page, for decision 9. `ls` makes no use of it, since it judges no region. `shown` has the key in its `told`. The kernel passes both when the call has a cursor. The key is read at its live path. `disclosed` is given the same told points, so a record on a page is kept as on the whole listing.
- `MountListing.headed(ask, page, failed, *, columns, authority)` gives a page its heads through `_heads`, so with the bound of decision 13. With no mount point on the page it asks nothing.
- A record of a head is added after the page's own records. It is left out when its mount is in `failed`, the mounts whose own page call failed (decision 15), or when an equal record is there already. Those are the two rules of a listing with no page, so a page and a whole listing give the same records. EXECUTED: two warnings of one kind stay two, and a mount that is down is reported once, though its `stat` and its `tree` fail with different kinds.
- **The copy of the table is the one the listing read**, so a mount replaced during the call changes nothing in it.
- **A page that holds a mount point costs one round trip more**, because the heads are asked after the storages. The page source accepts it and an unpaged `glob` pays it today. A listing with no cursor asks its heads beside the storages, as now.
- **The gate of part 7 holds for a `tree` with no `limit`.** That gate asks a mounted root before the deeper `tree` of its mount, so that a dead mount is found by a small call. On a page with a `limit` no root is asked first, since that would bring back a question for each root on each page. There the mount's own page call is the timed call, on a storage that pages itself, because `limit` bounds the rows it returns. The rows it reads are bounded by what part 10 does, so a deep mount listed under `max_depth` before part 10 can run late. Both databases vfs ships page themselves (READ, `drivers.py:403`).
- **Two cases keep the gate and pay for it.** A storage that does not page itself is asked for its whole listing on every page, and a call with `after` and no `limit` returns the rest of the tree. With part 7, the root is asked first on each such page that reaches the mount, and the count of one question for each root does not hold for them. This part adds no gate, so its own count holds for every storage.

EXECUTED by the trial, on both engines: each row of the table above becomes 1, but the `glob` of `*.md`, which stays 0. Every drain gives the rows and versions of the unpaged listing, and beneath a failed mount too, by the drain probe.

### 15. The cursor holds the step, and the verb awaits it.

`Cursor.asking` takes `heading`, a callable from a page and the failed answers of mounts to a page, and keeps it in a field of the cursor. `Cursor.served(result)` is new and async. It takes `page(result)`, drops the records behind the key (decision 11), and passes the page through `heading` whenever it holds rows, whether or not the answer succeeded. A failed answer is not cut and carries no key, as today, and `heading` asks each mounted root whose bare row it holds. EXECUTED: `glob("**", paths=("/nope", "/"), limit=50)` fails for `/nope` and still gives `/m` with its version, as on `dev`. `page` stays pure.

**The heads of a page take one hop.** The listing has given back its own by the time `served` runs. So the callable that the kernel hands over is a method of its own, `_page_heads`, which takes one hop round `headed` and gives it back, by `_enter_hop` and `_exit_hop`. The hop is granted whenever the listing's was, and a listing that was refused has no rows, so the method has no branch for a refusal. A page and a whole listing then pass through the same number of kernels. EXECUTED: at `hop_budget=1` over a mount that wraps a kernel, `ls`, `tree` and `glob` give the same bare row and the same record with `limit=50` and without.

The cursor keeps two things beside its keys, both filled by `_asked`. `passed` is the set of mounts that the key lies past. `failed` is a list of pairs: the path of each mount whose page call failed, and the answer as the storage gave it. It is a list because a `glob` over live and trash roots asks one mount twice. `heading` is called with the page and `failed`. `headed` first leaves out each pair that decision 9 recovers, by the same helper that `shown` uses and with the answer set at the mount's path, since the whole listing does not count that mount as failed. EXECUTED: where the `tree` of a mount misses at its root and its `stat` is down, each page that shows the mount carries the warning of the `stat`, as the whole listing does. `ls`, `tree` and `glob` await `served` in place of `page`. The callable keeps the cursor free of any import of `vfs.listing`, which stands on its rung of the layer ladder (`tests/lint/test_code_shape.py:102`). A page of a view, such as `/mcp`, sets no `heading`.

`ls` puts `shown_rights` after `served`, where today it stands before the page is cut (`base.py:2281`). A head carries the caller's rights as the storage judged them, and only that step lowers `can_write` for the mount.

### 16. `gather_settled` and `PathFilters` move to `src/vfs/gathering.py`, unchanged.

The plan names the module. Its docstring says that it holds how the kernel gathers the answers of several storages, and the filters it hands them. `listing.py`, `base.py` and `mcp_servers/fanout.py` import from it, and `listing.py` gives neither name any more. On the ladder it joins the rung of `vfs.mounts` and `vfs.views`, above `vfs.exceptions` and beneath `vfs.listing`. [Part 5](part-5-a-call-cancelled-closed-or-carried-across-a-fork-leaves-nothing-half-done.md), decision 4, changes the body of `gather_settled` and not its name or argument; the second of the two parts to land merges the first.

## Cost

The multipliers are those of [AGENTS.md](../../AGENTS.md). No statement, table or lock is added.

| Added or changed | Rides on | Arithmetic | Bound |
|---|---|---|---|
| Heads after the page (14) | a page over mounts | Draining two mounts in 45 pages is 90 questions today and 2 after. Each is a transaction on a mounted storage: 1 statement for the system on Postgres 16, and 5 for the anonymous caller. | at most the mount points on the page, so at most `limit`; for an answer that failed, which is not cut and has no next page, the mount points in it, as without a page |
| The round trip (14) | a page that holds a mount point | One more wait in sequence, of one `stat`. The number of statements does not grow. | one for each page |
| The slots (13) | a listing over mounts | 200 mounts take 13 turns of 16 in place of 200 connections at once. At 20 calls a second at peak, one such listing no longer opens 200 transactions beside them. With part 7's limit, a first listing over `d` dead mounts waits up to `d / 16` turns of that limit, rounded up: 200 dead mounts at 30 seconds are 13 turns, about six and a half minutes, and a live mount can wait behind them. Part 7 says what its mark on a late mount saves the next call. | 16 for one verb call |
| Extra rows of a `glob` (8) | a `glob` with `max_count` | As many rows as there are mounts beneath. With 200 mounts, 200 rows of a listing. | the wire's row ceiling and its ceiling on `max_count` |
| The checks of rows (2, 9, 10) | a row in hand | One to three lookups of a path already checked. A walk costs the depth of the path, and so do the points of a key. | the answer |
| The filter of records (11) | an error record | One walk up the path of its source, and only when a mount refused the caller or the key passed one. | the mounts reached |
| The hop (12, 15) | a verb call, and the heads of a page | One context variable set and put back. | none needed |

A batch of 10,000 paths in `read` or `stat` is still one call for each mount. The correction of decisions 4 and 5 is one pass over its errors. A read waits on no writer more than it does today.

## Left as it is

- **A mount that lies after the page is asked for its rows on every page** until the key reaches it, in `tree` and `glob`. To ask the mounts in turn would save it, and would make each page wait for them one after another. Only the question of a mounted root is in this part.
- **A fault in a mounted storage raises out of the listing.** See the choices.
- **The rules of `_skip_covered` in `cursor.py`.** [Part 10 of the search half](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/part-10-grep-answers-a-page-at-a-time-and-a-shell-line-stops-when-its-reader-does.md) narrows one of them later, for `grep` alone: a `truncated` record that came with a key does not end the mount's listing.
- **`grep` and `search` may still return a hit in a file that replaced a road.** It takes a second file system on the same database, and `read` of that path says `wrong_kind`.
- **`stat` of a mount point still fails when its storage fails** (decision 3).
- **A record may name a mount beneath a storage that cannot answer the verb.** That storage was not asked, so nothing says that the caller is refused there. A page after a made-up key beneath such a storage can likewise show a mount beneath it. To ask it would add a call to every search.

## Tests

Each is written first. Those that state a new answer are seen failing. Those that keep a refusal, a failure or a clean cancellation pass before the code, and each is seen failing once against a mutation of the code it guards. They are `test_stat_of_a_mount_point_keeps_a_refusal_and_a_failure`, `test_read_of_a_point_keeps_a_refusal_of_the_anonymous_caller`, `test_a_read_failure_no_target_can_claim_stands_as_the_storage_gave_it`, `test_a_refused_search_still_fails_when_every_other_record_is_left_out`, `test_a_listing_cancelled_while_it_waits_for_a_slot_leaves_no_call_unstarted`, `test_a_page_that_failed_keeps_the_heads_of_its_mount_points`, `test_a_key_the_caller_made_up_shows_no_mount_beneath_one_that_refuses`, `test_a_page_gives_the_records_of_the_whole_listing`, `test_a_verb_gives_its_hop_back` and `test_a_glob_at_its_ceiling_keeps_the_rows_of_a_storage_that_wraps_a_kernel`. The tests stand at the kernel layer, on in-memory storages and on the doubles of `tests/support/base_doubles.py`. They count calls and states. No statement of a storage changes, so no engine leg gains a test; the pages probe counted the same questions on Postgres 16.

`tests/base/test_mount_listing.py`:

| Test | Decision |
|---|---|
| `test_a_storage_that_lists_its_own_root_adds_no_second_row_at_the_mount_point` (`tree` and `glob`, a directory and a file) | 2 |
| `test_a_road_that_a_file_replaced_is_a_directory_to_every_verb` (`ls` above and at it, `tree`, `glob`, `stat`, `locate`) | 2, 3 |
| `test_stat_and_locate_of_a_mount_point_whose_root_is_no_directory_say_directory` (a file, no row, `not_found`) | 3 |
| `test_stat_of_a_mount_point_keeps_a_refusal_and_a_failure` | 3 |
| `test_read_of_a_point_is_the_wrong_kind_to_every_named_caller` (a road, a home, a trash road, a mount point; one path, a batch, a range, a version) | 4 |
| `test_read_of_a_point_keeps_a_refusal_of_the_anonymous_caller` | 4 |
| `test_read_of_a_batch_answers_once_for_each_point_and_keeps_the_other_rows` | 4 |
| `test_a_read_failure_no_target_can_claim_stands_as_the_storage_gave_it` | 4 |
| `test_a_miss_beneath_a_road_names_the_part_that_is_missing` (`stat`, `ls`, `tree`, `read`, a root of `glob`, beneath a home, and beneath `/trash/a`) | 5 |
| `test_a_hidden_path_and_a_missing_one_beneath_a_road_read_the_same` (a leak test) | 5 |
| `test_a_named_mount_point_is_asked_once_and_shown_as_ls_shows_it` (each answer of decision 3's table, and beside a named ancestor) | 6 |
| `test_a_root_already_in_hand_spends_the_limit_before_a_mounted_root_is_asked` | 7 |
| `test_a_limit_covers_the_directory_beneath_each_mount` (the number the storage is sent, under each ceiling, both and neither) | 8 |
| `test_a_glob_at_its_ceiling_keeps_the_rows_of_a_storage_that_wraps_a_kernel` (`max_count` equal to the verb ceiling, a mount beneath) | 8 |
| `test_a_limit_spent_on_hidden_rows_says_so` | 8 |
| `test_a_mount_beneath_a_failed_mount_shows_only_when_it_gives_a_row` (`tree` and `glob`; a failure and a denial; through a hidden holder; a silent mount beneath a told one shows) | 9 |
| `test_a_miss_at_the_root_of_a_mount_hides_no_mount_beneath_it` (`tree` and `glob`; asked whole and named; no record) | 9 |
| `test_a_stored_road_in_a_failed_region_does_not_come_back` (`tree` and `glob`; the failed mount hands back the row; a mount beneath it silent, and giving a row) | 10 |
| `test_a_refused_search_names_no_mount_in_its_records` (`glob`, `grep`, `search`; a mount that refuses and one that cannot answer; a leak test) | 11 |
| `test_a_tree_names_no_mount_beneath_one_that_refuses` (a denied mount that holds one mount that is down and one that cannot answer `tree`; whole and with `limit=50`; a leak test) | 11 |
| `test_a_record_of_a_mount_the_caller_named_or_was_shown_is_kept` | 11 |
| `test_a_refused_search_still_fails_when_every_other_record_is_left_out` | 11 |
| `test_a_listing_asks_at_most_sixteen_mounted_storages_at_once` (200 mounts; `ls`, `tree`, `glob`; `ls` of a batch of ten directories in two mounts) | 13 |
| `test_a_listing_cancelled_while_it_waits_for_a_slot_leaves_no_call_unstarted` | 13 |

`tests/base/test_listing_cursor.py`:

| Test | Decision |
|---|---|
| `test_a_drained_listing_asks_each_mounted_root_once` (`ls`, `tree`, `glob`; limits 1, 2 and 4; rows and versions as the unpaged listing) | 14 |
| `test_a_page_with_no_mount_point_asks_no_mounted_root` | 14 |
| `test_a_page_reports_a_mount_that_is_down_once` (its `stat` and its `tree` or `glob` fail with one kind and with two) | 14 |
| `test_a_page_gives_the_records_of_the_whole_listing` (two warnings of one kind from one mount; a mount that holds another, whose `tree` and `glob` miss at its root and whose `stat` is down) | 14, 15 |
| `test_a_drain_past_a_failed_mount_loses_no_point_beneath_it` (`tree` and `glob`; limits 1 and 2; the failed mount down and refusing; a live store with a mount beneath it whose stored directory is its first row; a silent mount after the holder's last row; a file at a road as the first row; the rows and records of the whole listing, written out) | 9, 14 |
| `test_a_key_the_caller_made_up_shows_no_mount_beneath_one_that_refuses` (`tree` and `glob`; a leak test) | 9 |
| `test_a_drain_ends_over_a_storage_that_lists_its_own_root` (`limit=1`; the calls are counted, and the key moves on each page) | 2 |
| `test_a_page_that_failed_keeps_the_heads_of_its_mount_points` (`glob` with a missing root beside `/`; the version and the time of the mount point) | 15 |
| `test_no_page_of_a_drain_names_a_mount_beneath_one_that_refuses` (`tree` and `glob`, `limit=1`, a mount beneath that cannot answer the verb; a leak test) | 11, 15 |
| `test_a_page_of_ls_lowers_the_rights_of_a_mount_as_the_whole_listing_does` (`columns` with `can_write`, a mount that denies `write`) | 15 |

`tests/base/test_dispatch.py`: `test_a_storage_that_wraps_its_own_kernel_ends_in_a_refusal` (`read`, `versions`, `write`, `delete`, `move` and `locate`) and `test_a_verb_gives_its_hop_back` (`read` and `write` twice at `hop_budget=1`; `ls`, `tree` and `glob` with `limit` at `hop_budget=1`, over a storage that wraps a kernel, answer as without it), for decisions 12 and 15.

**Existing tests that change.** The trial ran 53 existing tests, and 46 passed. Seven fail under the decisions, on the first trial, the amended one and the fixed one alike, and each states the old answer:

- `tests/base/test_mount_listing.py::test_a_batch_keeps_the_miss_of_the_path_that_is_missing_beside_directories_above_mounts`, `::test_a_batch_keeps_each_miss_beneath_a_directory_above_a_mount`, `::test_a_root_that_fails_its_probe_hides_no_mount_point_beneath_another_root` and `::test_a_named_caller_who_holds_nothing_is_told_the_first_missing_part_of_a_path`: the miss is named beneath the road (decision 5).
- `tests/base/test_mount_listing.py::test_a_probe_failure_that_names_no_root_hides_only_the_mount_points_of_the_mount_probed`: `/broken` is itself a mount point, so it is no longer probed and `/broken/m` shows (decision 6). The case keeps its point with a named root beneath `/broken`.
- `tests/base/test_exec_scripts.py::test_a_line_run_on_a_file_system_is_bounded_by_its_hop_budget` and `::test_the_depth_of_exec_is_counted_apart_from_the_hops`: each writes its script through a kernel with `hop_budget=0` (decision 12). The script is written through a second kernel on the same storage.

`LAYERS` in `tests/lint/test_code_shape.py:78` gains `vfs.gathering`. That file was not run, since the scratch copy lacked a script it imports. The rest of the suite was not run either, so the build expects a few more tests that pin the old path of a miss.

## Scope

In:

- `src/vfs/listing.py`: decisions 2 to 11, 13 and 14, and the part of 15 that is `headed`.
- `src/vfs/gathering.py`, new.
- `src/vfs/cursor.py`: `heading`, `served`, `passed`, `failed`, and the storage's own root left out of a page (decision 2).
- `src/vfs/base.py`: `ls`, `tree`, `glob`, `_route_single`, `_route_fanout`, `_glob_dispatches`, `_dispatch_grouped_paths`, `_dispatch_grouped_slot`, `_dispatch_entry`, `_dispatch_read`, `_probe_location`, the new `_page_heads`, the field `told` of `_Dispatches`, and the imports.
- `src/vfs/mcp_servers/fanout.py`: one import.
- The tests above, and the pages below.

Out:

- A time limit on a mount: part 7.
- The cost of the `glob` statement, and what `grep` and `search` find: [the other half of spec 9](../2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/plan.md).
- What a page under `max_depth` reads in a storage: part 10.
- A bound on the branches of a search: no work holds it. It belongs with a limit for each mount, once a deployment has that many.

It is one pull request. The move of decision 16 is its first commit, so that the rest reads as a change.

## What the docs must say

- `documentation/maintainers/mounts.md`, "What a listing shows at a mount point": the two rules on cost and on pages say what 13 and 14 make true. The sentence that a paged listing asks its mounted roots on every page goes. The rule on a refusal gains 9 and 11, and says that a `not_found` at a mount's own root is no refusal of the mounts beneath it. The rule on roads gains `read` and the first missing part. The sentence on hops says that every verb takes one.
- The docstrings in `base.py` of `read` (a point is `wrong_kind`), `stat` (a miss beneath a road), `glob` (`max_count`, and a named mount point), `_enter_hop`, and the class's `hop_budget`.
- The module docstrings of `listing.py` and `cursor.py`, and the docstring of `Rows.merge` (`src/vfs/results/envelope.py:777`), which says that a named root of `glob` can come both from its probe and as a mount point.

## Earlier decisions this reverses

- **The first missing part of a path is named to a caller who holds nothing, even when it is a road.** `tests/base/test_mount_listing.py:833` pins it. Decision 5 names the part beneath the road.
- **`read` and the verbs that change something take no hop.** The docstring of `_enter_hop` (`base.py:6163`) says it. Decision 12 gives each one.
- **The probe of a named root of `glob` covers mount points, so its failure fails the call.** Decision 6 leaves that to the mount's own `glob`.
- **A `glob` gives a warning, or fails, when a mount that holds others answers `not_found` at its root.** Decision 9 recovers that miss, as `tree` does.
- **The page source's decision 2**, a test against the frontier, gives way to the cut of decision 14. Its decision 3 holds in part: the cursor runs the step, and `MountListing` knows only whether to leave its heads out.

## Not checked

- The whole test suite was not run on the trial, and neither was `ty` or the coverage gate.
- No probe ran on Postgres 15, 17, 18 or 19. The questions counted are the kernel's and do not depend on the engine.
- What 200 transactions at once cost a server was not measured. The bound was not compared with 8 or 32.
- The amended trial was not run over a storage that does not page itself, and part 7's gate was not tried on a page.
- The cost of the added round trip on a remote storage was not measured.
- No storage that speaks to a remote kernel was tried with the hop of decisions 12 and 15.
- A page that is cancelled while its heads wait was not run.
- The random tables of the drain probe use storages that do not page themselves. The case with real stores uses in-memory SQLite, which does.

## Choices to confirm

1. **Does a fault in a mounted storage raise out of a listing of its parent?** The side taken: yes, as today. A fault is an ordinary exception and not a transport error, so it is a bug, and a listing that hides it hides the bug. The other side shows a bare row and a warning. It can be taken later without breaking a caller.
2. **Does a mount beneath a failed mount show when it gave rows?** The side taken: yes, with the directories above it. The other side drops its rows, as a walk with `ls` would. It would lose the files of a live mount behind a dead one.
3. **Does `stat` of a mount point fail when its storage fails, where `ls` of the parent shows a bare row?** The side taken: yes, as today. The other side answers a bare row with a warning, and a caller that asks about one mount then has to read the warnings to learn that it is down.
4. **Does `hop_budget=0` refuse `read` and `write`?** The side taken: yes, as it refuses `ls` and `glob` today. The other side keeps serving them, and the number then means something else for each verb.
5. **Is a missing name beneath a hidden road told by its own path?** The side taken: yes. The other side names the road, which the same caller sees in every listing.
6. **Does a page with a `limit` ask a mounted root before the mount's own `tree`, once part 7 times mounts?** The side taken: no. The mount's page call is timed in its place. The other side asks each root on each page, so draining `p` pages over `m` mounts costs `p × m` questions again, and a dead mount is found by the smallest call.

## One line

What stands at a mount point is decided once for every verb, and a listing asks a mounted root only for a row it is about to return.
