# A listing page has one index that can serve it

A draft, written on 2026-12-17 and revised on 2026-12-21 against `a-tool-is-a-file-a-grant-names-and-exec-runs` at `6d7d7138`. Kind: fix; flags: touches the database schema (`SCHEMA_FORMAT_VERSION` 43 to 44), `src/vfs/models/rows.py`, and `src/vfs/storage/backends/database/reads.py`, and needs the Postgres engine legs (`conformance (postgres 15)` through `(postgres 19, psycopg)`). Decision 1 (the visit-count test pin) was built in `8d706934`; Decisions 2 to 5 (the structural index fix, reopened and ruled on 2026-12-21) were built the same day in `84be5238`. It serves no story of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md); it records a fault found by the Postgres leg on [part 14](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-14-a-lines-skills-lists-every-skill-its-caller-may-read-found-by-the-skill-md-its-directory-holds.md) of the tool spec.

## The outcome wanted

A page of `ls` on Postgres is planned onto `ix_vfs_entries_live_children` and onto no other index, whatever the statistics or index creation order say, while whole-name globs such as `**/SKILL.md` keep a zero-sort index seek in `path` order through `ix_vfs_entries_live_name`.

## Builds on

- **The children page**, built on `dev` and this branch: `parent_id` equality, a bound on `name`, the live side, `name` order, and a limit (`src/vfs/storage/backends/database/listings.py:304-335`).
- **The live partial indexes**, built on `dev` and this branch: `ix_vfs_entries_live_children` on `(parent_id, name)` and `ix_vfs_entries_live_path` on `(path)` (`src/vfs/models/rows.py:529-530`).
- **The index of live rows by name**, built on `a-tool-is-a-file-a-grant-names-and-exec-runs` (not yet on `origin/dev`) by [part 14](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/part-14-a-lines-skills-lists-every-skill-its-caller-may-read-found-by-the-skill-md-its-directory-holds.md): `ix_vfs_entries_live_name` on `(name, path)` (`src/vfs/models/rows.py:531`, `src/vfs/storage/backends/database/reads.py:970-971`, `:1016`).
- **The pin of a page to its index**, built on `dev` and this branch: a hint where the dialect profile declares one (`INDEXED BY` on SQLite), and nothing on Postgres, which has no hint (`src/vfs/storage/backends/database/listings.py:485-493`).

## What the code does today

Run on 2026-12-17 on Postgres 16 with [probes/](probes/) and re-probed on 2026-12-21 on Postgres 19 at `0e7d237a`; figures are rows visited reported by `EXPLAIN (ANALYZE)`.

- **The page is planned onto the name index at a cost tie, determined permanently by index creation order.** A directory of 1,000 files with its first 900 deleted, vacuumed and analysed, listed ten rows a page, plans its last page (`Plan Rows = 1`) onto `ix_vfs_entries_live_name` with `Index Cond: name > 'f00989.txt'` and `Filter: parent_id = ...` at total cost `8.29`, equal to `ix_vfs_entries_live_children`. The 50/50 split follows index creation order: SQLAlchemy holds `Table.indexes` in a `set` whose `Index` objects hash by memory address, so roughly half of newly provisioned Postgres mounts permanently get `oid(ix_vfs_entries_live_children) < oid(ix_vfs_entries_live_name)` and break exact and 1%-fuzzy cost ties toward `ix_vfs_entries_live_name` for the lifetime of the mount.
- **Stale statistics turn the tie into an unbounded scan of post-`ANALYZE` rows.** On Postgres 19 at `0e7d237a`, every mount with `oid(ix_vfs_entries_live_children) < oid(ix_vfs_entries_live_name)` (5 of 5) planned an unforced tail-cursor `ls('/d', after='/d/f00998.txt', limit=10)` onto `ix_vfs_entries_live_name` at cost `8.30` (`Plan Rows = 1`) and visited **3,002 rows** to return 1 row after 3,000 later-named writes into `/o/`; on a 5,050-row multi-directory store with **autovacuum ON** and only 200 later-named rows written to `/o/` (`< 5%`, below `autovacuum_analyze_scale_factor = 0.1`), every mount with `oid(live_children) < oid(live_name)` (3 of 3) planned `ls('/d', after='/d/zz_001.txt', limit=10)` onto `ix_vfs_entries_live_name` at cost `8.31` and visited **201 rows** to return 1 row. (The earlier 2026-12-17 probe missed this by testing only `after=f00989.txt` without controlling for OID order.)
- **`tests/support/cursor_contract.py:223-236` (`test_a_live_page_keeps_its_index_on_statistics_that_predate_a_mass_delete`)** keeps `LIVE_CHILDREN` alone only because it checks `pages[0]`, which carries no `name >` bound.
- **Before part 14 no second index gave `name` order.** `ix_vfs_entries_live_children` was the only live index ordered by `name`, so a listing plan could not move.

## The problem

Two live partial indexes give an `ls` page its `ORDER BY name` order: `ix_vfs_entries_live_children` seeks the directory, while `ix_vfs_entries_live_name` reads every live row of the storage after the bound and filters by `parent_id`. On ~50% of provisioned Postgres mounts, any tail-cursor `ls` page between `ANALYZE` runs can visit every later-named row written anywhere in the store since the last statistics pass — up to ~1,000,000 rows per `ls` call at the reference deployment (10,000,000 rows, default `autovacuum_analyze_scale_factor = 0.1`), violating AGENTS.md ("Per verb call") and Constitution Article 5 ("Cost is part of the contract"). Fixing this post-release would also require changing `reads.py` predicates and bumping `SCHEMA_FORMAT_VERSION`, not merely rebuilding one index online; fixing it pre-release is clean and cheap.

## Decisions

Decision 1 was ruled and built on 2026-12-17; Decisions 2 to 5 reopen and replace the 2026-12-17 ruling to leave `(name, path)` unchanged, ruled on 2026-12-21 after the Postgres 19 tail-cursor scan reproduction.

### 1. Visit count remains pinned beside the index check (built in `8d706934`, tightened by Decision 5).

`tests/support/cursor_contract.py` pins each Postgres `ls` page among tombstones to at most 11 rows visited. Once Decisions 2 to 4 land, Decision 5 tightens the allowed index set back to `LIVE_CHILDREN_INDEX` alone on both SQLite and Postgres. Reason: the caller pays for both bounded visits and deterministic index choice across every OID order.

### 2. Key `ix_vfs_entries_live_name` on `(length(name), name, path)` with the live partial predicate.

In `src/vfs/models/rows.py:531`, change `LIVE_NAME_INDEX` from `("name", "path")` to `(func.length(name_col), "name", "path")` with the same live partial predicate (`deleted_at IS NULL`). Reason: placing `length(name)` first prevents Postgres from ever using `ix_vfs_entries_live_name` to satisfy `ORDER BY name` (breaking the planner tie for every OID order and every statistics state), avoids `lower(name)`'s ASCII-vs-Unicode collation mismatch and collision with `folded_terms` (`src/vfs/storage/backends/database/likes.py:127`), keeps exact case-sensitive `name` equality with the column's own collation, and preserves `path` order for exact-name globs such as `**/SKILL.md` because both leading keys (`length(name)` and `name`) are equality-bound. Both SQLite `length(text)` and PostgreSQL `length(text)` are immutable/deterministic and return the Unicode character count matching Python's `len(str)`.

Built, and changed on 2026-12-22: the key is `(name, path)` again, and `name` is held under Postgres's pattern operators (`postgresql_ops={"name": "varchar_pattern_ops"}`), which SQLite does not read. Reason: an index that begins with the length of a name serves no prefix, so `glob('README*')` on Postgres walked another index's every entry, 14 ms against 0.04 ms on 300,000 rows. The pattern operators serve `=` and a prefix `LIKE` and give no `ORDER BY name`: with every other index dropped, Postgres still sorts a listing page rather than read this one. An expression key, `(name || '', path)`, was built first and dropped: Postgres uses no statistics of an expression where the index is partial, so it guessed 0.5% of the table for every name, and at 20,000 files it planned `SKILL*` onto the path index. Under the pattern operators the column's own statistics serve: 10 rows guessed for 10, and a common prefix (30,000 of 300,000 rows) is read in `path` order and stops at the page. `test_a_page_of_a_name_prefix_glob_reads_the_rows_that_match` and `test_tail_ls_page_never_scans_live_name_index_after_stale_analyze` hold the two sides on Postgres, and `test_the_live_name_index_holds_names_under_the_pattern_operators` the key.

### 3. Emit `func.length(entry.c.name) == len(text)` beside exact `entry.c.name == text` in `pattern_arm` and `channel_facts`, and raise the bind ceilings by 1.

In `src/vfs/storage/backends/database/reads.py`:

- In `pattern_arm` (`reads.py:970-971`), emit `func.length(entry.c.name) == len(leaf.text)` alongside `entry.c.name == leaf.text` for whole literal leaf names (`not leaf.prefix`), and raise `ARM_FIXED_BINDS` (`reads.py:378`) from `9` to `10`.
- In `channel_facts` (`reads.py:1016-1017`), emit `func.length(entry.c.name) == len(arm.name.text)` alongside `entry.c.name == arm.name.text` for whole literal names (adding 2 binds for exact name, keeping 1 for prefix), and raise `CHANNEL_ARM_BINDS` (`reads.py:395`) from `3` to `4`.

Reason: both Postgres and SQLite seek a composite index `(length(name), name, path)` only when the leading key expression `length(name)` appears in the `WHERE` clause, and both bind budgets must stay sound upper bounds so chunking stays within SQLite's and asyncpg's parameter limits at 10,000-row batches.

Built, and removed on 2026-12-22 with the length key: a name is compared by equality alone, and the ceilings are `9` and `3` again.

### 4. Bump `SCHEMA_FORMAT_VERSION` from 43 to 44.

In `src/vfs/models/rows.py:150`, increment `SCHEMA_FORMAT_VERSION` from `43` to `44` and update tests pinning the schema format version, bind ceilings, or `LIVE_NAME_INDEX` expressions (`tests/models/test_rows.py:272,684-689` inspecting `index.expressions` or `CreateIndex` DDL since `index.columns` omits functional expressions, `tests/storage/database/test_versions.py:303`, `tests/storage/database/test_statistics.py:939-966`, `tests/storage/database/test_reads.py:546,1424`, `tests/storage/database/test_grep.py:1516`, and `tests/support/cursor_contract.py:156`). Reason: changing an index's key definition alters the provisioned schema DDL, and pre-release stores are rejected cleanly on mismatch rather than silently running with the old `(name, path)` index.

### 5. Restore the `LIVE_CHILDREN_INDEX`-only pin and add an OID-order tail-cursor scan regression test on Postgres.

In `tests/support/cursor_contract.py`, restore `test_an_ls_page_reads_around_its_tombstones` to require `LIVE_CHILDREN_INDEX` alone (no `LIVE_NAME_INDEX`) on SQLite, Postgres (`asyncpg`), and Postgres (`psycopg`), and add a Postgres regression test (placed on a Postgres-only class beside `TestPostgresNameGlobPlan` in `tests/storage/test_conformance.py`, keeping `TestPostgresPsycopgConformance.__bases__ == TestPostgresConformance.__bases__ == POSTGRES_CONTRACTS` intact at `:266`) that explicitly enforces `oid(ix_vfs_entries_live_children) < oid(ix_vfs_entries_live_name)`, runs `VACUUM (ANALYZE)`, writes later-named rows into another directory without re-analysing, pages from the tail cursor, and asserts `LIVE_CHILDREN_INDEX` alone and `visited <= 11`. Reason: without controlling for index creation order and post-`ANALYZE` tail writes, ~50% of runs would pass by luck even if the tie returned.

## Tests

Each is written first and seen failing before the code change, and verified across `TestSqliteConformance`, `TestPostgresConformance`, and `TestPostgresPsycopgConformance`:

- `tests/storage/test_conformance.py::TestSqliteConformance::test_an_ls_page_reads_around_its_tombstones`, `TestPostgresConformance::test_an_ls_page_reads_around_its_tombstones`, and `TestPostgresPsycopgConformance::test_an_ls_page_reads_around_its_tombstones`: every page reads `LIVE_CHILDREN_INDEX` alone and visits at most 11 rows on Postgres.
- `tests/storage/test_conformance.py::TestPostgresNameGlobPlan::test_tail_ls_page_never_scans_live_name_index_after_stale_analyze` (covering Postgres `asyncpg` and `psycopg` via `ENGINE_LEGS` or class fixtures without altering `POSTGRES_CONTRACTS` bases): drops and recreates `ix_vfs_entries_live_name` after `ix_vfs_entries_live_children` so `oid(live_children) < oid(live_name)`, runs `VACUUM (ANALYZE)`, inserts later-named rows into another directory, lists from the tail cursor, and asserts `LIVE_CHILDREN_INDEX` alone and `visited <= 11` (seen failing on `6d7d7138` with `ix_vfs_entries_live_name` and `> 100` rows visited).
- `tests/storage/test_conformance.py::TestPostgresNameGlobPlan` (and SQLite counterparts in `tests/storage/database/test_reads.py` and `tests/storage/database/test_grep.py`): `glob("**/SKILL.md")` and `grep` with a whole-name glob seek `ix_vfs_entries_live_name` in `path` order on both SQLite and Postgres, including non-ASCII filenames (`café.md`, `🚀.md`).
- `tests/models/test_rows.py`, `tests/storage/database/test_versions.py`, and `tests/support/cursor_contract.py`: `SCHEMA_FORMAT_VERSION = 44`, and the key of `LIVE_NAME_INDEX`, `(name varchar_pattern_ops, path)` on Postgres and `(name, path)` on SQLite. `tests/storage/database/test_reads.py` and `tests/storage/database/test_grep.py`: a whole name is compared by equality alone. The bind ceilings are as they were, `ARM_FIXED_BINDS = 9` and `CHANNEL_ARM_BINDS = 3`.

## Scope

In: `src/vfs/models/rows.py`, `src/vfs/storage/backends/database/reads.py`, `tests/support/cursor_contract.py`, `tests/models/test_rows.py`, `tests/storage/database/test_versions.py`, `tests/storage/database/test_reads.py`, `tests/storage/database/test_grep.py`, `tests/storage/database/test_statistics.py`, and `tests/storage/test_conformance.py`.

Out: `listings.py` (already optimal once only one index matches `ORDER BY name`), `folded_terms` in `likes.py` (case-folded globs remain separate), and tree/glob paging (already ordered by `path`).

## Not checked

- A storage of 10,000,000 rows; the largest Postgres 19 repro ran on 5,050 and 41,000 rows, where the `O(rows written since ANALYZE)` scan is structural in the plan shape.

## One line

Hold the name of `ix_vfs_entries_live_name` under Postgres's pattern operators, leave its key `(name, path)`, and bump `SCHEMA_FORMAT_VERSION` to 44 so Postgres `ls` pages can never tie onto the name index while globs for a name, or for the names a text begins, keep an index seek.
