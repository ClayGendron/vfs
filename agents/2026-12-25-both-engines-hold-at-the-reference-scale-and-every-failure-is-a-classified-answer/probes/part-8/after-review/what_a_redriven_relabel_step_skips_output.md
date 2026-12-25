# Output of `what_a_redriven_relabel_step_skips.py`

Run on 2026-12-25 against `0b0dbfda`, on SQLite in memory.

- today's step, no step lost: success=True, steps that wrote 5, rows left at the old level 0, marks left 0
- today's step, step 1 lost once: success=True, steps that wrote 6, rows left at the old level 0, marks left 0
- today's step, step 2 lost once: success=True, steps that wrote 5, rows left at the old level 6, marks left 0
- a step that forgets its plan when it is lost, no step lost: success=True, steps that wrote 5, rows left at the old level 0, marks left 0
- a step that forgets its plan when it is lost, step 1 lost once: success=True, steps that wrote 6, rows left at the old level 0, marks left 0
- a step that forgets its plan when it is lost, step 2 lost once: success=True, steps that wrote 6, rows left at the old level 0, marks left 0
