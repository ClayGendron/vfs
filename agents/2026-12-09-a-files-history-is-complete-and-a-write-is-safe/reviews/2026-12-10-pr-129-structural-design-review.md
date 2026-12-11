# Pull request 129: structural design review

Diff reviewed: `origin/dev...a910d1f5` (merge base `4cfbc4a2`, 37 commits, 67 files under `src/` and `crates/`, +8298/−1673). Lens: structural design only. That means the nouns (types, modules, tables), the verbs (public operations and their parameters), and where each piece of logic lives. Code style, correctness and security are out of scope, except where a design choice is the direct cause.

The storage-level design is sound where it is new: one stored live body, a history listing that reads no bodies, a replace that is one storage call, and retention cut into short commits. The weak points are of two kinds. First, three public or stored shapes become expensive to change at release: the live-version flag with no index and no constraint, the meaning of a version number passed to `read`, and the single `if_vids` map that carries two roles on a transfer. Second, the same protocol is now written in several places: replacing a live body has three executors, a two-path verb has two routers and two executors, and the admission of a live file to a history read is written twice. Three of those copies already disagree, and earlier reviews patched symptoms of two of them one line at a time.

## What is well shaped

- **`replace` is a storage operation, not a shell emulation.** The shell host's read, write and delete emulation is gone and `transfer(..., replace=...)` takes its place. One atomic call replaces three calls that could fail between steps. The default `replace=False` matches pyfilesystem2's `overwrite=False` (`../pyfilesystem2/fs/base.py:399`, `:1152`).
- **Cross-mount copy is a kernel-layer read and write; cross-mount move stays refused.** This is the layering of fsspec, where `GenericFileSystem._cp_file` branches on same filesystem or not (`../filesystem_spec/fsspec/generic.py:439-456`), and of pyfilesystem2, where `fs.copy.copy_file` takes two filesystems (`../pyfilesystem2/fs/copy.py:123`). Refusing the cross-mount move keeps one verb from silently losing atomicity.
- **`storage/dispatch.py` is a clean extraction.** It holds one match from operation to storage method and nothing else. It has one reason to change.
- **`history.py` lists versions without reading a body.** A listing costs in proportion to the rows returned. That is the per-verb-call rule.
- **Retention is sliced.** Each slice is one commit under the mount lock, bounded by the membership budget, and the lease is checked per slice. The lock is held for a commit, never for the pass. That is the per-lock rule.
- **`range_verified` is an honest field.** A ranged read says on each row whether the slice was checked against the whole-body hash. S3 takes the same position: a ranged GET does not validate the whole-object checksum (from documented behaviour).
- **`Needs.replaced` puts the replace on its own rung.** A replacing move needs `read_write` on the occupant and a replacing copy needs `contribute`. The right is named in the same table as every other right.
- **`transfer_replace: undoable` is a declared trait.** A backend that cannot replace refuses at the router. That is "declare, do not sniff".
- **The live body is stored once.** The head version row is a header with `body_is_live=True` and the body stays in `vfs_content` or `vfs_blobs`. A write does not copy the body it replaces until it replaces it.

## Map of nouns and verbs

| Noun or verb | Kind | Owner at HEAD |
|---|---|---|
| `versions(path, paths, after, limit)` | public verb | `base.py:923`, `storage/protocol.py:244` (`SupportsHistory`), `backends/database/history.py` |
| `read(version=, verify=)` | public parameters | `base.py`, `params.py`, `backends/database/version_reads.py` |
| `accept_body(path)` | public verb, system only | `base.py:1478`, `storage/protocol.py:259`, `backends/database/acceptance.py` |
| `move/copy(replace=, if_vids=)` | public parameters | `base.py:1622`, `:1681`, `pairs.py`, `preconditions.py:106`, `backends/database/topology.py` |
| cross-mount copy | kernel behaviour | `pairs.py:361` (`copy_across_mounts`) |
| `restore(to=, parents=)` | public parameters | `base.py:1297`, `:1367`, `backends/database/trash.py:376` |
| `Maintenance.retention`, `RetentionReport` | result field and type | `maintenance.py`, `backends/database/backend.py:1409`, `backends/database/retention.py` |
| `Versions`, `VersionRow` | result types | `results/versions.py:67`, `models/entry.py:703` |
| `EntryRow.range_verified`, slice markers | result field and rendering | `models/entry.py`, `storage/slicing.py`, `results/slice_marker.py` |
| `REPLAY`, `Replay`, `ReplayAnswer`, `IDEMPOTENT_OPS` | operation table | `ops.py:148-263` |
| `Needs.replaced`, `occupant_exists` | rights rung and refusal data | `ops.py:303`, `topology.py` |
| `VersionTarget`, `PublicVersionTarget`, `SupportsVersions` | storage protocol | `storage/protocol.py:208-235` |
| traits `versions`, `read_version`, `transfer_replace` | declared traits | `storage/protocol.py:139-143`, `backends/database/drivers.py:407` |
| `vfs_versions.source`, `body_is_live`, `lines_added`, `lines_removed`, `accepted_as_version` | columns | `models/rows.py:555-581`, `models/version.py` |
| version mint (`mint_versions`, `mint_replaced_copy_version`, `_mint_replaced_page`) | history writer | `backends/database/versions.py` |
| `write_checks.py`, `integrity.py` (`BodyCheck`) | write and read verification | `backends/database/` |
| `dispatch_storage` | operation to method match | `storage/dispatch.py` |
| `closed_error`, `invalid_path_error`, `gated_rel` | router helpers | `mounts.py`, imported back at `base.py:90-92` |
| `declared_traits` | backend trait table | `backends/database/drivers.py` |

## Findings

### S-1 (High) The head of a file's version chain is a flag with no index and no constraint

**Claim.** Every replacing write finds a file's live version row by reading all of that file's version rows, and nothing in the schema stops a file from having two live rows.

**Where.** `src/vfs/models/rows.py:555-581`; `src/vfs/storage/backends/database/versions.py:421-438` (callers `:184`, `:373`); `src/vfs/storage/backends/database/acceptance.py:327-336`; `src/vfs/storage/backends/database/version_reads.py:460`.

**Evidence.** `vfs_versions` declares a primary key on `(entry_id, version_number)` and nothing else: no `Index`, no `UniqueConstraint`. The lookup filters on a column outside that key:

```python
stmt = select(versions.c.entry_id, versions.c.version_number).where(
    membership(versions.c.entry_id, ids, profile),
    versions.c.body_is_live.is_(True),
)
```

The engine reaches the rows through the key prefix `entry_id` and must visit every version row of each file to test the flag. Three writers maintain the flag by hand: `_mint_replaced_page`, `mint_replaced_copy_version` and `acceptance._record_versions`. The readers disagree on what two live rows would mean. `versions.py:436-437` keeps whichever row comes last (`found[row.entry_id] = row.version_number`). `acceptance.py:336` calls `scalar_one_or_none()`, which raises. `version_reads.py:460` returns both rows. No version pruning exists in the diff, so a file's row count only grows.

**Prior art.** A head pointer on the file itself is the common shape. Google Drive stores `headRevisionId` on the file. JCR stores `jcr:baseVersion` on the node. Git keeps a ref. S3 derives `IsLatest` from version order and does not store a flag. All four are from documented behaviour, not verified against a checkout. The repository already declares partial indexes on both engines (`rows.py:498-504`, `_on_side`). The PR disagrees with the prior art: the head is a property of the history rows and has no enforced uniqueness.

**Why it matters.** The multiplier is per file write, about 1,050,000 a day. A file replaced by the nightly batch every night holds about 365 version rows after a year, so each of its writes visits 365 rows to find one. A 10,000-file batch of such files visits 3,650,000 rows in the mint. The cost grows with the age of the deployment, not with the batch. A schema change after release is a migration.

**Direction.** Either store the head on the entry (a `live_version` integer on `vfs_entries`, written in the same guarded UPDATE the write already issues), or declare a partial unique index on `(entry_id) WHERE body_is_live`. The second is the smaller change: it makes the lookup one index probe per file and makes two live rows impossible. Both keep behaviour.

**Known before?** New. The spec-13 and spec-15 reviews do not mention it.

### S-2 (High) One path-keyed `if_vids` map carries two roles on a transfer, and the single-form replacing copy has no precondition

**Claim.** On `move` and `copy`, the meaning of an `if_vids` key (a condition on the source, or a condition on the file being replaced) is decided by `replace`, by a hidden `source_only` flag, and by which verb is called, and `copy(src, dest, replace=True)` cannot carry any condition.

**Where.** `src/vfs/params.py:382-402`, `:662`, `:704`; `src/vfs/preconditions.py:106-141`; `src/vfs/base.py:1676`.

**Evidence.** For `move`, a key may name a source, or under `replace=True` a destination as well (`preconditions.py:119-122`). For `copy`, a key may name a destination only (`:124`). A copy therefore cannot state which version of the source it expects. `move(if_vid=)` is documented as "the vid of the source the move changes" and the kernel passes `source_only=if_vid is not None` to switch the destination role off (`base.py:1676`). A path that is both a source and a destination in one batch is refused because the map cannot say which role the key holds (`preconditions.py:134-136`). `copy` has no `if_vid`, and `params.py:662` refuses `if_vids` with the single form, so the single-form replacing copy overwrites whatever is there; a guard needs the batch form with one pair. The flag and the ambiguity refusal are the evidence that one map is doing two jobs.

**Prior art.** OpenDAL separates the roles by name. `CopyOptions` carries destination conditions (`if_not_exists`, `if_match`, `if_version_match`, `if_not_changed`) on every copy, and a separate `source_version` that "selects which stored version of the source" and is "not a condition on the destination" (`../opendal/core/core/src/types/options.rs:1083-1166`). Its specification states that `copy` and `rename` check the destination file (`../opendal/core/core/src/docs/specs/conditional-operations.md:18-21`). GCS names the two roles `ifGenerationMatch` and `ifSourceGenerationMatch`. S3 names them `If-Match` and `x-amz-copy-source-if-match`. WebDAV tags each condition in an `If:` header with the resource it applies to. The last three are from documented behaviour, not verified against a checkout. The PR disagrees: every system surveyed names the role in the parameter, not in the key.

**Why it matters.** This is public API. After release, the parameter names and their meaning are a compatibility constraint. Callers in a read, then replace, loop are the latency-sensitive audience, and the single form is the form they call. The only guarded replacing copy is the batch form with one pair, `copies=[(src, dest)]`. An unguarded replacing copy is the lost-update case the PR title promises to close.

**Direction.** Name the role in the parameter. One shape: `if_vid`/`if_vids` always conditions the source, and `if_dest_vid`/`if_dest_vids` always conditions the destination, on both verbs and both forms. `source_only` and the overlap refusal then disappear. This changes behaviour and the public surface.

**Known before?** Partly. Spec 08 decision 1 rules that `if_vid` on a single-form move "remains source-only", that a destination condition uses `moves=[(src, dest)]`, and that "`copy` takes no `if_vid`". It also documents last-writer-wins for an unkeyed destination. The spec gives the workaround and no reason for the asymmetry. The spec-08 design review H1 introduced `source_only` to resolve the ambiguity. The argument here: the workaround shows the single form is incomplete, a condition on a copy's source guards what gets copied, and every prior-art system offers both roles by name.

### S-3 (High) `rebuild` now destroys expired trash for good, under a retention period that lives in one process's constructor

**Claim.** The retention period that decides which deleted files `rebuild` destroys is a `DatabaseStorage` constructor argument, is not stored in the database, and cannot be seen or declined on the call that destroys.

**Where.** `src/vfs/storage/backends/database/backend.py:204`, `:218-219`, `:240`, `:1406`, `:1409-1447`; `src/vfs/storage/backends/database/retention.py:78-86`.

**Evidence.** `trash_days: int = 90` is a constructor argument and `0` is accepted (`backend.py:218` refuses only negatives). `_run_rebuild_retention` passes `trash_days=self._trash_days` (`:1431`) and is wired whenever `verb == "rebuild"` (`:1406`). The `rebuild` protocol method takes no argument. Before this PR nothing was destroyed until `destroy()` was called; the `destroy` docstring dropped that sentence. Two processes that open one database with different values each apply their own cutoff, and the shorter one wins without a record. The report's orphan count is read off the warning list: `orphans_reclaimed = len(outcome.errors)` (`:1441`). `reclaim_orphans` emits one `ResultError` per reclaimed row (`retention.py:184-193`), so the count is right only while every warning in that list is an orphan warning, and the list grows by one object per reclaimed row.

**Prior art.** The memo `context/research/2026-10-08-trash-as-a-tombstone-on-the-row.md` (line 66) records that MinIO bounds tombstone retention by lifecycle configuration stored with the bucket. The memo `context/research/2026-07-23-trash-prior-art-naming-and-restore.md` (line 72) records Drive's 30-day purge as a service policy. In both, the period is a property of the store, and every worker reads the same value. The PR disagrees: the period is a property of whichever process runs the rebuild.

**Why it matters.** The multiplier is per corpus, once a day, and the reference deployment requires the daily rebuild. An indexing worker built with a default or a test value now carries the authority to destroy. Destruction cannot be undone. Moving the period into the database after release is a schema change and a behaviour change at once.

**Direction.** Store the period where the mount's other shared facts live (the single-row `vfs_meta`), read it inside the retention pass, and keep the constructor argument only as the value written at first setup. Return the counts from `run_retention` as numbers, not as a list to be measured. Consider a `retention=False` argument on `rebuild` so the index can be rebuilt without destroying. The first two keep behaviour for a single process; the third adds a parameter.

**Known before?** Spec 15 point 4 and the overview rule that `rebuild()` runs retention automatically; the stated reason is that deployments get trash emptied and can observe it "without calling `destroy`". That reason supports where retention runs. It does not address where the period is stored. The storage location, the `0` value and the sniffed count are new.

### S-4 (Medium) Replacing a live file's body has three executors, and their lists of what to invalidate differ

**Claim.** The protocol "complete the live version row, open a new one, swap the body, reset derived state" is written three times, and the three copies reset different columns.

**Where.** `src/vfs/storage/backends/database/writes.py:138-159`, `:1277-1306`; `src/vfs/storage/backends/database/topology.py:855-961` (values at `:914-927`) with `versions.py:164-315`; `src/vfs/storage/backends/database/acceptance.py:318-417` (values at `:396-416`).

**Evidence.** The write path resets `chunked`, `encoded`, `indexable` and the render columns, and no index stamp:

```python
"chunked": False,
"encoded": encoded_at_creation(staged.kind),
"indexable": False,
```

The replacing copy and `accept_body` also clear five stamps the write path leaves alone:

```python
indexed_epoch=None,
chunk_source_hash=None,
chunk_generation=None,
link_source_hash=None,
link_generation=None,
```

`accept_body` writes `"encoded": False` as a literal where the other two call `encoded_at_creation`, which `models/entry.py:52` documents as "One rule for every creation site". `acceptance.py:42` and `:45` import four private names from two sibling modules (`_UNDECODABLE_TEXT`, `_refusal`, `_completed_fallback_row`, `_live_row`). The raw content insert `sql_cast(bindparam("content", type_=LargeBinary()), Text)` is written at `topology.py:819`, `topology.py:954` and `versions.py:890`. `mint_replaced_copy_version` is a single-row twin of `_mint_replaced`. Either the five stamps must be cleared, and the write path (about a million calls a day) is missing them, or they need not be, and two executors carry dead writes. The index decides staleness by `content_hash == chunk_source_hash` (`indexing.py:728`), which suggests the second.

**Prior art.** In POSIX, `cp` onto an existing file is an open and a write: one write path. S3 `CopyObject` onto an existing key creates a version by the same rule as `PutObject`. Both are from documented behaviour, not verified against a checkout. OpenDAL treats a copy's destination conditions as the write's conditions (`../opendal/core/core/src/docs/specs/conditional-operations.md:18-21`). The PR disagrees: a replacing copy is a second writer with its own minter.

**Why it matters.** A rule about what a new body invalidates now has to be changed in three files. The replacing copy also runs pair by pair inside the transaction that holds the mount's topology lock, while the `move` docstring tells pipelines replacing bodies at scale to prefer `write` or `copy` with `replace=True`. A 10,000-pair replacing copy holds that lock for the whole batch body, which the per-lock rule forbids.

**Direction.** One function owns "replace the live body of entry E with body B": the guarded entry UPDATE, the version completion, and the body swap. `writes`, the replacing copy and `accept_body` each prepare their inputs and call it. The invalidation list becomes one constant beside `_CLOBBER_COLUMNS`. Keeps behaviour, apart from settling which of the two invalidation lists is right.

**Known before?** A symptom was. The spec-07 code review finding 3 found `chunk_generation=None` and `link_generation=None` missing from `_execute_replace_copy` and fixed it in place "matching `acceptance.py`". The duplication that produced it was not raised.

### S-5 (Medium) `read(path, version=N)` accepts a number that `stat` returned, until the next write

**Claim.** A version number a caller holds from `stat`, `move` or `chmod` is readable through `read(version=N)` only while it is the head, and becomes `not_found` after the next write, although the same module already implements the seek that would answer it.

**Where.** `src/vfs/storage/backends/database/version_reads.py:431-490` (live-row branch at `:460`); `:232-312` (admission); `:378` (`batch_floor_meta_statement`).

**Evidence.** A public target whose version equals the entry's current version is served from the live row, whatever label that row carries. Any other public target must match a stored row's `(entry_id, version_number)` exactly. A move or a mode change raises the entry's version without storing a row. Spec 03 confirms the result: after a move tick, `read(new_path, version=2)` is `vfs.not_found (no version 2)`. The private target type floor-seeks `<= version` through `batch_floor_meta_statement`; the public one does not. So one integer namespace has two meanings: every number `stat` returns, and the subset `versions()` lists.

**Prior art.** Plan 9's `yesterday` selects "the most recent dump" at or before the date asked for, and `hist` prints names that are directly readable (`../plan9port/man/man1/yesterday.1`, `../plan9port/man/man1/hist.1`). The memo `context/research/2026-04-19-plan9-and-plan9port.md` covers the dump filesystem. Git resolves `rev:path` to the content as of that revision, whichever commit last changed the file (from documented behaviour). OpenDAL's `ReadOptions.version` takes an opaque version the store issued (`../opendal/core/core/src/types/options.rs`). Drive and S3 give revisions their own identifier namespace, separate from any counter (from documented behaviour). The PR sits between the two shapes: it reuses the counter as the name but answers only some of its values.

**Why it matters.** The multiplier is per verb call, and the caller holds a number from an earlier answer. An answer that is correct now and `not_found` a second later, for the same arguments and an unchanged body, is a contract a caller cannot plan around.

**Direction.** Floor-seek publicly: `read(version=N)` returns the body as of version N, for any N from 1 to the head. The statement exists. This changes behaviour, and it is a widening: a call that is refused today would succeed. The alternative is to issue version names from `versions()` only and refuse counters from `stat`, which needs a distinct name.

**Known before?** Yes, as a ruling. Spec 03 decision 4 rules exact-label reads below the head and gives no reason for refusing the gap. It gives a reason for the head exception: "so a caller passing `stat().one().version` after a move or metadata update still receives the current body". The spec-03 code review verified "public exact-label and metadata-gap semantics" as intended. The argument: the reason given for the head exception holds equally one write later, when the same call with the same number is refused.

### S-6 (Medium) `restore(to=, parents=)` is a second two-path verb built beside the pair machinery

**Claim.** A restore to a new path routes, admits and executes a move with its own copies of the router, the move executor and the directory mint, and two of those copies differ from the originals.

**Where.** `src/vfs/base.py:1367` (`_route_restore_to`) against `src/vfs/pairs.py:159-228` (`plan_two_path`); `src/vfs/storage/backends/database/trash.py:984-1040` (`_restore_moved_entry`) against `topology.py:509-579` (`_execute_move`); `trash.py:896-960` (`_mint_missing_parents`); `trash.py:506-508` against `topology.py:313`.

**Evidence.** `_route_restore_to` resolves both paths, checks same mount, runs the busy guard on both, checks the target path, gates the entry and routes vids. `plan_two_path` does the same sequence for `move` and `copy`. `_restore_moved_entry` writes the same values as `_execute_move` (`parent_id`, `path`, `name`, `ext`, `everyone_level`, `version + 1`, `updated_at`) and adds the tombstone clearing. The path budget differs: the restore checks `min(MAX_PATH_LENGTH, profile.key_byte_budget)` (`trash.py:506-508`); the move checks `MAX_PATH_LENGTH` alone (`topology.py:313`). `_mint_missing_parents` builds a directory row by hand with the literal `"encoded": True` (`trash.py:935`) and does not call `encoded_at_creation`.

**Prior art.** The memo `context/research/2026-07-23-trash-prior-art-naming-and-restore.md` surveys restore. Windows and macOS recreate the parent chain. `trash-cli` recreates parents and refuses an occupied site unless told to overwrite. JuiceFS restores with `RenameNoReplace` and returns `ENOENT` when the parent is gone (lines 22-49, 71-83). None of them offers a restore to a different path. OpenDAL's `RestoreOptions` has `version` and `if_not_exists` and restores in place only (`../opendal/core/core/src/types/options.rs:1294-1316`). Where a store does offer restore-elsewhere (S3), it is a copy of a version, a composition of two existing verbs (from documented behaviour). The PR agrees on `parents=` and goes beyond the prior art on `to=`.

**Why it matters.** Every rule of a move (budget, rights over the new path, descendant rewriting, posting moves) must now be kept in two files. The budget difference shows the copies have already drifted.

**Direction.** Model restore-to as restore composed with the existing move plan: the trash module clears the tombstone state and hands `(entry, new_path)` to the move executor, and the kernel routes it through `plan_two_path`. Directory minting goes through the one function the write path uses for parents. Keeps behaviour, apart from settling the path budget.

**Known before?** Symptoms were. The spec-16 code review finding 3 found `_mint_missing_parents` storing `"ext": None` where "every other directory creation/rename path stores `path.ext`", fixed in place. Finding 6 reordered validation in `_route_restore_to`. The overview rules that `to=` exists; its stated reason is that selective restore "matches Unix/Plan 9 ergonomics". The duplication was not raised.

### S-7 (Medium) `Versions` inherits from a path-keyed result type whose contract it has to override

**Claim.** `Versions(Rows[VersionRow])` overrides nine members of `Rows` to change the row key from path to `(path, vid)`, suppresses a type error to do it, and adds a second paging field beside an inherited one it never sets.

**Where.** `src/vfs/results/versions.py:67-210` (`:70`, `:82-105`, `:119`, `:149`, `:170`, `:195`); `src/vfs/results/envelope.py:507-560`; `src/vfs/models/entry.py:703`.

**Evidence.** `Rows` is keyed by path and pages with `next_after`. A history holds many rows for one path, so `Versions` overrides `__and__`, `__or__`, `__sub__`, `filter`, `merge`, `_demoted`, `with_mount`, `without_mount` and `to_str`. `merge` carries `# ty: ignore[invalid-method-override]` (`:119`), which is the type checker reporting that the subclass is not substitutable. Paging uses `next_versions: dict[Path, str]` (`:70`); the inherited `next_after` stays empty. In the batch form each file returns its own key, but `params.py` refuses `after` together with `paths`, so a batch key can only be used by calling again in the single form.

**Prior art.** In this repository, `Graph(Outcome)` and `Grants(Outcome)` are result types with their own row shape, and neither inherits from `Rows`. S3 `ListObjectVersions` pages with one composite marker (key and version id). Drive pages revisions per file with one `pageToken`. Both are from documented behaviour, not verified against a checkout. The PR disagrees with the in-repo precedent.

**Why it matters.** Every future method added to `Rows` must be checked against a subclass that breaks its key assumption. The paging vocabulary a caller learns for `ls` and `glob` does not apply to `versions`.

**Direction.** `Versions(Outcome)` with its own rows and one paging field, following `Graph` and `Grants`. If set algebra over histories is wanted, define it on `(path, vid)` there. Changes the type's base class; keeps wire behaviour.

**Known before?** The overview and spec 02 decision 1 rule `Versions(Rows[VersionRow])`; the stated reason is consistency with the earlier answer types ("Following `#122` (`Outcome`, `Rows[T]`, `paths=` in)"). Spec 02 already lists the key override as part of the decision. The argument: `Outcome` satisfies the same consistency without the path-key contract. A symptom was found: the spec-02 code review M1 found `merge_branches` dropping `next_versions` through the inherited `_demoted`, fixed by adding one more override.

### S-8 (Medium) A version row's payload form is a hidden discriminant, and tail reconstruction has two homes

**Claim.** Whether a version row holds a live header, a full snapshot, a unified diff or an append tail is decoded from three columns and the nullness of two more, and the logic that rebuilds a body from tails exists twice with only one copy used in production.

**Where.** `src/vfs/models/version.py:207-215`, `:219-250`; `src/vfs/storage/backends/database/version_reads.py:100`, `:661-691`; `src/vfs/storage/backends/database/versions.py:677-748`; `src/vfs/models/rows.py:575-577`.

**Evidence.** The four forms are told apart by `is_snapshot`, `body_is_live` and `version_diff IS NULL`, plus which of `content` and `data` is set. `stored_payload` reads `self.content if (self.is_snapshot or self.version_diff is None) else self.version_diff` (`version.py:212`). `version_reads.py:100` reads `not vrow["is_snapshot"] and (vrow["body_is_live"] or vrow["has_diff"])`. An append tail is `is_snapshot=False` with a null diff, a combination no column names; the only description is a comment on `data` (`rows.py:576`). `Version.reconstruct` was extended for tails (`version.py:244-250`) and has no caller in `src/`; its callers are `tests/models/test_models.py:598-634`. Production reconstruction is `version_reads._reconstruct_tail_chain`.

**Prior art.** Git's packfile stores an explicit object type per entry (base, offset delta, reference delta). Mercurial's revlog stores a base revision per entry. Both are from documented behaviour, not verified against a checkout. The PR disagrees: the type is implied.

**Why it matters.** This is stored data. A fifth form (a compressed tail, a binary delta) adds another combination of flags to every reader. A reader that misses one combination serves a diff as a body. The unused `reconstruct` is tested, so it will be kept in step by hand or drift.

**Direction.** A `payload_kind` column with a closed set of values (`live`, `snapshot`, `diff`, `tail`), written by the one mint. One owner for reconstruction: either the model method is the production path, or it is removed. A schema addition before release; keeps behaviour.

**Known before?** New.

### S-9 (Medium) The private version-read seam has no production user and is exported as public API

**Claim.** `VersionTarget` is constructed nowhere in `src/`, `SupportsVersions` is checked nowhere in `src/`, and both target types are in `vfs.__all__` though their docstrings call them private.

**Where.** `src/vfs/storage/protocol.py:208-235`, `:139-140`; `src/vfs/__init__.py:59`, `:120`, `:147`; `src/vfs/storage/backends/database/backend.py:340-341`; `src/vfs/mounts.py:650-659`; `src/vfs/storage/backends/database/version_reads.py` (seven `isinstance(..., PublicVersionTarget)` branches, `:99-710`).

**Evidence.** `VersionTarget` is documented "Private version-read target for rewind and replay". Neither rewind nor replay reads a version in this diff. The only construction in `src/` is `PublicVersionTarget(path, version, columns, verify=verify)` at `backend.py:340`. `read_versions` takes a union of the two types and tells them apart by `isinstance` at seven sites. The gate for a prior-version read does not ask for `SupportsVersions`: `version_read_refusal` asks for the capability `versions`, which is the listing operation, plus the trait `read_version` (`mounts.py:652-655`). The trait `versions: kept` is declared (`drivers.py:407`) and read nowhere. The lint allowance for a statement that names both sides of the tombstone grew by one entry, `version_reads.py::_fetch_all_side_entries`, which serves only the private target.

**Prior art.** OpenDAL exposes one read with one `version` option and no second internal target type (`../opendal/core/core/src/types/options.rs`). The PR disagrees.

**Why it matters.** Exported names are public API at release. An unused branch at seven sites is code a reader must hold in mind and a test must cover. A backend that lists versions but cannot read them, or the reverse, cannot say so, because one capability gates both.

**Direction.** Remove `VersionTarget`, the union and the `isinstance` branches until rewind or replay needs them. Drop both target types from `vfs.__all__`. Gate the prior-version read on its own protocol or its own capability. Keeps behaviour for every public call.

**Known before?** Spec 03 decision 3 rules the shared seam; its stated reason is that building rewind, replay and the public read "on one storage reader avoids duplicate verification and SQL paths". The argument against it: the second path does not exist yet, and the seam can be widened when its first user arrives. AGENTS.md lists speculative generality as a smell. The export and the gate are new.

### S-10 (Medium) Two history readers each write the live-file admission ladder, and choose the lateral join by different facts

**Claim.** `history.py` and `version_reads.py` each implement the same ordered refusals for a live file, and one decides the SQL shape from the dialect's name where the other reads a declared profile field.

**Where.** `src/vfs/storage/backends/database/history.py:95-131`, `:248`, `:48`; `src/vfs/storage/backends/database/version_reads.py:254-312`, `:385`, `:597`, `:39`.

**Evidence.** Both modules call `mappings_by_path` and `screen`, then walk the same ladder: trashed gives `not_found`, a miss gives its own error, a directory on the road gives `wrong_kind`, a kind outside `CONTENT_KINDS` gives `wrong_kind`, and a view that cannot read gives `permission_denied`. For the lateral join, `history.py:248` reads `if profile.name == "postgresql":` and `version_reads.py:385` reads `if profile.target_seek == "lateral":`. `target_seek` is a declared `DialectProfile` field (`dialects.py:447`). Both modules define `_INT_CEILING = 2**31 - 1`; `params.py:79` already exports `INT_CEILING`.

**Prior art.** AGENTS.md, "Lean on SQLAlchemy; keep profiles lightweight", and the standard's "declare, do not sniff": a decision is read from a declared field, never from a name. `version_reads.py` follows the rule; `history.py` does not.

**Why it matters.** An unknown dialect is stamped with its own name on the generic floor. A third engine that supports lateral joins gets the right SQL in one module and the fallback in the other. A change to who may read a file's history must be made twice.

**Direction.** One `admit_live_files` function in the module that owns `screen`, returning admitted entries and refusals. `history.py` reads `profile.target_seek`. One `INT_CEILING`. Keeps behaviour.

**Known before?** New. The spec-03 code review H2 fixed a per-row query in `_fetch_version_meta` and did not compare the two modules.

### S-11 (Medium) Extractions made for a line ceiling remain after the ceiling was removed, and one re-states the gate

**Claim.** `pairs.py` and three helpers in `mounts.py` exist to shorten `base.py`, the lint that required it was removed in the merge base, and `gate_cross_copy` re-writes the entry gate whose order `base.py` calls a promise.

**Where.** `src/vfs/pairs.py:66-106`, `:134-156`, `:159-228`; `src/vfs/base.py:90-92`, `:2767-2808`, `:3115-3160`; `src/vfs/mounts.py` (`closed_error`, `invalid_path_error`, `gated_rel`); `src/vfs/storage/backends/database/drivers.py` (`declared_traits`).

**Evidence.** Commit `a2db9144` ("Remove 1,000-line module size limit from lint checks (#128)") is an ancestor of the merge base. `pairs.py` describes itself as private to `vfs.base`. `plan_two_path` takes five callbacks back into the kernel (`resolve_terminal`, `busy_guard`, `gate_entry`, `permission_layers`, `invalid_path`), and three `Protocol` classes exist to type them, one documented as "matching `AsyncVirtualFileSystem._gate_entry`". `TwoPathPlan` carries `dict[Path, tuple[Path, Path]]`, and `base.py:2805` converts each tuple to a `Site`. `gate_cross_copy` repeats the refusal text `"operation 'read' is not declared by the storage mounted here"` at `:142`, `:148`, `:151`, where `_gate_entry` builds it once at `base.py:3147`. The three router helpers moved to `mounts.py` and are imported back under private aliases (`from vfs.mounts import closed_error as _closed`). `declared_traits`, the backend's trait table, moved into `drivers.py`, a module documented as holding driver and engine-URL concerns.

**Prior art.** fsspec keeps cross-filesystem copy in a wrapper class that owns its own dispatch (`../filesystem_spec/fsspec/generic.py:292`, `:439-456`). pyfilesystem2 keeps it in `fs.copy`, which calls only the public interface of both filesystems (`../pyfilesystem2/fs/copy.py:123`). In both, the cross-store layer depends on the public surface, never on callbacks into the single-store kernel. The PR agrees on the layer and disagrees on the dependency direction.

**Why it matters.** A module that needs five callbacks from its only caller is not a boundary. The gate's order is a security promise, and a second statement of it can fall out of step.

**Direction.** `copy_across_mounts` is the part with its own reason to exist: keep it in `pairs.py`, calling the kernel's public verbs. Move `plan_two_path` back as a method, or pass one object. `gate_cross_copy` calls `_gate_entry` three times. `declared_traits` returns to the backend. Keeps behaviour.

**Known before?** A symptom was. The spec-09 design review H2 found that reusing `_gate_entry(src_mount, "read")` skipped `check_target_path`, and the fix was the explicit re-statement that became `gate_cross_copy`. The docstrings shortened in `base.py` during the same extraction are in the code style review's scope.

### S-12 (Low) The replay table ships in `src/` and only tests read it

**Claim.** `REPLAY` and `IDEMPOTENT_OPS` have no reader in `src/vfs`, and `Replay.shape` is derived from the first element of a tuple.

**Where.** `src/vfs/ops.py:148-175`, `:263`; `tests/support/replay_contract.py:29`, `:461-474`; `tests/test_ops.py:388-407`.

**Evidence.** A search of `src/vfs` for `REPLAY` and `IDEMPOTENT_OPS` finds only `ops.py`. `shape` is `"idempotent" if self.answers[0].severity != "error" else "recognisable"` (`ops.py:169`): the table's order carries meaning no field names. `ReplayAnswer.form` is a bare string whose values are keys of test drivers.

**Prior art.** HTTP method idempotency is read by retrying clients. Smithy's `@idempotent` trait and the MCP tool annotation `idempotentHint` are read by client tooling. All three are from documented behaviour, not verified against a checkout. In each, the declaration has a production consumer. The PR declares without one.

**Why it matters.** The retry layer and the tool-description layer are the natural readers, and neither reads it. The table is a test fixture shipped in the wheel.

**Direction.** Either give it a reader (the kernel's retry decision, or the tool surface's idempotency hint), or move it to `tests/support/` beside the contract that uses it. Make `shape` a stored field. Keeps behaviour.

**Known before?** Spec 10 rules "Keep `REPLAY` private to `vfs.ops`" so the contract is machine-checked. The missing production reader is new.

### S-13 (Low) Five helpers measure a stored body, each returning its own positional tuple

**Claim.** The measurement of a body (hash, byte size, line count, decodability) is written in five modules with five return shapes.

**Where.** `src/vfs/storage/backends/database/versions.py:992` (`_measure_raw`), `:1011`; `acceptance.py:426` (`_measure_prepare`); `integrity.py` (`_digested`, `_UNDECODABLE_TEXT` at `:64`); `write_checks.py:44`; `src/vfs/pairs.py:236` (`_measure_body`); `writes.py:1339` (`_measure`); `topology.py:805`.

**Evidence.** `_UNDECODABLE_TEXT` is defined in `integrity.py` and again in `write_checks.py`. `_byte_line_count` is `raw.count(b"\n") + 1 if raw else 0`, and `topology.py:805` writes a byte line count inline, while `models/version.py:49` documents `line_count` as "The one line-count law".

**Prior art.** None needed; this is duplication inside the diff.

**Why it matters.** A disagreement on line count between the mint and the read check would report a sound body as corrupt.

**Direction.** One `BodyMetrics` owner with a text and a bytes entry point, in the module that owns `line_count`. Keeps behaviour.

**Known before?** New in this lens. The code style review covers the positional tuples.

### S-14 (Low) A kernel-cut slice learns whether it was verified by reading the error list

**Claim.** `slice_rows` decides `range_verified` for each row from the kinds of errors that came back beside it, not from a fact the storage states.

**Where.** `src/vfs/storage/slicing.py:128-150`, `:123`, `:183-198`.

**Evidence.** `unverified_paths` is built from errors of kind `integrity` or non-retryable `unavailable` (`:132`), and a row is verified when its source is checked and its path is not in that set (`:144`). `_normalize_engine_range` then repairs rows whose field is missing. `served_window` is an identity function kept in `src/` as an accounting seam for tests.

**Prior art.** HTTP separates the representation digest from the content digest of a range (RFC 9530, from documented behaviour). The server states which one it sent; the client does not infer it. The PR agrees on the field and disagrees on how it is filled.

**Why it matters.** A new error kind that also means "body not checked" must be added to this inference, or a slice is reported verified when it was not.

**Direction.** The full read that feeds a kernel cut returns the verified fact on the row, and `slice_rows` copies it. Keeps behaviour.

**Known before?** New.

## Considered and dropped

- **Diff statistics computed at write time.** The Rust kernel is capped (edit distance 4,096, 2 MiB changed), the bodies are already in hand, and spec 01 rules it. Plan 9 `hist -d` and git compute lazily, but the cost here is bounded.
- **`read(verify=False)` on the tool surface.** A per-request checksum switch has S3 precedent, and the warning rides the answer.
- **`ACCEPT_BODY_OPS` as a one-member set.** It follows the `MODE_OPS` precedent in the same table.
- **Session faces carry no `if_vids` on copy.** Sessions carry no vid preconditions on any verb; this predates the diff.
- **`accept_body` refused on a session.** A system session exists; only an anonymous one is refused.
- **Append reads back the prior version per call.** `append_rows` takes one entry, so the reads are constant per call.
- **`transfer_rows` loops pair by pair under the topology lock.** The loop predates the diff; its cost for replacing copies is folded into S-4.
- **Orphan phases walk every key.** Once a day on the rebuild, in bounded windows and short commits; the module docstring states the profile.
- **The system-only check for `accept_body` at both kernel and storage.** A check at each boundary is defence, not duplication.
- **`accepted_as_version` as a column name.** It says what it holds.
- **`accept_body` takes one path only.** A repair is rare and deliberate; a batch form can be added without breaking the single form.
- **The shell lists versions and cannot read one.** A gap in coverage, not a flaw in shape; it belongs in a spec of its own.
- **`occupant_exists` in refusal data.** It is gated on the caller's read right over the occupant, so it reveals nothing the caller cannot list.

## Sources

Repository memos cited: `context/research/2026-07-23-trash-prior-art-naming-and-restore.md`, `context/research/2026-10-08-trash-as-a-tombstone-on-the-row.md`, `context/research/2026-04-19-plan9-and-plan9port.md`, `context/research/2026-11-09-what-an-enterprise-scale-deployment-looks-like.md` (through the AGENTS.md multipliers).

Reference clones, read on 2026-12-10, each a sibling of the checkout, read only, nothing copied: `../opendal` at `2c8c0e58eea88ebce3b27c390bde0b2e494c28cc`, Apache-2.0; `../filesystem_spec` at `791fd9f8ba936827a6294df509aff45603dd9567`, BSD-3-Clause; `../pyfilesystem2` at `77a8562785fc37cb2e30bdcd39c133097ba62dce`, MIT; `../plan9port` at `460578a60d9134715472e769fda992f669c18db6`, MIT terms (Plan 9 Foundation, 2021).

Claims that rest on documented behaviour only, not verified against a checkout: every statement about S3, GCS, Google Drive, JCR, WebDAV, HTTP and RFC 9530, Smithy, the MCP tool annotations, git, Mercurial and POSIX.

Earlier reviews in this directory were read after the findings were drafted. No code was run and no test was executed; every claim is from reading the diff and the tree at `a910d1f5`.
