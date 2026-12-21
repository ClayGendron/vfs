# Two tests pass or fail by the load on the machine

A draft, written on 2026-12-17 and revised on 2026-12-21 against `a-tool-is-a-file-a-grant-names-and-exec-runs` at `6d7d7138`. Kind: fix; flags: touches two test files, a test-controllable timeout seam in `src/vfs/shell/host_components.py`, and a new lint rule in `tests/lint/test_code_shape.py`; changes no production runtime semantics, needs `scripts/ci.sh`, and needs no database engine legs. It is not built. It records a fault found when `scripts/ci.sh` ran on a heavily loaded machine (load 6 to 8.5 on four cores).

## The outcome wanted

A whole run of the suite gives the same answer on a loaded machine as on an idle one. Neither `tests/shell/test_lookup.py` nor `tests/mcp_servers/test_call.py` decides by which of two events wins a wall-clock race, and `tests/lint/` prevents sub-second shell `timeout` commands from re-entering `tests/`.

## Builds on

- [The tools-and-exec plan](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan.md) (parts 5, 9, and 12; built on work branch `a-tool-is-a-file-a-grant-names-and-exec-runs`, not yet merged to `dev`): owns `tests/shell/test_lookup.py`, `tests/mcp_servers/test_call.py`, `src/vfs/shell/host_components.py`, `src/vfs/tool_input.py`, and `src/vfs/mcp_servers/call.py`.
- Fake-clock shell test precedent (`tests/shell/test_host_values.py:36-49,101-109`): already demonstrates deterministic timeout/sleep testing without real wall-clock waits.

## What was found

Originally observed on `900e6a0e` (43m28s under load 6–8.5 on four cores: 15,615 passed, 2 failed, 99.97% coverage) and re-verified at `0e7d237a` / `6d7d7138`:

- **`tests/shell/test_lookup.py::test_xargs_env_and_timeout_run_scripts_and_enforce_timeout`** holds **six** `timeout ... 0.05` calls (`r_timed` at `:1266`, `r_piped_to` at `:1271`, `r_verb` with `-v` at `:1275`, `r_kill` with `-s KILL` at `:1277`, `r_pres` with `--preserve-status` at `:1279`, and `r_tx` at `:1284`) and **two** identical race assertions (`assert read_hits == 1` at `:1268`, two lines after `:1266`, and `assert read_hits - before_xargs == 1` at `:1286` on `printf 'a\nb\nc\n' | timeout 0.05 xargs -n1 ./hang.sh`). On a loaded machine, 50 ms elapses before `./hang.sh` enters the fake slow `read`, leaving `read_hits == 0` while `timeout` exits 124. A scan of `tests/` confirms these six calls are the only sub-second shell `timeout` commands in the suite.
- **`tests/mcp_servers/test_call.py::test_deep_json_shared_dag_key_naming_and_unsent_prep_timeout_regression`** failed at `:2318` (line 2282 on `900e6a0e`). `walk_arguments` (`src/vfs/tool_input.py:71-175`) bounds serialized **bytes** (`TOOL_INPUT_BYTES = 67_108_864`, 64 MiB), not node count, takes no `deadline` parameter, and runs on a tool thread bounded externally by `asyncio.wait_for` in `run_in_tool_thread` (`src/vfs/offload.py:676`) under the 30 s default `deadline_ms`. Because the test builds a 30-level shared DAG with a **1-char leaf**, walking to 64 MiB burns **20.413 s of pure-Python CPU** even on an idle machine (leaving almost no margin against 30 s under load, so `vfs.timeout` / 124 arrives before `vfs.budget_exhausted` / 137). With a **1 KiB leaf** (`"a" * 1024`), the exact same 30-level shared DAG reaches `TOOL_INPUT_BYTES` and returns `ArgumentIssue(loc=(), err_type='input_budget')` in **0.405 s** (50× faster). The remaining assertions after `:2318` were checked at `0e7d237a`: `r_escaped` (`:2323-2328`) runs in 0.341 s total, `r_prep_to` (`:2351-2362`) mocks `run_in_tool_thread` to raise `TimeoutError`, and lines `:2329-2348` and `:2366-2385` are inline with no deadline.
- The eleven lines reported missed in coverage during the `900e6a0e` failure (`src/vfs/shell/host_components.py:498`, `src/vfs/mcp_servers/call.py:387,595,638`, `src/vfs/tool_input.py:108-111,131,164-165` at `6d7d7138`) all lie downstream of those two assertions and stay 100% covered once both assertions succeed.

## The problem

Both tests depend on wall-clock speed against a loaded runner, violating AGENTS.md's rule to count operations and never race a clock. In addition, the 1-char-leaf DAG wastes ~20.4 s of CPU on every single test run against the suite's one-minute budget.

## Decisions

Ruled on 2026-12-21.

### 1. Synchronize all six `timeout` cases in `tests/shell/test_lookup.py` deterministically via a read-entry event and a test-controllable timeout seam.

Add a narrow test-controllable timeout wait seam around `asyncio.timeout(timeout_ms / 1000.0)` in `src/vfs/shell/host_components.py:540` (defaulting unchanged to `asyncio.timeout`, keeping production behaviour identical). In `tests/shell/test_lookup.py:1266-1286`, have the fake slow `read` set an `asyncio.Event` on entry, replace all six `timeout ... 0.05` durations with a non-racing duration (such as `timeout 60`), and have the test's timeout hook await the read-entry event before raising `TimeoutError`. Reason: removes every wall-clock race across all six commands and both `read_hits` assertions (`:1268` and `:1286`), runs instantaneously with zero real sleeps, and follows `AGENTS.md`'s count-never-clock rule without altering production runtime behaviour.

### 2. Switch the 30-level shared DAG leaf in `tests/mcp_servers/test_call.py:2318` to 1 KiB (`"a" * 1024`), changing no production refusal semantics.

In `tests/mcp_servers/test_call.py::test_deep_json_shared_dag_key_naming_and_unsent_prep_timeout_regression`, build the 30-level shared DAG with a 1 KiB leaf string (`"a" * 1024`) instead of a 1-char leaf (so the DAG still exceeds `TOOL_INPUT_BYTES = 64 MiB` via shared-reference expansion while tripping the exact same `ArgumentIssue(loc=(), err_type='input_budget')` / exit 137 / `vfs.budget_exhausted` path in ~0.4 s instead of 20.4 s), and leave `src/vfs/tool_input.py` and `src/vfs/mcp_servers/call.py` unchanged. Reason: removes the 20.4 s CPU burn and the 30 s deadline race with zero change to production `exec` refusal semantics, while keeping every one of the eleven coverage lines covered.

### 3. Add a `tests/lint/` guard rejecting sub-second shell `timeout` durations in tests.

Add a static check in `tests/lint/test_code_shape.py` that scans `tests/` for shell `timeout` invocations whose parsed duration is `< 1.0` second, skipping GNU `timeout` option flags (`-v`, `--verbose`, `--preserve-status`, `--foreground`, `-s <sig>`, `--signal=<sig>`, `-k <dur>`, `--kill-after=<dur>`) before reading the duration token (supporting optional `s`/`m`/`h`/`d` suffixes). Reason: catches option-flagged forms like `timeout -v 0.05`, `timeout -s KILL 0.05`, and `timeout --preserve-status 0.05` and prevents load-dependent sub-second shell timeouts from re-entering `tests/`.

## Tests

Written first and verified with `uv run pytest tests/shell/test_lookup.py tests/mcp_servers/test_call.py tests/lint/` and `scripts/ci.sh`:

- `tests/shell/test_lookup.py::test_xargs_env_and_timeout_run_scripts_and_enforce_timeout`: passes deterministically across all six `timeout` invocations (including when an artificial delay is inserted before the fake `read` is entered) with zero sub-second `timeout` flags and both `read_hits` assertions (`:1268`, `:1286`) intact.
- `tests/mcp_servers/test_call.py::test_deep_json_shared_dag_key_naming_and_unsent_prep_timeout_regression`: exercises the 1 KiB-leaf 30-level shared DAG, asserts exit 137 / `vfs.budget_exhausted`, keeps `r_escaped`, `r_prep_to`, and all remaining assertions intact, and preserves 100% coverage of `src/vfs/shell/host_components.py:498`, `src/vfs/mcp_servers/call.py:387,595,638`, and `src/vfs/tool_input.py:108-111,131,164-165`.
- `tests/lint/test_code_shape.py::test_no_subsecond_shell_timeout_in_tests`: fails on synthetic `timeout 0.05`, `timeout -v 0.05`, `timeout -s KILL 0.05`, and `timeout --preserve-status 0.05s` strings, accepts `timeout 60` and `timeout 1s`, and passes across the entire `tests/` tree.

## Scope

In: `src/vfs/shell/host_components.py` (test-controllable timeout seam only), `tests/shell/test_lookup.py`, `tests/mcp_servers/test_call.py`, and `tests/lint/test_code_shape.py`.

Out: production refusal semantics in `src/vfs/tool_input.py` and `src/vfs/mcp_servers/call.py` (unchanged), and production hardening of `walk_arguments` against malicious 1-byte-leaf DAG CPU burn (tracked separately if wanted).

## One line

Synchronize all six `timeout` cases in `test_lookup.py` via a read-entry event seam, use a 1 KiB leaf in `test_call.py`'s shared DAG (0.4 s vs 20.4 s, no runtime change), and guard `tests/` against sub-second shell `timeout` commands in `tests/lint/`.
