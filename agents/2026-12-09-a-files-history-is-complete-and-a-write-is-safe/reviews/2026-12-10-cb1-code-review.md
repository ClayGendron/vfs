# Adversarial Code Review: `d7931cfb` (CB-1)

Reviewed `git show d7931cfb` and `src/vfs/storage/backends/database/versions.py:570-795` with targeted probes against SQLite and PostgreSQL 19.

## High
None.

## Medium

1. **SQLite non-`BLOB` affinity corruption in `vfs_versions.data` passes proof or crashes append** (`versions.py:778-779`):
   - A corrupted SQLite `vfs_versions.data` cell holding `TEXT` passes `_prove_and_slice_tail` via `piece.encode()` and later crashes `b"".join(slices)` on read; an `INTEGER` crashes `write(append=True)` with `TypeError`.
   - **Fix:** Enforce exact payload types (`isinstance(piece, bytes)` when `not is_text or want_bytes`, `isinstance(piece, str)` when `is_text and not want_bytes`), returning `None` on mismatch.
2. **Fast-reject oversized `str` payload before encoding** (`versions.py:778`):
   - Before calling `piece.encode()`, fast-reject `len(piece) > expected_len or 4 * len(piece) < expected_len` so a corrupted multi-MB `TEXT` cell never encodes needlessly on the event loop.

## Low

1. **Self-enforcing `offset == prev_size` in `_prove_and_slice_tail`** (`versions.py:773-783`): Guard `if not chain_steps or offset != prev_size: return None`.
2. **Minor query cleanups** (`versions.py:688, 743, 746`): Limit `_recent_archived_meta` to `SNAPSHOT_INTERVAL - 1`, and remove the redundant inner `.label("content")` inside `_fetch_chain_payloads`.
