# Implementation plan for Part 6: A lost row is counted where a reader of the log can see it

Contract: [part 6 of spec 2](../part-6-a-lost-row-is-counted-where-a-reader-of-the-log-can-see-it.md), bounded by [part 9 of spec 2](../part-9-three-pages-list-every-column-and-a-test-holds-each-page-to-its-tables-and-its-queries.md) and [the spec 2 plan](../plan.md). Branch: `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name`, based on `ca7d5930` (Part 5 complete and signed `Lands`). Revised to incorporate every finding of [the part 6 plan review](../plan-reviews/part-6-plan-review.md).

## Goal

Record call-log writer liveness, completeness watermarks (`complete_through`), and loss episodes in two small kernel tables (`vfs_call_writers` and `vfs_call_losses`) written atomically inside the behind flush transactions that already run, without adding any column to `vfs_calls`, without waiting on any statement during a verb call, and with full documentation of the reader's completeness query and its two blind spots.

## Prior art and codebase facts checked

- [src/vfs/models/kernel_rows.py](../../../src/vfs/models/kernel_rows.py): `KERNEL_FORMAT_VERSION` is `2`, `KERNEL_TABLE_PREFIXES` already contains `"vfs_call"`, and `KernelTables` holds `(metadata, meta, calls, call_subjects)`.
- [src/vfs/call_ids.py](../../../src/vfs/call_ids.py): `MonotonicUlid` holds a `threading.Lock`, `_last_ms`, and `_last_rand` with module-level `_CALL_ULIDS` (and `_CHANGE_ULIDS` in `trash_history.py`); currently lacks an `os.register_at_fork` reset.
- [src/vfs/kernel_store/behind.py](../../../src/vfs/kernel_store/behind.py): `BehindKind(name, write, key=None)`, `BehindWriter` with `FLUSH_ROWS = 1_024`, `BEHIND_CAPACITY = 16_384`, six drop roads (`put` after close, bound overflow in `put`, `outcome.lost`, `outcome.refused`, `outcome.held` at close, `_drop_buffer` at close), and no log line on bound-only drops while no flush is held.
- [src/vfs/kernel_store/store.py](../../../src/vfs/kernel_store/store.py): `_flush` and `_flush_a_kind_at_a_time` dispatch each `(kind, rows)` group through `_write_kind`; `upsert_rows` handles chunked, key-sorted `INSERT ... ON CONFLICT DO UPDATE` on SQLite and Postgres (`asyncpg` and `psycopg`); `close()` sets `_closing = True`, invokes `self._writer.close(budget)`, gathers with `_wait_for_in_flight(budget)`, then calls `self._writer.cut_short()` and disposes `_core`.
- [src/vfs/kernel_store/calls.py](../../../src/vfs/kernel_store/calls.py): exports `SUBJECTS_FIELD`, `write_calls`, and stateless `CALLS`.
- [src/vfs/call_log.py](../../../src/vfs/call_log.py): SQLAlchemy-free (rung 15, above `vfs.kernel_store` on rung 13); `CallLog` wraps every method in `LOGGED_METHODS`. `AsyncVirtualFileSystem.close()` empties `self._mounts = {}` under `self._mount_lock` before closing storages and `_kernel_store`, so `not self._mounts` holds for every call arriving after close begins.
- [src/vfs/offload.py](../../../src/vfs/offload.py#L356-L370): established `os.register_at_fork(after_in_child=...)` pattern.
- [tests/lint/test_code_shape.py](../../../tests/lint/test_code_shape.py#L658-L695): no `\bmonotonic\b` anywhere outside `CLOCK_READERS` (including comments and docstrings — use "non-decreasing"); no direct clock calls outside `store.py::system_clock` and no identifier or text containing `sweep` under `src/vfs/kernel_store/`; `call_log.py` must stay SQLAlchemy-free; no spec/ADR/story/decision/part citations in `src/` or `tests/`.
- [tests/base/test_kernel_store.py](../../../tests/base/test_kernel_store.py#L59-L75): an unused `AsyncVirtualFileSystem` must open zero connections and write zero files on construction or `close()`.

## Design by module

### 1. Fork-safe ULID generators (`src/vfs/call_ids.py`)

- Track every live `MonotonicUlid` instance in a module-level `weakref.WeakSet[MonotonicUlid]` (`_GENERATORS`), added in `MonotonicUlid.__init__`.
- Add `MonotonicUlid.reset_after_fork(self) -> None`: replaces `self._lock = threading.Lock()` and resets `self._last_ms = -1`, `self._last_rand = 0`.
- Register `_reset_generators_after_fork()` with `os.register_at_fork(after_in_child=_reset_generators_after_fork)` guarded by `if hasattr(os, "register_at_fork"):`. In a forked child, every live `MonotonicUlid` (`_CALL_ULIDS` and `trash_history._CHANGE_ULIDS`) replaces any potentially locked inherited mutex and draws fresh `os.urandom(10)` entropy on its first call, preventing both lock deadlocks and same-millisecond parent/child ULID collisions (including under `SteppedClock`).
- Preserve `vfs.call_ids` in `IMPORTS_NO_VFS_MODULE` (uses stdlib `weakref` and `os` only).

### 2. Kernel schema (`src/vfs/models/kernel_rows.py`)

- Bump `KERNEL_FORMAT_VERSION` from `2` to `3`.
- Add two tables to `build_kernel_tables(schema)` under prefix `vfs_call` with no indexes beyond their primary keys and zero foreign keys:
  - `vfs_call_writers` (10 columns):
    - `writer`: `ULIDKey()`, `primary_key=True`
    - `host`: `String(255)`, `nullable=True`
    - `pid`: `Integer`, `nullable=True`
    - `started_at`: `DateTime(timezone=True)`, `nullable=False`
    - `written_at`: `DateTime(timezone=True)`, `nullable=False`
    - `complete_through`: `DateTime(timezone=True)`, `nullable=False`
    - `ended_at`: `DateTime(timezone=True)`, `nullable=True`
    - `rows_put`: `BigInteger`, `nullable=False`
    - `rows_written`: `BigInteger`, `nullable=False`
    - `rows_dropped`: `BigInteger`, `nullable=False`
  - `vfs_call_losses` (7 columns):
    - `writer`: `ULIDKey()`, `primary_key=True`
    - `episode`: `Integer`, `primary_key=True`, `autoincrement=False`
    - `reason`: `String(16)`, `nullable=False`
    - `rows`: `Integer`, `nullable=False`
    - `first_started_at`: `DateTime(timezone=True)`, `nullable=False`
    - `last_started_at`: `DateTime(timezone=True)`, `nullable=False`
    - `recorded_at`: `DateTime(timezone=True)`, `nullable=False`
- Extend `KernelTables` with `call_writers: Table` and `call_losses: Table`.
- Update `KernelTables.names_to_drop()` to `(self.call_losses.name, self.call_writers.name, self.call_subjects.name, self.calls.name, self.meta.name)`.
- Leave `vfs_calls` and `vfs_call_subjects` unchanged.

### 3. Behind writer and account protocol (`src/vfs/kernel_store/behind.py`)

- Define `DropReason = Literal["bound", "never_lands", "refused", "close"]`.
- Define `BehindAccount(Protocol)` with four synchronous, I/O-free methods called on the loop's thread:
  - `dropped(self, rows: Sequence[Mapping[str, object]], reason: DropReason) -> None`
  - `landed(self, rows: Sequence[Mapping[str, object]]) -> None`
  - `owes(self) -> bool`
  - `closing(self) -> None`
- Add optional field `account: BehindAccount | None = None` to `BehindKind`.
- Add `BehindWriter.wake() -> None`: when `not self._closed and not self._stopped` and `self._any_owes()`, calls `self._start()` and `self._wake_task()`.
- Notify `account.dropped(rows, reason)` on all six drop roads (grouping evicted/dropped entries by `entry.kind` and skipping empty sequences):
  1. `put` after close: materialize `dropped_rows = list(rows)`, count `self.dropped += len(dropped_rows)`, call `kind.account.dropped(dropped_rows, "close")`.
  2. Bound overflow in `put`: collect popped entries per `entry.kind`, call `evicted_kind.account.dropped(evicted_rows, "bound")` after the loop.
  3. `_settle` with `outcome.lost`: for each `(kind, rows)` in `groups` where `kind.name in lost` and `rows`, call `kind.account.dropped(rows, "never_lands")`.
  4. `_settle` with `outcome.refused`: for each `(kind, rows)` in `groups` with `rows`, call `kind.account.dropped(rows, "refused")`.
  5. `_settle` with `outcome.held` and `at_close=True`: for each `(kind, rows)` in `groups` with `rows`, call `kind.account.dropped(rows, "close")`.
  6. `_drop_buffer`: collect remaining buffered rows per `entry.kind`, clear buffer and scopes, reset `_bound_warned = False` and `_bound_dropped = 0` (without emitting `_BOUND_CLEARED`), then call `entry_kind.account.dropped(kind_rows, "close")`.
- Notify `account.landed(rows)` from `_settle` for every `(kind, rows)` in `groups` that committed (`whole is None and kind.name not in lost`), including when `rows` is empty (`()`) so an owing empty-row flush confirms its writer row, open episodes, and `ended_at`.
- Include owing kinds in `_groups(batch)`: after grouping `batch` rows by registered kind order, include `(kind, [])` for any registered kind not present in `batch` whose `kind.account is not None and kind.account.owes()`.
- `_flush_once(at_close)` and `_settle(batch, groups, outcome, *, at_close)`:
  - After `await self._before_flush()`, check `if self._stopped: return None`.
  - Pop up to `FLUSH_ROWS` from `self._buffer` into `batch`, build `groups = self._groups(batch)`. If `not groups`, return `None`.
  - Wrap `await self._flush(groups, at_close)` with `self._flushing = True` and `try: ... except BaseException: self._return(batch); raise finally: self._flushing = False`. Because `finally:` clears `self._flushing` **before** `_settle` runs, `_settle_drains` observes `self._flushing == False`.
  - `_settle` takes `(batch, groups, outcome, *, at_close)`:
    - Always runs `account.dropped(...)` / `account.landed(...)` **before** `self._settle_drains(...)` and `self._release_flush_waiters()`, so `drain(None)` observes up-to-date `account.owes()`.
    - When `whole is not None` (`held` at close or `refused`) or `lost` contains a kind whose `rows` in `groups` was empty, passes `empty_failure` to `_settle_drains` which applies it strictly to `waiter.scope is None` drains (leaving scoped sibling drains unaffected).
    - Returns `(may_continue, outcome)` (or stores/returns `FlushOutcome` cleanly to `_run` and `_flush_at_close`).
- Empty-buffer flush at most once per wake in `_run`:
  - Track `empty_flushed = False`, reset to `False` after `await wake.wait()` returns or after a non-empty buffer flush succeeds (`may_continue`).
  - When `self._buffer` is non-empty: flush via `_flush_once(None)`. If `outcome` had `outcome.refused is not None` and `not self._buffer`, set `empty_flushed = True` so a wrong-format store does not immediately fire a redundant second empty-row flush on the same wake. If `may_continue`: continue (`empty_flushed = False` unless `refused` cleared `_buffer`).
  - Otherwise, when `self._any_owes()` and `not empty_flushed`: set `empty_flushed = True` and run `_flush_once(None)`. Loop immediately **only** when `may_continue and self._buffer` (`empty_flushed = False; continue`), never when `outcome.held` returned rows to `self._buffer`.
  - Before `await wake.wait()`, release flush waiters, and if `not self._buffer and not self._flight and not wake.is_set()`, resolve any remaining `scope=None` drain waiters waiting only on `owes()` (so a permanently-owing test account never deadlocks `drain()`).
- Drain and close lifecycle safety (no deadlocks, no zombie tasks, idempotent `close()`):
  - `_pending(scope, mark)`: for `scope is None`, returns `True` if any row `< mark` is in `_buffer` or `_flight`, OR `self._flushing`, OR (`not self._stopped and not self._closed_and_done() and self._any_owes()`), where `_closed_and_done()` is `self._closed and (self._task is None or self._task.done())`.
  - `let_one_flush()`: returns early when `self._closed or self._stopped or not (self._buffer or self._flight or self._flushing or self._any_owes())`.
  - `drain(scope)`: if `not self._pending(scope, mark)`, returns immediately. Only calls `self._start()` and `self._wake_task()` when `not self._closed and not self._stopped`; if `self._closed` is already `True`, waits only while an active task or in-flight flush exists (otherwise returns immediately without spawning a dead task).
  - `close(budget)`: guards `if not self._closed:` around calling `kind.account.closing()` (guaranteeing `closing()` is invoked at most once even under repeated/retried `close()` calls) and starting the task (`if not self._stopped and (self._buffer or self._any_owes()): self._start()`). Sets `self._closed = True`, checks active task on running loop, sets `self._told = budget`, wakes task, and returns `_ended(task, budget.remaining())`.
  - `cut_short()`: sets `self._closed = True`, `self._stopped = True`, calls `self._drop_buffer()`, reports close if `not self._flight`, resolves all pending drains (`_pending` ignores `_any_owes()` because `self._stopped` is `True`), releases flush waiters, and wakes task.
  - `_finish()`: sets `self._stopped = True` (when `self._closed`), calls `self._drop_buffer()`, `self._report_close()`, `self._settle_drains()`, and `self._release_flush_waiters()`, guaranteeing no drain can outlive the exiting task.
- Clean close 3-step sequence in `_flush_at_close(deadline)`:
  1. `blocked = False`. While `self._buffer and not self._stopped`: read `left = deadline.remaining()`; break if `left is not None and left <= 0`; run `_flush_once(deadline)`; break if it returned `None`, or if `outcome.held is not None` or `outcome.refused is not None` (setting `blocked = True`), or if `bool(outcome.lost)` (`blocked` remains `False`).
  2. If `self._buffer` is non-empty: call `self._drop_buffer()` so remaining rows are dropped with reason `"close"` **before** the last write.
  3. If `not self._stopped and not blocked and self._any_owes()`: freshly compute `left = deadline.remaining()`; if `left is None or left > 0`, run one last empty-row flush `await self._flush_once(deadline)`.
- Decision 16 bound-drop log pair:
  - Add `_BOUND_DROPPED` (`WARNING`: store at `%s` is written more slowly than records arrive; oldest records are dropped past `%d`) and `_BOUND_CLEARED` (`INFO`: buffer for kernel store at `%s` emptied after dropping `%d` records at the bound).
  - Track `_bound_warned: bool = False` and `_bound_dropped: int = 0`.
  - In `put`: when `overflow > 0` and `self._failures == 0` and `not self._closed`, log `_BOUND_DROPPED` once if `not self._bound_warned`, set `_bound_warned = True`, and add `overflow` to `_bound_dropped`.
  - In `_settle`: when `whole is None` and `not self._buffer` and `self._bound_warned`, log `_BOUND_CLEARED` with `self._bound_dropped`, and reset `_bound_warned = False`, `_bound_dropped = 0`.
  - In `discard`: if `self._bound_warned` and `not self._buffer`, reset `_bound_warned = False` and `_bound_dropped = 0` (without emitting `_BOUND_CLEARED` unless emptied by flushing, or clearing stale suppression before a future episode).

### 4. Calls flush writer and store facade (`src/vfs/kernel_store/calls.py`, `src/vfs/kernel_store/store.py`, `src/vfs/kernel_store/__init__.py`)

- In `src/vfs/kernel_store/calls.py`:
  - Define `CallFlushSnapshot(NamedTuple)` with `writer_row: Mapping[str, object]` and `episode_rows: Sequence[Mapping[str, object]]`.
  - Define `CallFlushAccount(BehindAccount, Protocol)` extending `BehindAccount` with `prepare_flush(self, records: Sequence[Mapping[str, object]]) -> CallFlushSnapshot | None` (takes no `now` parameter; `CallAccount` reads time via its own safe clock helper so `calls.py` makes zero clock calls and clock faults never drop call batches).
  - Update `write_calls(store, transaction, records, *, account: CallFlushAccount | None = None)`:
    1. If `records` is non-empty, build `call_rows` and `subject_rows` (copying each record without mutating `records`) and run `store.insert_new_rows` for `vfs_calls` and (when non-empty) `vfs_call_subjects`. When `records` is empty, send neither insert.
    2. If `account is not None`: call `snapshot = account.prepare_flush(records)`. If `snapshot is not None`:
       - Upsert `snapshot.writer_row` into `store.tables.call_writers` via `store.upsert_rows(..., key=("writer",), update=("written_at", "complete_through", "ended_at", "rows_put", "rows_written", "rows_dropped"))` (1 statement, 10 values, PK untouched so Postgres HOT updates stay eligible).
       - If `snapshot.episode_rows` is non-empty, upsert them into `store.tables.call_losses` via `store.upsert_rows(..., key=("writer", "episode"), update=("reason", "rows", "first_started_at", "last_started_at", "recorded_at"))` (at most 5 open episodes, <= 35 binds).
    3. Database errors from `upsert_rows` propagate untouched so `KernelStore._flush` retries or settles them cleanly.
  - Provide `calls_kind(account: CallFlushAccount | None = None) -> BehindKind` returning `BehindKind(name="calls", write=functools.partial(write_calls, account=account) if account is not None else write_calls, key=("call_id",), account=account)`.
  - Keep `CALLS: Final = calls_kind()` exported from `vfs.kernel_store.calls` and `vfs.kernel_store.__init__`.
- In `src/vfs/kernel_store/store.py`:
  - Add read-only property `is_closing -> bool` returning `self._closing`.
  - Add `wake_behind() -> None` delegating to `self._writer.wake()`.
  - Keep `_flush`, `_flush_a_kind_at_a_time`, `_write_kind`, and `close` unchanged (`_write_kind` passes empty `rows` cleanly to `kind.write`).
- In `src/vfs/kernel_store/__init__.py`: export `BehindAccount`, `DropReason`, and `calls_kind`.

### 5. Call account and call log (`src/vfs/call_log.py`)

- Define `LossReason = Literal["bound", "never_lands", "refused", "close", "failed"]`.
- Add `_host_name() -> str | None`: reads `socket.gethostname()`, unwraps with `str.__str__`, rejects/strips embedded NUL (`"\x00"`), clips to 255 chars, returns `None` if empty or on `OSError`.
- Add `_OpenEpisode` (`episode`, `reason`, `rows`, `confirmed_rows`, `first_started_at`, `last_started_at`) and `_SentSnapshot` (`writer_ended: bool`, `closed_running: bool`, `episodes: tuple[tuple[LossReason, int, int], ...]`).
- Implement `CallAccount` (conforming to `CallFlushAccount` and `BehindAccount`):
  - **Lazy identity (`_ensure_identity(instant: datetime | None = None)`)**: `self._writer: str | None = None`, `self._started_at: datetime | None = None`, `self._host = _host_name()`, `self._pid = os.getpid()`. On first activation (`enter_call(call_id, started_at)`) or `.writer` property read, sets `self._started_at = instant if instant is not None else self._safe_now()` and mints `self._writer = ulid_at(self._started_at)`. Passing `started_at` from `enter_call` avoids a second clock read on the first call and guarantees `writer.started_at <= first_call.started_at`.
  - **Activation flag**: `self._active: bool = False`. Remains `False` until the first call enters or first failure/put occurs, preserving unused kernel silence.
  - **Defect isolation**: `failed: int = 0`, `_warned_account_failure: bool = False`. Every public method (`dropped`, `landed`, `owes`, `closing`, `prepare_flush`, `enter_call`, `put_record`, `record_failed`, `stamp_start`) is a thin guarded wrapper delegating to an internal `_on_*` method inside `try/except Exception` (incrementing `self.failed`, logging one deduplicated `ERROR` with `exc_info=True`). Explicit safe fallbacks on fault: `owes() -> False`, `prepare_flush() -> None`, `stamp_start(now) -> now`, `enter_call(...) -> False`, void methods -> `None`.
  - **Clock clamp (`stamp_start(now)`)**: returns `now` when `_last_complete_through is None` else `max(now, _last_complete_through)`.
  - **Running -> waiting handoff**:
    - `_on_enter_call(call_id, started_at) -> bool`: calls `_ensure_identity(started_at)`, sets `_active = True`, stores `_running[call_id] = started_at`, returns `not self._writer_confirmed`.
    - `_on_put_record(call_id, started_at) -> None`: with no `await` between, sets `_active = True`, calls `_ensure_identity(started_at)`, stores `_waiting[call_id] = started_at`, increments `_rows_put += 1`, and pops `call_id` from `_running`. Called immediately before `self._store.put_behind(self._kind, (record,))`.
    - `_on_record_failed(call_id, started_at) -> None`: sets `_active = True`, calls `_ensure_identity(started_at)`, pops `call_id` from `_running`; if `self._waiting.pop(call_id, None) is None`, increments `_rows_put += 1`; increments `_rows_dropped += 1`; calls `_open_drop("failed", started_at)`.
  - **`_on_dropped(rows, reason)`**: for each row in `rows`, pops `call_id` from `_waiting`; if absent (e.g., parent's record inherited across `os.fork()`), ignores it. Otherwise increments `_rows_dropped += 1` and updates/opens `_open_episodes[reason]`.
  - **`_on_landed(rows)`**: for each row in `rows`, pops `call_id` from `_waiting`; if present, increments `_rows_written += 1`. Reads `sent = self._last_sent; self._last_sent = None`. **Strictly inside `if sent is not None:`**:
    - Sets `self._writer_confirmed = True`.
    - If `sent.writer_ended`, sets `self._ended_confirmed = True`.
    - If `sent.closed_running`, records `self._closing_flushed_with_running = True` (avoiding a redundant no-op Step 3 empty flush when Step 1 already wrote the closing row while a call was still running and no new drop opened).
    - For each `(reason, ep_no, rows_sent)` in `sent.episodes`: looks up `ep = self._open_episodes.get(reason)`; if `ep is not None and ep.episode == ep_no`, sets `ep.confirmed_rows = max(ep.confirmed_rows, rows_sent)` and deletes `reason` from `_open_episodes` when `ep.rows == ep.confirmed_rows`.
  - **`_on_owes()`**: `False` if `not self._active`; otherwise `True` when `not self._writer_confirmed`, or `(self._closing and not self._ended_confirmed and not (self._closing_flushed_with_running and self._running))`, or `any(ep.rows > ep.confirmed_rows for ep in self._open_episodes.values())`.
  - **`_on_closing()`**: sets `self._closing = True`.
  - **`_on_prepare_flush(records)`**:
    - First clears `self._last_sent = None` before any fallible operation so a prior failed flush's snapshot can never leak into a later `landed` call.
    - Returns `None` if `not self._active`.
    - Reads `now = self._safe_now()` and calls `_ensure_identity(now)`.
    - Computes `batch_ids = {cid for row in records if isinstance((cid := row.get("call_id")), str)}` and `own_in_batch = sum(1 for cid in batch_ids if cid in self._waiting)`.
    - Computes `effective_now = now if self._last_complete_through is None else max(now, self._last_complete_through)`.
    - Single pass over `_waiting` (excluding `batch_ids`) and `_running` finds `earliest <= effective_now` and `has_other_waiting`.
    - Enforces non-decreasing watermark: `self._last_complete_through = earliest if self._last_complete_through is None else max(self._last_complete_through, earliest)`.
    - Sets `ended_at = earliest if (self._closing and not has_other_waiting and not self._running) else None`.
    - Builds 10-column `writer_row` with absolute totals (`rows_put = self._rows_put`, `rows_written = self._rows_written + own_in_batch`, `rows_dropped = self._rows_dropped`, `written_at = now`, `complete_through = earliest`, `ended_at = ended_at`).
    - Builds 7-column `episode_rows` for every open episode in `sorted(self._open_episodes.values(), key=lambda e: e.episode)` with `recorded_at = now`.
    - Immediately before returning, assigns `self._last_sent = _SentSnapshot(writer_ended=(ended_at is not None), closed_running=(self._closing and not has_other_waiting and bool(self._running)), episodes=tuple((ep.reason, ep.episode, ep.rows) for ep in ordered_eps))`.
    - Returns `CallFlushSnapshot(writer_row, episode_rows)`.
  - **Fork reset (`reset_after_fork`)**: resets `_writer`, `_started_at`, `_active`, `_closing`, `_writer_confirmed`, `_ended_confirmed`, `_closing_flushed_with_running`, `_running`, `_waiting`, `_rows_put`, `_rows_written`, `_rows_dropped`, `_open_episodes`, `_next_episode`, `_last_sent`, `_last_complete_through`, `failed`, `_warned_account_failure`, and updates `_host = _host_name()`, `_pid = os.getpid()`.
  - **Part 7 readiness**: `@property def waiting_count(self) -> int: return len(self._waiting)`.
- Update `CallLog`:
  - Builds `self._account = CallAccount(safe_now=self._safe_now)` and `self._kind = calls_kind(self._account)`, registers `self._kind` on `store`, adds `self` to `_LIVE_LOGS: weakref.WeakSet[CallLog]`.
  - `_after_fork()` resets `self._warned_failure = False` and calls `self._account.reset_after_fork()`.
  - Exposes `@property def failed(self) -> int`, `@property def writer(self) -> str`, `@property def is_closed(self) -> bool` (`self._store.is_closing or self._account.is_closing`), and `@property def waiting_count(self) -> int`.
  - In `begin`: computes `started_at = self._account.stamp_start(self._safe_now())`, mints `call_id = ulid_at(started_at)`, calls `should_wake = self._account.enter_call(call_id, started_at)`, and calls `self._store.wake_behind()` when `should_wake` is true.
  - In `finish`: in `try:`, builds `record`, calls `self._account.put_record(call.call_id, started_at)`, calls `self._store.put_behind(self._kind, (record,))`. In `except Exception:`, calls `self._account.record_failed(call.call_id, started_at)`, `self._store.count_dropped(1)`, `self._store.wake_behind()`, and logs the deduplicated `WARNING`.
  - In `_wrap_method`: checks `if not self._mounts or call_log.is_closed: return await method(self, *args, **kwargs)` before `begin()`.
  - Register `os.register_at_fork(after_in_child=_reset_after_fork)` guarded by `if hasattr(os, "register_at_fork"):`.

### 6. Reference documentation (`documentation/reference/call-log.md`)

- Update opening prose (`:3-5`), ULID storage note (`:83`), and schema note (`:85`) so all four tables (`vfs_calls`, `vfs_call_subjects`, `vfs_call_writers`, `vfs_call_losses`) and `writer` ULIDs are named consistently (eliminating stale "both tables" phrasing), noting that the log covers calls of an open file system and advising hosts to keep one file system per process rather than constructing one per request.
- Add `## \`vfs_call_writers\`` and `## \`vfs_call_losses\`` right after `## \`vfs_call_subjects\``, using Part 9's four-column Markdown table shape (`Column | Type | Null | What it holds`), exact column order, exact six type words (`id, key`, `text`, `integer`, `integer, key`, `big integer`, `time`, `boolean`), and documenting all five reasons (`bound`, `never_lands`, `refused`, `close`, `failed`).
- Update `## Indexes` to add `the key | \`vfs_call_writers\` | \`writer\`` and `the key | \`vfs_call_losses\` | \`writer\`, \`episode\``.
- Update `## Queries` to add:
  - `### Whether a window is complete` — the `UNION ALL` completeness query (every line `<= 64` chars), explaining the three outcomes (**Complete**, **Lost**, **Unknown**) and how `host`, `pid`, and `written_at` distinguish a live idle writer from a stopped one.
  - `### Ending a writer known to be gone` — `UPDATE vfs_call_writers SET ended_at = :gone WHERE writer = :w AND ended_at IS NULL;` (every line `<= 64` chars).
- Update `## What the record does not say` to document:
  - The two blind spots that read complete while calls were lost: (1) a writer that never landed a flush (about 7 to 13 ms after its first call begins on a database already in use, 14 to 21 ms on a new one, or unbounded when every flush fails from the start, including a store of another format), and (2) a defect in the call log's own account (counted in `CallLog.failed` and logged once as `ERROR` with traceback).
  - Calls begun after `close()` has begun are refused as closed and leave no row.
- Update `## How long rows are kept, and how they are removed` (manual deletion order: `vfs_call_losses`, `vfs_call_writers`, `vfs_call_subjects`, `vfs_calls`) and `## The promise` (covering all four tables).

## Test plan (TDD: write failing tests first, verify red, then implement)

### Existing tests to update
- `tests/models/test_kernel_rows.py`: update `KERNEL_FORMAT_VERSION == 3`, `names_to_drop()`, and add column/key/null/index assertions for `vfs_call_writers` and `vfs_call_losses`.
- `tests/kernel_store/test_store.py:659`: update expected schema-mismatch drop list to `"drop these tables in schema tenant_a: vfs_call_losses, vfs_call_writers, vfs_call_subjects, vfs_calls, vfs_kernel_meta"`.
- `tests/kernel_store/test_destroy.py:519-555`: settle storage `first_touch()` and the writer's initial row (e.g., via `await fs.ls("/")` and `await store.drain()`) before installing `seams.installed("kernel-store:before-try", hold)` so the woken first-call flush does not trip the seam ahead of `destroy_expired()`.
- `tests/kernel_store/test_calls.py:355-414`: update `test_the_call_log_reference_queries_run` for all five headings, binding `:a`, `:b`, `:gone` with `store.tables.call_writers.c.complete_through.type` and `:w`, `:call_id` with `ULIDKey()`, and executing `Ending a writer known to be gone` inside a writer transaction / savepoint on SQLite and Postgres (`asyncpg` and `psycopg`).

### New tests in `tests/kernel_store/test_behind.py`
1. `test_each_road_that_drops_tells_the_account_with_its_reason` — verifies all 6 drop roads (`close` on put after close, `bound` on overflow, `never_lands` on `outcome.lost`, `refused` on `outcome.refused`, `close` on flush held at close, `close` on `_drop_buffer` at close).
2. `test_landed_is_told_only_of_a_flush_that_committed_for_the_kind` — verifies `landed` fires only on committed flushes (never on `held`, `refused`, or the failing kind of `outcome.lost`, while still firing for a healthy sibling kind in the same flush).
3. `test_a_kind_that_owes_is_flushed_with_no_rows_once_each_wake` — verifies empty-buffer flushing via `owes()` happens once per wake, does not spin when `owes()` stays true across a flush or failure, fires again on a new wake, and never deadlocks `drain()` or repeated `close()` / `cut_short()`.
4. `test_the_rows_left_at_close_are_dropped_before_the_last_write` — verifies remaining buffered rows after a `never_lands` flush failure at close are reported via `account.dropped(..., "close")` before the final empty-row `write` runs.
5. `test_a_drop_by_the_bound_alone_is_said_once_and_counted_when_the_buffer_empties` — verifies the bound-drop `WARNING` + `INFO` log pair (one pair per episode, exact overflow count, suppressed while a flush is held, reset if `discard()` empties the buffer).

### New tests in `tests/test_call_log_losses.py` (with its own `place` fixture parameterized over `BOTH_ENGINES`: SQLite + Postgres `asyncpg` & `psycopg`)
1. `test_a_clean_close_reads_complete` — both with an empty buffer (already drained) and with rows waiting at close; verifies `ended_at == complete_through`, exact totals, and empty reader query.
2. `test_a_writer_killed_between_flushes_reads_unknown_from_its_last_promise` — flushes batch 1, holds batch 2 at `before-flush` and disposes without clean close; reader query returns `unknown` from last `complete_through`; then executes the reference `UPDATE` ending the writer and verifies windows before/after `:gone`.
3. `test_rows_dropped_by_the_bound_read_lost_with_their_count_and_times` (marked `@pytest.mark.slow`) — puts 20,000 call records through `CallAccount.put_record` + `put_behind` against `BEHIND_CAPACITY = 16_384` while flushing is held; verifies 3,616 dropped in one `bound` episode with exact `first_started_at`/`last_started_at`, exact totals, and reader query returning `lost`.
4. `test_a_flush_that_can_never_land_reads_lost` — triggers a permanent `never_lands` failure on one flush batch, then lets healthy calls flush; verifies `never_lands` episode in `vfs_call_losses` and reader query returning `lost`.
5. `test_a_row_the_log_could_not_build_reads_lost_as_failed` — injects a build fault in `CallLog.finish`; verifies answer unchanged, `KernelStore.dropped == 1`, and reader query returning `lost` with `reason == "failed"`. Also exercises in-flight episode growth across `kernel-store:before-commit` (keeping `episode = 1` open, updating in place on flush 2, closing upon confirmation, and opening `episode = 2` on the next drop).
6. `test_a_write_run_twice_counts_nothing_twice` — exercises (a) a transaction retry inside `store.commit`, (b) a savepoint second try (`_flush_a_kind_at_a_time`), and (c) resending a held flush whose first commit landed unsaid; verifies `rows_written`, `rows_dropped`, and episode `rows` are never doubled.
7. `test_a_close_out_of_budget_reads_lost_or_unknown_and_never_complete` — passes an explicit finite `close_timeout` (overriding `_unbounded_budgets`) and steps `vfs.deadline.monotonic` past the close budget after flush 1 while rows remain; verifies reader query never returns empty (`unknown` from last `complete_through`, or `lost` `close`).
8. `test_a_close_with_a_call_running_reads_unknown_from_its_start` — pauses a verb outside any SQLite write transaction (inside a host `@policy` coroutine) while `close()` runs; verifies `ended_at is None`, `complete_through <= running_call.started_at`, and reader query returns `unknown` from that call's start.
9. `test_a_call_after_the_close_began_leaves_no_row_and_no_loss` — issues calls during and after `close()`; verifies closed refusals leave zero new rows in `vfs_calls` or `vfs_call_losses`, zero `rows_dropped`, and a clean close reads complete.
10. `test_a_clock_stepped_back_stamps_no_start_below_the_promise` — flushes at `T2`, steps `SteppedClock` back to `T1 < T2`, runs a new call; verifies `started_at == T2` (clamped), `complete_through` never regresses, and a simulated crash keeps `[T1, T2)` complete while `[T2, T3)` reads `unknown`.
11. `test_a_forked_child_is_a_new_writer_and_ignores_the_parents_records` (marked `@pytest.mark.slow`) — tests real `os.fork()` in a clean single-threaded subprocess (enqueuing parent records in memory before `_core` opens, then running a fresh `asyncio.run(...)` in the child on SQLite and Postgres when configured) verifying distinct `writer` ULIDs even under identical timestamps (`MonotonicUlid` fork reset), child `pid`, empty child account, and inherited parent records ignored on both `landed` and `dropped` while `ON CONFLICT DO NOTHING` leaves parent rows single; also calls `_reset_after_fork()` / `_reset_generators_after_fork()` directly for 100% in-process coverage.
12. `test_the_writers_row_is_on_its_way_before_the_first_call_ends` — pauses the very first call on a fresh kernel outside any SQLite write transaction (inside a host `@policy` coroutine) and drains the woken behind flush; verifies `vfs_call_writers` already contains the writer's row before the first call returns.
13. `test_no_call_waits_for_a_statement_of_this_part` — holds `kernel-store:before-flush` and counts kernel-store statements across verb calls; verifies zero statements sent before calls return.
14. `test_a_defect_in_the_account_is_counted_and_stops_no_flush` — injects faults into internal `_on_*` methods (`_on_dropped`, `_on_landed`, `_on_owes`, `_on_closing`, `_on_prepare_flush`, `_on_stamp_start`, `_on_enter_call`, `_on_put_record`, `_on_record_failed`); verifies `CallLog.failed` increments, one deduplicated `ERROR` is logged with traceback, call rows still commit cleanly, and unwritten state is never falsely confirmed.
15. `test_a_writer_that_never_landed_a_flush_is_not_seen` — prevents every flush from landing (both held from start and wrong-format store) and abandons without close; verifies zero writer/loss rows and empty reader query.

## Verification

1. `uv run --no-sync ruff check src/ tests/` — 0 errors.
2. `uv run --no-sync ruff format --check src/ tests/` — 0 drift.
3. `uv run --no-sync ty check src/ tests/` — 0 errors.
4. `scripts/docs.sh export` (and `scripts/docs.sh check` where supported; local Bun 1.2.14 vs lockfileVersion 2 checked in CI) + `tests/scripts/test_docs_site.py` + `tests/scripts/test_docs_export.py` + `tests/lint/`.
5. `tests/models/test_kernel_rows.py`, `tests/kernel_store/`, `tests/base/`, `tests/test_call_log.py`, and `tests/test_call_log_losses.py` on SQLite and live PostgreSQL 19 (`asyncpg` and `psycopg`).
6. Statement coverage check (`--cov`) confirming 100% coverage on `call_ids.py`, `models/kernel_rows.py`, `kernel_store/behind.py`, `kernel_store/calls.py`, `call_log.py`, and all changed lines in `kernel_store/store.py`.
