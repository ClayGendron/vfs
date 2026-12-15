# Implementation Plan — Part 3: Rights History

## Objective

Implement [part 3 of spec 2](../part-3-a-rights-change-leaves-one-history-row-in-its-own-transaction.md): every committed change to `vfs_grants` or `vfs_memberships` — `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`, and first touch — appends one row to `vfs_rights_history` and one row per authority subject to `vfs_rights_history_subjects`, inside the change's own transaction. No vfs statement updates or deletes a history row. Publish `documentation/reference/rights-history.md` in [part 9](../part-9-three-pages-list-every-column-and-a-test-holds-each-page-to-its-tables-and-its-queries.md)'s shape and add it to `documentation/navigation.json`.

## Scope

In scope:
- `src/vfs/models/rows.py` — add `vfs_rights_history` (14 columns), `vfs_rights_history_subjects` (3 columns + `ix_vfs_rights_history_subjects_principal`), add fields to `VFSTables`, bump `SCHEMA_FORMAT_VERSION` from 36 to 37.
- `src/vfs/storage/backends/database/rights_history.py` (new) — `RightsVerb`, `RightsChange`, `PriorGrant`, `history_row`, `subject_rows`, `record`, `first_touch_row`, `prior_grant`.
- `src/vfs/storage/backends/database/rights.py` — wire `grant_rows`, `revoke_rows`, `set_posture`, `add_member_rows`, `remove_member_rows`, and `_upsert_grant` to read the replaced grant row under the admin lock and record history and subject rows in the same transaction; update `revoke_rows`'s docstring.
- `src/vfs/storage/backends/database/engine.py` — insert `first_touch_row(self.posture, now)` inside `_provision`'s savepoint beside the root posture row with the same `now`.
- `src/vfs/storage/protocol.py` — add Decision 14's two sentences to `SupportsGrants`'s docstring.
- `documentation/reference/rights-history.md` (new) and `documentation/navigation.json` — full reference page in Part 9's nine-section shape, with the five queries of Part 3 / Part 9 Decision 7, listed under Reference → `"Records Read with SQL"`.
- Tests in `tests/models/test_rows.py`, `tests/support/cursor_contract.py`, `tests/storage/database/test_versions.py`, `tests/storage/database/test_trash.py`, `tests/support/grants_contract.py` (including updating `test_the_hole_read_costs_one_statement_and_none_for_covered_callers` and `_table_snapshot`), `tests/storage/database/test_rights.py`, `tests/storage/database/test_commits.py`, and `tests/storage/database/test_engine.py`.

Out of scope:
- `call_id` column on `vfs_rights_history` (added by Part 5).
- Trash history (Part 4).
- Any verb, method, `/.vfs` path, or MCP tool that reads `vfs_rights_history`.
- Letting non-system callers change memberships.
- Secondary indexes on `vfs_rights_history.principal_id` or `actor` (documented as operator choices).
- Changing `src/vfs/storage/backends/database/backend.py` or `src/vfs/base.py`.

## Design Details

### 1. Schema (`src/vfs/models/rows.py`)

Bump `SCHEMA_FORMAT_VERSION` from `36` to `37`.

Add `rights_history: Table` and `rights_history_subjects: Table` to `VFSTables` and construct them in `build_vfs_tables` inside the rights-tables section, using `schema=schema` and the mount's shared `metadata`:

- **`vfs_rights_history`** (14 columns in exact Decision 3 order, composite PK `(revision, ordinal)`, no secondary index, no foreign keys):
  1. `revision` — `Column("revision", BigInteger, primary_key=True, autoincrement=False)`
  2. `ordinal` — `Column("ordinal", Integer, primary_key=True, autoincrement=False)`
  3. `changed_at` — `Column("changed_at", _timestamp(), nullable=False)`
  4. `verb` — `Column("verb", String(16), nullable=False)`
  5. `path_prefix` — `Column("path_prefix", BytewiseString(MAX_PATH_LENGTH), nullable=True)`
  6. `principal_id` — `Column("principal_id", String(MAX_PRINCIPAL_ID_LENGTH), nullable=False)`
  7. `group_id` — `Column("group_id", String(MAX_PRINCIPAL_ID_LENGTH), nullable=True)`
  8. `level` — `Column("level", String(16), nullable=True)`
  9. `previous_level` — `Column("previous_level", String(16), nullable=True)`
  10. `previous_revision` — `Column("previous_revision", BigInteger, nullable=True)`
  11. `actor` — `Column("actor", String(MAX_PRINCIPAL_ID_LENGTH), nullable=False)`
  12. `actor_kind` — `Column("actor_kind", String(16), nullable=False)`
  13. `provenance` — `Column("provenance", String(16), nullable=False)`
  14. `source_identity` — `Column("source_identity", String(MAX_PRINCIPAL_ID_LENGTH), nullable=True)`

- **`vfs_rights_history_subjects`** (3 columns, composite PK `(revision, ordinal, principal_id)`, one secondary index, no foreign keys):
  1. `revision` — `Column("revision", BigInteger, primary_key=True, autoincrement=False)`
  2. `ordinal` — `Column("ordinal", Integer, primary_key=True, autoincrement=False)`
  3. `principal_id` — `Column("principal_id", String(MAX_PRINCIPAL_ID_LENGTH), primary_key=True)`
  - `Index("ix_vfs_rights_history_subjects_principal", "principal_id")` (40 bytes, well below PostgreSQL's 63-byte identifier limit).

Index-key width check:
- `vfs_rights_history` PK `(revision, ordinal)`: 12 bytes.
- `vfs_rights_history_subjects` PK `(revision, ordinal, principal_id)`: 12 + 1,020 = 1,032 bytes (< 2,704-byte PostgreSQL btree limit).
- `ix_vfs_rights_history_subjects_principal`: 1,020 bytes (< 2,704-byte PostgreSQL btree limit).
- Using plain `BigInteger` (with `autoincrement=False`) matches Part 9's `TYPE_WORDS` (`BigInteger` → `"big integer"`, `Integer` → `"integer"`, `DateTime` → `"time"`, `String`/`BytewiseString` → `"text"`).

### 2. History Writer Module (`src/vfs/storage/backends/database/rights_history.py`)

Sits under `vfs.storage.backends.database` (layer ladder rung 11, unit `vfs.storage.backends`). Imports only downward: `vfs.authority`, `vfs.paths`, `vfs.storage.backends.database.bulk`, `vfs.storage.backends.database.failures`, `sqlalchemy`, and `TYPE_CHECKING` types.

Exports:
- `RightsVerb = Literal["grant", "revoke", "set_posture", "add_member", "remove_member", "first_touch"]`
- `RightsChange(NamedTuple)`:
  - `verb: RightsVerb`
  - `path_prefix: str | None`
  - `principal_id: str`
  - `group_id: str | None`
  - `level: str | None`
  - `previous_level: str | None`
  - `previous_revision: int | None`
- `PriorGrant(NamedTuple)`:
  - `level: str`
  - `revision: int`
- `history_row(change: RightsChange, authority: Authority, revision: int, now: datetime, *, ordinal: int = 0) -> dict[str, object]`:
  Builds the 14-column dictionary using `plain()` on every non-`None` string field (`change.verb`, `change.path_prefix`, `change.principal_id`, `change.group_id`, `change.level`, `change.previous_level`, `authority.actor.sub`, `authority.actor.kind`, `authority.provenance`, and `authority.source_identity`) so plain `str` values are bound on every engine.
- `subject_rows(revision: int, ordinal: int, authority: Authority) -> list[dict[str, object]]`:
  Returns `[{"revision": revision, "ordinal": ordinal, "principal_id": plain(name)} for name in authority.subject_names]`. Returns `[]` under `Authority.system()` (which has no subjects).
- `async def record(session: AsyncSession, tables: VFSTables, row: Mapping[str, object], subjects: Sequence[Mapping[str, object]]) -> None`:
  Executes `await session.execute(insert(tables.rights_history).values(**row))` and then `await bulk_insert(session, tables.rights_history_subjects, subjects)`. Because `bulk_insert` returns immediately when `rows` is empty (`bulk.py:110-111`), system-actor calls send zero subject statements (and zero `SELECT 1` COPY prologues on `asyncpg`) without an extra branch.
- `first_touch_row(posture: Posture, now: datetime) -> dict[str, object]`:
  Builds the revision-0, ordinal-0 row for `first_touch`: `path_prefix=str(ROOT)`, `principal_id=EVERYONE_NAME`, `group_id=None`, `level=posture`, `previous_level=None`, `previous_revision=None`, `actor=SYSTEM_NAME`, `actor_kind="system"`, `provenance="system"`, `source_identity=None`, via `history_row(..., Authority.system(), 0, now)`.
- `async def prior_grant(session: AsyncSession, tables: VFSTables, principal: str, path_prefix: str) -> PriorGrant | None`:
  Issues one `SELECT level, revision FROM vfs_grants WHERE principal_id = :principal AND path_prefix = :path_prefix` (seeking `uq_vfs_grants_key`) and returns `PriorGrant(level=str(found.level), revision=int(found.revision))` or `None`.

### 3. Rights Mutation Wiring (`src/vfs/storage/backends/database/rights.py`)

All five rights mutations run inside their existing writer transaction under the admin lock (`bump_revision` on `vfs_meta` is the first statement of keyless rights mutations, and follows `_replays.claim` on keyed `grant`/`revoke`):

- **`_upsert_grant(..., *, verb: Literal["grant", "set_posture"]) -> Grant`**:
  1. Normalize `clean_level = plain(level)` (guards `set_posture`, which does not call `plain(posture)` in `backend.py`).
  2. Read `prior = await prior_grant(session, tables, principal, str(path))`.
  3. Read `now = datetime.now(UTC)` once and use it for both `vfs_grants.granted_at` and `vfs_rights_history.changed_at`.
  4. If `prior is None`: `INSERT INTO vfs_grants`. Else: `UPDATE vfs_grants` matching `(principal_id, path_prefix)`.
  5. Record history row (`previous_level = None if prior is None else prior.level`, `previous_revision = None if prior is None else prior.revision`) and `subject_rows(revision, 0, authority)` via `record(...)`.
  - Both a re-grant at the same level and a posture change to the same posture update `vfs_grants` and append a history row with `level == previous_level`, preserving exact replayability.
- **`grant_rows`**: passes `verb="grant"` to `_upsert_grant`.
- **`set_posture`**: passes `verb="set_posture"` to `_upsert_grant`. Subsequent relabel chunk transactions in `backend.py::_settled` do not call `set_posture` and write no history rows.
- **`revoke_rows`**: keeps `authority` (removes `del authority`) and updates its docstring to state that *authority* is recorded in the history row. After `grant_refusal_for_revoke`:
  1. Read `prior = await prior_grant(session, tables, principal, str(path))`.
  2. If `prior is None`: return the `vfs.not_found` warning `Grants(ops=("revoke",), errors=[fact])` immediately without issuing `DELETE`, without stamping `principal`, and without recording a history row.
  3. Otherwise: `DELETE FROM vfs_grants WHERE principal_id = :p AND path_prefix = :path`, stamp `principal` with `revision`, and record history row (`verb="revoke"`, `path_prefix=str(path)`, `principal_id=principal`, `group_id=None`, `level=None`, `previous_level=prior.level`, `previous_revision=prior.revision`) and `subject_rows(revision, 0, authority)` using one `now = datetime.now(UTC)`.
- **`add_member_rows`**: reads `now = datetime.now(UTC)` once; when `exists.first() is None`, stamps `member`, inserts membership with `granted_at=now`, and calls `record(...)` with `verb="add_member"`, `path_prefix=None`, `principal_id=member`, `group_id=group`, `level=None`, `previous_level=None`, `previous_revision=None`, and `subject_rows(revision, 0, authority)` (empty under system actor). When the membership already exists, writes no history row.
- **`remove_member_rows`**: after `DELETE FROM vfs_memberships`, when `removed.rowcount == 0`, returns the warning and writes no history row. When `removed.rowcount > 0`, stamps `member` and calls `record(...)` with `verb="remove_member"`, `path_prefix=None`, `principal_id=member`, `group_id=group`, `level=None`, `previous_level=None`, `previous_revision=None`, `now=datetime.now(UTC)`, and `subject_rows(revision, 0, authority)`.

Keyed replay (`request_key`): `DatabaseStorage._mutate` checks `self._replays.lookup(keyed)` (and `self._replays.claim` on a concurrent race) before calling `run(session)` (`backend.py:1907-1913`). A resent keyed `grant` or `revoke` therefore answers from `vfs_replays` without bumping the revision or writing a history row.

### 4. First Touch (`src/vfs/storage/backends/database/engine.py`)

In `EngineHost._provision(self, conn: AsyncConnection)`:
- Right after `await conn.execute(insert(self.tables.grants).values(**posture_row(self.posture, now)))`, insert `await conn.execute(insert(self.tables.rights_history).values(**first_touch_row(self.posture, now)))` using the same `now`.
- Because `_provision` runs inside `async with conn.begin_nested():` before `vfs_entries`, any rival first-touch race or half-provisioned conflict rolls back both the posture row and the history row atomically.

### 5. Protocol Docstring (`src/vfs/storage/protocol.py`)

Add Decision 14's two sentences to `SupportsGrants`'s docstring:
> A storage that keeps grants keeps a record of each change to them, committed with the change. The database storage keeps that record in ``vfs_rights_history`` and ``vfs_rights_history_subjects``.

### 6. Documentation (`documentation/reference/rights-history.md`, `documentation/navigation.json`)

Create `documentation/reference/rights-history.md` following Part 9's exact nine-section structure, four-column table specification, and docs-site rules (no raw HTML or HTML comments, all code lines ≤ 64 characters):
1. Opening prose: what rights history is, who can read it (anyone with `SELECT` on `vfs_rights_history` and `vfs_rights_history_subjects` on Postgres, or file read access on SQLite), and what it keeps (past rights, who changed them and for which subjects, and paths that held grants including paths since destroyed).
2. Run summary prose: three to five sentences introducing the lowercase-ASCII example scenario (Part 9 later aligns this with `records_run.py` and adds exact shown `text` fences).
3. `## \`vfs_rights_history\`` (14-row column table using Part 9's exact type words: `big integer, key`, `integer, key`, `time`, `text`, `big integer`; `yes`/`no` in `Null`; no widths in `Type`) and `## \`vfs_rights_history_subjects\`` (3-row column table: `big integer, key`, `integer, key`, `text, key`).
4. `## Indexes` (`Index | Table | Columns`: `the key` for `vfs_rights_history` (`revision`, `ordinal`), `the key` for `vfs_rights_history_subjects` (`revision`, `ordinal`, `principal_id`), and `ix_vfs_rights_history_subjects_principal` on `vfs_rights_history_subjects` (`principal_id`)).
5. `## How values are stored`: mapping each type word to Postgres and SQLite types, explicitly noting SQLite stores `changed_at` as UTC text `YYYY-MM-DD HH:MM:SS.ffffff`, that `revision` orders changes while `changed_at` comes from each process's clock, that on Postgres tables live in the mount's schema (set `search_path` or qualify table names), and that any `:name` token in the queries below is a parameter to supply.
6. `## Queries` — the exact five third-level headings of Part 9 Decision 7, unqualified table names, `changed_at` omitted from every `SELECT` list, lowercase ASCII example names, every SQL line ≤ 64 characters, deterministic `ORDER BY`, portable across SQLite 3.46+ and PostgreSQL 15–19:
   - `### Every change to one principal` (`WHERE principal_id = 'alice@example.com' ORDER BY revision, ordinal`)
   - `### Every change made for one principal` (joins `vfs_rights_history_subjects` to `vfs_rights_history` on BOTH `s.revision = h.revision AND s.ordinal = h.ordinal`, `ORDER BY h.revision, h.ordinal`)
   - `### The rights in force at a past revision` (replays grants and memberships up to `:revision` via `ROW_NUMBER() OVER (...)`, excluding revokes and removed memberships, with explicit `ORDER BY path_prefix NULLS LAST, principal_id, group_id NULLS LAST` so SQLite and Postgres agree on NULL placement)
   - `### Who granted a grant that stands today` (joins `vfs_grants` to `vfs_rights_history` on `revision`, `principal_id`, and `path_prefix` so it holds when future batch verbs write `ordinal > 0`, `ORDER BY g.path_prefix, g.principal_id`)
   - `### The grants in force when a file version was written` (replays grants up to `vfs_versions.grant_revision` for the live row `e.deleted_at IS NULL` at a given path and version number, `ORDER BY path_prefix, principal_id`)
7. `## What the record does not say`: revision gaps from no-op calls / relabel completions / rebuilds; membership changes name `system` and hosts wanting a person's name beside them keep it in their own records; refused calls and resent keyed calls write no row; until Part 5, call correlation is by verb, actor, and time.
8. `## How long rows are kept, and how they are removed`: kept for the life of the mount; vfs never removes rows; manual SQL `DELETE` guidance across both tables and replay caveat; optional operator index on `principal_id` or `actor` for very large histories.
9. `## The promise`: pre-release format bump refuses older mounts; from first release no column renamed, removed, or changed in meaning; columns may be added.

Update `documentation/navigation.json` to add the `"Records Read with SQL"` group after `"Planned API"` in the Reference tab containing `["/reference/rights-history"]`.

## Test Plan (Tests First)

Write tests first and observe them fail before modifying `src/`:

1. **Schema, format, and existing-test updates (`tests/models/test_rows.py`, `tests/support/cursor_contract.py`, `tests/storage/database/test_versions.py`, `tests/storage/database/test_trash.py`, `tests/support/grants_contract.py`)**:
   - Update `TABLE_ATTRS` and `test_one_metadata_owns_the_whole_family` in `tests/models/test_rows.py` to include `rights_history` (`vfs_rights_history`) and `rights_history_subjects` (`vfs_rights_history_subjects`).
   - Update `test_the_schema_format_is_36` → `test_the_schema_format_is_37` (`assert SCHEMA_FORMAT_VERSION == 37`), update `tests/support/cursor_contract.py:154` to `SCHEMA_FORMAT_VERSION == 37`, update `tests/storage/database/test_versions.py:301-315` (`SCHEMA_FORMAT_VERSION == 37`, `expected: SCHEMA_FORMAT_VERSION`), and update `tests/storage/database/test_trash.py:3816` (`expected: SCHEMA_FORMAT_VERSION`).
   - Update `tests/support/grants_contract.py:1478-1488` (`test_the_hole_read_costs_one_statement_and_none_for_covered_callers`) from `1`/`3` to `2`/`4` (one `prior_grant` lookup per grant write) and assert `_hole_reads(system_reads) == 0` and `_hole_reads(dave_reads) == 1`.
   - Extend `_table_snapshot` (`tests/support/grants_contract.py:2471-2520`) to include `vfs_rights_history` and `vfs_rights_history_subjects` so `test_an_unlawful_name_is_not_grantable` and `test_admits_changes_nothing` also pin zero history writes.
   - Add all new principal-name columns (`rights_history.c.principal_id`, `group_id`, `actor`, `source_identity`, `rights_history_subjects.c.principal_id`) to `test_every_identity_column_takes_the_one_principal_id_length`.
   - Add `test_the_rights_history_tables_key_their_changes_and_index_their_subjects` pinning column names, order, types, nullability, PKs, single secondary index, and DDL compilation on SQLite and Postgres.

2. **Cross-engine contract tests (`tests/support/grants_contract.py`)** — run on Memory, SQLite, PostgreSQL 19 (`asyncpg`), and PostgreSQL 19 (`psycopg`); any test inspecting `vfs_rights_history` before a verb calls `await storage.first_touch()` first:
   - `test_each_rights_change_writes_one_history_row`: verifies all six Decision 5 rows (`first_touch`, `grant`, `revoke`, `set_posture`, `add_member`, `remove_member`) and all 14 columns, including `changed_at == granted_at`, re-grant at the same level, and posture change to the same posture.
   - `test_a_change_that_changes_no_row_writes_no_history_row`: verifies revoke of nothing, duplicate `add_member`, absent `remove_member`, refused `grant`/`revoke`/`set_posture`/`add_member`/`remove_member`, and resent keyed `grant` and `revoke` leave row counts of both tables unchanged.
   - `test_a_grant_made_again_records_what_it_replaced`: verifies `previous_level` and `previous_revision` on re-grant, same-level re-grant, posture replacement, and revoke, and verifies looking up the replaced row by `(previous_revision, principal_id, path_prefix)`.
   - `test_a_replay_of_the_history_gives_back_the_rights_tables`: runs a scripted mix of all five verbs (grants, re-grants, same-level re-grants, revokes, posture changes, membership adds/removes, no-ops, refusals), replays `vfs_rights_history` in `(revision, ordinal)` order into empty tables, and asserts exact column-for-column equality with `vfs_grants` (excluding surrogate `id`) and `vfs_memberships`.
   - `test_the_history_names_who_made_the_change`: runs a grant and revoke as an edge-proven token service actor acting for two subjects (`source_identity` set) and verifies `actor`, `actor_kind`, `provenance`, `source_identity`, and both `vfs_rights_history_subjects` rows; verifies `Authority.system()` writes zero subject rows; also verifies `attested` and `constructed` provenance values.
   - `test_every_change_made_for_one_principal_is_found_by_its_name`: records changes for alice alone, alice+bob together, and bob alone; verifies SQL equality on `vfs_rights_history_subjects.principal_id = 'alice'` joined to `vfs_rights_history` on `(revision, ordinal)` returns exactly alice's two changes.
   - `test_the_rights_history_reference_queries_run`: sets `SET LOCAL search_path TO "<schema>"` on Postgres legs, extracts all five `sql` fences from `documentation/reference/rights-history.md`, binds only each fence's referenced `:param` names (`re.findall(r"(?<!:):([a-z_]+)", sql)`), and executes each against a seeded mount (including a live file version and a deleted-then-recreated path to prove `deleted_at IS NULL`), asserting exact column names and ordered rows identically across SQLite, `asyncpg`, and `psycopg`.

3. **SQLite & backend-specific tests (`tests/storage/database/test_rights.py`)**:
   - `test_a_lookup_by_subject_reads_the_index` (SQLite): verifies `EXPLAIN QUERY PLAN` for `SELECT revision, ordinal FROM vfs_rights_history_subjects WHERE principal_id = ?` uses `ix_vfs_rights_history_subjects_principal`.
   - `test_a_rights_change_adds_a_counted_number_of_statements`: disables planner statistics, counts statements issued by every Cost-table row: `first_touch`, grant over no row (system + multi-subject named), grant over row (system + named), revoke (system + named), `set_posture` first transaction over absent and existing rows (system + named), `add_member` (system), and `remove_member` (system), distinguishing the `level, revision` key read from the gate's posture read.
   - `test_no_statement_of_vfs_removes_a_history_row`: grants a path under a named caller (populating both `vfs_rights_history` and `vfs_rights_history_subjects`), sets `trash_days=0`, writes/deletes/destroys the path, runs the retention pass (`destroy(path=Path("/.vfs/trash"))`), and runs `rebuild`; asserts exact rows of both history tables are unchanged.
   - `test_each_change_records_its_row_inside_its_own_transaction` (parametrized over `[pytest.param(None, id="sqlite"), *DRIVER_LEGS]`): traces `begin`, `commit`, `before_cursor_execute`, and `asyncpg.Connection.copy_records_to_table` into one ordered list for all five verbs (`grant`, `revoke`, `set_posture` as a named multi-subject caller; `add_member`, `remove_member` as system) and `first_touch`, verifying both the `vfs_rights_history` insert and (for named callers) the `vfs_rights_history_subjects` insert/COPY sit inside the exact same transaction as `UPDATE vfs_meta` and the rights write before its `commit`, and that `set_posture`'s relabel chunks write zero history rows.

4. **Commit-atomicity & concurrency tests (`tests/storage/database/test_commits.py`)**:
   - `test_a_rights_change_and_its_history_row_commit_together` (parametrized over `[pytest.param(None, id="sqlite"), *DRIVER_LEGS]`):
     - Runs `grant`, `revoke`, and `set_posture` under a named multi-subject authority (proving `vfs_rights_history_subjects` rollback, including `asyncpg` raw `COPY`) and `add_member`/`remove_member` under `Authority.system()`: a fault at `mutate:before-commit` leaves neither the rights change, the history row, nor any subject row; a fault at `mutate:after-commit` leaves all committed; for `set_posture`, a fault in a relabel chunk leaves the posture row, history row, and subject rows committed.
     - For first touch: a half-provisioned conflict built with schema-scoped `build_vfs_tables(schema=...)` leaves zero rows in both `vfs_grants` and `vfs_rights_history`; two concurrent `first_touch()` calls (`_waits_out_every_lock` on SQLite; `sibling(env_var, storage)` closed in `finally` on Postgres) leave exactly one row in `vfs_rights_history` at revision 0.

5. **Engine first-touch & schema-refusal tests (`tests/storage/database/test_engine.py`)**:
   - `test_first_touch_writes_the_history_s_first_row`: fresh mount with `posture="list"` holds one row `(0, 0, 'first_touch', '/', '*', None, 'list', None, None, 'system', 'system', 'system', None)` with `changed_at == grants.granted_at` and zero subject rows.
   - `test_a_mount_of_the_earlier_format_is_refused`: mount stamped at `schema_format_version = 36` is refused at first touch with `ErrorKind.schema_mismatch`, `"re-provision the mount"`, `data == {"found": 36, "expected": 37}`, and zero `CREATE TABLE` statements.

## Risks and Mitigations

- **Existing grant statement-count pin:** `tests/support/grants_contract.py:1478-1488` counts `SELECT`s on `vfs_grants` during `grant` and expects `1` and `3`; updated to `2` and `4` alongside explicit `_hole_reads` assertions (`0` and `1`).
- **Existing format-version pins:** `test_rows.py:251`, `cursor_contract.py:154`, `test_versions.py:303, 315`, and `test_trash.py:3816` pin format `36`; all four are updated for `37`.
- **asyncpg raw `COPY` tracing:** `bulk_insert` on `asyncpg` uses `driver.copy_records_to_table`, bypassing `before_cursor_execute`; transaction-trace tests hook `asyncpg.Connection.copy_records_to_table` into the same ordered event list and parametrize over `DRIVER_LEGS` (`asyncpg` + `psycopg`).
- **100% coverage (`--cov-fail-under=100`):** Every branch in `rights_history.py`, `rights.py`, `engine.py`, and `rows.py` is exercised by tests; no unreachable defensive branches are added.
- **SQLite vs Postgres query portability:** All five queries on `rights-history.md` use standard CTE + `ROW_NUMBER()` with explicit `NULLS LAST`, `deleted_at IS NULL`, `search_path` guidance, lowercase ASCII example names, and lines ≤ 64 characters.
- **No `call_id` premature leakage:** `call_id` is omitted in Part 3 and added by Part 5.

## Verification Gates

1. `uv run --no-sync ruff check src/ tests/` — 0 errors.
2. `uv run --no-sync ruff format --check src/ tests/` — 0 formatting diffs.
3. `uv run --no-sync ty check src/ tests/` — 0 errors.
4. `scripts/docs.sh export` (and `scripts/docs.sh check` if compatible Bun ≥ 1.4 is available; note preinstalled Bun 1.2.14 rejects `docs-app/bun.lock` `lockfileVersion: 2`, so CI's `Docs site` workflow on Bun 1.4.4 serves as the full SvelteKit build gate when local Bun is 1.2.14, alongside local `tests/scripts/test_docs_site.py` and `tests/scripts/test_docs_export.py`).
5. Targeted pytest + 100% coverage across modified modules and cross-engine legs:
   - `uv run --no-sync pytest tests/models/test_rows.py tests/storage/database/test_rights.py tests/storage/database/test_commits.py tests/storage/database/test_engine.py tests/storage/database/test_atomicity.py tests/storage/database/test_versions.py tests/storage/database/test_trash.py tests/storage/database/test_replays.py tests/storage/database/test_labels.py tests/base/test_grant_routing.py tests/scripts/test_docs_site.py tests/scripts/test_docs_export.py tests/lint/ -q`
   - `VFS_TEST_POSTGRES_URL=... VFS_TEST_POSTGRES_PSYCOPG_URL=... uv run --no-sync pytest tests/storage/test_conformance.py -n 0 -k "history or hole_read or unlawful_name or admits_changes_nothing or live_listing_indexes" -q`
   - `VFS_TEST_POSTGRES_URL=... VFS_TEST_POSTGRES_PSYCOPG_URL=... uv run --no-sync pytest tests/storage/database/test_commits.py tests/storage/database/test_rights.py tests/storage/database/test_atomicity.py tests/storage/database/test_engine.py -n 0 -k "history or commit_together or transaction or format_is_refused or first_row or commits_as_declared" -q`
   - Coverage verification: 100.0% on `vfs.storage.backends.database.rights_history` and 100% on every modified line of `rights.py`, `engine.py`, and `rows.py`.
