# Plan for Part 8: Call-Log Lifetime, `destroy` Removal, and the `log=False` Off Switch

Implementation plan for [Part 8 of Spec 2](../part-8-a-calls-row-is-kept-a-year-and-removed-by-destroy-and-a-host-may-keep-no-log.md) on branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name` (base commit `afe9a0f4`), revised after [the Part 8 plan review](../plan-reviews/part-8-plan-review.md).

## Summary of Changes

Part 8 completes the operational lifecycle of the call log introduced in Parts 5–7:

1. **Constructor switches (`log`, `log_text`, `log_lifetime`):** Add `log: bool = True` and `log_lifetime: timedelta | None = LOG_LIFETIME` (default `timedelta(days=365)`) beside `log_text: bool = True` in exact parameter order `(log, log_text, log_lifetime)` on `AsyncVirtualFileSystem`, `VirtualFileSystem`, and `CallLog`.
2. **Always-on call ids with `log=False`:** When `log=False`, the log registers no behind kind and no destroyers, allocates no writer account, writes no rows, and never opens the kernel store engine on the log's account, while the call wrapper still reads the store clock, mints a ULID `call_id`, and binds `current_call()` via `call_scope` so `vfs_versions`, `vfs_trash_history`, and `vfs_rights_history` still record `call_id`.
3. **In-memory log and warning text:** The log already follows the kernel store wherever it lives (including an in-memory root's private SQLite database, because Part 5 placed no `store.durable` gate on `CallLog`). Update `_IN_MEMORY_WARNING` in `src/vfs/kernel_store/store.py` to `"keeps its sessions, jobs and call log in memory"`.
4. **Two bounded destroyers (`calls` then `call_writers`):** Register `calls` (4-statement two-sided key-range chunk of `DESTROY_CHUNK = 5_000` calls with their subjects, `<= 3` binds per statement on both SQLite and Postgres) followed by `call_writers` (guarded by a 1-row `vfs_calls_pkey` existence probe so a concurrent Postgres `destroy()` pass never deletes writers or losses while another pass still holds expired calls, then deleting `vfs_call_losses` and unreferenced stale `vfs_call_writers` via `store.delete_where`) in `src/vfs/kernel_store/calls.py`, registered by `CallLog` whenever `log=True` and `log_lifetime is not None`.
5. **Documentation:** Update `AsyncVirtualFileSystem`, `VirtualFileSystem`, and `AsyncVirtualFileSystem.destroy` docstrings and `documentation/how-to/take-vfs-to-production.md`.

## Layering and Ownership Decisions

- **`src/vfs/call_log.py` is in `SQLALCHEMY_FREE`** (`tests/lint/test_code_shape.py`). All SQL statements for the two destroyers belong in **`src/vfs/kernel_store/calls.py`** (unit `vfs.kernel_store`, rung 13, already owning `write_calls`, `calls_kind`, and `storable`), which imports `floor_ulid` downward from `vfs.call_ids` (rung 1) and `Destroyer` from `vfs.kernel_store.destroy`.
- **`src/vfs/call_log.py`** (rung 15) owns `LOG_LIFETIME`, `validate_log_options`, `CallLog`'s enabled/disabled coordination, `begin_id_only()`, and destroyer registration via `store.register_destroyer("calls", ...)` and `store.register_destroyer("call_writers", ...)`.
- **`src/vfs/call_ids.py`** (rung 1) already defines `floor_ulid(instant)` and requires no modification.
- **No ladder or allowlist changes** are needed. `src/vfs/kernel_store/__init__.py` exports `calls_destroyer` and `call_writers_destroyer` alongside `calls_kind` and `expiry_destroyer`.
- **Code-shape hygiene:** Keep `src/vfs/kernel_store/calls.py` free of the word `sweep` (any case) and free of clock reads (`datetime.now`, `time`, `monotonic`); keep all `src/vfs/` comments and docstrings free of `monotonic` and internal `spec`/`ADR`/`story`/`decision`/`part` citations.

## Detailed File-by-File Plan

### 1. `src/vfs/kernel_store/calls.py` and `src/vfs/kernel_store/__init__.py`

Add two destroyer factories and one shared UTC cutoff helper in `src/vfs/kernel_store/calls.py`:

- **`_cutoff_and_floor(now: datetime, lifetime: timedelta) -> tuple[datetime, str] | None`**:
  - Normalizes `now` to UTC first (`utc = now.astimezone(UTC) if now.tzinfo is not None else now.replace(tzinfo=UTC)`) so SQLite's `DateTime(timezone=True)` (which strips non-UTC offsets without converting) and `floor_ulid` (which converts via `astimezone(UTC)`) always compare the same UTC instant.
  - Computes `cutoff = utc - lifetime`. Catches `OverflowError` (when `lifetime` exceeds the representable past before `datetime.min`) and returns `None`, so overly large lifetimes expire nothing rather than raising.
  - Returns `(cutoff, floor_ulid(cutoff))`.
  - When `cutoff <= datetime(1970, 1, 1, tzinfo=UTC)`, `floor_ulid(cutoff)` returns the all-zero ULID (`"00000000000000000000000000"`). No valid call or writer id sorts strictly below all-zero bytes, so `call_id < floor` and `writer < floor` match zero rows cleanly.

- **`calls_destroyer(lifetime: timedelta) -> Destroyer`**:
  - Signature: `async def destroy(store: KernelStore, transaction: Transaction, now: datetime, limit: int) -> int`.
  - Computes `bounds = _cutoff_and_floor(now, lifetime)`. If `bounds is None`, returns `0`.
  - Unpacks `_cutoff, floor = bounds`, `calls = store.tables.calls`, `subjects = store.tables.call_subjects`.
  - **Statement 1 (3 binds on SQLite via `LIMIT ? OFFSET ?`; 2 binds on Postgres):**
    ```python
    oldest = (
        await transaction.execute(
            select(calls.c.call_id)
            .where(calls.c.call_id < floor)
            .order_by(calls.c.call_id)
            .limit(1)
        )
    ).scalar_one_or_none()
    if oldest is None:
        return 0
    ```
    When no standing call id is below `floor`, the chunk returns `0` in one indexed lookup without executing any `DELETE`.
  - **Statement 2 (3 binds on both SQLite and Postgres):**
    ```python
    last = (
        await transaction.execute(
            select(calls.c.call_id)
            .where(calls.c.call_id < floor)
            .order_by(calls.c.call_id)
            .limit(1)
            .offset(limit - 1)
        )
    ).scalar_one_or_none()
    ```
    Binds `floor`, `1`, and `limit - 1` (at most 3 binds on both engines) and plans as a forward `Index Only Scan` on `vfs_calls_pkey`.
  - **Statements 3 and 4 (2 binds each on both engines):**
    - When `last is None` (fewer than `limit` expired calls remain):
      - `subject_range = and_(subjects.c.call_id >= oldest, subjects.c.call_id < floor)`
      - `call_range = and_(calls.c.call_id >= oldest, calls.c.call_id < floor)`
    - Otherwise:
      - `subject_range = and_(subjects.c.call_id >= oldest, subjects.c.call_id <= last)`
      - `call_range = and_(calls.c.call_id >= oldest, calls.c.call_id <= last)`
    - Executes `delete(subjects).where(subject_range)`.
    - Executes `delete(calls).where(call_range).execution_options(preserve_rowcount=True)` and returns `(await transaction.execute(deleted)).rowcount  # ty: ignore[unresolved-attribute]` (matching `src/vfs/kernel_store/store.py:366, 408`).
    - Both deletes use a two-sided key range `[oldest, last]` or `[oldest, floor)` so Postgres chooses an `Index Scan` on both primary keys even when table statistics are stale after deleting 40%+ of the table.
    - Both deletes commit in the same transaction so no reader ever observes a call without its subjects or a subject without its call between chunks.

- **`call_writers_destroyer(lifetime: timedelta) -> Destroyer`**:
  - Signature: `async def destroy(store: KernelStore, transaction: Transaction, now: datetime, limit: int) -> int`.
  - Computes `bounds = _cutoff_and_floor(now, lifetime)`. If `bounds is None`, returns `0`.
  - Unpacks `cutoff, floor = bounds`, `calls = store.tables.calls`, `losses = store.tables.call_losses`, `writers = store.tables.call_writers`.
  - **Concurrent-pass safety probe (Decision 7 invariant):** Under concurrent Postgres `destroy()` passes over >5,000 expired calls, a second pass that loses chunk 1 of `calls` (`rowcount == 0`) exits `calls` in `destroy_pass` and enters `call_writers_destroyer` while the first pass is still deleting chunks 2+. Before deleting any loss or writer row, run a 1-row `Index Only Scan` probe on `vfs_calls_pkey`:
    ```python
    has_expired_calls = (
        await transaction.execute(select(calls.c.call_id).where(calls.c.call_id < floor).limit(1))
    ).scalar_one_or_none()
    if has_expired_calls is not None:
        return 0
    ```
    In a normal single pass, `calls_destroyer` has already drained all `call_id < floor` so `has_expired_calls` is `None`. Under concurrent passes, Pass 2 returns `0` cleanly without removing writer or loss rows belonging to calls Pass 1 has not yet deleted.
  - **Step 1 (`vfs_call_losses`):**
    ```python
    removed = await store.delete_where(
        transaction,
        losses,
        key=(losses.c.writer, losses.c.episode),
        where=and_(losses.c.writer < floor, losses.c.last_started_at < cutoff),
        limit=limit,
        order_by=losses.c.writer,
    )
    if removed >= limit:
        return removed
    ```
  - **Step 2 (`vfs_call_writers`):**
    ```python
    stale_writer = and_(
        writers.c.writer < floor,
        or_(
            and_(writers.c.ended_at.is_not(None), writers.c.ended_at < cutoff),
            and_(writers.c.ended_at.is_(None), writers.c.written_at < cutoff),
        ),
        ~exists().where(losses.c.writer == writers.c.writer),
    )
    removed += await store.delete_where(
        transaction,
        writers,
        key=writers.c.writer,
        where=stale_writer,
        limit=limit - removed,
        order_by=writers.c.writer,
    )
    return removed
    ```
  - Export `calls_destroyer` and `call_writers_destroyer` in `src/vfs/kernel_store/__init__.py`.

### 2. `src/vfs/call_log.py`

- Add module constant:
  ```python
  LOG_LIFETIME: Final = timedelta(days=365)
  """Default minimum lifetime of call-log rows before ``destroy`` removes them."""
  ```
- Add validation helper `validate_log_options(*, log: object, log_text: object, log_lifetime: object) -> tuple[bool, bool, timedelta | None]`:
  - Applies a uniform unconditional constructor type gate across all three options (matching `context/standards/how-we-code.md:24` and `src/vfs/base.py:314-315`):
    - `if not isinstance(log, bool): raise TypeError(f"log must be a bool, got {type(log).__name__}")`
    - `if not isinstance(log_text, bool): raise TypeError(f"log_text must be a bool, got {type(log_text).__name__}")`
    - If `log_lifetime is not None`:
      - `if not isinstance(log_lifetime, timedelta): raise TypeError(f"log_lifetime must be a timedelta or None, got {type(log_lifetime).__name__}")`
      - `if log_lifetime <= timedelta(0): raise ValueError(f"log_lifetime must be greater than zero, got {log_lifetime!r}")`
  - Returns `(log, log_text if log else False, log_lifetime)`. When `log=False`, both lawful boolean values (`log_text=True`, the default, and `log_text=False`) are accepted with no conflict error and ignored (zero rows, zero text work), while non-`bool` types fail fast at construction rather than lurking until `log=True` is later enabled.
- Update `CallLog.__init__(self, store: KernelStore, *, log: bool = True, log_text: bool = True, log_lifetime: timedelta | None = LOG_LIFETIME) -> None`:
  - Calls `validated_log, validated_text, validated_lifetime = validate_log_options(log=log, log_text=log_text, log_lifetime=log_lifetime)`.
  - Sets `self._store = store`, `self._enabled = validated_log`, `self._log_text = validated_text`, `self._lifetime = validated_lifetime`, `self._warned_failure = False`.
  - When `validated_log` is `False`:
    - `self._account: CallAccount | None = None`
    - `self._kind: BehindKind | None = None`
    - Registers nothing with `store` (no `register_behind`, no `register_destroyer`, no `_LIVE_LOGS` entry).
  - When `validated_log` is `True`:
    - Builds `self._account = CallAccount(safe_now=self._safe_now)` and `self._kind = calls_kind(self._account)`.
    - Calls `self._store.register_behind(self._kind)`.
    - If `validated_lifetime is not None`:
      - `self._store.register_destroyer("calls", calls_destroyer(validated_lifetime))`
      - `self._store.register_destroyer("call_writers", call_writers_destroyer(validated_lifetime))`
    - Registers `self` in `_LIVE_LOGS`.
- Properties on `CallLog`:
  - `enabled -> bool`: returns `self._enabled`.
  - `failed -> int`: returns `0 if self._account is None else self._account.failed`.
  - `waiting_count -> int`: returns `0 if self._account is None else self._account.waiting_count`.
  - `is_closed -> bool`: returns `self._store.is_closing or (self._account is not None and self._account.is_closing)`.
  - `writer -> str`: raises `RuntimeError("call log is disabled")` when `self._account is None`, else `self._account.writer`.
- Add `CallLog.begin_id_only(self, kernel: object) -> Call`:
  - Reads the store's clock once via `self._safe_now()` (pure Python, never opens the kernel store engine).
  - Mints `call_id = ulid_at(started_at)`.
  - Reads `current_call()` once to preserve `parent_call_id` for same-kernel nested calls (`cli`, `remove_mount`).
  - Returns `Call(call_id=call_id, parent_call_id=parent_call_id, kernel=kernel)`.
  - Reads no arguments, wraps no iterators, starts no stopwatch, touches no account, and buffers no row.
- Update `_wrap_method`:
  ```python
  if not self._mounts or call_log.is_closed:
      return await method(self, *args, **kwargs)
  if not call_log.enabled:
      call = call_log.begin_id_only(self)
      with call_scope(call):
          return await method(self, *args, **kwargs)
  ```
- Narrow `self._account` and `self._kind` with `assert self._account is not None` / `assert self._kind is not None` inside `begin`, `finish`, and `_after_fork` (only reachable when `enabled` is `True`).
- Verify `started_at` clamping invariant: `CallLog.begin` already calls `started_at = self._account.stamp_start(self._safe_now())` before `call_id = ulid_at(started_at)`, keeping `call_id`'s millisecond timestamp equal to the stored `started_at` even when the store clock steps backwards.

### 3. `src/vfs/kernel_store/store.py`

- Update `_IN_MEMORY_WARNING` (line 131):
  ```python
  _IN_MEMORY_WARNING: Final = (
      "this file system keeps its sessions, jobs and call log in memory, because its root storage names no database "
      "for them; they end with this process and no other process sees them. A mount beneath the root is a database: "
      "make the root storage a database to keep them there."
  )
  ```
- No other change to `store.py`: `destroy_expired()`, `delete_where()`, and `register_destroyer()` are used as written. When `log=False` (and no other destroyer is registered), `self._destroyers` is empty so `destroy_expired()` returns `0` immediately without opening the store's engine.

### 4. `src/vfs/base.py` and `src/vfs/sync.py`

- **`AsyncVirtualFileSystem.__init__`** and **`VirtualFileSystem.__init__`**:
  - Add keyword-only parameters in exact twin-parity order:
    ```python
    log: bool = True,
    log_text: bool = True,
    log_lifetime: timedelta | None = LOG_LIFETIME,
    ```
    with identical annotation strings (`"timedelta | None"` under `from __future__ import annotations`) and default object (`LOG_LIFETIME`) so `tests/test_sync.py::_assert_twins` passes.
  - Validate via `validate_log_options(log=log, log_text=log_text, log_lifetime=log_lifetime)` at the top of `AsyncVirtualFileSystem.__init__` before constructing any storage or mount.
  - Forward `log=log, log_text=log_text, log_lifetime=log_lifetime` from `VirtualFileSystem.__init__` to `AsyncVirtualFileSystem.__init__`, and from `AsyncVirtualFileSystem.__init__` to `CallLog(self._kernel_store, log=log, log_text=log_text, log_lifetime=log_lifetime)`.
- **Docstrings (strictly obeying `documentation/maintainers/how-we-write-docstrings.md` Rule 10 — no dashes, no semicolons, and no colons separating two clauses):**
  - `AsyncVirtualFileSystem`: document `log`, `log_text`, and `log_lifetime`. State that only `destroy` of the root's trash removes expired call-log rows, so `log_lifetime` is a floor and a host that never calls `destroy` keeps every row. State that a root in memory keeps its call log in memory, where it grows until `destroy` is called, and name the three ways out (a root on a database, `log=False`, or a short `log_lifetime` with `destroy` called on a schedule). State that `log_lifetime` does not change any mount's `history_days`, and a host that shortens one sets the other with `set_history_days`. Document `TypeError` for non-`bool` `log` or `log_text` and non-`timedelta` `log_lifetime`, and `ValueError` for `log_lifetime` not above zero.
  - `VirtualFileSystem`: document `log`, `log_text`, and `log_lifetime` concisely beside `AsyncVirtualFileSystem`, including the floor lifetime removed only by `destroy` of the root's trash, in-memory growth on a memory root with the three ways out, and setting a mount's `history_days` separately with `set_history_days`.
  - `AsyncVirtualFileSystem.destroy`: update the kernel-records paragraph to list call-log rows past `log_lifetime` alongside jobs past `job_lifetime` and sessions past `session_lifetime`.

### 5. `documentation/how-to/take-vfs-to-production.md`

Update the production guide to satisfy all Part 8 documentation requirements (keeping every non-`text` code fence line `<= 64` characters):

- Update the opening paragraph (line 5) to name the call log as a built kernel record alongside planned sessions and jobs.
- Update Step 2 and Step 5 to include `vfs_call` alongside `vfs_kernel_`, `vfs_session`, and `vfs_job`, and note that a call log read with SQL needs a root on a database.
- Update Step 6 ("Call Destroy on a Schedule") to:
  - Name call-log rows past `log_lifetime` (1 year by default) among the expired records `destroy()` removes.
  - Advise calling `destroy()` once a day as the system actor, beside `rebuild` (noting that `rebuild` empties a mount's trash and trash history without touching the call log).
  - State that `log_lifetime` does not change any mount's `history_days`, so hosts should set `log_lifetime` and each mount's `history_days` (via `set_history_days`) together.

### 6. Existing Tests Adjusted for `CallLog._account` / `_kind` Narrowing (H1)

Because `CallLog._account` becomes `CallAccount | None` and `CallLog._kind` becomes `BehindKind | None`, update direct internal-attribute accesses in:
- `tests/test_call_log_losses.py` (narrowing via one local helper `_account_and_kind(fs)` asserting both non-`None`)
- `tests/test_call_log_text.py` (narrowing via one local helper `_account_and_kind(fs)` asserting both non-`None`)

so `uv run --no-sync ty check src/ tests/` remains at zero errors with zero behavioral change to those tests.

### 7. New Tests (TDD — Written First, Verified Red, Then Green)

#### `tests/test_call_log_lifetime.py` (all 22 spec-named tests)

Defines a local `place` fixture (mirroring `tests/test_call_log_text.py`) over `BOTH_ENGINES` (SQLite file + live PostgreSQL 19 `asyncpg` and `psycopg`) and `SERVER_ENGINES = [ON_POSTGRES, ON_POSTGRES_PSYCOPG]`, using `SteppedClock` throughout (never asserting on wall-clock time):

1. `test_log_false_writes_no_row_and_opens_no_store` (`BOTH_ENGINES`):
   - Attaches a SQLAlchemy `Pool` `"connect"` listener (never calling `Connections(store)`, which instantiates `_core`).
   - Seeds an expired call row with a prior `log=True` kernel, closes it, then opens `AsyncVirtualFileSystem(..., log=False)` on the same place: runs `write`, `read`, `cli`, and `destroy(authority=SYSTEM)`.
   - Verifies `fs._kernel_store._core is None`, zero kernel-store connections opened, the prior expired row is untouched (Decision 1), no new rows are written to any of the four call tables, and `fs._call_log.enabled is False`, `failed == 0`, `waiting_count == 0`, and accessing `fs._call_log.writer` raises `RuntimeError`.
   - Also opens a fresh empty place with `log=False` (on both `AsyncVirtualFileSystem` and `VirtualFileSystem`), runs `write`, `read`, `cli`, and `destroy`, and confirms zero kernel tables are created and `_core is None`.
2. `test_log_false_still_names_the_call_on_every_change` (`BOTH_ENGINES`): with `log=False`, runs a single `write`, a 100-entry batch `write`, a `delete`, and a `grant`; asserts non-null `call_id` on `vfs_versions`, `vfs_trash_history`, and `vfs_rights_history`; asserts all 100 version rows of the batch carry the exact same `call_id`, distinct calls carry distinct ids, and `current_call()` / `current_call_id()` answer inside a policy/call (including nested `cli` `parent_call_id`) and return `None` outside; also verifies `VirtualFileSystem(log=False)` stamps `call_id` on `vfs_versions`.
3. `test_log_false_ignores_log_text_and_still_checks_the_lifetime` (`BOTH_ENGINES`): `log=False` accepts both `log_text=True` and `log_text=False`, writes no rows, opens no store, and still rejects `log_lifetime=timedelta(0)`, negative `timedelta`, invalid `log_lifetime` types (`TypeError`), and non-`bool` `log_text` (`TypeError`) on both `AsyncVirtualFileSystem` and `VirtualFileSystem`.
4. `test_a_root_in_memory_keeps_its_log_in_memory`: calls through an in-memory root flush rows to the private in-memory SQLite store readable via `fs._kernel_store.query(...)`, and `destroy()` removes expired rows in memory too.
5. `test_a_database_beneath_a_memory_root_is_warned_of_once_at_the_first_call` (`BOTH_ENGINES`): sets `caplog` on `vfs.kernel_store` BEFORE `add_mount(db, "/data")` (since `add_mount` is itself a logged call), drains, asserts exactly 1 `WARNING` containing `"keeps its sessions, jobs and call log in memory"`, runs further calls + `drain()` and asserts 0 new warnings; verifies a wholly in-memory file system emits 0 warnings.
6. `test_a_lifetime_not_above_zero_is_refused`: `timedelta(0)`, `timedelta(microseconds=-1)`, `timedelta(days=-1)` raise `ValueError`; non-`timedelta` (`365`, `"1d"`, `True`) raises `TypeError`; non-`bool` `log` (`1`, `"yes"`) raises `TypeError` on both `AsyncVirtualFileSystem` and `VirtualFileSystem`.
7. `test_no_lifetime_registers_no_destroyer` (`BOTH_ENGINES`): `log_lifetime=None` registers zero destroyers (`fs._kernel_store._destroyers == {}`), logs calls normally, and stepping the clock 10 years forward and calling `destroy()` keeps every call, subject, writer, and loss row.
8. `test_a_calls_id_holds_its_started_at_to_the_millisecond` (`BOTH_ENGINES`): runs calls with sub-millisecond timestamps, drains to populate `_last_complete_through`, steps the clock backwards by 60 seconds, runs additional calls, drains, and asserts for every row that `int.from_bytes(ULID.from_str(call_id).bytes[:6], "big") == _epoch_ms(started_at)` AND that post-step rows were clamped to `complete_through` (strictly above the backwards clock).
9. `test_destroy_of_the_roots_trash_removes_calls_past_the_lifetime_with_their_subjects` (`BOTH_ENGINES`, plus sync `VirtualFileSystem` check): seeds calls (including multi-subject calls) before and after cutoff; `destroy()` removes all expired calls and their subject rows while leaving unexpired calls and their subject rows intact.
10. `test_a_call_inside_the_lifetime_is_kept` (`BOTH_ENGINES`): checks exact cutoff boundary (`started_at == cutoff` is kept; `started_at == cutoff - timedelta(milliseconds=1)` is removed; `started_at > cutoff` is kept), non-UTC aware `now` consistency in `_cutoff_and_floor`, and huge `timedelta.max` underflowing `datetime.min` (expires nothing without error).
11. `test_a_chunk_is_four_statements_and_removes_at_most_its_limit` (`@pytest.mark.slow`, `BOTH_ENGINES`): confirms `fs`'s writer row first via one drained call, bulk-seeds 12,000 expired calls (with 3 subjects on a subset so total subject rows > 12,000) plus 10 known fresh calls, wraps `store._destroyers["calls"]` to slice `statements_of(store)` strictly per `calls` chunk (isolating `calls` from `call_writers`'s 4–5 bind `delete_where` and from `destroy`'s own post-call flush), runs `destroy(authority=SYSTEM)`, and asserts:
    - chunk return counts are `[5000, 5000, 2000, 0]`;
    - each removing `calls` chunk sends exactly 4 SQL statements (`SELECT`, `SELECT`, `DELETE`, `DELETE`), each with `binds <= 3`;
    - the terminating check sends 1 `SELECT` with `binds <= 3`;
    - after `drain()`, all 10 known fresh call ids and their subjects remain and zero of the 12,000 expired call ids remain.
12. `test_no_subject_row_stands_without_its_call_between_two_chunks` (`@pytest.mark.slow`, `BOTH_ENGINES`): confirms writer row first, seeds 6,000 expired calls (each with 2 subjects) plus fresh calls; wraps `store._writer.let_one_flush` (which runs strictly *after* chunk 1 commits and *before* chunk 2 begins) to query `vfs_calls` and `vfs_call_subjects` via `store.query(...)` and assert zero orphan subjects (`call_id` not in `vfs_calls`) and zero subjectless multi-subject calls at every inter-chunk boundary and after completion.
13. `test_a_pass_removes_what_had_expired_when_it_began` (`BOTH_ENGINES`): confirms writer row first, seeds batch A expired at `T1` and batch B expiring at `T1 + 10s`; inside a `let_one_flush` hook after chunk 1 commits, advances the store clock to `T1 + 60s`; confirms batch A is removed and batch B stays untouched until a second `destroy()` runs.
14. `test_losses_and_writers_go_after_their_calls` (`BOTH_ENGINES`): asserts `list(fs._kernel_store._destroyers) == ["calls", "call_writers"]`; tests directly that `call_writers_destroyer` returns `0` and deletes zero loss or writer rows while any expired `vfs_calls` row stands (H3 concurrent-pass guard); then seeds expired/unexpired losses and ended/unended writers covering:
    - expired loss (`writer < floor` and `last_started_at < cutoff`) deleted;
    - unexpired loss (`writer < floor` and `last_started_at >= cutoff`) kept, and its ended writer kept because `NOT EXISTS` fails;
    - ended writer (`ended_at < cutoff`, no losses left) deleted;
    - ended writer (`ended_at >= cutoff`, no losses) kept;
    - unended dead writer (`ended_at IS NULL`, `written_at < cutoff`, no losses) deleted;
    - direct `call_writers_destroyer` call with `limit=2` against 3 expired losses hitting `if removed >= limit: return removed`, and `timedelta.max` underflow returning `0`.
15. `test_a_writer_still_writing_is_kept_past_the_lifetime` (`BOTH_ENGINES`): a writer started before `cutoff` whose latest call and flush updated `written_at >= cutoff` keeps its `vfs_call_writers` row across `destroy()` while its expired calls go.
16. `test_a_writer_removed_while_idle_writes_its_row_again` (`BOTH_ENGINES`): writer 1 (`fs1`) makes a call and drains, sits idle past `log_lifetime`, a second file system (`fs2`) on the same database runs `destroy(authority=SYSTEM)` so `fs1` stays idle while `fs1`'s `vfs_call_writers` row is verified absent; then `fs1` makes another call and drains -> `fs1`'s full `vfs_call_writers` row reappears with updated `written_at`, `complete_through`, and cumulative `rows_put`/`rows_written`.
17. `test_a_rebuild_removes_no_call` (`BOTH_ENGINES`): configures root storage with `trash_days=0`, writes and deletes a file (backdating `deleted_at` and trash-history `changed_at` or setting `history_days=0` so wall-clock `rebuild()` genuinely deletes expired trash and trash history), steps `SteppedClock` past `log_lifetime`, calls `await root_storage.rebuild()`, and verifies the deleted entry and trash history were removed by `rebuild()` while every expired `vfs_calls` row remains untouched.
18. `test_a_destroy_beneath_the_trash_head_removes_no_call` (`BOTH_ENGINES`): `destroy("/.vfs/trash/f.txt")` and `destroy("/sub/.vfs/trash")` leave expired `vfs_calls` untouched.
19. `test_a_root_that_masks_destroy_removes_no_call` (`BOTH_ENGINES`): a kernel with `deny_ops={"destroy"}` refuses `destroy()` and leaves expired calls untouched; an unmasked kernel on the same database removes them.
20. `test_a_failed_pass_keeps_its_chunks_and_warns` (`@pytest.mark.slow`, `BOTH_ENGINES`): confirms writer row first via one drained call (so `fs.destroy()` wakes no writer flush mid-pass), bulk-seeds 12,000 expired calls, injects a non-retryable `DatabaseError` at `kernel-store:before-try` on the 3rd chunk; confirms `destroyed.success is True`, 1 `Severity.warning` error on `destroyed.errors`, 1 `WARNING` on `vfs.kernel_store.destroy`, 2,000 expired calls left (2 chunks committed), and a follow-up `destroy()` finishes cleanly.
21. `test_a_read_and_a_flush_return_while_a_chunk_is_open` (`SERVER_ENGINES`: Postgres `asyncpg` and `psycopg`): confirms writer row first, seeds expired calls + fresh call, installs a one-shot `Gate()` at `kernel-store:before-commit` (clearing the seam upon entry so only the first chunk's commit is held after its `DELETE` statements execute); while `not destroying.done()`, verifies both a concurrent SQL `SELECT` on `vfs_calls` (still seeing the uncommitted deleted rows) AND a concurrent behind flush of a fresh call commit and return; opens the gate in `finally`, awaits `destroying`, and verifies the chunk committed removing expired rows while keeping the flushed call.
22. `test_log_lifetime_writes_nothing_to_a_mount` (`BOTH_ENGINES`): sets a mount's `history_days` to `90` via `set_history_days`, opens a kernel with `log_lifetime=timedelta(days=7)`, runs calls and `destroy()`, and confirms `history_days` still reads `90`.

#### `tests/kernel_store/test_store.py` (1 spec-named test)

23. `test_the_memory_warning_names_the_call_log`: verifies `_IN_MEMORY_WARNING` emitted when a memory kernel store sits beside a durable mount includes `"keeps its sessions, jobs and call log in memory"`.

#### Note on Existing Suite Timing (Decision 3)

In-memory roots already ran `CallLog` since Part 5 (no `store.durable` skip existed), so existing `tests/` files already exercise the in-memory log path.

## Verification Gates

1. TDD: write failing tests in `tests/test_call_log_lifetime.py` and `tests/kernel_store/test_store.py` first and observe expected red failures before changing `src/`.
2. `uv run --no-sync ruff check src/ tests/` — 0 errors.
3. `uv run --no-sync ruff format --check src/ tests/` — 0 formatting diffs.
4. `uv run --no-sync ty check src/ tests/` — 0 diagnostics (including `tests/test_call_log_losses.py` and `tests/test_call_log_text.py`).
5. `scripts/docs.sh export` (and `scripts/docs.sh check` in CI; locally verify `tests/scripts/test_docs_site.py` and `tests/scripts/test_docs_export.py`).
6. SQLite + 100.00% statement coverage over `vfs.call_log`, `vfs.kernel_store.calls`, `vfs.kernel_store.store`, and `vfs.kernel_store.destroy` (with zero `# pragma: no cover` additions).
7. Live PostgreSQL 19 (`asyncpg` and `psycopg`) + SQLite (`-n 0`, no `--cov`) on `tests/test_call_log_lifetime.py`, `tests/kernel_store/test_calls.py`, `tests/kernel_store/test_destroy.py`, and `tests/kernel_store/test_store.py`.
8. `tests/lint/`, `tests/scripts/test_docs_site.py`, `tests/scripts/test_docs_export.py`, `tests/test_sync.py`, `tests/base/`, `tests/test_call_log.py`, `tests/test_call_log_losses.py`, and `tests/test_call_log_text.py`.
