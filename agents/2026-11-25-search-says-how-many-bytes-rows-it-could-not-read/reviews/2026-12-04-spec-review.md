# Spec review: a search says how many bytes rows it could not read

Reviewed on 2026-12-04, the spec at `agents/2026-11-25-search-says-how-many-bytes-rows-it-could-not-read/spec.md` as committed on `dev` at `bd9bc4d1`, by an agent that did not write it, in a box of 20 minutes, which was reached at step 13. Labels: EXECUTED (run), READ (file read at the cited line), INFERRED (reasoning). Probes: `grep -rn pending_rendering src/` finds nothing, so nothing is built (EXECUTED); `wc -l` gives `search.py` 990, `backend.py` 1,565, `base.py` 3,222, `render.py` 427 (EXECUTED); `git diff --name-only origin/dev...<branch>` over every remote branch names four open branches that edit `search.py` and two that edit `render.py` (EXECUTED).

## Findings

### High

None.

### Medium

1. Facts drifted from `27f3d24d` to `bd9bc4d1`. `search.py` holds 990 lines, not 979, so decision 10's budget of 8 lines lands at 998 under the ceiling of 1,000; `backend.py` is held at 1,565 and `base.py` at 3,222, not 1,509 and 3,090; the cited lines in `writes.py`, `reads.py`, `scope.py`, `search.py`, `base.py` and `kinds.py` moved (READ at each). Closed by: every count and line trued in the spec, and decision 10 restated at 998.
2. Builds on named the vid branches as open and unit 179-1 as possibly landing first. The vid line landed (`128d50b0`, READ in `git log`), and unit 179-1 is not on `dev`: there is no `QuerySearchRows` and no `tests/fixtures/conformance/rows.txt` (EXECUTED). Four other open branches edit `search.py` (EXECUTED). Closed by: Builds on names the landed vid line, the four branches, the two `render.py` branches, and drops the conditional sentence about 179-1 from the contract row.
3. The leak tests named `bob` alone; the outcome says a caller with partial rights is told only about rows it may read, and anonymous is a caller with partial rights whose view is built by a different path (the everyone level). Closed by: the grants contract row asserts anonymous's count under a posture that hides `/hr`, on every leg.
4. The scale posture named no index for the bounded read on each engine. Closed by: decision 13 names `ix_vfs_entries_encoded_kind` (READ, `src/vfs/models/rows.py:475`), served on SQLite and Postgres, with the cap `SCAN_TIER_BUDGET + 1` per statement and the scan tier skipped when nothing awaits the index (READ, `indexing.py:513-534`, `search.py:414-420`).
5. The spec ended with a section "Choices to confirm", two open choices. Closed by: each choice is decided in its decision with the option taken and the option not taken (decisions 2 and 7), and the section is removed; decisions 4, 5 and 6 also record the option not taken.

### Low

1. The outcome said "with the same statements". Under a projection narrower than the default mask, the nominee fetch gains one select-list column when the scan tier runs, whether or not a pending binary is in scope (READ, `scope.py:329`, INFERRED). The number of statements is the same on every path, and with nothing awaiting the index the scan tier does not run at all. Fix text, carried in the outcome and decision 5: "with the same number of statements", and "under a narrower projection it gains one select-list column and nothing else".
2. Two tests asked for a helper and a single-leg leak test (`pending_store`, the `TestUnrendered` leak test) that the grants contract row covers on both engines. Fix text, carried in Tests item 14: "This row replaces the earlier draft's `pending_store` helper and its single-leg leak test".
3. The test of a scan that ends past the wall patched the clock inside a wrapper of the fetch. The wall term is kept in decision 9; its pin is the skip-the-scan-tier test and the mutation check, so the clock-patching row is dropped. Fix text, carried in Tests item 10: "with the wall at zero seconds".
4. No diagram is carried. The change adds no component and changes no architecture page. Fix text, carried under Left as it is: "No architecture page changes and no component is added, so the spec carries no diagram."
5. Out named the grep count as carried by no unit. Fix text: Out links a new draft, `agents/2026-12-04-grep-says-how-many-bytes-rows-it-could-not-read/spec.md`.

## Scope

One landing: one new function in `render.py`, a few lines in `search.py`, tests. No cut is needed (INFERRED).

## Premortem

1. The count leaked hidden rows through the cut: checked clean, the cut is taken under the view's clauses and the backstop (READ, `scope.py:330`, `:371`), and the contract row pins it on both engines.
2. A merge with an open `search.py` branch pushed the module past 1,000 lines: a Medium closed by the 998 budget and by keeping the edit local; a branch that lands first and grows the file is the later merge's to fit.
3. A projected search lost the count: closed by decision 5's ride and Tests item 6.

## Checked and found clean

- Decisions 1 to 12 each carry a reason; none contradicts a landed spec without naming it (READ).
- The record's kind, severity and retry flag match the pass and `read` (READ, `maintenance.py:346-354`, `reads.py:984-1004`).
- The constitution: the spec composes Entry and Mount; no sixth thing (INFERRED).
- No statement, bind parameter or lock is added; the loop is bounded by `SCAN_TIER_BUDGET` (READ, `scope.py:78`).

## Disposition

Each Medium and Low above is answered in the amended spec as its "Closed by" or fix text says.

## Verdict

Fit to build.
