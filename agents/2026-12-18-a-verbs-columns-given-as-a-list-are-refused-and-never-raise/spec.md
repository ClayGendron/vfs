# A verb's `columns` accepts a set or sequence of strings, normalized to `frozenset`, and never raises

A draft, written on 2026-12-18 and revised on 2026-12-21 against `a-tool-is-a-file-a-grant-names-and-exec-runs` at `6d7d7138`. Kind: fix; flags: changes the public Python API signature of the eight `columns`-taking read verbs across all five faces, needs `scripts/ci.sh` and `scripts/docs.sh check`, needs no database engine legs, and is parallel-safe apart from overlapping edits to `src/vfs/params.py` and `src/vfs/base.py`. It was built on 2026-12-21 in `6991d5c0`. It records a fault found when `tests/base/test_tools.py` was restated to the stored entries of `/bin`.

## The outcome wanted

Every read verb taking `columns` (`read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse`) accepts any `collections.abc.Set[str]` (including `frozenset`, `set`, and `dict_keys`) or non-string/bytes `Sequence[str]` (including `list`, `tuple`, and `UserList`), normalizes it once to `frozenset[str]` at the router boundary before dispatching to any storage or view, refuses any other shape (including bare `str`, `bytes`, `Mapping`, `dict_values`, generators/iterators, and non-string items) with `vfs.invalid`, and never lets a `TypeError` or `ExceptionGroup` cross the public boundary.

## Builds on

- Landed at `6d7d7138`: the parameter ingress table (`src/vfs/params.py`), step builder (`src/vfs/steps.py`), router parameter gate (`src/vfs/base.py:6083`), router views (`src/vfs/views.py`, `src/vfs/mcp_servers/`), and the `/bin` stored-entry restatement (`bc1fcbc0`).
- Overlapping active unbuilt drafts touching `src/vfs/params.py`, `src/vfs/base.py`, and `src/vfs/steps.py` (coordinate if built concurrently): [a sequence argument takes what its annotation admits](../2026-12-07-a-sequence-argument-takes-what-its-annotation-admits/spec.md) (parallel alignment for `str_seq`/`path_seq`), [a verb's arguments are stated once](../2026-12-12-a-verbs-arguments-are-stated-once/spec.md), [a policy is shown the objects the storage is handed](../2026-12-12-a-policy-is-shown-the-objects-the-storage-is-handed/spec.md), and [a line refuses a wrong-typed argument as every verb does](../2026-12-07-a-line-refuses-a-wrong-typed-argument-as-every-verb-does/spec.md).

## What was found

Checked at `0e7d237a` / `6d7d7138` across all eight `str_set` parameters in `vfs.params.PARAMS` (`columns` on `read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse` — the only `str_set` or set-annotated verb parameters):

- `_check_str_set` (`src/vfs/params.py:475-478`) and `OneBody` (`src/vfs/params.py:602`) explicitly admit `(frozenset, set, tuple, list)`, yet nothing converts `list` or `tuple` to a `frozenset` before routing.
- Passing `columns=["can_read"]` or `columns=("can_read",)` succeeds on `/mcp` views, `ls("/dev")`, and `stat("/dev/null")`, and `steps.build` coerces a `list` to `frozenset`, whereas stored paths and `read("/dev/null")` raise unhandled exceptions:
  - `stat` and `ls`: `TypeError: unsupported operand type(s) for &: 'list' and 'frozenset'` (or `'tuple'`) at `src/vfs/storage/backends/database/caller_rights.py:46`.
  - `read`, `read(..., range=...)`, `tree`, `grep`, `search`, `traverse`, and unscoped `glob`: `TypeError` at `src/vfs/storage/backends/database/reads.py:160`.
  - `read(..., version=1)`: `TypeError` at `src/vfs/storage/backends/database/version_reads.py:690`.
  - Scoped `glob("*", paths=["/d"], ...)`: `ExceptionGroup` wrapping both `caller_rights.py:46` and `reads.py:160` at `src/vfs/exceptions.py:121`.
  - `read("/dev/null", columns=["content"])`: `TypeError: unsupported operand type(s) for |: 'list' and 'set'` at `src/vfs/views.py:339`.
- MCP wire ingress (`src/vfs/mcp/schemas.py:715-729`, `_parse_str_set`) already parses JSON arrays into `frozenset[str]` (refusing duplicate items on the wire) and is unaffected.

## The problem

The parameter gate admits lists and tuples, the annotations declare `frozenset[str] | None`, and downstream storage and view code assumes a set, so valid-looking calls like `grep("needle", columns=["content"])` crash with `TypeError` or `ExceptionGroup` on stored paths and `read("/dev/null")` while succeeding on `/mcp` and `stat("/dev/null")`. Constitution Article 2 §1 forbids unhandled exceptions crossing the public boundary, and Article 4 forbids backend-dependent behaviour between router views and storages.

## Decisions

Ruled on 2026-12-21.

### 1. `_check_str_set` and `OneBody` admit any `collections.abc.Set[str]` or non-string/bytes `Sequence[str]`, refusing all other types with `vfs.invalid`.

In `src/vfs/params.py:475-478` (`_check_str_set`) and `:602` (`OneBody`), import `Sequence` and `Set as AbstractSet` from `collections.abc` and accept `isinstance(value, AbstractSet)` (which covers `frozenset`, `set`, and set views such as `dict_keys`) or `(isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray, memoryview)))`, then check every item is a `str` via `_check_items`. Refuse bare `str`, `bytes`, `bytearray`, `memoryview`, `Mapping`, `dict_values`, generators, iterators, and non-string items with `f"{op} {spec.name} must be a set or sequence of strings, got {type(value).__name__}"`. Reason: matches the parallel direction of [2026-12-07-a-sequence-argument-takes-what-its-annotation-admits](../2026-12-07-a-sequence-argument-takes-what-its-annotation-admits/spec.md), keeps runtime checks 100% consistent with the static `Set[str] | Sequence[str]` annotation (including `dict_keys`), keeps MCP/JSON list ergonomics and `steps.build` working uniformly across storages and views, and rejects bare strings (`"content"` cannot silently split into characters) and unbounded generators (preventing event-loop hangs).

### 2. Normalize `columns` once to `frozenset[str] | None` at the router boundary after `_gate_params`.

Keep `_gate_params` (`src/vfs/base.py:6083`) as a pure validator returning `ResultError | None`. Add a shared helper `normalize_columns(columns: AbstractSet[str] | Sequence[str] | None) -> frozenset[str] | None` in `src/vfs/params.py` (returning `None`, existing `frozenset`, or `frozenset(columns)` — collapsing duplicates in Python sequences, while MCP wire ingress `_parse_str_set` keeps its own JSON-schema duplicate check), and call it once right after `_gate_params` succeeds in each of the eight verb methods on `AsyncVirtualFileSystem` (`read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search`, `traverse`). Also sync `call["columns"] = columns` across all eight verbs (and update `traverse`'s pre-built `kwargs["columns"]` at `src/vfs/base.py:3467`) so policies, steps, and call logs observe the normalized `frozenset`, keep `view_columns` (`src/vfs/base.py:5299-5300`) narrowing `raw_columns` from untyped `**kwargs` cleanly to `frozenset[str] | None`, and keep `steps.py`'s `columns` coercion aligned with `normalize_columns`. Reason: parsing once at the boundary guarantees every storage backend, policy hook, `views.py:339`, `caller_rights.py:46`, `reads.py:160`, `version_reads.py:690`, and `/mcp` view always receives `frozenset[str] | None` without duplicating conversion logic inside storages.

### 3. Widen `columns` annotations across all five public faces (and `GuardedVerbs.read`) to `AbstractSet[str] | Sequence[str] | None` via `collections.abc.Set as AbstractSet`; keep storage protocols on `frozenset[str] | None`.

Import `from collections.abc import Sequence, Set as AbstractSet` under `if TYPE_CHECKING:` (matching `ruff` `UP035` and spelled identically across async and sync twins for `tests/test_sync.py:102-114`), and update the `columns` parameter annotation on all eight verbs across `AsyncVirtualFileSystem` (`src/vfs/base.py`), `VirtualFileSystem` (`src/vfs/sync.py`), `AsyncSession` (`src/vfs/session.py`), and `Session` (`src/vfs/sync_session.py`), plus `GuardedVerbs.read` (`src/vfs/session_guard.py:78`) and `SessionGuard.read` (`src/vfs/session_guard.py:292`, the sole typed `columns` method on `SessionGuard`), to `AbstractSet[str] | Sequence[str] | None`. Storage protocol methods (`src/vfs/storage/protocol.py`, `src/vfs/storage/backends/database/backend.py`) remain `frozenset[str] | None`. Reason: the type checker admits every shape the runtime gate accepts and refuses bare strings or non-string containers, async/sync twin signatures stay byte-identical, `ty check` passes on `session_guard.py:300`, and the internal storage seam stays strictly typed to the normalized `frozenset`.

### 4. Align stale test names and check documentation.

Update `tests/base/test_tools.py:818,886` (`test_wire_ceilings_glob_point_roots_locate_posture_and_columns`) to exercise `list`, `tuple`, `set`, and `frozenset` columns on `/bin` as well, and verify `documentation/how-to/expose-over-mcp.md:176` and exported verb docstrings via `scripts/docs.sh check`. Reason: removes stale comments and ensures exported reference signatures match the widened annotations.

## Tests

Written first and seen failing, then verified with `scripts/ci.sh` and `scripts/docs.sh check`:

- `tests/test_params.py::test_columns_accepts_sets_and_sequences_and_refuses_other_shapes`: pins `_check_str_set`, `OneBody`, and `normalize_columns` across admitted shapes (`frozenset`, `set`, `dict_keys`, `list`, `tuple`, `UserList`, empty containers, duplicate items in a list collapsed to `frozenset`) and refused shapes (`str`, `bytes`, `bytearray`, `dict`, `dict_values`, generator, `int`, and non-string items) with zero storage calls.
- `tests/base/test_dispatch.py::test_all_eight_verbs_accept_sequence_and_set_columns_without_raising`: runs all eight verbs (`read`, `read` with `range`, `read` with `version=1`, `read("/dev/null")`, `stat`, `ls`, `tree`, `glob` scoped and unscoped, `grep`, `search`, `traverse` returning `Graph`) with `list`, `tuple`, `UserList`, `set`, `dict_keys`, and `frozenset` columns, asserting identical results to `frozenset`, normalized `frozenset` in policy consultation, and zero `TypeError`/`ExceptionGroup` raises; plus sync (`VirtualFileSystem`) and session (`AsyncSession`, `Session`) facade checks.
- `tests/base/test_tools.py::test_wire_ceilings_glob_point_roots_locate_posture_and_columns`: restored to cover `list`, `tuple`, `set`, and `frozenset` columns.
- `tests/test_steps.py`: verifies `steps.build` stays aligned with the admitted set/sequence shapes.

## Scope

In: `src/vfs/params.py`, `src/vfs/steps.py`, `src/vfs/base.py`, `src/vfs/sync.py`, `src/vfs/session.py`, `src/vfs/sync_session.py`, `src/vfs/session_guard.py`, `tests/test_params.py`, `tests/test_steps.py`, `tests/base/test_dispatch.py`, and `tests/base/test_tools.py`.

Out: `src/vfs/storage/` (already takes `frozenset[str] | None`), `src/vfs/views.py` (fixed automatically by router normalization), `src/vfs/mcp/schemas.py` (already parses JSON arrays to `frozenset`), and `str_seq`/`path_seq` parameters (tracked in `2026-12-07-a-sequence-argument-takes-what-its-annotation-admits`).

## Not checked

- Postgres was not run; no storage SQL changes. Every parameter in `vfs.params.PARAMS` at `6d7d7138` was checked: only `columns` on `read`, `stat`, `ls`, `tree`, `glob`, `grep`, `search`, and `traverse` has kind `str_set` or a set annotation.

## One line

All eight `columns`-taking read verbs accept `collections.abc.Set[str] | Sequence[str]` (excluding `str`/`bytes`), normalize once to `frozenset[str]` at the router boundary, refuse other shapes with `vfs.invalid`, and never raise `TypeError` or `ExceptionGroup`.
