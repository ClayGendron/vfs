# Part 7 Implementation Plan: What Was Asked and Printed

Plan for implementing [Part 7 of Spec 2](../part-7-a-row-holds-what-its-call-was-asked-and-what-it-printed-and-never-a-body.md) ("A row holds what its call was asked and what it printed, and never a body") on branch `every-call-is-a-row-and-a-rights-or-trash-change-keeps-its-callers-name`.

## Scope and Ownership

Every change stays strictly downward on the import ladder in `tests/lint/test_code_shape.py` with zero allowlist edits, zero SQLAlchemy imports in `call_log.py`, and zero schema or format-version changes (Part 5 already declared all 36 columns of `vfs_calls` and Part 6 pinned `KERNEL_FORMAT_VERSION = 3`):

- `src/vfs/ops.py` (rung 1): declare `LOGGED_TEXT` (19 kept `str` parameters across 11 ops) and `SIZED_TEXT` (`write.content`, `edit.old`, `edit.new`) as `Final[dict[Op, frozenset[str]]]`.
- `src/vfs/kernel_store/calls.py` (rung 13): add `storable(text: str) -> str`, replacing every NUL (`\x00`) and unpaired surrogate (`\ud800`–`\udfff`) with `U+FFFD` (`\ufffd`) after unwrapping `str` subclasses via `str.__str__`.
- `src/vfs/call_log.py` (rung 15): add `LOG_TEXT_CHARS = 8_192`, bounded JSON argument encoding by exhaustive `ParamKind` dispatch plus a 4-method non-op table (importing `EntryRow` from `vfs.models`, `PermissionMap` from `vfs.permissions`, and `is_vid` from `vfs.vid`, all strictly downward), `line`/`stdout`/`stderr`/`stdout_chars`/`stderr_chars` capture for `cli` and `exec`, `error_message` vocabulary/engine-error/multi-match-edit/raise filtering, single-entry `version`/`vid` extraction via `_OutcomeSummary(NamedTuple)`, `storable` on `error_kind` and all text columns, `log_text: bool = True` toggle, and backpressure text shedding at `waiting_count >= 1_024` (`FLUSH_ROWS`).
- `src/vfs/base.py` (rung 17) and `src/vfs/sync.py` (rung 20): add `log_text: bool = True` to `AsyncVirtualFileSystem.__init__` and `VirtualFileSystem.__init__`, validate `isinstance(log_text, bool)`, forward to `CallLog`, add the `log_text` docstring line on `AsyncVirtualFileSystem`, and add one sentence to `destroy`'s docstring explaining that printed text stored in `vfs_calls` outlives `destroy` of the file.
- `documentation/reference/call-log.md`: rewrite paragraph 1 in Part 7's exact five-point order, preserve the existing overview facts (four tables, one filesystem per process, behind writes, atomic `call_id` joins) in paragraph 2, note backpressure text shedding past 1,024 waiting rows under `## What the record does not say`, and update the ten `vfs_calls` column descriptions (`arguments`, `line`, `stdout`, `stderr`, `error_message`, `stdout_chars`, `stderr_chars`, `clipped`, `version`, `vid`).
- Tests:
  - `tests/test_ops.py`: add the two declaration-drift tests.
  - `tests/test_call_log.py`: update `test_a_read_is_a_row_and_a_refused_call_is_a_row` (lines 314–328) to assert the populated `arguments` and `error_message` values alongside the columns that remain null.
  - `tests/kernel_store/test_calls.py`: add `storable` unit coverage.
  - `tests/test_call_log_text.py`: define a local `place` fixture (mirroring `tests/test_call_log_losses.py`) and implement all 19 spec-named tests plus cross-face parity and defensive branch tests across SQLite and live PostgreSQL 19 (`asyncpg` and `psycopg`).

Out of scope for Part 7 (deferred to Parts 8 and 9): `log=False`, `log_lifetime`, in-memory root suppression, call-log destroyers, and Part 9's final reference-page query showcase and page-validator suite.

## Design Decisions

### 1. Kept text vs. body text declarations (`src/vfs/ops.py`)

Add two module constants in `src/vfs/ops.py`:

- `LOGGED_TEXT: Final[dict[Op, frozenset[str]]]`:
  - `"add_member"`: `frozenset({"group", "member"})`
  - `"glob"`: `frozenset({"pattern", "case_mode", "kind"})`
  - `"grant"`: `frozenset({"principal", "level"})`
  - `"grep"`: `frozenset({"pattern", "case_mode", "output_mode"})`
  - `"mkedge"`: `frozenset({"edge_type", "provenance"})`
  - `"remove_member"`: `frozenset({"group", "member"})`
  - `"revoke"`: `frozenset({"principal"})`
  - `"rmedge"`: `frozenset({"edge_type"})`
  - `"search"`: `frozenset({"query"})`
  - `"set_posture"`: `frozenset({"posture"})`
  - `"traverse"`: `frozenset({"method"})`
  (19 `str` parameters total.)
- `SIZED_TEXT: Final[dict[Op, frozenset[str]]]`:
  - `"edit"`: `frozenset({"old", "new"})`
  - `"write"`: `frozenset({"content"})`
  (3 `str` parameters total.)

Fail-closed rule in `call_log.py`: a `str` parameter of a routed op is serialized as text only if its name is present in `LOGGED_TEXT.get(op, _EMPTY_NAMES)`; any other `str` parameter (including `SIZED_TEXT` and any undeclared future `str` parameter) is serialized as its character count `{"chars": len(value)}`.

### 2. `storable(text)` (`src/vfs/kernel_store/calls.py`)

```python
_UNSTORABLE: Final = re.compile("[\x00\ud800-\udfff]")

def storable(text: str) -> str:
    """Replace each NUL byte and unpaired UTF-16 surrogate with U+FFFD."""
    return _UNSTORABLE.sub("\ufffd", str.__str__(text))
```

Properties:
- Unwraps hostile `str` subclasses via `str.__str__`.
- Replaces each `\x00` and each lone surrogate (`0xD800`–`0xDFFF`) 1-for-1 with `U+FFFD`, preserving exact character count (`len(storable(s)) == len(s)`).
- Leaves valid astral Unicode characters (such as emoji) untouched and always produces valid UTF-8 accepted by PostgreSQL (`asyncpg` and `psycopg`) and SQLite.
- Applied after cutting to `line`, `stdout`, `stderr`, `error_message`, `error_kind` (after slicing to 64 characters), and every string (keys, values, and type names) embedded inside `arguments`.

### 3. `arguments` JSON encoding, cross-face parity, and shrinking (`src/vfs/call_log.py`)

- **Cross-face default filtering**: `VirtualFileSystem` (`src/vfs/sync.py`) and `AsyncSession` (`src/vfs/session.py`) explicitly forward every default parameter to `AsyncVirtualFileSystem`. To keep `arguments` identical and compact across all four faces (`AsyncVirtualFileSystem`, `VirtualFileSystem`, `AsyncSession`, `Session`), `_wrap_method` precomputes `defaults = {name: p.default for name, p in signature.parameters.items() if p.default is not inspect.Parameter.empty}` once at decoration time. When selecting arguments to encode (from `bound.arguments` after `apply_defaults()`), skip `"self"`, skip `value is None`, and skip `name in defaults and type(value) is type(defaults[name]) and value == defaults[name]`.
  - Exact built-in type matching (`type(value) is type(default)`) guarantees untrusted `__eq__` overrides are never invoked while preserving semantically distinct empty values whose signature defaults are `None` (`exec(stdin=b"")`, `write(content="")`, `write(data=b"")`, `update_mount(deny_ops=())`).
  - When no arguments remain after skipping defaults, `None` values, and column-backed path/authority/request_key parameters, `arguments` is `None`.
- **Helper rules (hardened against untrusted inputs and `json.dumps` traps)**:
  - `_cut_text(raw, limit, state)`: unwraps `s = str.__str__(raw)`; if `len(s) <= limit`, returns `storable(s)`; else sets `state.cut = True` and returns `{"cut": storable(s[:limit]), "chars": len(s)}`.
  - `_type_tag(item, limit, state)`: returns `{"type": _cut_text(type(item).__name__, limit, state)}` so oversized dynamic class names obey Step 1 halving.
  - `_size_only(item, limit, state)`: returns `{"bytes": item.nbytes}` for `memoryview`, `{"bytes": len(item)}` for `bytes`/`bytearray`, `{"chars": len(item)}` for `str`, else `_type_tag(item, limit, state)`.
  - `_cut_key(key, limit, state)`: returns `_cut_text(key, limit, state)` for `str`, `_size_only(key, limit, state)` for `bytes`/`bytearray`/`memoryview`, else `_type_tag(key, limit, state)` (never `str(key)`).
  - `_encode_int(item)`: unwraps `n = int.__int__(item)`; if `n.bit_length() > 1_024`, returns `{"type": "int", "bits": n.bit_length()}` (preventing Python's `sys.int_max_str_digits == 4300` from crashing `json.dumps`); else returns `n`.
  - `_encode_float(item)`: unwraps `f = float.__float__(item)`; returns `f` when `math.isfinite(f)`, else `str(f)`.
  - `_encode_permission_map(item, limit, state)`: encodes `PermissionMap` as `{"default": _cut_text(item.default, limit, state), "overrides": {"length": len(item.overrides), "first": [[_cut_text(prefix, limit, state), _cut_text(perm, limit, state)] for prefix, perm in islice(item.overrides, LOG_PATHS)]}}`.
  - Small-set sorting: when encoding a `set`/`frozenset` with `len(item) <= LOG_PATHS` whose elements are all `str`, unwrap each element via `str.__str__` before sorting so hostile `__lt__` overrides are never invoked; when `len(item) > LOG_PATHS`, take `islice(item, LOG_PATHS)` without ever walking past 16 elements.
- **Exhaustive `ParamKind` dispatch** (routed ops in `PARAMS`): precompute `path_cols = {p for p in (shape.one, shape.target, shape.batch) if p is not None}` from `OP_PATHS[op]`. Helper `_encode_param(op, name, kind, item, path_cols, limit, state)` dispatches with `match kind:` over all 20 literals of `ParamKind` and terminates with `case _: assert_never(kind)` so adding a 21st `ParamKind` fails `ty check`:
  - `"path"`: return `_OMIT` when `name in path_cols`; otherwise encode via `_cut_text` (or `_type_tag` for non-`str`), preserving `restore.to`, `ls.after`, `tree.after`, `glob.after`, and `exec.cwd` in `arguments`.
  - `"str_seq"`: return `_OMIT` when `name in path_cols` (avoiding duplicating `glob.paths`, `grep.paths`, and `search.paths` already recorded in Part 5's `path`/`paths` columns); otherwise encode via the `str_seq`/`str_set` collection rule below.
  - `"path_seq" | "entries" | "pairs" | "edges" | "authority" | "request_key"`: return `_OMIT`.
  - `"bool"`: `bool(item)` if `isinstance(item, bool)` else `_type_tag(item, limit, state)`.
  - `"int"`: `_encode_int(item)` if `isinstance(item, int) and not isinstance(item, bool)` else `_type_tag(item, limit, state)`.
  - `"vid" | "version_key"`: `_cut_text(item, limit, state)` if `isinstance(item, str)` else `_type_tag(item, limit, state)`.
  - `"range"`: `[_encode_int(item[0]), _encode_int(item[1])]` if `isinstance(item, (tuple, list))` of length 2 containing two non-bool `int`s, else `_type_tag(item, limit, state)`.
  - `"str"`: if `name in LOGGED_TEXT.get(op, _EMPTY_NAMES)`: `_cut_text(item, limit, state)` if `isinstance(item, str)` else `_type_tag(item, limit, state)`; otherwise `_size_only(item, limit, state)`.
  - `"bytes"`: `_size_only(item, limit, state)`.
  - `"str_set"` (and non-path `"str_seq"`): if `isinstance(item, Collection)` and not `isinstance(item, (str, bytes, bytearray, memoryview, Mapping))`: take at most `LOG_PATHS` elements without walking past 16, encode each `str` via `_cut_text` and non-`str` via `_type_tag` -> `{"length": len(item), "first": [...]}`; else `_type_tag(item, limit, state)` (raw iterators/generators are never consumed).
  - `"vids"`: if `isinstance(item, Mapping)`: `{"length": len(item), "first": [[_cut_key(k, limit, state), _cut_text(v, limit, state) if isinstance(v, str) else _type_tag(v, limit, state)] for k, v in islice(item.items(), LOG_PATHS)]}`; else `_type_tag(item, limit, state)`.
  - `"str_map"`: if `isinstance(item, Mapping)`: `{"length": len(item), "first": [[_cut_key(k, limit, state), _size_only(v, limit, state)] for k, v in islice(item.items(), LOG_PATHS)]}` (environment values are never copied even when malformed); else `_type_tag(item, limit, state)`.
  - `"edits"`: if `isinstance(item, Collection)` and not `isinstance(item, (str, bytes, bytearray, memoryview, Mapping))`: `{"length": len(item), "first": [_encode_edit(e, limit, state) for e in islice(item, LOG_PATHS)]}`, where `EditOperation` maps to `{"old": _size_only(e.old, limit, state), "new": _size_only(e.new, limit, state), "replace_all": bool(e.replace_all)}` and any non-`EditOperation` maps to `_type_tag(e, limit, state)`.
  - `"dict"`: `_encode_tool_value(item, limit, state, depth=0)`:
    - `None`: `None`.
    - `bool`: `bool(item)`.
    - `int`: `_encode_int(item)`.
    - `float`: `_encode_float(item)`.
    - `str`: `_cut_text(item, limit, state)`.
    - `bytes | bytearray | memoryview`: `_size_only(item, limit, state)`.
    - `Mapping`: when `depth >= 2`, `{"type": _cut_text(type(item).__name__, limit, state), "length": len(item)}`; when `depth < 2`, `{"length": len(item), "first": [[_cut_key(k, limit, state), _encode_tool_value(v, limit, state, depth + 1)] for k, v in islice(item.items(), LOG_PATHS)]}`.
    - sized non-`str`/non-`bytes` `Collection`: when `depth >= 2`, `{"type": _cut_text(type(item).__name__, limit, state), "length": len(item)}`; when `depth < 2`, take at most `LOG_PATHS` elements (using small-set unwrapped sorting when applicable), returning `{"length": len(item), "first": [_encode_tool_value(v, limit, state, depth + 1) for v in items]}`.
    - any other value (including raw generators/iterators): `_type_tag(item, limit, state)`.
- **Four non-op logged methods** (table in `call_log.py`):
  - `cli`: omit `line`, `cwd`, `authority`; `stdin` -> `_size_only`; `limits` -> `_encode_tool_value(..., depth=0)`.
  - `add_mount`: omit `path`, `authority`; `storage` -> `_cut_text(type(item).__name__, limit, state)`; `parents`, `no_overlay`, `owned` -> `bool` rule; `posture` -> `_cut_text` (or `_type_tag`); `permissions` -> `_cut_text` if `str`, `_encode_permission_map` if `PermissionMap`, else `_type_tag`; `deny_ops` -> `str_seq` collection rule.
  - `remove_mount`: omit `path`, `authority` (yields `None`).
  - `update_mount`: omit `path`, `authority`; `permissions`, `deny_ops`, `no_overlay`, `refresh_caps` -> same rules as `add_mount`.
- **Fitting `LOG_TEXT_CHARS = 8_192`** (Decision 5):
  - Step 1: start with `limit = LOG_TEXT_CHARS`; on each pass instantiate a fresh `_CutState()`, build `out`, serialize `made = json.dumps(out, ensure_ascii=False, separators=(",", ":"), allow_nan=False)`. While `len(made) > LOG_TEXT_CHARS` and `limit > 64`, halve `limit //= 2` and repeat (at most 7 halvings: 8192 → 64).
  - Step 2: if `len(made) > LOG_TEXT_CHARS` still holds, maintain `omitted: set[str]` and loop while `len(made) > LOG_TEXT_CHARS`: compute `remaining = [k for k in out if k not in omitted]` (deterministic `out` order); if not `remaining`, return `(None, True)`; choose `longest` by maximum serialized length (breaking ties deterministically by first key in `remaining`), replace `out[longest] = {"omitted_chars": longest_len}`, add `longest` to `omitted`, set `state.cut = True`, and re-dump `made`.

### 4. `line`, `stdout`, `stderr`, `stdout_chars`, `stderr_chars` (Decision 6)

- `line`: when `verb == "cli"` and `isinstance(raw_line := arguments.get("line"), str)`:
  - When text is kept: unwrap `s = str.__str__(raw_line)`; if `len(s) > LOG_TEXT_CHARS`, set `clipped = True`; set `line = storable(s[:LOG_TEXT_CHARS])`.
  - When `log_text=False` or shed: `line = None`.
  - For every non-`cli` call (including verbs running inside a `cli` line): `line = None`.
- `stdout`, `stderr`, `stdout_chars`, `stderr_chars`: when `outcome_kind == "returned"` and `isinstance(answer, Run)` (covers both `cli` and `exec`):
  - Always unwrap `raw_out = str.__str__(answer.stdout)` and `raw_err = str.__str__(answer.stderr)`, setting `stdout_chars = len(raw_out)` and `stderr_chars = len(raw_err)` even when `log_text=False` or shed.
  - When text is kept: cut each independently at `LOG_TEXT_CHARS` (setting `clipped = True` if either exceeds `LOG_TEXT_CHARS`) and apply `storable`.
  - When `log_text=False` or shed: `stdout = None`, `stderr = None`.
  - For non-`Run` outcomes, raises, or cancellations: all four are `None`.

### 5. `error_message` filter and body-leak protection (Decision 7)

- Capture the raised exception in `_wrap_method`: `except BaseException as exc: outcome_kind = "raised"; answer = exc; raise`.
- Always sanitize `error_kind` via `storable(str.__str__(first_fatal.kind)[:_MAX_ERROR_KIND_LENGTH])`.
- When text is kept:
  - `outcome_kind == "raised"` and `isinstance(answer, BaseException)`: `raw_msg = type(answer).__name__` (never `str(answer)` or traceback); cut at `LOG_TEXT_CHARS` (setting `clipped = True` if longer) and apply `storable`.
  - `outcome_kind == "returned"` and `isinstance(answer, Outcome)` with `first_fatal is not None`:
    - Resolve `family = kind_family(str.__str__(first_fatal.kind))`.
    - Omit `error_message` if `family is None`, if `family in (ErrorKind.internal, ErrorKind.unsupported)`, if `family.value == ErrorKind.unavailable.value` or `family.value.startswith(f"{ErrorKind.unavailable.value}.")` (automatically failing closed on future `vfs.unavailable.*` members), or if `isinstance(first_fatal.data, Mapping)` and `ENGINE_ERROR_KEY in first_fatal.data`.
    - Otherwise take `raw_msg = str.__str__(first_fatal.message)`.
    - **Ambiguous `edit` multi-match body-leak guard**: `src/vfs/storage/replace.py` embeds ±3 lines of raw file content starting with `"\n\nMatch at line "` in `ErrorKind.invalid` multi-match refusals. When `verb == "edit"` and `family is ErrorKind.invalid`, strip everything from `"\n\nMatch at line "` onward (`raw_msg = raw_msg.partition("\n\nMatch at line ")[0]`), preserving the diagnostic summary (`"Invalid: Found N matches. Provide more context in old_string to identify a unique match."`) with zero quoted file body lines.
    - Policy refusals carry `ErrorKind.policy_denied` (`vfs.permission_denied.policy`), keeping `<reason> (policy <name>)`.
    - Cut at `LOG_TEXT_CHARS` (setting `clipped = True` if longer) and apply `storable`.
  - Otherwise (`ok`, `cancelled`, or excluded error kind/engine error): `error_message = None`.
- When `log_text=False` or shed: `error_message = None`.

### 6. Single-entry `version` and `vid` (Decision 9)

Replace `_outcome_fields`'s bare tuple with `_OutcomeSummary(NamedTuple)` carrying `status`, `error_kind`, `exit_code`, `rows`, `rows_changed`, `version`, `vid`, and `first_fatal`:
- On `isinstance(answer, Rows)` with `verb not in READ_OPS`, track `rows_changed` and `only_changed` in one pass over `answer.rows` (no extra allocation on 10,000-row batches).
- When `rows_changed == 1` and `isinstance(only_changed, EntryRow)` (true for `Change` and `EntryRow`, false for `EdgeChange`):
  - `version`: `int.__int__(raw_ver)` when `isinstance(raw_ver, int) and not isinstance(raw_ver, bool)` and `-(2**31) <= int.__int__(raw_ver) <= 2**31 - 1`, else `None`.
  - `vid`: `str.__str__(raw_vid)` when `is_vid(raw_vid)` (validating exact 20 lowercase hex chars so Postgres `VARCHAR(20)` can never reject a malformed storage `vid`), else `None`.
- When `rows_changed != 1` or `only_changed` is not an `EntryRow`, both `version` and `vid` are `None`.
- Both `version` and `vid` are always kept, including when `log_text=False` or when text is shed.

### 7. `log_text` and backpressure shedding (Decisions 10 & 11)

- `AsyncVirtualFileSystem.__init__` and `VirtualFileSystem.__init__` gain `log_text: bool = True` (validated via `if not isinstance(log_text, bool): raise TypeError(...)`, preserving `tests/test_sync.py`'s twin-signature check).
- `CallLog.__init__(self, store: KernelStore, *, log_text: bool = True)`.
- In `CallLog.finish`:
  - Always compute `stdout_chars`, `stderr_chars`, `version`, `vid`.
  - If `not self._log_text`: `arguments = line = stdout = stderr = error_message = None`, `clipped = False`.
  - Else if `self._account.waiting_count >= FLUSH_ROWS` (`1_024`, counting buffered and in-flight records): `arguments = line = stdout = stderr = error_message = None`, `clipped = True` (skipping text encoding and sanitization work under backpressure).
  - Else: compute all five text fields and `clipped` from the cut/omit flags.

### 8. Documentation updates

- `src/vfs/base.py`:
  - Add one line for `log_text` in `AsyncVirtualFileSystem`'s class docstring.
  - Add one sentence in `AsyncVirtualFileSystem.destroy`'s docstring stating that text printed by a shell line or program and kept in `vfs_calls` outlives `destroy` of the file.
- `documentation/reference/call-log.md`:
  - Rewrite paragraph 1 in Part 7's exact five-point order: (1) kept caller-typed text (line, pattern, query, tool arguments) including secrets typed there; (2) first 8,192 characters printed by a line or program including file text, outliving `destroy` and readable by table readers; (3) bodies passed to write/edit are never stored (size and version instead); (4) environment values are never stored; (5) `log_text=False` stores none of the text.
  - Relocate paragraph 1's existing overview facts (the four tables `vfs_calls`, `vfs_call_subjects`, `vfs_call_writers`, `vfs_call_losses`; one filesystem per process; behind writes; atomic `call_id` on `vfs_versions`, `vfs_trash_history`, `vfs_rights_history`) into paragraph 2, followed by the existing access/permissions paragraph.
  - Update the ten `vfs_calls` column descriptions (`arguments`, `line`, `stdout`, `stderr`, `error_message`, `stdout_chars`, `stderr_chars`, `clipped`, `version`, `vid`) while keeping names, types, nullability, query headings, and 64-character fence widths intact.
  - Add one sentence under `## What the record does not say` noting that while 1,024 or more records wait to flush, the five text columns are shed with `clipped` true.
- Keep all comments and docstrings in `src/vfs/` and `tests/` free of spec/part/decision citations and free of banned lint words (`monotonic` outside `CLOCK_READERS`, `sweep`/clock calls under `src/vfs/kernel_store/`).

## Test Plan (TDD — Failing Tests First)

1. `tests/test_ops.py`:
   - `test_every_str_parameter_is_declared_kept_or_a_body`: reads `PARAMS`, checks every `kind == "str"` parameter belongs to `LOGGED_TEXT` or `SIZED_TEXT`, and checks the two mappings are disjoint.
   - `test_no_declared_name_is_missing_from_its_op`: verifies every `(op, name)` in `LOGGED_TEXT` and `SIZED_TEXT` exists as a `kind == "str"` parameter on `PARAMS[op]`.
2. `tests/test_call_log.py`:
   - Update `test_a_read_is_a_row_and_a_refused_call_is_a_row` (lines 314–328) so it asserts the expected `arguments` (`None`, `'{"limit":1}'`, `None`, `None`, `'{"content":{"chars":4}}'`) and `error_message` (`None`, `None`, invalid path detail, invalid authority detail, `"Permission denied"`), while keeping the `None` assertion on `turn_id`, `job_id`, `line`, `stdout`, `stderr`, `stdout_chars`, `stderr_chars`, `version`, `vid`.
3. `tests/kernel_store/test_calls.py`:
   - Unit coverage for `storable()` (plain ASCII, astral emoji preserved, NUL replaced 1-for-1 with `U+FFFD`, lone high/low surrogates replaced 1-for-1 with `U+FFFD`, `str` subclass unwrapped, character length preserved).
4. `tests/test_call_log_text.py` (with a local `place` fixture mirroring `tests/test_call_log_losses.py` and parametrized across `BOTH_ENGINES` — SQLite + live PostgreSQL 19 `asyncpg` & `psycopg` — where applicable):
   - All 19 spec-named tests:
     1. `test_a_writes_content_is_written_as_its_size` (including `content`, `data`, `content=""`, `data=b""`, and `if_absent`)
     2. `test_an_edits_old_and_new_are_sizes_in_every_operation` (both `old`/`new`, multi-item `edits`, and ambiguous multi-match edit)
     3. `test_no_row_holds_a_body_for_any_op` (calls every op with a distinct marker in every body channel — `write.content`, `write.data`, `write.entries`, `edit.old`, `edit.new`, `edit.edits`, ambiguous multi-match `edit`, `exec.stdin`, `exec.env`, `cli.stdin` — and asserts the marker appears in no column of any row, `error_message` included)
     4. `test_a_greps_pattern_and_a_searchs_query_are_kept` (plus `restore(to=...)`, `ls(after=...)`, `exec(cwd=...)`, `grant`, `read` with `range`/`columns`, `add_mount`/`update_mount` with string `"read"` and `PermissionMap` `read_only(write=["/writable"])`, and verifying `glob`/`grep`/`search` `paths` are not duplicated into `arguments`)
     5. `test_a_collection_is_its_length_and_its_first_sixteen` (10,000-key `if_vids`, marked `slow`)
     6. `test_a_collection_is_not_walked_past_sixteen` (counting `Mapping` on a call where `params.py` fails before `_check_vids` plus `exec(arguments=counting)`, counting `Sequence`, large `frozenset` > 16, and raw generator never iterated)
     7. `test_a_tools_arguments_are_kept_as_given_one_level_deep` (scalars, strings, bytes/memoryview as size, depth-1 list/dict expanded up to 16, depth-2 collection collapsed to `{type, length}`, huge int `10**5000`, non-finite float valid JSON, bytes dict key, custom object `{type}`)
     8. `test_an_environments_values_are_sizes` (`exec.env` keeps names and char sizes only, never values, even with malformed values/keys)
     9. `test_arguments_over_the_bound_cut_their_text_and_keep_every_name` (20,000-char `grep` pattern keeps prefix and sibling args; oversized dynamic class name cut in Step 1; Step 2 `omitted_chars` when many keys exceed 8,192 even at 64-char cuts; tiny-bound fallback returning `(None, True)`)
     10. `test_arguments_are_always_valid_json` (including literal `'"cut":'` pattern keeping `clipped=False`, invalid argument types on refused calls, `10**5000`, non-finite floats, and PostgreSQL `::jsonb` parsing on the Postgres leg)
     11. `test_a_lines_text_and_each_stream_are_cut_at_the_bound_and_counted_whole` (exact boundary 8,192 `clipped=False` vs 8,193 `clipped=True`, independent `stdout`/`stderr` cutting, `stdout_chars`/`stderr_chars`, child verb `line is None`, `cli` with `stdin`/`limits`, and printed file text outliving `destroy`)
     12. `test_an_execs_output_is_kept_as_a_lines_is` (`exec` via a `SupportsExec` storage double returning `Run` with `stdout`/`stderr` under and over 8,192 chars, plus `line is None`)
     13. `test_an_engine_failures_message_is_not_kept_and_its_kind_is` (driver failure carrying `vfs.engine_error`, `vfs.internal`, `vfs.unsupported`, `vfs.unavailable.*`, legacy `vfs.backend_unavailable`, and `x.vendor.*` omit `error_message` while keeping `error_kind`; `vfs.not_found`/`vfs.invalid`/`vfs.permission_denied` keep `error_message`; `error_message` > 8,192 chars is cut with `clipped=True`)
     14. `test_a_raise_keeps_its_class_name_and_no_text` (raised exception with secret marker in its text records only class name in `error_message`, plus over-8,192-char exception class name clipped)
     15. `test_a_policys_refusal_keeps_its_reason_and_its_name` (`@policy` deny keeps reason and policy name in `error_message`)
     16. `test_a_nul_and_a_lone_surrogate_are_replaced_and_the_flush_lands` (NUL and lone surrogate in `pattern`, `cli` `line`, `exec` `stdout`/`stderr` via `SupportsExec` double, custom-error `error_message` and `error_kind`, and `exec.arguments`; lands with zero drops on SQLite and live PostgreSQL 19 `asyncpg` and `psycopg`)
     17. `test_a_one_file_change_names_its_version_and_a_batch_names_none` (`write`, `edit`, `delete` of one file populate `version` and `vid`; multi-file batch `write`, `unchanged` write, `mkedge` (`EdgeChange`), malformed storage `vid`/out-of-range `version`, and `read` hold `None`)
     18. `test_log_text_false_stores_no_text_and_keeps_the_counts` (both `AsyncVirtualFileSystem` and `VirtualFileSystem` with `log_text=False`: all 5 text columns `None`, `clipped=False` even while `>= 1,024` records wait, `stdout_chars`/`stderr_chars`/`rows`/`rows_changed`/`version`/`vid` kept, non-bool `log_text` rejected with `TypeError`)
     19. `test_text_is_shed_while_1024_records_wait_and_kept_below` (1,023 waiting keeps text; 1,024 waiting including a held flush in flight with empty buffer sheds all 5 text columns with `clipped=True` while keeping `stdout_chars`/`stderr_chars`/`version`/`vid`)
   - Additional focused unit coverage tests in `tests/test_call_log_text.py`:
     - Cross-face parity test verifying `AsyncVirtualFileSystem`, `VirtualFileSystem`, and `AsyncSession` record identical `arguments` for `read`, `write`, `grep`, `cli`, and `add_mount`.
     - Exhaustive defensive-branch unit test covering every fallback path (`assert_never`, malformed types for each `ParamKind` and non-op method, `memoryview`, non-`EditOperation` in `edits`, non-`str` `cli.line`, hostile `str`/`int`/`float` subclasses, empty-remaining Step 2 fallback) to hold 100.00% statement coverage with zero `# pragma: no cover`.

## Verification Plan

1. Write failing tests first and run them to confirm expected red failures.
2. Implement code and docs changes.
3. Verify:
   - `uv run --no-sync ruff check src/ tests/` (0 errors)
   - `uv run --no-sync ruff format --check src/ tests/` (0 drift)
   - `uv run --no-sync ty check src/ tests/` (0 errors, including `assert_never(kind)` exhaustiveness)
   - `scripts/docs.sh export` (clean API export; CI runs full `scripts/docs.sh check` with the SvelteKit app)
   - 100.00% statement coverage over `vfs.ops`, `vfs.kernel_store.calls`, and `vfs.call_log` via `pytest --cov=... --cov-fail-under=100` on SQLite (never combining `--cov` with Postgres)
   - Live PostgreSQL 19 (`asyncpg` and `psycopg`) + SQLite on `tests/test_call_log_text.py`, `tests/kernel_store/test_calls.py`, `tests/test_call_log.py`, and `tests/test_call_log_losses.py` (`-n 0`)
   - `tests/lint/`, `tests/test_ops.py`, `tests/test_sync.py`, `tests/base/test_kernel_store.py`, `tests/scripts/test_docs_site.py`, `tests/scripts/test_docs_export.py`.
