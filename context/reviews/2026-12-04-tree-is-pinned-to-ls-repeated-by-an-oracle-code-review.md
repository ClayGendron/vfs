# Code review of The derived verbs are pinned to their definitions by oracles

The reviewer is an agent (Claude, model `claude-opus-5-5`), a fresh sub-agent of the author's session; not the author: it wrote no line of the change, its spec, its tests or its commit messages, and it was given the range and the spec, not the author's summary. The spec is [the derived-verbs spec](../../agents/2026-11-25-the-derived-verbs-are-pinned-to-their-definitions-by-oracles/spec.md), with [its spec review](../../agents/2026-11-25-the-derived-verbs-are-pinned-to-their-definitions-by-oracles/reviews/2026-12-04-spec-review.md) beside it. The range is `bd9bc4d1..f465f15f`, 2 commits (`git log --oneline bd9bc4d1..f465f15f | wc -l` is 2), on branch `the-derived-verbs-are-pinned-to-their-definitions-by-oracles` in a worktree, and the tree was clean at `f465f15f`. `scripts/ci.sh` was not run, by the brief; the pull request's CI is the gate for it. Re-ran: the 63 new conformance cases on the memory, SQLite-file and Postgres 19 legs plus `tests/storage/database/test_rights.py::test_tree_lists_what_ls_repeated_lists_in_every_world`, 64 passed (EXECUTED); `tests/test_oracles.py`, passed; `tests/lint`, 46 passed; `ruff check`, `ruff format --check` and `ty check` over the five touched test files, all at zero. Note that the brief's selector `-k Derived` selects six unrelated tests, since pytest does not match a mixin's name; the new tests are selected by their own names. Method: one reviewer, lenses in order, then the Security lens; eighteen mutations of `src/vfs/storage/backends/database/listings.py` and two temporary edits of the fixed world, each applied to a copy backed up under the session scratchpad, restored with `cp` and checked with `cmp`, with `git status` clean after each. Box: 30 minutes, overrun by about a quarter for the Postgres probe of M1; every lens finished. EXECUTED means I ran it; READ means I read the file cited; INFERRED means my reasoning.

## Scope

`840fd68b` spec: the derived-verbs spec is reviewed, trued to dev and cut to its tree landing

`f465f15f` tests: tree is pinned to ls repeated by an oracle on every engine leg

The diff touches `tests/support/oracles/derived.py` (new, 113 lines), `tests/support/derived_contract.py` (new, 194 lines), `tests/storage/test_conformance.py` (+4 −3), `tests/storage/database/test_rights.py` (+61 −2), `tests/support/oracles/__init__.py` (+3 −1), the spec and its spec review under `agents/`. Nothing under `src/` changed: `git diff --stat bd9bc4d1..f465f15f -- src/` is empty (EXECUTED). No drift.

## Acceptance criteria against evidence

"`tree` of a path, asked whole or drained a page at a time, returns the same rows in the same order as `ls` of that path and of every directory beneath it … every field, the populated mask and the `vid`": met on the worlds drawn, EXECUTED, `DerivedContract::test_tree_equals_ls_repeated[*]` on three legs; not met on a world the fixed world does not draw (M1).

"One difference stands on `dev` and is pinned as it is": not met as stated; a second difference exists (M1). The bound difference itself is pinned, EXECUTED, `test_tree_under_a_depth_bound_omits_a_road_that_leads_past_it`, killed by the mutation that adds the road.

Decision 1, the oracle in `tests/support/oracles/derived.py`, composing the seam and importing nothing of `vfs.native`: met, EXECUTED, `tests/test_oracles.py::test_oracles_import_nothing_from_the_seam` iterates every module of the package (READ, `tests/test_oracles.py:12-18`).

Decision 2, the oracle is `ls` repeated, drained, sorted by `str(path)`: met, READ, `derived.py:35-68`; it calls only `storage.ls` and shares no code with `tree_rows`.

Decision 3, rows compared whole by `model_dump`, refusals by `(kind, path)`, at `limit=None` and `limit=1`: met, READ and EXECUTED by the mask mutations.

Decision 4, the fixed world and the mixin in three classes: met, READ, `derived_contract.py:40-68`, `test_conformance.py:67,104,184`; the world's tombstones carry no grant, so they never reach a road (M1, L1).

Decision 5, the seeded test, `slow`, 48 counted comparisons, `assert dropped > 0`: met, READ `test_rights.py:170-200`, EXECUTED passing.

Decision 6, the exact rule, and the rule a no-op at `max_depth=None`: met, READ `derived.py:99-113`, `derived_contract.py:118-119`, `test_rights.py:193`; the rule was attacked in the Adversarial lens and hides no wrong `tree`.

Decision 7, no code under `src/`: met, EXECUTED.

Decision 8, each test seen failing by a mutation: met, EXECUTED by eighteen storage-side mutations of this review's own (16 killed, 2 survive the new tests, L1); the builder's own mutations of the oracle were not repeated.

Tests rows: `test_tree_of_a_file_equals_ls_of_it` (3 cases), `test_tree_refusals_equal_ls_refusals` (3 cases), `test_tree_with_columns_equals_ls_repeated_with_columns` (2 cases): present and passing on three legs, EXECUTED; each killed by its own mutation (`mask_leak_file`, `columns_ignored`).

## Findings, most severe first

M1 (Contract, breach; Adversarial) A second difference between `tree` and `ls` repeated stands on `dev`, and the change states there is one, `tests/support/oracles/derived.py:11` and the spec's Not checked line 117. Defect: a grant whose root names a since-deleted row puts the row's ancestors on `ls`'s road, because `Visibility.road` takes every grant root found by `rows_by_path`, tombstones included (READ, `src/vfs/storage/backends/database/rights.py:633-634`, `:673-679`, against its own docstring "Live rows lead the way"), while `tree` draws a road only above a row it returns. Reproduction, EXECUTED on the memory leg and on Postgres 19: write `/r/a/x.txt` and `/r/a-b/y.txt`, posture `none` at `/`, grant `ada` `read` on both files, delete `/r/a/x.txt`; `tree /r` for `ada` is `['/r/a-b', '/r/a-b/y.txt']`, the oracle is `['/r/a', '/r/a-b', '/r/a-b/y.txt']`, and `ls /r/a` answers success. `test_tree_equals_ls_repeated[bob-all-*]` would go red on such a world, and under a depth bound `without_roads_past_the_bound` drops the phantom road silently, so the rule's name understates what it absorbs. The fixed world advertises "tombstones inside the range" but gives `bob` no grant on them, and the random worlds of seeds 1 to 40 never draw it (EXECUTED). Closes by either: a named world row (a grant on a since-deleted file) with the difference stated beside decision 6 and pinned by its own test, or the docstring's and spec's "one difference" narrowed to worlds where no grant names a tombstone plus a new spec under `agents/` for `ls`'s road through a tombstoned grant root; in both, the claim at `derived.py:11` matches what was found.

L1 (Tests, gap) The new tests never reach the two road-finding steps of a tree page, `tests/support/derived_contract.py:40-42`. Mutations `no_doors_page` (no prefix of the key asked as a road, `listings.py` `_TreePage.read`) and `roads_wide_page` (every candidate door kept as a road without reading beneath it, `_roads_among`) pass all 64 new cases; both are killed by `CursorContract` (`test_a_road_whose_first_child_sorts_after_the_key_shows_on_its_own_page`, `test_a_paged_tree_shows_no_road_the_whole_tree_does_not`), so the product is pinned, but the referee is not on the case the spec calls the hardest. Fix text: add `"/t/h.1", "/t/h.2"` to `TEXT_FILES` and to `BOB_LISTS`; with that world `no_doors_page` turns `test_tree_equals_ls_repeated[bob-all-paged]` and `[bob-depth2-paged]` red (EXECUTED, SQLite leg); `roads_wide_page` needs the tombstoned grant of M1.

L2 (Tests, decay) Each drain loop trusts the storage's cursor to advance, `tests/support/oracles/derived.py:84`, `tests/support/derived_contract.py:82`, `tests/storage/database/test_rights.py:765`; a storage whose `next_after` repeats a key hangs the test until pytest-timeout's 600 seconds instead of failing. Fix text: in each loop, `assert after is None or page.next_after is None or page.next_after > after` before taking the next key.

L3 (Ownership, duplication) Four page-drain helpers now exist for one idea: `cursor_contract.drain` (`tests/support/cursor_contract.py:74`), `derived.drained_ls`, `derived_contract._tree` and `test_rights._drained_tree`, the last without the per-page `success` and `len <= limit` checks of `_tree`. Fix text: `_drained_tree` calls `derived_contract._tree`'s shape, or the drains move to one helper when unit 179-1 splits the contracts.

## Lenses

### Contract

Read the spec's decisions 1 to 9 and Tests, the commit messages of both commits, the docstrings of `derived.py`, `derived_contract.py` and the seeded test, and `tree_rows`, `ls_rows`, `_TreePage` and `Visibility.road` at the tip. The commit message's claims ("defines tree as ls of the path and of every directory beneath it, drained and sorted by path", "the one road past a depth bound stated as an exact rule", "whole and paged", "a seeded test … over random grant worlds") match the code; "the one road" is the claim M1 breaks. Ledger: decisions 1 to 8 checked against the code, clean except M1; the oracle's code-point sort equals UTF-8 byte order, the binary collation (INFERRED, true of UTF-8 and checked by the `é` row on Postgres, EXECUTED); the oracle's file case and refusal case match `ls`; the oracle takes no `max_depth` below 1 and nothing exercises it, as the spec says. Not reached: Postgres 15 to 18.

### Scale

Tests only; no statement, loop or structure under `src/`. The oracle's cost profile, one `ls` per directory, is stated in its spec and the oracle ships nowhere. Test cost, EXECUTED serially on the loaded machine: the 21 cases a leg take about 5 s of call time on SQLite, 10 s on Postgres and 5 s on the memory leg (in the `slow` tier), and the seeded test about 5 s, marked `slow`. Nothing asserts on elapsed time. Ledger: clean; no finding.

### Tests

Mutations of `src/vfs/storage/backends/database/listings.py`, which serves the memory, SQLite and Postgres legs alike (`InMemoryStorage` is `SQLiteStorage`), each run against the 63 conformance cases and the seeded test, EXECUTED. Killed: a road past the bound added to the whole tree (`road_past_bound_whole`, 7 red, the named depth test and `bob-depth1-whole` on each leg plus the seeded test), the whole tree's sort reversed under a view and with none, the last page dropped with and without a view, a cursor that skips a directory's subtree (`next_after` = key + `"0"`) with and without a view, a list-only row given its full mask on the whole tree, on a page and on a file target, `max_depth` one deeper and one shallower, `columns` ignored, a tombstoned row leaking into the subtree, a hidden file answered instead of refused, and a duplicated road row. Survived the new tests: `no_doors_page` and `roads_wide_page` (L1), both killed by `CursorContract`. The seeded test counts its comparisons (`assert compared == 48`) and asserts the rule fired (`assert dropped > 0`), so it cannot go vacuously green; the parity test asserts the rule is a no-op at `max_depth=None`. The oracle is independent of the push-down: it calls only `ls`; a defect in code `ls` and `tree` share (`observe_for`, `road_observation`, `screen`) would move both and is by construction not this oracle's to catch. Ledger: every test row of the spec exists and goes red under at least one mutation; gaps L1 and L2.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; allowlist unchanged.

The oracle lives with the other oracles, the mixin beside `CursorContract` and `VidContract`, the seeded test beside the other random-world tests whose `_replay` and `_authority` it reuses. `_held` in the mixin restates bob's grants by hand where the seeded test reads the grants oracle; on a fixed world of four grants that is proportionate. Ledger: placement clean; duplication L3.

### Adversarial

Attack on `without_roads_past_the_bound`: it removes rows from the expected side only, so a `tree` that adds a row fails, and a `tree` that drops a row fails unless the rule drops the same row; the rule drops exactly the directories the caller does not hold with no held row beneath them in the oracle's answer, which is the set of roads `tree` cannot draw under its bounded select. A wrong `tree` passes only if `held` is wrong; `held` for the seeded test is the grants oracle's `set_rank`, and for the fixed world a prefix test that does not match `/t/a-x` against `/t/a` (READ). No world was found where a wrong `tree` passes because of the rule (EXECUTED: `road_past_bound_whole` red). The attack instead found that the rule also absorbs `ls`'s phantom road through a tombstoned grant under a bound, while the unbounded case goes red: M1. Ledger: rule exact against `tree` on every world tried; M1 found.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundary: access control on the read path, a named caller (lower trust) asking `tree` and `ls`, the control being the visibility view and the bare projection, the sink the rows and masks returned. Blocks read: Access control; Feature abuse and data leakage. Records: the change adds tests and no production path, `rejected` as a new exposure; the mask-leak mutations on the whole, paged and file paths are caught on every leg, so the change strengthens the leak pin. `confirmed`, informational, pre-existing: `ls` names the directories above a grant root after the row is deleted (M1), which tells a caller a directory still exists on a path it was once granted; the caller already knew the path from its grant, so the damage is informational and the record rides on M1.

## Standards checks

Tests first: not reproduced; the push-down predates the change, so its red is the mutation table of the Tests lens, which covers decision 8's reversed sort and dropped rows and adds a road past the bound, cursor, mask, depth, column, tombstone and refusal mutations.

The constitution: not read for this review; the diff composes `ls` and `tree` only in tests and changes no primitive.

The production posture: no statement under `src/`; the tests run on both engines; no scale cap; no numpy.

The patterns standard: the contract-mixin pattern of `CursorContract` and `VidContract` is followed; the counted-comparison pattern of the seeded test matches `test_glob_names_exactly_the_visible_rows_and_their_road`.

Tooling: `ruff check`, `ruff format --check`, `ty` at zero over the touched files (EXECUTED); no `assert` in `src/`; imports at the top; comments at most two lines; no spec, ADR or story number in code or docstrings.

## Disposition

M1: fixed in `d7ad7fa2`, both closing options. The fixed world gains `/t/d/x.txt`, granted `read` to `bob` and then deleted, and `/t/d.1`, listed; with no rule for it, `test_tree_equals_ls_repeated[bob-all-whole]`, `[bob-all-paged]`, the depth test and the columns test went red on the SQLite leg (EXECUTED). The oracle states it as a second rule, `without_roads_through_deleted_grants(rows, held, roots)`, which drops a directory the caller does not hold, with no held row beneath it, only when every grant root it holds beneath it is a deleted row; it is applied before the depth rule, which is narrowed to drop a road only when it or a row beneath it sits at the bound, so it no longer absorbs a road inside the bound. `test_ls_draws_a_road_through_a_grant_on_a_deleted_row_and_tree_does_not`, whole and paged, pins it: `ls /t` lists `/t/d` bare, `ls /t/d` is an empty success, `tree /t` holds no `/t/d`, the rule drops exactly `/t/d`, and with the grant marked live it drops nothing. The docstring of `tests/support/oracles/derived.py` and the spec (outcome, decision 6, new decision 10, choice 6, Tests, Scope) name two differences. The seeded worlds do not draw the case: the generator never deletes a granted row on the seeds tried, and supplying the roots of a subject set would need the grants oracle to state a set's listing roots, so the seeded test is left as it is and the spec says so. The defect is the draft `agents/2026-12-04-ls-draws-no-road-through-a-grant-on-a-deleted-row/spec.md`. Mutations of the oracle, each red: the second rule removed (8 cases), the second rule made to ignore the roots (3), the depth rule widened to every road with nothing held (the depth test, which now asserts the depth rule alone keeps `/t/d` at depth 2) (EXECUTED, SQLite leg).

L1: fixed in `d7ad7fa2`: `/t/h.1` and `/t/h.2` are in `TEXT_FILES` and `BOB_LISTS`. `no_doors_page` now turns `test_tree_equals_ls_repeated[bob-all-paged]` and `[bob-depth2-paged]` red, and `roads_wide_page` turns five cases red: `[bob-all-paged]`, `[bob-depth1-paged]`, `[bob-depth2-paged]`, the depth test and the deleted-grant test's paged case (EXECUTED, SQLite leg, each mutation restored with `cp` and checked with `cmp`).

L2: fixed in `d7ad7fa2`: the one drain asserts that each page holds at most its limit and that each key moves past the one before; `tests/test_oracles.py::test_a_drain_refuses_a_page_over_its_limit_or_a_key_that_does_not_advance` pins both, and removing either check turns its case red in under three seconds (EXECUTED).

L3: fixed in `d7ad7fa2`: `tests.support.oracles.derived.drain` is the one helper; the oracle's `ls` drain, the contract's `_tree` and the seeded test's `_drained_tree` call it and add only their own success assertion. `cursor_contract.drain` is left as it is: it records each page's statements, so its callers are not a one-line change.

Reviewer's confirmation on `b0987a43`: M1 confirmed, EXECUTED: the fixed world draws `/t/d` and `test_ls_draws_a_road_through_a_grant_on_a_deleted_row_and_tree_does_not` pins it whole and paged on three legs; a `tree` that keeps the phantom `/t/d` turns 6 cases a leg red; on a world with a deleted and a live grant under one directory (`/r/a/x.txt` deleted, `/r/a/y.txt` live, and a deeper pair under `/r/b/c`) the two rules match `tree` at every `max_depth` of none, 1, 2 and 3, whole and paged, and a `tree` that drops any road the rules keep fails; `derived.py` and the spec now name two differences, and the draft `agents/2026-12-04-ls-draws-no-road-through-a-grant-on-a-deleted-row/spec.md` matches `rights.py` at this head (READ: `road` at `:615`, the roots loop at `:632-633`, `_existing_roots` at `:673-679`, `seen_kinds` calling `road` at `:655`). L1 confirmed, EXECUTED: `no_doors_page` turns 2 SQLite cases red and `roads_wide_page` 5. L2 confirmed, EXECUTED: deleting either assertion of `derived.drain` turns `tests/test_oracles.py` red. L3 confirmed, READ: the oracle's `ls` drain, `_tree` and `_drained_tree` all call `derived.drain`; `cursor_contract.drain` stays, for the reason given.

## Verdict

Does not land yet: M1, the second difference between `tree` and `ls` repeated (a grant on a since-deleted row puts its ancestors on `ls`'s road), which closes when the world draws it and it is stated and pinned beside decision 6, or when the "one difference" claim is narrowed and a spec for `ls`'s road is written under `agents/`.

2026-12-04, re-read on b0987a43: Lands: M1 is closed by a second named rule and a pinned test that both go red on a wrong `tree`, L1 to L3 are fixed and confirmed by execution, nothing under `src/` changed, and the 70 cases by name pass on the memory, SQLite-file and Postgres 19 legs.
