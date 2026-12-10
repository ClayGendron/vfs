# Code Review: Commit 8 (`f9a92d7e`, diff `0039dd29..f9a92d7e`) — Spec 05 Non-Laundering Writes

Reviewed Commit `f9a92d7e` (`0039dd29..f9a92d7e`) against [05-non-laundering-writes.md](../05-non-laundering-writes.md), `agents/templates/review.md`, `context/standards/how-we-code.md`, and `AGENTS.md`.

Labels: `EXECUTED` means a command or adversarial probe ran; `READ` means the cited file was inspected; `INFERRED` means reasoning from code/tests.

## Verdict

**Not yet** — 5 High findings (4 from adversarial review plus 1 conformance failure caught on `backend.py:753`), 2 Medium, and 3 Low findings.

## Findings, most severe first

1. **H1. Unconditional `vid_at()` minting in `_mint_replaced_page` breaks an existing 10k-row test and adds 1M+ wasted mints/day** (`src/vfs/storage/backends/database/versions.py:343`) — `EXECUTED`, `READ`.
   - `_mint_replaced_page` calls `old_vid = vid_at(mint, entry_id, old_version)` for every replaced entry regardless of whether the pre-image is damaged, breaking `TestRequiredVid::test_a_required_vid_mints_twice_for_each_row` (`30000 != 20000`).
   - Fix: compute `vid_at(...)` lazily only inside the three damaged-body warning branches.

2. **H2. `vfs_versions.lines` is off by one on every edit, append, and overwrite of a text file ending with `\n`** (`src/vfs/storage/backends/database/versions.py:698-699,706-709`; `src/vfs/storage/backends/database/write_checks.py:167,220`) — `EXECUTED`, `READ`.
   - `line_count(text)` (`text.count("\n") + 1 if text else 0`) is the declared law for every stored `lines` column, whereas `diff_line_count` omits a trailing `\n` (used only for `lines_added`/`lines_removed`).
   - Fix: use `line_count(text)` in `write_checks.py:167,220` and `versions.py:699`, and `raw.count(b"\n") + 1 if raw else 0` in `versions.py:706-709`.

3. **H3. Uncovered dead code and bypassed branch will fail the `--cov-fail-under=100` CI gate** (`src/vfs/storage/backends/database/staging.py:121-129,188-198`; `src/vfs/storage/backends/database/writes.py:835,857-900`; `src/vfs/storage/editing.py:34`; pre-existing `src/vfs/storage/backends/database/topology.py:632`) — `EXECUTED`, `READ`.
   - `StagedEntry.absorb`, `WritePlan.material_of`, and the `"absorb"` arm in `writes.py` have zero production callers; `applied_text`'s non-content `wrong_kind` branch lost its caller when `write_checks.py` guarded kinds first; `topology.py:632` lacked an unhashed-bytes copy test.
   - Fix: delete dead `absorb` / `material_of` code and update synthetic `"absorb"` tests in `test_writes.py`; add unit coverage for `applied_text` on non-content kinds in `tests/storage/test_replace.py` and an unhashed bytes copy in `IntegrityContract::test_transfer_preserves_a_fault`.

4. **H4. Damaged-overwrite warning after a metadata version gap reports a version number `read(version=N, verify=False)` cannot find** (`src/vfs/storage/backends/database/versions.py:341-355,388-403`) — `EXECUTED`, `READ`.
   - After a metadata tick (e.g. `chmod` v1 -> v2) followed by corruption and overwrite (v3), the archived row is completed at `live_num = 1` while the warning emitted `version = old_version = 2`.
   - Fix: emit `archived_version = live_num if live_num is not None else old_version` and `vid_at(mint, entry_id, archived_version)` in the warning's `Finding`.

5. **H5. Keyed `write` refusal truth-tests `Rows[Change]` instead of checking `is not None`** (`src/vfs/storage/backends/database/backend.py:753`) — `EXECUTED`, `READ`.
   - `if (unkeyed := self._replays.refusal("write", request_key, authority, Rows[Change])):` invokes `Outcome.__bool__`, raising `TypeError: the truth of an answer is ambiguous`, failing `test_a_key_belongs_to_its_owner` and `test_a_storage_that_keeps_no_answers_refuses_a_key`.
   - Fix: check `is not None`.

6. **M1. Spec 05 Scope omission: `src/vfs/base.py` docstrings (`write`, `edit`, `copy`, `move`) were not updated** (`src/vfs/base.py`) — `READ`.
   - Fix: update the four docstrings in `src/vfs/base.py` while staying within `MODULE_LINE_BASELINE`.

7. **M2. Weakened arbitration tests in `TestLandingJudgment`** (`tests/storage/database/test_writes.py:1760-1800`) — `READ`.
   - Both tests injected the rival into the caller's uncommitted session so rollback erased the rival instead of proving redrive-and-overwrite against a committed rival.
   - Fix: drive a committed rival on its own session and assert that redrive preserves the rival's identity/owner and advances to `version == 2`.

8. **L1. Mixed `findings` + `decode_errors` in `edit` returns errors out of input order** (`src/vfs/storage/backends/database/write_checks.py:102-105`) — `EXECUTED`, `READ`.
   - Fix: merge confirmed findings and `work.decode_errors` in `distinct_rows` input order.

9. **L2. Missing mirrored test file `tests/storage/database/test_write_checks.py`** (`src/vfs/storage/backends/database/write_checks.py`) — `READ`.
   - Fix: add mirrored unit/integration pins in `tests/storage/database/test_write_checks.py`.

10. **L3. Pre-existing note (not a Commit 8 regression): `mkdir(exist_ok=False)` and `write(Entry(kind="directory"), if_absent=True)` racing a rival directory adopt instead of returning `exists`** (`src/vfs/storage/backends/database/writes.py:677-679,777-778`) — `EXECUTED`, `READ`.
    - Logged for follow-up in Piece 4 write-safety hardening.
