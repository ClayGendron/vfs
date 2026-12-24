# A listing page has one index that can serve it

A draft, written on 2026-12-17 against the work branch `a-tool-is-a-file-a-grant-names-and-exec-runs` at `eec2fb22`. It is not reviewed, and nothing is built. It serves no story of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md); it records a fault found by the Postgres leg run on the merged tree of [part 14](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-14-a-skill-is-a-directory-with-a-manifest-and-skills-lists-them.md) of the tool spec, which that part does not fix. It rests on the listing pages and the live partial indexes as built on that branch.

## The outcome wanted

A page of `ls` on Postgres is planned onto the index of a directory's live children and onto no other, whatever the statistics say. Today the planner may choose the index of the live rows by name for the same page, at an equal estimated cost.

## Builds on

- **The children page**, built: `parent_id` equality, a bound on `name`, the live side, `name` order and a limit (`src/vfs/storage/backends/database/listings.py:304-333`).
- **The live partial indexes**, built: `ix_vfs_entries_live_children` on `(parent_id, name)` and `ix_vfs_entries_live_path` on `(path)` (`src/vfs/models/rows.py:527-528`).
- **The index of the live rows by name**, built by part 14: `ix_vfs_entries_live_name` on `(name, path)`, which a glob for one whole name seeks (`src/vfs/models/rows.py:529`, `src/vfs/storage/backends/database/reads.py:970-971`).
- **The pin of a page to its index**, built: a hint where the dialect profile declares one, and nothing on Postgres, which has no hint (`src/vfs/storage/backends/database/listings.py:485-493`).

## What the code does today

Run on 2026-12-17 on Postgres 16 with the three scripts under [probes/](probes/), each run from the root of the checkout with `VFS_TEST_POSTGRES_URL` set; the figures are rows visited as `EXPLAIN (ANALYZE)` reports them.

- **The page is planned onto the name index at a cost tie.** A directory of 1,000 files with its first 900 deleted, vacuumed and analysed, was listed ten rows a page. The last page, whose bound leaves an estimate of one row, was planned onto `ix_vfs_entries_live_name` with the index condition `name > 'f00989.txt'` and `parent_id` as a filter, at a total cost of 8.29, the cost of the children index for the same page.
- **The tie appears only after a vacuum.** Without the vacuum, three runs in three chose the children index for every page. With it, one run in two chose the name index for the last page. Autovacuum reaching the table inside a test is what made `test_an_ls_page_reads_around_its_tombstones` fail two runs in three on the merged tree.
- **No run visited more than a page.** Every page of every run visited at most 11 rows, on either index.
- **Stale statistics did not turn the tie into a scan.** With autovacuum off for the table, 40,000 files were written into other directories after the statistics were gathered, once under the same names and once under names that sort after every name in the directory. Every page was then planned onto the children index and visited at most 11 rows.
- **Before part 14 no second index gave `name` order.** The children index was the only index a page ordered by `name` could read without a sort, so the plan could not move.

## The problem

Two indexes of the live rows now give a page of `ls` its order: the children index, which seeks the directory, and the name index, which reads every live row of the storage after the bound and filters by directory. The planner chooses between them by estimate. Where it estimates that the rows after the bound all lie in the one directory, the two cost the same and either is chosen. The work is then equal only while the estimate is true. A page planned onto the name index reads rows in proportion to the storage's rows after the bound, not to the page. At the reference deployment that is one call in the 150,000 a day that may read up to the rows written since the last statistics pass, where the nightly batch writes 1,000,000 before autovacuum's default threshold of a tenth of the table is crossed. No run produced that scan; the hazard is a plan the code no longer rules out.

## Decisions

1. **The test of a page among tombstones accepts either live index on an engine that counts its visits, and holds the count.** Decided 2026-12-17: `tests/support/cursor_contract.py` holds each page to at most 11 rows visited on Postgres and to a subset of the two live indexes, and to the children index alone on SQLite, which reports no count and carries the hint. The reason is that the count is the behaviour a caller pays for, and the identity of the index cannot be held on Postgres while two indexes tie. This is built.
2. **The structural repair is left to a ruling.** The repair that restores one index to a page is to key the name index on an expression of `name` that no listing statement uses, so that it gives no `name` order, and to have the glob for one whole name compare that expression as well. It changes an index every storage holds and the statement of a landed part, so it is listed under Choices to confirm and is not built.

## Tests

- `tests/support/cursor_contract.py::test_an_ls_page_reads_around_its_tombstones`, both parameters, on SQLite and on the Postgres leg: each page reads a live index and, on Postgres, visits at most 11 rows. Run six times in a row on Postgres 16 on 2026-12-17, all passing.
- For the structural repair, were it ruled in: the same test with the children index alone on both engines, after an explicit `VACUUM (ANALYZE)` on Postgres, seen failing first.

## Scope

In: `tests/support/cursor_contract.py`.

Out: `src/vfs/models/rows.py` and `src/vfs/storage/backends/database/reads.py`, which the structural repair would change.

## Not checked

- Postgres versions other than 16.
- A storage of the reference deployment's size. The largest run held 41,000 rows.
- Whether a generic plan of the prepared statement, which Postgres may adopt after five executions, chooses differently from the custom plans measured.
- The tree page and the glob page, whose order is `path` and which the name index cannot serve.

## Choices to confirm

1. **Ruled on 2026-12-17: whether the name index is keyed so that it gives no `name` order.** It is left on `(name, path)`. The plan that reads more than a page needs three things at once: a page whose bound sorts near the top of every name of the storage, statistics gathered before many rows that sort after the bound were written, and a tie broken toward the name index. Where it happens the answer is still right, one page reads at most the rows written since the last statistics pass, and the next pass ends it; and the repair, were it wanted after a release, is one index built again without stopping the application. The options were to leave it on `(name, path)`, or to key it on an expression such as `lower(name)` beside `path` and add the same expression to the one-name glob's statement. The side taken is to leave it, because no run showed a page costing more than a page, and the change touches an index on every storage. A ruling for the expression key restores the pin of the page to the children index alone.

## One line

A page of `ls` on Postgres may be planned onto the index of live rows by name at an equal cost; the test now holds the rows visited, and keying that index away from `name` order waits for a ruling.
