# Validation of the PR 129 code style review, findings Q-1 to Q-13

Review validated: `agents/2026-12-09-a-files-history-is-complete-and-a-write-is-safe/reviews/2026-12-10-pr-129-code-style-review.md`, at HEAD `a910d1f5` against `origin/dev` (merge base `4cfbc4a2`).

## Summary

| ID | Review severity | Verdict | Validated severity | Confidence | Introduced by this PR? | Reason |
|---|---|---|---|---|---|---|
| Q-1 | High | Confirmed with correction | Medium | high | yes | `_execute_append` and its two-sentence reason were deleted; append and single-target edit now call `_execute_topology` with a one-line docstring. The same reason survives as a comment on `chmod` (`backend.py:852`), so "no text at HEAD" is too strong. |
| Q-2 | High | Confirmed with correction | Medium | high | yes | 17 positional seven-argument sites counted, all new (dev had 2, both in `integrity.py`). The `Finding` record itself is a NamedTuple, so the "bare tuple" rule fits only loosely; the substance is positional construction and a `str` reason. |
| Q-3 | High | Confirmed | High | medium | yes | Three methods repeat offload, compare and the same 15-line undecodable block; work items are a 4-tuple of unnamed booleans (dev: 3-tuple, one method); salvaged findings are tracked by list index and re-based in `version_reads.py`. |
| Q-4 | High | Confirmed | High | high | yes | Independent `ast` measurement reproduces every number: 214/114, 200/new, 190/76, 147/new lines; depths 4, 5, 5, 4; parameters 12, 11, 15, 9. |
| Q-5 | Medium | Confirmed | Medium | high | yes | `verify_append_base` returns `tuple[str | bytes, int, int]`; `append_rows` builds one inline with a bare `0` and reads `[0]`; `_VerifiedBase` sits 160 lines above in the same new module. |
| Q-6 | Medium | Partly confirmed | Medium | high | worsened (4 of the 8 `base_*` fields predate the PR) | Data clump and post-hoc assignment are real. The claim that `base_content` and `base_data` are exclusive is false: `staging.py:459-464` sets both for a bytes row with a rendering. The proposed single `body` field would drop that rendering unless a field is kept for it. |
| Q-7 | Medium | Confirmed | Medium | high | yes | 19-column row written in `_live_row`, `_completed_fallback_row` and as binds in `_insert_fallback_texts`; `_queue_archived` has 17 parameters, four of them output lists, and no docstring. |
| Q-8 | Medium | Confirmed | Medium | high | yes | Closures with `nonlocal` redefined per iteration; the three identical returns and the double `stop()` check are present; `RetentionMark.phase` has no reader in `src/` or `tests/`. |
| Q-9 | Medium | Partly confirmed; design disagreement with a ruling | Low | high | yes | `served_window` is an identity function patched only by tests, as claimed. Spec 13 section 3 chose this seam explicitly, including the module-import style and the `id(mapping)` dedup. The review's claim that the result already carries the counted bytes is wrong: the tests count pre-cut bytes, and the result carries cut bytes. |
| Q-10 | Medium | Confirmed with correction | Medium | high | yes | Body-field choice 9 sites and conditional content cast 9 sites confirmed. Raw-text bind is 3 identical sites plus one `u_content` variant. The two derived-state resets are not identical (`encoded`, `render_status` differ); the shared core is seven columns. |
| Q-11 | Medium | Confirmed with correction | Medium | high | yes (new copies; `INT_CEILING` and `SQL_INT_MAX` predate) | All sites confirmed. The direction "import `INT_CEILING`" is blocked by the layer ladder: `vfs.params` shares a rung with `vfs.storage.backends`. `SQL_INT_MAX` in the same package (`slices.py:55`) is the importable one. |
| Q-12 | Medium | Confirmed | Low | high | yes | `diff_line_count`, `_byte_line_count` and the inline byte copy at `topology.py:804-806` are all new; `line_count` still calls itself "the one line-count law". |
| Q-13 | Medium | Confirmed with correction | Low | high | yes | `history.py:248` branches on `profile.name == "postgresql"`; `version_reads.py:385`, `:597` and `descent.py:521` use `target_seek`. Behaviour is the same on every shipped profile. The `target_seek` docstring scopes the field to a deleted-side path lookup, so the fix should also widen that docstring. |

## Q-1. `_execute_topology` runs appends and single-target edits without the stated reason

**Claim as understood.** An append `write` and a single-target `edit` run under topology isolation through `_execute_topology`. The docstring that said why was deleted with `_execute_append`. Nothing at the call sites says why.

**What was checked.** `backend.py:823-825`, `:891-893`, `:1688-1694` at HEAD. `git show origin/dev:.../backend.py` lines 1604-1622. A search of `src/vfs` for the deleted wording and its synonyms.

- At dev, `_execute_append` carried: "An append locks its row and then reads its body. That read must see what a rival committed while the lock was waited for, which the op snapshot, taken before the wait, would hide."
- At dev, `_execute_topology` had a four-line docstring: "Topology options trade the op snapshot for the serialization point ...". At HEAD it is one line: "One serialized topology batch under topology isolation, taking held advisories on return."
- At dev every `edit` went to `_execute_file_write` (`backend.py:884`). At HEAD `if len(targets) == 1: return await self._execute_topology("edit", run, keyed)`.

**Attempts to refute.**

- Searched for the reason elsewhere. `backend.py:852`, the `chmod` call two methods away, says: "The rows are locked and then read, so the reads must see what a rival committed while the lock waited." `dialects.py:639` says topology verbs trade the op snapshot for the serialization point. `writes.py:328-329` (`edit_rows`) says a single-target edit locks its row, but not why the transaction must be under topology options. So the reason exists in the tree, but not at the two write call sites or on the helper they call.
- Spec 12 (`12-append-delta-history-and-edit-row-lock.md:61`, `:74`) chose the single-target row lock. It does not justify removing the docstring.

**Verdict.** Confirmed with correction.

**Corrections.** "No text at HEAD says why" is too strong; the same reason sits as a comment on `chmod` at `backend.py:852`. The cheaper direction is a two-line comment at lines 824 and 892, matching `chmod`, or the named wrapper the review proposes.

**Severity.** Medium. The missing sentence is a real trap for a later change, but the fact is recoverable from the adjacent `chmod` comment and the `edit_rows` docstring. No behaviour is at stake.

## Q-2. `Finding` built by position from seven fields at seventeen sites

**Claim as understood.** Seventeen sites outside `_finding` construct `Finding` with seven positional arguments, and `reason` is typed `str` although four values are used.

**What was checked.** `grep -rn "Finding(" src/vfs`, and every multi-line site opened.

- Sites: `version_reads.py` 103, 118, 122, 161, 208; `versions.py` 222, 236, 245, 511, 554, 563; `acceptance.py` 143, 170, 253; `write_checks.py` 151, 154, 158. Total 17, all positional, all seven arguments.
- At dev, `Finding(` appears twice, both in `integrity.py` (the class and `_finding`). All 17 sites are new.
- The record at dev and HEAD is identical: `target: str, vid, version: int, expected: str | None, reason: str, actual: str | None, body: str`.
- Reasons in use: `missing`, `unhashed`, `mismatch`, `chain` (the keys of `REASON_DETAILS`, `integrity.py:56-61`). `body` holds `"content"` or `"data"`.
- In `versions.py` all six sites are wrapped `_refusal(Finding(...), severity=Severity.warning)` after a `vid_at(...)` call.

**Attempts to refute.**

- Checked the cited rule. how-we-code "Small named types over bare tuples" (`context/standards/how-we-code.md:57`) is about `parts[2]`-style decoding. `Finding` is already a NamedTuple, so this rule fits only loosely. AGENTS.md "Code smells" lists primitive obsession and duplicated code, which fit.
- `tests/lint/` has no rule on keyword construction.
- The swap hazard (`expected` and `actual` both `str | None`) holds by inspection: `ty` would accept a swap.

**Verdict.** Confirmed with correction.

**Corrections.** The rule cited is a weak fit; the finding stands on primitive obsession (`reason: str`) and positional construction.

**Severity.** Medium. A real readability cost and a type hole, but no wrong site was found.

## Q-3. `BodyCheck` holds three copies of one screening sequence joined by an unnamed 4-tuple

**Claim as understood.** `screen`, `screen_ranged` and `check_items` each collect, offload, compare and classify, pass `tuple[str | bytes, bool, bool, bool]` work items, and repeat the undecodable-text block; `check_items` reports salvaged findings by list index.

**What was checked.** `integrity.py:127`, `:211`, `:342`, `:150-160`, `:170-195`, `:290-300`, `:310-332`, `:350-416`, `:446-470`; `version_reads.py:188-210`; `git show origin/dev:.../integrity.py`.

- Tuple literals: `items += [(body, True, False, True) ...]` and `items += [(body, True, False, False) ...]` at `:154-155`; same shape at `:296-297` and `:378-379`.
- `_digested` unpacks `body, decode, hashes, salvage = item` (`:458`); `_size` reads `item[0]` (`:468-469`).
- The undecodable block (salvage: serve and warn; else refuse and error, both with `_UNDECODABLE_TEXT`) appears three times with identical text at `:173-191`, `:311-329`, `:394-412`.
- `salvaged_findings.add(len(findings))` before `findings.append(...)` (`:369-374`, `:387-388`); `version_reads.py:196` re-bases with `base_offset + idx`.
- At dev: one `screen` method, `_digested(item: tuple[str | bytes, bool, bool])`.
- `_refusal` gained `severity` and now builds warnings (`:476`).

**Attempts to refute.**

- The three methods differ in keys (target string versus item id) and in ranged handling, so they are not literally one algorithm. The shared offload step, the 4-tuple and the classification block are still the same code. The duplication is real.
- The index-keyed set is correct today: the add precedes the append in each case.
- The proposed `salvaged` field on `Finding` changes NamedTuple equality; `version_reads.py:200` builds its key set from `(target, vid, version)` only, so that use is unaffected. Other equality uses were not exhaustively checked.

**Verdict.** Confirmed.

**Severity.** High. It is the integrity core, and a fix to the undecodable classification must be made in three places.

## Q-4. Four functions of 147 to 214 code lines

**Claim as understood.** `transfer_rows`, `_mint_replaced_page`, `restore_rows` and `read_version_rows` each exceed 145 code lines at depth 4 or 5, and two roughly doubled.

**What was checked.** An independent `ast` script (`measure.py` in the scratch directory) over HEAD and `4cfbc4a2`, counting lines after the docstring, parameters without `self`/`cls`, and depth over `if/for/while/with/try/match` with `elif` at its `if`'s level. Output:

```
HEAD     topology.py     transfer_rows (151, 214 lines, 12 params, depth 4)   _copy_bodies (760, 50, 7, 6)
4cfbc4a2 topology.py     transfer_rows (126, 114, 11, 3)                       _copy_bodies (565, 22, 7, 4)
HEAD     versions.py     _mint_replaced_page (460, 200, 11, 5)               (absent at base)
HEAD     trash.py        restore_rows (376, 190, 15, 5)
4cfbc4a2 trash.py        restore_rows (320, 76, 13, 3)
HEAD     version_reads.py read_version_rows (65, 147, 9, 4)                  (module absent at base)
HEAD     point_reads.py  _cut_rows (270, 42, 8, 5)  base (250, 27, 6, 4)
```

The cited locals exist: `trash.py:388-391` (`permit` five-argument `Callable`), `:430` (`claims`), `:484` (`moved_plan`), 11 lines with `m_` in `:488-530`; `versions.py:480` (`diff_candidates`), `:540` (`m = _RawMetrics(...)`). `_RestoreLadder` is at `trash.py:288`.

**Attempts to refute.** No phase boundary was found that a split would cross with shared mutable state beyond what the review names. No lint rule bounds function length. The shape is not justified by an engine cap.

**Verdict.** Confirmed.

**Severity.** High.

## Q-5. The verified append base is a bare three-tuple beside `_VerifiedBase`

**Claim as understood.** `verify_append_base` returns `tuple[str | bytes, int, int] | list[ResultError]`, and `append_rows` builds and reads such a tuple by position.

**What was checked.** `write_checks.py:47-50`, `:204-225`; `writes.py:387-438`. `write_checks.py` does not exist on dev.

- `verified_base: tuple[str | bytes, int, int] | None = None` (`writes.py:387`); inline tuple ending in `0` (`:393-399`); `stored = verified_base[0]` (`:405`); `stored_body, base_size, base_lines = verified_base` (`:427`).
- `_VerifiedBase(text: str, size_bytes: int, lines: int)` at `write_checks.py:47`, used by the edit path (`:57`, `:145`, `:172`).

**Attempts to refute.** The tuple admits `bytes`, which `_VerifiedBase.text: str` does not; that explains a separate shape but not a nameless one. The docstring names the elements in prose (`(decoded_body, size_bytes, lines)`), which is the review's point.

**Verdict.** Confirmed.

**Severity.** Medium.

## Q-6. `StagedEntry` carries the pre-image as loose `base_*` fields assigned after staging

**Claim as understood.** Eight optional `base_*` fields plus `is_append` describe the pre-image; two callers assign them after `put_file`; their invariants live in comments.

**What was checked.** `staging.py:90-101`, `:450-466`; `writes.py:425-438`; `write_checks.py:120-131`; `versions.py:376-399`, `:482-545`; `git show origin/dev:.../staging.py`.

- At dev, four exist: `base_version`, `base_size_bytes`, `base_content`, `base_data`. The PR adds `base_source`, `base_content_hash`, `base_lines`, `base_verified`, `is_append`.
- Post-hoc assignment confirmed at `writes.py:428-438` and `write_checks.py:127-131`.

**Attempts to refute.**

- The claim "`base_content` and `base_data` are exclusive" was tested against the staging code. `staging.py:459-464` sets `base_content` to the row's `content` when `source == "text"` **or** `"data" in row`, and `base_data = row.get("data")`. For a bytes row whose rendering was joined, both are set; the field comment says "its text rides base_content". They are exclusive only on the append path, which sets them explicitly (`writes.py:430-434`).
- The proposed `PreImage(body: str | bytes | None, ...)` therefore cannot hold a bytes body and its rendering together. The direction keeps behaviour only with a separate rendering field.

**Verdict.** Partly confirmed: the data clump and post-hoc assignment hold; the exclusivity claim is false and the direction as written is incomplete.

**Corrections.** Four of the eight fields predate the PR; the PR worsened an existing shape. `PreImage` needs a rendering field beside `body`.

**Severity.** Medium.

## Q-7. One 19-column version row in three places, and a 17-parameter helper with four output lists

**Claim as understood.** The version-row column set is written in `_live_row`, `_completed_fallback_row` and `_insert_fallback_texts`; `_queue_archived` takes four mutable output lists.

**What was checked.** `versions.py:772-800`, `:860-893`, `:917-978`, `:374-418`; `acceptance.py:353-368`. `versions.py` at dev is 213 lines with none of these functions.

- All three list the same 19 columns. `_queue_archived` has 17 parameters (measured), including `text_completions`, `binary_completions`, `fallback_texts`, `fallback_binaries`, and no docstring. `_insert_fallback_texts` has no docstring.
- `_completed_fallback_row` takes 11 positional parameters (measured); `acceptance.py:355-367` calls it positionally.
- The two loops at `:379-398` and `:400-417` differ only in where `bodies` comes from.

**Attempts to refute.** A missing NOT NULL column would fail loudly in tests; a nullable column added to only one list would not. No test comparing the three key sets was found. The `_insert_fallback_texts` bind list exists because of the `content` cast on byte-content engines; deriving names from a shared builder still works.

**Verdict.** Confirmed.

**Severity.** Medium.

## Q-8. Closures with `nonlocal` in the retention loop, and an unread `RetentionMark.phase`

**Claim as understood.** `run_retention` defines two `async def` closures per iteration that return loop state through `nonlocal`; `RetentionMark.phase` has no reader.

**What was checked.** `retention.py:66-70`, `:135`, `:201-312`; `grep -rn "RetentionMark\|next_mark\|\.phase" src tests`.

- Closures with `nonlocal has_more_roots` (`:247-262`) and `nonlocal next_mark` (`:269-290`); default-argument capture at `:269-273`.
- Three identical `Rows[Change](ops=("destroy",), rows=committed_rows, errors=committed_warnings)` returns (`:236`, `:240`, `:310`); `stop()` checked twice in six lines.
- `RetentionMark` is constructed at `:135` and only `.after` is read (`:308`). Tests read `next_mark` only as `is not None` (`test_trash.py:2566`, `:2795`). No reader of `.phase` exists.

**Attempts to refute.** The closures reset their `nonlocal` at the start of the body, which keeps a retried commit correct; that explains the reset, not the closure shape. `commit` is typed for `Rows[Change]` bodies only (`:202`), which is the constraint the review names.

**Verdict.** Confirmed.

**Severity.** Medium.

## Q-9. `served_window` is an identity function that exists for test counting

**Claim as understood.** `slicing.served_window` returns its argument, is patched only by tests, and adds an `account` flag and an `id()`-keyed set to production code.

**What was checked.** `slicing.py:123-165`; `point_reads.py:32`, `:44`, `:280-302`; `grep -rn served_window src tests`; spec `13-slice-merge-rendering-and-window-accounting.md:9`, `:58-88`; `tests/storage/database/test_ranged_reads.py:89-105`, `:386-440`.

- Identity confirmed: `def served_window(body: bytes) -> bytes: return body`. Four test files patch it; no `src` code observes it.

**Attempts to refute.**

- Spec 13 section 3 names `served_window` as "one shared accounting seam", prescribes the `account` keyword on `cut_row`, the module-import style, and the `id(mapping)` dedup. The shape is a ruling, not drift.
- The review says the count "is bytes delivered per row, which the result already carries". The tests count pre-cut bytes (`len(seen[0]) <= 4 + 6` for a 4-byte range, `seen[0] == TEXT.encode()` on the generic floor). The result rows carry the cut body. That part of the argument is wrong.
- The alternative of spying on the fetch is real: the `moved` fixture (`test_ranged_reads.py:89-105`) already spies on `reads_module.rows_by_path`, and the tests assert `sum(len(w) for w in seen) == sum(moved)`. For the derived-mount case in `tests/base/test_dispatch.py:2596`, no single fetch function was identified, so the outside count is less direct there.

**Verdict.** Partly confirmed; design disagreement with the spec 13 ruling.

**Corrections.** The tests count pre-cut bytes, not delivered bytes. The fetch-spy alternative exists for the database path.

**Severity.** Low.

## Q-10. Five expressions rewritten at every use

**Claim as understood.** Body-field choice, content cast, raw-text bind, derived-state reset, cleared tombstone and depth sort are written in full at two to nine new sites.

**What was checked.** Greps across `src/vfs`, every site opened.

- Body field `"content" if ... == "text" else "data"`: 9 sites, exactly as listed. Zero at dev in those modules.
- Conditional content cast `sql_cast(... LargeBinary).label("content") if profile.content_bytes else ...`: 9 sites, as listed (`writes.py:514` is multi-line). `acceptance.py:215` and `:307` use the cast unconditionally for a different purpose.
- Raw-text bind `sql_cast(bindparam("content", type_=LargeBinary()), Text)`: 3 identical sites (`versions.py:890`, `topology.py:819`, `:954`); `versions.py:834` is a `u_content` variant with a profile condition.
- Cleared tombstone `deleted_at=None, trash_root_id=None, name_generation=0`: 5 sites at HEAD in `trash.py` against 2 at dev.
- Depth sort: 2 sites, both new. `Path` subclasses `str` (`paths.py:179`), and `Path.depth` returns `str(self).count("/")` except for `/`; a minted ancestor is never `/`, so `(p.depth, p)` keeps order.

**Attempts to refute.**

- The two derived-state resets differ: `topology.py:918` sets `encoded=encoded_at_creation("file")`, `acceptance.py:402` sets `"encoded": False` and adds `render_status`, `render_source_hash`. The identical core is seven columns (`chunked`, `indexable`, `indexed_epoch`, `chunk_source_hash`, `chunk_generation`, `link_source_hash`, `link_generation`).
- `_material_values` (`writes.py:1277`), the ordinary write path, resets only `chunked` and `indexable` of those seven. So "a missed copy leaves a stale index flag" is not shown: the main write path already omits five of the seven, which suggests staleness is detected by hash elsewhere. A shared `DERIVED_RESET` must not be applied to `_material_values` without checking that.

**Verdict.** Confirmed with correction.

**Corrections.** Raw-text bind is 3 identical sites plus one variant. The derived-state resets share seven columns, not the whole set. The stated risk of a stale index flag is not demonstrated.

**Severity.** Medium.

## Q-11. Constants and checks defined again in new modules

**Claim as understood.** `2**31 - 1` gains three private copies; the undecodable-text message a second definition; the pair-slice formula two unexplained copies; `_TAIL_ARM_BINDS` no comment; the version-key format is written in two places beside its parser.

**What was checked.** `grep -rn "2\*\*31"` across `src/vfs`; `vid.py:62-80`; `history.py:48`, `:162-166`, `:182-187`; `version_reads.py:39`, `:478-481`, `:492`, `:594-598`, `:741-745`; `results/versions.py:332-336`; `write_checks.py:25`, `:44`; `tests/lint/test_code_shape.py:62-98`.

- Five definitions of `2**31 - 1`: `params.py:79`, `slices.py:55` (both at dev), and new `vid.py:62`, `history.py:48`, `version_reads.py:39`.
- `_UNDECODABLE_TEXT` defined in `integrity.py:64` and again in `write_checks.py:44`, although `write_checks.py:25` already imports from `integrity`.
- `max(1, min(membership_budget, (parameter_budget - 2) // 2))` at `version_reads.py:480` and `:598`, no comment on `- 2`.
- `_TAIL_ARM_BINDS: Final = 5` at `:492`, no comment.
- `f"{last_num}.{vid_at(...)}"` (`history.py:164`) and `f"{row.version}.{row.vid}"` (`results/versions.py:334`); no formatter in `vid.py`.

**Attempts to refute.** Checked the layer ladder. `vfs.vid` is in `IMPORTS_NO_VFS_MODULE`, so it must define its own ceiling, as the review allows. `vfs.params` and `vfs.storage.backends` share a rung, and "units that share a rung stay apart", so `history.py` and `version_reads.py` cannot import `INT_CEILING`. They can import `SQL_INT_MAX` from `slices.py` in the same package, or the ceiling from `vfs.vid` (a lower rung) if it were public.

**Verdict.** Confirmed with correction.

**Corrections.** The import target for the database modules is `slices.SQL_INT_MAX` or a public `vid` ceiling, not `params.INT_CEILING`.

**Severity.** Medium.

## Q-12. The line-count law has four implementations

**Claim as understood.** Beside `line_count` ("The one line-count law"), the change adds `diff_line_count`, `_byte_line_count`, and an inline byte copy of the diff law.

**What was checked.** `models/version.py:48-55`; `models/versioning.py:58-62`; `versions.py:992-1013`; `topology.py:784-826`; `versions.py:119-134`; `acceptance.py:424-446`; dev versions of both model modules.

- `diff_line_count` is new (absent at dev). `_byte_line_count` is `raw.count(b"\n") + 1 if raw else 0`. `topology.py:804-806` inlines the diff law for bytes at depth 6, three lines above `diff_line_count(row.content)`.
- `text_lines` from `_copy_bodies` feeds `lines_added` (`versions.py:134`), so the diff law is the right law there; the duplication, not the choice, is the issue.
- `BodyMetrics(..., len(raw), 0)` appears four times at `acceptance.py:428-438`.

**Attempts to refute.** `line_count`'s docstring speaks of stored `lines` columns, and `lines_added` is not one, so the docstring is not strictly false. "The one line-count law" still misleads a reader looking for line counting. Accepting `str | bytes` in both functions keeps behaviour for valid UTF-8 and for undecodable bytes alike, since both count `\n` bytes.

**Verdict.** Confirmed.

**Severity.** Low. Small, local and behaviour-neutral; the inline copy is the only part likely to drift.

## Q-13. `history.py` chooses the lateral spelling by engine name

**Claim as understood.** `batch_version_meta_statement` branches on `profile.name == "postgresql"` where sibling code branches on `profile.target_seek == "lateral"`.

**What was checked.** `history.py:244-252` (module new in this PR); `version_reads.py:385`, `:597`; `descent.py:521`; `dialects.py:383-395`, `:447`, `:467`, `:530`, `:577`, `:586`.

- `if profile.name == "postgresql":` then `.lateral("v")` confirmed.
- Only the `postgresql` profile sets `target_seek="lateral"`; `sqlite` and `generic` keep the default `"scalar_join"`. The change keeps behaviour on every shipped profile.

**Attempts to refute.**

- The `target_seek` docstring scopes the field to "a lookup on the deleted side that is driven by its list of target paths". `history.py` and `version_reads.py` both look up `vfs_versions` per entry, which is outside that stated scope. `version_reads.py` (also new) already stretches the field; `history.py` does not. The inconsistency is real; the field's documented meaning does not cover either new use.
- Other `profile.name` branches exist in `core.py:156`, `:274`, `embed.py:614`, `dialects.py:800`, all predating the PR. The pattern is not unique, but the field for this decision exists.

**Verdict.** Confirmed with correction.

**Corrections.** Switching to `target_seek` should come with a widened `target_seek` docstring (or a separate field), since neither version-table use is covered by the field's current text.

**Severity.** Low. No behaviour differs today; a profile override in a test would make the readers disagree.

## Findings the review missed, seen in passing

None that met the evidence standard.
