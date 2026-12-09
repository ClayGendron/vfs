# Code review of landing 8: a router bounds its running lines and runs them on a pool of their own

A fresh review by a model that did not write the change (Claude Opus 5.5), given the diff and the spec only. The declared contract is [a router bounds its running lines and runs them on a pool of their own](../../2026-12-04-a-router-bounds-its-running-lines-and-runs-them-on-a-pool-of-their-own/spec.md), read at `80620b97`; it has no spec review. The range is `ef54e115..80620b97`, two commits; the tree was clean at `80620b97`. Re-run: `uv run pytest tests/shell/test_lines.py tests/test_offload.py -n 2` (57 passed, exit 0); `ruff check`, `ruff format --check` and `ty check` on the five touched Python files (all clean); three scratch probes under the session scratchpad; one mutation of `src/vfs/shell/host.py`, restored from a scratch copy, with `git status` clean afterwards. `scripts/ci.sh`, `scripts/docs.sh check` and the engine legs were not run, by the brief's rule for a shared machine. Method: one reviewer, lenses in order, each finding put through refutation. Box: 35 minutes; the review finished inside it. EXECUTED means it was run; READ means the cited file was read; INFERRED means reasoning.

## Scope

`7ec55132` Make the line bound and shell pool spec buildable, and pin it in tests.

`80620b97` Run a router's lines under a bound of their own and their slices on the shell's pool.

The diff touches `src/vfs/offload.py` (`shell_pool`, `SHELL_WORKERS`, the fork hook), `src/vfs/shell/host.py` (`run_line(..., turns=...)`, `_driven`, `_HELD`, `RUNNING_LINES`, `HOST_BUDGETS`, `host_budgets`, `run_cli`), `src/vfs/base.py` (the router's semaphore and docstring), `tests/shell/test_lines.py` (new, 342 lines), `tests/test_offload.py` (the fork test), `documentation/reference/shell.md`, `documentation/maintainers/cancellation.md` and the spec; 8 files, 499 insertions, 47 deletions. Other landings merge beside this one; it is judged against `ef54e115`.

## Acceptance criteria against evidence

Decision 1, slices and construction on the shell pool, verbs on the offload pool: met, EXECUTED; `test_lines.py::test_a_line_makes_its_machine_and_runs_each_slice_on_the_shell_pool` and `::test_a_verb_that_offloads_returns_while_every_shell_worker_is_held` pass; every other `call_offloaded` site in `src/` takes `offload_pool()` (READ, `grep`), and `invocation.py`'s list split, a program the host runs, stays on it as the decision says.

Decision 2, at most `lines` at once, a waiter past its deadline makes nothing and ends 124: met, EXECUTED; `::test_a_router_runs_at_most_its_lines_at_once` and `::test_a_line_whose_deadline_passes_while_it_waits_makes_nothing_and_sends_nothing`.

Decision 3, `lines` named in `cli` is `invalid`: met, EXECUTED on both faces; `::test_a_cli_call_that_names_lines_is_invalid`, and a probe through `VirtualFileSystem(...).cli("echo s", limits={"lines": 1})` answered status 2.

Decision 4, pool width and fork: met, EXECUTED; `::test_the_shell_pool_is_as_wide_as_the_offload_pool`, `test_offload.py::test_a_forked_child_mints_its_own_pool`. `os.cpu_count()` returning None gives one worker and four lines (READ).

Decision 5, per-router bound: met, EXECUTED; `::test_two_routers_each_admit_their_own_lines`.

Decision 6, default four a core: met, READ; `::test_lines_defaults_to_four_a_core_and_is_a_host_budget_only` checks constants the code sets itself, which is all a default can be checked by.

Decision 7, `lines` a count from 1: met, EXECUTED; `::test_a_router_that_admits_no_line_is_refused_at_construction` over 0, -1, True and 1.5 on both faces; a probe also refused 2**64 + 1, `"1"` and None.

Decision 8, the wait holds nothing: met, EXECUTED; the turn is taken after every argument check (probes with a relative `cwd`, an unknown limit and a negative fuel left the semaphore at 1) and before `_driven` makes the machine; nothing between `cli` and the acquire reads storage (READ).

Decision 9, the turn comes back on every way a line ends: met, EXECUTED; the six `::test_the_turn_comes_back_after_*` tests, and a probe that cancelled a waiter, and one that released then cancelled a waiter in the same tick, each left the semaphore at value 1 with no waiter. The acquire's `_within` cannot leave a taken turn behind: `asyncio.Semaphore.acquire` gives a turn back when a cancel reaches it after its wake, and no `await` lies between the acquire and the `try` (READ).

Decision 10, arrival order: met, EXECUTED; `::test_waiting_lines_take_their_turns_in_arrival_order_and_spend_nothing_waiting`.

Decision 11, a nested line takes no second turn: met, EXECUTED; `::test_a_line_nested_in_a_line_runs_on_its_callers_turn`. The reset of the context variable that makes a held turn end with its line is not pinned: see H1.

Decision 12, `run_line` without `turns` waits for no turn: met, READ; the turn-free path is the one every pre-existing `run_line` test takes.

## Findings, most severe first

H1 (tests, survived mutant) The reset of `_HELD` is unpinned, `src/vfs/shell/host.py:300`. With the line `_HELD.reset(token)` deleted, all 20 tests of `tests/shell/test_lines.py` still pass (EXECUTED), yet the bound is then broken: `run_line` is awaited in its caller's task, so the set leaks into that task's context, and every later line that task runs on the same router takes no turn. Probe `p2.py` at the tip: after `await fs.cli("echo one")` the task's `_HELD` is `()`, and a second line while another caller holds the only turn ends 124 under a 0.2 s deadline; with the reset deleted, the task's `_HELD` still holds the semaphore and the second line runs, status 0, `two`, past a bound of one (EXECUTED). The code at the tip is right; what is missing is a test. Closes with a test in `tests/shell/test_lines.py`: a router at `lines` 1, one `await fs.cli(...)` in the test's task, then the only turn taken by hand, then a second `run_line(..., turns=fs._line_turns, deadline=Deadline.after(0.05))` from the same task, which must end 124 having made no machine (the `_Hops` count), and `host_module._HELD.get() == ()` after the first line.

L1 (contract, divergence) The known limit on two event loops is stated narrower than the failure, `src/vfs/base.py:323`. The spec's "Known limit" says a router used from two loops "at once" is not served; a router used from two loops one after the other fails too. Probe `p1.py::two_loops`: a router whose line waited for a turn under one `asyncio.run`, then contended under a second `asyncio.run`, raises out of `cli` a raw `RuntimeError: <asyncio.locks.Semaphore object ... [locked]> is bound to a different event loop`, not a `Run` (EXECUTED). An uncontended line on the second loop runs, so the failure appears only under load. The router's `_mount_lock` is an `asyncio.Lock` with the same binding (READ, `src/vfs/base.py:338`), so a router is already one loop's in practice, and the finding is Low. Fix text, in the router's docstring after the sentence on `lines`: "A router serves the event loop that first waits on it; a router used from a second loop, even after the first has closed, may raise ``RuntimeError`` while its lines wait for a turn." and the spec's limit reworded from "at once" to "one after the other or at once".

L2 (ownership, misplacement) `_driven` sits under `run_line` in the public group, `src/vfs/shell/host.py:304`, against `AGENTS.md`'s "File organization", which puts private functions in the trailing "Internal helpers" group. The placement keeps the merge small, as the brief says; it should move under "Internal helpers" beside `_started` and `_within` once the concurrent landings have merged, in a commit that moves it and changes nothing else.

## Lenses

### Contract

Method: each of the spec's twelve decisions, the `run_line`, `run_cli`, `host_budgets`, `shell_pool` and router docstrings, `documentation/reference/shell.md` and `documentation/maintainers/cancellation.md`, read against the code at the tip and the probes.

Ledger: the docstrings say what the code does; `shell.md`'s budgets paragraph and table (waits first come first served, holds no worker, spends its deadline only, `invalid` from `cli`, `ValueError` below 1, one process pool as wide as the cores, a nested line on its caller's turn) and `cancellation.md`'s paragraph (124 with nothing made, a cancelled waiter leaves the queue, a `finally` gives the turn back) each match an executed probe or test. `shell.md` says a line "never delays a verb": true of the pool's workers; a slice still competes for the machine's cores, which the sentence does not claim against. The only divergence found is L1. The inherited turn of a task a verb starts inside a line, a declared limit, was confirmed by probe (a task made in a line's copied context ran a line with the only turn held elsewhere, status 0); it is the spec's own declared limit and no storage in the tree starts such a task, so it is not ranked.

### Scale

Method: the bound and the pool costed against `AGENTS.md`'s "Per lock" rules and the reference deployment's 20 verb calls a second at peak.

Ledger: the semaphore is a lock every `cli` call takes; it is held for the length of a line, which the rule allows only because it queues lines alone: no read, verb or batch waits on it, and no `cli` waits past its own deadline (30 s by default, 124 after). A waiting line holds no shell worker, no machine, no database connection and no body (READ). The shell pool's queue beyond its `SHELL_WORKERS` threads is bounded by the sum of the routers' `lines`, and `asyncio.wrap_future` cancels a queued slice when its line's deadline passes. No statement and no allocation grows with batch size. `os.cpu_count()` reads the host's cores, not a container's quota, so in a container with a quota both pools and the default bound are as wide as the host; this is the offload pool's existing choice and is not ranked. Not reached: a counted measurement of the default bound, which the spec declares unbuilt.

### Tests

Method: each test read for what it would pass with the behaviour broken; one mutation run.

Ledger: H1 is the one survived mutant found. No test asserts elapsed time; `_until` polls a predicate and `Deadline.after(0.05)` only ends a line that nothing else can end. Deleting `turns.release()` or the `turns in held` check would turn `_ends_and_hands_on` and the nested test red, though each only after the default 30 s deadline (INFERRED, not run). The arrival-order test alone would pass with the bound removed, since unbounded lines also finish in arrival order; the bound test covers that removal. The default test checks constants the code sets, which is all a default admits. Not reached: further mutants.

### Ownership

Layer map: `vfs.offload` on rung 7, `vfs.shell.host` on rung 13, `vfs.base` on rung 14 (rungs counted from 0), for each touched module; adds `contextvars` (stdlib) and no vfs import, `vfs.shell.host` still importing only `vfs.offload` from that module; ladder unchanged.

Size: `src/vfs/base.py` 3,364 to 3,369, `src/vfs/offload.py` 334 to 361, `src/vfs/shell/host.py` 806 to 856, for each touched module; allowlist unchanged.

Method: each new block assigned an owner. The pool belongs in `vfs.offload` beside the offload pool and shares its lock and fork hook, which is right. The bound's state is the router's (`base.py`), its mechanism the host's (`run_line`), with the context variable private to the host. `run_cli` filters `lines` out of the chosen budgets by name, a second place that knows `lines` is no line budget beside `HOST_BUDGETS`; small, and not ranked. Ledger: L2 is the one misplacement; no duplication found.

### Adversarial

Method: three probes, `p1.py` and `p2.py` under the session scratchpad's `probes8/`, each counting state (semaphore value, waiters, exit status), never time.

Ledger: cancel while waiting, release-then-cancel in one tick, argument refusals with a turn passed, a deadline while waiting, nested lines, two loops, the sync face, odd `lines` values, and the mutated reset. Results: H1 and L1 reproduced; every way of ending tried left the turn free. Not reached: a router on a database storage, a nested `cli` on a second router at a bound of one each (INFERRED safe: `_HELD` holds both semaphores, so neither line waits on a turn its own task holds).

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder.

Boundaries: a caller's `limits` naming `lines` (the lower-trust caller choosing how many lines run; control `_unbudgeted` against `LOWERABLE`; sink the router's semaphore); a caller's concurrent lines (resource exhaustion of the shell pool and of the module memory each line may hold; control the router's bound; sink the shell pool and memory).

Blocks read: Resource and file handling, Business logic, Obvious things.

Records: `rejected`, a caller raising its own concurrency through `limits`: `cli(limits={"lines": n})` answers `invalid` for every n (EXECUTED). `confirmed`, informational: one caller may hold every turn of a router, delaying other callers' lines up to their deadlines; the spec declares it under "Known limit" with a per-caller bound as the direction, and the bound still caps memory for the process, which is its purpose.

## Standards checks

Tests first: not reproduced against the base; one mutation of the tip's `_HELD.reset(token)` was run and stayed green (H1).

The constitution: not read for this review; the diff adds no primitive and no verb, and composes none of Article 1's five.

The production posture: holds; no SQL, no statement, no designed cap (the default bound is a starting point the spec says a measurement replaces, and a host may set it higher), no numpy.

The patterns standard: not read for this review; the change uses the existing `_within` helper for the new wait, as the spec asks.

Tooling: `ruff check`, `ruff format --check` and `ty` clean on the touched files (EXECUTED); no `assert` in the change's `src/`; imports at the top; no spec number in code or docstrings (READ).

## Disposition

H1: fixed in `5d7e0952`. `tests/shell/test_lines.py::test_a_line_leaves_no_turn_held_in_its_callers_context` runs one `fs.cli` at `lines` 1 from the test's task, asserts `_HELD.get() == ()` after it, takes the only turn by hand, then runs a second line from the same task under `Deadline.after(0.05)`, which must end 124 with no machine made (the `_Hops` count). With `_HELD.reset(token)` replaced by `pass`, that test failed and the other 20 passed (EXECUTED); the file was restored from a scratch copy and compared byte for byte.

H1, the same kind of pin for `turns.release()`: added. `_ends_and_hands_on` now requires the line queued behind to make its machine within 100 turns of the loop after the first line ends, counted and with no clock read, and fails at once otherwise. With `turns.release()` replaced by `pass`, all six `test_the_turn_comes_back_after_*` tests failed within the run, about 29 s for the six with no 30 s deadline waited (EXECUTED). Other tests of the file then wait out real deadlines (the arrival-order and bound tests poll until their lines run), so the whole file under that mutant hit a 300 s command timeout; the six named tests are the pin.

H1, the same kind of pin for the `turns in held` check: added. The nested test's verb now starts the inner `cli` as a task in the line's context and requires it to make its machine within 100 turns of the loop, failing at once otherwise. With the check removed, that test failed and the other 20 passed (EXECUTED).

L1: fixed in `44a3694a`. The spec's known limit reads "one after the other or at once" and says a line that must wait raises `RuntimeError`; the router's docstring carries the review's sentence after the one on `lines`.

L2: fixed in `e63e25d8`. `_driven` moved under "Internal helpers", between `_timed_out` and `_started`; the file's sorted lines are identical before and after, so the commit moves and changes nothing.

## Verdict

Does not land yet: H1, the reset of `_HELD` that keeps a line's turn from leaking into its caller's later lines has no test that goes red without it; one counted test closes it. L1 and L2 are write-ins.
