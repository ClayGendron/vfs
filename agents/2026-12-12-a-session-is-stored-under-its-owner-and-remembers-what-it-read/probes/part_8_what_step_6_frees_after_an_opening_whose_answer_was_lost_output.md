# Part 8: what step 6 frees after an opening whose answer was lost

Run on 2026-12-13 against `dev` at `63e83d8d`, by [the probe beside this page](part_8_what_step_6_frees_after_an_opening_whose_answer_was_lost.py), on SQLite 3.53.1 in WAL mode and on Postgres 16.16 at READ COMMITTED, for R2-L1 of [the review of part 8](../reviews/2026-12-13-part-8-spec-review.md). Each statement was sent as text, through `sqlite3` and `psycopg`, and not through the kernel store. A fork's row is inserted forming with `removed_at` at `made_at`, 12:00, as step 2 writes it; the opening is step 4.4; a removal's close is part 2's step 1, at 12:00:03; the pass's free is part 2's reclaim free with its grace bound. In each case the four frees of step 6 are each sent in a transaction that is rolled back, so each reads the same row: by key and by name and life, each as the spec stood at `1dbc4714` (`removed_at IS NOT NULL`) and bounded (`removed_at <= :made_at`). Case 3 is the review's order D; the review's own script, run again beside this probe, printed the same on both engines.

- **SQLite: version:** 3.53.1
- **SQLite: 1. a fork that stopped before its opening, its row still forming, the row before step 6:** closing
- **SQLite: 1. a fork that stopped before its opening, its row still forming, rows each free changes:** {'by key, as it stood': 1, 'by key, bounded': 1, 'by name and life, as it stood': 1, 'by name and life, bounded': 1}
- **SQLite: 2. a fork whose opening committed and whose answer was lost, the row before step 6:** live
- **SQLite: 2. a fork whose opening committed and whose answer was lost, rows each free changes:** {'by key, as it stood': 0, 'by key, bounded': 0, 'by name and life, as it stood': 0, 'by name and life, bounded': 0}
- **SQLite: 3. the same, then closed by a removal whose endings by name run, the row before step 6:** closing
- **SQLite: 3. the same, then closed by a removal whose endings by name run, rows each free changes:** {'by key, as it stood': 1, 'by key, bounded': 0, 'by name and life, as it stood': 1, 'by name and life, bounded': 0}
- **SQLite: 4. a forming row the pass took on past the grace and freed, the row before step 6:** marker
- **SQLite: 4. a forming row the pass took on past the grace and freed, rows each free changes:** {'by key, as it stood': 0, 'by key, bounded': 0, 'by name and life, as it stood': 0, 'by name and life, bounded': 0}
- **Postgres: server:** 16.16 (Ubuntu 16.16-0ubuntu0.24.04.1)
- **Postgres: 1. a fork that stopped before its opening, its row still forming, the row before step 6:** closing
- **Postgres: 1. a fork that stopped before its opening, its row still forming, rows each free changes:** {'by key, as it stood': 1, 'by key, bounded': 1, 'by name and life, as it stood': 1, 'by name and life, bounded': 1}
- **Postgres: 2. a fork whose opening committed and whose answer was lost, the row before step 6:** live
- **Postgres: 2. a fork whose opening committed and whose answer was lost, rows each free changes:** {'by key, as it stood': 0, 'by key, bounded': 0, 'by name and life, as it stood': 0, 'by name and life, bounded': 0}
- **Postgres: 3. the same, then closed by a removal whose endings by name run, the row before step 6:** closing
- **Postgres: 3. the same, then closed by a removal whose endings by name run, rows each free changes:** {'by key, as it stood': 1, 'by key, bounded': 0, 'by name and life, as it stood': 1, 'by name and life, bounded': 0}
- **Postgres: 4. a forming row the pass took on past the grace and freed, the row before step 6:** marker
- **Postgres: 4. a forming row the pass took on past the grace and freed, rows each free changes:** {'by key, as it stood': 0, 'by key, bounded': 0, 'by name and life, as it stood': 0, 'by name and life, bounded': 0}
- **Postgres: schema dropped:** probe_part_8_step_6
