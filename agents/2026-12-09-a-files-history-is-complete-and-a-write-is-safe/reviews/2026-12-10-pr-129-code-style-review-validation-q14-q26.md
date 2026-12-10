# Validation of the PR 129 code style review, findings Q-14 to Q-26

Review validated: `agents/2026-12-09-a-files-history-is-complete-and-a-write-is-safe/reviews/2026-12-10-pr-129-code-style-review.md`, findings Q-14 to Q-26. HEAD `a910d1f5`, compared with `origin/dev` (merge base `4cfbc4a2`). Scratch scripts are in `/tmp/claude-0/s/077154300902/scratchpad/validate-style-2/`.

## Summary

| ID | Review severity | Verdict | Validated severity | Confidence | Introduced by this PR? | Reason |
|---|---|---|---|---|---|---|
| Q-14 | Medium | Partly confirmed | Low | high | yes (mostly) | `SupportsVersions`/`read_versions`, the two target names, the undocumented `holding` and the `values` shadow are real and new; `SupportsHistory` follows the op-family naming used by every other family protocol, and the `versions.py` mint name is pre-existing. |
| Q-15 | Medium | Confirmed with correction | Low | high | yes | Six new private cross-module imports in the database backend, not seven; the pattern already has nine instances on `origin/dev`. The `base.py` aliases are real. |
| Q-16 | Medium | Confirmed with correction | Low | high | yes | Every layout departure is present. Five of the eight modules are new, not six. The `mounts.py` functions sit under an existing banner of another concern, not under no banner. |
| Q-17 | Medium | Partly confirmed | Low | high | partly | The roster is stale and the counts are right. But one of the thirteen calls is a move from `base.py`, and the `integrity.py` brands stamp keys of stored row mappings, which is row hydration. The new uncovered category is the retention constant. |
| Q-18 | Medium | Confirmed | Medium | high | yes | Every cited shape is present at HEAD and absent from `origin/dev`. |
| Q-19 | Medium | Partly confirmed | Low | high | yes (table); pre-existing (`"vfs.target"`) | The facts hold. But the table is a declared contract that a conformance driver runs against each backend, so "only tests notice drift" is how the declaration is meant to work. The raw `"vfs.target"` literal has 16 sites on `origin/dev`. |
| Q-20 | Medium | Confirmed | Medium | high | yes | `**cast("Any", kw)` hides a misspelled keyword from `ty` (executed). Lambdas were shortened and six docstrings lost their reasons. `_ann_indexed` lost its last `src` caller in this PR. |
| Q-21 | Medium | Confirmed | Medium | high | yes | The `read` docstring was rewritten denser than on `origin/dev`. The `versions` docstring is one line. Neither page explains `after`. |
| Q-22 | Medium | Confirmed | Low | high | yes | All 17 sites are present and added by this PR. `tests/lint/` scans `src/` only. |
| Q-23 | Medium | Partly confirmed | Low | high | yes | Six tests are over 150 lines, but three of them carry names that state one behaviour. The five modules have no mirrored test file, a gap 45 of 148 modules already had on `origin/dev`. |
| Q-24 | Medium | Confirmed with correction | Medium | high | yes | The panic reproduces through `vfs._native` for the single and batch calls. It cannot be reached from any verb. The arithmetic has 11 casts on 7 lines. The "~17 ms" remark is outside the rule cited for it. |
| Q-25 | Low | Partly confirmed | Low | high | yes | The seven-clause condition and the hand-written set are real, and deriving the set from `PARAMS` gives the same members. Deciding "from `ops` alone" would change hints: one caller passes no `ops`, and the key tests separate meanings of `vfs.target`, not verbs. |
| Q-26 | Low | Confirmed | Low | high | yes | All three raises are present. The `trash_days` check repeats the constructor's. An internal ValueError for a programmer error has precedent on `origin/dev` (`distance.py:41`). |

## Q-14. The names for "version" cross between the two verbs

**Claim as understood.** The protocol, target-type and module names for the two version verbs are crossed. A search for the `versions` verb leads to the wrong protocol and module.

**What was checked.** `src/vfs/storage/protocol.py:208-254`: `VersionTarget` has `holding: str | None = None`, and its one-line docstring does not mention it. `PublicVersionTarget` is the public form. `SupportsVersions` declares `read_versions`. `SupportsHistory` declares `versions`. None of these names exist on `origin/dev`. `history.py` and `version_reads.py` are new. `versions.py` exists on `origin/dev` with the docstring "The version mint — the write path's one history writer." `version_reads.py:12` imports `values` from SQLAlchemy and uses it at `:382` and `:601`. `:712` binds a local `values: dict[str, Any]`. `base.py:1420` (`_route_restore_to`, new) sends `"restore"` through `_dispatch_read`.

**Attempts to refute.**
- The op-family protocols are named by family, not by verb: `SupportsGrants` serves grant, revoke, grants, set_posture and the membership verbs; `SupportsHolds` serves `holds`; `SupportsRebuild` serves `rebuild` and `refresh`. `SupportsHistory`'s docstring is "The history family". Renaming it to `SupportsVersions` would break that convention. That part of the direction is refuted.
- The `versions.py` name for the mint predates the PR, so renaming it is outside this PR's introduced cost.
- `SupportsVersions` serving `read_versions` is new and does mislead. Nothing in the tree justifies the name.
- The `values` shadow is local to one function. Ruff does not flag it. It is real but minor.

**Verdict.** Partly confirmed: the `SupportsVersions` name, the target naming, the undocumented `holding` and the `values` shadow are confirmed. Renaming `SupportsHistory` is refuted by the family convention. Confidence high.

**Corrections.** Keep `SupportsHistory`. Rename only the private reader protocol, for example to `SupportsVersionRead`. Leave `versions.py` as it is, or treat it separately as a pre-existing name.

**Severity.** Low. These are renames only, and the cost is confined to navigating the code.

## Q-15. New modules import underscore-private names from their siblings

**Claim as understood.** The PR adds seven imports of `_`-prefixed names across database-backend modules. `base.py` aliases three public `mounts` functions to private names.

**What was checked.** An `ast` scan (`privimp.py`) over `src/` at HEAD and at `origin/dev` lists every `from vfs… import _name`. It found 9 on `origin/dev` and 17 at HEAD. The eight added: `results/versions.py` (`_merged_envelope`, `_unaddressable`); `acceptance.py` (`_UNDECODABLE_TEXT`, `_refusal`, `_completed_fallback_row`, `_live_row`); `versions.py` (`_refusal`); `write_checks.py` (`_same_material`). That is six in the database backend. `base.py:90-92` aliases `closed_error`, `gated_rel` and `invalid_path_error`. On `origin/dev` these were `base.py`'s own private `_closed`, `_invalid_path` and `_gated` (`base.py:3339-3354`). The PR moved them to `mounts.py` and kept the old names through aliases. Their only callers are in `base.py`.

**Attempts to refute.**
- Precedent: `origin/dev` already has `bulk.py` importing `_sqlstate_of` and `scope.py` importing `_under_meta_root`. The review itself drops `results/envelope` private imports as an established pattern. The shape is therefore not new to the codebase.
- AGENTS.md "File organization" sets the order inside a module. It does not forbid cross-module private imports outright. The finding's rule citation is indirect.
- The aliases keep a diff small after a move. That does not justify them once merged: a search for `gated_rel` finds only the alias line in `base.py`.

**Verdict.** Confirmed with correction. Confidence high.

**Corrections.** There are six such imports in the database backend, not seven (eight across `src/` with `results/versions.py`). The pattern has nine instances on `origin/dev`.

**Severity.** Low. The fix is renames only, and precedent exists.

## Q-16. Eight changed modules depart from the file layout

**Claim as understood.** Eight modules put public functions below `# Internal helpers`, or private helpers above public ones, or lack the trailing banner.

**What was checked.** Banner and `def` positions in each file at HEAD:
- `trash.py`: `# Internal helpers` at 689. Public `tombstone_roots` (714) and `posture_below_open` (1072) sit below it. Neither exists on `origin/dev`. Both are called from other modules (`topology.py`, `retention.py`).
- `history.py`: banner at 174; public `batch_version_meta_statement` at 242, imported by `version_reads.py`.
- `version_reads.py`: banners are "Entry admission", "Version metadata & body fetching" and "Row construction & helpers". There is no `# Internal helpers` banner. The public builders at 378 and 569 sit among private functions.
- `pairs.py`: the "Cross-mount copy execution" banner (232) opens with private `_measure_body` and `_dir_cross_mount`, followed by public `copy_across_mounts` (361) and `run_cross_groups` (461). There is no trailing banner.
- `acceptance.py`: the banners are "Entry point", "Prepare phase", "Commit phase" and "Pure helpers". "Pure helpers" is the only such banner in `src/`, against 83 `# Internal helpers`.
- `vid.py`: `_VERSION_CEILING` and two derived constants sit at 62-64, between `is_vid` and `parse_version_key`.
- `mounts.py`: `closed_error`, `invalid_path_error` and `gated_rel` (662-673) were appended under the existing "A keyed call" banner (623), whose concern is replay and refusals for keyed calls.
- `results/versions.py`: `_cut_versions_body` (242), `_truncation_marker` (267) and `_version_key` (57) sit above "Internal rendering helpers" (273).

**Attempts to refute.** `tests/lint/` does not check banner order, so no lint holds the shape. No constraint was found that requires these placements. On `origin/dev`, `pairs.py`, `history.py`, `version_reads.py`, `acceptance.py` and `results/versions.py` do not exist. `trash.py`, `vid.py` and `mounts.py` do.

**Verdict.** Confirmed with correction. Confidence high.

**Corrections.** Five of the eight modules are new, not six. The `mounts.py` functions are not "appended with no banner": they sit under a banner whose concern is not theirs. The `vid.py` constants block is lines 42-44.

**Severity.** Low. These are moves only, with no lint behind them and no effect on behaviour.

## Q-17. `Path._brand` gains thirteen call sites and its roster is not updated

**Claim as understood.** `Path._brand`'s docstring lists where canonicality is proven. The PR adds thirteen calls in six files without updating that roster.

**What was checked.** Per-file counts at `origin/dev` and HEAD: `mounts.py` 0→1, `backend.py` 2→4, `integrity.py` 3→9, `retention.py` 0→1, `topology.py` 0→2, `trash.py` 4→5. That totals 13, as claimed. `git diff --stat` shows no change to `paths.py`. The roster (`paths.py:226-239`) names `resolve_path`, the rebase pair, and "backend row hydration (a stored path passed the gate at write time…)". The rule exists in how-we-code §2: "One unchecked constructor per brand, and its docstring lists every call site".

**Attempts to refute.**
- `base.py` goes from 1 to 0 brands. The `mounts.gated_rel` brand is `base.py`'s `_gated`, moved word for word. So the net new count is 12, and the router category was already unlisted on `origin/dev`.
- In `integrity.py`, `target` is a key of `rows` (`outcome, mapping = checked[target], rows[target]`): a stored path from a fetched row. That is row hydration in substance. `origin/dev` already branded the same keys three times. The review's statement that these brands are "not row hydration" is refuted.
- `retention.py:63` brands the constant `TRASH_ROOT`. That category is not on the roster, as claimed.
- `topology.py` and `trash.py` brand stored row paths and `error.path` values, which is hydration.

**Verdict.** Partly confirmed: the roster is stale and lists no constants and no router rewrite. The claim that the `integrity.py` brands fall outside the roster is refuted. Confidence high.

**Corrections.** There are 12 new calls and one moved call. The categories missing from the roster are the module constant (`retention.py`) and the router's trash-path rewrite, which was already missing on `origin/dev`. Carrying `Path` in `Finding.target` is still a fair simplification, but it does not fix a roster breach.

**Severity.** Low.

## Q-18. `pairs.py` carries its plan in bare tuples and a dict whose boolean means "was cross-mount"

**Claim as understood.** The new two-path planner uses unnamed tuples and a boolean-valued dict. The message "is not declared by the storage mounted here" is written again at several sites.

**What was checked.** At `pairs.py` at HEAD:
- `:172-176`: `in_groups: dict[Path, tuple[Mount, list[ResolvedPair]]]`, `dest_seen: dict[Path, bool]`, and `sources`/`dests: dict[Path, tuple[Path, Path]]`.
- `:211-220`: `if op == "copy" and dest_full in dest_seen and (not same_mount or dest_seen[dest_full])`, then `dest_seen[dest_full] = not same_mount`, then `_b, pairs = in_groups.setdefault(...)`.
- `:400-427`: `bodies[src][0]`, the `valid = True … valid = False; break … if not valid: break` pair, and the three-branch `exe`.
- `base.py:2805-2806`: `Site(*v)` for both maps.
- The message appears three times in `pairs.py` (`:142`, `:148`, `:151`), once in `base.py:3147`, and as a "skipped:" variant in `listing.py:746`.

`pairs.py` does not exist on `origin/dev`. `dest_seen`, `Site(*v)` and `valid = False` do not occur in `origin/dev:src/vfs/base.py`. The `base.py:3049` message on `origin/dev` is the pre-existing one.

**Attempts to refute.** The layer ladder explains why `Site` cannot be imported: `vfs.pairs` shares a rung with the module that owns it. That covers the `sources`/`dests` tuple only, as the review says. `CrossPair` and `CrossMountGroup` in the same module show that named records were already the chosen style. No constraint was found that forces the boolean dict.

**Verdict.** Confirmed. Confidence high.

**Severity.** Medium. The code is new and on the copy/move path, and the boolean dict encodes the duplicate-destination rule, which a reader cannot see without deriving it.

## Q-19. The `REPLAY` table restates error kinds, severities and data keys as bare strings, and no `src` module reads it

**Claim as understood.** `ReplayAnswer` types its kind and data keys as raw strings. `answers[0]` silently means "the default form". `REPLAY` and `IDEMPOTENT_OPS` have no reader in `src/`.

**What was checked.** `ops.py:148-263` matches the evidence quoted in the review. A search for `REPLAY`, `IDEMPOTENT_OPS` and `ReplayAnswer` outside `ops.py` finds only `tests/support/replay_contract.py` and `tests/test_ops.py`. None of these names exist on `origin/dev`. `tests/lint/test_code_shape.py:66-67` puts `vfs.ops` on a rung below `vfs.result_errors`. That is why `ErrorKind` and `TRASHED_KEY` are unavailable in `ops.py`. `"vfs.target"` appears raw 24 times in `src/` at HEAD, and 16 of those are on `origin/dev` (`listing.py` 5, `result_errors.py` 9, `render.py` 2). The PR adds 4 in `ops.py`, 3 in `topology.py` and 1 in `render.py`.

**Attempts to refute.**
- `replay_contract.py:461-474` has two checks. One fails if a form is added without a driver. The other sends every `(op, form)` twice against each backend and compares the answer with the declared row. The table is a declared contract held by a conformance test, the same pattern as the `PARAMS` drift test. The claim that it "can drift … with only tests to notice" describes the intended mechanism, not a defect. The speculative-generality reading is weak.
- The stringly typed values and the positional `answers[0]` remain real readability costs.
- A missing `TARGET_KEY` constant predates the PR.

**Verdict.** Partly confirmed: the bare strings, the positional default and the absence of any `src` reader are confirmed. Calling the table undocumented drift is refuted, because the conformance driver pins it. Confidence high.

**Severity.** Low.

## Q-20. `backend.py` and `base.py` were compressed

**Claim as understood.** `_execute_transfer` hides its call to `transfer_rows` from `ty` through `**cast("Any", kw)`. Lambda parameters were shortened. Several docstrings lost their explanatory paragraphs.

**What was checked.**
- `backend.py:1682-1686` matches the quote. On `origin/dev` (`:1588-1600`), the same call named each argument.
- A scratch file (`typo.py`) checked with `ty`. The call `f(1, **cast("Any", {"bb": 1}))` gets no diagnostic. The direct call `f(1, bb=1)` gets `unknown-argument` and `missing-argument`. So the cast does disable keyword checking.
- Lambdas: the file has 5 `lambda s, v:` and 5 `lambda session, view:`. On `origin/dev`, `read_rows`, `stat_rows` and `ls_rows` used `session, view`. The PR shortened those three and wrote its two new ones short, so the file is now inconsistent.
- Docstrings were compared with `ast` (`docs.py`). `capabilities`, `_execute_write`, `_execute_maintenance`, `_HopGrant`, `_FanoutPlan` and `_as_list` each lost their second paragraph. Among the lost text: the reason a batch is materialised once, the list of what commits in `_execute_maintenance`, and why `search` is withheld on the generic floor.
- `base.py` went from 3,357 to 3,296 lines.
- `_ann_indexed`: on `origin/dev`, `backend.py:711` called it. At HEAD its only caller is `tests/storage/database/test_vector_leg.py:327`.

**Attempts to refute.** A line-count cap could have forced the compression. how-we-code §6 says a module over 1,000 lines is held at its exact count in `tests/lint/allowlist.py`, but no such check exists in `tests/lint/` at HEAD, and the allowlist has no `base.py` or `backend.py` entry. No constraint was found.

**Verdict.** Confirmed. Confidence high.

**Severity.** Medium. The cast removes type checking from a 12-parameter call. The lost docstring text was the only written statement of those reasons.

## Q-21. The public `read` docstring is one dense block, and the public `versions` docstring is one line

**Claim as understood.** The published `read` and `versions` docstrings use undefined terms in long sentences, and they leave `after`, `limit` and the continuation key unexplained.

**What was checked.** `base.py:866-887` and `:923-932` match the quotes. On `origin/dev`, the `read` docstring (`:882-900`) was written in short sentences, with an example and a closing statement of refusals. The PR rewrote it into the denser form. `versions` is new and has the one-line docstring. `PARAMS` does document `after` ("resume after this version key: the previous page's next_versions[path]", `params.py:243`), but `scripts/docs_export.py` does not read `PARAMS`, so the docs page shows only the docstring.

**Attempts to refute.** The `PARAMS` doc reaches the wire schema only. No other page explaining `versions` was found.

**Verdict.** Confirmed. Confidence high.

**Severity.** Medium. These are published pages for two public verbs, and the `read` page got worse in this PR.

## Q-22. Review labels and a spec number appear in test names, docstrings and comments

**Claim as understood.** Seventeen test and Rust-test sites use review labels or spec numbers instead of naming the behaviour.

**What was checked.** All 17 cited lines were printed. Each contains the label claimed (`m1`, `h1`, `(H1)`, `(M1)`, `(L2)`, `L1 pin`, `spec08`, `review_regressions`, `(Spec 05)`). `git diff origin/dev...HEAD -- tests crates` shows all of them as added lines (13 found by a case-sensitive pattern; the four lowercase name forms are in new functions and in the new `diff.rs`). `tests/lint/test_code_shape.py:321` (`test_src_names_no_context_document`) scans `SRC` only.

**Attempts to refute.** AGENTS.md "Code comments" forbids spec and decision references "in code comments or docstrings" with no `src/` limit. Only the lint is limited to `src/`. The labels index files under `agents/`, which the working agreement says may be deleted after release. Nothing justifies them. The proposed lint pattern `\b[HML]\d\b` would miss the lowercase `_h1_` and `_m1_` name forms.

**Verdict.** Confirmed. Confidence high.

**Severity.** Low. These are names and comments in tests.

## Q-23. Several new tests are omnibus cases of 150 to 210 lines, and five new modules have no mirrored test file

**Claim as understood.** Six new tests exceed 150 lines and join unrelated behaviours. Several are named for "edge cases". Five new modules lack mirrored test files.

**What was checked.** Lengths measured with `ast` (`flen.py`), without the docstring and with blank lines included: `test_integrity.py:438` 213; `test_dispatch.py:2624` 211; `test_versions.py:315` 198; `test_trash.py:2513` 193; `integrity_contract.py:711` 192; `test_version_reads.py:481` 154; `test_versions.py:516` 117; `test_trash.py:3044` 110. None of these names exist on `origin/dev`. `test_trash.py` grew from 1,890 to 3,288 lines. The five mirrored files are absent: `test_acceptance.py`, `test_retention.py`, `tests/storage/test_dispatch.py`, `tests/test_pairs.py`, `tests/results/test_slice_marker.py`.

**Attempts to refute.**
- Three of the six long tests carry one-behaviour names: `test_ranged_verification_follows_the_mount_that_supplied_the_bytes`, `test_appends_keep_their_tails` and `test_accept_body_keeps_both_hashes_and_marks_only_acceptance`. "Joins unrelated behaviours in one name" does not hold for them. It does hold for `test_integrity.py:438`, `test_trash.py:2513` and the branch-named tests.
- The mirror rule exists in how-we-code §7. A crude mirror scan over `origin/dev` finds 45 of 148 modules without a test file at the mirrored path. The gap is common before this PR, but the five here are new modules.
- The claim that the names "suggest cases gathered to reach the coverage gate" is inference, not evidence.

**Verdict.** Partly confirmed: the lengths, the branch-named tests and the missing mirrors are confirmed. The omnibus label is refuted for three of the six long tests. Confidence high.

**Severity.** Low.

## Q-24. The diff kernel's index arithmetic mixes signed and unsigned casts, and a zero cap indexes out of bounds

**Claim as understood.** `line_diff_stats` panics with index out of bounds when `max_edit_distance == 0` and the trimmed middles are both non-empty with equal line counts. Smaller marks: unnamed literals, missing doc comments, a timing remark, and a misnamed constant.

**What was checked.** `diff.rs` is a new file in this PR (`git show origin/dev:crates/vfs-core/src/diff.rs` fails). Derivation: with `limit = 0`, `v` has length 1. At `d = 0`, `k = 0`, `idx = 0`, and `k == -d_i` holds, so the code reads `v[idx + 1] = v[1]`. For any `limit >= 1`, the extreme reads are `v[1]` (at `k = -limit`) and `v[2*limit - 1]` (at `k = limit`), both in bounds. A scratch script (`q24.py`) was run through `uv run python`:

```
native single -> RAISED pyo3_runtime PanicException index out of bounds: the len is 1 but the index is 1
wrapper single -> RAISED pyo3_runtime PanicException index out of bounds: the len is 1 but the index is 1
native batch -> RAISED pyo3_runtime PanicException index out of bounds: the len is 1 but the index is 1
cap0 unequal counts -> None
cap0 append -> (1, 0)
cap1 -> None
cap2 -> (1, 1)
```

The batch entry point `line_diff_stats_batch` panics the same way. Reachability: the only `src` caller is `versions.py:908`, which calls `line_diff_stats_batch(pairs)` with the default 4,096. No verb passes a cap. The functions are public in `vfs.models.versioning` with a defaulted parameter, and they do not validate it. The Rust tests (`respects_max_edit_distance_and_changed_byte_caps`) and `tests/models/test_versioning.py:116-117` use caps of 39 and 40, never 0.

Other marks: line 35 indexes `bytes[bytes.len() - 1]`. The FNV constants at `:119`, `:122` are unnamed. The stride `8` appears in both trim loops. `fnv1a_64` and `split_lines` have no doc comment. `:17` says "~17 ms". `DEFAULT_MAX_CHANGED_BYTES` is used directly at `:56`, and no parameter can override it. Lines 64-94 hold 11 `as isize`/`as usize` casts, spread over 7 lines.

**Attempts to refute.**
- The panic reproduces through `vfs._native` directly, through the Python wrapper, and through the batch call. It is not an artefact of the review's command.
- It cannot be reached from any verb. Exposure is limited to a direct caller of a public helper function.
- AGENTS.md "Performance tests" governs assertions in tests. A doc comment that cites a time is outside that rule, so citing it for "~17 ms" overreaches. The remark is still an unmeasured claim in code.
- The proposed fixes (an early return for `limit == 0`, or a buffer of `2 * limit + 3` with offset `limit + 1`) both remove the panic. Both keep results for caps of 1 or more.

**Verdict.** Confirmed with correction. Confidence high.

**Corrections.** There are 11 casts, on 7 lines, not seven casts. The "~17 ms" remark does not fall under the Performance tests rule. The panic also occurs through `line_diff_stats_batch`.

**Severity.** Medium. A panic in a public function is a defect, even though no verb reaches it. Calling `line_diff_stats_batch` with a zero cap fails the whole batch.

## Q-25. `_error_hint` infers the verb from which data keys are absent

**Claim as understood.** The missing-parent hint runs on a seven-clause condition. Two clauses test that the keys `"dest"` and `"edge_type"` are absent. `_PARENTS_OPS` is written by hand.

**What was checked.** `render.py:407` and `:475-496` match. The condition has seven clauses. `_error_hint` and `_PARENTS_OPS` do not exist on `origin/dev`. Deriving the set from `PARAMS` (the rows that declare `parents`) gives `['mkdir', 'restore', 'write']`, which is identical to the hand-written set.

**Attempts to refute.**
- `render.py:272` calls `_render_errors(errors)` with no `ops`. In that case `takes_parents = not ops or …` is `True`. A `Result` can also carry several ops after a merge. So `ops` does not always say which verb produced an error.
- The `"dest"` and `"edge_type"` clauses screen out move and rmedge errors, whose `vfs.target` is a second locus rather than a missing descendant. That is a different job from naming the verb. Deciding "from `ops` alone" would change the hint for those errors when `ops` is empty or mixed. The claim that the direction "keeps the rendered hints" is not shown.

**Verdict.** Partly confirmed: the hand-written set and the derivation from `PARAMS` are confirmed. The proposed decision from `ops` alone does not keep behaviour. Confidence high.

**Corrections.** Derive `_PARENTS_OPS` from `PARAMS`. Keep a named predicate for the second-locus screen instead of dropping it.

**Severity.** Low.

## Q-26. Three new builder functions raise `ValueError` on an argument

**Claim as understood.** `destroy_expired_roots`, `reclaim_orphans` and `retention_cutoff` raise `ValueError` below the constructor, against how-we-code's "Exceptions at two places only".

**What was checked.** The raises are at `trash.py:623` and `retention.py:81` and `:114`, exactly as cited. The constructor refuses a negative `trash_days` with the same message (`backend.py:218-219`). `run_retention` passes `limit=membership_budget` at both calls. The rule text in how-we-code §2 matches the review.

**Attempts to refute.**
- `origin/dev` already has a programmer-error `ValueError` below construction: `distance.py:41`, for a dialect the capability gate already withholds. The shape has precedent as a guard against misuse that no verb can trigger.
- `tests/storage/database/test_trash.py:2315` asserts the `retention_cutoff(aware, -1)` raise. Removing the check means changing that test. Behaviour at the verb level is unchanged.

**Verdict.** Confirmed. The precedent softens it but does not remove it. Confidence high.

**Severity.** Low.

## Findings the review missed, seen in passing

- `line_diff_stats_batch` panics on a zero cap as well as the single-pair form (executed above), and the panic fails the whole batch. This belongs with Q-24 rather than as a separate finding.
