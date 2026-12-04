# A relabel writes only the rows whose level changes

Written on 2026-12-04 against `dev` at `bd9bc4d1`, split out of [the topology lock spec](../2026-11-21-the-topology-lock-is-held-for-a-commit/spec.md), whose first draft held it as decision 2, and built the same day. The backlog's ranking asked for it as the cheap half of that spec ([the ranked list](../2026-11-26-the-backlog-ranked-on-a-path-to-0-1-0/ranked-list.md), row 8). It is not reviewed.

## The outcome wanted

A relabel, a posture change's rewrite of `entries.everyone_level` or the maintenance rebuild, writes only the rows in its region whose level is not already the new one, and reports that count as the rows it relabelled. A row it leaves as it was gets no new row version on Postgres. Each statement stays a seek on the path index, chunked and bounded as before. It is seen in `tests/storage/database/test_labels.py` on SQLite and on the Postgres leg.

## Builds on

- `relabel_spans` in `src/vfs/storage/backends/database/labels.py`, the one function every relabel statement goes through: the `Relabeller`'s chunks and `rebuild_labels` call it, and nothing else writes a label over a region.
- The `(path)` index and the `(everyone_level, path)` index on `vfs_entries` (`src/vfs/models/rows.py`).

## The problem, measured

`relabel_spans` set `everyone_level = :rank` on every row inside its spans, with no term on the level. Run on 2026-12-04 by the two tests below, before the change: a region of eleven rows (`/h` and ten files), five already at `read_write`, relabelled to `read_write`, wrote 11 rows, and a second relabel of the now settled region wrote 11 again. On Postgres none of the five settled rows kept its `xmin`: each got a new row version for nothing. The numbers were the same on SQLite and Postgres.

At the reference deployment a posture change on a directory rewrites its whole subtree, and the daily rebuild (`rebuild_labels`) rewrites every one of 10,000,000 rows, though almost every label is already right. Each needless row version is heap and index write traffic, WAL, and a dead tuple for vacuum, paid on the per-corpus multiplier.

## Decisions

1. **Every relabel statement carries `everyone_level <> :rank`.** Both spellings of the open-range statement, the range join and the generic floor's literal `OR`, and the point statement. *Why:* the term is a filter on rows the path seek already reads, so it costs no extra statement and no extra index; a row already at its level is not written, and on Postgres an `UPDATE` that matches no row writes no row version. *Refused:* seeking through the `(everyone_level, path)` index instead: an inequality seeks it only as one range per other level, five times the ranges, for no gain on a region whose rows mostly share one level.
2. **`Relabel.rows` counts the rows whose level changed.** It came from each statement's rowcount, which on SQLite and Postgres is the rows matched, so the term changes its meaning from "rows in the region" to "rows changed" with no other edit. Every reader was checked: the posture verb's result (`backend.py`, `_settled`, `relabel=done._asdict()`), and the tests that read it (`test_labels.py`, `test_rights.py`, `tests/support/grants_contract.py`); each either relabels rows whose level changes, so its number holds, or asserts a lower bound that still holds. No reader in `src/` sizes anything from it. The chunk plan is sized from the rows counted in each range before the write (`_counted`), not from this number, so every chunk stays at or under `relabel_rows`.

## Tests

Written first and seen failing (11 rows where 6 were wanted, 11 again where 0 were wanted, 0 of 5 `xmin` kept), then passing after the change:

1. `tests/storage/database/test_labels.py::test_a_relabel_writes_only_the_rows_whose_level_changes`, SQLite: a relabel of `/h` to `read_write` with five of its ten files already there writes 6 rows in 2 statements, and a second relabel of the settled region writes 0 in 2.
2. `test_labels.py::test_a_relabel_writes_no_row_version_for_a_row_already_at_its_level[postgres]`: the same on the Postgres leg, with 5 of the 5 settled rows keeping their `xmin`.
3. Landed and unedited, and run again on both engines: `test_labels.py`, `tests/storage/database/test_rights.py`, `tests/storage/test_grants.py` and `tests/base/test_write_at_scale.py`.

## Scale

The statement count is unchanged: one statement per membership chunk of points and one per `in_list_budget` of open ranges. [The probe](probes/relabel_plan.py) writes 10,000 files under `/r` on Postgres 19, sets half of them to `read_write`, and reads the plan of the relabel of `/r` to `read_write`: a bitmap index scan on `ix_vfs_entries_path` over the one range, the level as a filter, 5,000 rows removed by it and 5,000 written; the point statement is an index scan on the same index. The term does not change the access path.

## Scope

In: `relabel_spans` and `_relabel_opens` in `labels.py`, the `Relabel` docstring, and the two tests. Out: the mint's and the transfer's labels, which stamp a row as they write it and never rewrite one at its level.

## As built

`src/vfs/storage/backends/database/labels.py`: the term `everyone_level != rank` on the point statement in `relabel_spans` and on both arms of `_relabel_opens`; the docstrings of `relabel_spans`, `_relabel_opens` and `Relabel` say the count is of rows changed. `tests/storage/database/test_labels.py`: the two tests and their helper `_relabel_half_settled`.

## One line

A relabel filters its path seek on `everyone_level <> :rank`, so it writes, and counts, only the rows whose level changes, and a settled row keeps its row version.
