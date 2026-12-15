# Implementation Plan — Part 4: Trash History

## Objective

Implement [part 4 of spec 2](../part-4-a-trash-change-leaves-its-callers-name-once-and-one-short-row-for-each-file.md): every committed trash change — `delete`, replacing `move`, `restore`, `destroy`, and the retention pass's expired-root purge (`expire`) — records who made the change once in `vfs_trash_history`, one row per authority subject in `vfs_trash_history_subjects`, and one short row per acted-on file/root in `vfs_trash_history_entries`, inside the change's own transaction as its last writes. Rows are kept for `history_days` (default 365, never shorter than `trash_days`) and removed oldest-first in bounded 5,000-file-row slices by a new fifth phase (`history`) of the retention pass, counted on `RetentionReport.history_removed`. Publish `documentation/reference/trash-history.md` in [part 9](../part-9-three-pages-list-every-column-and-a-test-holds-each-page-to-its-tables-and-its-queries.md)'s shape and add it to `documentation/navigation.json`.

## Scope

In scope:
- `src/vfs/models/rows.py` — add `vfs_trash_history` (7 columns + `ix_vfs_trash_history_actor`), `vfs_trash_history_subjects` (2 columns + `ix_vfs_trash_history_subjects_principal`), `vfs_trash_history_entries` (5 columns + `ix_vfs_trash_history_entries_entry`, `ix_vfs_trash_history_entries_path`), add `vfs_meta.history_days` (`Integer`, `nullable=False`, `default=365`, `CheckConstraint("history_days >= 0", name="ck_vfs_meta_history_days_non_negative")`), add fields to `VFSTables`, bump `SCHEMA_FORMAT_VERSION` from 37 to 38.
- `src/vfs/storage/backends/database/trash_history.py` (new) — `TrashVerb`, `ExpiredHistory(NamedTuple)`, `DEFAULT_HISTORY_DAYS`, `HISTORY_SLICE_LIMIT`, `checked_history_days`, `change_id_at` (same-millisecond monotonic), `floor_ulid`, `change_row`, `subject_rows`, `file_rows`, `record`, `remove_expired`.
- `src/vfs/storage/backends/database/trash.py` — wire `delete_rows`, `restore_rows` (`_apply_restore`), `destroy_rows`, and `destroy_expired_roots` to record trash history as each transaction's last writes; update `delete_rows`'s docstring (`trash.py:206-207`) so it no longer states `*authority*` is ignored.
- `src/vfs/storage/backends/database/topology.py` — collect replaced occupants across pairs of a `move` batch on `_Ledger` and record one `move` change row with all replaced file rows as the transaction's last writes (after `ledger.errors` is confirmed empty).
- `src/vfs/storage/backends/database/retention.py` — add fifth phase `"history"` to `RetentionPhase` and `RETENTION_PHASES`, update the module docstring (`retention.py:3-4`) to five phases, add `_HistorySlice`, `reclaim_history`, `history_removed` on `RetentionOutcome`, and `_stored_history_cutoff` reading `max(history_days, trash_days)` from `vfs_meta`.
- `src/vfs/storage/backends/database/engine.py` — accept `history_days: int = DEFAULT_HISTORY_DAYS` on `EngineHost`, seed `vfs_meta.history_days` in `_provision`, adopt `row.history_days` in `_adopt`, warn once on constructor mismatch (`_HISTORY_DAYS_MISMATCH`), mirroring `trash_days`.
- `src/vfs/storage/backends/database/backend.py` — accept literal `history_days: int = 365` on `DatabaseStorage`, add `set_history_days(days: int) -> Outcome`, pass `authority=who` to `delete_rows` and `transfer_rows`, pass `outcome.history_removed` into `RetentionReport`, and update/add compliant docstrings on `DatabaseStorage`, `set_history_days`, `delete`, `restore`, and `destroy`.
- `src/vfs/storage/backends/sqlite.py`, `src/vfs/storage/backends/postgres.py`, `src/vfs/storage/backends/memory.py` — accept and forward literal `history_days: int = 365` alongside `trash_days: int = 90` (keeping `memory.py` free of any import from `vfs.storage.backends.database.*`, preserving `ADAPTER_IMPORTERS` and literal API export defaults) and note `history_days` / `set_history_days()` in class docstrings.
- `src/vfs/base.py` — update docstrings of `delete`, `restore`, and `destroy` to note that each trash change is recorded in the mount's trash history and kept for the mount's `history_days` (365 by default, at least `trash_days`).
- `src/vfs/results/maintenance.py` — add `history_removed: int = 0` to `RetentionReport` and document it.
- `src/vfs/storage/protocol.py` — add Decision 13's two sentences to `SupportsMutation`'s docstring.
- `documentation/reference/trash-history.md` (new), `documentation/navigation.json`, and `documentation/reference/python-api/results.md:257` — full reference page in Part 9's nine-section shape with the five queries of Part 4 / Part 9 Decision 7, listed under Reference -> `"Records Read with SQL"` after `/reference/rights-history`, plus updated `RetentionReport` summary prose in `results.md`.
- Tests:
  - Spec-mandated new tests in `tests/support/storage_contract.py` (8 contract tests + reference-queries contract test), `tests/storage/database/test_commits.py`, `tests/storage/database/test_slices.py`, `tests/storage/database/test_bulk.py`, `tests/storage/database/test_schemas.py`, `tests/storage/database/test_engine.py`, `tests/models/test_rows.py`, `tests/results/test_maintenance.py`.
  - Updates to existing tests affected by format 38, trash history statements, the 5th retention phase, `vfs_meta.history_days`, and `RetentionReport.history_removed`: `tests/models/test_rows.py` (`TABLE_ATTRS` and `test_one_metadata_owns_the_whole_family` table-name set), `tests/support/cursor_contract.py`, `tests/storage/database/test_versions.py`, `tests/storage/database/test_engine.py`, `tests/storage/database/test_trash.py` (including `:1279`, `:1328`, `:1825`, `:1910`, `:1991`, `:2212-2213`, `:2255`, `:2294`, `:2377-2459`, `:2662`, `:3732`), `tests/storage/database/test_sqlite_vec.py`, `tests/storage/database/test_replays.py`, `tests/results/test_maintenance.py`.

Out of scope:
- `call_id` column on `vfs_trash_history` (added by Part 5).
- Wiring a file system's `log_lifetime` to a mount's `history_days` (explicitly ruled out in Part 8 Decision 9).
- Any verb, `/.vfs/trash` listing column, shell command, or MCP tool that reads the trash history tables.
- Changing unmount's delete authority away from `Authority.system()`.

## Design Details

### 1. Schema (`src/vfs/models/rows.py`)

Bump `SCHEMA_FORMAT_VERSION` from `37` to `38`.

Extend `vfs_meta`:
- Add `Column("history_days", Integer, nullable=False, default=365)` right beside `trash_days`.
- Add `CheckConstraint("history_days >= 0", name="ck_vfs_meta_history_days_non_negative")`.

Add `trash_history: Table`, `trash_history_subjects: Table`, and `trash_history_entries: Table` to `VFSTables` and construct them in `build_vfs_tables` with `schema=schema` and the mount's shared `metadata`:

1. **`vfs_trash_history`** (7 columns, PK `change_id`, 1 secondary index, no foreign keys):
   - `change_id` — `Column("change_id", ULIDKey(), primary_key=True)`
   - `changed_at` — `Column("changed_at", _timestamp(), nullable=False)`
   - `verb` — `Column("verb", String(16), nullable=False)`
   - `actor` — `Column("actor", String(MAX_PRINCIPAL_ID_LENGTH), nullable=False)`
   - `actor_kind` — `Column("actor_kind", String(16), nullable=False)`
   - `provenance` — `Column("provenance", String(16), nullable=False)`
   - `source_identity` — `Column("source_identity", String(MAX_PRINCIPAL_ID_LENGTH), nullable=True)`
   - `Index("ix_vfs_trash_history_actor", "actor", "change_id")` (26 chars <= 63)

2. **`vfs_trash_history_subjects`** (2 columns, composite PK `(change_id, principal_id)`, 1 secondary index, no foreign keys):
   - `change_id` — `Column("change_id", ULIDKey(), primary_key=True)`
   - `principal_id` — `Column("principal_id", String(MAX_PRINCIPAL_ID_LENGTH), primary_key=True)`
   - `Index("ix_vfs_trash_history_subjects_principal", "principal_id", "change_id")` (39 chars <= 63)

3. **`vfs_trash_history_entries`** (5 columns, composite PK `(change_id, entry_id)`, 2 secondary indexes, no foreign keys):
   - `change_id` — `Column("change_id", ULIDKey(), primary_key=True)`
   - `entry_id` — `Column("entry_id", ULIDKey(), primary_key=True)`
   - `kind` — `Column("kind", String(32), nullable=False)`
   - `path` — `Column("path", BytewiseString(MAX_PATH_LENGTH), nullable=False)`
   - `to_path` — `Column("to_path", BytewiseString(MAX_PATH_LENGTH), nullable=True)`
   - `Index("ix_vfs_trash_history_entries_entry", "entry_id", "change_id")` (34 chars <= 63)
   - `Index("ix_vfs_trash_history_entries_path", "path", "change_id")` (33 chars <= 63)

Index-key width check:
- `vfs_trash_history` PK: 16 bytes.
- `ix_vfs_trash_history_actor`: 1,020 + 16 = 1,036 bytes (< 1,700 B generic budget, < 2,704 B Postgres btree cap).
- `vfs_trash_history_subjects` PK & `ix_vfs_trash_history_subjects_principal`: 1,020 + 16 = 1,036 bytes.
- `vfs_trash_history_entries` PK & `ix_vfs_trash_history_entries_entry`: 32 bytes.
- `ix_vfs_trash_history_entries_path`: 1,024 + 16 = 1,040 bytes.

`ULIDKey` stores 16 big-endian bytes (`LargeBinary(16)` on SQLite, `UUID` on Postgres), so lexicographic order on `change_id` equals chronological millisecond order on both engines.

### 2. History Writer and Expiry Module (`src/vfs/storage/backends/database/trash_history.py`)

Sits under `vfs.storage.backends.database` (layer ladder rung 11, unit `vfs.storage.backends`). Imports only downward/sibling helpers: `vfs.authority`, `vfs.storage.backends.database.bulk`, `vfs.storage.backends.database.cutoffs`, `vfs.storage.backends.database.failures`, `vfs.storage.backends.database.slices`, `sqlalchemy`, `ulid`, `os`, `threading`, and `TYPE_CHECKING` types. Issues zero SQLAlchemy statements testing `.c.path` (leaving `PATH_STATEMENT_SIDES` in `tests/lint/allowlist.py` unchanged).

Constants and exports:
- `TrashVerb = Literal["delete", "move", "restore", "destroy", "expire"]`
- `DEFAULT_HISTORY_DAYS: Final = 365`
- `HISTORY_SLICE_LIMIT: Final = 5_000`
- `_EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)`
- `_MAX_ULID_MS: Final = (1 << 48) - 1`
- `_RAND_MASK: Final = (1 << 79) - 1`
- `class ExpiredHistory(NamedTuple)`: `removed: int`, `has_more: bool`
- `checked_history_days(value: object) -> int`: validates `int` (rejecting `bool`), `0 <= value <= SQL_INT_MAX`, unwrapping `int` subclasses via `int.__int__(value)` (mirroring `checked_trash_days`).
- `_epoch_ms(instant: datetime) -> int`: computes exact integer milliseconds since `_EPOCH` from `as_utc(instant)` without float rounding (`delta.days * 86_400_000 + delta.seconds * 1_000 + delta.microseconds // 1_000`), clamped to `[0, _MAX_ULID_MS]`.
- `change_id_at(instant: datetime) -> str`: constructs a ULID at `_epoch_ms(instant)` with thread-safe same-millisecond monotonicity under a `threading.Lock`:
  - Tracks `(_last_ms, _last_rand)` in module state.
  - When `ms == _last_ms`: increments `_last_rand += 1` (carrying into `ms = min(ms + 1, _MAX_ULID_MS)` only on 80-bit overflow, which seeding at 79 bits prevents for $2^{79}$ calls per ms).
  - When `ms != _last_ms`: seeds `_last_ms = ms` and `_last_rand = int.from_bytes(os.urandom(10), "big") & _RAND_MASK` without clamping `ms` upward to `_last_ms`, so callers passing synthetic past timestamps (aging/boundary tests) still mint ULIDs at their exact requested millisecond while consecutive live mutations within one millisecond always sort strictly in call order.
- `floor_ulid(instant: datetime) -> str`: returns `str(ULID.from_bytes(_epoch_ms(instant).to_bytes(6, "big") + b"\x00" * 10))`. Any ULID minted at a millisecond strictly before `_epoch_ms(instant)` is `< floor_ulid(instant)`; any ULID minted at or after `_epoch_ms(instant)` is `>= floor_ulid(instant)`.
- `change_row(verb: TrashVerb, authority: Authority, now: datetime) -> dict[str, object]`:
  Mints `change_id = change_id_at(now)` and returns the 7-column dict with `plain()` on every non-`None` string field (`verb`, `actor`, `actor_kind`, `provenance`, `source_identity`).
- `subject_rows(change_id: str, authority: Authority) -> list[dict[str, object]]`:
  Returns `[{"change_id": change_id, "principal_id": plain(name)} for name in authority.subject_names]` (empty under `Authority.system()`).
- `file_rows(change_id: str, rows: Sequence[Mapping[str, Any]], to: Mapping[str, str] | None = None) -> list[dict[str, object]]`:
  Builds one 5-column dict per row: `change_id`, `entry_id=plain(row["entry_id"])`, `kind=plain(row["kind"])`, `path=plain(row["path"])`, and `to_path=None if dest is None or dest == path else plain(dest)` where `dest = None if to is None else to.get(entry_id)`.
- `async def record(session: AsyncSession, tables: VFSTables, change: Mapping[str, object], subjects: Sequence[Mapping[str, object]], files: Sequence[Mapping[str, object]]) -> None`:
  If `not files`, returns immediately (tested directly for 100% coverage). Otherwise inserts `change` into `tables.trash_history`, calls `await bulk_insert(session, tables.trash_history_subjects, subjects)` (sends zero statements when empty), and calls `await bulk_insert(session, tables.trash_history_entries, files)` (paged by live `dialect.insertmanyvalues_max_parameters`, streaming by `COPY` on `asyncpg`).
- `async def remove_expired(session: AsyncSession, tables: VFSTables, cutoff: datetime, limit: int = HISTORY_SLICE_LIMIT) -> ExpiredHistory`:
  1. Validate `if limit < 1: raise ValueError(...)`.
  2. Compute `bound = floor_ulid(cutoff)`.
  3. Empty-pass guard (1 bind, 0 `DELETE` statements on quiet passes): check `(await session.execute(select(entries.c.change_id).where(entries.c.change_id < bound).limit(1))).first()`. If `None`, return `ExpiredHistory(0, False)` immediately — preserves `test_trash.py:2523`'s invariant that a retention pass with nothing expired issues zero `DELETE` statements.
  4. Peek at the slice boundary (at most 3 binds: `bound`, `limit=2`, `offset=limit - 1`):
     ```python
     peek_stmt = (
         select(entries.c.change_id, entries.c.entry_id)
         .where(entries.c.change_id < bound)
         .order_by(entries.c.change_id, entries.c.entry_id)
         .offset(limit - 1)
         .limit(2)
     )
     peek = (await session.execute(peek_stmt)).all()
     ```
     Uses the PK B-tree `(change_id, entry_id)` directly on both SQLite (`SEARCH ... USING COVERING INDEX`) and Postgres (Index Only Scan), with zero temp B-tree.
  5. If `len(peek) == 2` (more than `limit` expired file rows remain):
     - `last_cid, last_eid = peek[0].change_id, peek[0].entry_id`
     - `next_cid = peek[1].change_id`
     - Delete file rows `<= (last_cid, last_eid)` with explicitly typed `ULIDKey` literals (2 binds, preserving `(change_id, entry_id) <= (?, ?)` index range scan on SQLite and matching `(uuid, uuid)` types on Postgres):
       ```python
       bound_pair = tuple_(
           literal(last_cid, entries.c.change_id.type),
           literal(last_eid, entries.c.entry_id.type),
       )
       deleted = cast(
           "CursorResult[Any]",
           await session.execute(
               delete(entries).where(tuple_(entries.c.change_id, entries.c.entry_id) <= bound_pair)
           ),
       )
       ```
     - Delete subjects and change rows whose files are completely gone: `<= last_cid` when `next_cid != last_cid` (zero orphaned headers if the pass stops right after this slice), or `< last_cid` when `next_cid == last_cid` (keeps the split change's header and subjects intact until its last file row is deleted). Each delete carries 1 bind.
     - Return `ExpiredHistory(max(0, int(deleted.rowcount)), True)`.
  6. If `len(peek) < 2` (at most `limit` expired file rows remain — final slice):
     - Delete all file rows `< bound` (1 bind), then subject rows `< bound` (1 bind), then change rows `< bound` (1 bind).
     - Return `ExpiredHistory(max(0, int(deleted.rowcount)), False)`.

Every statement of `remove_expired` carries at most 3 binds and removes at most `limit` (5,000) file rows per commit, oldest first, leaving zero orphaned change or subject rows both during and after the pass.

### 3. Mutation Site Wiring (`trash.py`, `topology.py`, `backend.py`)

In every site, the history rows are written as the **transaction's last writes** (after every version guard, subtree recheck, label check, and parent bump has succeeded), so a guard miss that raises `StaleSnapshot` and redrives writes history only on the winning attempt, and a rollback leaves zero history rows.

- **`delete_rows` (`src/vfs/storage/backends/database/trash.py`)**:
  - Update docstring (`:206-207`) to explain that `*authority*` is recorded in the trash history.
  - Remove `del authority`; resolve `who = Authority.system() if authority is None else authority`.
  - Update `backend.py:979` to pass `authority=who` (from `self._named(authority)`).
  - After `await bump_many(...)` (`trash.py:291`), record trash history for `claims`:
    - `change = change_row("delete", who, now)` (using the exact `now` stamped on `deleted_at`)
    - `await record_trash(session, tables, change, subject_rows(str(change["change_id"]), who), file_rows(str(change["change_id"]), claims))`
  - Only `claims` (the claimed roots) get file rows — covered targets, repeated targets, and descendants beneath claimed directories get none.
- **`transfer_rows` (`src/vfs/storage/backends/database/topology.py`)**:
  - Update `backend.py:1842` to pass `authority=who` (safe for both `move` and `copy`, since `owner_for(Authority.system())` is `None` just like `owner_for(None)`).
  - Add `replaced: RowMapping | None = None` to `_Landed` and `replaced: list[RowMapping] = field(default_factory=list)` to `_Ledger`; `_Ledger.land` appends `landed.replaced` when not `None`.
  - In `_apply_move`: return `_Landed(change, [src_row["entry_id"], *moved], replaced=occupant)`.
  - In `transfer_rows`: right after `if ledger.errors: return refused(...)`, if `op == "move" and ledger.replaced`:
    - Resolve `who = Authority.system() if authority is None else authority`.
    - `change = change_row("move", who, call.now)` (using the exact `call.now` stamped on the tombstoned occupants).
    - `await record_trash(session, tables, change, subject_rows(str(change["change_id"]), who), file_rows(str(change["change_id"]), ledger.replaced))`.
  - Records all replaced occupants of a multi-pair move in one single change row + one `bulk_insert` after the last pair.
- **`restore_rows` / `_apply_restore` (`src/vfs/storage/backends/database/trash.py`)**:
  - `judge_restore` already passes `who = self._named(authority)` into `restore_plan`, stored on `call.authority`.
  - In `_apply_restore`: right after `await _rewire_restored(...)` (`trash.py:957`), record trash history for `judged.claims`:
    - Resolve `who = Authority.system() if call.authority is None else call.authority`.
    - `change = change_row("restore", who, now)` (using the exact `now` already taken at `trash.py:953`).
    - `to_map = {c.row["entry_id"]: str(c.dest) for c in judged.claims if not c.in_place}` (guarantees `to_path` is set iff destination differs from `row["path"]`, and `None` for in-place restores even if caller explicitly passed `to` equal to the original path).
    - `await record_trash(session, call.tables, change, subject_rows(str(change["change_id"]), who), file_rows(str(change["change_id"]), [c.row for c in judged.claims], to=to_map))`.
  - Only `judged.claims` (named restored roots or members) get file rows — neither descendants beneath a restored directory nor implicitly minted parent directories get file rows.
- **`destroy_rows` (`src/vfs/storage/backends/database/trash.py`)**:
  - Right after `await _purge(...)` (`trash.py:720`):
    - Locate the root row: `root = next(m for m in plan.members if m["entry_id"] == plan.root_id)`.
    - `now = datetime.now(UTC)`
    - `change = change_row("destroy", authority, now)`
    - `await record_trash(session, tables, change, subject_rows(str(change["change_id"]), authority), file_rows(str(change["change_id"]), [root]))`.
  - Only the destroyed root gets a file row, never its deleted-tree descendants.
- **`destroy_expired_roots` (`src/vfs/storage/backends/database/trash.py`)**:
  - Accept optional `now: datetime | None = None` (defaulting to `datetime.now(UTC)` when called directly, and passed `self.utc` from `_RootsSlice` so synthetic-clock `run_retention(..., instant=...)` calls mint `expire` rows at `instant` rather than wall-clock time).
  - If `not roots`: return early with zero history rows written (Decision 6).
  - Right after `_purge(...)` returns `False` (no permission refusal and no `StaleSnapshot`):
    - `ordered = sorted(roots, key=lambda r: (r["path"], r["deleted_at"]))`
    - `stamped = datetime.now(UTC) if now is None else now`
    - `change = change_row("expire", authority, stamped)`
    - `await record_trash(session, tables, change, subject_rows(str(change["change_id"]), authority), file_rows(str(change["change_id"]), ordered))`.

### 4. Retention Pass Fifth Phase (`retention.py`, `results/maintenance.py`, `backend.py`)

- **`src/vfs/results/maintenance.py`**:
  - Add `history_removed: int = 0` to `RetentionReport` and document it in `RetentionReport`'s docstring.
- **`src/vfs/storage/backends/database/retention.py`**:
  - Update module docstring (`:3-4`) from four phases to five (`roots`, `content`, `blobs`, `versions`, `history`).
  - `RetentionPhase = Literal["roots", "content", "blobs", "versions", "history"]`
  - `RETENTION_PHASES: Final[tuple[RetentionPhase, ...]] = ("roots", "content", "blobs", "versions", "history")`
  - Extend `RetentionOutcome(NamedTuple)`:
    ```python
    class RetentionOutcome(NamedTuple):
        result: Rows[Change]
        orphans_reclaimed: int
        history_removed: int = 0
    ```
  - Add `reclaim_history(...) -> tuple[Rows[Change], ExpiredHistory]`:
    1. `await serialize(session, tables.lock)`
    2. Run `gate(session)` if provided; return refused on errors.
    3. If `open_only`: `await watch_postures(session, tables)` and if `await posture_below_open(session, tables)` return `permission_denied` (matching PR #131's `destroy_expired_roots` posture check and Decision 9's gating parity with orphan slices).
    4. Resolve `cutoff_at = cutoff if isinstance(cutoff, datetime) else await cutoff(session)`; if `isinstance(cutoff_at, ResultError)` return refused.
    5. Call `expired = await remove_expired(session, tables, cutoff_at, limit)`.
    6. Return `Rows[Change](ops=("destroy",)), expired`.
  - Add `_stored_history_cutoff(tables: VFSTables, utc: datetime, session: AsyncSession) -> datetime | ResultError`:
    Reads `trash_days, history_days` from `vfs_meta WHERE id = 1`; returns `meta_row_missing()` if absent; otherwise returns `retention_cutoff(utc, max(int(row.history_days), int(row.trash_days)))`. Because `max(history_days, trash_days)` is computed from the stored row inside the slice transaction, a file still inside its trash window never loses its delete history row even when `history_days < trash_days`.
  - Add `_HistorySlice` dataclass (resetting `removed = 0` and `has_more = False` at the start of `__call__` so retries never double-count) and wire `phase == "history"` in `run_retention`, accumulating `history_removed += slice_history_removed` only on committed slices (`if slice_result.success:`).
  - Update `backend.py::_run_rebuild_retention` to pass `history_removed=outcome.history_removed` to `RetentionReport(...)`.

### 5. `history_days` Lifecycle (`engine.py`, `backend.py`, `sqlite.py`, `postgres.py`, `memory.py`)

Mirror `trash_days` / `set_trash_days` exactly:
- `EngineHost.__init__(..., history_days: int = DEFAULT_HISTORY_DAYS)`:
  - Validate via `checked_history_days(history_days)`.
  - Track `self.history_days`, `self._stored_history_days`, `self._warned_history_days = False`.
  - In `_provisioning_pass`: include `meta.c.history_days` in `version_and_identity`.
  - In `_provision`: insert `history_days=self.history_days` into `vfs_meta`.
  - In `_adopt`: `self._stored_history_days = int(row.history_days)`.
  - In `_first_touch`: if `self._stored_history_days != self.history_days and not self._warned_history_days`, set latch and log warning `_HISTORY_DAYS_MISMATCH` once.
- `DatabaseStorage.__init__(..., history_days: int = 365)` and `set_history_days(self, days: int) -> Outcome`:
  - Validate with `checked_history_days(days)`, update `vfs_meta.history_days` under `write_execution_options`, return `meta_row_missing()` when `updated.rowcount == 0`, update `self._host.history_days = validated` on success.
- Forward literal `history_days: int = 365` in `SQLiteStorage`, `PostgresStorage`, and `InMemoryStorage` (zero adapter imports in `memory.py`; literal numeric default matches `trash_days: int = 90` and `replay_hours: int = 24`).

### 6. Documentation (`documentation/reference/trash-history.md`, `navigation.json`, `results.md`, docstrings)

- **`documentation/reference/trash-history.md`** (Part 9's nine-section shape, lines <= 64 chars in non-`text` fences, zero raw HTML/comments, opening paragraph meta description 21..160 chars or clean opening sentence):
  1. Opening prose: what the trash history is, who can read it (Postgres `SELECT` on all three tables; SQLite file access), and what it keeps (who deleted, restored, replaced by move, destroyed, and expired each file, including paths of destroyed files).
  2. The run: short prose describing one lowercase ASCII run (`alice@example.com`, `bob@example.com`, `agent-7` acting for Alice, `/reports/q3.md`, `/reports/notes.md`, `/reports/draft.md`, delete, restore to another path, replacing move, destroy, expire).
  3. Table sections: `## \`vfs_trash_history\`` (7 columns), `## \`vfs_trash_history_subjects\`` (2 columns), `## \`vfs_trash_history_entries\`` (5 columns), exact order, 4-column Markdown tables (`Column | Type | Null | What it holds`) using Part 9's type words (`id`, `text`, `time`, plus `, key`), lowercase `yes`/`no`, no column lengths in `Type`.
  4. `## Indexes`: 7 rows (`the key` for all three tables + `ix_vfs_trash_history_actor`, `ix_vfs_trash_history_subjects_principal`, `ix_vfs_trash_history_entries_entry`, `ix_vfs_trash_history_entries_path`).
  5. `## How values are stored`: table for `id`, `text`, `time`; ordering by `change_id`; Postgres `search_path` note; `:name` parameter convention note (Part 9 Decision 6); SQLite UTC literal format; Python snippet turning a 26-char ULID into Postgres `'...'::uuid` and SQLite `x'...'` literals (Part 9 Decision 8).
  6. `## Queries` — the 5 exact Part 4 / Part 9 Decision 7 headings (portable SQL, lines <= 64 chars, no `changed_at` or raw `change_id` in SELECT lists, lowercase ASCII literals, deterministic `ORDER BY` tie-breaking):
     - `### Who deleted the file at a path`: `WHERE e.path = '/reports/q3.md' ORDER BY e.change_id;`
     - `### Everything that happened to one file`: `WHERE e.entry_id = :entry_id ORDER BY e.change_id;`
     - `### Every trash change one actor made`: joins `vfs_trash_history` and `vfs_trash_history_entries` (or aggregates per change), `WHERE h.actor = 'alice@example.com' ORDER BY h.change_id, e.path;`
     - `### Every trash change made for one principal`: joins `vfs_trash_history_subjects`, `vfs_trash_history`, and `vfs_trash_history_entries`, `WHERE s.principal_id = 'alice@example.com' ORDER BY h.change_id, e.path;`
     - `### The files of one change`: `WHERE change_id = :change_id ORDER BY path;`
  7. `## What the record does not say`: deleted directory recorded as one `directory` row standing for everything beneath it; replacing `move` records `verb = 'move'`; `expire` rows are the retention pass's; unmount's delete names `actor = 'system'` (until Part 5's `call_id` links to the call log); no-ops, refusals, and resent keyed calls write no row.
  8. `## How long rows are kept, and how they are removed`: kept for `history_days` (365 by default, never shorter than `trash_days`), removed in 5,000-file-row slices by the retention pass (`destroy /.vfs/trash` or `rebuild`), manual SQL erasure order (`vfs_trash_history_entries`, `vfs_trash_history_subjects`, `vfs_trash_history`).
  9. `## The promise`: pre-release schema bump; post-release additive-only column promise.
- **`documentation/navigation.json`**: append `"/reference/trash-history"` to `"Records Read with SQL"` after `"/reference/rights-history"`.
- **`documentation/reference/python-api/results.md:257`**: update `RetentionReport` summary sentence to mention expired trash-history file rows alongside expired deleted roots and orphaned entries.
- **Docstrings** (all complying with `documentation/maintainers/how-we-write-docstrings.md` — no undefined `:term:` markers and no context/spec citations):
  - `src/vfs/storage/protocol.py` (`SupportsMutation`): add Decision 13's two sentences.
  - `src/vfs/storage/backends/database/backend.py` (`DatabaseStorage`, `set_history_days`, `delete`, `restore`, `destroy`), `sqlite.py`, `postgres.py`, `memory.py`, and `src/vfs/base.py` (`delete`, `restore`, `destroy`): state that trash changes are recorded in the mount's trash history and kept for `history_days` (365 by default, at least `trash_days`).

## Test Strategy (Tests First)

Write tests first and observe them fail before implementing `src/` changes:

1. **Schema & model tests (`tests/models/test_rows.py`, `tests/results/test_maintenance.py`)**:
   - Update `TABLE_ATTRS`, `test_one_metadata_owns_the_whole_family`'s literal table-name set (`:206-235`), and `test_the_schema_format_is_38` (37 -> 38); add `trash_history.c.actor`, `trash_history.c.source_identity`, `trash_history_subjects.c.principal_id` to `test_every_identity_column_takes_the_one_principal_id_length`.
   - Add `test_the_trash_history_tables_key_their_changes_and_index_all_four_lookups` pinning every column name, order, type, length, nullability, PK, all four indexes, zero FKs, and Postgres + SQLite DDL compilation.
   - Add `vfs_meta.history_days` default (`365`) and `ck_vfs_meta_history_days_non_negative` check tests.
   - Update `tests/results/test_maintenance.py` and `tests/storage/database/test_replays.py` for `RetentionReport.history_removed`.

2. **Cross-engine storage contract tests (`tests/support/storage_contract.py` — run across Memory, SQLite, Postgres 19 `asyncpg`, and Postgres 19 `psycopg`)**:
   - Every test that reads history tables directly guards `if not isinstance(storage, DatabaseStorage): pytest.skip(...)` and calls `await storage.first_touch()` before inspecting tables directly.
   - `test_each_trash_change_writes_its_caller_once_and_a_row_for_each_file` (all 5 rows of Decision 5's table: `delete`, replacing `move`, `restore`, `destroy`, `expire`, checking every column of all 3 tables including `changed_at == deleted_at` on `delete` and `move` and strictly increasing `change_id` order).
   - `test_a_deleted_directory_is_one_file_row` (single directory delete + batch naming directory and a child beneath it).
   - `test_a_move_that_replaces_a_live_file_records_the_file_it_replaced` (single and multi-pair replacing move -> 1 change row, N file rows with replaced `entry_id`s and paths; non-replacing move writes 0 rows).
   - `test_a_restore_to_another_path_records_both_paths` (in-place restore -> `to_path is None`; explicit `to` equal to original path -> `to_path is None`; moved restore -> `path` is old path, `to_path` is new path; `parents=True` minted parents get no file rows; restoring a member inside a deleted directory records the member; restoring a deleted directory records 1 `directory` row).
   - `test_a_destroy_leaves_its_row_after_the_file_is_gone` (after `destroy`, `vfs_entries` holds no row, while `delete` and `destroy` file rows remain queryable by `path`; destroying a deleted directory writes 1 row for the root only).
   - `test_a_call_that_changes_nothing_writes_no_history` (refused delete, resent keyed delete, resent keyed restore, `destroy /.vfs/trash` with nothing expired, orphan-only retention pass, plain write/edit/overwrite, non-replacing move, replacing copy).
   - `test_the_history_names_who_made_the_change` (service actor acting for 2 subjects with `source_identity`, `edge` token, `Authority.anonymous()`, `Authority.system()` writing 0 subjects, and `AsyncVirtualFileSystem.remove_mount` mounting an isolated child `InMemoryStorage()` at `/sub` on `AsyncVirtualFileSystem(storage=storage)` — closing only the child storage, never the fixture's `storage` — and asserting the mount-point delete names `actor = 'system'` with 0 subjects).
   - `test_the_retention_pass_records_every_root_it_destroys` (3 expired roots destroyed by a named caller -> `expire` row naming all 3 roots and caller + subjects; `rebuild()` -> `expire` row naming `system` with 0 subjects).
   - `test_the_trash_history_reference_queries_run` (parses all 5 SQL fences from `documentation/reference/trash-history.md`, binds `:entry_id` and `:change_id` via `text(sql).bindparams(bindparam(name, type_=ULIDKey()))`, runs `SET LOCAL search_path TO "<schema>"` on Postgres legs, runs every query on Memory/SQLite/PG19 `asyncpg`/PG19 `psycopg`, asserts exact columns and deterministically ordered rows with no `changed_at` or raw ULID columns, and executes the Python ULID conversion fence).

3. **Atomicity & transaction cohesion (`tests/storage/database/test_commits.py` — SQLite + `DRIVER_LEGS` Postgres 19 `asyncpg` & `psycopg`)**:
   - `test_a_trash_change_and_its_history_commit_together`: runs all five verbs (`delete`, replacing `move`, `restore`, `destroy`, and `expire` via `destroy(TRASH_ROOT)` under open posture) under a multi-subject named authority (`pair` with 2 subjects) so `vfs_trash_history_subjects` is always non-empty and `asyncpg` raw `COPY` rollback is non-vacuously verified. Asserts `mutate:before-commit` leaves neither the entry change nor any row in the 3 history tables, and `mutate:after-commit` leaves both the entry change and all 3 history tables committed.

4. **History slicing, window floor, & 100%-coverage unit pins (`tests/storage/database/test_slices.py`)**:
   - `test_old_history_is_removed_in_slices_of_a_fixed_size` — parametrized over `[pytest.param(None, id="sqlite"), *DRIVER_LEGS]`: seeds 12,000 file rows older than cutoff across 3 changes of 1, 100, and 11,899 files (with multi-subject rows) plus a young change; runs retention slices and asserts: exactly 3 history slices remove `[5000, 5000, 2000]` file rows oldest first, `history_removed == 12_000`, after EVERY individual slice zero change or subject rows remain without file rows, each slice statement carries at most 3 binds, and the young change + its subjects + its file row remain intact. Also exercises exact-5,000 and split-boundary (`next_cid != last_cid`) transitions.
   - `test_history_is_kept_while_the_trash_window_runs` — parametrized over `[pytest.param(None, id="sqlite"), *DRIVER_LEGS]`: sets `history_days < trash_days` (e.g. `history_days=1, trash_days=30`), deletes a file, ages both the tombstone and its history row by 5 days (`> history_days`, `< trash_days`), runs retention pass, and asserts both the trashed file and its delete history row are kept; then ages past 30 days and asserts both expire cleanly. Also verifies `rebuild()` reports `RetentionReport.history_removed` and retry inside commit does not double-count `history_removed`.
   - Direct unit tests for 100% statement coverage of `trash_history.py` and `retention.py`: `trash_history.record` with empty `files=[]`, `remove_expired(..., limit=0)` raising `ValueError`, `reclaim_history` gate refusal, `reclaim_history` `open_only=True` posture refusal, `reclaim_history` with direct `datetime` cutoff, and `_stored_history_cutoff` when `vfs_meta` has no row.

5. **Scale & statement count (`tests/storage/database/test_bulk.py`)**:
   - `test_a_ten_thousand_file_delete_adds_a_counted_number_of_statements` (`@pytest.mark.slow`): writes 10,000 files, settles statistics (`await storage._host.settle_statistics()`), deletes all 10,000 individual file paths (`paths=[...]`, NOT a single parent directory) in one call under a named caller on SQLite; filters statistics statements and counts inserts into `vfs_trash_history` (1), `vfs_trash_history_subjects` (1), and `vfs_trash_history_entries` (2 pages at SQLite's 32,700 parameter budget / 5 columns = 6,540 rows per page -> `ceil(10_000 / 6_540) == 2`).

6. **Index plan verification (`tests/storage/database/test_schemas.py`, SQLite only)**:
   - `test_each_history_lookup_reads_its_index`: seeds history rows (including multi-subject rows and aged rows exercising both `len(peek) == 2` and `len(peek) < 2`), settles statistics, and runs `EXPLAIN QUERY PLAN` on all four Decision 4 lookups (by `actor`, by `principal_id`, by `entry_id`, by `path` equality and prefix range) PLUS `remove_expired`'s `LIMIT 1` guard, `peek_stmt`, and all three `DELETE` statements (`entries`, `subjects`, `history`), asserting each names its exact index/PK with zero table `SCAN` and zero `USE TEMP B-TREE`.

7. **Format & `history_days` lifecycle (`tests/storage/database/test_engine.py`)**:
   - Update `test_a_mount_of_the_earlier_format_is_refused` to test format 37 refused by 38.
   - Add `test_history_days_is_seeded_and_changed_as_trash_days_is`: verifies default 365, constructor override on `DatabaseStorage` / `SQLiteStorage` / `PostgresStorage` / `InMemoryStorage`, `int` subclass normalization, validation (`bool`, negative, `> SQL_INT_MAX`, non-int), mismatch warning emitted at most once across close/revive, `set_history_days()` updating `vfs_meta` without spurious warning on revive, and missing `vfs_meta` row returning non-retryable `ErrorKind.unavailable`.

8. **Existing test updates**:
   - `tests/support/cursor_contract.py:154` (`SCHEMA_FORMAT_VERSION == 38`).
   - `tests/storage/database/test_versions.py:303` (`SCHEMA_FORMAT_VERSION == 38`).
   - `tests/storage/database/test_sqlite_vec.py:187` (include `history_days` in raw `vfs_meta` insert).
   - `tests/storage/database/test_trash.py`:
     - `:1279` (`test_the_trash_cycle_issues_a_pinned_statement_count`): `(17, 10, 17, 10, 10, 14, 19)` -> `(17, 13, 17, 13, 13, 14, 19)`.
     - `:1328` (`test_a_cascade_checks_beneath_its_directories_in_one_statement_per_arm_chunk`): exclude `vfs_trash_history` inserts in the cascade arm-chunk spy (or add the explicit `vfs_trash_history_entries` page difference term).
     - `:1825` (`test_a_required_vid_adds_no_statement`): `[("file", 4), ("cascade", 6), ("empty-without-cascade", 6)]` -> `[("file", 6), ("cascade", 8), ("empty-without-cascade", 8)]`.
     - `:1910` (`test_a_restore_that_requires_a_vid_adds_no_statement`): `6` -> `8`.
     - `:1991` (`test_the_heads_read_and_the_purge_share_one_cutoff`): `calls == [30]` -> `calls == [30, 365]`.
     - `:2212-2213` (`test_a_pass_opens_one_transaction_per_slice`): `len(slices) == 7` and `[len(tx) for tx in slices[3:]] == [2, 2, 2, 3]`.
     - `:2255` (`test_every_statement_of_a_pass_stays_within_one_budget`): accept history-phase `LIMIT 1` / `LIMIT 2` beside `budget + 1`.
     - `:2294` (`test_a_root_set_larger_than_the_budget_is_destroyed_in_one_slice`): `len(slices) == 5`.
     - `:2377-2459` (`test_no_statement_the_pass_adds_scans_a_table_on_sqlite`): include `vfs_trash_history*` statements in `is_added` and seed aged history rows (under `history_days=0` or explicit old rows) so `peek_stmt` and `DELETE` plans are verified too.
     - `:2662` (`fail_retention`): keep `RetentionOutcome` compatible (`history_removed=0`).
     - `:3732` (`test_a_missing_metadata_row_is_one_refusal_that_no_retry_can_clear`): add `"set_history_days": await storage.set_history_days(15)` alongside `set_trash_days`.

## Verification Plan

1. `uv run --no-sync ruff check src/ tests/`, `uv run --no-sync ruff format --check src/ tests/`, `uv run --no-sync ty check src/ tests/`, `scripts/docs.sh export`, and note on `scripts/docs.sh check` (local Bun 1.2.14 rejects `docs-app/bun.lock` `lockfileVersion: 2`; full SvelteKit build runs in CI's `Docs site` workflow, while `tests/scripts/test_docs_site.py` and `tests/scripts/test_docs_export.py` verify Markdown/width/API export locally).
2. Targeted unit, conformance (Memory/SQLite), docs, lint, and coverage checks (without Postgres env vars, measuring `--cov` across `trash_history.py` = 100.00% and 100% of changed lines in `rows.py`, `trash.py`, `topology.py`, `retention.py`, `engine.py`, `backend.py`, `sqlite.py`, `postgres.py`, `memory.py`, `maintenance.py`, `base.py`, `protocol.py`):
   - `tests/models/test_rows.py`, `tests/results/test_maintenance.py`, `tests/storage/database/test_engine.py`, `tests/storage/database/test_trash.py`, `tests/storage/database/test_topology.py`, `tests/storage/database/test_atomicity.py`, `tests/storage/database/test_statistics.py`, `tests/storage/database/test_slices.py`, `tests/storage/database/test_bulk.py`, `tests/storage/database/test_schemas.py`, `tests/storage/database/test_commits.py`, `tests/storage/database/test_replays.py`, `tests/storage/database/test_versions.py`, `tests/storage/database/test_sqlite_vec.py`, `tests/storage/database/test_coherence.py`, `tests/storage/test_conformance.py` (targeted Memory/SQLite), `tests/scripts/test_docs_site.py`, `tests/scripts/test_docs_export.py`, `tests/lint/`.
3. Cross-engine live PostgreSQL 19 (`asyncpg` and `psycopg`) + SQLite + Memory checks (without `--cov`):
   - `tests/storage/test_conformance.py -n 0 -k "trash_change or deleted_directory_is_one or replaces_a_live_file or restore_to_another_path or leaves_its_row_after or changes_nothing_writes_no_history or history_names_who or retention_pass_records or trash_history_reference_queries or replacing_move or schema_format"`
   - `tests/storage/database/test_commits.py -n 0 -k "trash_change_and_its_history"`
   - `tests/storage/database/test_slices.py -n 0 -k "history"`
   - `tests/storage/database/test_trash.py -n 0 -k "test_a_missing_metadata_row_is_one_refusal_that_no_retry_can_clear"`
4. Run the `@pytest.mark.slow` tests explicitly (`tests/storage/database/test_bulk.py -k "ten_thousand_file_delete"` and `tests/storage/database/test_trash.py -k "test_a_cascade_checks_beneath_its_directories_in_one_statement_per_arm_chunk"`).
