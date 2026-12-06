# The destination probe's step count is the same on every run

A short spec, written on 2026-12-06 and not reviewed. It records a counted test that failed once in CI on a change that touches none of the code it measures, and it is not built.

## The outcome wanted

`tests/storage/database/test_authorized.py::TestCost::test_the_destination_probe_seeks_each_piece_and_never_passes_over_the_source` gives the same counts on every run of the same tree, so a red run of it means the probe's plan changed.

## What was seen

The test failed on the `test (3.13)` leg of pull request 111, at commit `f64ac8e8`, with `assert {'copy': 78, 'move': 110} == {'copy': 78, 'move': 78}` at `assert steps["none"][0] == steps["none"][1]`. The same commit passed the test on the 3.11, 3.12 and 3.14 legs of the same run. The commit before it on that branch, `0ad90f7a`, passed the test on all four legs. The change under test renames a verb and touches no file under `src/vfs/storage/backends/database/`.

The failing figure is the first round's `move` probe with no planner statistics: 110 hundreds of virtual-machine steps where the second round, at twice the rows, took 78. The `copy` probe measured just before it, in the same state, took 78 in both rounds. The plan check in the same loop passed for both verbs: 200 seeks of a path index and no scan.

## What is known of the cause

The cause is not shown. Three facts narrow it.

1. The test measures on a second connection to the store's file, beside the backend (`_on_file`, `_plan` and `sqlite_steps` in `tests/support/statements.py` each open their own), and its own comment says the backend's statistics pass may hold the file's writer while it runs.
2. The "none" state is made by `DROP TABLE IF EXISTS sqlite_stat1` on that second connection. The backend's own analysis pass, a background task of `src/vfs/storage/backends/database/engine.py`, can write that table again, and the test does not await `settle_statistics`, the call that file gives a test to wait for a pass in flight, between its 10,000-row write and its measurements. A pass that lands between the `copy` measurement and the `move` measurement would have `move` planned and run with statistics the "none" state is meant to lack.
3. The plan is read by one statement and the steps are counted by another, each on a fresh connection, so the plan that was checked is not provably the plan that was counted.

## What a fix would have to show

- The count for each verb in each state is read from a store no other writer touches between the state being set and the count being taken: the backend's statistics pass is settled and held off, or the measurement runs on a copy of the file.
- The plan checked and the steps counted come from one connection, in one transaction.
- The test still fails when the per-piece form of the probe is replaced by one statement over the source's range, which is what it guards.
- The fix asserts no time and adds no retry: a retry would hide a plan that changes with statistics, which is the thing the test exists to catch.

## Choices it leaves

1. Whether the step count is compared between rounds (as now) or pinned to a bound that grows with the pieces and not with the rows. The comparison between rounds is the stronger pin when the store is quiet.
2. Whether the test awaits `settle_statistics` before each state is set and relies on no pass starting after it, or measures a copy of the file. The first is one line and must show that no later pass can start while the test measures; a copy needs no such proof.

## One line

A counted test of the copy and move destination probe failed once in CI with the code unchanged, most likely because the backend's statistics pass wrote between two measurements; the test should measure a store nothing else is writing.
