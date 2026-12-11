# Validation of the structural design review of pull request 129, findings S-1 to S-7

Review validated: `agents/2026-12-09-a-files-history-is-complete-and-a-write-is-safe/reviews/2026-12-10-pr-129-structural-design-review.md`, findings S-1 to S-7. Tree: `a910d1f5` (HEAD `06b0d03e` differs from it only by two review files). Engines: SQLite through `aiosqlite`, and Postgres 16 with pgvector 0.8.1. The Postgres server named in the brief (port 15416) was not listening; the one running on port 15426 was used, in a uniquely named schema that each script dropped. Scripts are under `/tmp/claude-0/s/077154300902/scratchpad/validate-structural-1/`.

## Summary

| ID | Review severity | Verdict | Validated severity | Confidence | Introduced by this PR? | Reason |
|---|---|---|---|---|---|---|
| S-1 | High | Confirmed with correction | Medium | high | yes | Measured: the head lookup visits every version row of the file on both engines (Postgres 3,000 rows removed by filter, 97 buffers against 4). No index or constraint serves it. The proposed partial index works only if its predicate matches the `IS TRUE` / `IS 1` the code emits; a plain `WHERE body_is_live` index is ignored by the planner on both engines. |
| S-2 | High | Confirmed (design disagreement with a ruling) | Medium | high | yes | Executed: single-form `copy(..., replace=True)` takes no condition; a copy cannot condition its source; a key that is both source and destination is refused. Spec 08 decision 1 rules all of it. A guarded form exists (`copies=[(src, dest)]`). OpenDAL is cited for role separation but its copy has no source condition either. |
| S-3 | High | Confirmed with correction | High | high | yes (the automatic run); the constructor argument and `0` are pre-existing | Executed: a second process with `trash_days=0` destroys a file that the first process's `rebuild` kept, and `restore` then answers `not_found`. The count is one warning per reclaimed entry key per table, not per row, and it matches the field's docstring today. |
| S-4 | Medium | Partly confirmed | Low | high | yes | Three executors and three value lists exist. Executed: after `refresh` and `rebuild`, all three leave identical chunks, edges, gram postings and search hits. The extra stamp clears cause a redundant re-split, not stale state. `"encoded": False` equals `encoded_at_creation("file")`. |
| S-5 | Medium | Confirmed (design disagreement with a ruling) | Medium | high | yes | Executed: `read(version=3)` with the number `stat` returned succeeds, then answers `not_found: no version 3` after the next write. Spec 03 decision 4 rules this behaviour. |
| S-6 | Medium | Partly confirmed | Low | high | yes | The parallel router and executor exist. The claimed budget drift has no effect: `min(1024, key_byte_budget)` is 1,024 on all three profiles, and both paths refuse `unaddressable` at the same bound. Only the detail text differs. The prior-art statement that no trash offers restore elsewhere is misstated for Explorer and Finder. |
| S-7 | Medium | Confirmed with correction | Low | high | yes | The override count is ten, not nine (`reorder_by_paths` is missing). The `ty: ignore` on `merge` is not evidence about the path key: `Rows.merge` carries the same ignore, and ty flags any subclass `merge` with the `Iterable[Self]` signature. |

## S-1: the head of a version chain is a flag with no index and no constraint

**Claim as understood.** Each replacing write finds a file's live version row with a statement that filters `body_is_live` outside the key, so it visits every version row of that file. Nothing in the schema prevents two live rows.

**What was checked.**

- `src/vfs/models/rows.py:555-581`: `vfs_versions` has a primary key on `(entry_id, version_number)` and no `Index` or `UniqueConstraint`. `body_is_live` is not in `origin/dev`'s `rows.py` (`grep -c` gives 0), so the PR adds it.
- Emitted DDL on SQLite: `PRIMARY KEY (entry_id, version_number)`, no other index. On Postgres, `pg_indexes` lists only `vfs_versions_pkey`, and `pg_constraint` lists only the primary key.
- One replacing write was recorded. It issues exactly one head lookup: `SELECT vfs_versions.entry_id, vfs_versions.version_number FROM vfs_versions WHERE vfs_versions.entry_id IN (?) AND vfs_versions.body_is_live IS 1` (`versions.py:421-438`; callers `:184` and `:373`).
- SQLite measurement (`s1_sqlite.py`): a file written N times through `DatabaseStorage.write`, plus a control file with one version. Cost is in hundreds of VM steps, the suite's own `sqlite_steps` counter:

```
EXPLAIN QUERY PLAN: SEARCH vfs_versions USING INDEX sqlite_autoindex_vfs_versions_1 (entry_id=?)
steps(x100) file with 101 versions: 11     file with 1 version: 6
steps(x100) file with 1001 versions: 56
steps(x100) file with 3001 versions: 156
with partial unique index WHERE body_is_live IS 1: SEARCH ... USING INDEX scratch_live (entry_id=?)   steps 6
```

The cost is linear, about 5 VM steps per version row, and a partial index whose predicate matches makes it constant.

- Postgres measurement (`s1_pg.py`): 3,000 versions of one file, beside 40,000 other files and 20,000 more replaced versions, after `ANALYZE`:

```
/a.md  Bitmap Heap Scan on vfs_versions (actual rows=1)
         Filter: (body_is_live IS TRUE)   Rows Removed by Filter: 2999
         Buffers: shared hit=97  -> Bitmap Index Scan on vfs_versions_pkey (actual rows=3000)
/b.md  Index Scan using vfs_versions_pkey   Filter: (body_is_live IS TRUE)   Buffers: shared hit=4
partial unique index WHERE body_is_live,       query IS TRUE: still Bitmap Heap Scan, 2999 removed, 97 buffers
partial unique index WHERE body_is_live,       query = true : Index Scan using scratch_live, 3 buffers
partial unique index WHERE body_is_live IS TRUE, query IS TRUE: Index Scan using scratch_live2, 3 buffers
```

- The three readers: `versions.py:436-437` keeps the last row in a dict. `acceptance.py:329-336` calls `scalar_one_or_none()`, which raises on two rows. `version_reads.py:460` fetches every live row, but `:461-462` also keeps the last one in a dict. Version rows are deleted only by `destroy` (`trash.py:1156`); nothing prunes them.

**Attempts to refute.**

1. *The engine might use the key prefix and stop early.* Refuted by measurement: the planner visits every row of the file on both engines.
2. *An existing index might serve it.* None exists on either engine.
3. *The growth might be too small to matter.* Per row the cost is small: 0.36 ms against 0.02 ms for 3,000 rows on Postgres, and 97 buffers against 4. With the "Per file write" multiplier (about 1,050,000 a day), a file the nightly batch replaces holds about 365 rows after a year. A 10,000-file batch of such files visits about 3.65 million rows, about 120,000 heap buffers at the measured 79 blocks per 3,000 rows. That is seconds a night, not a crisis. It grows with the deployment's age and never shrinks. The schema shape is cheap to fix before release and a migration after it.
4. *Two live rows might be impossible.* No path that creates two was found: each writer completes the old row before inserting the new one, under the entry's guarded update. The missing constraint is a latent integrity gap, not a reachable bug.

**Verdict.** Confirmed with correction.

**Corrections.**

- `version_reads.py:460` does not "return both rows" to the caller. It fetches both and keeps the last, as `versions.py` does. Two readers keep the last row and one raises.
- The direction must match the emitted predicate. On both engines, a partial index declared `WHERE body_is_live` is not used by the `IS TRUE` / `IS 1` the code emits (measured above). The index must be declared with the same `IS TRUE` form, or the lookups must change to `= true`. The repository's `_on_side` helper shows partial indexes are already declared on both engines.
- A unique partial index also needs every writer to complete the old live row before inserting the new one, in the same transaction, because Postgres checks a non-deferred unique index per statement. `mint_replaced_copy_version` does this (`_apply_completions` before `bulk_insert(live_row)`). The other two writers need the same order.
- Cost of the direction: one index entry per file (about 10 million at the reference scale), and one delete plus one insert in that index per replacing write. Both engines support it within the caps. A `live_version` column on `vfs_entries` is also feasible. It writes in the guarded update the write already issues, but it does not enforce uniqueness on the history table.

**Prior art.** Google Drive `headRevisionId`, JCR `jcr:baseVersion`, git refs: matches documented behaviour as known. S3 `IsLatest`: matches documented behaviour as known for the API; how S3 stores it internally is not public, so "does not store a flag" cannot be checked. The analogy is fair: each keeps one addressable head.

**Severity.** Medium. The cost is real and grows without bound, but per write it is small. No double-live state can be reached.

## S-2: one path-keyed `if_vids` map carries two roles on a transfer

**Claim as understood.** On `move` and `copy`, an `if_vids` key means a source or a destination depending on `replace`, a hidden `source_only` flag, and the verb. A single-form replacing copy cannot carry any condition.

**What was checked.** `preconditions.py:106-141`, `params.py:382-402`, `:662`, `:704`, `base.py:1622-1680`. On `origin/dev`, `move` already took source-keyed `if_vid` / `if_vids`. The destination role under `replace=True`, `copy(if_vids=)`, `source_only` and the overlap refusal are new. Executed through the public kernel on SQLite (`s2.py`):

```
copy single replace=True (no guard)                          success=True
copy single replace=True if_vids={dest:vb}                   vfs.invalid 'copy takes if_vids with copies'
copy single if_vid=vb                                        TypeError: unexpected keyword argument 'if_vid'
copy batch replace=True if_vids={dest: stale}                vfs.conflict
copy batch replace=True if_vids={dest: vb}                   success=True
copy batch replace=True if_vids={src: va}                    vfs.invalid 'each key of if_vids must be the path of a destination in copies'
move single replace=True if_vid=va (source)                  success=True
move single replace=True if_vid=vb (meant for dest)          vfs.conflict
move single replace=True if_vids={dest: vb}                  vfs.invalid 'move takes if_vid with src and dest, and if_vids with moves'
move batch replace=True if_vids={src: va, dest: vb}          success=True
move batch [(a,b),(b,c)] replace=True if_vids={b: vb}        vfs.invalid 'if_vids names a path that is both a source and a destination'
copy batch [(a,b),(b,c)] replace=True if_vids={b: vb}        vfs.invalid 'if_vids names a path that is both a source and a destination'
```

**Attempts to refute.**

1. *A guard may exist on the single form.* None does. A caller must switch to `copies=[(src, dest)]`.
2. *Intent.* Spec 08 decision 1 rules every part of it. Single-form `if_vid` on `move` "remains source-only", a destination condition uses `moves=[(src, dest)]`, and "`copy` takes no `if_vid`". Unkeyed destinations are documented as last-writer-wins. This is a ruling, so the finding is a design disagreement, not a defect.
3. *The ambiguity refusal may be needed.* On `move` under `replace=True` it is, because a key can name either role. On `copy` it is not needed: a copy key can only name a destination, yet a key that is also a later pair's source is still refused (last line above). That supports the finding: the refusal is an artifact of one map serving two roles.
4. *"The lost-update case the PR title promises to close" is left open.* Partly refuted: the guarded batch form exists and works, so the gap is in the API's shape, not in what can be guarded.

**Verdict.** Confirmed as a design disagreement with a ruling.

**Corrections.**

- OpenDAL supports the finding less than stated. Its `CopyOptions` has destination conditions and a source *version selector*, and no source *condition* (`../opendal/core/core/src/types/options.rs:1083-1166`, checked). Its specification says `copy` and `rename` check the destination file (`conditional-operations.md:18-21`, checked). On copy, OpenDAL therefore matches what vfs offers: destination conditions only. "Every system surveyed names the role in the parameter" holds for GCS and S3, and for OpenDAL only for the selector.
- "A copy therefore cannot state which version of the source it expects" is accurate, and OpenDAL shares the gap.

**Prior art.** OpenDAL: checked against a checkout, as corrected above. GCS `ifGenerationMatch` / `ifSourceGenerationMatch`: matches documented behaviour as known. S3 `x-amz-copy-source-if-match` for the source: matches documented behaviour as known. Whether S3 `CopyObject` honours a destination `If-Match` was not confirmed; S3's conditional writes were documented first for `PutObject` and `CompleteMultipartUpload`. WebDAV tagged `If:` lists (RFC 4918): matches documented behaviour as known.

**Direction.** `if_dest_vid` / `if_dest_vids` beside source-only `if_vid` / `if_vids` is feasible. It is kernel and parameter work with no engine cost, and a public API change. On `copy`, a source condition is new behaviour: it needs the source's vid checked inside the transaction that holds the topology lock, which `transfer_rows` already reads.

**Severity.** Medium. The shape is public and hard to change after release. A guarded form exists today, and the ruling chose the current shape deliberately.

## S-3: `rebuild` destroys expired trash under a retention period held in one process's constructor

**Claim as understood.** `rebuild` now destroys deleted files older than `trash_days`. That period is a constructor argument, not stored in the database, so two processes on one database apply different cutoffs. The report's orphan count is the length of the warning list.

**What was checked.**

- `backend.py:204`, `:218-219`, `:240`: `trash_days: int = 90`, only negatives refused, kept on the instance. `:1406` wires `_run_rebuild_retention` when `verb == "rebuild"`. `:1431` passes `trash_days=self._trash_days`. `:1441` reads `orphans_reclaimed = len(outcome.errors)`.
- On `origin/dev`, `trash_days`, the refusal of only negatives, and its use by `destroy` at the trash head (`:1024`) all already exist. The PR adds the automatic run in `rebuild`.
- `vfs_meta` (`rows.py:673-688`) is a single-row table holding the mount's shared facts (`mount_identity`, embedding model, `grant_revision`). It has no retention column.
- Spec 15 point 4 rules the automatic run and its reason ("observe ... without calling `destroy`"). It says nothing about where the period is stored.
- Executed (`s3.py`): two `DatabaseStorage` instances on one SQLite file, `trash_days=90` and `trash_days=0`:

```
trash ls after delete: ['/.vfs/trash/doc.md']
rebuild trash_days=90: success True retention destroyed=0 orphans_reclaimed=0
trash ls: ['/.vfs/trash/doc.md']
rebuild trash_days=0 (second process, same db): success True retention destroyed=1 orphans_reclaimed=0
trash ls: []
restore: [ResultError(kind=vfs.not_found, path='/.vfs/trash/doc.md')]
```

- Count: `reclaim_orphans` (`retention.py:184-193`) emits one warning per aged entry key in the slice, per table. For `vfs_versions` that is per entry, however many rows the entry has. `destroy_expired_roots` returns no warnings on success. `RetentionReport` documents `orphans_reclaimed` as counting "orphaned body and version entry keys" (`results/maintenance.py:79`).

**Attempts to refute.**

1. *The period might be read from the database.* It is not. Each instance uses its own value.
2. *Intent.* The automatic run is ruled. Where the period is stored was never ruled. The `destroy` docstring was rewritten to say `rebuild` also destroys, so the behaviour is declared but the hazard is not.
3. *Pre-existing?* A process with a short period could already destroy through `destroy("/.vfs/trash")`, but only when a caller asked for it. The PR gives the daily index pass, run by whichever worker holds the lease, that authority without a call that names destruction.
4. *The count is wrong today?* It is not wrong. The only warnings in the list are orphan warnings, and the count matches the documented "entry keys" semantics. The fragility claim stands: any future warning in that list would be counted as an orphan.

**Verdict.** Confirmed with correction.

**Corrections.**

- `trash_days` as a constructor argument, and `0` being accepted, predate the PR. "The `0` value ... are new" is wrong. What is new is that `rebuild` applies them automatically.
- `reclaim_orphans` emits one warning per reclaimed entry key per table, not per reclaimed row. The list grows by one object per key, bounded by the membership budget per slice.

**Prior art.** MinIO lifecycle configuration stored with the bucket: matches the cited memo (`2026-10-08-trash-as-a-tombstone-on-the-row.md:66`) and documented behaviour as known. Drive's 30-day purge as a service policy: matches the memo (`2026-07-23-trash-prior-art-naming-and-restore.md:72`) and documented behaviour as known. JuiceFS, which the same memo calls the closest cousin, also keeps its trash-days setting in the volume's format record, which every client reads (documented behaviour as known). The analogy is fair.

**Direction.** A retention column on the single-row `vfs_meta`, read inside each slice, is feasible on both engines. It costs one schema column and one indexed single-row read per slice, which is a plain read that takes no lock on Postgres. Returning counts as numbers from `run_retention` is a private change. A `retention=False` argument on `rebuild` adds a protocol parameter.

**Severity.** High. Destruction cannot be undone. It runs daily by design. It is governed by whichever process's configuration happens to run the pass.

## S-4: replacing a live body has three executors with different invalidation lists

**Claim as understood.** "Complete the live version row, open a new one, swap the body, reset derived state" is written in `writes.py`, `topology.py` (with `versions.mint_replaced_copy_version`) and `acceptance.py`. The lists of what they reset differ, so either the write path misses invalidations or the other two do work that is not needed.

**What was checked.**

- `writes.py:138-159` (`_CLOBBER_COLUMNS`) and `:1277-1306` (`_material_values`): resets `chunked`, `encoded=encoded_at_creation(kind)`, `indexable` and the render columns. It leaves `indexed_epoch`, `chunk_source_hash`, `chunk_generation`, `link_source_hash` and `link_generation` alone.
- `topology.py:907-927` and `acceptance.py:396-416` also clear those five stamps. `acceptance.py` writes `"encoded": False`, which equals `encoded_at_creation("file")` (`models/entry.py:52-60` returns `kind == "directory"`).
- `acceptance.py:42` and `:45` import `_UNDECODABLE_TEXT`, `_refusal`, `_completed_fallback_row` and `_live_row`. The raw content insert `sql_cast(bindparam("content", type_=LargeBinary()), Text)` is at `topology.py:819`, `:954` and `versions.py:890`. All confirmed.
- How the stamps are used: the chunk pass skips an entry whose `content_hash == chunk_source_hash` under the current generation (`indexing.py:722-730`), and it sets `indexed_epoch=None` for every entry it re-splits (`indexing.py:361-363`). So on the write path, a new body re-splits and is re-posted through the pass, without the write clearing the stamps itself.
- Executed (`s4.py`): three files indexed with body OLD, then given body NEW, one by each executor, beside a control file created with NEW. `accept_body` was driven by changing `vfs_content` underneath and calling it as the system actor:

```
after replacements, before any pass
/w.md write        chunked=0 encoded=0 indexable=0 epoch=1    chunkhash_ok=0    chunks=['oldword ...'] edges=['/t_old.md']
/c.md copy         chunked=0 encoded=0 indexable=0 epoch=None chunkhash_ok=None chunks=['oldword ...'] edges=['/t_old.md']
/a.md accept_body  chunked=0 encoded=0 indexable=0 epoch=None chunkhash_ok=None chunks=['oldword ...'] edges=['/t_old.md']
after refresh (identical for all four files)
chunked=1 encoded=1 indexable=1 epoch=2 chunkhash_ok=1 linkhash_ok=1 chunks=['newword beta||See [t](/t_new.md).|'] edges=['/t_new.md']
grep 'oldword': []     grep 'newword': ['/a.md', '/c.md', '/fresh.md', '/src.md', '/w.md']
after rebuild: identical again; search 'newword' lists all five, 'oldword' none
```

- Round-trip case (`s4b.py`): body A indexed, then replaced by B, then by A again, with no pass between. The write path keeps its chunk row (id 1, epoch 1) because of the fingerprint skip. The replacing copy re-splits (new chunk id 5, epoch 2). Both end correct, and grep finds the right file for each word.

**Attempts to refute.**

1. *Is any derived row (chunks, postings, embeddings, edges) left stale by one executor and not another?* No. After `refresh` and after `rebuild`, chunks, extracted-link edges, gram postings (grep) and lexical search agree across all three executors and the control.
2. *Are the five extra clears dead writes?* In the normal case they change nothing observable. In the round-trip case they cost a re-split and a re-post the write path avoids. Spec-07 code review finding 3 found they mattered for a replacing copy whose *source is unhashed* (null `content_hash`), and it also guarded `links.py`. A write always hashes its body, so the write path does not meet that case. The difference has a historical reason. It is still duplication.
3. *Lock claim.* `transfer_rows` takes `serialize(session, tables.lock)` as its first statement (`topology.py:179`). The same holds on `origin/dev` (`:160`) for every move and copy, so the lock is held for the whole batch body before this PR. The PR adds the per-pair version mint (pre-image read, hash, diff statistics) inside it, and the `move` docstring now points pipelines at `copy(replace=True)`. The point is real, but the lock was there before and is not specific to the three-executor structure.

**Verdict.** Partly confirmed. Confirmed: three executors, three value lists, private cross-module imports, the repeated raw insert. Refuted: any present divergence in derived state. The executed comparison shows identical derived rows, and the "dead writes" branch of the either/or holds, apart from the unhashed-source case.

**Corrections.** `"encoded": False` is the same value `encoded_at_creation` gives for a file. The literal is a style point, not a behaviour difference. The lock observation is pre-existing structure that the PR makes heavier.

**Prior art.** POSIX `cp` onto an existing file opens the destination with truncation and writes: matches documented behaviour as known. S3 `CopyObject` onto a versioned key makes a new version as `PutObject` does: matches documented behaviour as known. OpenDAL's copy conditions checking the destination: checked against a checkout. The analogy (one write path) is fair.

**Direction.** One owner for "replace the live body of entry E with body B" is feasible on both engines and keeps behaviour. Making the invalidation list one constant forces a choice: keep the five clears (a re-split on round trips) or drop them (which needs the `links.py` null guard to stay). Moving the replacing copy's mint out of the topology lock is a separate, larger change. It would need the pre-image read and the measurement done before the lock and rechecked under it.

**Severity.** Low. It is an ownership smell with one earlier patched symptom, and no present behaviour divergence.

## S-5: `read(path, version=N)` accepts the number `stat` returned until the next write

**Claim as understood.** A version number from `stat` reads the body while it is the head and answers `not_found` once a later write stores a new head, although a floor-seek statement already exists.

**What was checked.** `version_reads.py:431-490`, and `batch_floor_meta_statement` at `:378`, used at `:482` for the private target. Executed (`s5.py`):

```
stat version after write+chmod+move: 3
   version=3: success=True body='one\n'
versions(): [(1,)]
after next write, stat version: 4
   version=3: success=False  ('vfs.not_found', 'Not found: no version 3')
   version=1: success=True body='one\n'
   version=2: success=False  ('vfs.not_found', 'Not found: no version 2')
```

**Attempts to refute.**

1. *Intent.* Spec 03 decision 4 rules exactly this: exact labels below the head, and the head exception "so a caller passing `stat().one().version` after a move or metadata update still receives the current body". It is a ruling, so the finding is a design disagreement.
2. *The reason for the head exception might not apply one write later.* It does apply: the same number from the same `stat` names the same body, and the head exception exists for exactly that case. The spec gives no reason for refusing the gap.
3. *The floor seek might be unsafe publicly.* The private seam already floor-seeks with verification and authorized tombstones, on both engines (lateral on Postgres, a fallback on SQLite).

**Verdict.** Confirmed as a design disagreement with a ruling.

**Corrections.** None of substance.

**Prior art.** Plan 9 `yesterday` selects "the most recent dump" (`../plan9port/man/man1/yesterday.1:16-35`), and `hist` prints dump names that are readable files (`hist.1:15-33`): checked against a checkout. Git `rev:path`: matches documented behaviour as known. OpenDAL `ReadOptions.version` is an opaque version the store issued, and a missing one is an error (`options.rs:251-259`): checked against a checkout. Drive and S3 revision identifiers: matches documented behaviour as known. The analogy is fair: vfs reuses a counter as the name, which the others avoid.

**Direction.** A public floor seek is feasible and bounded. The statement exists, chunks by the membership budget, and costs one seek per target. It widens behaviour (refusals become answers) and must decide which `vid` the answer row carries: the requested label's or the floor row's.

**Severity.** Medium.

## S-6: `restore(to=, parents=)` is a second two-path verb beside the pair machinery

**Claim as understood.** Restore-to has its own router (`_route_restore_to`), move executor (`_restore_moved_entry`) and directory mint (`_mint_missing_parents`), and two of these differ from the originals: the path budget and the `encoded` literal.

**What was checked.**

- `base.py:1367-1430` against `pairs.py:159-228`: the same sequence (resolve both, same-mount check, busy guard on both, target-path check, gate, vid routing), written twice. Confirmed.
- `trash.py:984-1040` against `topology.py:509-579`: the same entry values plus tombstone clearing. Restore-to also moves postings (`trash.py:588`, `move_postings`) and rehomes the fs edge with `rehome_fs_rows`, where the move uses `repoint_fs_row`. These are parallel helpers, and they are consistent.
- Budget: `trash.py:505-509` uses `min(MAX_PATH_LENGTH, profile.key_byte_budget)`; `topology.py:313` uses `MAX_PATH_LENGTH`. Executed (`s6.py`):

```
MAX_PATH_LENGTH 1024 key_byte_budget {'sqlite': 4096, 'postgresql': 2704, 'generic': 1700}
min per profile {'sqlite': 1024, 'postgresql': 1024, 'generic': 1024}
move /e -> /LLL.../e      vfs.unaddressable 'the path would exceed 1024 bytes'
restore /d to=/LLL.../d   vfs.unaddressable 'rewritten path exceeds the path length limit'
```

- `_mint_missing_parents` writes `"encoded": True` (`trash.py:935`). That equals `encoded_at_creation("directory")`.

**Attempts to refute.**

1. *Do the copies already differ in behaviour?* No. The `min` is 1,024 on every declared profile, so both refuse at the same bound with the same kind. Only the detail text differs, and the `encoded` literal holds the same value. The drift is textual.
2. *Is the duplication real?* Yes. Router, executor and parent mint are parallel. Spec-16 code review finding 3 (`"ext": None`) is an earlier symptom of the same duplication, fixed in place.
3. *Intent.* The overview rules that `to=` exists. It does not rule a separate router.

**Verdict.** Partly confirmed. The duplication is confirmed. "The copies have already drifted" is refuted as a behaviour claim: the budget difference is inert and the `encoded` value is equal.

**Corrections.**

- The budget difference changes no outcome on any profile. It is a different expression of the same bound, with a different refusal detail.
- Prior art: "None of them offers a restore to a different path" is misstated for Windows Explorer and macOS Finder. Both let a user drag an item out of the bin into any folder (documented behaviour as known). freedesktop `trash-restore`, JuiceFS and OpenDAL restore in place only: matches the memo and the checkout (`options.rs:1294-1316`, checked).

**Direction.** "Restore in place, then move" does not work as stated: the main use of `to=` is an occupied original path, where an in-place restore is refused. What is feasible is a shared executor: one function that rewrites an entry's path, parent, label and descendants and moves postings, taking a flag to clear tombstone state. The kernel could route `to=` through `plan_two_path` with a restore operation. Both are feasible on both engines with no new statement shapes.

**Severity.** Low.

## S-7: `Versions` inherits from a path-keyed result type whose contract it overrides

**Claim as understood.** `Versions(Rows[VersionRow])` overrides nine members to re-key rows by `(path, vid)`, suppresses a type error to do so, and adds `next_versions` beside an inherited `next_after` it never sets.

**What was checked.** `src/vfs/results/versions.py` defines `__and__`, `__or__`, `__sub__`, `filter`, `merge`, `_demoted`, `reorder_by_paths`, `with_mount`, `without_mount` and `to_str`: ten overrides of `Rows` or `Outcome` members, plus a helper `_as_version_dict`. `next_versions: dict[Path, str]` is at `:70`. `params.py:599` refuses `after` beside `paths` for `versions`. `Rows.merge` (`envelope.py:681`) carries the same `# ty: ignore[invalid-method-override]`. `Ranking(Rows[SearchHit])` overrides nothing. `Graph` and `Grants` derive from `Outcome`. A scratch subclass of `Rows[VersionRow]` whose `merge` repeats `Rows.merge`'s own signature, with no ignore, was type-checked:

```
error[invalid-method-override]: Invalid override of method `merge` ... Definition is incompatible with `Rows.merge`
info: parameter `results` has an incompatible type: `Iterable[Rows[VersionRow]]` is not assignable to `Iterable[Probe]`
```

**Attempts to refute.**

1. *The ignore shows non-substitutability caused by the key change.* Refuted. ty flags any subclass classmethod taking `Iterable[Self]`, including `Rows.merge` against `Outcome.merge`. The ignore comes from that signature and says nothing about the path key.
2. *The in-repo precedent might favour subclassing.* `Ranking` subclasses `Rows`, but its rows are path-keyed and it overrides nothing. The types whose rows are not path-keyed (`Graph`, `Grants`) derive from `Outcome`. The precedent supports the finding.
3. *Intent.* Spec 02 decision 1 rules `Versions(Rows[VersionRow])` and lists the key override as part of the decision. So this is a design disagreement with a ruling. Spec-02 code review M1 (`_demoted` dropping `next_versions`) is a real earlier symptom of inheriting from `Rows`.

**Verdict.** Confirmed with correction.

**Corrections.** Ten overrides, not nine (`reorder_by_paths` is missing from the list). The `ty: ignore` is the shared `Iterable[Self]` artifact, not evidence about the path key.

**Prior art.** S3 `ListObjectVersions` pages with two markers, `KeyMarker` and `VersionIdMarker`, that together form one position. "One composite marker" is slightly misstated, though the substance (one position across files) holds. Drive `revisions.list` with one `pageToken` per file: matches documented behaviour as known.

**Direction.** `Versions(Outcome)` is feasible. The router's merge and remount seams would need to accept it as they accept `Graph` and `Grants`. No engine cost.

**Severity.** Low. It is maintenance cost on a result type, with one patched symptom and no present defect.

## Findings the review missed, seen in passing

- **The proposed partial index must restate the code's predicate.** This is recorded under S-1 because it changes the direction, not the finding. On SQLite, an index `WHERE body_is_live` was not chosen for a query reading `body_is_live = 1`. On Postgres, an index `WHERE body_is_live` was not chosen for `body_is_live IS TRUE`, the form SQLAlchemy's `.is_(True)` emits. Measured plans are above.
