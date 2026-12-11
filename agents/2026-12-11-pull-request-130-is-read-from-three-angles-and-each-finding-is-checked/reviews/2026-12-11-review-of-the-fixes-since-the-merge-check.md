# Review of the fixes on pull request 130 since the merge check

This record reviews the commit range `072b00de..c27fc2c7` on `policy-allow-deny-and-mcp-serving` (pull request 130): 36 commits, one of them the merge `ba4c6338`, read in a worktree written WT (`/tmp/claude-0/s/426957257020/scratchpad/pr130`), clean at `c27fc2c7`. The contracts are [the fixes after the re-review](2026-12-11-fixes-after-the-re-review.md) (G1 to G5, and H1 to H4 under "Four decisions taken after G1 to G5") and [the Low findings and what was done](2026-12-11-the-low-findings-and-what-was-done.md). The reviewer wrote none of the commits. The method is the code review procedure, one reviewer, the lenses in order (contract, scale, tests, ownership, adversarial), each finding put through an attempt to refute it, then the security lens in guidance mode. The sections "What was done" and every commit message were read as claims to test, never as evidence.

Labels: EXECUTED means a command ran for this record and its output is quoted; READ means the cited file and line at `c27fc2c7` were read; INFERRED means reasoning. Probes written for this record are under `probes-review-3/` beside this folder and run as `cd WT && uv run --no-sync python <probe path>`. A tree "old" is `git archive 072b00de src tests` with the WT's built `vfs/_native.abi3.so` copied in, run with `PYTHONPATH=<old>/src` and the WT interpreter; mutants were made in a copy of `c27fc2c7`'s `src`, `tests`, `pyproject.toml` and `conftest.py` outside WT and restored from a pristine copy after each run. Nothing in WT was changed.

## What was read and run, and what was not reached

- Read: `git log --oneline 072b00de..c27fc2c7` (36 lines), `git show` of each commit, the combined diff of `src/`, `documentation/` and the tests, and `git show --remerge-diff ba4c6338` (the two conflicts are import blocks in `src/vfs/mcp/serve.py` and `src/vfs/steps.py`, resolved as the Low record says). No Rust source of `crates/vfs-core` changed (EXECUTED, `git diff --stat 072b00de c27fc2c7 -- crates` lists only `crates/vfs-shell/tests/statuses.rs`, a comment), so the extension was not rebuilt.
- Run: the gate (below); the earlier probes `r02`, `r02b`, `r06`, `r11`, `m01`, `m02`, `m03`, `c3`, `c4`, `c5`, `c6`, the held policy parity differential, the held rights matrix three times, and the four held HTTP probes on the trees before and after `e219821a`; six new probes `v01` to `v06`; 17 mutants.
- Not reached: Postgres (no server here; the conformance legs are read from CI); `scripts/ci.sh`, the whole suite and `scripts/docs.sh check` (CI's `check`, `test` and `lint` jobs are read instead); the `test-hangs-py3.13` artifact of the cancelled job (its download host is refused by this session's network); a verdict that could turn on the engine is named where it arises.

## The gate and CI

- EXECUTED: `uv run --no-sync ruff check src/ tests/` prints `All checks passed!`; `ruff format --check src/ tests/` prints `469 files already formatted`; `ty check src/ tests/` prints `All checks passed!`.
- EXECUTED: `git diff --stat 072b00de c27fc2c7 -- tests/lint pyproject.toml scripts .github uv.lock` prints nothing: no gate, lint rule, allowlist, workflow or dependency changed in the range.
- EXECUTED: `uv run --no-sync pytest -p no:cov -n 2 tests/lint` and the 21 test files the range touches or that pin what it changed (`tests/test_steps.py`, `tests/base/test_policies.py`, `tests/base/test_policy_refusal_parity.py`, `tests/mcp/test_adapter.py`, `test_inverse.py`, `test_inverse_hostile.py`, `test_schemas.py`, `test_serve.py`, `test_sessions.py`, `test_tools.py`, `tests/results/test_versions.py`, `tests/shell/test_host.py`, `tests/storage/database/test_judgement_answers.py`, `test_trash.py`, `test_replays.py`, `tests/storage/test_calls.py`, `test_conformance.py`, `tests/test_cli.py`, `test_params.py`, `test_url.py`): `3808 passed, 12 skipped in 436.93s`.
- EXECUTED, the check runs of `c27fc2c7`: `lint`, `check` (the docs site), `shell`, `test (3.12)`, `test (3.14)` and `conformance` on Postgres 15, 16, 17, 18 and 19 with psycopg succeed.
- `conformance (postgres 19)` failed before any test ran: `Error response from daemon: Head "https://registry-1.docker.io/v2/pgvector/pgvector/manifests/pg19": ... context deadline exceeded` (EXECUTED, its log). The known infrastructure cause; the same engine passed on the psycopg leg.
- `test (3.11)` failed with `3 failed, 12879 passed, 23 skipped`, the three cases of `tests/mcp/test_inverse_hostile.py::test_a_hostile_json_reply_is_read_with_a_warning_and_projects_onward` (`foreign-structured-deep-arrays`, `foreign-unknown-block-deep`, `native-unknown-key-deep`), each `RecursionError: maximum recursion depth exceeded while decoding a JSON array from a unicode string` (EXECUTED, its log). The known cause: the test's own `json.loads` of deeply nested text on Python 3.11; being fixed elsewhere.
- `test (3.13)` is a third red check, not named in the brief: `cancelled`. Its log shows the tests step running from 20:21:23 to 20:46:51, printing `[ 99%]` at 20:46:46 and then `##[error]The operation was canceled.` (EXECUTED). The workflow gives the job `timeout-minutes: 30` (READ, `.github/workflows/test.yml:55`). On earlier heads the same leg took 21 to 24 minutes, and `test (3.14)` on `ce0dab41` was cancelled the same way (EXECUTED, the check runs of `5ddad661`, `ce0dab41` and `4f219db3`). The progress line five seconds before the cancel shows no test hung (INFERRED); the cause read is a coverage run near the job's time limit on a slow runner, not a code cause. A re-run of the leg settles it; this review did not re-run it.

## G1 to G5 against their contract

- G1, a trash address shows a policy its original path on every mount: MADE. The trash head is read in the coordinates of the mount the router names (READ, `src/vfs/steps.py:882` `_trash_original`, `src/vfs/base.py:3539` `_mount_path_of`, the one step build site `src/vfs/base.py:2614`). Probes `r02b` 10 HOLDS 0 BROKEN and `m01` 79 HOLDS 0 BROKEN; `r02` 33 HOLDS and the three BROKEN lines H1 reversed on purpose (EXECUTED). `v03` adds trailing slashes, `.` and `..`, doubled slashes, `/.vfs/./trash`, the metadata root `/.vfs`, glob patterns reaching the trash from above (`/.vfs/**/*.md`, `/.vfs/*/contracts/*.md`, `/*/trash/**`), batches mixing live and trash paths, `search`, and the shell line (`ls -R`, `find`, `cd ... && ls`, `cat`, `grep -r`, `tree`) on the root mount and a second mount: every form is refused by the policy or shows nothing (EXECUTED, `v03`: 89 HOLDS, 0 BROKEN). A mount path may not hold the segment `.vfs` (READ, `src/vfs/mounts.py:188-197`), so no mount can stand inside a trash head.
- G2, a cross-mount copy asks rights before policy: MADE. `m02` prints `260 refused mutations, 0 answer differently` (EXECUTED). `v04` (three mounts, four callers, six call shapes, a destination present or absent, no policy, allow-all and deny-all): every allow-all answer and final state equal the no-policy run, every deny-all answer equals the no-policy one or is the policy's own refusal, and bob, who may see one folder of `/m2` only, reads the same kinds whether or not a file exists at a destination he cannot see, under each of the three modes (EXECUTED, `v04`: 139 HOLDS, 0 BROKEN).
- G3, `serve()` refuses a keyword it would ignore: MADE. `r06` 36 HOLDS 0 BROKEN (EXECUTED). `v06` passes each of the nine keywords at a value other than its default beside `"stdio"`, `"http"`, a `StdioTransport` and an `HttpTransport`: 36 pairs, each honoured or refused with `ValueError` naming the keyword (EXECUTED, 0 BROKEN). See V3 for a keyword equal to its default.
- G4, a cut `versions` page resumes where the wire stopped: MADE WITH A GAP. The single-file page holds under every budget tried (EXECUTED, `v01`: 25 lines HOLDS, five budgets by five row limits, 450 versions each listed once; the old tree breaks 17 of the same 25). A batch whose paths are not named in path order loses its key (V1), and a text-only revision carries no key at all (V2).
- G5, the policy wiring of the merge is pinned: MADE. The three mutants the merge check named each turn cases red: the admit call removed from `restore(to=)` 5 failed, the early answer reading `if plan and not kept:` 13 failed, the `versions` step built with the system authority 5 failed, over `tests/base/test_policies.py`, `tests/test_steps.py` and `tests/base/test_dispatch.py` (EXECUTED).

## The Low fixes against their findings

- C3, the inverse adapter reads a hostile raw reply without raising: MADE. Probe `c3` prints `C3 not reproduced` (EXECUTED). The walk keeps its own stack (READ, `src/vfs/mcp/adapter.py` `_scrubbed_reply`). The 3.11 failure above is the test's own parse, not the adapter.
- C4, a registered policy no longer doubles a refusal: MADE. Probe `c4` prints `C4 not reproduced`; the held parity differential prints `calls 484 diffs 0 excs 0 state equal True policy saw 137`; the held rights matrix gives 1,590 lines on the head, 1,590 with `--policy` and 1,590 on the old tree, and `diff` finds 0 differing lines between the head and the head with a policy and 0 between the head and the old tree (EXECUTED). Mutant: the merge of a proof's errors removed, 2 failed (EXECUTED).
- C5, a legacy HTTP session serves only the subjects that opened it: MADE. `v05` on a live `serve()`: on both `/mcp/verbs` and `/mcp`, bob and a caller with no token are answered 404 on alice's session, a DELETE by either answers 404 and the session still serves alice, and a token whose subject is alice and whose actor is the service `agent-7` is served, the documented state (EXECUTED, 12 HOLDS). The SDK compares the `AuthorizationContext` of `scope["user"]` with the opener's (READ, `.venv/.../mcp/server/streamable_http_manager.py:266-279`); a token carries one subject (READ, `src/vfs/authority.py:308`), so the comma-joined subject string cannot be forged by a second subject (INFERRED). Mutants: no `scope["user"]` 4 failed, one owner for every named caller 2 failed (EXECUTED).
- The request-authority fallback removed (`e219821a`): MADE. `v05` drives 600 reads from alice and bob at once, half on the modern stateless revision and half on each caller's own legacy session, each call reading its own file and the other's: `[('ok', 600)]`, no call answered with the wrong caller's rights and none with "missing request authority" (EXECUTED). The four held probes (`c_held_http_transport_and_attestation`, `c_held_stateless_path_and_disconnect_race`, `c_held_jwt_verifier_and_token_door`, `c_held_served_tools_take_hostile_arguments`), run on `e219821a~1` and on `e219821a` with session ids and timestamps masked, print 101, 10, 133 and 26 lines, and the outputs differ only in the elapsed seconds of the last probe's lines (EXECUTED; 0 differing lines once those are masked too). The stateless probe prints `modern concurrent cross reads that succeeded (expect 0): Counter({'False': 200})` and `alice.txt now: ALICE-ONLY` on both.
- C6, a URL the engine refuses exits 78: MADE for SQLite, as recorded. Probe `c6`: the three SQLite rows exit 78 with `invalid database URL`; four Postgres query-option rows still end in a traceback (EXECUTED), the case the record leaves for a decision.
- R4, R5, R7: MADE. `tests/storage/test_calls.py` and `tests/test_params.py` hold the typed-call defaults and the `assert_never` (READ). The R7 split: per file, test functions never fell; `tests/support/grants_contract.py` keeps 597 asserts; `tests/support/replay_contract.py` falls from 131 to 128, and a text diff of its asserts shows the three: the self-comparison `write_call == write_call_explicit` the record names, and two prelude checks folded into one parametrized test over three calls (EXECUTED, `r18` against the old tree and `diff` of the assert lines). No check was lost.
- The naming, documentation and test-text commits (`c55aea87`, `06da3321`, `8a55fa45`, `53331dda`, `ea005804`, `60423254`, `79e037b2`, `ca091450`): MADE as the triage table says; the policy failure messages are unchanged in text, and only the order of two log lines on the held-loop branch moved (READ, `src/vfs/judging.py`).

## H1 to H4 against their contract

- H1, the bare trash root shows a policy its mount's root: MADE. Under a policy closing `/contracts` and `/work/contracts`, `ls`, `tree`, `glob` and `grep` at `/.vfs/trash` and `/work/.vfs/trash`, in every form of `v03`, answer `vfs.permission_denied.policy` as at the mount's root, while `stat` of either trash root and of a trash address under an open folder succeed (EXECUTED). The retention `destroy()` keeps the address alone; it destroys only rows past the mount's `trash_days` (READ, `src/vfs/base.py:1592-1600`). Mutants: the bare root naming nothing, 27 failed; the `DestroyStep` exception removed, 4 failed (EXECUTED).
- H2, `serve()` with a string transport refuses a keyword it would ignore: MADE, by the one rule `_stated_settings` (READ, `src/vfs/mcp/serve.py:366`), with V3's reading of a keyword at its default.
- H3, the per-page proof is stated: MADE. The docstring of `copy` and the policies page say what `copy_across_mounts` does: every page reads with the caller's authority and writes with it, and only the first page is proven (READ, `src/vfs/pairs.py:255-299` and the page loop of `copy_across_mounts`).
- H4, a policy is shown only what passed the rights proof: MADE. In `v04`, no step any policy saw holds a path that the no-policy run refused for rights (`not_found`, `unauthenticated`, `permission_denied`) (EXECUTED). The statements an allow-all policy adds over three cross-mount groups on SQLite are 15 at 9,999 pairs in each of eight runs, and 15 at 30 pairs in 25 of 28 runs and 19 in three (EXECUTED, `v04` and a repeat of its count): the count does not grow with the batch, and the occasional four extra `SELECT`s come at the small size (see Scale). The slow test's two-mount count, with one proof and so no proofs run at once, holds at 10 and 10,000. Mutants: refused groups shown, 3 failed; vids not narrowed, 1 failed; narrowing only on in-mount refusals, 2 failed (EXECUTED).

## The authors' claims that were tested

- "each mutant turns at least five cases red" (G5): HOLDS, 5, 13 and 5 (EXECUTED).
- "the statement count is the same at 10 pairs and at 10,000" (G2, H4): HOLDS on SQLite at two mounts (the slow test). At three mounts the count is 15 at both sizes in most runs; three runs of 28 at 30 pairs added 19, so with more than one cross-mount group the count is bounded but not fixed (EXECUTED). On Postgres it is inferred from the same chunked builders and not run here (INFERRED); every batch of 10,000 stays below the 32,668-key chunk.
- "0 lines differ" in the held rights matrix with and without a policy (C4): HOLDS, 1,590 lines each, 0 differ, and 0 differ from the old tree (EXECUTED).
- "four held probes printed the same output before and after" (the fallback): HOLDS once session ids, timestamps and elapsed seconds are masked (EXECUTED, the trees of `e219821a~1` and `e219821a`).
- "a session is bound to the subjects that opened it" (C5): HOLDS on both endpoints (EXECUTED, `v05`).
- "paging a 450-version file through the served tool with `limit=420` returns every version exactly once" (G4): HOLDS, and under every budget of `v01` for one file; it does not hold for a batch named against path order (V1).
- "Three of the 29 cases passed before the fix", "Sixteen of the 43 cases passed before the fix" and the like: not re-run case by case; each fix's tests were instead shown to go red by its mutants (EXECUTED, the list above).

## Findings

### V1, Medium: a cut `versions` batch named against path order carries no key for a file it shows in part

`_wire_next_versions` (READ, `src/vfs/mcp/adapter.py:1179-1191`) counts the rows kept "with no gap" against the order of `answer.rows`, but the wire draws a batch's rows sorted by path (READ, `src/vfs/results/render.py:1023`, `sorted(enumerate(result.rows), key=lambda pair: pair[1].path)`). When the call names its paths in another order, the kept indices start past 0, `leading` is 0, and `next_versions_after(0)` returns no key at all. Reproduction (EXECUTED, `probes-review-3/v02_a_cut_versions_batch_keys_follow_the_rows_on_the_wire.py`): two files of 450 versions, `versions(paths=["/z.txt", "/a.txt"], limit=420)` at the default budgets sends 318 rows of `/a.txt`, versions 450 to 133, and `key=None`; a caller that follows `next_versions`, as the parameter tells it to, takes `/a.txt` as complete and never sees versions 132 to 1. The same call with the paths in path order carries `key=133....` and HOLDS; at `payload_bytes=8192` the reversed order again carries no key. On the old tree the key was the storage's, `31....`, which resumes below version 31 and so lost versions 132 to 31; the defect predates the range, and G4 replaced a misplaced key with no key in this case. The docstring's "A cut page resumes behind the last row that left on the wire, ... so a key never stands behind a row that was left out" holds only for the second half. Refutation tried: the order the probe uses is one a caller chooses freely (`paths` keeps the caller's order in `Versions.reorder_by_paths`, READ `src/vfs/base.py:1059-1061`); no docstring declares the loss intended; the served `versions` tool takes `paths` and `limit`. What closes it: compute each file's key from that file's own rows (all kept: the storage's key; a leading run of them kept: the key behind the last one kept; none kept: none), and a test that cuts a batch named against path order.

### V2, Low: a text-only revision never carries a `versions` continuation key

Under the text-only revisions `2024-11-05` and `2025-03-26`, the projected text of a `versions` page holds the table and the cut marker but no `more: <path> after=<key>` line, even for a page the storage marks as having more and the wire sends whole (EXECUTED, `v01`: every text-only line stops after the first page, 7 of 450 at `limit=7`; the same on the old tree). `Versions.to_str` writes those lines (READ, `src/vfs/results/versions.py:251-277`), but the wire's text path renders through `fit_result`, which does not (READ, `src/vfs/mcp/adapter.py:657-682`). The defect predates the range and is outside G4's accepted case; a client on those revisions cannot page a history. Fix text: give the text path the same keys as the structured one, or write a spec for it under `agents/`.

### V3, Low: a `serve()` keyword equal to its default beside a value is dropped

`serve(fs, transport=HttpTransport(token_verifier=v, port=9000), port=8000)` serves on 9000, and `serve(fs, transport="stdio", authority=a, port=8000, host="127.0.0.1")` is accepted (EXECUTED, `v06` NOTE lines). The docstring says "A keyword equal to its default states nothing" (READ, `src/vfs/mcp/serve.py:227-245`), the authors' INFERRED reading of the contract, while the contract says "Nothing is dropped in silence". A caller who writes the default on purpose is not told it was ignored. Fix text: give the keywords of `serve()` a private sentinel default so a stated keyword is known as stated, or keep the reading and leave the docstring as it is.

### V4, Low: the session-owner tests pin one endpoint

`tests/mcp/test_sessions.py` opens and attacks sessions on `/mcp/verbs` alone (READ, `ENDPOINT = "/mcp/verbs"`). The middleware sets the owner for both endpoints and `v05` shows `/mcp` holds (EXECUTED), but no test would go red if the `/mcp` app were mounted outside the middleware. Fix text: parametrize the five tests over both endpoints.

### V5, Low: two near-copies of the required-vid filter

`_narrow_batch_call` and `_narrow_pairs_call` each rebuild a `kept_vids` mapping by resolving every key (READ, `src/vfs/base.py:3786-3853`), and the pair resolver resolves sources without `verb=` while the vid loop passes it. Fix text: one helper that keeps the vids whose resolved path is in a set, called by both.

## Lenses

### Contract

Every sentence the range changed in `documentation/how-to/expose-over-mcp.md`, `documentation/reference/python-api/policies.md` and `steps.md`, and every changed docstring in `src/vfs` (`Step`, `build`, `_paths_of`, `copy`, `_admit`, `cross_copy_refusal`, `serve`, `next_versions_after`, `_wire_next_versions`, `_session_owner`), was checked against the code and a run where one could be made. Clean apart from V1 (the `_wire_next_versions` docstring) and V3. Not reached: the docs site build, read from CI's `check` job.

### Scale

The cross-mount proof adds one sizing read and one `admits` per mount pair, not per file, and runs only while a policy matches and the caller is not the system (READ, `src/vfs/base.py:2560-2600`); its statements are 15 at 30 and at 9,999 pairs over three groups, with four more `SELECT`s in three of 28 runs at 30 pairs (EXECUTED). The proofs of the groups run at once through `gather_settled` (READ, `src/vfs/base.py:2623-2638`), and two proofs that reach one storage while its caches are cold can each fill them (INFERRED, not traced to the statement); the extra is per group, never per file, and the two-mount test that asserts equality has one group, so it cannot meet the race. The narrowing resolves the batch only when a part was refused, in linear time, with no statement (READ). The versions reserve is linear in the page's rows (READ). Clean. Not reached: Postgres statement counts.

### Tests

New tests go red when their fix is reverted: 17 mutants, each with failures (EXECUTED, listed under each fix). No test was deleted; no test file lost test functions; assertions fell only in `replay_contract.py`, by the three accounted for above (EXECUTED). One new `slow` mark, on the 10,000-pair statement count, which the rules name as heavy (READ). No new skip, no clock (EXECUTED, a search of the added test lines). The three rewritten bare-trash-root tests now assert the refusal at both roots and empty rows (READ). Gaps: V4, and the batch case of V1 has no test.

### Ownership

Layer map: no module changed rung; the range adds no import across layers (`vfs.pairs` gains `vfs.mounts.admits_refusal`, already a dependency; `vfs.mcp.serve` gains two SDK auth types); ladder unchanged.

Size: `src/vfs/base.py` 3,776 to 3,875, `src/vfs/steps.py` 944 to 1,006, `src/vfs/pairs.py` 569 to 654, `src/vfs/mcp/serve.py` 919 to 962, `src/vfs/mcp/adapter.py` 2,232 to 2,307, `src/vfs/results/versions.py` 338 to 329, `src/vfs/judging.py` 139 to 150, `src/vfs/url.py` 153 to 139, `src/vfs/cli.py` 676 to 676; allowlist unchanged.

The trash-head mapping has one owner, `steps._trash_original` over `paths.strip_trash_head`; the keyword rule of `serve()` has one, `_stated_settings`; the copy and its proof share `_stale_sources`, `_pages`, `_page_vids`, `_page_write` and `_dest_entry`. The one duplication is V5. No deferred import (the indented imports added are inside `try` for the MCP extra or `if TYPE_CHECKING:`), no comment over two lines, no finding id in code (EXECUTED, a search of the added lines).

### Adversarial

`v03` (seven address forms of each trash root by four verbs, four glob patterns, batches, `search` and eleven shell lines, on two mounts), `v04` (existence oracle, parity, steps, three mounts), `v05` (sessions on both endpoints, 600 concurrent calls), `v06` (36 keyword pairs) and `v01`/`v02` (paging) were run; the only failures are V1 and V2.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundaries: path normalisation and the trash view against a folder policy (a named caller, an address form, the step's paths, the policy); the cross-mount copy against rights and policy (a caller with partial rights, a batch, the proof, the policy and the destination); the HTTP session table against callers (another token, a session id, the SDK's owner check, the session); request authority under concurrency (two tokens, interleaved requests, the request scope, the verb's judgement). Blocks read: Access control, Resource and file handling, Business logic, Feature abuse and data leakage, Chained vulnerabilities and trust boundaries.

- Rejected: a trash address form that a folder policy passes (`v03`, 0 BROKEN). Rejected: an existence oracle at a hidden destination of a cross-mount copy (`v04`, equal kinds present and absent under each mode). Rejected: a policy shown a path refused for rights (`v04`). Rejected: a copy landing under a policy that the no-policy call refuses (`v04`, `m02`). Rejected: a session used or ended by another caller on either endpoint (`v05`). Rejected: a call run with no authority or another caller's under concurrency (`v05`, 600 calls).
- Confirmed, low as a security matter (Medium as a correctness finding above): V1, an agent reading a file's history in a batch can be shown an incomplete history with no sign to continue; it leaks nothing and widens no right.

## Summary

| Item | Verdict | Evidence |
|---|---|---|
| G1 | MADE | EXECUTED: `r02b`, `m01`, `v03`, mutant |
| G2 | MADE | EXECUTED: `m02`, `v04`, mutants |
| G3 | MADE | EXECUTED: `r06`, `v06` |
| G4 | MADE WITH A GAP | EXECUTED: `v01`, `v02` (V1, V2) |
| G5 | MADE | EXECUTED: three mutants, 5, 13 and 5 red |
| C3, C4, C5, C6 (SQLite), R4, R5, R7, the fallback | MADE | EXECUTED: probes, matrix, `v05`, mutants |
| naming, docs and text Lows | MADE | READ |
| H1 | MADE | EXECUTED: `v03`, mutants |
| H2 | MADE | EXECUTED: `v06` (V3 noted) |
| H3 | MADE | READ |
| H4 | MADE | EXECUTED: `v04`, mutants |
| V1 | Medium | EXECUTED: `v02` |
| V2 | Low | EXECUTED: `v01` |
| V3 | Low | EXECUTED: `v06` |
| V4 | Low | READ, EXECUTED: `v05` |
| V5 | Low | READ |

## Verdict

Does not land yet: V1 (Medium) stands, a `versions` batch named against path order and cut by the wire sends no continuation key for a file it shows in part, so the caller loses that file's older history; it is closed by computing each file's key from its own kept rows and a test of that batch. The red `test (3.13)` check was cancelled at its 30-minute limit with the tests at 99%, a runner-time cause to settle by a re-run; `conformance (postgres 19)` and `test (3.11)` are red for the two known causes stated above. Every other fix of the range is made, and V2 to V5 are Lows that need no round.
