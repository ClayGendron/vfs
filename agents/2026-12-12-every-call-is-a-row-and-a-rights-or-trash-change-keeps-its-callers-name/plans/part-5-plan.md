# Implementation Plan — Part 5: One Row Per Call

## Objective

Implement [part 5 of spec 2](../part-5-every-call-leaves-one-row-and-every-change-it-makes-names-it.md): every call to a routed op (`ALL_OPS`), `cli` (`FRONT_METHODS`), or a mount-table mutation (`add_mount`, `remove_mount`, `update_mount`) mints a time-ordered 16-byte ULID call id, records one row in `vfs_calls` and one row per authority subject in `vfs_call_subjects` written behind through `KernelStore.put_behind`, and propagates its `call_id` into every committed `vfs_versions`, `vfs_trash_history`, and `vfs_rights_history` row on every touched mount inside the change's own transaction. Publish `documentation/reference/call-log.md` and add `call_id` to `documentation/reference/rights-history.md` and `documentation/reference/trash-history.md`.

## Scope

In scope:
- `src/vfs/call_ids.py` (new) — `Call`, `ulid_at(instant)` (same-millisecond strictly rising under a `threading.Lock` without clamping synthetic past timestamps upward), context variables and context managers for the current call (`call_scope`, `current_call`, `current_call_id`, `note_current_mount`), session id (`session_scope`, `current_session_id`), and MCP client label (`client_scope`, `current_client`). Imports stdlib and `python-ulid` only.
- `src/vfs/deadline.py` — `Stopwatch` (`start()`, `elapsed_ns() -> int`) reading the module's one `monotonic` clock.
- `src/vfs/authority.py` — `effective_caller(authority, default) -> Authority` (logs nothing); `caller_for` delegates to it so call-log attribution emits no second `DEBUG` record.
- `src/vfs/models/kernel_rows.py` — add `"vfs_call"` to `KERNEL_TABLE_PREFIXES`, bump `KERNEL_FORMAT_VERSION` from `1` to `2`, add `calls` (36 columns, PK `call_id`, `ix_vfs_calls_started_at`, `ix_vfs_calls_actor`) and `call_subjects` (3 columns, PK `(call_id, principal_id)`, `ix_vfs_call_subjects_principal`) to `KernelTables` and `build_kernel_tables`, and update `KernelTables.names_to_drop()` so it explicitly returns dependents first and `vfs_kernel_meta` last: `(self.call_subjects.name, self.calls.name, self.meta.name)`.
- `src/vfs/kernel_store/store.py` — add `insert_new_rows(transaction, table, rows, *, key)` executing one single-row `INSERT ... ON CONFLICT (<key>) DO NOTHING` statement via driver `executemany` (with zero module-level `Table` caching), add `count_dropped(count: int = 1)` for reporting builder/put drop counts without exposing `_writer`, and update `_format_refusal` wording to `"no session, job or call is kept until it is made again"`.
- `src/vfs/kernel_store/calls.py` (new) — `CALLS` (`BehindKind` with `key=("call_id",)`), `SUBJECTS_FIELD`, and `write_calls(store, transaction, records)` writing `vfs_calls` and (when non-empty) `vfs_call_subjects` in one transaction via `insert_new_rows`.
- `src/vfs/kernel_store/__init__.py` — export `CALLS`.
- `src/vfs/call_log.py` (new) — `LOG_PATHS = 16`, `LOG_PATHS_CHARS = 2_048`, `MOUNT_METHODS`, `LOGGED_METHODS`, `PathShape`, `OP_PATHS`, `CALL_PATHS`, lazy `_ObservedIterable` for the five passthrough iterable batch parameters (`entries`, `moves`, `copies`, `edges`), `CallLog`, and class decorator `logs_calls`. Imports no SQLAlchemy.
- `src/vfs/base.py` — decorate `AsyncVirtualFileSystem` with `@logs_calls`, instantiate `self._call_log = CallLog(self._kernel_store)` in `__init__`, and record `mount.path` on the current call via `note_current_mount` in `_call_storage` and in `_admit`'s `replay_lookup` / `admits_refusal` probes.
- `src/vfs/session.py` — wrap every forwarded coroutine of `AsyncSession` (28 ops + `cli`) with `session_scope(self._id, kernel=self._fs)`, preserving `inspect.signature`, return annotations, and `AsyncSession.__slots__`.
- `src/vfs/mcp/serve.py` — defensively read `getattr(ctx, "session", None)` and `client_params.client_info` in `on_call_tool`, validate `name/version` (or `name` when `version` is empty) with `lawful_name`, and wrap tool dispatch with `client_scope(...)`.
- `src/vfs/models/rows.py` — bump `SCHEMA_FORMAT_VERSION` from `38` to `39`; add nullable `call_id = Column("call_id", ULIDKey(), nullable=True)` to `vfs_versions` (before the trailing three body columns `content`, `version_diff`, `data`, with `Index("ix_vfs_versions_call", "call_id")`), `vfs_trash_history` (with `Index("ix_vfs_trash_history_call", "call_id")`), and `vfs_rights_history` (no index).
- `src/vfs/storage/backends/database/versions.py`, `acceptance.py`, `rights_history.py`, `trash_history.py` — read `current_call_id()` once per change and stamp `call_id` on every new version row (forwarding through `_mint_created`, `_mint_replaced`, and `_mint_replaced_page`, keeping prior rows untouched on archive, and leaving `completed_fallback_row` and `first_touch_row` null), every committed trash change, and every committed rights change.
- Documentation:
  - `documentation/reference/call-log.md` (new) — Part 9's nine-section reference shape with `vfs_calls` (36 columns), `vfs_call_subjects` (3 columns), the 5 indexes, storage types and ULID conversion snippets (every code line <= 64 chars outside `text` blocks), loss vs `call_id` durability guarantee, unverified `client` notice, and the three queries (`Every call one actor made`, `Every call made for one principal`, `The files one call wrote`).
  - `documentation/navigation.json` — add `"/reference/call-log"` first under Reference -> `"Records Read with SQL"`.
  - `documentation/reference/rights-history.md` — add `call_id` column to `vfs_rights_history` and `id` type row to `How values are stored` (adding zero new code fences).
  - `documentation/reference/trash-history.md` — add `call_id` column to `vfs_trash_history` and `ix_vfs_trash_history_call` to `Indexes` (adding zero new code fences).
- Tests and harness:
  - `tests/conftest.py` — extend `_dispose_test_local_storages` to track and close test-local `KernelStore` instances bound to the test's own event loop during teardown (preventing `aiosqlite` `ResourceWarning` and unhandled thread exceptions across the 653 existing tests that do not explicitly call `fs.close()`).
  - `tests/lint/test_code_shape.py` — place `vfs.call_ids` on rung 1 (and in `IMPORTS_NO_VFS_MODULE`), place `vfs.call_log` on the rung of `vfs.listing` / `vfs.shell` (and add `"call_log.py"` to `SQLALCHEMY_FREE`).
  - `tests/test_call_log.py` (new) — all 18 unit/integration tests listed in Part 5 plus sync `Session`, default-argument path capture, 100%-coverage branch tests, and passthrough-iterable / non-coerced `path_seq` tests.
  - `tests/kernel_store/test_calls.py` (new) — all 6 kernel-store tests listed in Part 5 across SQLite and PostgreSQL (`asyncpg` and `psycopg`), plus `test_the_call_log_reference_queries_run` executing every SQL and Python fence in `documentation/reference/call-log.md`.
  - `tests/support/storage_contract.py` — all 5 version/rights/trash `call_id` contract tests (including `@pytest.mark.slow` 10,000-file write, `copy(replace=True)`, `accept_body`, and fallback-row null checks).
  - `tests/mcp/test_serve.py` — `test_a_served_call_names_the_client` (including empty-version fallback) and `test_a_client_name_that_is_not_lawful_is_left_null`.
  - Existing test and helper updates for format 2 / format 39 / active call log: `tests/models/test_kernel_rows.py`, `tests/models/test_rows.py`, `tests/support/cursor_contract.py`, `tests/support/kernel_store.py`, `tests/storage/database/test_versions.py`, `tests/base/test_kernel_store.py`, `tests/kernel_store/test_store.py`, `tests/kernel_store/test_behind.py`, `tests/kernel_store/test_destroy.py`.

Out of scope:
- Loss accounting tables `vfs_call_writers` / `vfs_call_losses` and writer heartbeat/drop counters (Part 6).
- Filling text columns (`arguments`, `line`, `stdout`, `stderr`, `error_message`, `stdout_chars`, `stderr_chars`, `clipped=True`) and `version`/`vid` or `log_text` (Part 7).
- `log=False`, `log_lifetime`, and call-log expiry destroyers (Part 8).
- `turn_id` and `job_id` population (later specs).
- Final Part 9 shown-output verification harness and glossary entries (Part 9).

## Design Details

### 1. Call Identity and Context (`src/vfs/call_ids.py`)

Imports only stdlib (`contextlib`, `contextvars`, `dataclasses`, `datetime`, `os`, `threading`, `typing`) and `ulid.ULID`, placing it in `IMPORTS_NO_VFS_MODULE` on rung 1 beside `vfs.deadline` and `vfs.ops` so every layer including database storage may import it. Note: per `tests/lint/test_code_shape.py:661`, the word `monotonic` must not appear anywhere in `call_ids.py`, `call_log.py`, or `kernel_store/calls.py` (comments and docstrings included).

- `ulid_at(instant: datetime) -> str`:
  - Converts *instant* to UTC (attaching `UTC` if naive), computes exact integer milliseconds since Unix epoch (`delta.days * 86_400_000 + delta.seconds * 1_000 + delta.microseconds // 1_000`), clamped to `[0, (1 << 48) - 1]`.
  - Mirrors `trash_history.py:70-81`'s same-millisecond strictly-rising generator under a `threading.Lock`: retains `(_last_ms, _last_rand)`; when `ms == _last_ms`, increments `_last_rand = (_last_rand + 1) & _RAND_80_MASK` (if `_last_rand == 0`, carries into `ms = min(ms + 1, _MAX_ULID_MS)` and updates `_last_ms = ms`); when `ms != _last_ms`, updates `_last_ms = ms` and seeds `_last_rand = int.from_bytes(os.urandom(10), "big") & _RAND_79_MASK` at the exact requested `ms` without clamping synthetic past timestamps upward (preserving Part 8's requirement that `call_id` matches `started_at` to the millisecond).
  - Returns `str(ULID.from_bytes(ms.to_bytes(6, "big") + rand.to_bytes(10, "big")))`.
- `@dataclass(slots=True) class Call`:
  - `call_id: str`
  - `parent_call_id: str | None`
  - `kernel: object` (checked by identity `parent.kernel is kernel`, avoiding `id()` reuse)
  - `session_id: str | None = None`
  - `turn_id: str | None = None`
  - `job_id: str | None = None`
  - `request_key: str | None = None`
  - `client: str | None = None`
  - `mounts: set[str] = field(default_factory=set)`
  - `note_mount(mount_path: str) -> None`
- Context variables and helpers:
  - `_CURRENT_CALL: ContextVar[Call | None]`
  - `_CURRENT_SESSION: ContextVar[tuple[object | None, str] | None]`
  - `_CURRENT_CLIENT: ContextVar[str | None]`
  - `current_call() -> Call | None`, `current_call_id() -> str | None`
  - `note_current_mount(kernel: object, mount_path: str) -> None`: if `call := _CURRENT_CALL.get()` is present and `call.kernel is kernel`, records `mount_path` in `call.mounts`.
  - `call_scope(call: Call) -> Iterator[Call]` (sets `_CURRENT_CALL`, resets in `finally`).
  - `session_scope(session_id: str, *, kernel: object | None = None) -> Iterator[None]` (sets `_CURRENT_SESSION`, resets in `finally`).
  - `current_session_id(kernel: object | None = None) -> str | None`: returns the active session id if its bound kernel is `None`, *kernel* is `None`, or `bound_kernel is kernel`, else `None`.
  - `client_scope(client: str | None) -> Iterator[None]` (sets `_CURRENT_CLIENT`, resets in `finally`).
  - `current_client() -> str | None`.

### 2. Elapsed Time (`src/vfs/deadline.py`)

Add `@dataclass(frozen=True, slots=True) class Stopwatch` to `src/vfs/deadline.py`:
- `started: float`
- `@classmethod def start(cls) -> Stopwatch`: returns `cls(started=monotonic())`.
- `def elapsed_ns(self) -> int`: returns `max(0, round((monotonic() - self.started) * 1_000_000_000))`.

Because `src/vfs/deadline.py` is the single `CLOCK_READERS` home for `monotonic`, `call_log.py` never imports or names `monotonic`, and patching `vfs.deadline.monotonic` drives both deadlines and call durations.

### 3. Silent Effective Caller (`src/vfs/authority.py`)

Add `effective_caller(authority: Authority | None, default: Authority | None) -> Authority`:
- Returns `authority` if not `None`, else `default` if not `None`, else `_ANONYMOUS_AUTHORITY`, emitting no log record.
- Update `caller_for` to emit its `DEBUG` record when `authority is None and default is not None` and delegate return value resolution to `effective_caller(authority, default)`.

### 4. Kernel Tables (`src/vfs/models/kernel_rows.py`)

- `KERNEL_FORMAT_VERSION: Final = 2`
- `KERNEL_TABLE_PREFIXES: Final = ("vfs_kernel_", "vfs_session", "vfs_job", "vfs_call")`
- Import `MAX_PATH_LENGTH`, `MAX_PRINCIPAL_ID_LENGTH`, `BytewiseString`, and `ULIDKey` from `vfs.models.rows` (same layer unit `vfs.models`, rung 4). Keep `_MAX_LABEL_LENGTH = 255` locally so `vfs.models` never imports upward from `vfs.storage`.
- `KernelTables(NamedTuple)` gains `calls: Table` and `call_subjects: Table`.
- Update `KernelTables.names_to_drop()` explicitly to return child tables first and `self.meta.name` last: `(self.call_subjects.name, self.calls.name, self.meta.name)`. (Without foreign keys, SQLAlchemy's `reversed(metadata.sorted_tables)` reverses alphabetically and would put `vfs_kernel_meta` first.)
- `vfs_calls` (36 columns, PK `call_id`, 2 secondary indexes):
  1. `call_id` — `Column("call_id", ULIDKey(), primary_key=True)`
  2. `parent_call_id` — `Column("parent_call_id", ULIDKey(), nullable=True)`
  3. `started_at` — `Column("started_at", DateTime(timezone=True), nullable=False)`
  4. `elapsed_ns` — `Column("elapsed_ns", BigInteger, nullable=True)`
  5. `verb` — `Column("verb", String(32), nullable=False)`
  6. `status` — `Column("status", String(16), nullable=False)`
  7. `error_kind` — `Column("error_kind", String(64), nullable=True)`
  8. `exit_code` — `Column("exit_code", Integer, nullable=True)`
  9. `rows` — `Column("rows", Integer, nullable=True)`
  10. `rows_changed` — `Column("rows_changed", Integer, nullable=True)`
  11. `actor` — `Column("actor", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), nullable=False)`
  12. `actor_kind` — `Column("actor_kind", String(16), nullable=False)`
  13. `provenance` — `Column("provenance", String(16), nullable=False)`
  14. `owner_key` — `Column("owner_key", BytewiseString(64), nullable=True)`
  15. `source_identity` — `Column("source_identity", String(MAX_PRINCIPAL_ID_LENGTH), nullable=True)`
  16. `mount` — `Column("mount", BytewiseString(MAX_PATH_LENGTH), nullable=True)`
  17. `mounts` — `Column("mounts", Integer, nullable=False)`
  18. `path` — `Column("path", BytewiseString(MAX_PATH_LENGTH), nullable=True)`
  19. `target` — `Column("target", BytewiseString(MAX_PATH_LENGTH), nullable=True)`
  20. `path_count` — `Column("path_count", Integer, nullable=False)`
  21. `paths` — `Column("paths", Text, nullable=True)`
  22. `session_id` — `Column("session_id", BytewiseString(255), nullable=True)`
  23. `turn_id` — `Column("turn_id", BytewiseString(255), nullable=True)`
  24. `job_id` — `Column("job_id", BytewiseString(32), nullable=True)`
  25. `request_key` — `Column("request_key", BytewiseString(255), nullable=True)`
  26. `client` — `Column("client", String(255), nullable=True)`
  27. `arguments` — `Column("arguments", Text, nullable=True)`
  28. `line` — `Column("line", Text, nullable=True)`
  29. `stdout` — `Column("stdout", Text, nullable=True)`
  30. `stderr` — `Column("stderr", Text, nullable=True)`
  31. `error_message` — `Column("error_message", Text, nullable=True)`
  32. `stdout_chars` — `Column("stdout_chars", Integer, nullable=True)`
  33. `stderr_chars` — `Column("stderr_chars", Integer, nullable=True)`
  34. `clipped` — `Column("clipped", Boolean, nullable=False)`
  35. `version` — `Column("version", Integer, nullable=True)`
  36. `vid` — `Column("vid", BytewiseString(20), nullable=True)`
  - `Index("ix_vfs_calls_started_at", "started_at")`
  - `Index("ix_vfs_calls_actor", "actor", "started_at")`
- `vfs_call_subjects` (3 columns, PK `(call_id, principal_id)`, 1 secondary index):
  1. `call_id` — `Column("call_id", ULIDKey(), primary_key=True)`
  2. `principal_id` — `Column("principal_id", BytewiseString(MAX_PRINCIPAL_ID_LENGTH), primary_key=True)`
  3. `started_at` — `Column("started_at", DateTime(timezone=True), nullable=False)`
  - `Index("ix_vfs_call_subjects_principal", "principal_id", "started_at")`

### 5. Single-Row Conflict-Safe Batch Insert (`src/vfs/kernel_store/store.py` & `calls.py`)

Note: per `tests/lint/test_code_shape.py:678-695`, no file under `src/vfs/kernel_store/` may contain the word `sweep` (any case) or read any clock outside `store.py::system_clock`.

In `src/vfs/kernel_store/store.py`:
- Add `async def insert_new_rows(self, transaction: Transaction, table: Table, rows: Sequence[Mapping[str, object]], *, key: Sequence[str]) -> None`:
  - Empty *rows* returns immediately without executing any statement.
  - Builds `statement = upsert_constructor(self._engine_core().profile)(table).on_conflict_do_nothing(index_elements=list(key))` and executes `await transaction.execute(statement, list(rows))`. SQLAlchemy's per-engine compiled cache caches the compiled SQL per dialect without retaining closed `Table` objects in any module-level dict.
  - Verified on `sqlite+aiosqlite`, `postgresql+asyncpg`, and `postgresql+psycopg`: emits a single `INSERT INTO <table> (...) VALUES (...) ON CONFLICT (<key>) DO NOTHING` statement with fixed 36 / 3 bind parameters run via driver `executemany` at any flush size.
- Add `def count_dropped(self, count: int = 1) -> None`: increments `self._writer.dropped += count` so `call_log.py` never reaches into `_writer`.
- Update `_format_refusal` wording from `"no session or job is kept until it is made again"` to `"no session, job or call is kept until it is made again"`.

In `src/vfs/kernel_store/calls.py` (new):
- `SUBJECTS_FIELD: Final = "subjects"` (not a column of `vfs_calls`; travels inside the buffered record so a call and its subjects are buffered, flushed, and dropped atomically as one item).
- `async def write_calls(store: KernelStore, transaction: Transaction, records: Sequence[Mapping[str, object]]) -> None`:
  - Splits each buffered record into the 36-column `vfs_calls` row (without `SUBJECTS_FIELD`) and zero or more `vfs_call_subjects` rows `{"call_id": call_id, "principal_id": principal_id, "started_at": started_at}`.
  - Calls `await store.insert_new_rows(transaction, store.tables.calls, call_rows, key=("call_id",))`.
  - When `subject_rows` is non-empty, calls `await store.insert_new_rows(transaction, store.tables.call_subjects, subject_rows, key=("call_id", "principal_id"))`.
- `CALLS: Final = BehindKind(name="calls", write=write_calls, key=("call_id",))`.

### 6. Call Log Builder and Decorator (`src/vfs/call_log.py`)

Imports no SQLAlchemy (pinned in `SQLALCHEMY_FREE`). Joins the rung of `vfs.listing` / `vfs.shell`. Must not use `Rows[Any]` or `cast("Rows|Outcome|...", ...)` (`tests/lint/test_code_shape.py:46`).

Constants and path table:
- `LOG_PATHS: Final = 16`
- `LOG_PATHS_CHARS: Final = 2_048`
- `_MAX_ERROR_KIND_LENGTH: Final = 64`
- `MOUNT_METHODS: Final[frozenset[str]] = frozenset({"add_mount", "remove_mount", "update_mount"})`
- `LOGGED_METHODS: Final[frozenset[str]] = frozenset(ALL_OPS) | FRONT_METHODS | MOUNT_METHODS` (32 methods: 28 routed ops + `cli` + 3 mount methods)
- `_CHANGED_STATUSES: Final[frozenset[str]] = frozenset({"created", "updated", "deleted", "destroyed"})`
- `class PathShape(NamedTuple)`: `one: str | None = None`, `target: str | None = None`, `batch: str | None = None`, `iterable_batch: bool = False`
- `OP_PATHS: Final[dict[Op, PathShape]]` covering all 28 `ALL_OPS` exactly as in Part 5 Decision 6:
  - `read`, `stat`, `ls`, `versions`, `delete`, `restore`, `chmod`, `traverse`, `edit`: `PathShape(one="path", batch="paths")`
  - `write`: `PathShape(one="path", batch="entries", iterable_batch=True)`
  - `tree`, `mkdir`, `destroy`, `accept_body`, `exec`, `grant`, `revoke`, `grants`, `set_posture`, `add_member`, `remove_member`: `PathShape(one="path")`
  - `move`: `PathShape(one="src", target="dest", batch="moves", iterable_batch=True)`
  - `copy`: `PathShape(one="src", target="dest", batch="copies", iterable_batch=True)`
  - `mkedge`, `rmedge`: `PathShape(one="source", target="target", batch="edges", iterable_batch=True)`
  - `glob`, `grep`, `search`: `PathShape(batch="paths")`
- `CALL_PATHS: Final[dict[str, PathShape]]` extending `OP_PATHS` with:
  - `"cli"`: `PathShape(one="cwd")`
  - `"add_mount"`, `"remove_mount"`, `"update_mount"`: `PathShape(one="path")` (with `add_mount` falling back to `storage.name` when `path is None` and `getattr(storage, "name", None)` is a non-empty `str`)

Cached caller extraction:
- `@functools.lru_cache(maxsize=1_024) def _caller_fields(authority: Authority) -> _CallerFields`: returns `(actor, actor_kind, provenance, owner_key(authority), source_identity, tuple(sorted(set(authority.subject_names))))`. Plain `str.__str__` unwraps any `str` subclass. Scopes are never stored.

Argument binding, lazy single-pass batch observation, and path summarization:
- Each wrapped method binds `(self, *args, **kwargs)` against a precomputed `inspect.Signature`:
  1. If `sig.bind(self, *args, **kwargs)` raises `TypeError`, `arguments = {}` and the raw `method(self, *args, **kwargs)` is awaited directly so Python's own `TypeError` propagates unchanged while logging `status="raised"`.
  2. Otherwise, check ONLY the five passthrough iterable batch parameters (`shape.iterable_batch is True`: `write.entries`, `move.moves`, `copy.copies`, `mkedge.edges`, `rmedge.edges`): if `raw = bound.arguments.get(shape.batch)` is an `Iterable` and not `isinstance(raw, (list, tuple, str, bytes, bytearray))`, wrap it in `_ObservedIterable(raw)` and substitute `bound.arguments[shape.batch] = observer` before extracting `call_args, call_kwargs = bound.args, bound.kwargs`. Never coerce `path_seq` / `str_seq` parameters (`paths` on the 12 sequence verbs), preserving `_check_str_seq`'s rejection of generators (`tests/test_params.py:421`).
  3. Call `bound.apply_defaults()` so default path values (`cli.cwd="/"`, `destroy.path="/.vfs/trash"`, `add_member.path="/"`, `remove_member.path="/"`) and `authority`/`request_key` are present in `arguments = bound.arguments`.
  4. When no `_ObservedIterable` substitution occurred, invoke `await method(self, *args, **kwargs)` directly; when substituted, invoke `await method(*call_args, **call_kwargs)`.
- `_ObservedIterable` yields each item from the wrapped iterable unchanged in a single pass, incrementing `self.count` and recording up to `LOG_PATHS` normalized paths (plus the normalized first path). Because iteration happens only when the verb itself consumes the batch (after `_gate_params` and closed-kernel checks), a refused call with an invalid `request_key` (`tests/test_params.py:511`) never touches the caller's iterator, a 10,000-entry generator incurs zero duplicate list allocation, and a raising generator propagates its exception unchanged as `status="raised"`.
- `_summarize_paths(verb, arguments) -> tuple[str | None, str | None, int, str | None]`:
  - Batch present as `_ObservedIterable`: summarize directly from `(observer.count, observer.first_path, observer.paths)`.
  - Batch present as `list` or `tuple`: `count = len(raw)`. `0` -> `(None, None, 0, None)`. `1` -> `(_normalize_path(_element_path(raw[0])), None, 1, None)`. `> 1` -> collect normalized paths from `raw[:LOG_PATHS]` (skipping elements that do not normalize while keeping `count`), encode compact JSON (`separators=(",", ":")`, `ensure_ascii=False`), trimming trailing entries until `len(encoded) <= LOG_PATHS_CHARS` (or `None` if empty).
  - Element path extraction: `item` if `isinstance(item, str)`, else `item[0]` if `isinstance(item, (tuple, list)) and len(item) == 2 and isinstance(item[0], str)`, else first string attribute among `"path"`, `"src"`, `"source"`.
  - Single path (and optional target): `resolve_path(str.__str__(raw), mutation=False).path` when `isinstance(raw, str)`; an unnormalizable path is still counted (`path_count = 1`) with `path = None`.
  - No path (e.g. `grep` with `paths=None`, or a non-list/non-tuple bad batch value): `(None, None, 0, None)`.
- `request_key`: for `verb in KEYED_OPS`, taken from `arguments.get("request_key")` only when `request_key_violation(raw) is None`, unwrapped via `str.__str__(raw)`; else `None`.
- `client`: taken from `current_client()` only when `lawful_name(raw)` holds, unwrapped via `str.__str__(raw)`; else `None`.
- `session_id`: taken from `current_session_id(kernel)`.

`CallLog` and `@logs_calls`:
- `CallLog.__init__(self, store: KernelStore)`: stores `self._store = store`, registers `CALLS` on `store`, tracks `self._warned_failure = False`.
- `CallLog.begin(self, kernel: object, *, request_key: str | None) -> tuple[Call, datetime, Stopwatch]`:
  - Reads `started_at = self._store.now()`, `watch = Stopwatch.start()`, `call_id = ulid_at(started_at)`.
  - Computes `parent = current_call()`; `parent_call_id = parent.call_id if parent is not None and parent.kernel is kernel else None`.
  - Builds `Call(call_id=call_id, parent_call_id=parent_call_id, kernel=kernel, session_id=current_session_id(kernel), request_key=request_key, client=validated_client)`.
- `CallLog.finish(...)`:
  - Wrapped in `try ... except Exception`: computes `elapsed_ns = watch.elapsed_ns()`, extracts caller fields from `effective_caller(valid_authority, default_authority)`, extracts outcome fields:
    - When `outcome_kind == "cancelled"`: `status="cancelled"`, `error_kind=None`, `exit_code=None`, `rows=None`, `rows_changed=None`.
    - When `outcome_kind == "raised"`: `status="raised"`, `error_kind=None`, `exit_code=None`, `rows=None`, `rows_changed=None`.
    - When returned normally and `isinstance(answer, Outcome)`: `status = "ok" if answer.success else "error"`, `first_fatal = next((e for e in answer.errors if e.is_fatal), None)`, `error_kind = None if first_fatal is None else str.__str__(first_fatal.kind)[:_MAX_ERROR_KIND_LENGTH]`, `exit_code = answer.exit_code if isinstance(answer, Run) else None`, and when `isinstance(answer, Rows)`: `rows = len(answer)` and `rows_changed = None if verb in READ_OPS else sum(1 for row in answer.rows if getattr(row, "status", None) in _CHANGED_STATUSES)` (else both `None`).
    - When returned normally and `answer` is not an `Outcome` (`None` from `add_mount`/`update_mount`, `Mount` from `remove_mount`): `status="ok"`, `error_kind=None`, `exit_code=None`, `rows=None`, `rows_changed=None`.
  - Extracts `mounts = len(call.mounts)` and `mount = next(iter(call.mounts)) if mounts == 1 else None`.
  - Summarizes paths from `arguments` (reading any `_ObservedIterable` counters after execution), builds the 36-column record + `SUBJECTS_FIELD`, and calls `self._store.put_behind(CALLS, (record,))`.
  - Any unexpected exception while building or putting the record is logged once at `WARNING` on `vfs.call_log`, increments `self._store.count_dropped(1)`, and never alters or suppresses the verb's return value, exception, or cancellation.
- `@logs_calls`: wraps every method in `LOGGED_METHODS` on `AsyncVirtualFileSystem` using `functools.wraps(method)` so signatures, annotations, docstrings, and `inspect.iscoroutinefunction` stay identical. Fails at decoration time if any name in `LOGGED_METHODS` is missing on the class.

### 7. Kernel, Session, and MCP Wiring

- `src/vfs/base.py`:
  - Decorate `AsyncVirtualFileSystem` with `@logs_calls`.
  - In `__init__`: `self._call_log = CallLog(self._kernel_store)` right after `self._kernel_store = store_for_root(...)`.
  - In `_call_storage`: right after `if not self._mounts: return ...`, call `note_current_mount(self, str(mount.path))`.
  - In `_admit`: call `note_current_mount(self, str(slot.mount.path))` inside `_lookup` (`replay_lookup`) and `_probe` (`admits_refusal`) so mount counts match whether or not a host policy is registered.
- `src/vfs/session.py`:
  - Wrap each of the 29 forwarding coroutines (28 ops + `cli`) with `session_scope(self._id, kernel=self._fs)` via a decorator using `functools.wraps` on `AsyncSession`, preserving `inspect.signature`, return annotations (`tests/results/test_answers.py:100`, `tests/base/test_authority.py:338`), and `AsyncSession.__slots__` (`tests/base/test_session_handle.py:111`). `Session` in `sync_session.py` delegates through `AsyncSession` on the facade's loop thread, so sync session calls automatically carry `session_id` too.
- `src/vfs/mcp/serve.py`:
  - Helper `_client_label(ctx: ServerRequestContext[Any]) -> str | None`: defensively reads `session = getattr(ctx, "session", None)`, `params = None if session is None else getattr(session, "client_params", None)`, `info = None if params is None else getattr(params, "client_info", None)`; if `info is None or not info.name`, returns `None`; formats `candidate = f"{info.name}/{info.version}" if info.version else info.name`; returns `candidate` if `lawful_name(candidate)` else `None`.
  - In `on_call_tool`: wrap tool execution (`call_cli` and `call.run(fs)`) in `with client_scope(_client_label(ctx)):`. Because `tracker.run_shielded` creates a task inside that `with` block, both shielded and unshielded tool calls — and any inner verbs run by `cli` — inherit the client label.

### 8. Mount `call_id` Columns and Writers

- `src/vfs/models/rows.py`:
  - Bump `SCHEMA_FORMAT_VERSION` from `38` to `39`.
  - `vfs_versions`: add `Column("call_id", ULIDKey(), nullable=True)` immediately after `accepted_as_version` (keeping `content`, `version_diff`, `data` as the last three columns) and `Index("ix_vfs_versions_call", "call_id")`.
  - `vfs_trash_history`: add `Column("call_id", ULIDKey(), nullable=True)` after `source_identity` and `Index("ix_vfs_trash_history_call", "call_id")`.
  - `vfs_rights_history`: add `Column("call_id", ULIDKey(), nullable=True)` after `source_identity` (no index).
- `src/vfs/storage/backends/database/versions.py`:
  - `_version_row(..., call_id: str | None = None)` includes `"call_id": call_id`.
  - `live_version_row(..., call_id: str | None = None)` forwards `call_id`.
  - `mint_versions` reads `call_id = current_call_id()` once and forwards it into `_mint_created`, `_mint_replaced`, and `_mint_replaced_page` -> `live_version_row`.
  - `mint_copied_versions` and `mint_replaced_copy_version` read `call_id = current_call_id()` once at entry and pass it to `live_version_row`.
  - `completed_fallback_row` leaves `call_id=None` (it reconstructs a missing historical version, not a version written by the current call).
  - `_apply_completions` updates `payload_kind`/`content_hash`/`lines`/`size_bytes`/`content`/`data` only, preserving the archived version's original `call_id`.
- `src/vfs/storage/backends/database/acceptance.py`:
  - Reads `call_id = current_call_id()` once and passes it to `live_version_row` (leaving the archived prior version's `call_id` untouched and any `completed_fallback_row` with `call_id=None`).
- `src/vfs/storage/backends/database/rights_history.py`:
  - `history_row(..., call_id: str | None | _Current = _CURRENT)` defaults to reading `current_call_id()` once; `first_touch_row` passes `call_id=None` explicitly so lazy mount provisioning is never misattributed to the arbitrary read/write that opened the mount.
- `src/vfs/storage/backends/database/trash_history.py`:
  - `change_row(..., call_id: str | None | _Current = _CURRENT)` defaults to reading `current_call_id()` once, covering `delete`, replacing `move`, `restore`, `destroy`, and `expire` (where `fs.destroy("/.vfs/trash")` stamps its `call_id` and direct `storage.rebuild()` stamps `None`).

### 9. Documentation

- Create `documentation/reference/call-log.md` in Part 9's nine-section reference shape (`# Call Log`, intro, `## vfs_calls`, `## vfs_call_subjects`, `## Indexes`, `## How values are stored`, `## Queries`, `## What the record does not say`, `## How long rows are kept, and how they are removed`, `## The promise`):
  - Column tables use the exact four headers (`Column`, `Type`, `Null`, `What it holds`), Part 9's six type words (`id`, `text`, `integer`, `big integer`, `time`, `boolean`, with `, key` for PK columns and no widths in `Type`), and lowercase `yes`/`no` in `Null`.
  - Every fenced code line outside `text` blocks stays within 64 characters; description stays within 21..160 characters; zero raw HTML.
  - States clearly that rows are written behind and may be lost while `call_id` on mount changes commits atomically with the change, and that `client` is the MCP client's unverified self-report.
  - Gives the Python ULID <-> Postgres `uuid` / SQLite `x'...'` / reverse hex conversion snippet, explains `:name` parameters, and states Postgres `search_path` handling.
  - `## Queries` uses Part 9 Decision 7 headings (`Every call one actor made`, `Every call made for one principal`, `The files one call wrote`), lowercase ASCII example names/paths, deterministic `ORDER BY`, and explicitly notes that joining `vfs_calls` to `vfs_versions` requires root and mount to share one database (two queries otherwise).
- Register `"/reference/call-log"` first under `"Records Read with SQL"` in `documentation/navigation.json`.
- Update `documentation/reference/rights-history.md` (`call_id` column on `vfs_rights_history` + `id` type row + note on null for direct storage calls / `first_touch`) and `documentation/reference/trash-history.md` (`call_id` column on `vfs_trash_history` + `ix_vfs_trash_history_call` index), adding zero new code fences to either file so existing query-count assertions remain intact.

### 10. Existing Tests and Test Harness Updates

- `tests/conftest.py`: extend `_dispose_test_local_storages` to record test-local `KernelStore.__init__` calls on the test's thread and, on teardown before awaiting `stopped`, `await store.close()` for each unclosed store whose background task (if started) belongs to the test's running loop (never interfering with `VirtualFileSystem`'s background thread).
- `tests/models/test_kernel_rows.py`: update expected `names_to_drop()` to `("vfs_call_subjects", "vfs_calls", "vfs_kernel_meta")` and `KERNEL_FORMAT_VERSION == 2`; assert column/index shapes and `MAX_PRINCIPAL_ID_LENGTH` alignment.
- `tests/models/test_rows.py` & `tests/support/cursor_contract.py` & `tests/storage/database/test_versions.py:303`: update `SCHEMA_FORMAT_VERSION == 39`; update `test_the_trash_history_tables_key_their_changes_and_index_all_four_lookups` (`:264-286`) and `test_the_rights_history_tables_key_their_changes_and_index_their_subjects` (`:315-370`) for `call_id` and `ix_vfs_trash_history_call`; add `vfs_versions.c.call_id` and `ix_vfs_versions_call` assertions while keeping `vfs_versions` body columns last.
- `tests/support/kernel_store.py:3`: update stale comment ("The store's one table, `vfs_kernel_meta`").
- `tests/base/test_kernel_store.py`:
  - `test_records_in_memory_beside_a_database_mount_warn_once` (`:110-131`): assert the once-only warning across `add_mount` + `await store.drain()` and subsequent commits without clearing `caplog` after a logged verb already flushed.
  - `test_a_first_touch_in_hand_at_close_starts_no_further_try` (`:274-316`): seed `/a.txt` via a direct `SQLiteStorage` (or close a seeding kernel and open a fresh `AsyncVirtualFileSystem` on the existing database file without calling a verb before installing the seam) so `store` is genuinely untouched when `store.commit(nothing)` runs.
- `tests/kernel_store/test_store.py`:
  - `test_a_file_system_that_keeps_no_record_makes_no_file` (`:147`): verify an unused `KernelStore` opens zero connections beside a SQLite mount file (prior to Part 8's `log=False`, `AsyncVirtualFileSystem.write` writes a call record behind).
  - `test_a_store_of_another_format_is_refused_and_named` (`:289-322`): enable `caplog.set_level` before `fs.write` and assert unused prefixes (`vfs_session`, `vfs_job`, `"prefix"`) do not appear while real table names (`vfs_call_subjects`, `vfs_calls`, `vfs_kernel_meta`) do.
  - `test_the_refusal_of_another_format_names_each_engines_remedy` (`:651`): update expected table list to `vfs_call_subjects, vfs_calls, vfs_kernel_meta`.
  - `test_a_store_commit_waits_for_the_mount_writer_and_then_lands` (`:196`), `test_a_mount_read_returns_while_the_store_writer_is_held` (`:240`), and `_CHILD` (`:1247`): `await store.drain()` after setup `fs.write(...)` before installing seams or recording statements.
  - `test_a_store_commit_behind_a_held_mount_writer_fails_as_unavailable` (`:218-238`): both `await store.drain()` after `:223` and snapshot `attempts = begins(sent)` immediately after the `pytest.raises` block (`:231`) before `gate.open()`.
- `tests/kernel_store/test_behind.py`:
  - `test_a_flush_behind_a_held_mount_writer_keeps_its_rows` (`:124`): `await store.drain()` after setup `fs.write(...)` before `without_waiting(store)` and `caplog.set_level`.
- `tests/kernel_store/test_destroy.py`:
  - `test_a_public_destroy_makes_no_kernel_table` (`:503`): verify `KernelStore.destroy_expired()` directly on a SQLite mount file with no kernel tables (until Part 8 adds `log=False`).
  - `test_a_failed_pass_is_a_warning_on_the_destroy` (`:518-551`): filter or capture the destroy-pass warning cleanly so a background `BehindWriter` flush warning triggered while `holder` is held before `finally: holder.release()` is not miscounted as a second destroy-pass warning.

### 11. Contract and Coverage Test Conventions

- In `tests/support/storage_contract.py`:
  - Guard database-only tests with `if not isinstance(storage, DatabaseStorage): pytest.skip(...)`, call `await storage.first_touch()`, and in `finally:` close ONLY `await fs._kernel_store.close()` (and any extra child mount created by the test), never `await fs.close()` (which would close the fixture-owned `storage`).
  - Mark `test_a_rights_change_and_a_trash_change_name_their_call` with `@needs("write", "delete", "grant", "set_posture")`.
  - In `test_a_write_adds_no_statement_for_its_call_id`, compare direct `storage.write(...)` without `call_scope` against `storage.write(...)` inside `call_scope(...)` after `settle_statistics()`, excluding `is_statistics_statement`.
  - In `test_an_overwrite_names_the_new_call_and_the_old_version_keeps_its_own`, cover `write`, `edit`, `copy(replace=True)`, `accept_body`, and damaged-head fallback archival (verifying archived prior rows keep their original `call_id` and `completed_fallback_row` writes `None`).
- In `tests/kernel_store/test_calls.py`:
  - In `test_a_days_calls_of_one_actor_read_the_actor_index` and `test_a_days_calls_for_one_subject_read_the_subject_index`, seed >= 2,000 calls across >= 20 actors/subjects and >= 7 days and run `ANALYZE` before `EXPLAIN QUERY PLAN` (SQLite) / `EXPLAIN` (Postgres), asserting `ix_vfs_calls_actor` / `ix_vfs_call_subjects_principal` with no `SCAN` / `Seq Scan` / `USE TEMP B-TREE`.
  - Add `test_the_call_log_reference_queries_run` executing every `sql` fence (binding `:call_id` with `ULIDKey()`) and the `python` snippet in `documentation/reference/call-log.md` on both SQLite and Postgres.
- 100%-coverage unit tests in `tests/test_call_log.py` and `tests/kernel_store/test_calls.py`: cover `insert_new_rows` empty-rows early return, `add_mount` fallback to `storage.name` and unnamed-storage error, `Signature.bind` `TypeError` fallback, `LOG_PATHS_CHARS` trimming loop and empty-after-trim `None`, `CallLog.finish` failure warning deduplication + `count_dropped`, `current_session_id` cross-kernel isolation, unlawful `client` filtering inside `call_log`, empty-version MCP client label, and `ulid_at` same-millisecond strictly-rising order (including 80-bit carry branch).

## Execution Steps

1. Write failing tests first (TDD) across `tests/test_call_log.py`, `tests/kernel_store/test_calls.py`, `tests/support/storage_contract.py`, `tests/mcp/test_serve.py`, `tests/models/test_kernel_rows.py`, `tests/models/test_rows.py`, and `tests/lint/test_code_shape.py`; run targeted pytest to verify failure before implementation.
2. Implement low-level modules: `src/vfs/call_ids.py`, `src/vfs/deadline.py` (`Stopwatch`), `src/vfs/authority.py` (`effective_caller`), `src/vfs/models/kernel_rows.py`, `src/vfs/kernel_store/store.py` (`insert_new_rows`, `count_dropped`, `_format_refusal`), `src/vfs/kernel_store/calls.py`, and `src/vfs/kernel_store/__init__.py`.
3. Implement `src/vfs/call_log.py`, wire `src/vfs/base.py`, `src/vfs/session.py`, and `src/vfs/mcp/serve.py`.
4. Implement mount `call_id` columns and writers in `src/vfs/models/rows.py`, `versions.py`, `acceptance.py`, `rights_history.py`, and `trash_history.py`.
5. Write `documentation/reference/call-log.md` and update `documentation/navigation.json`, `documentation/reference/rights-history.md`, and `documentation/reference/trash-history.md`.
6. Update `tests/conftest.py` and existing tests listed in §10, and verify across:
   - `ruff check src/ tests/`, `ruff format --check src/ tests/`, `ty check src/ tests/`
   - `scripts/docs.sh export` + `tests/scripts/test_docs_site.py` + `tests/scripts/test_docs_export.py` + `tests/lint/` (note: local Bun 1.2.14 cannot run `scripts/docs.sh check` against `lockfileVersion: 2`; CI's `Docs site` workflow runs the full build)
   - `tests/test_call_log.py`, `tests/kernel_store/`, `tests/models/`, `tests/mcp/test_serve.py`, `tests/test_sync.py`, `tests/test_params.py`, `tests/base/`, `tests/shell/`, `tests/results/test_answers.py`, `tests/storage/database/test_versions.py`, `tests/storage/database/test_writes.py`, `tests/storage/database/test_trash.py`, `tests/storage/database/test_rights.py`
   - Cross-engine `tests/storage/test_conformance.py` and `tests/kernel_store/test_calls.py` against live PostgreSQL 19 (`asyncpg` and `psycopg`), SQLite, and Memory (including slow 10,000-file write `call_id` test)
   - Statement coverage check (100% on all new and modified lines in `src/vfs/`)

## Verification

- Every test mandated by Part 5 passes on SQLite, and every kernel-store and storage-contract test also passes on live PostgreSQL 19 (`asyncpg` and `psycopg`).
- `test_a_flush_of_1024_calls_sends_two_statements` confirms 2 statements (1 for `vfs_calls`, 1 for `vfs_call_subjects`) at 1,024 calls across SQLite, `asyncpg`, and `psycopg`.
- `EXPLAIN QUERY PLAN` (SQLite) and `EXPLAIN` (PostgreSQL 19) confirm `ix_vfs_calls_actor` and `ix_vfs_call_subjects_principal` are used for single-day actor/subject queries, and `ix_vfs_versions_call` serves version-by-call lookups.
- 10,000-file write stamps all 10,000 `vfs_versions` rows with one `call_id` with zero extra mount statements (`test_a_write_adds_no_statement_for_its_call_id`).
- `test_the_call_log_reference_queries_run` executes every SQL and Python fence in `documentation/reference/call-log.md` on SQLite and PostgreSQL 19 (`asyncpg` and `psycopg`).
- Zero `ResourceWarning` or unhandled thread exceptions across `tests/base/`, `tests/results/`, `tests/shell/`, and `tests/test_params.py`.
- Zero `ruff`, `ruff format`, or `ty` errors across `src/` and `tests/`; 100% statement coverage on all new and modified files in `src/vfs/`.
