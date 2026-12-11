# Check of the merge with dev on pull request 130

This record checks two commits on the branch `policy-allow-deny-and-mcp-serving`: the merge `442f20cb` (parents `c12401fc`, the pull request side, written P1, and `85936954`, `dev` at "A file's history is complete and a write is safe (#129)", written P2; merge base `4cfbc4a2`) and the follow-up `072b00de` "Keep vfs-shell machine below programs for terminal_capture". It asks five things: whether the merge kept what each side built, whether the files only the pull request had changed were edited in the merge for a sound reason, whether [the fix record](2026-12-11-fixes-to-make-before-merge.md) still holds as [the re-review](2026-12-11-re-review-of-the-fix-commits.md) left it, whether the surface #129 added is judged by the policy layer, and whether the targeted tests and the lint are green.

Labels: EXECUTED means a command ran for this record and its output is quoted; READ means the cited file and line were read; INFERRED means reasoning. The worktree of the merged head `072b00de` is written WT; every probe runs as `cd WT && uv run --no-sync python <probe path>`. Line numbers are those of `072b00de`.

## What was checked and what was not reached

- Read: `git show --remerge-diff 442f20cb` in full (40 files, 2,423 lines added, 2,964 removed), each source file beside `git diff P1 442f20cb` and `git diff P2 442f20cb`; the diff of `072b00de`; the policy page `documentation/reference/python-api/policies.md`.
- Run for the dropped-line question: a script that lists every line P1 or P2 added over the merge base that is absent from the merged file, for `src/` (EXECUTED); every such line is accounted for by a rewrite named in the next section.
- Run for the fix record: eight of the nine probes in [probes-re-review](../probes-re-review/); `cargo test -p vfs-shell -p vfs-shell-wasm`; the held rights matrix `probes/c_held_rights_matrix_dev_against_pull_request.py` with P2's sources against the merged head.
- Run for the new surface: four new probes in [probes-merge-check](../probes-merge-check/). P2's tree was rebuilt from `git archive 85936954` and run with the merged head's interpreter and extension, so every "dev against the merge" below is two executions.
- Run for the tests: the targeted test files, `tests/test_cli.py`, three mutants of `src/vfs/base.py` in a scratch copy of the tree, the three lint commands; the CI result of `072b00de` was read through the REST interface and the logs of the four failing jobs were downloaded.
- Engine: every local run was on SQLite or the in-memory storage. No Postgres was available. The CI conformance legs on Postgres 15, 16, 17, 18, 19 and 19 with psycopg are green on `072b00de` (EXECUTED, check runs read). No finding below turns on the engine: M1 is a test pin, M2 and M4 are in the router before any storage is called, M3 is in the MCP adapter.
- Not reached: Postgres locally; the whole suite locally (CI ran it); Python 3.11, 3.12 and 3.14 locally; `scripts/docs.sh check`; the probe `r18` (it needs an older tree); the `--release` cargo profile CI uses (the local run was the debug profile); a line-by-line read of the files only `dev` changed (they are byte-identical to `dev`). The whole suite was not run in one piece locally, but the targeted run and a second run of `tests/` outside `tests/storage`, `tests/mcp` and `tests/base` were, and CI ran all of it.

## The hand resolutions, file by file

Every entry is READ from the remerge-diff and the two parent diffs unless it says otherwise.

- `src/vfs/base.py`: kept both sides. The `read` call gains `verify` and `version`; `versions` and `accept_body` pass their call to `_route_single`, so each builds a step; `restore` gains `to` and `parents`; `move` and `copy` gain `replace`, `if_vid(s)` and `if_dest_vid(s)`. The pull request's `_route_two_path`, `_coerce_two_path`, `_closed`, `_invalid_path` and `_gated` are removed and dev's `pairs.py` and `mounts.py` helpers take their place; nothing those five did is lost, because `_route_pairs` (3104-3232) was rewritten in the merge to wrap dev's plan in the pull request's admit path. Three pieces of new logic were written in the merge: `_route_restore_to` now calls `_admit("restore", ...)` (1555-1558); `_route_pairs` admits the in-mount groups as plan slots and passes `has_extra=bool(plan.cross_groups)` (3206-3208), which keeps `_admit` from answering early when no in-mount slot is kept (2571); `_narrow_batch_call` narrows `if_vids` and `if_dest_vids` by destination site. The second piece is finding M2; none of the three is pinned by a test (M5).
- `src/vfs/params.py`: kept both sides. Dev's hand-written parameter table is dropped and the pull request's `build_params()` is kept; `_check_version_key` is added to the value checkers. The table the step classes build equals dev's hand table (EXECUTED, m04: `dev: params equal tests/fixtures/params/table.json: 28 verbs against 28; differing=[]`, and the same line for the merged head).
- `src/vfs/storage/backends/database/backend.py`: kept both sides. `write`, `chmod` and `edit` keep the pull request's judges and take dev's `_execute_locked_write` and `BodyCheck`; `restore` builds `RestoreCall(path, paths, to, parents, if_vids)` and goes through a new `restore_prelude`; `destroy` at a trash path keeps the pull request's judge and at the trash head runs dev's `run_retention`; `accept_body` goes through `accept_body_prelude`; `move` and `copy` are keyed in `_execute_transfer` with `transfer_prelude`; `_keyed_payload` gains `to`, `parents`, `replace` and `if_dest_vids`, so a replay key covers the new arguments.
- `src/vfs/storage/backends/database/trash.py`: kept both sides, with a residue. `restore_plan` is dev's three phases (`_read_reached`, `_judge_targets`, `_plan_restore`) and `restore_rows` serializes, judges and applies. `destroy_plan` is kept for `admits`; its head branch is no longer on the path a `destroy` call takes, and it now carries a private `_retention_cutoff` (565-571) that repeats `retention.retention_cutoff` (`retention.py:99`). Lines 570 and 618 of this file are run by no test (M1).
- `src/vfs/storage/backends/database/judgements.py`: see the next section; the permit clause of `judge_restore` takes dev's version, which is right because the merge base's clause equalled the pull request's, so only dev had changed it.
- `src/vfs/results/cut.py`, `src/vfs/results/render.py`: kept both sides: the pull request's indices, `accept` and `whole_blocks` beside dev's `footer`; dev's positional `Block(..., footer)` calls become `footer=`.
- `src/vfs/mounts.py`, `src/vfs/storage/protocol.py`, `src/vfs/storage/__init__.py`, `src/vfs/__init__.py`: unions of imports and exports; nothing dropped.
- `documentation/reference/python-api/storage.md`: counts moved from 16 to 17 changing calls and from eight to nine; new entries for the new call.
- `tests/storage/database/test_authorized.py`, `tests/storage/database/test_races.py`: the removed lines are a monkeypatch target; it moved from `judgements_module.admit_destinations` to `authorized_module.admit_destinations`, where dev's `gate_transfer` now calls it. The behaviour is still pinned by the same tests; not weakened.
- `tests/models/test_models.py`: `is_snapshot=True` is dropped because dev removed the field; no behaviour of the pull request was pinned by it.
- `tests/storage/database/test_judgement_answers.py`: the two special-case assertions for `destroy_head_open_ok` and `destroy_head_expired_below_open` are replaced by exact equality with the regenerated fixture, which is at least as strict (EXECUTED, m04: `the refused retention pass at the trash head issues reads only: statements=['SELECT', ... 12 of them]`). The module docstring was not updated: it still describes "the single bounded SELECT" exception and "16 mutating verbs" (M6). A new `test_admits_covers_pr129_preludes` is added.
- `tests/storage/database/test_trash.py`: the cutoff spy moves to `retention_module.retention_cutoff`; the plan assertion reads `judged.plan.judged.claims`; the room-overwrite test now expects three version rows. Comments still name `destroy_plan` for behaviour that now lives in `run_retention` (M6).
- `tests/mcp/test_serve.py`, `tests/mcp/test_schemas.py`: tool counts moved by one for the new `versions` tool (21 to 22, 22 to 23, 20 to 21). The same count in `tests/test_cli.py:874` was not moved (M1).
- `tests/mcp/test_inverse.py`: one case was weakened without a line of it changing. `test_native_unknown_op_infers_outcome_subclass_from_keys` uses `{"ops": ["versions"], ..., "rows": [...]}` (line 343) as its unknown verb with rows; `versions` is a real verb since the merge, so the case no longer reaches the inference from the `rows` key (EXECUTED: the same reply read back gives `Versions` for `ops=["versions"]` and `Rows[EntryRow]` for `ops=["future"]`; the test accepts both because it asserts `isinstance(restored, Rows)`). The behaviour, an unknown verb with rows reads back as rows, is now pinned nowhere (M1, part two).
- The other test files in the remerge-diff (`tests/test_steps.py`, `tests/base/test_policies.py`, `tests/storage/database/test_rights.py` and the rest) are unions or additions; no test was deleted.

No resolution was found that took one side of a hunk where both sides had made a real change.

## The files only the pull request had changed

The brief named ten. `comm` of `git diff --name-only c12401fc 442f20cb` against `git diff --name-only 4cfbc4a2 85936954` gives fourteen (EXECUTED): the ten, and `tests/mcp/test_schemas.py`, `tests/mcp/test_serve.py`, `tests/storage/database/test_judgement_answers.py` and `tests/test_steps.py`, which are covered in the section above. In every case the reason is the expected one: #129 added a verb or a parameter and the pull request's layer had to learn it.

- `src/vfs/steps.py` (80 added, 5 removed): a `version_key` kind; `ReadStep.verify` and `.version`; new `VersionsStep` and `AcceptBodyStep` (a `Mutation`); `RestoreStep.to` and `.parents`; `replace`, `if_dest_vid(s)` on `MoveStep` and `CopyStep`, `if_vid(s)` on `CopyStep`; `_raw_paths_of` adds `to` for restore, so a policy is shown the destination. Right. `strip_trash_head` (841-846) is unchanged, so R1's cause is still there.
- `src/vfs/storage/calls.py` (20, 2): `RestoreCall.to` and `.parents`, a new `AcceptBodyCall`, `replace` and `if_dest_vids` on `MoveCall` and `CopyCall`; `ChangingCall` has 17 members. Right (EXECUTED, r09: `CHANGING_CALL_TYPES covers WRITE_GATED_OPS: 17 of 17; difference=set()`, `KEYED_CALL_TYPES covers KEYED_OPS: 11 of 11`).
- `src/vfs/storage/backends/database/judgements.py` (129, 38): new `restore_prelude`, `transfer_prelude`, `accept_body_prelude`; `judge_restore` takes `to` and `parents`; `_judge_transfer` delegates to dev's `gate_transfer`; `admit_op` handles `AcceptBodyCall`. Right (EXECUTED: the held rights matrix, 1,590 lines from P2's sources and 1,590 from the merged head, is identical; m02, 925 lines each, 0 differ).
- `src/vfs/mcp/schemas.py` (27, 8): the `version_key` schema and parser and the tool descriptions, with a new `versions` tool. Right (EXECUTED, m03: `/mcp/verbs` lists 22 tools with `versions`, withholds `accept_body`, and every `structuredContent` validates against the listed output schema).
- `src/vfs/mcp/adapter.py` (10, 0): `Versions` is imported, `next_versions` is a data key, `_project_rows` copies `answer.next_versions` to the wire (724-727), `_select_native_class` infers `Versions` (1438-1439). The copy at 724-727 is finding M3. The new clause at 1438-1439 is covered by the new round-trip test; a side effect of the new verb's name leaves line 1441 run by no test (M1).
- `documentation/reference/python-api/steps.md` (6, 2): the count and the two new step entries. Right.
- `tests/base/test_policies.py` (2, 0): `accept_body` and `versions` are added to the list of verbs a system caller is shown to no policy for. Right, and thin: it is the only policy test of the new surface (M5).
- `tests/mcp/test_inverse.py` (31, 1): a round trip for a `Versions` answer. Right.
- `tests/fixtures/params/table.json`, `tests/fixtures/judgements/answers.json`: regenerated. Checked by `tests/test_params.py` and `tests/storage/database/test_judgement_answers.py`, both in the targeted run below, and by [m04](../probes-merge-check/m04_regenerated_fixtures_equal_what_dev_and_the_merge_answer.py) (EXECUTED, 0 broken): P2's own code and the merged code each give `params`, `rules` and `value_rules` equal to `table.json` (28, 16 and 6 verbs) and, for all 80 judgement cases, answers and statement sequences equal to `answers.json`. So the fixtures match the code, and the merged judgement path answers as dev's does. One limit: `cases that name a form #129 added (none means the fixture does not pin the new forms): []`.

## The fix record on the merged head

| Probe | Result on `c12401fc` (the re-review) | Result on `072b00de` (EXECUTED) |
|---|---|---|
| r01 served surface | 0 broken | 28 HOLDS, 0 BROKEN |
| r02 trash address and folder policies | 30 hold, 6 broken (the second-mount cases) | 30 HOLDS, 6 BROKEN, the same six |
| r02b non-root trash body through the shell line | broken (R1) | 3 HOLDS, `total: 6 broken` |
| r04_r05 kind tables and base64 | 1 broken (R5) | 37 HOLDS, 1 BROKEN, the same line |
| r06 public builder and transport values | 34 of 36 hold (R2) | 34 HOLDS, 2 BROKEN, the same two; the tool count in the line is now 22 |
| r08 answers against the output schema | 69 lines hold, 0 broken | 67 HOLDS, 1 BROKEN: `calls planned for 21 of 22 tools; unplanned=['versions']` |
| r09 typed calls agree with the verbs | 0 broken, 16 of 16 | 46 HOLDS, 0 BROKEN, 17 of 17 |
| r11 wire budgets | 7,140 forward cases, 0 over a bound | the same line: `7140 forward cases over 34 budget sets, 5 revisions, 21 answers: 0 kinds of reply over a declared bound` |
| r18 test counts | run | not run (needs the older tree) |

No probe failed to import. The one new BROKEN line, in r08, is a finding about the probe: its plan of calls predates the `versions` tool. [m03](../probes-merge-check/m03_versions_and_new_arguments_through_the_served_tools.py) covers that tool. The held rights matrix differs between the merged head without and with a policy in 17 lines, the same count as before the merge (the earlier Low, a repeated error record).

## R1, R2 and R3 on the merged head

- R1 (High): still present. EXECUTED, r02b: `F2 BROKEN: cli 'cat /work/.vfs/trash/contracts/old.md': exit=0 stdout='SECRET old.md\n' stderr=''`, and the same for `head -c 6`, `read`, `stat` and `restore`; `the step a policy is shown for /work/.vfs/trash/contracts/old.md holds the original path: paths=('/work/.vfs/trash/contracts/old.md',)`. The merge widened it by one form (M4).
- R2 (Medium): still present. EXECUTED, r06: `F6 BROKEN: serve(HttpTransport, authority=...): NO ERROR (served until cancelled)` and `serve(HttpTransport(...), tools={'read'}) narrows the served tools: /mcp lists ['cli'], /mcp/verbs lists 22 tools: the keyword is silently ignored`.
- R3 (Medium): fixed, and by moving code, not by loosening the rule. READ, `072b00de`: the executor's call `crate::programs::captures_terminal(&name)` is removed from `crates/vfs-shell/src/machine/exec/command.rs`, the function is removed from `programs/mod.rs`, and `programs::run` computes `sh.exec.terminal_capture && def.terminal_capture` into a private field that `Prog::is_terminal_capture` returns; 2 files, 4 lines added, 10 removed, nothing under `crates/vfs-shell/tests`. EXECUTED: `cargo test -p vfs-shell -p vfs-shell-wasm` exits 0, 30 `test result: ok` lines, 343 passed, 0 failed, `modules_form_a_strict_acyclic_dag ... ok`. CI's `shell` job is green.

## Dev's new surface under the policy layer

What #129 added (READ, `git diff 4cfbc4a2 85936954 --stat -- src/`): the `versions` verb and its answer, `read(version=, verify=)`, `restore(to=, parents=)`, `move` and `copy` with `replace=` and `if_dest_vid(s)=`, a copy of a file across mounts, the system-only `accept_body`, a sliced retention pass, and a `versions` builtin and `cp` across mounts in the shell.

- [m01](../probes-merge-check/m01_new_history_and_transfer_surface_under_a_folder_policy.py) registers a policy that refuses a folder and tries each new form by a named caller on the root mount and on a second mount (EXECUTED, 80 lines, 77 HOLDS, 1 broken). Refused with `vfs.permission_denied.policy` on both mounts: `read` with `version=`, `verify=False` and a range; `versions` by `path`, by `paths` and with `limit`; `restore(to=)` into and out of the folder, with `parents=True`; `copy` and `move` with `replace=True` and with `if_dest_vid`; a copy across mounts in both directions and as a batch; the shell's `versions`, `cp` and `mv -f`. The closed file is unchanged after all of them. The step a policy is shown holds both paths for a restore-to and for a copy across mounts. `accept_body` by a named caller is refused `vfs.permission_denied` before any policy. Each case has a control on an open folder that succeeds.
- The one broken line is R1's cause reaching a new form (M4).
- [m02](../probes-merge-check/m02_new_surface_matrix_dev_against_the_merge.py) runs 36 calls of the new surface at five held levels by five callers on P2's sources and on the merged head (EXECUTED): `dev against the merged head, no policy: 925 and 925 lines, 0 differ`; `the merged head without and with an allow-all policy: 925 and 925 lines, 0 differ`; 299 of the 925 lines are successes. So the merge changed no answer of the new surface, and an allowing policy changes none. Under a refusing policy one form answers differently from the documented contract (M2).
- [m03](../probes-merge-check/m03_versions_and_new_arguments_through_the_served_tools.py) drives the served tools (EXECUTED, 46 HOLDS, 1 broken): the new arguments are in the input schemas, `next_versions` is in the output schema, paging by `after` works on a page the budget did not cut, and the closed folder is refused on `/mcp` and on `/mcp/verbs`. The broken line is M3.

## Targeted tests and lint

| Command | Exit | Result |
|---|---|---|
| `uv run --no-sync pytest <the test files of the remerge-diff> tests/test_steps.py tests/base/test_policies.py tests/mcp tests/lint -p no:cov -q` | 0 | 4592 passed, 12 skipped in 264.89s |
| `uv run --no-sync pytest tests/test_cli.py -p no:cov -q` | 1 | 1 failed, 81 passed: `test_serve_stdio_verbs_flag_exposes_all_agent_verbs`, `assert 22 == 21` |
| `uv run --no-sync ruff check src/ tests/` | 0 | All checks passed |
| `uv run --no-sync ruff format --check src/ tests/` | 0 | 465 files already formatted |
| `uv run --no-sync ty check src/ tests/` | 0 | All checks passed |
| `cargo test -p vfs-shell -p vfs-shell-wasm` | 0 | 343 passed, 0 failed |
| `uv run --no-sync pytest tests --ignore=tests/storage --ignore=tests/mcp --ignore=tests/base --deselect tests/shell/test_host.py -p no:cov -q` | 1 | 1 failed, 5366 passed, 7 skipped in 278.50s; the failure is the same test of `tests/test_cli.py` |
| `uv run --no-sync pytest tests/mcp --cov=vfs.mcp --cov-report=term-missing -q` (coverage data written outside WT) | 1 | 1186 passed; `src/vfs/mcp/adapter.py 1140 1 99% 1441` |
| CI on `072b00de`: lint, check, shell, six Postgres conformance legs | success | read from the check runs |
| CI on `072b00de`: `test (3.11)`, `(3.12)`, `(3.13)`, `(3.14)` | failure | each: 1 failed (the test above); 3.13: `1 failed, 12581 passed, 19 skipped` and `FAIL Required test coverage of 100% not reached. Total coverage: 99.99%` |

## New findings, most severe first

### M4. High, security: on a mount that is not the root mount, `restore(to=)` from a trash address moves a policy-closed file's body into an open folder

- Reproduction (EXECUTED, m01): `M4 BROKEN: second mount, restore /work/.vfs/trash/contracts/old2.md to=/work/open/out2.md: success=True kinds=[] landed='SECRET old2.md\n'`. The same call on the root mount is refused.
- Cause (READ): R1's, `strip_trash_head` at `src/vfs/steps.py:841-846` knows only the root mount's trash head, so the step the policy is shown holds the trash address and not `/work/contracts/old2.md`. The `to=` argument came with #129 and its admit call was written in the merge (`src/vfs/base.py:1555-1558`).
- Refutation tried: no docstring declares a trash address exempt from a folder policy, and the root mount refuses the same call; the caller holds read-write on the mount, which is the case a policy exists to narrow. It is not a separate cause: the fix for R1 closes it, and the test of that fix should include this form.

### M1. Medium, gate: the four Python legs of CI are red on the merged head

- Part one, a stale pin (EXECUTED, locally and in all four CI logs): `tests/test_cli.py:874` asserts `len(listed.tools) == 21`; the served verb surface has 22 tools since `versions`. The merge moved the same count in `tests/mcp/test_serve.py` and `tests/mcp/test_schemas.py` and missed this file.
- Part two, coverage (EXECUTED, the 3.13 log): `src/vfs/base.py 978 1 99% 1558`, `src/vfs/mcp/adapter.py 1140 1 99% 1441`, `src/vfs/storage/backends/database/trash.py 557 2 99% 570, 618`, `TOTAL 27535 4`. Three of the four lines were written in the merge; the fourth lost its only test to it. `base.py:1558` is the return of a policy's refusal of a restore-to (no test refuses one, M5). `adapter.py:1441` is `return Rows[EntryRow]`, the inference from a `rows` key for an unknown verb: the one case that reached it names its unknown verb `versions` (`tests/mcp/test_inverse.py:343`), which the merge made a real verb, so the case returns earlier (EXECUTED locally: `tests/mcp` alone leaves exactly this line uncovered, and the reply reads back as `Versions`); renaming that stand-in to `future`, as the six sibling cases have it, restores the pin. `trash.py:618` is `destroy_plan`'s head branch for the system caller, which the router never asks `admits` about (READ, `base.py:2528-2529`) and `destroy` no longer runs; `trash.py:570` is the overflow clamp of the duplicated cutoff. INFERRED: fixing the pin alone leaves the 3.13 leg red on the 100% threshold; the two `trash.py` lines are better removed than tested, by having `destroy_plan` use `retention.retention_cutoff`.

### M2. Medium, contract: a copy across mounts by a caller with no right reaches the policy

- Contract (READ, `documentation/reference/python-api/policies.md:28`): "For mutations, VFS proves rights first using the verb's own judgement (`admits`), narrowing multi-mount batches to admitted mounts; unauthorized calls never reach a policy and answer identically to no-policy execution."
- Reproduction (EXECUTED, m02): `M2 BROKEN: a mutation by a caller with no right answers the same under a deny-all policy: 260 refused mutations, 50 answer differently`, all 50 being the five cross-mount copy forms. For the anonymous caller: without a policy `[["vfs.unauthenticated","error","/d/x_copy_a.txt"]]`, with the policy `[["vfs.permission_denied.policy","error",null]]`; for a named caller with no right `vfs.not_found /d` becomes `vfs.permission_denied.policy`.
- Cause (READ): `_route_pairs` proves only the in-mount groups and passes `has_extra=bool(plan.cross_groups)` (`src/vfs/base.py:3206-3208`), which disables the early answer at 2571; the cross groups go to `run_cross_groups` after the policy.
- Refutation tried: no docstring or page declares the cross-mount form an exception; no test covers it. What it does not do: no fact of a file leaks, since the refusal names no path, and with an allowing policy every answer equals the no-policy answer (0 of 925 differ), because the rights are still judged afterwards. What it does: a caller with no right learns that a policy stands, and a policy with an effect of its own (an approval request, a log line) runs for that caller. The copy across mounts and its wiring are both new, so this is the merge's, not either parent's.

### M3. Medium, correctness: a `versions` page cut by the wire budget carries a continuation key that skips the cut rows

- Reproduction (EXECUTED, m03, a file with 450 versions, `versions(limit=420)` through the served tool at the default budgets): `the storage page held versions 450 to 31; the wire kept 450 to 139 (312 rows) with errors ['vfs.budget_exhausted.truncated']; the key in the reply resumes at version 30; versions 138 to 31 are on no page`.
- Cause (READ): `src/vfs/mcp/adapter.py:724-727` copies the storage's `next_versions` to the wire after the rows were cut. Control (EXECUTED): a listing cut by the same budget returns a `next_after` equal to its last kept row (434 of 2,500); dev's own text rendering recomputes the keys on a cut (`src/vfs/results/versions.py:253-268`).
- Refutation tried: the reply does carry the `truncated` warning and an elided-rows record, and a smaller `limit` gives pages that fit, so a careful caller can recover; a caller that follows the key, which the parameter's own description tells it to do ("the previous page's next_versions[path]"), misses the rows silently. With a payload budget of 8,192 bytes the cut comes at 56 rows. Beside it, a Low: the wire text of a `versions` reply is the generic row table, not the layout of dev's `Versions.to_str`.

### M5. Medium, test: the policy wiring written in the merge is pinned by no test

- Evidence (EXECUTED, a scratch copy of `src`, 1,246 tests of `tests/base/test_policies.py`, `test_dispatch.py`, `tests/test_steps.py`, `tests/shell/test_host.py`, `tests/test_sync.py`, `tests/test_decisions.py`, `tests/mcp/test_serve.py`, `tests/mcp/test_tools.py`, then `tests/test_judging.py`, `tests/base` and `tests/test_cli.py`): three mutants survive: the `_admit` call removed from `_route_restore_to`; `has_extra=False`; the `versions` step shown to a policy with the system authority in place of the caller's. The only failure in each run, and in the unmutated copy, is M1's pin. A mutant that raises in the same place fails a test, so the mutants were live. m01 catches the first (7 broken lines).
- Evidence (READ): no test file that registers a policy uses `to=`, `replace=True` or `version=`; the regenerated `answers.json` names no #129 form (m04).
- Consequence (INFERRED): the first mutant is a full bypass of every policy for `restore(to=)`, and with it the suite passes and the uncovered line `base.py:1558` is gone, so the coverage gate would read better with the bypass than without it.

### M6. Low: residues of the merge

- `tests/storage/database/test_judgement_answers.py`: the module docstring describes the fixture as it was before the regeneration (READ).
- `tests/storage/database/test_trash.py`: comments name `destroy_plan` for behaviour now in `run_retention` (READ).
- `trash._retention_cutoff` repeats `retention.retention_cutoff`; `destroy_plan`'s head branch serves `admits` only (READ; see M1).
- The probe r08 plans no call for `versions` (EXECUTED).

Unchanged from the re-review: R2, and the Lows R4 to R7 (R5 confirmed by r04_r05).

## Summary table

| Finding | Severity | One line |
|---|---|---|
| R1 | High, security | Still present: a trash address on a non-root mount returns a policy-closed file's body. |
| M4 | High, security | Same cause, new form: `restore(to=)` from that address lands the body in an open folder. |
| M1 | Medium, gate | CI's four Python legs are red: `tests/test_cli.py:874` pins 21 tools, and four lines are uncovered (99.99%): three written in the merge, one whose only test the new verb name disarmed. |
| M2 | Medium, contract | A cross-mount copy by a caller with no right reaches the policy and answers `vfs.permission_denied.policy`. |
| M3 | Medium, correctness | A `versions` reply cut by the wire budget keeps the uncut page's `next_versions` key; paging skips the cut rows. |
| M5 | Medium, test | Three mutants of the merge-written policy wiring survive 1,246 tests. |
| R2 | Medium, correctness | Still present: `serve()` with a transport value ignores `tools=` and `authority=`. |
| R3 | fixed | `072b00de` moves the flag into the programs layer; `cargo test` exits 0. |
| M6 | Low | Stale docstring and comments, a duplicated cutoff, a probe that predates `versions`. |

## Verdict

Does not land yet: the merge itself kept both sides and changed no answer of dev's surface (two differential matrices, 0 lines differ), and R3 is fixed honestly, but R1 (High) is still open and now also reaches `restore(to=)` (M4), the four Python legs of CI are red on a stale tool count and on four uncovered lines (M1), and R2, M2, M3 and M5 stand beside them.
