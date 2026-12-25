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

## Round 2

Dated 2026-12-25, the last round. The amended text was read whole from the working tree against round 1, its Disposition, the saved output of the review probe and [the amended patch](../probes/part-6/the_amended_trial.patch). Four throwaway probes ran on a scratch copy with that patch, on storage doubles and on in-memory SQLite: chosen drains, one of them on `0b0dbfda` as well; a drain over real stores, on both trees; a page at `hop_budget=1`, on both; and 1,500 random tables of 3 to 6 mounts, each listed whole and drained at limits 1 and 2 by `tree` and by `glob`. The labels are those of the first paragraph. The 45 minutes were passed only while the last random run finished. Nothing ran on Postgres.

**The round-1 findings.**

- **H1: closed.** EXECUTED: in 3,000 whole listings and 6,000 drains over the random tables, no record named a mount beneath one that refused the caller unless a row showed it. READ: the filter stands in `tree` after the merge, and `served` drops the skip records behind the key.
- **M1: closed.** The text of decision 15 and its test are there, and the saved output gives version 2 on each page (READ).
- **M2: closed.** The formula and both tests are there, and the saved output shows each ceiling (READ).
- **M3: closed.** EXECUTED: `tree` and `glob` showed the same points on all 1,500 tables, where `dev` differed on 73 of 400.
- **M4: closed.** Decision 14 says when the gate holds and what it costs, and choice 6 gives the other side.
- **M5: closed.** One set of slots is made for one `ls`, and the saved output shows 16 in flight for the batch (READ).
- **L1, L2, L4 to L8: closed**, each with its text in place (READ). **L3: closed**, but for one case of the new rule (L10).

**The departures, judged.**

- **H1, the drop of `info` records behind the key: sound.** A mount is passed only when the key lies past everything beneath it, so each mount beneath it is passed too, and none of them can still have a row to come.
- **M4, the gate also for `after` with no `limit`: sound.** That page has no bound, so it is an unpaged listing from a later start.
- **L3, the rule of the unpaged listing in place of the kind and source: the right rule.** L10 is the one place where the trial does not follow it.

**The questions, where round 1's answer changes.** Question 2: `tree` and `glob` agree. Question 3: a drain does lose rows (H2). Question 6: a paged listing asks its mounted roots outside any hop (L9). Exec stays unaffected: its depth is judged before the script is read, which the two rewritten tests rely on (READ, `tests/base/test_exec_scripts.py:1147`, `:1207`). The other answers stand.

**H2 (new, High; round 1 missed it). A drain loses the rows of live mount points, because "told" is judged from one page's rows** ([decision 9](../part-6-a-listing-at-a-mount-point-answers-as-ls-does-and-asks-each-mounted-root-once.md#decisions), with decision 14). A point beneath a failed mount shows when a mount at or beneath it "gave at least one row". On a page a storage gives only what lies after the key, and only `limit` rows. So the same point is told on one page and not on the next, or is not told on the one page that could show it. Round 1's answer 3 was wrong here. Two ways were seen, both EXECUTED on the amended trial:

- **The first row is dropped by decision 2.** `/a` is down. `/a/b` is a live in-memory store with `x.md`, `y.md` and `z.md`, and with a second store mounted at `/a/b/c`. The first row `/a/b` gives is the stored directory beneath that mount, which is dropped, so `/a/b` is not told. The key then moves past it. `tree` and `glob` drained at `limit=1` never show `/a/b` or `/a/b/c`, and list the three files. The whole listing shows both. On `dev` the drain gives the rows of the whole listing.
- **The rows that told it lie behind the key.** With `/a` down or refusing, `/a/b` holding `a.md` and `b.md`, and `/a/b/c` silent, `/a/b/c` is lost at limits 1 and 2 by both verbs, and shown whole and at 50. On `dev` it is never lost.

Over the random tables 64 of 6,000 drains lost a row, and 4 lost a record with it. Consequence if built: an agent that pages a listing while one mount is down is not shown a live mount, with no record that says so. That is new, and it breaks "Every drain gives the rows and versions of the unpaged listing". The design should judge from what the storage gave before the drop, and count the key as a row already given. EXECUTED with both changes in the scratch copy: none of the 6,000 drains lost, added or repeated a row or lost a record, no hidden name was told, `tree` and `glob` agreed on all 1,500 tables, and every case above was whole. Both are needed. With the key and a file at a road counted, but not the stored directory beneath a mount, 4 of 1,600 drains still lost a row (EXECUTED). Without the key the second way above stays open (INFERRED). Fix text, in place of the second paragraph of decision 9:

> A point is **told** when a mount at or beneath it gave at least one row. A row counts as the storage gave it, before decision 2 drops any, but a row at the mount's own root does not count, and neither does one that `called` hides beneath a deeper mount. So the stored directory beneath a deeper mount counts, and so does a file that replaced a road. The caller can list a mount that gives such a row, so showing the points above it tells nothing that `ls` of that mount does not. Without the rule, `tree` lists a file whose directories are missing. In `tree`, a mount's own `tree` answer says whether it gave a row. In `glob`, its `glob` answer does, and `globbed` notes it before it drops anything.
>
> **On a page, each point at or above the key is told too.** A storage gives only the rows after the key, so the rows that told a point on an earlier page are not in hand. The key stands for them: rows are in path order, so a point still to come beneath a told directory shares that directory with the key. A key that the caller made up tells only the names the caller typed. A mount named so is still judged by its own answer. Without these two rules a drain at `limit=1` over a dead mount loses the live mounts beneath it.
>
> The walk stops at a told point, so a mount that gave no row still shows when the mount that holds it succeeded and is told. `ls` of that holder shows it to the same caller.

In decision 14 the first bullet becomes: "`listed`, `tree` and `shown` take `bare: bool = False`, which leaves the heads out, and `after: Path | None = None`, the key of the page, for decision 9. The kernel passes both for `ls`, `tree` and `glob` when the call has a cursor. The key is read at its live path. `disclosed` is given the same told points, so a record on a page is kept as on the whole listing." In decision 11, "when its mount is told by a row" becomes "when its mount is told (decision 9)". Tests, in `tests/base/test_listing_cursor.py`: `test_a_drain_past_a_failed_mount_loses_no_point_beneath_it` (`tree` and `glob`; limits 1 and 2; the failed mount down and refusing; a live store with a mount beneath it whose stored directory is its first row; a silent mount after the holder's last row; a file at a road as the first row; the rows and records of the whole listing), for decisions 9 and 14.

**L9 (new, Low). A page asks its mounted roots outside the hop** (decisions 12 and 15). `_dispatch_read` gives its hop back before the verb awaits `served`, so `heading` runs with the full budget. EXECUTED: at `hop_budget=1`, with a mount that wraps a kernel, `ls("/")` shows a bare row and `budget_exhausted`, and `ls("/", limit=50)` enters the wrapped kernel and shows its version. On `dev` both show the bare row. No loop can go on for ever, since each kernel above keeps its own hop while it is inside one. Fix text, at the end of the first paragraph of decision 15: "The callable that the kernel hands over takes one hop round `headed` and gives it back, by `_enter_hop` and `_exit_hop`, since the listing has given back its own by then. It is granted whenever the listing's was, so a page and a whole listing pass through the same number of kernels." Fix text, for Tests: `test_a_verb_gives_its_hop_back` gains "`ls` and `tree` with `limit` at `hop_budget=1` over a storage that wraps a kernel answer as without it".

**L10 (new, Low; the amendment made it). `failed` holds mounts whose failure is recovered** (decisions 14 and 15). EXECUTED: `/a` holds a mount, its `tree` and `glob` say `not_found` at its root, and its `stat` says that it is down. The whole listing carries the warning of the `stat`, and no page does, because the cursor put `/a` in `failed`. On `dev` the page of `tree` carries it. Fix text, in decision 15, in place of "and `failed`, the mounts whose page call failed": "and `failed`, the failed answer of each mount whose page call failed, by the mount's path. `headed` first leaves out each one that decision 9 recovers, since the whole listing does not count it as failed." `failed` in the signature of `headed` is that mapping, and "a set of mounts" in the first sentence of decision 15 becomes "a mapping of mounts to their failed answers". `test_a_page_gives_the_records_of_the_whole_listing` gains the case.

**Notes.** The sentence for the plan's row of part 7 is handed back and is not in [the plan](../plan.md) yet: its line on part 7 still says, with no exception for a page, that the deeper `tree` is asked only after the root has answered. `stat` of a guessed mount point whose storage says `not_found` now answers a directory (decision 3). That tells no more than `dev`, where the error's source and `locate` already name the mount. The random tables used doubles that do not page themselves, and the real stores did, so both roads of the cursor were seen.

Not reached: a storage over a wire, cancellation of a page while its heads wait, and Postgres.

## Verdict

Not yet: H1, and M1 to M5. On the uncommitted draft over `0b0dbfda`, 2026-12-25.

2026-12-25, round 2, re-read on the amended draft over `0b0dbfda`: Not yet: H2. H1, M1 to M5 and L1 to L8 are closed, and L9 and L10 are write-ins. The fix text of H2 closes it as it stands, with its probe saved.
