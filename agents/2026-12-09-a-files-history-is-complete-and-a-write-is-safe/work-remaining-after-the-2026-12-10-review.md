# Work remaining on pull request 129 after the review of 2026-12-10

Written on 2026-12-10 against `a910d1f5`, the head of `a-files-history-is-complete-and-a-write-is-safe`. This file lists the work the pull request still needs before it merges. It is not a spec and it holds no code. Each item names what is wrong, what was ruled, where the code is, and which review file holds the evidence. The four design changes each need a spec written and reviewed before they are built, as the sixteen pieces before them did.

## State

- **Completed on 2026-12-10 (PR #129 follow-up):** All PR-scoped defects (`CA-1`, `CB-2`), all four ruled design changes plus `S-8`/`S-9` ([Spec 17](17-body-version-pointer-and-payload-kind.md), [Spec 18](18-floor-seek-version-reads.md), [Spec 19](19-stored-trash-retention-period.md), [Spec 20](20-named-transfer-preconditions.md)), the append-chain fix (`CB-1`), all small fixes (`CA-2`, `CA-3`, `CA-4`/`Q-24`, `CC-2`, `CB-3`, `CC-3` docstrings), all High and Medium refactors (`Q-1`–`Q-8`, `Q-10`, `Q-11`, `Q-18`, `Q-20`, `Q-21`), and the applicable Low structural and style cleanups (`Q-16`, `Q-17`, `Q-19`, `Q-22`, `Q-25`, `S-10`–`S-13`, honoring the validation rulings on `S-11`, `Q-9`, and `Q-26`) have been built, tested on SQLite and live Postgres 19, and adversarially reviewed under [reviews/](reviews/) (`2026-12-10-spec-17..20-*-review.md`, `2026-12-10-cb1-code-review.md`, `2026-12-10-step-3-small-fixes-code-review.md`, `2026-12-10-step-4-refactors-code-review.md`, `2026-12-10-step-5-low-findings-code-review.md`). Of `Q-3`, `BodyCheck` now shares one work runner, `_run_work`, over a named work item, `_Work`; its three entry methods, `screen`, `screen_ranged` and `check_items`, were kept, so the one-entry-method direction was not taken (finding L3 of the follow-up review). Of `Q-4`, those commits left `transfer_rows` at 247 lines and `restore_rows` at 190: both were split on their phases in the follow-up commit `72e67ea1`, with behaviour unchanged on SQLite and Postgres 16 (finding M1 of [reviews/2026-12-10-pr-129-follow-up-code-review.md](reviews/2026-12-10-pr-129-follow-up-code-review.md)).
- **Remaining outside this pull request (separate specs):** `CC-3` purge behavior (ruling 5 — marking the lexical index stale on destroy), `CC-1` (batched restore/topology lock holding for named callers), and the pre-existing `lexical.py:325-329` tuple-`IN` slice.
- Baseline review snapshot (`a910d1f5`): five reviews read `origin/dev...a910d1f5` and eight validations checked every finding (51 distinct findings; 4 High, 19 Medium, 29 Low; 84 probes found nothing wrong; no authorization bypass and no new existence oracle).

## Rulings taken on 2026-12-10

These are recorded in [overview.md](overview.md) as well. Two of them replace an earlier ruling.

1. **The trash retention period is stored in the database.** It is one column on the single-row `vfs_meta`. Every process reads it inside each retention slice. The `trash_days` constructor argument only sets the value at first setup. Reason: `rebuild()` now destroys for good, and a period held per process lets the process with the shortest value destroy what another process meant to keep. Spec 15 point 4 stands: `rebuild()` still empties trash automatically. A `retention=False` argument on `rebuild` was considered and not taken.
2. **`read(path, version=N)` answers for every N from 1 to the head.** It returns the newest stored body at or below N. The answer row carries the stored row's own version. This replaces spec 03 decision 4, which served exact stored labels and the head only. Reason: a number that `stat` returned must keep naming the same body after the next write.
3. **A precondition names its role in the parameter, and the change is made in this pull request.** `if_vid` and `if_vids` always condition the source. New `if_dest_vid` and `if_dest_vids` always condition the file being replaced. Both verbs, both forms. This replaces spec 08 decision 1. Reason: the single-form replacing copy takes no condition today, a copy can never condition its source, and the public surface is cheap to change only before release.
4. **The entry row names its current body version, and the versions table stops tracking what is live.** A new `body_version` column on `vfs_entries` holds the version at which the current body started. `body_is_live` is removed from `vfs_versions`. Reason: the head lookup reads every version row of a file today, one column can hold only one head, and the closest prior art has this shape. A partial unique index on the flag was considered and not taken: on Postgres a column tested in a partial-index predicate counts as indexed, so every head change would stop being a heap-only update.
5. **A destroy marks the index stale, and the next `rebuild()` drops the destroyed file's lexical rows.** This is a spec of its own, outside this pull request, because the path predates it.
6. **Shell `cp -n -f` keeps the destination.** The code, the `cp` manual and the test at `tests/shell/test_host.py:1537` stand. Two sentences of spec 09 are corrected to match.

Prior art read for ruling 4 on 2026-12-10: MediaWiki `sql/tables.json` on `master` (`page.page_latest` is the "key to revision.rev_id of the current revision"; `revision` has no current flag); MinIO `cmd/xl-storage-format-v2.go` on `master` ("the most recently updated element in the array is considered the latest version"); Hibernate ORM `ValidityAuditStrategy.java` on `main` (the current audit row has no end revision; it is set when the row is superseded); PostgreSQL `src/backend/access/heap/README.HOT` on `master` ("indexed column" includes a column "tested in a partial-index predicate"). Google Drive `headRevisionId`, JCR `jcr:baseVersion` and WebDAV DeltaV `DAV:checked-in` are from documented behaviour, not read from a checkout. A marker on the version row appears where there is no separate entry row to point from.

## Order of work

The order is chosen so that no file is refactored before its behaviour is settled.

1. The two defects (`CA-1`, `CB-2`). They are small and independent of everything else.
2. The head pointer (ruling 4). It changes the schema and the files every later item touches.
3. Floor-seek reads (ruling 2). It reads `body_version`.
4. The snapshot on a damaged chain (`CB-1`). It lives in the mint that ruling 4 rewrites.
5. The stored retention period (ruling 1).
6. The named preconditions (ruling 3).
7. The small fixes.
8. The refactors and the style findings, last, on settled code.

Each behaviour change gets its test first, seen failing. Each schema or public-surface change gets a spec and a spec review first.

## Defects this pull request introduces

### CA-1 (High): `versions()` fails past 7,274 paths on Postgres

- **What happens.** `versions(paths=…)` serves 7,274 paths and fails at 7,275 with a non-retryable `vfs.unsupported` whose text is Postgres's "stack depth limit exceeded". SQLite serves every size. The 10,000-file listing that spec 02 names as its batch fails on the production engine.
- **Cause.** `_fetch_subjects` slices `(entry_id, version_number)` pairs at `min(membership_budget, parameter_budget // 2)`, which is 16,350 on Postgres. Each slice is one row-value `IN` list. Postgres's parser fails near 7,274 row constructors at the default `max_stack_depth`. The limit counts row constructors, not binds: a scalar `IN` of 32,000 binds parses.
- **Where.** `src/vfs/storage/backends/database/history.py:334-343`. The same construct is at `src/vfs/storage/backends/database/version_reads.py:418-423`; no verb reaches that one today, only the storage-level `read_versions` seam.
- **Fix.** The codebase already has both working shapes. One is a `VALUES` join, as `batch_version_meta_statement` at `history.py:249` does for this same listing. The other is a slice bounded by expression depth, as `scope.py:324` and `arms_within` do. A patch in a scratch script that capped the slice at 936 pairs served the 10,000-file listing on Postgres with every subject correct, in 11 statements. Both sites take the fix.
- **Test first.** A counted test on the Postgres leg: 10,000 paths in one call, and a case just past 7,274 pairs. It asserts the answer and the number of subject statements, never a time.
- **Evidence.** [reviews/2026-12-10-pr-129-correctness-security-review-pieces-1-2.md](reviews/2026-12-10-pr-129-correctness-security-review-pieces-1-2.md) and its validation.

### CB-2 (Medium): `edit` raises on a lone surrogate

- **What happens.** `edit` with a lone surrogate in `new` raises `UnicodeEncodeError` out of the verb. This holds on both engines and in every form run: single, `replace_all`, multi-file, keyed, a named caller and the system actor. `origin/dev` answered `vfs.invalid` in each. `write`, append, `move`, `copy` and a surrogate in `old` still answer `invalid`.
- **Cause.** `measure_text(text)` encodes the edited text before `validated_edit(...)` classifies it.
- **Where.** `src/vfs/storage/backends/database/write_checks.py:188-195`; the encode is at `src/vfs/models/version.py:88`; the classification is at `src/vfs/storage/editing.py:42-49`.
- **Fix.** Validate before measuring. The answer of `origin/dev` is the one to restore.
- **Test first.** `new="\ud800"` through the single, `replace_all`, multi-target and keyed forms.
- **Evidence.** [reviews/2026-12-10-pr-129-correctness-security-review-pieces-3-4.md](reviews/2026-12-10-pr-129-correctness-security-review-pieces-3-4.md) and its validation.

## Design changes ruled for this pull request

Each of these needs a spec in this directory, numbered 17 onward, and a spec review, before it is built.

### The head pointer (ruling 4; finding S-1, Medium)

- **What is wrong today.** Each replacing write finds the file's live version row with `WHERE entry_id IN (…) AND body_is_live IS TRUE`. `vfs_versions` has only its primary key `(entry_id, version_number)`. Measured on Postgres: 2,999 rows removed by filter and 97 buffers for a file with 3,000 versions, against 4 buffers for a file with one. Nothing prunes version rows, so the cost grows with the age of a deployment, on about 1,050,000 writes a day. Nothing in the schema stops two rows being live. Of the three readers, two keep the last row they see and one raises on a second row.
- **What was ruled.** `body_version` on `vfs_entries`, written in the guarded update the write already issues. `body_is_live` is removed. The old head is then the primary key `(entry_id, old body_version)`, and the head lookup statement disappears.
- **Why a new column.** The entry's `version` also ticks on move and chmod. The head of history is the version at which the current body started.
- **Where.** The schema: `src/vfs/models/rows.py:418-425` (entries) and `:572` (the flag). The lookup: `src/vfs/storage/backends/database/versions.py:421-438`, called at `:184` and `:373`. Writers of the flag: `versions.py:843`, `:886`, `:945`, `:982`; `acceptance.py:333-342`. Readers of the flag: `version_reads.py:100`, `:114`, `:158`, `:176`, `:372`, `:460`, `:506-507`, `:592`, `:609`, `:627`, `:634`; `versions.py:694`; `src/vfs/models/version.py:102`, `:126`, `:154`, `:209`.
- **What the spec must rule.** The column's name and type. Its value for a directory, for a tombstoned entry, for a file made by copy, and after a restore. How a reader asks "is this row the live one" once the flag is gone. Whether finding S-8 is settled in the same change (see "Not ruled" below): the flag is one of the facts that today tell a live header from a snapshot, a diff and an append tail.
- **Test first.** A counted test that a replacing write of a file with many versions issues no statement that reads its other version rows, on both engines.
- **Noted in passing by the validation.** `version_reads.py:100` holds a condition that can never be true. Nothing writes the diff payload form, on `origin/dev` or on this branch.
- **Evidence.** [reviews/2026-12-10-pr-129-structural-design-review.md](reviews/2026-12-10-pr-129-structural-design-review.md), finding S-1, and [its validation](reviews/2026-12-10-pr-129-structural-design-review-validation-s01-s07.md).

### Floor-seek reads (ruling 2; finding S-5, Medium)

- **What happens today.** After write, chmod and move, `stat` returns version 3 and `read(version=3)` returns the body. After one more write the same call answers `not_found: no version 3`. `read(version=1)` returns that body; `read(version=2)` is `not_found`.
- **What was ruled.** Any N from 1 to the head returns the newest stored body at or below N. N above the head stays `not_found`. The answer row carries the stored row's own version.
- **Where.** `src/vfs/storage/backends/database/version_reads.py:431-490` (the live-row branch at `:460`). The floor-seek statement exists: `batch_floor_meta_statement` at `:378`, used at `:482` for the private target. It is lateral on Postgres and a fallback on SQLite, it chunks by the membership budget, and it costs one seek per target.
- **What the spec must rule.** How the floor seek meets `verify=False`, a damaged row at the floor, a row that carries `accepted_as_version`, and a tombstoned file. Whether the private and public targets become one seek; if they do, finding S-9 is settled with it. Which tests of spec 03 that assert `no version 2` change.
- **A finding this may close.** `CA-3` (below) reports that the `accept_body` warning names a version a salvage read cannot find. With a floor seek, that number resolves to the row that holds the evidence. This is inferred, not executed; `CA-3` is checked again after this change.
- **Evidence.** [reviews/2026-12-10-pr-129-structural-design-review.md](reviews/2026-12-10-pr-129-structural-design-review.md), finding S-5, and [its validation](reviews/2026-12-10-pr-129-structural-design-review-validation-s01-s07.md).

### The stored retention period (ruling 1; finding S-3, High)

- **What happens today.** Two `DatabaseStorage` instances on one database, built with `trash_days=90` and `trash_days=0`. The first runs `rebuild` and keeps a trashed file. The second runs `rebuild` and destroys it. `restore` then answers `not_found`. No record says which process destroyed.
- **What was ruled.** The period is a column on `vfs_meta`, read inside each retention slice. The constructor argument sets it at first setup only.
- **Where.** `src/vfs/storage/backends/database/backend.py:204`, `:218-219`, `:240` (the argument), `:1406` (the wiring into `rebuild`), `:1431` (the value passed), `:1441` (the count). `src/vfs/storage/backends/database/retention.py:78-86`, `:184-193`. `vfs_meta` is at `src/vfs/models/rows.py:673-688`. The `destroy` call at the trash head uses the same value.
- **What the spec must rule.** What a process does when its constructor value differs from the stored one: the stored value wins, and the spec says whether the difference is logged. How the stored value is changed after first setup, and by whom. The cost is one single-row read per slice, which takes no lock on Postgres.
- **A second change in the same place.** `orphans_reclaimed` is read as `len(outcome.errors)`. The count is right today and matches the field's docstring, which counts entry keys. It breaks the day any other warning joins that list. `run_retention` returns the counts as numbers instead.
- **Evidence.** [reviews/2026-12-10-pr-129-structural-design-review.md](reviews/2026-12-10-pr-129-structural-design-review.md), finding S-3, and [its validation](reviews/2026-12-10-pr-129-structural-design-review-validation-s01-s07.md).

### Named preconditions (ruling 3; finding S-2, Medium)

- **What happens today.** Run through the public kernel on SQLite:

```
copy single replace=True (no guard)                          success
copy single replace=True if_vids={dest:vb}                   vfs.invalid 'copy takes if_vids with copies'
copy batch replace=True if_vids={dest: vb}                   success
copy batch replace=True if_vids={src: va}                    vfs.invalid 'each key of if_vids must be the path of a destination in copies'
move single replace=True if_vid=va (source)                  success
move single replace=True if_vid=vb (meant for dest)          vfs.conflict
move batch replace=True if_vids={src: va, dest: vb}          success
move batch [(a,b),(b,c)] replace=True if_vids={b: vb}        vfs.invalid 'if_vids names a path that is both a source and a destination'
```

- **What was ruled.** `if_vid` / `if_vids` always mean the source. `if_dest_vid` / `if_dest_vids` always mean the file being replaced. Both verbs, single and batch forms. The hidden `source_only` flag and the overlap refusal go.
- **Where.** `src/vfs/preconditions.py:106-141`; `src/vfs/params.py:382-402`, `:662`, `:704`; `src/vfs/base.py:1622-1680`. The cross-mount copy in `src/vfs/pairs.py` carries the same parameters. The `REPLAY` table in `src/vfs/ops.py` pins each verb's replayable shape and error-data keys. The sync face and the documentation pages under `documentation/reference/python-api/` follow.
- **New behaviour to build.** A source condition on `copy`. It is checked inside the transaction that holds the topology lock, where `transfer_rows` already reads the source's vid. On a cross-mount copy the source condition is judged on the source mount and the destination condition on the destination mount.
- **What the spec must rule.** The error kind and data keys when each condition fails. Whether a destination condition without `replace=True` is `invalid`. What a destination condition means when no file stands at the destination.
- **Prior art, as corrected by the validation.** GCS (`ifGenerationMatch`, `ifSourceGenerationMatch`) and S3 (`x-amz-copy-source-if-match`) name both roles; these are from documented behaviour. OpenDAL, read from its source, has destination conditions and a source version selector on copy, and no source condition.
- **Evidence.** [reviews/2026-12-10-pr-129-structural-design-review.md](reviews/2026-12-10-pr-129-structural-design-review.md), finding S-2, and [its validation](reviews/2026-12-10-pr-129-structural-design-review-validation-s01-s07.md).

## CB-1 (Medium): an append above a damaged row stores a version that cannot be read

- **What happens.** One archived row of an append chain is damaged at rest. Later appends each store another tail above it. Those new versions were whole and verified in memory when they were written, and they cannot be read back. Run on both engines, with version 4 damaged and 12 appends: `read(version=N)` serves 1 to 3, refuses 4 to 10 with `integrity:mismatch`, and serves 11 to 17. The live body stays correct.
- **What it is not.** Nothing is laundered. Every recorded hash is the true body's hash, and a verified read refuses.
- **The bound.** The loss ends at the chain's next snapshot. At most 8 healthy versions are lost for one damaged row.
- **Cause.** `_tail_anchor` asks for the anchor to be verified only when `tails_above == 0`. The fix for spec 12 High 1 was scoped to that case in its own words.
- **Where.** `src/vfs/storage/backends/database/versions.py:701-722`, and `:586-612`, which skips `_verify_snapshot_anchor` when that value is `None`.
- **What was ruled.** The fix goes in this pull request. The append stores a full snapshot when the chain below it does not prove; it is not refused. Spec 05 lets a healthy write proceed over damage, and the High 1 fix already falls back to a snapshot.
- **Cost note from the validation.** Verifying the anchor on every append reads the anchor's whole body, once per append where today's fix pays it for one append in ten. Checking each tail row's bytes against the matching slice of the live body, which is already in memory, with one anchor hash check, is the same input and output in bytes.
- **Test first.** Damage a tail, and separately the anchor with tails above it; append; read every version.
- **Rating.** Medium by its bounded and detected loss. Its sibling, spec 12 High 1, was rated High, and this case loses more.
- **Evidence.** [reviews/2026-12-10-pr-129-correctness-security-review-pieces-3-4.md](reviews/2026-12-10-pr-129-correctness-security-review-pieces-3-4.md) and its validation.

## Small fixes for this pull request

| Finding | What is wrong | Where | Fix |
|---|---|---|---|
| `CA-2` | `Versions.to_str()` prints a principal's name unescaped. `Principal` accepts any non-blank `sub`, a newline included, so one row renders as two table lines and can show a false `more:` line. | `src/vfs/results/versions.py:306-308` (`_render_row_line`) | Escape the cell as `Grants.to_str()` does. `subjects` takes the same path. |
| `CA-3` | After a move or chmod, the `accept_body` warning names the entry version, and `read(version=that, verify=False)` answers `not_found`. | `src/vfs/storage/backends/database/acceptance.py:253-261` | Name the completed row's label, as the overwrite path does since spec 05 H4. Checked again after the floor seek lands. |
| `CA-4`, `Q-24` | `line_diff_stats(a, b, 0)` panics in Rust and surfaces as `PanicException`. No verb passes 0; the only caller in `src/` uses the default cap of 4,096. The same lines hold 11 mixed signed and unsigned casts. | `crates/vfs-core/src/diff.rs:81` | Refuse or define a cap of zero. A Rust test for it. |
| `CC-2` | A budgeted `to_str()` of a sliced row cuts the real `[slice: ...]` marker and keeps a marker-shaped line from the file's own content. The one budget test of a sliced row asserts length only. | `src/vfs/results/render.py:766`, `:768`; the cut at `:354-366`; `tests/results/test_render.py:1598-1603` | Treat the marker as a part of the row that is never cut, as the errors section is. A test that the real marker survives a budget. |
| `CB-3` | Spec 09 says the last of `-n` and `-f` wins. The code keeps the destination, which is GNU `cp`'s behaviour. | Two sentences of [09-cross-mount-copy-and-shell-transfers.md](09-cross-mount-copy-and-shell-transfers.md) | Correct the spec. No code change. |
| `CC-3` (text only) | Docstrings added by this pull request say a destroy "removes rows for good". The destroyed file's lexical rows stay until a later index build. | `src/vfs/storage/backends/database/trash.py:46-48`; `src/vfs/base.py:1248-1255` | State the lag in both docstrings. The behaviour change is ruling 5, outside this pull request. |

## Refactors for this pull request, behaviour kept

These follow the design changes, because they touch the same files.

- **`Q-3` (High).** `BodyCheck` holds three copies of one screening algorithm. Its work items are a tuple of four booleans with no names; `origin/dev` had one method and a three-tuple. Salvaged findings are tracked by list index. The direction is one algorithm and a named type for the flags.
- **`Q-4` (High).** Four functions run 147 to 214 code lines at nesting depth 4 or 5: `transfer_rows` (`topology.py:151`, 214 lines, was 114, 12 parameters), `_mint_replaced_page` (`versions.py:460`, 200 lines, 11 parameters), `restore_rows` (`trash.py:376`, 190 lines, was 76, 15 parameters) and `read_version_rows` (`version_reads.py:65`, 147 lines). The direction is to split on the phase boundaries the code already marks with blank lines, and to name the tuples each phase passes. The head pointer rewrites `_mint_replaced_page`, and the named preconditions rewrite part of `transfer_rows`.

The Medium style findings, each with what the validation corrected:

| Finding | What it says | Correction from the validation |
|---|---|---|
| `Q-1` | `_execute_topology` now runs appends and single-file edits, and its docstring is one line. | The reason does survive as a comment on `chmod` at `backend.py:852`. Restore it on the function. |
| `Q-2` | `Finding` is built by position from seven fields at 17 sites. | `Finding` is already a NamedTuple; the finding is the positional construction and the `str` reason. |
| `Q-5` | The verified append base is a bare three-tuple although `_VerifiedBase` exists in the same module. | None. |
| `Q-6` | `StagedEntry` carries the pre-image as eight loose `base_*` fields assigned after staging. | The proposed single `body` field would lose data: `staging.py:459-464` sets both `base_content` and `base_data` for a bytes row that has a rendering. Four of the eight fields predate this pull request. |
| `Q-7` | `versions.py` writes the same 19 columns in three places; `_queue_archived` has 17 parameters, four of them output lists, and no docstring. | None. The head pointer changes these rows. |
| `Q-8` | `run_retention` redefines closures with `nonlocal` on every loop pass; `RetentionMark.phase` is never read. | None. The stored retention period changes this function. |
| `Q-10` | Five SQL and row expressions are rewritten at every use. | 9 body-field sites and 9 content-cast sites hold. The two derived-state resets share only 7 columns, and the stale-flag risk the review named is not shown. |
| `Q-11` | Constants and checks that exist are defined again in each new module. | `params.INT_CEILING` cannot be imported: `vfs.params` shares a layer rung with the storage backends. `slices.SQL_INT_MAX` is the one these modules can import. |
| `Q-18` | `pairs.py` carries its plan in bare tuples and a dict whose boolean means "was cross-mount". | None. |
| `Q-20` | `backend.py` and `base.py` were compressed: `**cast("Any", kw)` on the call to `transfer_rows`, one-letter lambda parameters, reasons cut from six docstrings. | Running `ty` on a scratch file showed the cast hides a misspelled keyword. `_ann_indexed` lost its last caller in `src/`. |
| `Q-21` | The public `read` docstring is one dense block and the public `versions` docstring is one line. | The `after` text in `PARAMS` does not reach the docs page. Both docstrings change again with rulings 2 and 3. |

Evidence: [reviews/2026-12-10-pr-129-code-style-review.md](reviews/2026-12-10-pr-129-code-style-review.md) and its two validations.

## Outside this pull request

No spec is written for any of these yet.

- **`CC-3`, ruled (ruling 5).** `_purge` (`trash.py:1097-1160`) names no lexical table, and `build_epoch` is a no-op while no live entry awaits encoding, so a destroyed file's rows in `vfs_lex_docs`, `vfs_lex_postings` and `vfs_lex_df` stay through `rebuild()` until an unrelated write. No verb surfaced them: `grep` and `search` returned nothing to the system or to a caller with no grant, and rankings matched a store where the file never existed. Whether the gram posting tables keep destroyed ids the same way was not examined. The purge's table list predates this pull request.
- **`CC-1` (Medium).** A `restore` batch from a named caller issues two statements per target while it holds the topology lock: about 20,000 statements for 10,000 refused targets, against 4 for the system actor. On Postgres, `delete`, `move`, `restore`, `destroy` and retention by every actor wait for the batch's whole body. A principal with no grant can hold that queue with absent paths and repeat the call; anonymous cannot. `move` and `delete` of live directories by a named caller share the per-target shape. The shape and the waits are the same on `origin/dev`; this pull request adds one route into it. It is against the "Per lock" rule of `AGENTS.md`.
- **A sibling of `CA-1`, not probed.** `src/vfs/storage/backends/database/lexical.py:325-329` slices row-value triples at 10,889 on Postgres, above the 7,274 limit. It predates this pull request. Whether a search can ask for that many posting blocks in one statement is not known.

## Not ruled

These were confirmed and no ruling was taken on them. A later pass decides each.

- **`S-8` (Medium).** A version row's payload form (live header, snapshot, diff, append tail) is implied by flags and decoded at five reader sites. The two homes of tail reconstruction disagree on a bytes chain: `Version.reconstruct` raises where production serves the body, and that method has no production caller. The review's direction is a `payload_kind` column with a closed set of values. Ruling 4 removes one of the flags involved, so its spec is the natural place to settle this.
- **`S-9` (Low).** `VersionTarget` is built nowhere in `src/` and `SupportsVersions` is checked nowhere, and both target types are in `vfs.__all__`. A public name is cheap to remove only before release.
- **The rest, all Low.** Structural: `S-4`, `S-6`, `S-7`, `S-10`, `S-11`, `S-12`, `S-13`, `S-14`. Style: `Q-9`, `Q-12`, `Q-13`, `Q-14`, `Q-15`, `Q-16`, `Q-17`, `Q-19`, `Q-22`, `Q-23`, `Q-25`, `Q-26`. Correctness: `CB-4` and `CC-4`, both informational, neither reachable through a public verb. Each has its section in the review files and their validations.

Three corrections to carry forward when these are picked up: the fix proposed for `S-11` would change behaviour, because `gate_cross_copy` differs from the entry gate on purpose in three checks; execution found no stale derived state behind `S-4` and no path-budget difference behind `S-6`; and `Q-9` disagrees with a seam that spec 13 section 3 chose.

## The evidence

All under [reviews/](reviews/), each named `2026-12-10-pr-129-…`. Every correctness finding carries its repro script inline. The Postgres commands in them name ports 15416 to 15446, which were scratch servers; set `VFS_TEST_POSTGRES_URL` to a running server instead.

| Review | Findings | Validation |
|---|---|---|
| `structural-design-review.md` | `S-1` to `S-14` | `…-validation-s01-s07.md`, `…-validation-s08-s14.md` |
| `code-style-review.md` | `Q-1` to `Q-26` | `…-validation-q01-q13.md`, `…-validation-q14-q26.md` |
| `correctness-security-review-pieces-1-2.md` | `CA-1` to `CA-4` | `…-pieces-1-2-validation.md` |
| `correctness-security-review-pieces-3-4.md` | `CB-1` to `CB-4` | `…-pieces-3-4-validation.md` |
| `correctness-security-review-pieces-5-6.md` | `CC-1` to `CC-4` | `…-pieces-5-6-validation.md` |

## One line

Two defects, four ruled design changes, one history fix, six small fixes and thirteen behaviour-keeping cleanups stand between this pull request and its merge; three more findings need specs of their own.
