# Spec review: a listing at a mount point answers as `ls` does and asks each mounted root once

Dated 2026-12-25. Round 1 of at most 2, by a fresh reader that did not write the spec. It read [part 6](../part-6-a-listing-at-a-mount-point-answers-as-ls-does-and-asks-each-mounted-root-once.md) whole, as an uncommitted draft over `0b0dbfda`, with [the plan](../plan.md) whole, [the defects source](../../2026-11-21-a-listing-at-a-mount-point-is-read-again/spec.md), [the page source](../../2026-12-04-a-page-asks-no-mounted-root-whose-row-it-does-not-hold/spec.md), decision 3 and the call tables of [the time limit's spec](../../2026-11-18-a-call-that-reaches-several-mounts-bounds-each-mount/spec.md) that part 7 takes, the saved outputs of the three probes, the trial's patch, and the tree at `0b0dbfda`. Part 7 is not written yet. Six questions came with it, and no answer and no expected verdict. The box was 45 minutes and every step was reached. Three throwaway probes were run on SQLite and on storage doubles, against a scratch copy of the tree with [the trial's patch](../probes/part-6/a_trial_of_the_decisions.patch) applied. The first ran on the unpatched tree as well. It asked for the records of `tree` beneath a denied mount, a page of `glob` beside a missing root, the number sent under a ceiling, a road in a failed mount, a miss beneath a trash road, and the calls in flight. The second ran 29 calls at `hop_budget=1` on both trees, eight of which were refused on both for their arguments or their mounts, and then built a file system at `hop_budget=0`. The third ran a mount beneath a hidden one, a drain past a denied mount, and two `exec` calls at `hop_budget=1`. The writer's probes were read and not run again, and no probe ran on Postgres. Labels: EXECUTED means run for this review; READ means the cited file was read; INFERRED means reasoning.

## The author's questions, answered first

1. **Can a refused caller still learn a mount's name?** Yes, from `tree`. Decision 11 covers `glob`, `grep` and `search` alone. EXECUTED on the trial: `/a` denies the caller, `/a/secretdown` is down and `/a/secretskip` cannot answer `tree`. `ls("/a")` is refused, `glob("**")` names only `/a`, and `tree("/")` names both others, with a page and without one. That is H1. A smaller gap is a root that cannot answer `grep`: nothing refuses the caller there, so a record names `/closed` (EXECUTED, L1). The path of a miss leaks nothing new: a road is shown by `ls` and `stat` to any caller whom decision 5 reaches, since the decision corrects only a `not_found` and never a refusal (READ, `src/vfs/listing.py:943-950`). `locate` names the mount that holds a path the caller already typed, by its own contract (READ, `src/vfs/base.py:1160-1178`), and this part does not change that.
2. **Does decision 9 hold in `tree` and `glob` alike?** For a mount beneath a hidden mount beneath a failed one, yes. EXECUTED: with `/a` denied and `/a/b` and `/a/b/c` silent, both verbs show `/a` alone; with a row from `/a/b/c`, both show the whole chain. Two other cases differ between the verbs (M3). A told point can bring a sibling with it: when `/a/b` gave a row, `/a/b/c` shows although it gave none. That is no leak, because `ls("/a/b")` succeeds for the same caller and shows `/a/b/c` (EXECUTED), but the decision's title says otherwise (L2).
3. **Does a drain lose, repeat or misorder a row, or drop a record?** No row is lost, repeated or misordered. EXECUTED: `tree` drained at limits 1 and 2 past a denied mount gives each point once and in order. READ: a storage's key is taken before any row is dropped, and the frontier rule is strict on both sides (`src/vfs/results/paging.py:69-80`). Two things are lost all the same: the heads of a page whose answer failed (M1), and a head's record that shares a kind and a source with another record (L3).
4. **Does the slot outside `called` hold, and is there one clean place for the timer?** Under cancellation, yes. EXECUTED: a `tree` over 200 mounts, cancelled while its calls waited, peaked at 16 in flight and reported no coroutine that was never awaited. Under `close()`, yes: a call that gets its slot afterwards is refused before the storage is asked (READ, `src/vfs/base.py:6898-6899`). The timer has its place in `called`. What part 7 must do around it is not settled by this part (M4), and the slots do not bound a batch (M5).
5. **Is the number sent for `max_count` correct for a storage with its own cap?** For one that cuts at a cap, yes: it gives fewer rows than it was asked for, so no false record is added. For one that refuses above a cap, no. EXECUTED: a mounted storage that wraps a kernel, under `verb_ceilings(glob_max_count=5)`, answers `glob(max_count=5)` with its row today, and on the trial answers `vfs.invalid` and gives no row (M2). The warning can be wrong: the trial's own output for `max_count=3` holds both rows that exist and still says that the limit was spent (READ, section 4) (L4).
6. **Is any path into a storage counted twice, or not at all?** None is counted twice. EXECUTED: every verb that succeeds at `hop_budget=1` today succeeds on the trial, among them a batch over two mounts, a copy between mounts, `locate`, a stored script and `/bin/ls`. The calls that take none are those the kernel makes through `_call_storage`, and `read` and `versions` of a view, which end in the kernel. Exec's own depth is unaffected. `exec` on a storage that declares it takes a hop too, by the words "for every verb". The spec's note on `hop_budget=0` leaves out that `add_mount` stops as well (L5).

## Decisions, one line each

- 1, the full reading is done here: holds; the source asked for a reading that was not given its defects, and the four added findings show the work.
- 2, one function drops what the table contradicts: holds.
- 3, the root of a storage is a road for `stat` and `locate`: holds.
- 4, `read` of a point is `wrong_kind`: holds. EXECUTED for a trash road too.
- 5, a miss names the first missing part: holds, but leaves out the trash (L6).
- 6, a named mount point is headed as any other: holds.
- 7, the limit counts what the probes gave: holds.
- 8, the limit plus the mounts beneath: the row ceiling is handled and the verb ceiling is not (M2); L4.
- 9, a point in a failed region: holds for `tree` and `glob` beneath a failure, but not where the holder's rows or its `not_found` are concerned (M3); L2.
- 10, a stored road in a failed region: holds for `glob`, and says nothing of `tree` (M3).
- 11, records name only what a listing shows: does not reach `tree` (H1).
- 12, one hop for every verb: holds; L5.
- 13, 16 slots: holds for one directory and one `tree`, not for a batch (M5); L7.
- 14, the page is cut first: holds for a page that succeeded; M1, M4, L3.
- 15, the cursor holds the step: holds, but for the test of success (M1).
- 16, the new module: holds.

## Acceptance criteria, countable as written

- `tests/base/test_mount_listing.py`: countable. Each case names its verbs and states. `tree` is missing from the leak test (H1), and the batch from the bound (M5).
- `tests/base/test_listing_cursor.py`: countable, by questions, rows and versions. No case holds a page that failed (M1).
- `tests/base/test_dispatch.py`: countable.
- Several tests cannot be seen failing before their code, because they guard an answer that holds today (L8).
- None reads a clock.

## The diagram and the scope

- The diagram: none. The template for specs under `agents/` asks for none, so this is a note.
- The scope: one pull request, green at its end, with the move of decision 16 as its first commit.
- Dependencies: the listing rule, the cursor and the trash view, all built (READ). No unbuilt part is relied on. Part 7 waits on this one, and M4 is the seam between them.

## Scale and the production posture

- No statement, table or lock is added, so no batch grows a statement. A batch of 10,000 paths stays one call for each mount, with one pass over its errors.
- Heads after the page ride on a page over mounts, and the page bounds them.
- The extra rows of a `glob` ride on the mounts beneath. They are bounded by the row ceiling where one is set.
- Calls in flight ride on the mounts of a listing. The bound of 16 fails for a batch (M5).
- The arithmetic of the Cost table agrees with the saved outputs (READ).

## Constitution and CLAUDE.md checks

The part composes Mount and Entry and adds no primitive. It adds no numpy, no scale cap, no assertion that validates and no clock in a test. A read waits on no writer. The bound of 16 limits concurrency and not size. Imports stay at the top, and the new module has a place on the ladder (READ, `tests/lint/test_code_shape.py:78`).

## Premortem

1. A security reading of 0.1.0 runs `tree("/")` as an anonymous caller over a closed mount and reads the names beneath it. H1.
2. Part 7 is built with its gate on `tree`, and each page asks every mounted root again. This part's saving is gone. M4.
3. An agent pages a `glob` over several roots, one of which is gone, and gets mount points with no version or time. M1.

## Findings, most severe first

1. **H1. `tree` still names mounts beneath a refusal** ([decision 11](../part-6-a-listing-at-a-mount-point-answers-as-ls-does-and-asks-each-mounted-root-once.md#decisions)): the filter stands in `_route_fanout`, which `tree` never enters, so the failure of a hidden mount's own `tree` and the skip record of one that cannot answer `tree` reach the caller. EXECUTED on the trial, as answer 1 says. Consequence if built: the promise that a refused caller learns no mount name "from a row or from an error record" is false for one of the four listing verbs, and the leak test does not look there. The design should be one filter for both roads. Fix text, for decision 11: "`MountListing.tree` applies `disclosed` to its merged errors, the skip records among them, before it returns. Its regions are the mounts whose own `tree` was denied, each as a whole, taken before the merge and after a `not_found` of a mount with mounts beneath it was recovered. The path the caller named counts as a named root." The leak test gains `tree`, with a page and without one, over a denied mount that holds one mount that is down and one that cannot answer `tree`.
2. **M1. A page that failed keeps bare rows** (decisions 14 and 15): the step that fills the heads runs only when the page succeeded, but a `glob` with one missing root among several fails and still returns its rows. EXECUTED: `glob("**", paths=("/nope", "/"), limit=50)` gives `/m` with version 2 on `dev`, and with no version or time on the trial, where the unpaged call gives version 2 on both. Consequence if built: a paged call loses fields that it returns today. Closes with a test of that call, and this text in decision 15: "`served` passes the page through `heading` whenever it holds rows, whether or not the answer succeeded. A failed answer is not cut and carries no key, as today, and `heading` asks each mounted root whose bare row it holds."
3. **M2. The larger limit can pass a ceiling that refuses** (decision 8): `glob` refuses a `max_count` above `current_verb_ceilings().glob_max_count` (`src/vfs/base.py:3265`), and that ceiling follows the call into a storage that wraps a kernel. A caller who asks for exactly the ceiling loses that mount's rows. EXECUTED, as answer 5 says. Closes with a test of a wrapped kernel under both ceilings, and this text: "The number sent is `max(max_count, min(sum, c))`, where `c` is the smaller of `current_row_ceiling()` and `current_verb_ceilings().glob_max_count`, and the sum itself when neither is set."
4. **M3. `tree` and `glob` do not show the same points in two cases** (decisions 9 and 10): the text says that they do. EXECUTED on the trial: when `/a` fails as unavailable and hands back a row for its road `/a/r`, `tree` shows `/a/r` and `glob` drops it. When `/a` answers `not_found` at its root and holds a mount beneath, `tree` shows `/a/r/m` and `glob` hides it with a warning. Closes with both cases in `test_a_mount_beneath_a_failed_mount_shows_exactly_when_it_gives_a_row` and `test_a_stored_road_in_a_failed_region_does_not_come_back`, over both verbs, and this text in decision 10: "`tree` drops the same rows from the answer of each failed mount." And in decision 9: "A `not_found` at the root of a mount that has mounts beneath it says only that the caller holds nothing there. It is recovered in `glob` as `tree` recovers it today: it makes no region and leaves no record." Decision 11 then reads the failures that are left.
5. **M4. Part 7's gate on `tree` undoes decision 14 on a page** (decisions 13 and 14, and Builds on): the plan rules that the deeper `tree` of a mount is asked only after that mount's root has answered. On a page this part asks the root after the `tree` and only for a mount point on the page. The two cannot both hold. Asking each root first on every page is the `p × m` cost that this part removes, and asking none leaves a paged `tree` hanging on a dead mount. Consequence if built: part 7 must reverse a decision of this one, or leave the hole. Closes with this text in decision 14: "Part 7's gate, a root's answer before the mount's `tree`, holds for a `tree` with no cursor. On a page no root is asked first. There the mount's own page call is the timed call, on a storage that pages itself, because `limit` bounds its rows. A storage that does not page itself is asked for its whole listing, so its root is asked first on each page that reaches it, and the count of one question for each root does not hold for it." The departure is named to part 7 in the plan's row for it.
6. **M5. The bound of 16 does not hold for a batch** (decision 13): `ls` with `paths` lists each directory above a mount on its own, and the trial makes slots for each. EXECUTED: `ls(paths=...)` of ten directories with 20 mounts each has 160 calls in flight. The text says one semaphore for each listing and does not say what a batch is, so a builder would guess. Closes with that case in `test_a_listing_asks_at_most_sixteen_mounted_storages_at_once`, and this text: "`listed` makes the slots and hands them to every directory of a batch, so one `ls` on one mount has 16 in all, however many paths it names. Paths that lie in different mounts are listed by different calls of `listed`. `_dispatch_grouped_paths` makes the slots once and hands them to each, so the bound is of the verb call. A `stat` or a `read` of many paths is no listing: it is one call for each mount and is not bounded here."
7. **L1. A storage that was not asked refuses nobody** (Left as it is): a root that is closed and cannot answer `grep` gives no refusal, so a record may name a mount beneath it. Fix text: "**A record may name a mount beneath a storage that cannot answer the verb.** That storage was not asked, so nothing says that the caller is refused there. To ask it would add a call to every search."
8. **L2. The title of decision 9 is too strong**: a silent mount beneath a told one shows. Fix text, after the definition of told: "The walk stops at a told point, so a mount that gave no row still shows when the mount that holds it succeeded and is told. `ls` of that holder shows it to the same caller." The title reads "In a region that failed, a point shows only when a mount at or beneath it gave a row."
9. **L3. The rule for a repeated record drops a different one** (decision 14): EXECUTED, two warnings of kind `truncated` from one mount, one from its `stat` and one from its `tree`, are two records without a page and one with it. Fix text: "It is left out when the page already holds a record of the same kind, `source`, path and message."
10. **L4. The truncated record may be false** (decision 8): a storage that holds exactly as many rows as it was asked for has cut nothing. Fix text for the detail: "max_count may have been spent on entries that a mount hides; page the glob with limit to be sure of every match". And after it: "The record can stand where nothing was cut, when the storage held exactly the number asked for."
11. **L5. `hop_budget=0` also ends mounting** (decision 12 and choice 4): `add_mount` makes its directory through `mkdir`. EXECUTED: it raises `MountError`. Fix text: "`add_mount` beneath a file system built with zero raises `MountError`, since it makes the mount point through `mkdir`."
12. **L6. A miss beneath a road of the trash still names the road** (decision 5): EXECUTED on the trial, `ls("/trash")` shows `/trash/a` and `stat("/trash/a/nope")` says that `/trash/a` is missing. Fix text: "The trash view of a road counts as a road here, so a miss beneath `/trash/a` names `/trash/a/nope`." The test of the decision gains that path.
13. **L7. What the slots cost beside a time limit is not said** (Cost): the timer starts when a mount is asked, so 200 dead mounts at 30 seconds each take 13 turns, about six and a half minutes, and a live mount can wait behind them. Fix text: "With part 7's limit, a first listing over `d` dead mounts waits up to `d / 16` turns of that limit, rounded up. Part 7 says what its mark on a late mount saves the next call."
14. **L8. Not every test can be seen failing** (Tests): `test_stat_of_a_mount_point_keeps_a_refusal_and_a_failure`, `test_read_of_a_point_keeps_a_refusal_of_the_anonymous_caller`, `test_a_read_failure_no_target_can_claim_stands_as_the_storage_gave_it`, `test_a_refused_search_still_fails_when_every_other_record_is_left_out` and `test_a_listing_cancelled_while_it_waits_for_a_slot_leaves_no_call_unstarted` guard answers that hold today (INFERRED from the code, not run). Fix text, in place of "Each is written first and seen failing": "Each is written first. Those that state a new answer are seen failing. Those that keep a refusal, a failure or a clean cancellation pass before the code, and each is seen failing once against a mutation of the code it guards."

## Checked and found clean

- The table of defects agrees with the saved output of the answers probe, and the counts of questions with the pages probe on both engines (READ).
- The citations of `listing.py`, `cursor.py`, `paging.py`, `reads.py` and `base.py` that were opened stand at the lines given (READ).
- The bound against the row ceiling keeps a storage from reporting a ceiling that the caller stayed under: a storage reports it only when the ceiling is less than the number asked for (READ, `src/vfs/storage/backends/database/reads.py:646-650`).
- `shown_rights` after `served` is needed and right, since a head replaces a row (READ).
- The filter of decision 11 after the merge is right: a branch taken out before it could turn a failed call into a success (READ, `src/vfs/results/envelope.py:271-290`).
- The five choices each take today's answer or the side that can be widened later. The reversals of earlier decisions are named, and the test pinned at `tests/base/test_mount_listing.py:833` says what the spec says it does.
- The rulings of the plan for this part are kept: more rows in place of a second question, a constant of 16, and the module's name.

## Disposition

2026-12-25, after round 1. The cases were run again on `dev` and on an amended trial, in [the review probe](../probes/part-6/what_the_first_review_found_output.md).

- **H1**: taken in decision 11 and Tests: `MountListing.tree` applies the same `disclosed` to its merged errors and skip records. The fix text did not reach a later page of a drain, where the denied mount is not asked again and its refusal is not in hand, so `Cursor.served` also drops an `info` record at or beneath a mount the key has passed. Two leak tests are added, one of them over a drain at `limit=1`.
- **M1**: taken in decision 15 with the text given, in Cost, and in `test_a_page_that_failed_keeps_the_heads_of_its_mount_points`. That test passes on `dev` and guards an answer of today.
- **M2**: taken in decision 8 with the text given, and in two tests.
- **M3**: taken in decisions 9 and 10 and in three tests. The recovery of a `not_found` holds for a mount the caller named too, as `tree` of that path does, and it is listed under the reversed decisions. In `grep` and `search` such a miss makes no region, and its record stays.
- **M4**: taken in decision 14, Builds on and choice 6. One departure: the gate also holds for a call with `after` and no `limit`, since nothing bounds that page. The text says that the rows read under `max_depth` are bounded only by part 10. The sentence for the plan's row of part 7 is handed back, since the plan is not changed here.
- **M5**: taken in decision 13, Cost and `test_a_listing_asks_at_most_sixteen_mounted_storages_at_once`. The semaphore is handed on beside the arguments of the plan slots, so that the admission of a call never sees it.
- **L1**: taken as written, under Left as it is.
- **L2**: taken as written, in the title of decision 9 and after the definition of told. The test's name follows it.
- **L3**: taken in decision 14 with another rule. The fix text would report a mount that is down twice when its `stat` and its `tree` fail with different words. The rule of the listing with no page is used: a record is left out when its mount's own page call failed, or when an equal record is there.
- **L4**: taken as written, in decision 8.
- **L5**: taken as written, in decision 12.
- **L6**: taken as written, in decision 5 and its test.
- **L7**: taken as written, in Cost, with the arithmetic.
- **L8**: taken as written, in Tests, with the tests named. Three new tests that guard an answer of today join the list.

## Verdict

Not yet: H1, and M1 to M5. On the uncommitted draft over `0b0dbfda`, 2026-12-25.
