# The Low findings left for a decision, decided, and the order they are built in

[The record of the Low findings](2026-12-11-the-low-findings-and-what-was-done.md) left 21 entries for a decision. Each was put as a choice and decided on 2026-12-11. This record states the decisions and cuts the work into three waves, each built test first on the pull request's own branch and pushed there. It is the contract the next review reads those commits against. A finding is cited by its id; its text and the validator's correction of it are in the review and validation files beside this one.

## Decisions

1. A database URL the engine refuses exits 78 on every engine. `vfs sh`, `vfs rebuild` and `vfs serve` open one connection when they start, and a refusal there is the one-line configuration error and exit 78 that SQLite already gives. The precedent is Unix's: `sysexits` reserves 78 for a configuration error, and a daemon checks its configuration when it starts, not at its first request (INFERRED from recall; not read in a clone).
2. A legacy HTTP session belongs to the users and the service that opened it. It is bound to the caller's subjects and its actor; a caller with other subjects or another actor can neither use nor end it. The precedent is Plan 9's: a fid belongs to the connection and the user that attached it (INFERRED from recall of `attach(5)`; not located in the clone).
3. The internal cleanups, the public renames and types, and the structural moves are all built in this pull request.
4. The specs under `agents/` that still describe MCP resources and links are not rewritten here. That work is written as a spec of its own.

Where a finding or its validation names the shape to move to, that shape is taken. Where it leaves the shape open, the builder takes the smaller change, and the record of what was done says which and why.

## Wave 1: behaviour leftovers and cleanups that touch no public name

- C6: decision 1, for Postgres as for SQLite. The connection is opened once and closed; a database that is down is the same exit 78 with its own message.
- C5: decision 2.
- Q18: one shape for the judgement functions.
- Q19: the read-terminal flag is an argument of `_read`.
- Q24: the module-level `_HELD_LOOP_WARNED` goes; the warn-once state lives on the object whose loop is held.
- Q28: the 188-line Rust test is split and its tuple named.
- R6: `_from_native_reply` is cut into named parts; `schemas.py` is public first, private last; the strict base64 decoder that `schemas.py` imports as a private name of `adapter.py` gets one public home that both import.
- M6: the retention cutoff has one copy, in a module both `trash.py` and `retention.py` can import with no cycle; the head branch of `destroy_plan` that serves `admits` alone is folded into its one caller or kept with a docstring that says why.
- The spec for decision 4 is written, in a work directory of its own under `agents/`, with the list of files and what each says that is no longer true.

Left out of wave 1 because another fix is editing the same lines: Q3 (`_route_pairs`) and Q25 (the `serve()` docstring). Both are in wave 2.

## Wave 2: public renames and types

Built alone, after wave 1 and the fixes H1 to H4 are on the branch, because it touches every file that names a step.

- S13 and S17: the step fields are renamed to `paths`, and typed with the verbs' literal types.
- S15: a `Revision` type takes the place of bare revision strings.
- S20: of the three things called `cli`, the one the finding names is renamed, and the constructor says "kernel".
- S8: `from_call_tool_result` moves to a testing module; nothing in `src/` consumes it.
- Q27: one rule across the sibling modules: a value of the wrong type raises `TypeError`, a value of the right type that is refused raises `ValueError`.
- Q23: `decisions.log` and `judging.refused` take the names the finding gives; the command line strips a name before both of its comparisons, with the system name and with the anonymous one.
- Q3: one helper for the batch tail, in all four routes.
- Q25: the "Layer 2" wording leaves the `serve()` docstring.

Every renamed public name is renamed in the documentation pages, the docs export and the examples in the same commit, and no alias for the old name is kept: the design is unreleased.

## Wave 3: structural moves

Built alone, after wave 2.

- S2, Q2 and Q17: a verb's arguments are stated once. The step is built from the keywords and routed; the argument dict is not written a second time by hand.
- S4: MCP's posture check asks the kernel through one method; the adapter reads no storage protocol for it.
- S7, Q8 and S18: `adapter.py` becomes the forward half, the inverse half and the budgets, each a module, and a helper two of them share is public where it lives.
- S10: the per-call wire rules leave the transport handler.
- S11: the serve command moves from `vfs.cli` into `vfs.mcp`; `vfs.cli` still loads no MCP module until the command is run.

## What each wave is accepted on

- Tests first for a behaviour change (C6, C5, the strip in Q23, Q27); for a move or a rename, the tests that pinned the old place pass at the new one with no assertion weakened, and the count of collected tests does not fall.
- `ruff check`, `ruff format --check` and `ty check` at zero on `src/` and `tests/`; `tests/lint` green; every changed line of `src/` executed by a test; the docs export exits 0.
- The held probes under `probes/`, `probes-re-review/` and `probes-merge-check/` that still import give the output they gave before the wave, and the rights matrix is unchanged.
- A section "What was done" is appended to this record by each wave, with commit ids, tests, and anything left undone with its reason.

## What was done in wave 1

Wave 1 was built on the branch `pr130-lows`, cut from `policy-allow-deny-and-mcp-serving` at `4f219db3`, one commit per finding, then merged with the remote branch at `c27fc2c7` in `0b91ccbc` with no conflict (EXECUTED).

C5, `ce341e83`. A legacy HTTP session is bound to the sorted subjects and the actor of the request that opened it, through the SDK's owner check; the fixed client id that every session shared is gone (READ: `_session_owner` in `src/vfs/mcp/serve.py`). Before, another actor with the same subjects was served (HTTP 200) and could end the session; after, it is answered 404 on both `/mcp` and `/mcp/verbs`, and the same subjects and actor through another token are still served and can end it (EXECUTED: an adapted copy of the held C5 probe, which on the baseline fails with `KeyError 'result'` because it predates the stateless default). `tests/mcp/test_sessions.py` holds 22 tests over both endpoints, 8 of them seen failing before the change (EXECUTED). `test_http_legacy_session_isolates_interleaved_authorities` now opens one session per token, every assertion kept (EXECUTED). The MCP how-to page says one person's two clients hold two sessions (READ).

C6, `7d3fccfa`. `vfs sh`, `vfs rebuild` and `vfs serve` call `first_touch` on each database mount once at start; a refused outcome, or a `TypeError` or `ValueError` a driver raises for an option it refuses, exits 78 with one stderr line `vfs <command>: cannot open the database: ...`, the URL's password masked, and the engine is closed (READ: `_open_database` in `src/vfs/cli.py`). `test_a_database_refused_at_first_connect_exits_config_in_one_line` covers 21 cases: three commands by seven URLs, a Postgres server that is down, asyncpg with an unknown option, `ssl=bogus`, `command_timeout=abc` and `statement_cache_size=x`, psycopg with an unknown option, and a SQLite file that is not a database (EXECUTED). `test_opening_the_database_adds_no_statement_to_a_command` shows the check plus a first verb issues the same statements as the first verb alone, and leaves no connection checked out (EXECUTED). Before, 8 of 27 probe runs ended in an uncaught traceback and several exited 1 or 2; after, every run exits 78 and the password is echoed in none (EXECUTED: an extended copy of the held C6 probe). A missing SQLite directory was not used as a case because aiosqlite's failed connect leaves a worker thread that can raise after the loop closes, an upstream race (EXECUTED). `test_serve_http_env_fallbacks_configure_transport` sets a schema SQLite cannot hold, so it now stands the open check in (EXECUTED).

Q18, `7d6fa198`. The grant, revoke and posture refusals were one function switched on an operation string; they are three functions of one signature, called by one judge helper; edit and chmod share one helper; the two membership judges are one; the nested restore permit is a named factory typed by the now public `RestorePermit`; `judge_destroy` and `admit_op` read the trash period off the host (READ). The smaller change was taken where the finding left the shape open: functions renamed and merged in place, no new module (INFERRED).

Q19, `5a44a408`. The shell host's read-terminal flag is a keyword argument of `_read`, computed from the request in `answer`; the instance attribute is gone; the host tests' spies pass the keyword on (READ).

Q24, `d946bd08`. The module-level set of warned policy names is gone; each `Policy` holds a private warn-once field excluded from equality and repr (READ). `test_the_loop_hold_warning_is_given_once_per_policy_object_not_per_name` gives warnings 1, 0, 1 for the first object twice and a second object of the same name; it gave 1, 0, 0 before (EXECUTED).

Q28, `dc30594c`. The 188-line Rust test is two tests, a completed terminal plain cat marks its open (7 cases) and a cat that is not the completed terminal marks no open (14 cases); the read tuple is the struct `Read`; the driver and the capture assertion are module-level helpers (READ). The first test now also asserts each case's output and its single read (READ). `statuses.rs` went from 11 tests to 12, and `cargo test -p vfs-shell -p vfs-shell-wasm` passed (EXECUTED).

R6, `54aa66ae`. The strict base64 decoder, its alphabet and length helpers have one public home, `vfs.mcp.strict_base64`, imported by `adapter.py` and `schemas.py` (READ). `_from_native_reply` is cut into `_strip_native_legacy` and a `_NativeAttacher` whose methods take, keep or attach each block, with the warnings in the same order (READ). `schemas.py` is public first and private last, and its output schema is built on first use instead of at import (READ). The held probes `c_held_inverse_adapter_hostile_replies`, `r04_r05_kind_tables_and_one_base64_decoder`, `r08_real_answers_against_the_derived_output_schema` and `r11_wire_budgets_forward_and_roundtrip` give the same output before and after (EXECUTED).

M6, `8468adbb`. The retention cutoff, the earliest UTC instant and the UTC normalizer live in `storage/backends/database/cutoffs.py`, which imports nothing from the storage; `trash.py` and `retention.py` import it and `trash.py`'s copy is gone (READ). The head branch of `destroy_plan` is kept, with a docstring saying it serves the `admits` pre-flight alone and answers in one bounded read the refusals the retention pass would give (READ). The shared rule refuses a negative period where `trash.py`'s copy did not; a stored period is validated non-negative when set, so the difference is not reachable (INFERRED from `retention.py`'s validator).

The spec for decision 4, `f1906cd9`: `agents/2026-12-11-specs-that-still-describe-mcp-resources-are-brought-up-to-date/spec.md` lists eleven specs with each stale line and what is no longer true, the lines that are still true, and the choice between a rewrite and a superseded mark (READ).

The Python 3.11 leg, `88752d4f`. Three cases of `test_a_hostile_json_reply_is_read_with_a_warning_and_projects_onward` parsed a JSON text nested 5,000 levels, which Python 3.11's decoder refuses with `RecursionError` before the adapter is reached. Each case is now a builder, and the deep ones build the same 5,000 levels in a loop; a new test pins that depth (READ). On Python 3.11.18 the file gave 3 failed and 14 passed before, and 18 passed after; on 3.13, 18 passed (EXECUTED, in a 3.11 environment holding the locked dependencies and the built abi3 extension). The adapter's scrub of a raw reply keeps its own stack, so nothing in it recurses per level (READ: `_scrubbed_reply` in `src/vfs/mcp/adapter.py`).

Checks. After the merge, `ruff check`, `ruff format --check` and `ty check` on `src/` and `tests/` are at zero (EXECUTED). `tests/mcp`, `tests/base`, `tests/shell`, `tests/lint`, `tests/storage/database`, `tests/storage/test_grants.py`, `tests/storage/test_calls.py` and the touched top-level test files gave 6,802 passed, and every changed line of `src/` was executed (EXECUTED, with coverage). Before the merge, `tests/storage` gave 4,193 passed and 12 skipped on the baseline and the same after the cleanups (EXECUTED). No collected count fell: `tests/mcp` 1,261 to 1,290, `tests/base` 1,549 to 1,568, `tests/shell` 1,337 to 1,345, `tests/test_judging.py` 11 to 12, `tests/lint` 55 to 55, the rises including the merged commits (EXECUTED). The docs export exits 0 with 138 names (EXECUTED). The held probes that still import give the same output before and after, the rights matrix included; `c_held_policy_failures_batch_statements_uri_codec` and `c_held_wire_budgets_forward_and_roundtrip` stop at the same import of a removed name on both trees (EXECUTED). The whole suite and the Postgres legs were not run here; the pull request's CI is the gate for them.

## What was done in wave 2

Wave 2 was built on the branch `pr130-lows`, level with `policy-allow-deny-and-mcp-serving` at `e54e266f`, one commit per item, S13 and S17 together (EXECUTED: `git log`).

| Old name | New name | Commit |
|---|---|---|
| `Step.paths`, the derived tuple of every path a step reaches | `Step.reach` | `c8e966c3` |
| `targets` on the read, stat, versions, ls, chmod, edit, delete, restore and traverse steps | `paths` | `c8e966c3` |
| `roots` on the glob, grep and search steps | `paths` | `c8e966c3` |
| private `_targets`, `_paths_of`, `_raw_paths_of` in `steps.py` | `_batch_paths`, `_reach_of`, `_raw_reach_of` | `c8e966c3` |
| bare `str` revision parameters and revision sets in `vfs.mcp` | `vfs.mcp.adapter.Revision`, a `Literal` of the five placed revisions, and `revision_of` | `df0fcc02` |
| private `_require_known_revision` in `schemas.py` | removed; `revision_of` does its work | `df0fcc02` |
| module `vfs.mcp.cli`, test file `tests/mcp/test_cli.py` | `vfs.mcp.line_tool`, `tests/mcp/test_line_tool.py` | `2ac3bca5` |
| `vfs.mcp.router_from_url` | `vfs.mcp.kernel_from_url` | `2ac3bca5` |
| `vfs.mcp.adapter.from_call_tool_result` and the 39 private names only it used | `vfs.mcp.testing.from_call_tool_result`, exported from no `__all__` | `526036f7` |
| `vfs.judging.refused`; `results_refused`, judging's import name for `vfs.results.refused` | `vfs.judging.policy_refusal`; `refused` | `fa40bd4f` |
| `vfs.decisions.log` | `vfs.decisions._log` | `fa40bd4f` |

S13 and S17, `c8e966c3`. The step field a verb calls `paths` is `paths` on the step, and the derived tuple is `reach` (READ). Fields with a closed set of values take the verb's own alias, with no second copy: `case_mode` is `CaseMode`, the glob `kind` is `ObjectKind | None`, `output_mode` is `GrepOutputMode`, `level` is `GrantLevel`, `posture` is `Posture`, `provenance` is `AuthoredProvenance` (READ). `AuthoredProvenance = Literal["user", "agent", "system"]` is a new public name in `vfs.ops`, exported from `vfs`, because the edge verbs typed `provenance` as `str` and no alias existed; the edge verbs of `base.py`, `sync.py`, `session.py` and `sync_session.py` now take it (READ). `traverse.method` stays `str`, as the verb types it (READ). The steps reference, the planned-api page, the interrupt how-to, the glossary and the operations page are updated (READ). `test_a_field_with_choices_is_typed_as_its_verbs_parameter_is` and `test_the_paths_parameter_keeps_its_name_on_the_step` were seen failing first; `test_paths_parameters_are_renamed_off_step_paths` pinned the old mapping and is replaced by the second (EXECUTED). The params fixture did not change, since the parameter names did not (EXECUTED: `tests/test_params.py` 172 passed).

S15, `df0fcc02`. `Revision` is a `Literal`, so the wire values are the strings they were (READ). `revision_of(text)` returns the text as a `Revision` or raises; the serving handlers pass the negotiated version through it once (READ). `test_a_revision_is_one_of_the_placed_revisions` and `test_every_function_that_takes_a_revision_takes_a_revision_type` were added; tests that pass a deliberately unknown revision cast it (EXECUTED).

S20, `2ac3bca5`. Of the three things called `cli`, the module `vfs.mcp.cli` is renamed, to `vfs.mcp.line_tool`, for the one shell line its tool runs; its docstring says the `vfs` command is `vfs.cli` (READ). The command module `vfs.cli` is not renamed, because the console script `vfs = "vfs.cli:main"` names it and wave 3 moves the serve command out of it; the wire tool `cli`, `CLI_TOOL_NAME`, `call_cli` and `cli_tool_definition` are not renamed, because the tool's wire name may not change and those names say which tool they serve (INFERRED). `kernel_from_url`'s docstring says it builds the kernel, an `AsyncVirtualFileSystem` (READ). `documentation/how-to/expose-over-mcp.md`, `docs/how-to/expose-over-mcp.md` and the tests are updated; `router_from_url` is still named in `context/standards/roadmap.md:881` and one roadmap audit under `context/research/`, which take no new work (EXECUTED: `git grep`).

S8, `526036f7`. `src/vfs/mcp/testing.py` holds `from_call_tool_result` and every private name only it used; `adapter.py` went from 2,309 to 1,265 lines (EXECUTED: `wc -l`). `testing.py` imports nine names it shares with the forward half from `adapter.py`, seven of them private (`_META_PATH`, `_META_ROW`, `_META_VERSION`, `_compact_bytes`, `_json_safe`, `_model_to_dict`, `_truncated_warning`, with `DEFAULT_BUDGETS` and `WireBudgets`); wave 3 decides where a helper two modules share is public (READ). `7c39d309` adds `test_the_testing_module_names_its_extra_when_mcp_types_is_missing`, since the new module carries the adapter's import guard and no test ran it (EXECUTED: lines 29 to 31 of `testing.py` executed after, not before).

Q27, `0a9a8a06`. Each raise that answered a value of the wrong type with `ValueError` now raises `TypeError`; a value of the right type that is refused still raises `ValueError` (READ). The changed raises (READ, each pinned by a test seen failing first, 19 failing in all, EXECUTED):
- `vfs.mcp.adapter.revision_of`, and through it `to_call_tool_result` and the schema builders: a revision that is not a `str` raises `TypeError` (it raised `ValueError` as an unknown revision); unknown text still raises `ValueError`.
- `StdioTransport`: an `authority` that is not an `Authority`.
- `HttpTransport`: a `token_verifier` that is not a `TokenVerifier`; a `host` that is not a `str` (a blank `str` still raises `ValueError`); a `port` that is not an `int`, `bool` included (an `int` out of 0 to 65535 still raises `ValueError`); an `allow_anonymous` that is not a `bool`; an `actor_for_client` that is not callable.
- The options both transports share: an `allow_open` that is not a `bool`; `budgets` that is not a `WireBudgets`.
- The tool list: `tools` given as `bytes` or as a non-collection; an item of it that is not a `str`.
- `serve` and `http_app`: an `fs` that is not an `AsyncVirtualFileSystem`.
- `http_app`: a `transport` that is not an `HttpTransport`.
- `serve`'s transport argument: a `str` naming no transport still raises `ValueError`; a value that is neither a `str` nor a transport raises `TypeError`.

`documentation/how-to/expose-over-mcp.md` says which error each kind of bad value raises (READ). `context/standards/how-we-code.md:24` says "A constructor argument raises ValueError at construction"; that line and this rule now differ for a constructor argument of the wrong type (INFERRED). The held probe `r06` labels its two `http_app` lines BROKEN after this commit, because it expects `ValueError` where a wrong type is now `TypeError`; every other line of it holds, with `TypeError` in the message where the rule says (EXECUTED).

Q23, `fa40bd4f`. The finding names `_log` for the decisions logger, and `policy_refusal` is the name taken for judging's refusal builder so that it no longer shares `refused` with `vfs.results` (READ). The logger stays in `vfs.decisions` and judging imports it, because the logging lint lets a module name only its own logger, and moving it would change the logger name policy failures are logged under (READ: `test_vfs_prints_nothing_and_each_logger_is_its_modules_own`). `vfs serve` and `vfs sh` strip the `--as` name once and compare the stripped name with both the system name and the anonymous one (READ: `_parse_principal_authority`). Inputs that change (EXECUTED: `test_a_name_is_stripped_before_it_is_compared_with_the_anonymous_name` and the usage case `actor-with-padded-anon`, 4 failing before): `--as " anon "`, `--as "anon\n"` and `--as "\tanon"` were a user of that padded name and are now the anonymous caller; `--as " anon\t" --actor svc` was served and is now refused with exit 64, as `--as anon --actor svc` is. Any other name, `" alice "` included, is passed on as given (READ).

Q3, `cd95a5e2`. `AsyncVirtualFileSystem._admit_and_dispatch` admits a plan, sends each kept slot to a dispatch callable, and merges every answer in plan order; the grouped-paths, pair, entry-batch and edge-batch routes call it, and the pair route's cross-mount part is one more slot merged after the kept ones, as before (READ). No test file changed in the commit (EXECUTED: `git show --stat`). `tests/base` gave 1,568 passed, including `test_dispatch.py` and `test_policies.py`; the statement-count files `tests/storage/test_conformance.py`, `tests/storage/test_memory.py`, `tests/storage/test_calls.py`, `tests/storage/database/test_slices.py`, `tests/storage/database/test_topology.py` and `tests/shell/test_engines.py` gave 1,732 passed and 12 skipped (EXECUTED).

Q25, `db3ad454`. The `serve()` docstring says the transport's bearer check runs before any JSON-RPC is read and returns HTTP 401, and that the member refusals fail the tool call's own check with JSON-RPC `-32602`; "Layer 1" and "Layer 2" are gone from `src/` (EXECUTED: `git grep`). The how-to page keeps its "Layer 1 vs Layer 2 refusals" bullet, which defines both terms where it uses them (READ).

Collected tests, before and after (EXECUTED: `--collect-only`): `tests/mcp` 1,290 and 1,297; `tests/base` 1,568 and 1,568; `tests/shell` 1,345 and 1,345; `tests/lint` 55 and 55; `tests/scripts` 110 and 110; `tests/test_steps.py` 46 and 47; `tests/test_params.py` 172 and 172; `tests/test_cli.py` 117 and 121; `tests/test_decisions.py` 13 and 13; `tests/test_judging.py` 12 and 12; `tests/test_package.py` 12 and 12; `tests/test_url.py` 24 and 24. No count fell.

Checks (EXECUTED). `ruff check`, `ruff format --check` and `ty check` on `src/` and `tests/` are at zero; `tests/lint` gave 55 passed. `tests/mcp`, `tests/shell`, `tests/test_steps.py`, `tests/test_params.py`, `tests/test_cli.py`, `tests/test_decisions.py`, `tests/test_judging.py`, `tests/test_package.py`, `tests/scripts`, `tests/test_url.py` and `tests/test_sync.py` gave 3,363 passed before `7c39d309`, whose file `tests/mcp/test_inverse.py` then gave 111 passed. A coverage run of `tests/mcp`, `tests/base` and the touched top-level files, 3,253 passed, executed every changed line of `src/`; the lines it left unrun in `base.py` (1540 to 1633) are outside the diff, and those in `testing.py` (29 to 31) are run by `7c39d309`. The docs export gave 139 names and 875 members and exited 0, one name more than before, `AuthoredProvenance`. `scripts/docs.sh check`, run on an archive of the branch, built the site, `svelte-check` found 0 errors and the build tests gave 23 passed; the 20 browser tests did not start, because the headless Chromium binary is not installed on the machine.

Held probes (EXECUTED). `m02`, `r06` apart from the two `http_app` lines named under Q27, and `r09` give the output they gave before. `m01` and `r02b` read `step.paths` as the derived tuple, which is now `step.reach`; `r11` imports `from_call_tool_result` from `vfs.mcp.adapter`, which is now `vfs.mcp.testing`. The probes are unchanged; copies in which only those names were substituted give output identical to before, `m02` shows the rights matrix unchanged, and so every held property still holds.

Left undone. The parts of S13 that name `acts_on` and `root_seq`, the other names in Q23 (the type variables, the adapter's abbreviations, the middleware's two attributes), and the parts of Q27 other than the raise rule are not in this wave's decisions and were not built (READ). No Rust was edited.
