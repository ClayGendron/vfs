# Fixes to make after the re-review and the merge check

This record lists the changes pull request 130 still needs at head `5ddad661`, after [the re-review of the fix commits](2026-12-11-re-review-of-the-fix-commits.md) and [the check of the merge with dev](2026-12-11-check-of-the-merge-with-dev.md). It is the contract the next review reads the fix commits against. Every fix is made test first, on the pull request's own branch, one commit per group.

## What is already closed

R3 (the shell crate's layering test) was closed by `072b00de`, and M1 (the tool-count pin and four uncovered lines) by `5ddad661`; all thirteen CI checks are green on `5ddad661` (EXECUTED, the check runs of that commit). Neither is in this set.

## Decisions

1. Every High and Medium finding that is still open is fixed: R1, M4, R2, M2, M3 and M5.
2. A policy is asked only after the caller's rights pass, on every route. The documentation page for policies states that order, so M2 is fixed in the code and the page is left as it is.
3. The Low findings (R4 to R7, M6, C3 to C6 and the request-authority fallback) are not in this set.

## The fixes

### G1. A trash address shows a policy its original path on every mount (R1, M4)

A trash address under any mount, `/<mount>/.vfs/trash/<rest>`, puts the original path `/<mount>/<rest>` in the step's paths beside the address itself, as the root mount's trash address already does. The mount's trash head comes from the mount route, never from a search for the text `/.vfs/trash/` in a path: a file that merely has that text in its name under a mount with no such head is not a trash address. The bare trash root of a mount is not matched. Nested mounts resolve to the deepest mount. `restore` with `to=` shows the policy the original path of the source and the destination path. Accepted when the probes `r02`, `r02b` and `m01` print no BROKEN line, and tests on a second mount and on a nested mount cover `read`, `stat`, `restore`, `restore(to=)`, and the shell's `cat` and `head`.

### G2. A cross-mount copy asks rights before policy (M2)

A caller with no right on a cross-mount copy gets the refusal the same copy gets inside one mount: `vfs.unauthenticated` for the anonymous caller and `vfs.not_found` for a named caller with no right, never `vfs.permission_denied.policy`. Accepted when the matrix probe `m02` shows no refused mutation whose kind differs from dev's, with a deny-all policy registered.

### G3. `serve()` refuses a keyword it would ignore (R2)

Given a transport value, `serve()` honours every keyword the value does not carry (`tools` is one) and raises for a keyword that the value carries, naming the keyword. Nothing is dropped in silence. The docstring says which keywords belong where. Accepted when the probe `r06` prints no BROKEN line.

### G4. A cut `versions` page resumes where the wire stopped (M3)

When the wire budget cuts a `versions` page, the resume key the caller receives continues from the last version that left on the wire, as a cut listing page does. Accepted when paging a 450-version file through the served tool with `limit=420` returns every version exactly once.

### G5. The policy wiring the merge wrote is pinned (M5)

Policy tests cover `restore(to=)`, `replace=True` and `version=` on every verb that takes them, the cross-mount copy, and the step a policy is shown for `versions`. Accepted when each of the three mutants named in the merge check turns at least one test red: the admit call removed from the `restore(to=)` route, the extra-step flag forced false, and the `versions` step shown with the system authority.

## What was done

Six commits were added to the branch above `940dde3a`: one per group, and a second for G2. Each test was written before its fix and run against the source without the fix. Every claim in this section is EXECUTED unless it is labelled READ or INFERRED. The probes were run on `940dde3a` before the first fix and again on `f18bb07d`, the head that holds every fix.

| Group | Commit | Tests added (functions, cases) | Cases red before the fix | Probe before | Probe after |
|---|---|---|---|---|---|
| G1 | `1d3edf1b` | 13, 29 | 26 | r02: 30 HOLDS, 6 BROKEN; r02b: `total: 6 broken`; m01: `total: 1 broken` | r02: 36 HOLDS, 0 BROKEN; r02b: 10 HOLDS, `total: 0 broken`; m01: 79 HOLDS, `total: 0 broken` |
| G2 | `d1cfa88d`, `f18bb07d` | 8, 17 | 14 | m02: `260 refused mutations, 50 answer differently` | m02: `260 refused mutations, 0 answer differently`, `total: 0 broken` |
| G3 | `8dc2ac07` | 7, 28 | 27 | r06: 34 HOLDS, 2 BROKEN | r06: 36 HOLDS, 0 BROKEN |
| G4 | `f9d253ab` | 5, 7 | 6 | m03: `total: 1 broken`, the key resumes at version 30 | m03: 48 HOLDS, `total: 0 broken`, the key resumes at version 138 |
| G5 | `35a9e2d8` | 13, 21 | by mutation, below | three mutants survive (READ, the merge check) | each mutant turns at least five cases red |

### G1, `1d3edf1b`

- The change: a step takes `mount_of`, a function from a path to the path of the mount that holds it; the router passes its own route, so the deepest mount answers; the trash head is looked for only at the front of the path left once the mount's own path is taken off. A step made by hand with no `mount_of` reads the root mount, as before. The pages `policies.md` and `steps.md` now say "on every mount".
- Tests in `tests/test_steps.py`: `test_a_trash_address_on_a_second_mount_shows_the_original_path` (five verbs), `test_a_batch_of_trash_addresses_shows_each_mounts_original_path`, `test_a_trash_address_is_read_in_the_deepest_mount_that_holds_it`, `test_the_bare_trash_root_of_a_mount_shows_no_original_path`, `test_trash_text_in_a_path_no_mount_heads_shows_no_original_path`, `test_a_restore_to_on_a_second_mount_shows_the_sources_original_and_the_destination`, `test_a_step_made_by_hand_takes_the_mount_route`.
- Tests in `tests/base/test_policies.py`: `test_trash_address_on_a_mount_shows_policy_the_original_path` (two mounts by four verbs), `test_restore_to_from_a_mounts_trash_shows_policy_the_original_path` (two mounts), `test_bare_trash_root_of_a_mount_does_not_match_original_folder_policy` (two mounts), `test_trash_text_in_a_live_path_no_mount_heads_is_not_a_trash_address`, `test_a_step_built_after_a_close_reads_trash_addresses_in_the_root_mount`.
- Tests in `tests/shell/test_host.py`: `test_a_trash_address_on_a_mount_is_denied_as_its_original_path` (two mounts by `cat` and `head -c 6`).
- Three of the 29 cases passed before the fix and are guards: the two bare-trash-root cases and the live path that holds the trash text.
- Probe r02 before: the six second-mount lines, such as `second mount, ReadStep policy, read /work/.vfs/trash/contracts/old.md: success=True errors=[]`. Probe r02b before: `cli 'cat /work/.vfs/trash/contracts/old.md': exit=0 stdout='SECRET old.md\n'`. Probe m01 before: `second mount, restore /work/.vfs/trash/contracts/old2.md to=/work/open/out2.md: success=True kinds=[] landed='SECRET old2.md\n'`. After: no BROKEN line in the three.
- Found and left as it is: with a folder policy on `/contracts`, a named caller's `glob("**/*.md", paths=["/.vfs/trash"])` and `tree("/.vfs/trash")` succeed and list the names, never the bodies, of deleted files under the closed folder, on the root mount and on a second mount alike (a throwaway script). This follows from the rule the contract keeps, that the bare trash root of a mount is not matched; `ls` and `grep` at `/.vfs/trash/contracts` are refused by the policy.

### G2, `d1cfa88d` and `f18bb07d`

- The change in `d1cfa88d`: `cross_copy_refusal` in `src/vfs/pairs.py` proves one cross-mount group. It runs the copy's own sizing read on the source mount, then asks the destination mount's own judgement about the first page's `write`, with an empty body for each file. `_admit` takes one such proof per group, runs them after the in-mount proofs, and asks a policy only while some part of the call is left to run. A refused group is not run, and its refusal keeps its place in the answer.
- The change in `f18bb07d`: the copy and its proof share one check of the source vids. A refused group whose source vid is stale answers the source's `conflict`, as the copy does with no policy; before this commit it answered the destination's `permission_denied`. A copy the caller may make still reaches the policy before the conflict is found, as a stale write inside one mount does.
- Tests in `tests/base/test_policies.py`: `test_a_cross_mount_copy_by_a_caller_with_no_right_reaches_no_policy` (two callers by four forms), `test_a_cross_mount_copy_the_destination_refuses_reaches_no_policy`, `test_a_cross_mount_copy_onto_a_path_no_file_takes_reaches_no_policy`, `test_a_cross_mount_copy_the_caller_may_make_is_shown_to_the_policy_once`, `test_a_refused_cross_mount_group_keeps_its_place_beside_one_that_lands`, `test_a_cross_mount_copy_proof_issues_the_same_statements_at_ten_and_ten_thousand_pairs` (slow, SQLite), `test_a_refused_cross_mount_copy_of_a_stale_source_answers_the_conflict_and_reaches_no_policy` (three forms), `test_a_cross_mount_copy_of_a_stale_source_the_caller_may_make_is_shown_to_the_policy`.
- Three of the 17 cases passed before their fix and are guards: the permitted copy shown once, the refused group beside one that lands, and the permitted copy of a stale source.
- Cost: one more sizing read and one judgement for each cross-mount group, only while a policy is registered for `copy` and the caller is not the system; the statement count is the same at 10 pairs and at 10,000.
- Limit (READ): the proof judges the first page's write only. A group of more than one page whose later page the destination refuses still reaches the policy and lands its earlier pages, as it does with no policy.
- Limit (READ): the proof reads no body. A source body the copy cannot read is found by the copy, not by the proof, so a caller the destination refuses reads the destination's refusal where the copy with no policy would answer the body's failure. No test or probe reaches this case.
- Limit (READ): a batch that holds a cross-mount group is shown to the policy whole, as before the fix; the paths of a part already refused for rights are still in the step.

### G3, `8dc2ac07`

- The change: beside a transport value, `serve()` puts each keyword the value leaves at its default into the value, and raises `ValueError` naming the keyword when the value already states it or when its transport has no such field. The docstring lists the keywords of each transport.
- Reading of the contract (INFERRED): every keyword of `serve()` is a field of one transport value or of both, so "a keyword the value carries" was read as "a field the value sets to other than its default". A keyword equal to its default is taken as not stated.
- Tests in `tests/mcp/test_serve.py`: `test_serve_honours_a_keyword_an_http_transport_value_leaves_unset` (seven keywords), `test_serve_honours_a_keyword_a_stdio_transport_value_leaves_unset` (three), `test_serve_refuses_a_keyword_an_http_transport_value_already_states` (seven), `test_serve_refuses_a_keyword_a_transport_value_cannot_take` (eight), `test_serve_validates_a_keyword_it_adds_to_a_transport_value`, `test_serve_keywords_default_to_what_the_transport_values_default_to`, `test_live_http_serve_with_a_transport_value_serves_only_the_tools_keyword`.
- One of the 28 cases passed before the fix and is a guard: the defaults of the keywords equal the defaults of the values.
- Probe r06 before: `serve(HttpTransport, authority=...): NO ERROR (served until cancelled)` and `serve(HttpTransport(...), tools={'read'}) narrows the served tools: /mcp lists ['cli'], /mcp/verbs lists 22 tools: the keyword is silently ignored`. After: `ValueError: authority cannot be set for http transport` and `/mcp lists [], /mcp/verbs lists 1 tools: the keyword is honoured`.
- Left as it is: `serve("stdio", host=..., port=...)`, the form that names its transport by a word, still ignores `host` and `port`. The contract's paragraph covers the transport value only.

### G4, `f9d253ab`

- The change: `Versions.next_versions_after(shown)` gives the resume keys of a page cut to its first `shown` rows; the text rendering and the wire now share it. The wire keeps room for the keys before it fits the rows, then writes the keys of the rows it kept.
- Tests: `tests/results/test_versions.py::test_next_versions_after_a_cut_resume_behind_the_last_row_kept_of_each_path`; `tests/mcp/test_adapter.py::test_a_cut_versions_page_resumes_behind_the_last_version_on_the_wire` (three budgets), `test_a_cut_versions_batch_keeps_the_key_of_a_path_sent_whole`, `test_a_whole_versions_page_keeps_the_keys_the_storage_gave`; `tests/mcp/test_tools.py::test_versions_tool_pages_a_long_history_with_every_version_once` (450 versions, `limit=420`, through the served tool).
- One of the seven cases passed before the fix and is a guard: a page sent whole keeps the storage's keys.
- Probe m03 before: `the key in the reply resumes at version 30; versions 138 to 31 are on no page`. After: `the wire kept 450 to 139 (312 rows) ... the key in the reply resumes at version 138`. Probe r11 after: 1 HOLDS, 0 BROKEN.
- Beyond the smallest fix: the room kept for the keys. Without it a page cut by `payload_bytes=8192` had no room left and dropped the key whole (`KeyError: 'next_versions'` in the test). A page near its byte budget may now hold a few rows fewer.

### G5, `35a9e2d8`

- Tests in `tests/base/test_policies.py`: `test_a_denied_restore_to_shows_the_callers_step_and_lands_nothing`, `test_an_allowed_restore_to_lands_as_it_does_with_no_policy`, `test_a_denied_replace_shows_the_callers_step_and_leaves_both_files` and `test_an_allowed_replace_lands_as_it_does_with_no_policy` (each over `move` and `copy`, single and batch), `test_a_denied_read_of_a_version_shows_the_callers_step_and_serves_no_body`, `test_an_allowed_read_of_a_version_serves_that_version`, `test_a_policy_can_close_old_versions_and_leave_the_newest_open`, `test_a_denied_versions_shows_the_callers_step_and_lists_nothing` and `test_an_allowed_versions_lists_as_it_does_with_no_policy` (each single and batch), `test_a_versions_page_resumed_by_its_key_shows_the_policy_the_key`, `test_a_policy_typed_for_versions_is_asked_by_a_listing_and_by_no_read`, `test_a_cross_mount_copy_lands_when_the_in_mount_part_of_its_batch_is_refused`, `test_a_denied_cross_mount_copy_lands_nothing_and_keeps_the_in_mount_refusal`.
- The mutants were applied to `src/vfs/base.py` in a copy of `src` and `tests` outside the worktree, and `tests/base/test_policies.py`, `tests/test_steps.py` and `tests/base/test_dispatch.py` were run against the copy. Unmutated, the copy passes all 509 cases.
- Mutant one, the `_admit` call removed from `_route_restore_to`: 5 cases red. Of this group, `test_a_denied_restore_to_shows_the_callers_step_and_lands_nothing` and `test_an_allowed_restore_to_lands_as_it_does_with_no_policy`; beside them `test_restore_to_is_judged_and_refused_by_policy` and the two cases of G1's `test_restore_to_from_a_mounts_trash_shows_policy_the_original_path`.
- Mutant two, the extra-step flag forced false. G2 replaced the flag with the list of cross-mount proofs, so the mutant was made in both of its present forms. With the proofs left out of the call to `_admit`: 16 cases red. With the early answer reading `if plan and not kept:`: 13 cases red. Of this group, both forms turn `test_a_cross_mount_copy_lands_when_the_in_mount_part_of_its_batch_is_refused` and `test_a_denied_cross_mount_copy_lands_nothing_and_keeps_the_in_mount_refusal` red; the rest are G2's cases.
- Mutant three, the `versions` step shown with the system authority, in two forms. With the call's authority replaced by the system's in the `versions` verb: 6 cases red. With the step built with the system authority for `versions` alone: 5 cases red. All are this group's: the two cases of `test_a_denied_versions_shows_the_callers_step_and_lists_nothing`, the two of `test_an_allowed_versions_lists_as_it_does_with_no_policy`, `test_a_policy_typed_for_versions_is_asked_by_a_listing_and_by_no_read`, and in the first form `test_a_versions_page_resumed_by_its_key_shows_the_policy_the_key`.
- Two more mutants, run on the copy as it stood at `35a9e2d8`: `replace` shown to the policy as false turns the four cases of `test_a_denied_replace_shows_the_callers_step_and_leaves_both_files` red, and `version` shown as none turns the three `read(version=)` tests red.
- The commit also takes a coverage pragma off the page-walk test G4 added to `tests/mcp/test_tools.py`; tests are not measured, so it did nothing.

### Checks on the final head

- `tests/test_steps.py`, `tests/base`, `tests/mcp`, `tests/test_cli.py`, `tests/shell/test_host.py`, `tests/storage/database/test_trash.py`, `test_rights.py` and `test_judgement_answers.py` of the same folder, `tests/lint`, `tests/results/test_versions.py` and `tests/scripts`: 3,675 passed, none failed. The whole suite and the engine legs were not run here; the pull request's CI runs them.
- `ruff check src/ tests/`: all checks passed. `ruff format --check src/ tests/`: 465 files already formatted. `ty check src/ tests/`: all checks passed.
- Coverage in the same run: `src/vfs/steps.py`, `src/vfs/pairs.py`, `src/vfs/mcp/serve.py`, `src/vfs/mcp/adapter.py` and `src/vfs/results/versions.py` at 100%. `src/vfs/base.py` misses lines 1613, 1618 to 1622, 1635 and 1672, none of them a line these commits wrote (READ): they belong to `destroy`, `accept_body` and `mkdir`, whose tests are outside the files run.
- The docs export exits 0 with `138 names, 875 members`; the member count rose by one, the public `Versions.next_versions_after`.
- Probes on `f18bb07d`: r02 36 HOLDS, 0 BROKEN; r02b 10 HOLDS, 0 BROKEN; r06 36 HOLDS, 0 BROKEN; r11 1 HOLDS, 0 BROKEN; r01 28 HOLDS, 0 BROKEN; r09 46 HOLDS, 0 BROKEN; m01 79 HOLDS, 0 BROKEN; m02 `total: 0 broken`; m03 48 HOLDS, 0 BROKEN. r08 still prints `calls planned for 21 of 22 tools; unplanned=['versions']`, the line the merge check recorded: the probe's own plan has no call for `versions`.

### What is left

- Nothing in G1 to G5 is left undone.
- The Low findings named in decision 3 are untouched.
- The three limits listed under G2, the `serve("stdio", host=...)` form under G3, and the names a listing of the bare trash root shows under G1 are found and not changed; each would be a change of behaviour beyond its paragraph.

## Four decisions taken after G1 to G5, and the fixes they call for

The three limits and two leftovers named under "What is left" were each put as a choice, with the prior art below, and each was decided. The fixes H1 to H4 follow, made test first on the same branch, one commit each.

### The prior art that was read

Sources: the Plan 9 source at `plan9foundation/plan9`, commit `ed1a9c2` of 2025-10-28, MIT license (READ, `LICENSE`); the Linux manual pages at `mkerrisk/man-pages`, commit `ae6b221` of 2021-09-02, each page under its own notice, the two pages cited being under the verbatim-copying notice (READ, the page headers); one file of the Linux kernel, `fs/namei.c` at tag `v6.12`, GPL-2.0, read as a single raw file and not cloned. All three were cloned or fetched on 2026-12-11, studied and not copied.

- A directory owns its names, and a caller needs permission on each directory on the way. Plan 9: for a walk to succeed "the implied user of the request must have permission to search the directory" (READ, `sys/man/5/walk:86-93`). Unix: "If the process does not have search permission on the current lookup directory, an EACCES error is returned" (READ, `man7/path_resolution.7:76-80`).
- A snapshot tree is checked like the live tree. Plan 9's dump and fossil's snapshots present each past file with the owner, group and permission bits it had, and the same checks apply on the way to it (INFERRED from recall of `fossil(4)` and `fs(4)`; the passage was not located in the clone).
- An argument that does not apply is an error, never dropped. Unix: `getopt()` "prints an error message on standard error" for an option it does not know (READ, `man3/getopt.3:195-199`). Plan 9: the `ARGBEGIN` idiom sends any flag with no case to `usage()` (READ, `sys/man/2/arg:65-67`).
- A move or copy across file servers is done file by file with no rollback. Unix: `rename()` fails with `EXDEV` when the two paths "are not on the same mounted filesystem" (READ, `man2/rename.2:427-433`), and `mv` then copies and removes (INFERRED from recall). Plan 9: `mv` renames only "if the files are in the same directory" and otherwise copies (READ, `sys/man/1/cp:94-100`).
- A policy module is asked only after the ordinary permission check passes. Linux's `inode_permission` returns the result of `do_inode_permission` first and calls `security_inode_permission` only when that is zero (READ, `fs/namei.c:535-543` at `v6.12`).

### What vfs did before these fixes

With a policy that denies when a step touches `/contracts`, a named caller's `ls /`, `tree /`, `glob("**/*.md", paths=["/"])` and the shell's `find /` are refused whole, because a listing step has `subtree=True` and the root is above the folder; the same caller's `ls /.vfs/trash`, `tree /.vfs/trash`, `glob` there and `find /.vfs/trash` succeed and return `/.vfs/trash/contracts/old.md` (EXECUTED on `ce0dab41`, a throwaway script; the step shown for the trash root held the one path `/.vfs/trash`).

### The decisions

1. The bare trash root of a mount is judged as the mount's root is. This replaces the rule, kept until now, that the bare trash root is not matched. Retention's `destroy()` stays unmatched.
2. `serve()` with the transport named as a string raises for a keyword that transport has no use for, as it now does beside a transport value.
3. The rights proof of a cross-mount copy stays per page, and the documentation says so.
4. The step a policy is shown for a batch that holds a cross-mount group is narrowed to what passed the rights proof.

### H1. The bare trash root shows a policy its mount's root

A step on `/<mount>/.vfs/trash` holds the mount's root path beside the address. A listing there (`ls`, `tree`, `glob`, the shell's `ls` and `find`) is therefore refused by any policy that refuses the same listing at the mount's root, and a step that is not a subtree step (`stat` of the trash root) touches the root alone, as `stat` of the root does. Accepted when, under a policy that closes `/contracts` and one that closes `/work/contracts`, each listing verb answers the same kind at the trash root as at the mount root, on the root mount and on a second mount, and with no policy the trash listing answers as before. The sentence on the policies page and the step docstrings that say the bare trash root is not matched are rewritten.

### H2. `serve()` with a string transport refuses a keyword it would ignore

`serve("stdio", host=..., port=...)` and every other keyword the named transport has no field for raises `ValueError` naming the keyword, by the one rule G3 wrote for transport values, not a second one. Accepted when a test over every keyword of `serve()` and both transport names shows each pair either honoured or refused, none dropped.

### H3. The per-page proof is stated

The policies page and the docstring of `copy` say that a copy across mounts is proven and run page by page, that rights are checked on every page, and that a later page the destination refuses is found after the policy was asked and after earlier pages landed. No code changes.

### H4. A policy is shown only what passed the rights proof

For a batch that holds a cross-mount group, the step holds the paths of the in-mount parts that were kept and of the cross-mount groups whose proof passed, and no path of a part refused for rights. Accepted when a policy that records its steps sees no refused path for a batch mixing a kept in-mount pair, a refused in-mount pair, a proven cross-mount group and a refused cross-mount group, and when the statement count of the proof is unchanged at 10 and 10,000 pairs.
