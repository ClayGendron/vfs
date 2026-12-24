# Code review of part 3, round 3: the root storage keeps a tool's entry with a mark only the system sets, and no caller above `read` beneath `/bin` and `/mcp`

One reviewer that did not write the change, lenses in order. The part is `agents/2026-12-17-a-tools-manual-is-an-entry-of-the-root-storage-and-read-runs-it/part-3-the-root-storage-keeps-a-tools-entry-with-a-mark-only-the-system-sets-and-no-caller-above-read-beneath-bin-and-mcp.md`, read with `spec.md` and `plan.md`. The range is `9dd52fd1..8d2eecf0` on `build/R3` (HEAD resolved to `8d2eecf03cd77eecdb91190ecaee580729fb352b`), five commits; the tree was clean at the tip. The review before this one is round 2's review, kept outside the repository; the fix commit is `8d2eecf0`. EXECUTED means run here; READ means read in the file cited; INFERRED means reasoning.

What was run: the sixteen tests of `ToolEntriesContract` on the memory and SQLite-file legs (32 passed) and on the Postgres 16 leg, `-m postgres -n 1` (16 passed); `tests/lint` with `tests/models/test_rows.py` (135 passed); `ruff check`, `ruff format --check`, `ty check` over `src/` and `tests/` (all at zero). Three mutants through a scratch script (`mut_rv3_root`, `mut_rv3_desc`, `mut_rv3_isfalse`), each run on SQLite and Postgres; round 2's probe a scratch probe rerun on the fixed tree. Not run: the whole suite, `scripts/ci.sh`, `scripts/docs.sh check`, the Postgres leg of the whole conformance file.

Verdict: **Lands.** Round 2's one problem is fixed and pinned on both engines, its nits 1 and 2 are answered, and a second pass over the whole change found no new problem.

## Round 2's problem

1. **Fixed.** `_restore_moved_entry` (`src/vfs/storage/backends/database/trash.py:1538`, `:1556`) now writes `tool=False` in the restored root's update and in the descendants' executemany, as the move's two statements do. EXECUTED: `probe_restore_to.py` now finds no marked row after the system restores `/bin/a` to `/data/a` and `/bin/d` to `/data/d`, and `stored_tools` answers `tool=False` for both. `test_no_ordinary_verb_sets_clears_or_carries_the_mark` restores a marked file to `/data/a` and to `/bin/h`, and a directory holding a marked file to `/data/f`, and asserts each unmarked. EXECUTED: a mutant dropping the root's `tool=False` and a mutant dropping the descendants' each fail that test on SQLite and on Postgres. A restore whose `to=` equals the stored path is `in_place` (`trash.py:471-473`, READ) and goes through `_restore_in_place`, so it keeps the mark as decision 2 says. Decision 2, decision 3, choice 4, "What the build of the mark found", Scope and the storage reference page now name the restore to another path beside the move.

Round 2's nits: nit 1 (the `tool_entries` docstring) is reworded and parses; nit 2 is answered: the check now counts the rows a second `write_tools` of the same text changes and asserts every count is 0. EXECUTED: a mutant dropping `entry.c.tool.is_(False)` from `mark_tools` (`tool_entries.py:124`) fails `test_the_write_of_tools_marks_each_entry_and_no_directory` on SQLite and on Postgres, so the count pins the guard by behaviour on both engines. Nit 3 (`TOOL_HEADS` in `vfs.storage.protocol`) stands.

## Findings, most severe first

None.

## Lenses

### Contract

Decisions 1 to 14 are built as rounds 1 and 2 found; decision 2's breach is closed. Grep of every `update(entry)` that rewrites `path` in `src/vfs/storage/backends/database/` (READ) finds four statements, the move's two and the moved restore's two, and all four write `tool=False`; no other statement relocates a row. Every named test exists in `ToolEntriesContract`, and the test of decision 2 now carries the restore to another path the part's text names.

### Scale

The fix adds a constant to two existing statements: no new statement, no new bind a row. Clean.

### Tests

The three mutants above each fail one test on both engines. The rowcount check listens on `store._host.engine.sync_engine` and removes its listener after the write; an assertion that failed inside the window would leave it attached to that test's engine only (nit 1).

### Ownership

Unchanged since round 2.

### Adversarial

EXECUTED: the system's restore of a tool's tombstone to `/data/a` and of a directory to `/data/d` now leaves no marked row, and `ann`'s later write there changes an unmarked row, which is what decision 2 wants. INFERRED from `in_place`: a restore with `to=` equal to the stored path keeps the mark. Not reached: cancellation and a passed deadline inside `write_tools` (INFERRED to be `_execute_file_write`'s, unchanged).

## Security

The cap is unchanged and holds for every caller but the system (EXECUTED by the contract on both engines). The one way round 2 found for a marked row to leave the heads is closed; no other relocation of a row exists in the backend.

## Standards checks

- Imports at the top: met (`event` added to the contract's top import).
- Comments at most two lines, no spec or decision number: met (`tests/lint` passed).
- A refusal is a classified Result: met.
- No statement grows with batch size: met.

## Disposition

Lands; awaits the lead's merge and whole gate.

## Nits (not holding the change)

- Nit 1: in `test_the_write_of_tools_marks_each_entry_and_no_directory` (`tests/support/tool_entries_contract.py:91-100`) the `after_cursor_execute` listener is removed by a plain statement after the write; a `try`/`finally` would remove it if the write's assertion failed. The engine is the test's own, so nothing leaks past the test.
- Nit 2: round 1's nit 4 stands: `TOOL_HEADS` beside `TMP_ROOT` and `HOME_ROOT` in `vfs.paths` would spare three backend modules an import of the protocol.
