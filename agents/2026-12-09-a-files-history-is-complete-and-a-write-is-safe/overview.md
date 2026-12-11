# A file's history is complete and a write is safe

Written on 2026-12-09 against `dev` at `c6a16bb41`, on branch `a-files-history-is-complete-and-a-write-is-safe`. This directory holds the specs for item 7 of [the ten-spec plan](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md#7-a-files-history-is-complete-and-a-write-is-safe), decomposed into six pieces that land as separate commits on one pull request to `dev`.

## Pieces and build order

| Piece | Scope | Specs in this directory |
|---|---|---|
| 1 | Version history read path: v1 attribution, text diff stats, `versions()`, `read_versions`, `read(path, *, version=N)` | [01-body-start-attribution-and-diff-stats.md](01-body-start-attribution-and-diff-stats.md), [02-versions-listing.md](02-versions-listing.md), [03-prior-version-read.md](03-prior-version-read.md) |
| 2 | Integrity finish: salvage read `read(verify=False)` + shell `EIO`, non-laundering writes, system repair `accept_body` | [04-salvage-read.md](04-salvage-read.md), [05-non-laundering-writes.md](05-non-laundering-writes.md), [06-accept-body.md](06-accept-body.md) |
| 3 | Transfer semantics: `move`/`copy(replace=True)`, destination `if_vids`, cross-mount `copy`, and shell `EXDEV`/overwrite | [07-transfer-replace.md](07-transfer-replace.md), [08-transfer-destination-vids.md](08-transfer-destination-vids.md), [09-cross-mount-copy-and-shell-transfers.md](09-cross-mount-copy-and-shell-transfers.md) |
| 4 | Replay contract and write-safety hardening: `REPLAY` table, `occupant_exists`, multi-mount keyed tests, append delta history, edit row lock, edge finiteness | [10-replay-table-and-occupant-records.md](10-replay-table-and-occupant-records.md), [11-multi-mount-keyed-replay-and-edge-finiteness.md](11-multi-mount-keyed-replay-and-edge-finiteness.md), [12-append-delta-history-and-edit-row-lock.md](12-append-delta-history-and-edit-row-lock.md) |
| 5 | Slice merge/rendering, window accounting, and ranged-read integrity (`range_verified`) | [13-slice-merge-rendering-and-window-accounting.md](13-slice-merge-rendering-and-window-accounting.md), [14-ranged-read-integrity-and-range-verified.md](14-ranged-read-integrity-and-range-verified.md) |
| 6 | Sliced trash retention, automatic emptying in `rebuild()`, selective member restore (`to=`, `parents=True`), and missing-folder hints | [15-sliced-trash-retention-and-automatic-emptying.md](15-sliced-trash-retention-and-automatic-emptying.md), [16-selective-restore-and-missing-folder-hints.md](16-selective-restore-and-missing-folder-hints.md) |
| 7 | 2026-12-10 PR review follow-up: `body_version` + `payload_kind`, floor-seek reads, stored `trash_days`, named `if_dest_vid`/`if_dest_vids`, correctness fixes, and structural/style refactors | [17-body-version-pointer-and-payload-kind.md](17-body-version-pointer-and-payload-kind.md), [18-floor-seek-version-reads.md](18-floor-seek-version-reads.md), [19-stored-trash-retention-period.md](19-stored-trash-retention-period.md), [20-named-transfer-preconditions.md](20-named-transfer-preconditions.md) |

## Rulings taken on 2026-12-09 for piece 1

- **Every body version is listed, including the current live head.** `versions(path)` returns every body-start version newest first, with its edit timestamp (`created_at`) and text diff size (`lines_added`, `lines_removed`), rather than hiding the current live head after v1.
- **Dedicated history row and answer types.** Following `#122` (`Outcome`, `Rows[T]`, `paths=` in), `versions()` returns `Versions(Rows[VersionRow])`, where `VersionRow(EntryRow)` carries attribution and diff-size fields and `Versions` carries `next_versions: dict[Path, str]`. `read(path, *, version=N)` continues to return `Rows[EntryRow]`.
- **Historical bodies are addressed by `read(path, *, version=N)`.** The keyword avoids colliding with literal paths and overflowing `MAX_PATH_LENGTH`.
- **`vfs_versions.content_hash` stays `NOT NULL`.** Every file written by vfs carries a recorded hash; if a live file's hash is ever `NULL` when replaced, the pre-image's hash is recomputed from its bytes before archiving so every stored version row remains hash-verifiable on read.

## Rulings taken on 2026-12-09 for piece 2

- **Historical salvage is allowed (`read(path, *, version=N, verify=False)`).** Because Spec 05 archives damaged pre-images in `vfs_versions` under their old recorded hash as evidence, `read(path, version=N, verify=False)` salvages a mismatched historical snapshot with an integrity warning while still refusing `missing` bodies and broken `chain` entries.
- **Shell `EIO` (`Input/output error`) for integrity and unavailable faults.** `HostError::Io` maps `ErrorKind.integrity` and `ErrorKind.unavailable` to `"Input/output error"` so `cat` on a damaged file signals a storage fault rather than `Invalid argument`.
- **`vfs_versions.content_hash` remains `NOT NULL` on `unhashed` overwrites.** Overwriting a mismatched file archives the raw damaged body under its old recorded hash; overwriting a file whose `vfs_entries.content_hash` was cleared to `NULL` emits the `reason="unhashed"` warning and archives the pre-image with its recomputed hash.
- **`accepted_as_version` stays on the Python `VersionRow` API; shell `versions` stays 5-column TSV.** `VersionRow` exposes nullable `accepted_as_version` when set, while the Plan 9 TSV `versions` builtin keeps its fixed 5 columns (`v<N>\t<ISO>\t<actor>\t<diff>\t<size>B`).

## Rulings taken on 2026-12-09 for piece 3

- **Python API stays conservative; shell matches Unix/Plan 9 fluency.** `fs.move` and `fs.copy` default to `replace=False` (Plan 9 `wstat` conservatism, ruling D7); shell `mv` and `cp` pass `replace = !no_clobber` (overwriting existing destination files by default unless `-n` is given, safe because VFS preserves replaced files in trash on `mv` and in version history on `cp`).
- **Move transfers identity; copy transfers bytes.** Replacing `move` keeps the moved file's `entry_id`, history, edges, and `executable` bit while tombstoning the occupant restorably. Replacing `copy` keeps the destination's `entry_id`, `owner_id`, and `executable` bit while archiving the displaced body through the Piece 1/2 version mint without laundering.
- **Cross-mount `copy` preserves `+x` on new files; cross-mount `move` stays `EXDEV`.** Plain cross-mount `copy` (`replace=False`) preserves `src.executable=True` when the destination mount supports `chmod`; cross-mount `move` and cross-mount directory `copy` return `vfs.cross_mount`, mapped to `HostError::CrossDevice` (`Invalid cross-device link`) in the shell.

## Rulings taken on 2026-12-09 for pieces 4 and 5

- **Replay table is machine-checked; occupant records are read-gated.** `REPLAY` in `src/vfs/ops.py` pins the replayable shape and error-data keys of every mutating verb; `occupant_exists` omits occupant metadata whenever the caller cannot read the existing row.
- **Append archives deltas without laundering; single-target edit locks its row.** `write(append=True)` preserves append tails as delta rows (rejecting source flips before joining bodies and verifying tail anchors) while single-target `edit` takes a row lock before mutating.
- **Ranged reads stay honest about hash verification.** Merging keeps slice bounds atomic, `to_str()` renders `[slice: ...]` markers with `, source hash unverified` when `range_verified=False`, and ranged reads verify the full body hash on small files or report `range_verified=False` when slicing without whole-body verification.

## Rulings taken on 2026-12-09 for piece 6

- **Deleted files keep derived rows until destroyed.** Chunks, postings, and edges remain attached to tombstoned entries until `destroy` (or `rebuild()`'s retention pass) reclaims them, so `grep` and `search` scoped to `/.vfs/trash` remain operational; this contract is documented on `DatabaseStorage`, `destroy`, and `trash.py`.
- **Trash retention runs in bounded, lease-fenced slices.** `destroy("/.vfs/trash")` and `rebuild()` each reclaim expired tombstoned roots and aged orphan body/version rows in short serialized transactions bounded by the dialect's membership budget; `rebuild()` heartbeats the index lease across slices and reports counts in `Maintenance.retention`.
- **Selective restore matches Unix/Plan 9 ergonomics without leaking hidden state.** `restore()` accepts deleted members directly as well as `to=` (same mount) and `parents=True`, gating destinations through `WriteGate.targets(..., "create", parents=parents)` to avoid existence oracles while preserving owner-floor in-place restores. Rendered missing-ancestor `not_found` errors carry `Restore <trash_path> first` (adding `, or pass parents=True.` and `Create <path> first (mkdir <path>), or pass parents=True.` only for verbs that accept `parents=True`).

## Rulings taken on 2026-12-10 after the review of the whole pull request

Five reviews of the whole diff and eight validations are under [reviews/](reviews/), named `2026-12-10-pr-129-…`. The disposition of every finding is recorded in [work-remaining-after-the-2026-12-10-review.md](work-remaining-after-the-2026-12-10-review.md), with the evidence and reason for each ruling. All pull-request-scoped rulings, defects, small fixes, and refactors are built, design- and code-reviewed, and landed on this branch.

- **The trash retention period is stored in `vfs_meta`, not in a process** ([19-stored-trash-retention-period.md](19-stored-trash-retention-period.md)). Every process reads the same value inside each retention slice; the `trash_days` constructor argument sets it at first setup only. `rebuild()` still empties trash automatically, and `set_trash_days()` updates the stored value.
- **`read(path, version=N)` answers for every N from 1 to the head** ([18-floor-seek-version-reads.md](18-floor-seek-version-reads.md)). It returns the newest stored body at or below N. This replaces spec 03 decision 4, and collapses the public and private version-read targets into one floor-seek path (`S-9`).
- **A precondition names its role in the parameter** ([20-named-transfer-preconditions.md](20-named-transfer-preconditions.md)). `if_vid` / `if_vids` always condition the source; `if_dest_vid` / `if_dest_vids` always condition the file being replaced, on `move` and `copy`, in the single and batch forms. This replaces spec 08 decision 1.
- **The entry row names its current body version and versions name their payload form** ([17-body-version-pointer-and-payload-kind.md](17-body-version-pointer-and-payload-kind.md)). `body_version` on `vfs_entries` replaces `body_is_live` on `vfs_versions`, and `payload_kind` (`live`, `snapshot`, `diff`, `tail`) replaces inferred payload flags (`S-8`).
- **A destroy marks the index stale.** The next `rebuild()` drops the destroyed file's lexical rows. This remains a spec of its own, outside this pull request (`CC-3` purge behavior), alongside `CC-1` (batched restore/topology lock holding) and the pre-existing `lexical.py:325-329` tuple-`IN` slice.
- **Shell `cp -n -f` keeps the destination.** The code and its test stand; spec 09's text is corrected.

## One line

Seven pieces across twenty design- and code-reviewed specs on one branch, completing file history, integrity, safe transfers, replay/write hardening, ranged-read integrity, sliced trash retention and selective restore, and all 2026-12-10 pull-request review follow-up work.
