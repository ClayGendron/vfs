# A line has a verb budget, a host sets the shell's budgets, and a cli call may only tighten them

A draft, written on 2026-11-21 from a staff review of the shell before its pull request, the spec review's L8 of `agents/2026-11-21-the-shell-speaks-bash/reviews/spec-review.md`, and roadmap F7.4. Amended on 2026-12-04 after [its spec review](reviews/2026-12-04-spec-review.md), and cut to one landing: decisions 4 and 5 of the draft, a bound on concurrent lines per router and a pool of their own for the shell's slices, moved to [a draft of their own](../2026-12-04-a-router-bounds-its-running-lines-and-runs-them-on-a-pool-of-their-own/spec.md).

Ruled on 2026-11-22: this lands before `0.1.0b1`, when the public surface is frozen, not in the `0.1.0` gate after it.

## The outcome wanted

A line that would make 100,000 verb calls ends on a budget of its own, not on its deadline; a host sets the shell's budgets once, at construction; and a caller of `cli`, which an agent reaches over MCP, can lower a budget and never raise one.

## Builds on

The budgets of `vfs.shell.run_line` (`LIMITS`, `fuel`, `deadline`, `src/vfs/shell/host.py`), the machine's `Limits` (`crates/vfs-shell/src/machine/mod.rs`), the request a machine sends (`HostCall` in `crates/vfs-shell/src/machine/io.rs`), the binding's defaults (`FUEL`, `FUEL_SLICE`, `MODULE_MEMORY_BYTES` in `crates/vfs-core/src/shell_binding.rs`), and `cli` on the four faces: `AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession` and `Session`.

[A shell line has one admission budget and one terminal outcome](../2026-11-22-shell-runtime-termination/spec.md) is active and not built, and names this work as independent of it. The two meet in two places. Its decision 2 makes a fatal stop line-wide, first observed wins; the verb budget here is one such stop, published on the hub's shared `fatal` so every later request and checkpoint of every job sees it, and that spec's general mechanism replaces this one publication when it lands. Its decision 4 validates `fuel` as an integer in [0, 2^64−1], excluding bool; this landing validates every budget, `fuel` among them, by that same rule, which `run_line` already applies to `limits`.

## The problem

- Verb calls are bounded only by the 30-second deadline, by the 1,000,000 loop iterations and by the line's fuel; none of them counts verb calls. Counted on memory storage on 2026-12-04, on a loaded host, a loop of `touch` sent one request a call and ended on its deadline, status 124: 1,765 requests at 20,000 calls asked and 1,631 at 100,000. The prior-art memo ran 100,000 `touch` and 400,000 `cat` calls in under a second on an idle one. How far a line gets depends on the speed of its storage and its host; a count does not. With the budget built, the same lines under `limits={"verb_calls": 1000}` sent 1,000 requests each and ended 137.
- `cli` takes no budget, and a parameter that took the same names as `run_line` would let a caller raise its own fuel.

## Decisions

### 1. The machine counts the verb calls a line asks for, and ends the line at its budget with status 137.

The machine's `Limits` gains `verb_calls: u64`, default `VERB_CALLS = 10_000`. Each request the machine sends counts one, except a `Value` (the clock `printf '%(%s)T'` reads; `$RANDOM` sends no request) and a `Feed` (a host program's next output), which the host answers without a verb; a `Read` counts, whether its host serves it from a body it holds or calls `read`, since the machine cannot tell which. The request past the budget is never sent: the line ends with `Fatal::Budget("verb_calls", limit)`, status 137, as every spent budget of the machine ends a line, and the vfs host reports it as `budget_exhausted` with the reason `Budget("verb_calls", 10000)`. The stop is published on the hub's `fatal`, so a background job that spends the budget ends the foreground's next request too. A line that sends exactly the budget completes. A program the host runs (`find`, `grep -r`, `search` and the rest) is one request to the machine whatever it does; the vfs host keeps the line's count beside the machine's, counting the same requests and each verb such a program calls, and when that count reaches the budget the program makes no further call and the line ends with the same status, kind and reason. The host's count is never below the machine's. Amended on 2026-12-04 after [the code review](../../../context/reviews/2026-12-04-a-line-has-a-verb-budget-code-review.md) found a served `find` over 2,000 operands at a budget of 1 made 2,000 verb calls and completed. The reason: the counter lives where the request is made, in the crate that owns the line, so every host of the machine gets it and no host can forget it.

### 2. `AsyncVirtualFileSystem(shell_budgets=...)` sets the budgets of every line on that router.

`shell_budgets: Mapping[str, int] | None = None`, keyword-only, on `AsyncVirtualFileSystem` and `VirtualFileSystem`. Its names are `vfs.shell.host.BUDGETS`: the twelve names of `LIMITS`, `verb_calls`, and `fuel`. A name it leaves out keeps its default, which the extension reports as `SHELL_BUDGETS`, so a default lives in one place, the crate. A host may set any budget higher or lower than its default. A name outside `BUDGETS`, or a value that is no integer from 0 to 2^64−1 (a bool is none), raises `ValueError` naming it at construction, as a refused `deny_ops` does. The reason: the host owns the process, its memory and its pool; the budgets are its decision, made once.

### 3. `cli(..., limits=...)` may lower any of the host's budgets; a higher value is `invalid`.

`limits: Mapping[str, int] | None = None`, keyword-only, on `cli` of all four faces. Each value is compared with the host's budget of that name, not with the default. A value equal to it or lower takes effect for that line. A name outside `BUDGETS`, a value that is no count, or a value above the host's budget fails the call before the machine is made: a `LineResult` with `success` false, `exit_code` 2, one `invalid` error and no request sent. Its detail names each budget raised as `<name> <asked> is above <host's>`, after the words "a line may lower a budget, never raise it: ". `run_line`, the host-level call, keeps taking any value. The reason: an agent reaches `cli` over MCP and must not choose its own ceiling.

## Choices taken in the build

- The verb budget's default is 10,000, the draft's figure: a loop over every file of a large directory, and a tenth of the 100,000 calls the draft names. Not taken: 1,000, which a `find`-and-`touch` loop over a mid-size tree reaches.
- The default lives once, in the crate's `VERB_CALLS`, read through the extension's `SHELL_BUDGETS`; a host overrides it with `shell_budgets={"verb_calls": n}`. Not taken: a Python constant repeating it.
- A `cli` call may lower every budget but `module_memory_bytes` (`LOWERABLE`): a module too small to start fails as an internal fault, and a caller's argument must not reach one. A host may still set it. Not taken: refusing small values, which would need the module's starting size in Python.
- A budget is a plain `int`: a bool or any subclass of int is refused, so a value cannot lie about its comparison. A `limits` or `shell_budgets` that is no mapping, or a name that is no string, is refused as `invalid` from `cli` and as `ValueError` at construction.
- The budget's key is `verb_calls`, beside `loop_iterations` and `output_bytes`. Not taken: `requests`, which would also count values and feeds.
- A `Value` and a `Feed` do not count. Not taken: every request, which would end a 10,000-iteration loop that reads the clock, a line that today completes.
- The deadline is not a budget a host or a `cli` call sets here: `cli` runs every line under `DEADLINE_SECONDS`. Not taken: a `deadline_seconds` entry, a float among counts, left for the termination spec, which owns the deadline across a queue.
- A refused `cli` budget is `invalid` with exit 2, as `run_line` refuses an unknown budget. Not taken: `permission_denied`, since the caller can fix the argument.
- The router exposes no property listing its budgets. Not taken: a public `shell_budgets` property, a surface no test or caller needs yet.
- `src/vfs/base.py` may not grow (`tests/lint/allowlist.py`), so the grant-row rebase it held, `_rebase_grant_rows`, moved unchanged to `src/vfs/mounts.py` as `rebase_grant_rows`, beside the mount whose path it puts in front of each row; the code review found `grants.py`, where it first went, holds the rules and not the router's presentation. Not taken: raising the entry, which the ratchet forbids.

## Tests

- `crates/vfs-shell/tests/laws.rs`: `the_verb_call_budget_admits_its_count_and_refuses_one_more` (50 sent at a budget of 50 for a loop of 1,000, status 137; a loop of 50 completes), `a_value_is_no_verb_call`, `a_spent_verb_budget_ends_every_job_of_the_line`.
- `tests/shell/test_budgets.py`: `test_a_host_program_makes_no_verb_call_past_the_line_budget` (find and grep -r over 2,000 operands at a budget of 10), `test_a_host_program_under_the_budget_answers_as_before`, `test_the_line_and_its_programs_draw_on_one_counter`, `test_a_feed_is_no_verb_call`, `test_an_int_subclass_is_no_budget`, `test_a_host_budget_of_any_bad_shape_is_a_value_error`, `test_a_cli_limits_of_any_bad_shape_is_refused_as_invalid`, `test_a_cli_call_may_not_name_the_module_memory`, `test_a_budget_lowered_to_nothing_fails_as_the_docstring_says`, `test_a_loop_of_verb_calls_ends_at_exactly_the_budget`, `test_a_line_one_call_under_the_budget_completes`, `test_a_line_at_exactly_the_budget_completes`, `test_a_value_is_no_verb_call`, `test_the_verb_budget_is_one_named_default_the_machine_shares`, `test_a_host_budget_applies_to_every_line_on_the_router`, `test_a_host_fuel_budget_applies_to_every_line`, `test_a_host_may_raise_a_budget_over_its_default`, `test_a_host_budget_that_is_no_budget_is_refused_at_construction`, `test_a_cli_call_may_lower_a_budget`, `test_a_cli_call_may_name_the_host_value_itself`, `test_a_cli_call_that_raises_a_host_budget_is_invalid_and_sends_nothing`, `test_a_cli_call_that_raises_a_default_budget_is_invalid`, `test_a_cli_call_that_names_no_budget_is_invalid`, `test_a_lowered_fuel_takes_effect`, and one test a face: the router, the session, the sync facade and the sync session each lower a budget and refuse a raise.
- Every count is of requests sent, through a spy on the host's `answer`; no test reads a clock.

## Scope

The machine's limits and the request it sends (`crates/vfs-shell`), the wire of its module (`crates/vfs-shell-wasm`), the binding's defaults (`crates/vfs-core`), the vfs host (`src/vfs/shell/host.py`), the constructor of both routers and `cli` on all four faces, and `documentation/reference/shell.md`.

## Not checked

The verb budget's default against the reference deployment's mix of `cli` lines, which is not measured. Postgres: a line's verbs are the same calls on either engine, and the counter adds no statement.

## One line

A host decides how much a line may do, and a caller can only ask for less.
