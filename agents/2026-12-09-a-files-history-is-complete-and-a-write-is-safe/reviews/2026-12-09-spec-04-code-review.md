# Code review: Salvage reads (`read(..., verify=False)`) and Unix `EIO` shell errors

Reviewed: commit `0039dd29` (`Add salvage reads (read(verify=False)) and shell EIO error mapping`, diff `5c680ba4..0039dd29`) against [04-salvage-read.md](../04-salvage-read.md), [review template](../../templates/review.md), [how-we-code](../../../context/standards/how-we-code.md), and `AGENTS.md`. Worktree was clean (`git status --short` empty).

Labels: `EXECUTED` means run against commit `0039dd29`; `READ` means read from the cited file; `INFERRED` means reasoning from read code.

## Findings, most severe first

1. **H1. Unhashed live head bypasses `VersionTarget.holding` and needlessly fetches live bodies on strict reads** (`src/vfs/storage/backends/database/version_reads.py:113-137`): `READ` + `EXECUTED`: changing `item.entry_hash is None` to set `expected_hash = None` without short-circuiting when `not salvage` let `VersionTarget(path, version=1, vid=vid1, holding=H)` match `item.target.holding == vrow["content_hash"]` and return `success=True` with zero errors on an unhashed live head (`vfs_entries.content_hash IS NULL`), and caused strict `verify=True` reads on an unhashed live head to fetch the full live body via `_fetch_page_bodies` before rejecting it. Fix: short-circuit with an `"unhashed"` or `"mismatch"` `Finding` and `continue` whenever `not salvage`; only fall through to `_fetch_page_bodies` when `salvage` is `True`.
2. **M1. Missing regression pins for key salvage and version-read edge cases** (`tests/storage/database/test_version_reads.py`, `tests/storage/database/test_integrity.py`, `tests/base/test_salvage_read.py`): `READ` + `EXECUTED`: add pins for (1) `VersionTarget(holding=H)` on an unhashed live head, (2) live-head disagreement (`entry_hash != vrow["content_hash"]`) under `verify=False` when the live body is missing vs matches `entry_hash`, (3) mixed strict `VersionTarget` and salvage `PublicVersionTarget(verify=False)` in one `read_versions` batch, (4) zero-redrive count on restamped invalid UTF-8 under `verify=False`, and (5) a single multi-mount batch mixing a `read_check` mount and a legacy mount under `verify=False`.
3. **L1. `read_through` only strips `verify=False` when `read_check` is absent** (`src/vfs/storage/slicing.py:105-106`): `EXECUTED` + `READ`: a direct caller passing `verify=True` to `read_through` on a legacy storage without `read_check` hits `TypeError`. Fix: strip `"verify"` whenever `asked.get("verify") is True` or `"read_check"` is absent.
4. **L2. Condensed 1-line section banners in `backend.py`** (`src/vfs/storage/backends/database/backend.py:307`, `:730`): `READ`: non-blocking layout note; restore standard 3-line banner layout where line budget permits or keep clean.

## Checked and found clean

- Four-face `verify: bool = True` signatures, `PARAMS["read"]` validation, `read_through` dispatch, and multi-mount batches (`EXECUTED`).
- Ranged reads with `verify=False` (engine cut and kernel cut), SQLite non-UTF-8 `U+FFFD` replacement decoding, bytes renderings, duplicate paths, rival writes during 2-attempt confirmation, authorization/disclosure isolation, and shell `HostError::Io` (`Input/output error`) across `cat`, `head`, `tail`, `wc`, `sed`, and redirection with 874 shell tests passing (`EXECUTED`).
- Lint, formatting, type checking, code shape, docs export, Rust tests (`171 vfs-core` + `4 wire_roundtrip`), and 100% line coverage across modified Python files (`EXECUTED`).

## Disposition

- **H1:** Fixed — short-circuited unhashed and mismatched live heads in `read_version_rows` (`src/vfs/storage/backends/database/version_reads.py`) whenever `not salvage`, falling through to `_fetch_page_bodies` only when `salvage` is `True`.
- **M1:** Fixed — added all five regression pins across `tests/storage/database/test_version_reads.py`, `tests/storage/database/test_integrity.py`, and `tests/base/test_salvage_read.py`.
- **L1:** Fixed — updated `read_through` in `src/vfs/storage/slicing.py` to strip `"verify"` whenever `asked.get("verify") is True` or `"read_check"` is absent, and pinned direct `read_through(..., {"verify": True})` on legacy storage.
- **L2:** Fixed — restored standard 3-line banners in `src/vfs/storage/backends/database/backend.py` while holding `MODULE_LINE_BASELINE` (`1676`) via compact helper expressions.

## Verdict

**Not yet** — 1 High (`H1`), 1 Medium (`M1`), and 2 Lows (`L1`, `L2`). On commit `0039dd29`.
