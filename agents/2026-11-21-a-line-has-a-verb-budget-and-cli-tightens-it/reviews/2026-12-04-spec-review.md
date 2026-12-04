# Spec review: A line has a verb budget, a host sets the shell's budgets, and a cli call may only tighten them

Reviewed: [the spec](../spec.md) as drafted on 2026-11-21, at `bd9bc4d1` on the branch `a-line-has-a-verb-budget-and-cli-tightens-it`, by one reader that did not write it, with no summary, transcript or expected verdict of its author. Read with it: [the termination spec](../../2026-11-22-shell-runtime-termination/spec.md), [the second structural review](../../2026-11-21-the-shell-speaks-bash/reviews/structural-review-2.md) finding 1, `AGENTS.md` and the live tree. Probes: the budgets of `run_line` (`src/vfs/shell/host.py:57-75`, `:186-210`), the machine's `Limits` (`crates/vfs-shell/src/machine/mod.rs:43-82`), the request a machine sends (`HostCall::poll`, `crates/vfs-shell/src/machine/io.rs:166-190`), the binding's defaults (`crates/vfs-core/src/shell_binding.rs:31-37`, `limits_from` at `:565`), and `cli` on the four faces (`src/vfs/base.py:1766`, `src/vfs/sync.py:630`, `src/vfs/session.py:410`, `src/vfs/sync_session.py:360`). The box was 20 minutes and every step was reached.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. A verb budget counted by the machine, status 137 at the budget: holds. READ: every spent budget of the machine ends a line with `BUDGET_STATUS = 137` (`mod.rs:306`) and the vfs host classifies a `Budget(...)` reason as `budget_exhausted` (`host.py:_ended`); every request passes one place, `HostCall::poll`, so one counter there sees them all. Undecided: which requests count, the key name, and the reason text (H1).
2. `shell_budgets=` at construction: holds in intent; its type, its names, its validation and its presence on `VirtualFileSystem` are undecided (H1). READ: `tests/test_sync.py:316` asserts the two constructors are twins, so the sync facade must take it too.
3. `cli(limits=...)` may only lower: holds in intent; undecided whether it compares with the host's value or the default, whether `fuel` and the deadline are among the names, and what the refusal says (H1). READ: `run_line` already refuses an unknown name or a non-count as `invalid` with exit 2 (`host.py:203-206`), the convention the refusal should keep.
4. A bound on concurrent lines: a second landing (M2).
5. A pool of their own for the shell's slices: a second landing (M2). READ: the shell's construction and steps run on `offload_pool()` (`host.py:221`, `:240`), one thread a core (`src/vfs/offload.py:91`).

## Acceptance criteria, countable as written

The Tests section names no test file or node id; each criterion is countable in substance (requests sent, status, `invalid`) and none names a clock (M1).

## The diagram and the scope

Diagram: none; the spec touches one seam per layer and no architecture page, so a diagram adds little (note). Scope: two landings, decisions 1 to 3 and decisions 4 and 5, each green alone (M2). Dependencies: the termination spec, active and not built, which declares this work independent; the two meet at its decisions 2 and 4 (L1).

## Scale and the production posture

EXECUTED, counted on memory storage at `bd9bc4d1` with the field present and no counter: a line `i=0; while (( i < N )); do i=$((i+1)); touch /f$i; done` sent one request a call and ended on its 30-second deadline, status 124, having sent 1,765 requests at N = 20,000 and 1,631 at N = 100,000. EXECUTED with `$(seq N)` in the loop: one request, since `seq` is not served here, a fact for the shell's program list and not a finding. INFERRED: on this machine the deadline, not a count, ends the line, and how far a line gets depends on the speed of the storage and the load of the host; the prior-art memo's 100,000 calls a second on an idle host show the same line can send fifty times more. A count is the only bound that does not depend on speed (M3). Reference deployment: about 20 verb calls a second arrive at peak; one line at a 10,000-call budget is about 500 seconds of the whole deployment's peak rate, so the budget bounds one caller's share, and the deadline still bounds its length. The counter adds no statement and no lock; each verb a line sends is its own call, with its own transaction, so a line holds nothing between two calls and no other caller's read waits on it. What makes another caller wait is the shared offload pool (decision 5), which this landing does not touch.

## Constitution and AGENTS.md checks

The spec composes no new primitive; a line is a sequence of verb calls on Entries under a Mount. No numpy, no designed scale cap: the budget is a per-line bound a host may raise, not a corpus ceiling. Count never clock: every pin counts requests.

## Premortem

1. A background job spends the budget and the foreground runs on, because the scheduler turns a fatal into a job status (the termination spec's problem); closed by publishing the stop on the hub's shared `fatal` (H1's fix text, decision 1).
2. A `cli` raise is checked against the default, so a host that lowered a budget is raised past by a caller; closed by comparing with the host's value (decision 3).
3. A line that reads a large file in 64 KiB chunks spends the budget on reads; checked: fuel bounds a line's reads to about 74 MB (270 instructions a byte, 20 billion of fuel), about 1,130 chunks, so no line that completes today reaches 10,000 on reads alone.

## Findings, most severe first

- H1. Decisions 1 to 3 leave the names, types and refusals for the build to invent: the key of the budget, which requests count, the type and names of `shell_budgets`, the comparison `cli` makes, and the text of its refusal. Fix: state each in the decision.
- M1. The Tests section names no test. Evidence that closes it: test names under `crates/vfs-shell/tests/laws.rs` and a new `tests/shell/test_budgets.py`.
- M2. Two landings in one spec. Evidence that closes it: decisions 4 and 5 moved to a spec of their own.
- M3. The problem's first line is not true as written: loop iterations and fuel also bound a line, and the line it names ended on its deadline at under 2,000 calls on a loaded host. Evidence that closes it: the problem restated with the counts above.
- L1. Fix text: "The termination spec's decision 2 makes a fatal stop line-wide; the verb budget is one such stop, published on the hub's shared fatal. Its decision 4 validates fuel as an integer in [0, 2^64−1], excluding bool, the rule this landing applies to every budget."
- L2. Fix text: "A `Value` and a `Feed` do not count: the host answers them without a verb." Without it a 10,000-iteration loop reading the clock with `printf '%(%s)T'` ends at 137, a line that today completes.

## Checked and found clean

The exhausted-budget convention (137, `budget_exhausted`, `Budget("<name>", <limit>)`) is uniform across the machine and the binding. `run_line` keeps its host-level power to raise. The wire carries every limit by name (`crates/vfs-shell-wasm/src/wire.rs:112-140`, `:400-440`), so a new limit is one field on each side. The `slice` limit has no effect in the product (the termination spec's verification), so lowering it from `cli` is harmless.

## Disposition

- H1: fixed: decisions 1 to 3 now state `verb_calls: u64`, `VERB_CALLS = 10_000`, the requests that count, `shell_budgets: Mapping[str, int] | None` over `BUDGETS`, a `ValueError` at construction, the comparison with the host's value, and the refusal's text. READ, confirmed.
- M1: fixed: the Tests section names three Rust tests and the tests of `tests/shell/test_budgets.py`. READ, confirmed.
- M2: fixed: decisions 4 and 5 moved to `agents/2026-12-04-a-router-bounds-its-running-lines-and-runs-them-on-a-pool-of-their-own/spec.md`. READ, confirmed.
- M3: fixed: The problem now names loop iterations and fuel, and the counts at 20,000 and 100,000. READ, confirmed.
- L1: fixed: the Builds on section carries the text. READ, confirmed.
- L2: fixed: decision 1 and the choices carry it. READ, confirmed.

## Verdict

Not yet: H1, M1, M2, M3.

2026-12-04, re-read on the amended draft of the same day: Fit to build. Nothing High or Medium stands; each Disposition line is confirmed, and the amended decisions 1 to 3 contradict no decision of the termination spec.
