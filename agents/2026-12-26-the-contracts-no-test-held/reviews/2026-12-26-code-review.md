# Code review of the contracts no test held

A fresh sub-agent of the author's session, not the author, reviewed the change against [the spec](../spec.md), which had no spec review. The range is `97974fc51..1e50f5020`, six commits; the first five were the brief's range and the sixth arrived during the review, and both were read. The tree was clean at the tip. Re-run: every fault patch under [spikes/01](../spikes/01/) in place, with each source file restored from a copy and `git diff --stat -- src crates` empty after each; the twelve touched test files on SQLite, 1,329 passed in 435 s with two workers on a machine shared with two builds, at `f695958fa`; `ruff check`, `ruff format --check` and `ty check` over `src/` and `tests/` at zero; `tests/lint`, passed. `scripts/ci.sh`, the whole suite and every Postgres leg were not run here: CI is their run. Second faults ran in copies of the tree outside the checkout. The method is one reviewer, lenses in order. The box is 60 minutes and all five lenses and the Security lens were finished inside it. EXECUTED means it was run; READ means the cited file was read; INFERRED means reasoning alone.

## Scope

- `998970070` Hold a caller's rights in traversal, in the scoped visible set and in two resolutions
- `2573741e9` Hold the closed cli endpoint, noclobber's create and the first listing's wait
- `155614921` Hold every argument of the synchronous faces and their paging
- `5a1dc09a7` Hold first touch's isolation level, the lost psycopg connection, the parent bump and a restore's names
- `f695958fa` Record the contracts no test held, with each fault and its test
- `1e50f5020` Hold each provisioning pass of first touch to the declared level

The diff outside `agents/` is 13 files: twelve test files and the mutant ledger. No file under `src/` or `crates/` changes.

## Acceptance criteria against evidence

The spec lists numbered gaps in place of criteria. Each fault was replayed against its test. "Red" gives the assertion that failed; every red is for the reason the docstring gives, and every test was green once the source was restored.

- Item 1, `test_noclobber_keeps_a_file_that_arrives_after_the_line_looked`: met, EXECUTED. Fault `G1-create-new`: red, `st=0` where `st=1`.
- Item 2, `test_a_scope_narrows_every_branch_beside_a_hole`: met, EXECUTED. Fault `G2-holed-arm-unscoped`: red on both dialects, the two arms inside the hole listed without the scope.
- Item 3, `test_a_partial_callers_walk_and_meeting_agree_with_the_oracles`: met, EXECUTED. Fault `G3-seed-road`: red on all four seeds, hidden seeds `/a/b` in the answer. `G3-hop-road`: red on all four. `G3-partial-owner`: red on two of four, a node missing. `G3-spans-dropped-with-owners`: red on all four.
- Item 4, `test_tools_verbs_selection_closes_the_cli_endpoint`: met, EXECUTED. Fault `G4-call`: red where the call was to raise. Fault `G4-list`: red at the empty listing.
- Item 5, `test_beside_a_held_writer_the_first_listing_waits_the_shipped_bound_and_no_other_read_waits`: met, EXECUTED. Fault `G5-bound`: red on both cases, `[600.0]` where `[1.0]`. Fault `G5-read-waits`: red on both, a wait recorded for the plain read.
- Item 6, `TestFirstTouch::test_first_touch_runs_at_the_level_the_profile_declares`: met on SQLite, EXECUTED, at both forms of its assertion. Fault `G6-no-pin`: red, `SERIALIZABLE` where `READ UNCOMMITTED`. The Postgres leg failed at `f695958fa` and is judged under Tests.
- Item 7, `test_a_budget_too_tight_for_the_folded_statements_resolves_by_the_separate_ones`: met, EXECUTED. Fault `G7-walked-closure`: red, the three groups' roots gone at every rung.
- Item 7, `test_a_deleted_share_stops_being_a_road_and_a_sealed_tmp_stays_out_of_every_listing`: met for its fault and not for its title, M1. Fault `G7-folder-drops-shares`: red, the shares missing from the session's listing.
- Item 8, the two tests in `tests/test_sync.py`: met, EXECUTED. Faults `G8-sync`, `G8-sync-session` and `G8-async-session`: red, `grep(word_regexp)` named each time, and `tree(after)` with the second.
- Item 9, `test_the_synchronous_faces_page_a_listing_by_its_key`: met, EXECUTED. Fault `G9-ls-after`: red for `ls`, the first page repeated. The `tree` half of `G8-sync-session`: red for `tree`.
- Item 10, the two psycopg legs of `tests/storage/database/test_commits.py`: met. EXECUTED by CI: the psycopg job at `f695958fa` passed, 1,156 passed and 11 skipped, and both nodes carry its marker. No fault was planted, as the spec says.
- Item 11, `test_the_values_arm_bumps_no_parent_deleted_mid_batch`: met on the statement's text alone, EXECUTED, L3. Fault `G11-bump-live`: red, the liveness test gone from the `WHERE`.
- Item 12, `test_a_restore_to_a_new_path_moves_the_directory_names_its_rows_are_found_by`: met, EXECUTED. Fault `G11-restore-names`: red, `{'d'}` where `{'e'}`.

The claim that each fault was unseen before was checked too. EXECUTED: under T66 to T70 and T76 to T78 the row's scope, less the new test, is green (372, 454, 454, 89, 69, 79, 39 and 134 passed); under T71 and T72 the old `test_rights.py` is green (115 passed each); under T73 to T75 no test failed that does not also fail in the unmutated copy, where three nodes read documentation files the copy lacks. T64's and T65's scopes were not replayed without the new test.

## Findings, most severe first

1. **M1. The sealed `/tmp` half of an edited rights test cannot go red** (Tests, `medium`, survived mutant), `tests/storage/database/test_rights.py:3267`. The title says a sealed `/tmp` stays out of every listing, the docstring says the test guards "`/tmp` shown", and the spec's item 7 says it now asserts what its title says. EXECUTED: with `resolution = resolution.sealed_at(TMP_ROOT)` made `pass` in `_sealed_resolution`, `src/vfs/storage/backends/database/rights.py`, the test passes. The seeded mount gives everyone nothing at `/` and the caller no grant beneath `/tmp`, so `/tmp` is hidden with the seal or without it. Refutation tried: the seal itself is held, since the same mutant turns red `test_a_cached_resolution_is_sealed_and_joins_without_a_statement` and one node each of `test_roads.py` and `test_grants_read.py`, so no contract is left loose; the claim about this test is what is false. Closes with one statement before the first listing: `assert (await storage.set_posture(path=Path("/tmp"), posture="read", authority=SYSTEM)).success is True`. EXECUTED in a copy: with it the test is green on the clean source and red with the seal dropped, `['/tmp', '/users']` where `['/users']`.
2. **L1. The held-writer test carries a hidden clock** (Tests, `low`), `tests/base/test_bin_entries.py:363`. The one-second bound is read off the wait and never timed. But the start waits on the rival through SQLite's shipped five-second `busy_timeout` and its retries, and the test asserts that the start is still running. EXECUTED: a pause before `assert len(fs._tools_running) == 1` passes at 2, 4, 6, 8 and 12 s and fails at 30 s, `assert 0 == 1`, with the tools logged as not stored. The body takes 0.3 s, so the margin is wide and 50 runs passed. Fix: `_waits_out_every_lock(storage)` from `tests/support/database_helpers.py` straight after the storage is built, which is what that helper is for. EXECUTED: with it a 35 s pause passes.
3. **L2. The same test's title says more than it stages** (Tests, `low`). "No other read waits" is shown for `ls`, `grep` and a plain `read` alone; `tree`, `glob`, `stat` and `search` are not called. Fix: end the name in `and_a_plain_read_never_waits`, or add the other verbs to `reads`.
4. **L3. The parent bump is held by its text** (Tests, `low`), `tests/storage/database/test_coherence.py:535`. The test looks for `vfs_entries.deleted_at IS NULL` after `WHERE` in the compiled statement, so a correct rewrite, a join to a live subquery say, turns it red, and no row is judged. The spec says so, and the test beside it does the same. Fix: a node on `ENGINE_LEGS` that runs `_bump_by_values` over one live and one deleted parent and expects `StaleSnapshot`, keeping this one for the SQLite run.
5. **L4. Two more tests hold the way as well as the answer** (Tests, `low`). `tests/base/test_bin_entries.py:363` spies on `asyncio.wait`, so a start awaited through `asyncio.wait_for` and `shield`, with the same bound and the same answers, turns it red (EXECUTED: `[]` where `[1.0]`); the file's older tests spy the same way. `tests/storage/database/test_rights.py`, in the budget test, asserts which tables a statement names, which is what its title promises. Accepted as they stand; fix text for the first docstring: "The wait is read where the source calls `asyncio.wait`; a start awaited another way moves this spy with it."
6. **L5. The spec's closing sections are out of date** (Contract, `decay`), `agents/2026-12-26-the-contracts-no-test-held/spec.md`. "No Postgres leg ran" was true when written. Fix text for "Not checked": "The Postgres legs ran first on the pull request. The first-touch leg failed there, since a mount whose schema must be made takes two provisioning passes; the test now holds each pass to the level." The claim that item 2's fault shows no caller a row it may not see is labelled READ and may be labelled EXECUTED, by the probe under Security.

## Lenses

### Contract

Each docstring, commit message, ledger row and spec line was read against the code it names. EXECUTED: the spec's counts and faults hold as written but for M1 and L5. Fifteen ledger rows, T64 to T78, follow T63 in the table's six columns; each target file and quoted anchor exists, each recorded killer exists, and each was seen to kill its mutant. T74 holds two mutations in one row, each with its own killer named, as earlier rows do. The commit message of `1e50f5020` is right about the cause: READ, `_verify_or_provision` in `src/vfs/storage/backends/database/engine.py` runs a pass, leaves it for the schema step, and runs a second.

Close-out: checked and clean, the ledger form, the anchors, the docstrings of all fifteen new or edited tests. Not reached: the figure of 1,556 other shell tests.

### Scale

The change ships no statement. The cost of the tests was measured, alone and in one process: `test_noclobber_keeps_a_file_that_arrives_after_the_line_looked` 5.8 s when it is the first test of a process to run the shell, which is the shell's own start and is shared by every test after it, and out of the 60 slowest nodes (under 2 s) in the run of the touched files; every other new test 0.43 s or less, the four traversal worlds 1.2 s together. None needs the `slow` marker.

Close-out: clean. Not reached: the seconds of the Postgres legs.

### Tests

**Second faults, for the permission tests.** EXECUTED, each in a copy of the tree. Traversal, twelve faults, all red: a hidden file given as a seed is answered; a seed, and a node reached, shown whole to a caller who only lists it; an edge measured when one end is read; `reads` answering at `list`; the hop neither filtered nor judged for files; the road computed at `read`; the road's owner source, its everyone source and its use in a hop dropped, each alone; an owner arm that ignores where it reaches; the meeting's record counting one seed more. Scoped set, three faults, all red: the scope dropped from everyone's branch, from an owner's, and from an owner's inside the hole. A hole ignored by everyone's branch passes this test and is killed by the test above it. The scope dropped from `visible_entries_through`, the statement Postgres is sent for a caller of many grants, passes every SQLite node of T65's scope; READ, `test_grants_read.py:159` and `:226` compare its rows under each scope on the Postgres leg, so it is held there and nowhere else.

**The two rights tests.** Budget test, red: a caller's groups cut short, the grants of the groups dropped, every grant raised to `read_write`. A stamp read for the first principal alone passes this test and its whole scope; it costs a cache miss and serves no wrong right, so it is not a finding. Deleted-share test, red: a road kept for a root that is no longer stored. Passing: the seal dropped, M1; the spans before the folder dropped, and the folder widened to the user's whole `/tmp/<user>`, both killed by other nodes of `test_rights.py`.

**What the edits changed.** No assertion was weakened. Five membership tests became equalities and ten bare `success` checks became exact answers. One shape was replaced: `/.vfs/trash/*`, asked only for success before, is now `/.vfs/trash/users/u0001/*` with its exact answer.

**The first-touch assertion, as amended.** `found == [level]` became `found` not empty and `set(found) == {level}`. EXECUTED: the planted fault is still red. With a second pass added on SQLite, as a server engine takes, two passes at the level are green, the first at the wrong level is red, the second at the wrong level is red, and a first touch that reaches no serialization point is red. What the exact count caught and this does not is one pass of two that skips the serialization point, or a pass too many; neither is this test's contract, which is the level.

**The held writer.** EXECUTED: the rival does hold it, since with `BEGIN` in place of `BEGIN IMMEDIATE` the `ls` case is red. Three more faults are red: the note that a start was waited out dropped, a wait of nothing, and seconds sent as milliseconds.

**Flakiness.** EXECUTED, a process a run: the noclobber, held-writer and connection-ended tests 50 of 50; every other new or edited test 20 of 20; the amended first-touch test 20 of 20 at `1e50f5020`.

**Postgres, by CI.** At `f695958fa`, Postgres 16 and 17 each gave 1 failed and 1,744 passed, the failure being the first-touch test, two readings of `SERIALIZABLE` where one was asked for; the noclobber, traversal and connection legs passed on both, and the psycopg job passed whole. The push of `1e50f5020` ended the rest of that run. At `1e50f5020`, read last at 03:00 UTC: Postgres 16, 17 and 18, psycopg on Postgres 19, and Python 3.12 and 3.13 passed, 1,745 on each of Postgres 16 and 17 and 1,156 on psycopg; Postgres 15, Postgres 19 on asyncpg, and Python 3.11, 3.14 and 3.15 were still running, and nothing had failed.

Close-out: every new and edited test was read, faulted and looped. Not reached: any fault on a Postgres leg.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; allowlist unchanged.

The new helpers sit beside their only users. `_write_world` and `_caller` in `tests/storage/database/test_traverse.py` are near copies of `_replay` and `_authority` in `test_rights.py`, which build their own in-memory storage; the copy takes a storage and edges, so it is not a finding.

Close-out: clean.

### Adversarial

The attack was on the tests: faults of another shape, a rival that holds nothing, a slow machine, a refactor that keeps behaviour. The first yields M1, the third L1, the fourth L4. A lawful normalising of `globs_not` in the facade kept `tests/test_sync.py` green, so its identity test does not forbid it for a value it leaves alone. An authority dropped from one session verb, and two of `grep`'s arguments swapped, are red.

Close-out: not reached, a run of the new tests under another test order.

## Security

The method is `.claude/skills/security-audit/SKILL.md` in guidance mode, with no run folder.

The diff ships no code, so it moves no trust boundary. One boundary was traced because the spec makes a claim about it: a caller with partial rights, the path it lists or searches, the visible set and the judgement after it, and the rows answered. The blocks read were Access control, and Feature abuse and data leakage.

- `rejected`: a fault in the visible set's holed branch shows a caller a row it may not see. READ: `narrow` is called in `listings.py` alone, where `_subtree` and `_ranged` carry the range on the outer statement and `_shown_by` and `_visible_rows` judge each row by `view.holds`; `search.py` judges each hit in `passes`; the scoped set reaches no other reader. EXECUTED, with a fault far worse than the spec's: `visible_entries` made to answer every row of the mount and `row_visible` made true, over 12 random worlds, before and during a relabel, for five sets of subjects. 1,560 pairs of `ls`, `tree`, `glob`, `grep` and `traverse` answers, and of searches with no hit, were equal, none with a row more; 50 searches over a built index returned 281 rows, the same rows in the same order. The author's claim holds on SQLite.
- `rejected`, with a fact to keep: that worse fault changed the scores in 14 of the 50 searches. `lexical.py:583` counts the visible set's chunks in SQL and judges no row again, so a visible set that is too wide would let hidden files weigh on a caller's scores. The spec's fault cannot do it, since that read passes no scope. The set's rows are held by `test_the_range_join_admits_exactly_what_the_rights_admit`, which has no check behind it either.

## Standards checks

- *Tests first*: the change is tests; every one was seen red under its fault and green without it.
- *The constitution*: no article is touched by a diff that ships no code.
- *The production posture*: both engines are named by the tests that can run on both; no statement, cap or numpy is added.
- *The patterns standard*: "Pins land with their mutant" and "Count operations, never the clock" are kept, but for the timeout under L1; the database is never mocked.
- *Tooling*: `ruff check` and `ruff format --check` at zero, and `ty check`, EXECUTED; imports are at the top and no document is cited in code.

## Disposition

- M1, fixed with the fix text. EXECUTED: with the seal dropped the test is red, `['/tmp', '/users']` where `['/users']`, and green without the fault.
- L1, fixed with the fix text: `_waits_out_every_lock` right after the storage is built.
- L2, fixed by widening. `tree`, `glob`, `search`, `stat` and a second `read` are called after the first listing, and none waits.
- L3, kept, and said in the docstring. EXECUTED: SQLite answers the statement with a syntax error at the named columns of its `VALUES`, so only its text can be seen without a server. No node on the engine legs was added.
- L4, fixed for the held-writer test. It reads the timers the reader's own task sets on the event loop and fires each at once, so it holds the bound and not the call. EXECUTED: green with `asyncio.wait_for` and `shield` in place of `asyncio.wait`; red with the bound at ten minutes, with a plain `read` that waits, and with the note of an outwaited start dropped. A start awaited with no bound at all would hang the test, so a 60-second deadline inside it lets the rival go and fails it; that deadline asserts nothing. The budget test stands, as accepted.
- L5, fixed. The spec's "Not checked" and "As built" say what ran, and the finding on scores is a draft spec of its own.
- L6, from the re-read, fixed with the fix text: the reader's clock stands still, so the delay read off a timer is the bound. EXECUTED: red with a bound of ten minutes, of 1.2 s, of nothing and none at all, and with a plain `read` that waits; green with `wait_for` and `shield`, with a 500 ms stall before the timer is read, and 50 times of 50 in a process each.
- L7, from the re-read, fixed with the fix text: the draft spec states the two probes apart.

## Verdict

Does not land yet: M1, closed by the one `set_posture` line it gives. No product fault was found, every planted fault turns its test red, and the five CI jobs still running at the last reading must be green before the merge.

## Re-read

2026-12-26, `1e50f5020..bf0b8d625`, two commits, read as a fresh diff by the same reviewer. The tree was clean at the tip and no file under `src/` or `crates/` changes. This section was written after `bf0b8d625` and is not in it.

- M1, confirmed closed. EXECUTED in place: with the seal dropped the test is red, `['/tmp', '/users']` where `['/users']`, and green once restored. Its first fault, `G7-folder-drops-shares`, is still red.
- L1, confirmed for the lock's wait. EXECUTED: a 35 s stall before the rival lets go passes, where 30 s failed before. The rewrite brings a smaller clock of its own, L6.
- L2, confirmed. `tree`, `glob`, `search`, `stat` and a second `read` run after the first listing, each with its exact answer, and none waits. Each of the seven is not made the first call; `ls` and `grep` are.
- L3, confirmed. The docstring says why the text alone is read, and `G11-bump-live` is still red.
- L4, confirmed for the held-writer test. EXECUTED: green with `asyncio.wait_for` and `shield`, and with `asyncio.timeout`, in place of `asyncio.wait`. Red with a bound of ten minutes, of 1.2 s and of nothing, with no bound at all (`TimeoutError` from the 60 s guard, a minute a case), with a plain `read` that waits, with the note of an outwaited start dropped, and with a rival that holds nothing. The test ran 50 times of 50 in a process each.
- L5, confirmed.

The rewrite reads no private attribute of the event loop. `call_at`, `time` and `current_task` are public, and the timer reaches `call_at` through `asyncio.wait`, `wait_for` and `timeout` on the standard loop: EXECUTED outside pytest on Python 3.11, 3.12 and 3.13, one reading of 1.0 for each wait. INFERRED for 3.14 and 3.15, which CI runs. A loop written in C, uvloop for one, may take neither the patch nor the path; READ, the repository names no other loop. The 60 s guard asserts nothing, and trips only on a hang or on a body two hundred times slower than the 0.3 s measured.

New findings, neither High nor Medium:

1. **L6. The bound is now a difference of two clock readings** (Tests, `low`), `tests/base/test_bin_entries.py:388`. `round(when - loop.time(), 1)` takes the clock again after asyncio took it, so a stall of 50 ms between the two reads 0.9 and fails a correct source, which is an assertion on elapsed time in small. EXECUTED: a 60 ms stall there is red, `[0.9] == [1.0]`, and 40 ms is green. The largest gap in 20,000 waits was 0.14 ms, so the risk is slight, and no run failed. Fix: hold the reader's clock still. Take `call_at, clock, held = loop.call_at, loop.time, loop.time()`; in `lapse` append `round(when - held, 6)` and set `when = clock()`; and beside the patch of `call_at` add `monkeypatch.setattr(loop, "time", lambda: held if asyncio.current_task() is reader else clock())`. EXECUTED in a copy: a 500 ms stall is green, both equivalent waits are green, and a wait of nothing, a bound of 1.2 s, the dropped note and the idle rival are red.
2. **L7. The draft spec joins two probes into one** (Contract, `decay`), `agents/2026-12-26-a-partial-callers-corpus-count-has-no-second-check/spec.md:23`. The looseness is this review's own, in the Security section. The 1,560 pairs came from 12 random worlds, before and during a relabel. The 50 searches came from a second probe over 10 other worlds, each with a relabel held, for the same five sets of subjects. Fix text for the last sentence of line 23: "A second probe, over 10 random worlds with a relabel held in each, ran 50 searches over a built index, and they returned the same 281 rows in the same order"; and on line 24, "the same probe" becomes "the second probe".

The draft spec otherwise holds. READ: the line ranges of `_visible_corpus` and `_visible_chunks`, the two tests, the two memos and the draft it names are as it says; document frequency is judged row by row and the two corpus figures are not. What was not executed is labelled READ or INFERRED, its "Not checked" is true, the voice is impersonal, each paragraph is one line, and the three choices are stated with their costs and none is taken.

Checked: `ruff check`, `ruff format --check` and `ty check` over `src/` and `tests/` at zero; `tests/lint` passed; the three touched test files, 246 passed. CI on `bf0b8d625`, read at 03:24 UTC: the lint, build, shell and engine jobs passed, and the five Python and six Postgres jobs were running.

2026-12-26, re-read on `bf0b8d625`: Lands. M1 is closed and no High or Medium stands; L6 and L7 carry their fix text. The Python and Postgres jobs still running must be green before the merge.
