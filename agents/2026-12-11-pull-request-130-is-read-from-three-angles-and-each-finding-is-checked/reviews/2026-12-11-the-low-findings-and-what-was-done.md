# The Low findings of pull request 130 and what was done with each

This record covers every Low finding raised on pull request 130: the 29 Lows of the three reviews (S, Q and C), the Lows R4 to R7 of the re-review of the fix commits, the gaps it found under F3, F4, F12 and F18, and M6 of the check of the merge with `dev`. The re-review and the merge check are not in this tree; they are named here by title. The work was built on `policy-allow-deny-and-mcp-serving` at `5ddad661`. Each claim is labelled EXECUTED (a command or probe was run), READ (the code or a document was read) or INFERRED (reasoned from what was read).

Regions another fix in flight was changing were left alone: trash-address step construction in `src/vfs/steps.py` and its callers in `base.py`, `_route_pairs` and `_route_restore_to` in `base.py`, the keyword handling at the top of `serve()` in `src/vfs/mcp/serve.py`, and the `versions` paging key in `src/vfs/mcp/adapter.py`. A Low that can be fixed only inside one of them is listed under the decisions.

## Triage

The status is the one found at `5ddad661`, before the commits below. STANDS means the finding was still true there; ALREADY FIXED means an earlier commit had closed it; MOOT means the code it names is gone or the point no longer applies. Of the 29 Lows of the three reviews, 28 STAND and 1 is ALREADY FIXED (S5, by F3, whose leftover name is carried by R6); none is MOOT as a whole, though one part of Q23 (`resources.py`) is MOOT and one part of Q25 (numbered step comments) is ALREADY FIXED. The re-review's R4, R5, R6 and R7, the F12 gap and the merge check's M6 all STAND; the F3, F4 and F18 gaps are the same points as R6, R5 and R7. In all: 34 STAND, 1 ALREADY FIXED, 0 MOOT.

| Finding | Status at `5ddad661` | Evidence | Done |
|---|---|---|---|
| S2, the step is a third description of a call | STANDS | READ: 28 `call: dict[str, object] =` sites in `base.py`; `call["cwd"]` patched at `base.py:2340` | One redundant patch removed (Q2); the rest left for a decision |
| S4, two storage protocols, MCP calls a storage directly | STANDS | READ: `serve.py:388-396` asks each storage for `open_postures()` | Left for a decision |
| S5, the admission seam returns a success in a field named `refusal` | ALREADY FIXED by F3, residue STANDS | READ: `_Admitted` holds `answer`, `kept`, `settled`; `_merge_slots` at `base.py:3763` still named its argument `proof_refusals` | Residue fixed |
| S7, `adapter.py` is three modules and reaches into private names of `vfs.results` | STANDS | READ: 2,283 lines; imports `_hint_of`, `_sanitize_bytes`, `_sanitize_error_bytes` from `vfs.results.*` | Left for a decision |
| S8, `from_call_tool_result` has no consumer in the package | STANDS | READ: no call outside `adapter.py` in `src/` | Left for a decision; C3's fix hardens it |
| S10, two server builders; wire rules in the transport handler | ALREADY FIXED in part by F7; placement STANDS | READ: one `_build_http_app`; the per-call rules stay in the handler in `serve.py` | Left for a decision |
| S11, the `vfs` command owns MCP serving | STANDS | READ: `src/vfs/mcp/__main__.py:7` imports `vfs.cli._main_serve` | Left for a decision |
| S13, step classes rename `paths` to `targets` and `roots` | STANDS | READ: `steps.py:155` `_targets()`, fields at `:273`, `:298`, `:308`, `:321` | Left for a decision |
| S15, a protocol revision is a bare string tested against three sets | STANDS | READ: `adapter.py:128-134`, `schemas.py:51` | Containment pinned by a test; the type left for a decision |
| S17, step fields typed `str` where the verb has a literal type | STANDS | READ: `steps.py:556`, `:575` (`case_mode: str`) | Left for a decision |
| S18, which actor a token names is decided in two places | STANDS | READ: `cli.py:21` and `serve.py:70` import the private `_principal_id` | Left for a decision |
| S20, three things named `cli`; "router" for the kernel | STANDS | READ: `base.py:2255` `cli`, `vfs.shell.host.run_cli`, the `vfs` command; `url.py` `router_from_url` | Left for a decision |
| Q2, every verb states its arguments twice; six sites patch the dict | STANDS | READ: `base.py:975` rewrote `call["range"]` after the gate | The range patch removed; the rest left with S2 |
| Q3, four batch routes repeat the admit, dispatch and merge tail | STANDS | READ: `_merge_slots` called at `base.py:2738`, `:3233`, `:3337`, `:3434`; one route is `_route_pairs` | Left for a decision (one route is in a region another fix holds) |
| Q8, private names reached across packages | STANDS | READ: as S7 and S18 | Left for a decision |
| Q15, `_paths_of` is a type switch closed by an `assert`; the checklist omits it | STANDS for the checklist; the switch is in the trash region | READ: `steps.py:1-19`, `:855-910` | Checklist and noqa reasons fixed; the switch left |
| Q17, a verb's keyword list in five places; identity `_keyed_*` functions | STANDS in part | READ: one `_keyed_payload` remains (`backend.py:1933`); typed calls replaced the rest | R4's pin added; the five places left for a decision |
| Q18, the judgement functions are not uniform | STANDS | READ: 14 `judge_*` in `judgements.py:169-506` | Left for a decision |
| Q19, `_Host` passes an argument to `_read` through a flag on `self` | STANDS | READ: `host.py` `_next_read_terminal` at `:548`, `:586`, `:590`, `:620-621` | Left for a decision |
| Q23, names that say something else | STANDS in part; `resources.py` MOOT (removed) | READ: `serve.py:541-542` held the app as `inner` and `_app`; `decisions.py:28` public `log`; `judging.refused` beside `results.refused`; `cli.py:244` strips before the system name only | The doubled app attribute fixed; the rest left |
| Q24, `judging.py`: a stringly field, a repeated log-and-refuse pair, global state | STANDS | READ: `judging.py:33`, `:63-99`, `:24` | Field typed and pair folded; the global left |
| Q25, undefined terms, numbered step comments, missing docstrings | ALREADY FIXED for the step comments; STANDS for "Layer 2" and docstrings | READ: `serve.py:17`, `:31`, `:233`, `:247`; adapter block decoders at `:2048-2145` | Module docstring and decoder docstrings fixed; `serve()` docstring left |
| Q26, small repeated blocks | STANDS | READ: the log-and-refuse pair in `judging.py`; the rest across `adapter.py` | The `judging.py` repeat fixed; the rest left |
| Q27, sibling modules disagree on small conventions | STANDS | READ: `cli.py:21-30` put `TYPE_CHECKING` before first-party imports; TypeError against ValueError across modules | Import order fixed; the error type left |
| Q28, the Rust test is one 188-line function that decodes a tuple by position | STANDS | READ: `crates/vfs-shell/tests/statuses.rs`, a three-line comment at `:273-275` | Comment fitted to two lines; the split left |
| C3, the inverse adapter raises on hostile replies | STANDS | EXECUTED: probe c3 raised | Fixed |
| C4, a registered policy doubles a refusal | STANDS | EXECUTED: probe c4, 17 lines of the rights matrix differ | Fixed |
| C5, another caller's session can be ended | STANDS | EXECUTED: probe c5, DELETE answered 200 | Fixed |
| C6, a database URL the engine refuses exits 1 with a traceback | STANDS | EXECUTED: probe c6, 7 runs end in a traceback | Fixed for SQLite; Postgres left |
| R4, no test pins a typed call's defaults to its verb's | STANDS | READ: no test in `tests/storage` compared them | Fixed |
| R5, `_convert_field` ends in identity, not `assert_never` | STANDS | EXECUTED: probe r04_r05 | Fixed |
| R6, residues: `_merge_slots` naming, `_from_native_reply` length, `schemas.py` layout and private import, three exported names on no page, stale specs | STANDS | READ: as listed | Naming and documentation fixed; the rest left |
| R7, two multi-part tests in the contract classes | STANDS | READ: `replay_contract.py:461`, `grants_contract.py:1587` | Fixed |
| F12 gap, decoders without docstrings, `_from_native_reply` 159 lines | STANDS | READ: `adapter.py:2048-2145`, `:1796` | Docstrings fixed; the length left |
| M6, residues of the merge | STANDS | READ: `test_judgement_answers.py:1-9`, `:266`, `:275`; `test_trash.py:1987`, `:1994`; `trash.py:565` | Text fixed; the duplicated cutoff left |

## What was fixed

Each commit ends with the two attribution lines. Every behaviour fix was written test first, and the test or probe was seen failing before the fix.

- `1c993e2f`, C4. EXECUTED: `_admit` in `base.py` deduplicates a proof's errors with `Outcome.merge` before refusing the slot. New `tests/base/test_policy_refusal_parity.py`. Before: probe c4 showed batch `mkedge` 1 error becoming 2 and chained `copy` 3 becoming 4 under an allow-all policy, and the held rights matrix differed in 17 of 1,590 lines. After: probe c4 prints "C4 not reproduced", 0 lines differ, and the held parity differential prints "calls 484 diffs 0".
- `2c77bbfa`, C6. EXECUTED: `router_from_url` turns SQLAlchemy's `ArgumentError` into `ValueError`, which the commands map to exit 78. Tests in `tests/test_url.py` and a parametrized test over `sh`, `rebuild` and `serve` in `tests/test_cli.py`. Before: the three SQLite rows of probe c6 exited 1 with a traceback. After: they exit 78; `url.py` is fully covered.
- `3f243e77`, C5. EXECUTED: the HTTP middleware sets `scope["user"]` to an `AuthenticatedUser` that names the caller's subjects, so the SDK's own session-owner check runs. New `tests/mcp/test_sessions.py` (5 tests); two tests in `tests/mcp/test_serve.py` now open one session per subject; a bullet in `documentation/how-to/expose-over-mcp.md`. Before: a second caller's DELETE answered 200. After: an adapted probe prints "C5 not reproduced".
- `e219821a`, the `_REQUEST_AUTH` fallback. EXECUTED: the context variable is removed and a handler reads its caller only from the request scope, else answers -32603. Two tests replace the one that set the variable. `tests/mcp` passed 1,192, and four held probes printed the same output before and after.
- `463d63bc`, C3. EXECUTED: a raw mapping is copied with lone surrogates replaced by U+FFFD and containers cut below 200 levels, with one warning. New `tests/mcp/test_inverse_hostile.py` (17 tests). Before: probe c3 raised. After: it prints "C3 not reproduced" and the held inverse probe prints "exceptions: 0".
- `6ab594b5`, R5. EXECUTED: `_convert_field` lists its identity kinds and ends in `assert_never`. Two tests in `tests/test_params.py`; probe r04_r05 reports 0 broken.
- `4b21da6c`, R4. EXECUTED: new `tests/storage/test_calls.py`, 32 tests holding that each typed call's fields and defaults equal the keyword-only parameters of its verb and its judgement. Mutation: `DeleteCall.cascade` defaulted to False turned 2 tests red; the file was restored from a copy.
- `8c52bc64`, R7. EXECUTED: the 340-line admits test became 13 tests over `_admit_world`, and the six-part lookup test became 13 tests over `_team`, every assertion kept and one self-comparison dropped. `tests/storage/test_conformance.py` and `tests/storage/database/test_replays.py`: 1,672 passed, 12 skipped.
- `c55aea87`, S5 residue, Q23 in part, Q25 in part, Q27 in part. READ and EXECUTED: `_merge_slots` takes `refusals`, the middleware holds its app once, the module docstring no longer says "Layer 1" and "Layer 2", and `cli.py` puts `TYPE_CHECKING` after its imports. 2,791 tests in `tests/mcp`, `tests/base` and `tests/test_cli.py` passed. `ca091450` casts the one test that swaps in a bare ASGI callable, which `ty` reported.
- `06da3321`, Q24 and Q26 in part. EXECUTED: `Refusal.failed` is a `Literal` of `raised`, `returned` and `timeout`, and two helpers log and build the refusal in place of five repeated pairs. The log messages and the errors are unchanged. `judging.py` is fully covered by `tests/test_judging.py` with `tests/base/test_policies.py`.
- `8a55fa45`, M6 text. EXECUTED: the judgement-answer module docstring, a test name that kept the destroy-only read and one that named a pull request number, and two trash comments naming `destroy_plan`. 129 tests passed.
- `53331dda`, Q2 in part. EXECUTED: `read()` no longer writes the `ByteRange` back into its call dict. A probe with a `ReadStep` policy saw `ByteRange(offset=0, length=5)` with and without the line.
- `ea005804`, R6 in part and Q15 in part. READ: the MCP how-to has a section on `HttpTransport`, `StdioTransport` and `http_app`; the `steps.py` checklist names `_raw_paths_of` and `_SUBTREE_VERBS`; each runtime-import noqa mark gives its reason, which is that `get_type_hints` resolves step annotations (`tests/test_steps.py:192`).
- `60423254`, S15 in part. EXECUTED: a test holds that the structured revisions are annotated and the annotated revisions are known. Mutation: dropping `2026-07-28` from the annotated set turned it red; the file was restored from a copy.
- `79e037b2`, F12 gap and Q28 in part. READ: one-line docstrings on the six foreign block decoders; the three-line Rust comment fitted to two. 127 inverse adapter tests passed.

## What was left for a decision

- C6 on Postgres: four query-option URLs fail at first connect, after the router is built, and still end in a traceback. Choices: validate the options when the router is built, or map the driver's first-connect errors to exit 78 in each command.
- C5 binding: a session is bound to the caller's subjects, not to its actor. Choices: keep it, so one person's agents share a session, or add the actor so each service gets its own.
- S2, Q2, Q17: arguments stated as a dict and as keywords. Choices: build the step from the keywords once and route it, or keep the dict and generate it from the step class.
- S4: one storage protocol for MCP's posture check, or a kernel method that answers it.
- S7, Q8, S18: split `adapter.py` into the forward half, the inverse half and the budgets, and make the shared helpers public where they live, or keep one file.
- S8: keep `from_call_tool_result` public with no consumer, or move it to a testing module.
- S10 and S11: move the per-call wire rules out of the transport handler, and the serve command out of `vfs.cli` into `vfs.mcp`.
- S13, S17: rename the step fields to `paths`, and type them with the verbs' literal types; both change public step classes.
- S15: a `Revision` type in place of bare strings.
- S20: rename one of the three `cli`s and say "kernel" in the constructor.
- Q3: one batch tail helper; one of the four routes is `_route_pairs`, which another fix holds.
- Q18: one shape for the judgement functions.
- Q19: pass the read-terminal flag as an argument to `_read`.
- Q23: `decisions.log` public, `judging.refused` against `results.refused`; and `cli.py:244` strips before comparing with the system name but not the anonymous one, so changing it changes which inputs are refused.
- Q24: the module-global `_HELD_LOOP_WARNED`.
- Q25: "Layer 2" in the `serve()` docstring sits beside the keyword region another fix holds.
- Q27: TypeError against ValueError for a bad argument across sibling modules; changing either side changes what a caller catches.
- Q28: split the 188-line Rust test and name its tuple.
- R6: `_from_native_reply` at 159 lines; `schemas.py` private builders above public ones and its import of `_decode_strict_base64` from `adapter.py`.
- M6: `trash._retention_cutoff` repeats `retention.retention_cutoff`, and `retention.py` imports `trash`, so one copy needs a move; `destroy_plan`'s head branch serves `admits` only; the probe r08 plans no `versions` call and is not in this tree.
- The specs under `agents/` that still describe resources and links, and the one that cites two removed test names, are left as written.

## Checks run

- EXECUTED: `ruff check src/ tests/` passed; `ruff format --check src/ tests/` reported 469 files formatted; `ty check src/ tests/` passed after `ca091450`.
- EXECUTED: `pytest tests/lint`, 55 passed.
- EXECUTED: the touched tests, `tests/mcp`, `tests/base`, `tests/test_cli.py`, `tests/test_steps.py`, `tests/test_params.py`, `tests/test_url.py`, `tests/test_judging.py`, `tests/test_decisions.py`, `tests/storage/database/test_trash.py`, `tests/storage/database/test_judgement_answers.py`, `tests/storage/test_calls.py`, `tests/storage/test_conformance.py` and `tests/storage/database/test_replays.py`: 4,864 passed and 12 skipped in 532 seconds at two workers.
- EXECUTED: coverage of the changed source lines: a run of `tests/mcp`, `tests/base` and the CLI, URL, step, param, judging and decision tests (3,031 passed) executed every changed statement of `src/` since `5ddad661`, 106 in all across `base.py`, `judging.py`, `mcp/adapter.py`, `mcp/serve.py`, `steps.py` and `url.py`, with none missed.
- EXECUTED: `scripts/docs_export.py` exported 138 names and 874 members and exited 0.
- EXECUTED: after the fixes, `origin/policy-allow-deny-and-mcp-serving` had moved ten commits past `5ddad661` (through `ce0dab41`) and was merged. Two import blocks conflicted: in `serve.py` the remote kept `ContextVar`, which nothing uses once the request-auth context variable is gone, and added `MISSING`, `fields` and `replace`, which are kept; in `steps.py` both the remote's `Callable` and `InitVar` and the reasons on the noqa marks are kept. On the merged tree `ruff check`, `ruff format --check` and `ty check` pass, and the lint tests with the touched tests give 5,016 passed and 12 skipped.
