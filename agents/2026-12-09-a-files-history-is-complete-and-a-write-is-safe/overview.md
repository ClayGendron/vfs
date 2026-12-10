# A file's history is complete and a write is safe

Written on 2026-12-09 against `dev` at `c6a16bb41`, on branch `a-files-history-is-complete-and-a-write-is-safe`. This directory holds the specs for item 7 of [the ten-spec plan](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md#7-a-files-history-is-complete-and-a-write-is-safe), decomposed into six pieces that land as separate commits on one pull request to `dev`.

## Pieces and build order

| Piece | Scope | Specs in this directory |
|---|---|---|
| 1 | Version history read path: v1 attribution, text diff stats, `versions()`, `read_versions`, `read(path, *, version=N)` | [01-body-start-attribution-and-diff-stats.md](01-body-start-attribution-and-diff-stats.md), [02-versions-listing.md](02-versions-listing.md), [03-prior-version-read.md](03-prior-version-read.md) |
| 2 | Integrity finish: salvage read `read(verify=False)` + shell `EIO`, non-laundering writes, system repair `accept_body` | [04-salvage-read.md](04-salvage-read.md), [05-non-laundering-writes.md](05-non-laundering-writes.md), [06-accept-body.md](06-accept-body.md) |
| 3 | Transfer semantics: `move`/`copy(replace=True)`, destination `if_vids`, cross-mount `copy`, and shell `EXDEV`/overwrite | [07-transfer-replace.md](07-transfer-replace.md), [08-transfer-destination-vids.md](08-transfer-destination-vids.md), [09-cross-mount-copy-and-shell-transfers.md](09-cross-mount-copy-and-shell-transfers.md) |
| 4 | Replay contract and write-safety hardening: `REPLAY` table, `occupant_exists`, multi-mount keyed tests, append hardening, edge finiteness | Written when piece 3 lands |
| 5 | Ranged-read integrity (`range_verified`) and slice merge/rendering | Written when piece 4 lands |
| 6 | Sliced trash retention, automatic emptying and selective restore | Written when piece 5 lands |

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

## One line

Six pieces on one branch, starting with three small specs that make file history complete, attributed, diff-sized and readable.
