# Two tests pass or fail by the load on the machine

A draft, written on 2026-12-17 and revised on 2026-12-21 against `a-tool-is-a-file-a-grant-names-and-exec-runs` at `6d7d7138`. Kind: fix; flags: touches two test files, a test-controllable timeout seam in `src/vfs/shell/host_components.py`, and a new lint rule in `tests/lint/test_code_shape.py`; changes no production runtime semantics, needs `scripts/ci.sh`, and needs no database engine legs. It was built on 2026-12-21 in `76d5e034`. It records a fault found when `scripts/ci.sh` ran on a heavily loaded machine (load 6 to 8.5 on four cores).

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

### 1. Synchronize all six `timeout` cases in `tests/shell/test_lookup.py` deterministically via `_exec_timeout` and a `reschedule(-1)` read-entry watcher.

Extract a module-level seam `_exec_timeout = asyncio.timeout` in `src/vfs/shell/host_components.py` and call `_exec_timeout(timeout_ms / 1000.0)` at `src/vfs/shell/host_components.py:540` (keeping production behaviour identical and preserving `scope.expired()` and `return _ExecTimedOut()` at `:546`). In `tests/shell/test_lookup.py:1266-1286`, have the fake slow `read` set a per-call `read_entered = asyncio.Event()` on entry, replace all six `timeout ... 0.05` durations with a non-racing duration (`timeout 60`), and monkeypatch `host_components._exec_timeout` with a small async context-manager wrapper that delegates `.expired()` to a real `asyncio.timeout(seconds)` and spawns a watcher task in `__aenter__` awaiting `read_entered.wait()` then calling `self._inner.reschedule(-1)` (cancelled and awaited in `__aexit__`). Reason: removes every wall-clock race across all six commands and both `read_hits` assertions (`:1268` and `:1286`), runs instantaneously with zero real sleeps, keeps fast `r_ok_to` (`:1263`) untouched, and preserves 100% coverage of `host_components.py:540-546`.

### 2. Switch the 30-level shared DAG leaf in `tests/mcp_servers/test_call.py:2318` to 1 KiB (`"a" * 1024`) and add a direct dict-key `max_bytes` coverage pin for `src/vfs/tool_input.py:167`.

In `tests/mcp_servers/test_call.py::test_deep_json_shared_dag_key_naming_and_unsent_prep_timeout_regression`, build the 30-level shared DAG with a 1 KiB leaf string (`"a" * 1024`) instead of a 1-char leaf (so the DAG still exceeds `TOOL_INPUT_BYTES = 64 MiB` via shared-reference expansion while tripping the exact same `ArgumentIssue(loc=(), err_type='input_budget')` / exit 137 / `vfs.budget_exhausted` path in ~0.4 s instead of 20.4 s), and add beside line 2329 a direct one-line check `assert tool_input_module.walk_arguments({"abcdef": 1}, value_cap=None, char_cap=None, max_bytes=5) == tool_input_module.ArgumentIssue((), "input_budget")` so `src/vfs/tool_input.py:167` (the dict-key `max_bytes` branch, which the 1 KiB leaf no longer hits because the string value overflows at line 173 first) stays at 100% coverage. Leave `src/vfs/tool_input.py` and `src/vfs/mcp_servers/call.py` unchanged. Reason: removes the 20.4 s CPU burn and the 30 s deadline race with zero change to production `exec` refusal semantics while preserving 100% coverage on `tool_input.py:167` and every other cited line.

### 3. Add a `tests/lint/` guard rejecting strictly positive sub-second shell `timeout` durations (`0 < duration < 1.0`) across `tests/`.

Add a static check in `tests/lint/test_code_shape.py` that scans AST string literals in `tests/**/*.py` and command lines in `tests/shell/cases/**/*.sh` (excluding `tests/fixtures/` and exempting a named synthetic fixture helper inside `tests/lint/test_code_shape.py` itself) for shell `timeout` invocations whose parsed duration satisfies `0 < duration < 1.0` seconds (explicitly allowing `timeout 0`, which means no bound at `crates/vfs-shell/src/programs/run.rs:356` and is exercised in `tests/shell/cases/programs/timeout/runs-a-command.sh:7`). Skip all GNU `timeout` option flags before reading the duration token: `-v`, `--verbose`, `--preserve-status`, `--foreground`, `-s <sig>`, `-s<sig>`, `--signal=<sig>`, `--signal <sig>`, `-k <dur>`, `-k<dur>`, `--kill-after=<dur>`, `--kill-after <dur>`, and `--` end-of-options, supporting optional `s`/`m`/`h`/`d` suffixes. Reason: catches option-flagged forms like `timeout -v 0.05`, `timeout -s KILL 0.05`, `timeout -sKILL 0.05`, and `timeout --preserve-status 0.05`, preserves valid `timeout 0` tests, and prevents load-dependent sub-second shell timeouts from re-entering `tests/`.

## Tests

Written first and verified with `uv run pytest tests/shell/test_lookup.py tests/mcp_servers/test_call.py tests/lint/` and `scripts/ci.sh`:

- `tests/shell/test_lookup.py::test_xargs_env_and_timeout_run_scripts_and_enforce_timeout`: passes deterministically across all six `timeout` invocations and fast `r_ok_to` (including when an artificial delay is inserted before the fake `read` is entered) with zero sub-second `timeout` flags, both `read_hits` assertions (`:1268`, `:1286`) intact, and `src/vfs/shell/host_components.py:540-546` at 100% coverage.
- `tests/mcp_servers/test_call.py::test_deep_json_shared_dag_key_naming_and_unsent_prep_timeout_regression`: exercises the 1 KiB-leaf 30-level shared DAG (exit 137 / `vfs.budget_exhausted`), asserts the direct dict-key `max_bytes` check covering `src/vfs/tool_input.py:167`, keeps `r_escaped`, `r_prep_to`, and all remaining assertions intact, and preserves 100% coverage of `src/vfs/shell/host_components.py:498`, `src/vfs/mcp_servers/call.py:387,595,638`, and `src/vfs/tool_input.py:108-111,131,164-167`.
- `tests/lint/test_code_shape.py::test_no_subsecond_shell_timeout_in_tests`: fails on synthetic `timeout 0.05`, `timeout -v 0.05`, `timeout -s KILL 0.05`, `timeout -sKILL 0.05`, `timeout --signal KILL 0.05`, `timeout --preserve-status 0.05s`, and `timeout -- 0.05` strings, accepts `timeout 0 true`, `timeout 60`, and `timeout 1s`, and passes across the entire scanned `tests/` tree.

## Scope

In: `src/vfs/shell/host_components.py` (test-controllable timeout seam only), `tests/shell/test_lookup.py`, `tests/mcp_servers/test_call.py`, and `tests/lint/test_code_shape.py`.

Out: production refusal semantics in `src/vfs/tool_input.py` and `src/vfs/mcp_servers/call.py` (unchanged), and production hardening of `walk_arguments` against malicious 1-byte-leaf DAG CPU burn ([a spec of its own](../2026-12-23-a-shared-argument-graph-is-walked-once/spec.md)).

## One line

Synchronize all six `timeout` cases in `test_lookup.py` via a read-entry event seam, use a 1 KiB leaf in `test_call.py`'s shared DAG (0.4 s vs 20.4 s, no runtime change), and guard `tests/` against sub-second shell `timeout` commands in `tests/lint/`.
