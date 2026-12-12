# A deleted file is kept a year before it is destroyed for good

A draft, written on 2026-12-12 from a ruling of that day. It is not reviewed, and nothing is built. It was checked against `dev` at `e1a5c77f`. It changes a default of spec 7 of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), "A file's history is complete and a write is safe", whose trash retention is built. The ruling is recorded in [the plan for a stored session](../2026-12-12-a-session-is-stored-under-its-owner-and-remembers-what-it-read/plan.md), ruling 5.

## The outcome wanted

A host that sets nothing can restore a file for a year after it was deleted. One figure, a year, says how long vfs keeps anything before it destroys it for good by default: a deleted file, a session, a row of the call log and a row of a history.

## Builds on

- **The retention pass, built on `dev`.** `destroy` of a mount's trash destroys every row deleted longer ago than the mount's `trash_days` ([the glossary](../../documentation/reference/glossary.md), "destroy"). The period is stored on the mount's meta row when the mount is first made, and a mount that already stores one keeps it whatever the constructor is given (`src/vfs/storage/backends/database/backend.py:195-197`, `src/vfs/storage/backends/database/engine.py:120-122`, `:522-524`).
- **Spec 2, specified on the branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name` and not on `dev`.** Its part 8 keeps a row of the call log a year, and its part 4 keeps a row of a history a year.
- **The plan for a stored session, ruling 5.** A session lives a year after its last use by default.

## What the code does today

- The default is 90 days, stated in three places: the constant `DEFAULT_TRASH_DAYS` (`src/vfs/storage/backends/database/retention.py:66`), the literal default of `DatabaseStorage`'s `trash_days` argument (`src/vfs/storage/backends/database/backend.py:234`), and the default of the meta table's column (`src/vfs/models/rows.py:693`). The engine core's argument uses the constant (`src/vfs/storage/backends/database/engine.py:181`).
- The column's default is a value SQLAlchemy sends with an insert. It is not part of the table's definition in the database.
- The reference deployment states the figure: "about 450,000 deleted rows standing at a 90-day retention, under 5% of the live rows" (`AGENTS.md`, the row "Deletes").

## The problem

A session, a row of the call log and a row of a history are each kept a year by default. A deleted file is kept 90 days. A host must learn two figures, and the record that says who deleted a file outlives the means to restore it by nine months.

## Decisions

### 1. The trash's default is 365 days

Decided 2026-12-12: `DEFAULT_TRASH_DAYS` is 365. Reason: one standard lifetime before anything is destroyed for good, and a host that wants less sets `trash_days` or calls `set_trash_days`.

### 2. The default is spelled once

`DatabaseStorage`'s `trash_days` argument and the meta column's default both take `DEFAULT_TRASH_DAYS`, and no literal is left. Reason: three spellings of one figure is how two of them come to disagree.

### 3. An existing mount keeps the period it stores

No stored value is changed, and the mount's format number does not move. Reason: the period is a row's value and not the table's shape, the design is not released, and a mount made at 90 days was told 90 days.

### 4. The reference deployment's row is restated

The row "Deletes" of `AGENTS.md` reads "about 1,825,000 deleted rows standing at a 365-day retention, about 18% of the live rows". Reason: 5,000 deletes a day for 365 days, against 10,000,000 files; a design costed on the old figure is costed again on this one.

## Cost

- **Per corpus.** The deleted rows standing rise from 450,000 to 1,825,000, a factor of about four. Every statement that visits deleted rows visits four times as many. One is known: on Postgres a named caller's `tree` reads every deleted row ([the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md), spec 9, "Today"), which spec 9 owns and this change makes four times worse until it is fixed.
- **Bytes.** At the reference deployment's mean file of 0.3 to 0.7 MB, 5,000 deleted files a day is 1.5 to 3.5 GB a day, so 550 GB to 1.3 TB of deleted bodies standing at a year where 135 to 315 GB stand at 90 days, against 3 to 7 TB of live bodies. That a deleted file is of the mean size is an assumption.
- **Per retention pass.** A pass destroys what passed the period since the last pass, about 5,000 files' rows a day, whatever the period is.

## Left as it is

- `set_trash_days`, the retention pass, its slices and its phases.
- `ORPHAN_AGE_FENCE`, the 24 hours an orphaned body waits (`retention.py:63`).
- Every test that passes `trash_days=90` by name.

## Tests

- `tests/models/test_rows.py`, the test at line 748 that reads a new meta row's `trash_days`: it reads 365.
- `tests/storage/database/test_engine.py`, the test at line 433, and `tests/storage/database/test_trash.py`, the test at line 3760, each of which reads the default: 365.
- `tests/storage/database/test_trash.py`, new, `test_the_default_period_is_spelled_once`: a storage made with no `trash_days` and a meta row inserted with no value both hold `DEFAULT_TRASH_DAYS`.
- The Postgres leg of `test_trash.py` runs unchanged.

## Scope

In: `src/vfs/storage/backends/database/retention.py`, `backend.py`, `src/vfs/models/rows.py`, the three tests, `AGENTS.md`'s row, and each page that states the period.

Out: a session's lifetime, which is part 2 of the plan for a stored session. The call log's and the histories' lifetimes, which are spec 2's. The cost of `tree` over deleted rows, which is spec 9's.

## What the docs must say

- `DatabaseStorage`'s docstring: "365 by default" (`backend.py:195`).
- [Take vfs to Production](../../documentation/how-to/take-vfs-to-production.md), the section on the retention pass: a deleted file is kept a year unless `trash_days` says otherwise.

## Earlier decisions this reverses

- The 90-day default of the trash, and the reference deployment's 90-day retention.

## Not checked

- Nothing was run.
- Which statements besides `tree` visit deleted rows was not read.
- Whether any test depends on the default being 90 without naming it was not searched beyond the three above.

## One line

The trash's default becomes 365 days, spelled once, so that a year is the one figure for everything vfs destroys for good.
