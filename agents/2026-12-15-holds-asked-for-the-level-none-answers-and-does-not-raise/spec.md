# `holds` asked for the level `none` answers, and does not raise

A draft, written on 2026-12-15 and revised on 2026-12-21 against `a-tool-is-a-file-a-grant-names-and-exec-runs` at `6d7d7138`. Kind: fix; flags: touches the database storage backend (`DatabaseStorage.holds`), `SupportsHolds` protocol docstring, and `GrantsContract`, and needs `scripts/ci.sh`, `scripts/docs.sh check`, and the Postgres conformance legs. It was built on 2026-12-21 in `1c81c540`. It serves no story of [the ten specs](../2026-12-08-ten-specs-stand-between-the-tree-and-0-1-0/work.md); it records a fault found by [the review of part 3](../2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/plan-reviews/part-3-plan-review.md) of the tool spec, finding M3, which that part does not fix.

## The outcome wanted

A ready storage asked `holds(path, level="none")` answers a successful `Outcome` (`ops=(HOLDS,)`, `errors=[]`) for every caller and every path without opening a database session, checking out a connection, or issuing any SQL statement, while an unready storage still answers its own refusal. Today the call raises `KeyError('none')` for every resolvable caller on a ready storage.

## Builds on

- **`SupportsHolds.holds`**, built on `dev`: one caller, one level, one path, with `level: Rung` (`src/vfs/storage/protocol.py:695-722`).
- **`DatabaseStorage.holds`**, built on `dev` and exported on `documentation/reference/python-api/storage.md:18`: dispatches `held` through `_execute_as` -> `_rows` (`src/vfs/storage/backends/database/backend.py:1443-1448`, `:2245-2264`).
- **`SupportsRungsAt` / `rungs_at`**, built on `dev` and this branch by part 3 of the tool spec (`src/vfs/storage/protocol.py:730-756`, `src/vfs/storage/backends/database/rights_reads.py:79-124`, `tests/support/grants_contract.py:1435-1500`): short-circuits empty/trivial work after `ensure_ready()` before opening a session.
- **`Rung`**, built on `dev`: six values (`RUNGS`), of which `none` is the lowest (`src/vfs/ops.py:335`).
- **The compiled rights**, built on `dev`: `Resolution` holds one `Rights` for each of the five grantable rungs (`src/vfs/storage/backends/database/rights.py:194-235`; `GRANTABLE_LEVELS`, `src/vfs/storage/grants.py:79`).

## What the code does today

Checked on 2026-12-21 at `0e7d237a` / `6d7d7138`.

- **`holds` at `none` raises `KeyError('none')` for resolvable callers on a ready storage.** `holds(path=Path("/x"), level="none", authority=...)` raises `KeyError: 'none'` at `src/vfs/storage/backends/database/rights.py:1194` -> `rights.py:235` for `SYSTEM`, `authority=None`, a named caller, an anonymous caller, and a two-subject caller. An unready storage already refuses with `ErrorKind.unavailable` (`ops=('holds',)`), and a caller whose groups exceed `MAX_GROUP_DEPTH` returns `ErrorKind.authority_budget`.
- **Running inside `_execute_as` -> `_rows` opens a Postgres transaction even if `held` returns early.** On SQLite, `op_execution_options` is `{}` so an early return in `held` takes zero checkouts, but on Postgres `op_execution_options` is `{'isolation_level': 'REPEATABLE READ'}` (`src/vfs/storage/backends/database/dialects.py:537`), so entering `_rows` (`backend.py:2262-2264`) checks out a pooled connection and emits `BEGIN` / `ROLLBACK` before `held` runs.
- **The type admits `"none"`, while no `src/` caller passes it.** `holds` declares `level: Rung`, and the two `src/` call sites (`src/vfs/mounts.py:418` at `read_write`, `src/vfs/base.py:6470` at `VERB_RUNGS[op]`) never pass `"none"`.

## The problem

A public method of a storage protocol raises an unhandled `KeyError` on a value its own signature admits, violating Constitution Article 2 §1 and AGENTS.md ("Code smells"). Because of this fault, `GrantsContract::test_rungs_at_agrees_with_holds_at_every_grantable_rung` skips `"none"`, leaving `holds` and `rungs_at` untested for agreement across the full six-rung ladder.

## Decisions

Ruled on 2026-12-21.

### 1. `holds(path, level="none")` succeeds on a ready storage for every caller at every path.

Reason: `none` is the bottom of the ladder (`LEVEL_RANK`, `src/vfs/storage/grants.py:85`), every rung held is at or above it, and succeeding agrees with `rungs_at` across all six `RUNGS` (`holds(path, level)` succeeds iff the rung held is at or above `level`).

### 2. Short-circuit `level == "none"` in `DatabaseStorage.holds` right after `await self._host.ensure_ready()`, before `_execute_as` / `_rows`.

In `src/vfs/storage/backends/database/backend.py:1443-1448`, when `level == "none"`, check `if (refusal := await self._host.ensure_ready()) is not None: return refused(HOLDS, refusal, answer=Outcome)` and otherwise unconditionally return `Outcome(ops=(HOLDS,))` (never calling `self._host.take_advisories`, which is exclusively for public mutating verbs at `engine.py:438-454`, and taking zero session creation, zero pool checkout, and zero SQL statements on both SQLite and Postgres). Reason: matching `rungs_at_paths` (`rights_reads.py:96-102`) avoids checking out a Postgres connection or starting a `REPEATABLE READ` transaction, preserves queued mutating-verb advisories and `errors == []`, ensures an unready storage still refuses with `unavailable`, and lets a caller whose groups exceed `MAX_GROUP_DEPTH` succeed at `none` because the answer depends on no stored fact.

### 3. Leave `Resolution.at` strict.

`Resolution.at` (`src/vfs/storage/backends/database/rights.py:235`) keeps raising on rungs outside `GRANTABLE_LEVELS`. Reason: it is internal and every other caller passes a grantable rung by construction; a fallback there would mask bugs elsewhere.

### 4. Document the `none` contract on both class `SupportsHolds` and exported `DatabaseStorage.holds`.

Add to both class `SupportsHolds` (`src/vfs/storage/protocol.py:701-714`) and `DatabaseStorage.holds` (`src/vfs/storage/backends/database/backend.py:1444`): ``Asked for ``none`` on a ready storage, every caller succeeds at every path.`` Reason: protocol implementers read class `SupportsHolds` (whose `holds` method is stub-only), while users read `DatabaseStorage.holds` on `documentation/reference/python-api/storage.md:18`, and scoping to "a ready storage" agrees with Decision 2's unready refusal.

### 5. Rename and widen the `rungs_at` agreement contract test to all six `RUNGS`.

Rename `GrantsContract::test_rungs_at_agrees_with_holds_at_every_grantable_rung` (`tests/support/grants_contract.py:1435-1500`) to `GrantsContract::test_rungs_at_agrees_with_holds_at_every_rung` and widen it to test agreement across all six `RUNGS` (including `"none"`). Reason: `rungs_at` is built on `dev`, and proving agreement across every value of `Rung` pins Decisions 1 and 2 on every conformance leg.

## Left as it is

- `grant_refusal`, its signature, and its three refusals.
- The six test doubles implementing `holds` (`tests/support/base_doubles.py:247`, `tests/base/test_mount_authority.py:264`, `:284`, `tests/base/test_root_layout.py:447`, `tests/storage/test_protocol.py:564`, `tests/mcp/test_serve.py:3432`).

## Tests

Written first and seen failing, then verified with `scripts/ci.sh`, `scripts/docs.sh check`, and the Postgres conformance legs (`TestMemoryConformance`, `TestSqliteConformance`, `TestPostgresConformance`, `TestPostgresPsycopgConformance`):

- `GrantsContract::test_holds_at_none_succeeds_for_every_caller` (`tests/support/grants_contract.py`): for `SYSTEM`, `authority=None`, a named caller, an anonymous caller, and a two-subject caller, at a stored path, an absent path, a path beneath a `none` posture, and (when `isinstance(storage, SupportsSessionFolders)`) a path beneath sealed `/tmp` for both an outside caller and a session caller, `holds(path, "none")` returns `Outcome` with `success is True`, `ops == (HOLDS,)`, and `errors == []`.
- `GrantsContract::test_rungs_at_agrees_with_holds_at_every_rung` (renamed and widened from `tests/support/grants_contract.py:1435`): `rungs_at` and `holds` agree across all six `RUNGS` on every conformance leg.
- `tests/storage/database/test_rights.py::test_holds_at_none_reads_nothing`: with `recorded(storage)` and a SQLAlchemy `checkout` listener attached after a warm call, `holds(path, "none")` issues zero SQL statements and zero connection checkouts on SQLite and Postgres (and under simulated non-empty `op_execution_options`) for `SYSTEM`, a named caller, and an anonymous caller.
- `tests/storage/database/test_rights.py::test_holds_at_none_refuses_unready_storage_and_succeeds_past_group_depth`: an unready `DatabaseStorage` refuses `holds(path, "none")` with `ErrorKind.unavailable` (`ops == (HOLDS,)`) for `SYSTEM`, named, and anonymous callers, while a ready storage succeeds at `none` for a caller whose group nesting exceeds `MAX_GROUP_DEPTH`.

## Scope

In: `src/vfs/storage/backends/database/backend.py` (`DatabaseStorage.holds` short-circuit and docstring), `src/vfs/storage/protocol.py` (class `SupportsHolds` docstring), `tests/support/grants_contract.py`, and `tests/storage/database/test_rights.py`.

Out: `src/vfs/storage/backends/database/rights.py`, `src/vfs/storage/backends/database/rights_reads.py` (`held` is no longer reached for `"none"`), and test doubles.

## One line

`DatabaseStorage.holds(path, level="none")` checks `ensure_ready()` and returns a successful `Outcome` with zero connection checkouts or SQL statements, documented on both protocol and backend and pinned across all six `RUNGS`.
