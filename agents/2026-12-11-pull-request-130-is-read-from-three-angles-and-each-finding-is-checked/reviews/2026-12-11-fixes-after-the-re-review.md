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

## What was done for H1 to H4

Four commits were added to the branch above `9b6c8cfe`, one per fix. Each test was written before its fix and run against the source without the fix. Every claim in this section is EXECUTED unless it is labelled READ or INFERRED. The probes were run on `9b6c8cfe` before the first fix and again on `c7ddc6fd`, the head that holds every fix.

| Fix | Commit | Tests added or rewritten (functions, cases) | Cases red before the fix | Probe before | Probe after |
|---|---|---|---|---|---|
| H1 | `59a3f87e` | 11, 43 | 27 | r02: 36 HOLDS, 0 BROKEN; r02b: 10 HOLDS, `total: 0 broken`; m01: 79 HOLDS, `total: 0 broken` | r02: 33 HOLDS, 3 BROKEN, each a line that expected the earlier rule; r02b and m01 unchanged |
| H2 | `159de325` | 6, 37 | 7 | r06: 36 HOLDS, 0 BROKEN | r06: 36 HOLDS, 0 BROKEN, one line worded anew |
| H3 | `bab9417e` | none; no code changed | not applicable | not applicable | not applicable |
| H4 | `c7ddc6fd` | 4, 4 | 3 | m02: `260 refused mutations, 0 answer differently`, `total: 0 broken` | m02: the same two lines |

### H1, `59a3f87e`

- The change: in `src/vfs/steps.py` the bare trash root of a mount now names the mount's root path, where it named nothing. `_paths_of` withholds this for a `DestroyStep` alone, so the retention pass still holds the address and nothing else. The `Step` docstring, `policies.md` and `steps.md` say so; the sentences that said the bare trash root is not matched are rewritten. No other docstring stated the earlier rule (a search of `src/vfs` and `documentation`).
- Rewritten in `tests/test_steps.py`: `test_the_bare_trash_root_of_a_mount_shows_no_original_path` is now `test_the_bare_trash_root_of_a_mount_shows_the_mounts_root`, over `ls`, `tree`, `glob`, `grep` and `search` on the root mount and on a second mount. Added there: `test_a_step_that_is_no_subtree_step_touches_the_mounts_root_alone_at_the_bare_trash_root` (`stat`, `read`, `versions`, `grants`), `test_a_destroy_of_the_bare_trash_root_shows_no_other_path` (two mounts), `test_a_batch_naming_the_mounts_root_and_its_trash_root_shows_the_root_once`.
- Rewritten in `tests/base/test_policies.py`: `test_bare_trash_root_ls_does_not_match_original_folder_policy`, the root-mount twin, is now `test_bare_trash_root_listing_is_judged_as_the_same_listing_of_the_root` (`ls`, `tree`, `glob`); `test_bare_trash_root_of_a_mount_does_not_match_original_folder_policy` is now `test_bare_trash_root_of_a_mount_is_judged_as_the_mounts_root` (the three verbs on `/work` and on the nested `/work/deep`). Each asserts the policy's refusal at the mount's root and at its trash root. Added there: `test_bare_trash_root_stat_is_judged_as_a_stat_of_the_root`, `test_bare_trash_root_stat_on_a_mount_is_judged_as_a_stat_of_the_mounts_root` (two mounts), `test_bare_trash_root_listing_with_no_policy_lists_the_deleted_file` (three verbs by two mounts).
- Added in `tests/shell/test_host.py`: `test_a_listing_of_a_bare_trash_root_is_denied_as_the_same_listing_of_the_mounts_root` and `test_a_listing_of_a_bare_trash_root_with_no_policy_names_the_deleted_file`, each over the shell's `ls` and `find` on the root mount and on a second mount.
- Sixteen of the 43 cases passed before the fix and are guards: the two `destroy` cases, the batch that names the root and its trash root, the three `stat` cases through the router, the six listings with no policy, and the four shell listings with no policy.
- Retention stays unmatched. `test_retention_destroy_sweep_does_not_match_original_folder_policy` is unchanged and green. With the exception for `DestroyStep` taken out of a copy of `steps.py`, that test and the two `destroy` step cases turn red; the file was restored from its copy.
- The verbs were found by calling every verb at `/.vfs/trash` and at `/work/.vfs/trash` as a named caller under a policy that records each step and allows it (a throwaway script), after reading where the routing recognises the trash root: `check_reserved_path` and `check_target_path` in `src/vfs/paths.py`, `gated_rel` in `src/vfs/mounts.py` and `_is_the_roots_trash` in `src/vfs/base.py` (READ).
- Shown a step that holds the address and the mount's root, and reaching everything beneath them (`subtree` true): `ls`, `tree`, `glob`, `grep`, `search`, `grant`, `revoke`, `set_posture`. Each now touches every path of its mount, as the same call at the mount's root does. Before the fix each held the address alone.
- Shown a step that holds the address and the mount's root, and reaching nothing beneath them (`subtree` false): `read`, `stat`, `versions`, `traverse`, `grants`. Each touches the mount's root, the trash root and the paths above them, and no folder of the mount.
- Shown a step that holds the address alone: `destroy`, with `subtree` true, at the trash root of the root mount, of a second mount, and with no path given.
- Shown no step, because the call is refused before a policy is asked: `write`, `edit`, `delete`, `mkdir`, `chmod`, `move` and `copy` with the trash root at either end, `restore` with the trash root as its path or as `to=`, `mkedge` and `rmedge` answer `vfs.invalid`; `exec` answers `vfs.unsupported` on the storage used; `accept_body` and `add_member` answer `vfs.permission_denied` to a named caller.
- What the storage answers once a policy allows the step is as before: `stat`, `ls`, `tree`, `glob` and `grants` succeed; `read` answers `vfs.wrong_kind`, `versions` `vfs.not_found`, and `grep`, `search` and `traverse` `vfs.invalid`. `grant`, `revoke` and `set_posture` by a named caller succeed where the mount's posture is `read_write` and answer `vfs.permission_denied` where it is `read`, the same at the trash root as at a live folder.
- A scope written as a pattern under the trash head was already judged: `glob("/.vfs/trash/**/*.md")` holds `/` and is refused by a policy that closes `/contracts`, and `grep` scoped to `/.vfs/trash/contracts` holds `/contracts` and is refused. A scope of `/.vfs/trash/**` is no trash root; `glob` and `grep` there are refused with `vfs.not_found` and list nothing.
- Probe r02 after, the three BROKEN lines: `Step policy, ls /.vfs/trash (bare root): success=False errors=['vfs.permission_denied.policy']`, `Step policy, tree /.vfs/trash (bare root): success=False errors=['vfs.permission_denied.policy']`, `second mount, ls /work/.vfs/trash (bare root): success=False errors=['vfs.permission_denied.policy']`. Each line was written to hold while the listing succeeded, the rule decision 1 replaces; the refusal is the new rule at work. The probes are not edited.
- Found and left as it is: the shell words the refusal of `find` differently at the two roots. `find /` prints `find: /: Permission denied` and `find /.vfs/trash` prints the policy's own reason, `find: closed (policy guard)`; both exit 1 and both carry `vfs.permission_denied.policy`. The shell's `tree` exits 0 with empty output at both roots and carries the refusal in its errors. The fix changes no rendering of the shell (INFERRED: it changes `src/vfs/steps.py` alone, and both commands answer so at the mount's root, which the fix does not reach). The tests assert the kind and that the exit code is the same at both roots.
- Found and left as it is: `src/vfs/steps.py` is now 1,006 lines, from 993. The coding standard holds a module over 1,000 lines at its exact count in `tests/lint/allowlist.py`; that file holds no size table on this branch or on `origin/dev` (READ), so no count was entered.

### H2, `159de325`

- The change: in `src/vfs/mcp/serve.py`, `_stated_settings` reads the keywords for both forms of `serve()`. A keyword that states something and that the transport has no field for raises `ValueError`, `<keyword> cannot be set for <stdio|http> transport`; beside a transport value the same loop also refuses a keyword the value already states. The string form builds its value from the stated keywords in `_named`; `_completed` is the value form. The three checks the string form had of its own are gone. The docstring of `serve()` says no keyword is ignored in either form.
- One message changed: `serve(fs, transport="stdio", allow_anonymous=True)` raised `allow_anonymous cannot be True for stdio transport` and now raises `allow_anonymous cannot be set for stdio transport`, the words of the one rule.
- Reading of the contract (INFERRED): "a keyword that transport has no field for" is read with G3's rule that a keyword equal to its default states nothing, so `serve(fs, transport="stdio", authority=..., port=8000)` is accepted and `port=8123` is refused.
- Order of refusals: a keyword the transport cannot take is named before a required setting that is missing, so `serve(fs, transport="stdio", host="0.0.0.0")` names `host`, and the same call without `host` still answers `stdio transport requires an explicit Authority`.
- Tests in `tests/mcp/test_serve.py`: `test_serve_with_a_named_transport_honours_or_refuses_every_keyword` (the nine keywords of `serve()`, read from its signature, by two transport names; a keyword with no setting in the test's table fails the collection), `test_serve_refuses_a_keyword_in_the_same_words_beside_a_name_and_beside_a_value` (the six pairs a transport lacks), `test_serve_with_a_named_transport_reads_a_keyword_at_its_default_as_unset` (three), `test_serve_with_a_named_transport_names_the_keyword_before_the_setting_it_lacks`.
- Seven of those 28 cases were red before the fix: `host`, `port` and `allow_anonymous` beside `"stdio"` in each of the first two tests, and the last test. The other 21 are guards.
- The command line (READ, then EXECUTED by two guards): `vfs serve` in `src/vfs/cli.py` builds a `StdioTransport` or an `HttpTransport` and calls `serve(fs, transport=value)` with no other keyword, so it passed `host` and `port` beside `stdio` at no time and is unchanged. `_parse_stdio_serve_args` already refuses `--host`, `--port`, `--allow-anonymous`, `--issuer`, `--audience`, `--public-key` and `--leeway` beside `--transport stdio` with the usage error `<flag> may only be used with --transport http`. `src/vfs/mcp/cli.py` is the served `cli` tool and calls `serve` nowhere.
- Guards in `tests/test_cli.py`: `test_serve_stdio_refuses_each_http_flag_by_name` (seven flags; before, one usage case covered `--host` alone) and `test_serve_hands_every_setting_to_serve_inside_the_transport_value` (two transports). All nine cases passed before the fix.
- Probe r06 after: 36 HOLDS, 0 BROKEN. One line reads differently: `serve('stdio') with allow_anonymous: ValueError: allow_anonymous cannot be set for stdio transport`.

### H3, `bab9417e`

- The change: a paragraph in the docstring of `copy` in `src/vfs/base.py` and a point on `policies.md`, "A copy across mounts is proven and run page by page". Both say that such a copy runs in pages, each the files whose bodies fit 8 MiB together or one larger file alone; that rights are checked on every page, by the source mount's read and the destination mount's write as the page runs; that only the first page is proven before a policy is asked; and that a later page the destination refuses is found after the policy was asked and after the earlier pages landed, with the refusal beside the rows that landed.
- The words were checked against the code (READ, `copy_across_mounts`, `cross_copy_refusal` and `_pages` in `src/vfs/pairs.py`) and against one run: a batch of two 5 MiB files copied across mounts by a caller who may write the first destination and not the second, under a policy that records and allows. The policy was asked once and shown all four paths, the first file landed, the second answered `vfs.not_found`, and the answer held that refusal beside the one row (a throwaway script).
- No code changed and no test was added.

### H4, `c7ddc6fd`

- The change: in `src/vfs/base.py`, `_admit` takes the proofs of the cross-mount groups under the two mounts each crosses (`_MountPair`), and where a part was refused or already answered it asks `narrow` for the call the policy is shown, giving it the parts left to run: the mounts of the kept slots and the mount pairs whose proof passed. `_narrow_pairs_call` cuts a `move` or `copy` batch to the pairs of those parts and keeps a required vid only with a kept pair that names its path. It now serves every pairs batch, with or without a cross-mount group. `_narrow_batch_call`, which serves the other batch verbs, loses the two arguments only the pairs used. `policies.md` says what the step holds.
- For a batch with no cross-mount group the step is what it was (INFERRED from the code, and from the 1,568 cases of `tests/base` staying green): a pair inside one mount belongs to that mount's part as before, and every key of `if_vids` and `if_dest_vids` is the path of a pair in the batch, which `required_by_mount` already requires (READ).
- Cost (READ): the narrowing resolves the pairs only when a part was refused; before, every batch of pairs with no cross-mount group resolved every source on every call, with or without a policy. No statement is added.
- Tests in `tests/base/test_policies.py`: `test_a_batch_with_a_cross_mount_group_shows_a_policy_only_what_passed_the_rights_proof` (the four-part batch: a kept in-mount pair on `/m2`, a refused in-mount pair on `/`, a proven group from `/` to `/m2` and a refused group from `/m2` to `/`; the step holds the four paths of the two parts left, its `copies` the two pairs, and the answer equals the answer with no policy), `test_a_refused_cross_mount_group_is_not_shown_beside_a_proven_one`, `test_a_batch_with_a_cross_mount_group_nothing_refuses_is_shown_whole`, `test_a_required_vid_of_a_refused_cross_mount_pair_is_not_shown_to_a_policy` (`if_vids` and `if_dest_vids` under `replace=True`).
- One of the four cases passed before the fix and is a guard: the batch nothing refuses.
- `test_a_cross_mount_copy_proof_issues_the_same_statements_at_ten_and_ten_thousand_pairs` is unchanged and green.
- A limit that stays (READ): a path named by a kept pair and by a refused pair is in the step, because the kept pair names it.

### Checks on the final head

- `tests/test_steps.py`, `tests/base`, `tests/mcp`, `tests/test_cli.py`, `tests/shell/test_host.py`, `tests/storage/database/test_trash.py` and `tests/lint`: 3,597 passed, none failed. The whole suite and the engine legs were not run here; the pull request's CI runs them.
- `ruff check src/ tests/`: all checks passed. `ruff format --check src/ tests/`: 469 files already formatted. `ty check src/ tests/`: all checks passed.
- Coverage in the same run: `src/vfs/mcp/serve.py`, `src/vfs/pairs.py` and `src/vfs/cli.py` at 100%. `src/vfs/base.py` misses lines 1623, 1628 to 1632, 1645 and 1682, the lines of `destroy`, `accept_body` and `mkdir` the earlier section names, moved by ten; none is a line these commits wrote (READ). `src/vfs/steps.py` misses its last line, the `assert_never` of `_convert_field`, in that run and is at 100% once `tests/test_params.py` is run with `tests/test_steps.py`.
- The docs export exits 0 with `138 names, 875 members`, as before.
- Probes on `c7ddc6fd`: r02 33 HOLDS, 3 BROKEN, the three lines named under H1; r02b 10 HOLDS, 0 BROKEN; r06 36 HOLDS, 0 BROKEN; m01 79 HOLDS, 0 BROKEN; m02 `260 refused mutations, 0 answer differently`, `total: 0 broken`.

### What is left

- Nothing in H1 to H4 is left undone.
- The three lines of probe r02 that expect the earlier rule print BROKEN until the probe is rewritten; the probes were left as they are.
- The words of the shell's `find` at a trash root, the line count of `src/vfs/steps.py`, and the path shared by a kept pair and a refused pair are found and not changed.

## What was done about V1 to V5

[The review of the fixes since the merge check](2026-12-11-review-of-the-fixes-since-the-merge-check.md) left five findings, V1 to V5, and asked three more things: the cause of a statement count that varied between runs of the cross-mount copy proof, a check of one claim about the retention period, and a longer backstop on the CI test job. Seven commits were added to the branch above `d17ae85e`, one per item; V4 needed none. Each test of a changed behaviour was written before its fix and run against the source without the fix. Every claim in this section is EXECUTED unless it is labelled READ or INFERRED. The probes were run on `d17ae85e` before the first fix and again on `fb223efd`, the head that holds every fix. Nine commits had landed on the branch between the reviewed head `c27fc2c7` and `d17ae85e`; V1, V2, V3 and V5 were still open there and V4 was closed.

| Item | Commit | Tests added or rewritten (functions, cases) | Cases red before the fix | Probe before | Probe after |
|---|---|---|---|---|---|
| V1 | `5e8c2516` | 4, 32 | 10 | v02: 2 HOLDS, 2 BROKEN; v01: 26 HOLDS, 19 BROKEN, four of them batch lines | v02: 4 HOLDS, 0 BROKEN; v01: see V2 |
| V2 | `548e150c` | 5, 52 | 45 | v01: 15 of the 19 BROKEN lines are text-only lines | v01: 45 HOLDS, 0 BROKEN |
| V3 | `cfdfacb9` | 2, 19, replacing 2 functions of 4 cases | 19 | v06: 37 HOLDS, 0 BROKEN, 2 NOTE; r06: 36 HOLDS, 0 BROKEN | v06: 37 HOLDS, then stops with a `ValueError` at its first NOTE line; r06: 36 HOLDS, 0 BROKEN, output identical |
| V4 | none | none; both endpoints were already pinned | not applicable | v05: 12 HOLDS, 2 BROKEN | v05: output identical |
| V5 | `d6be2970` | none; no behaviour changed | not applicable | v04: 139 HOLDS, 0 BROKEN | v04: output identical |
| Proof statement count | `2d83eeb3` | 1, 1 | 1, in 6 of 6 runs | v04: as above | v04: output identical |
| Retention period | `7bfc2077` | 1, 1 | 0; the claim holds | v03: 89 HOLDS, 0 BROKEN | v03: output identical |
| CI backstop | `fb223efd` | none | not applicable | not applicable | not applicable |

### V1, `5e8c2516`

- The cause: the wire draws the rows of a `versions` answer sorted by path, and the kept rows came back as indices into the answer's own order. `_wire_next_versions` counted the kept rows that led the answer with no gap and called `next_versions_after` with that count, which reads the answer's first rows. With the paths named against path order the rows the wire keeps do not lead the answer, so the count fell short, to zero in the probe's case, and a file shown in part got no key.
- The change: `Versions.next_versions_keeping(kept)` in `src/vfs/results/versions.py` judges each file by its own rows, wherever they were drawn: a file with a row left out after its kept rows gets the key of its last kept row; a file with no row left out keeps the key the answer already held; a file with no kept row gets none and is read again from its start. `next_versions_after(shown)` is the same rule over the first `shown` rows. `_wire_next_versions` in `src/vfs/mcp/adapter.py` passes the kept indices themselves.
- What changes for a caller: a `versions` batch cut by the wire now carries a key for every file it shows in part, whatever the order of `paths`. One name is new on `Versions`: `next_versions_keeping`.
- Tests in `tests/mcp/test_adapter.py`: `test_a_cut_versions_batch_named_against_path_order_keys_each_file_by_its_own_rows`; `test_a_versions_batch_of_two_files_pages_every_version_once_in_either_order` (three budgets by two orders by four row limits, 24 cases; each pages to the end through the served tool, a file alone by its key, and asserts every version of every file is listed once); `test_a_versions_batch_of_three_files_pages_every_version_once_wherever_the_cut_falls` (two budgets by three positions of the cut, each over the six orders of the paths and three row limits). In `tests/results/test_versions.py`: `test_next_versions_keeping_judges_each_file_by_its_own_rows_wherever_they_were_drawn`.
- Ten of the 32 cases were red before the fix; the other 22 are guards.
- Probe v02 before, the two BROKEN lines: `default, paths=['/z.txt', '/a.txt'], /a.txt: 318 rows on the wire, 450..133; key=None` and the same at `payload_bytes=8192` with 14 rows. After: both lines print HOLDS with the key of the last row shown, `133.…` and `437.…`, the keys the `['/a.txt', '/z.txt']` lines print.
- Probe v01 before, the four BROKEN batch lines (`payload_bytes=8192`, `payload_bytes=16384`, `text=2000`, `text=6000`): `/b.txt` shown in part with `key=no`. After: each prints HOLDS, `/b.txt: 60 of 60, key=yes`.

### V2, `548e150c`

- The cause: the keys of a `versions` page travelled only in the structured content. A text-only revision (`2024-11-05`, `2025-03-26`) has none, and the fitted text drew no key, so a page cut by the row limit or by the budget gave such a client nothing to go on with.
- The change: the fitted text of a `versions` page ends with one `more: <path> after=<key>` line for each file that goes on, where a listing draws its `more: after=` line. `fit_result` in `src/vfs/results/render.py` takes `file_keys`, a `FileKeys` value (the keys of the whole page, a key no shorter than any the page gives, and a function from the kept indices to the keys of the cut page); the adapter builds it from the one function V1 left, so the text and the structured content cannot disagree. `more_lines` moved from a private function of `versions.py` to `render.py`, and the answer's own text and the wire text both draw through it.
- The charge: a file's key line is charged against the budget with the first row of that file, at the widest key, so a batch of many files is cut as blocks of row and line together. Reserving every file's line ahead of the rows was tried first and dropped: a batch of 2,000 files then drew no row at all.
- What changes for a caller: on every revision the text of a `versions` page that goes on ends with those lines. The paragraph of the review named the text-only revisions; the lines are drawn on the structured revisions too, because the text is fitted once for all revisions and a listing's `more:` line is already drawn on all of them. The structured content is unchanged. No assertion of an existing test changed.
- Tests in `tests/mcp/test_adapter.py`: `test_versions_page_every_version_once_by_the_keys_in_the_text_of_a_text_only_revision` (two revisions by two budgets by three path sets by three row limits, 36 cases; each pages to the end reading the keys from the text alone); `test_a_whole_versions_page_ends_its_text_with_one_more_line_for_each_key`, `test_a_cut_versions_page_ends_its_text_with_the_key_behind_the_last_row_it_shows` and `test_a_versions_batch_of_many_files_charges_each_key_line_with_the_row_that_brings_it` (five revisions each; the last over 2,000 files, asserting the text stays inside its budget and every file drawn carries its line). In `tests/results/test_render.py`: `test_fit_result_draws_file_keys_where_a_listing_draws_its_more_line`.
- Forty-five of the 52 cases were red before the fix; the other seven are guards.
- Two mutants of `render.py`, each run and then restored from a copy checked byte for byte: with the allowance for the key lines set to zero where no budget is given, 1 case fails; with a row's key line charged at zero, 6 fail.
- Probe v01 before, the fifteen BROKEN text-only lines: `rev 2025-03-26`, three budgets by five row limits, each stopping short of the file's 450 versions with no key to go on with. After: 45 HOLDS, `total: 0 broken`.

### V3, `cfdfacb9`

- The cause: every keyword of `serve()` defaulted to the value its transport field defaults to, and `_stated_settings` read a keyword equal to that default as not passed. `serve(fs, transport=HttpTransport(port=9000), port=8000)` therefore served on 9000 with no error, and `serve(fs, transport="stdio", authority=..., port=8000)` dropped `port`.
- The change: in `src/vfs/mcp/serve.py` every keyword defaults to one private mark, `_UNSTATED`, and a keyword is stated when the caller passed it, whatever its value. The docstring lists the real defaults in words. `_keyword_defaults` is now `_field_defaults` and `_states` is `_carries`; the one rule, `_stated_settings`, is otherwise as it was.
- What changes for a caller: a keyword passed at its default value beside a transport that has no field for it, or beside a transport value that already sets it, now raises `ValueError` where it was dropped. The signature of `serve()` shows the mark, `<unstated>`, as each default. A call that passes no such keyword behaves as before, and `vfs serve` passes the transport value alone (READ, `src/vfs/cli.py`).
- This reverses the reading recorded under H2 above, "a keyword equal to its default states nothing": that sentence described the rule this commit replaces.
- Tests in `tests/mcp/test_serve.py`: `test_every_keyword_of_serve_is_a_field_of_a_transport_value_and_defaults_to_one_unstated_mark` replaces `test_serve_keywords_default_to_what_the_transport_values_default_to`; `test_serve_reads_a_keyword_passed_at_its_default_as_stated_beside_a_name_and_beside_a_value` (the nine keywords, each passed at its field's default, by two transport names: a keyword the transport has no field for is refused by name beside the name and beside a value, a keyword the value already sets is refused, and a keyword the value leaves at its default is taken and changes nothing) replaces `test_serve_with_a_named_transport_reads_a_keyword_at_its_default_as_unset` (three cases that pinned the earlier rule). All 19 cases were red before the fix.
- Probe r06 before and after: 36 HOLDS, 0 BROKEN, the two outputs identical.
- Probe v06 before: 37 HOLDS, 0 BROKEN and two NOTE lines, `HttpTransport(port=9000) beside port=8000 serves on port 9000; the keyword at its default is read as unset` and `'stdio' with port=8000 and host='127.0.0.1' (the defaults) resolves to StdioTransport without an error`. After: the same 37 HOLDS lines, then the probe stops at its first NOTE line with `ValueError: port is already set by the HttpTransport value: set it there or as a keyword, not both`, exit 1, and prints neither NOTE line nor its total. Both NOTE lines were written to record the earlier rule, and the error is the new rule at work. No line prints BROKEN. The probe is not edited.

### V4, no commit

- Nothing was missing. `tests/mcp/test_sessions.py` runs every session-owner test through the fixture `endpoint`, parametrized over `/mcp` and `/mcp/verbs` (READ), and 22 cases are collected, 11 an endpoint.
- The tests that pin the owner on both endpoints: `test_another_callers_token_is_not_served_on_a_session`, `test_another_callers_token_cannot_end_a_session`, `test_an_anonymous_caller_cannot_end_a_named_callers_session`, `test_a_named_caller_is_not_served_on_an_anonymous_session`, `test_the_same_subjects_under_another_actor_are_not_served_on_the_session` (two tokens), `test_the_same_subjects_under_another_actor_cannot_end_the_session` (two), `test_the_same_subjects_and_actor_through_another_token_are_served_on_the_session` (two) and `test_the_same_subjects_and_actor_can_end_the_session`.
- One mutant of a copy of `serve.py`, the owner bound on `/mcp/verbs` alone: 8 cases fail, each a `/mcp` case, and 14 pass. The file was restored from its copy.
- Probe v05 before and after: 12 HOLDS and 2 BROKEN, the two outputs identical. Both BROKEN lines read `alice's subjects through another actor are served (documented): http=404`, one an endpoint. The probe was written before `ce341e83` bound a session to its actor as well as its subjects; the 404 is that rule, which the tests above pin, and no commit of this section touches it.

### V5, `d6be2970`

- The change: `_kept_vids` in `src/vfs/base.py` is the one filter of a narrowed call's required vids: it resolves each key and keeps the vid where the caller's test of the path holds. `_narrow_batch_call` passes "the path's mount was admitted" and `_narrow_pairs_call` passes "a kept pair names the path". No behaviour changed and no assertion changed; `tests/base` stayed at 1,568 passed.
- Found and left as it is: `_narrow_pairs_call` resolves the two ends of a pair with no `verb`, where the vid filter beside it passes the verb. The difference was there before and is outside the finding.

### The statement count of the cross-mount copy proof, `2d83eeb3`

- The measurement: a script copied 30 pairs round three database mounts, `/` to `/m2`, `/m2` to `/m3` and `/m3` to `/`, with and without a policy, and counted the statements the policy adds. Over 40 runs before the fix: 15 in 32 runs, 19 in 6 and 23 in 2.
- The cause: a race, and no growth with the batch. The proofs of the cross-mount groups ran at once, and each storage holds one cache of a caller's resolved rights. A storage that is the destination of one group and the source of another was reached by two proofs before either had filled the cache, so each resolved the rights from the rows. A run with the higher count shows, on each storage two proofs met on, four more statements: one read of `vfs_grants`, one of `vfs_memberships` and two of `vfs_meta.grant_revision`. Two storages met on gives 23.
- The change: `_refused_extras` in `src/vfs/base.py` awaits the proofs one after another, as the copies themselves run. The first proof to reach a storage resolves the rights and each later one judges with them. Over the same 40 runs after the fix: 15 in every run.
- Cost (INFERRED from the code): the proofs of a batch that crosses several mount pairs no longer overlap, so their round trips add up where they ran side by side; the statements issued are the lower count on every run. A proof writes nothing, so a fault in one leaves nothing half done.
- The test, in `tests/base/test_policies.py`, marked `slow`: `test_the_proofs_of_three_cross_mount_groups_read_the_callers_rights_once_a_mount_at_any_size`. The middle mount's `read` waits until another call has entered that storage, so two proofs in flight at once always meet there. It asserts that on each of the three storages the reads of `vfs_grants` with a policy equal those without, and that the statements the policy adds are more than zero and equal at 10 and at 1,000 pairs a group. It counts statements and reads no clock.
- Before the fix it failed in 6 of 6 runs, with reads of `[2, 3, 2]` against `[2, 2, 2]` in five and `[3, 3, 2]` in one; after, it passed in 3 of 3, and `tests/base` is at 1,569 passed.
- Found and left as it is (READ): with no policy, a part inside one mount and a cross-mount group of the same batch are dispatched together in `_route`, and could meet on one cold cache in the same way. That is outside the proof and outside this item, and the measurement above does not exercise it.

### The retention period, `7bfc2077`

- The claim checked: after `8468adbb`, no negative retention period can reach the trash path. It holds.
- Every door a period comes in through calls `checked_trash_days`, which refuses a negative (READ, `src/vfs/storage/backends/database/retention.py`): the constructors of `EngineHost` and `DatabaseStorage`, which `SQLiteStorage`, `PostgresStorage` and `InMemoryStorage` pass their argument to, and `set_trash_days`, which changes the held value only after the check and the stored update succeed. The first touch seeds the checked value. The stored row carries the constraint `ck_vfs_meta_trash_days_non_negative`. The trash head and the retention pass read the stored row, and where there is none the checked value on the host. No command line flag and no URL parameter sets the period (READ, `src/vfs/cli.py`, `src/vfs/url.py`).
- The test, in `tests/storage/database/test_trash.py`: `test_a_negative_trash_period_is_refused_at_every_public_door_and_by_the_stored_row`. Each of the five constructors and `set_trash_days(-1)` refuse; an `UPDATE` of the stored row to -1 raises the engine's integrity error naming the constraint; the stored period is unchanged; and the storage then admits and runs `destroy` on its trash root. It passed when written and is a guard. No source changed.

### The CI backstop, `fb223efd`

- The change: `timeout-minutes` of the `test` job in `.github/workflows/test.yml` is 45, from 30, and its comment says a run takes 20 to 24 minutes and about 30 on the leg that measures coverage. Nothing else in the workflow changed.
- The measurements, in the commit message (READ, the check runs): on `dev` at `85936954` the 3.13 leg took 29 minutes 59 seconds and passed; on this branch at `c27fc2c7` the same leg was cancelled at 30 minutes at 99%, with output still arriving five seconds before the cancel; the other legs take 20 to 24 minutes.

### Checks on the final head

- `tests/lint`, `tests/mcp`, `tests/base`, `tests/test_cli.py`, `tests/results`, `tests/storage/database/test_trash.py`, `tests/test_steps.py` and `tests/test_params.py`, in one run with coverage on two workers: 5,054 passed, none failed. The whole suite and the engine legs were not run here; the pull request's CI runs them.
- Coverage in that run: `src/vfs/results/render.py`, `src/vfs/results/versions.py`, `src/vfs/mcp/adapter.py` and `src/vfs/mcp/serve.py` at 100%. `src/vfs/base.py` misses lines 1628 to 1632, the handling of an unavailable kernel store in `destroy`, written on 2026-12-05 and covered by a test outside these directories (READ, the blame of those lines); none is a line these commits wrote.
- `ruff check src/ tests/`: all checks passed. `ruff format --check src/ tests/`: 471 files already formatted. `ty check src/ tests/`: all checks passed.
- The docs export exits 0 with `138 names, 876 members`, one member more than before: `Versions.next_versions_keeping`. `serve` is not in the export.
- Probes on `fb223efd`: v01 45 HOLDS, 0 BROKEN; v02 4 HOLDS, 0 BROKEN; v03 89 HOLDS, 0 BROKEN; v04 139 HOLDS, 0 BROKEN; v05 12 HOLDS, 2 BROKEN, the two lines named under V4; v06 37 HOLDS, then the `ValueError` named under V3; r06 36 HOLDS, 0 BROKEN.

### What is left

- Nothing in V1 to V5, the statement count, the retention check or the backstop is left undone.
- Probe v06 stops at its first NOTE line and probe v05 prints two BROKEN lines until each is rewritten for the rule now in force; the probes were left as they are.
- The key lines of a `versions` page are drawn in the text on the structured revisions as well as the text-only ones, which is wider than the finding's paragraph; it is one text for all revisions.
- The pair narrower's resolve without a verb, and the dispatch of an in-mount part beside a cross-mount group with no policy, are found and not changed.
