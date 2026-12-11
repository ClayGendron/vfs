# Code review: commit `825a654` (`SupportsAdmits.admits` and the 16 changing-verb judgements)

**Verdict: Not yet**

Commit `825a654` (`Extract 16 changing-verb judgements and add SupportsAdmits.admits (3A.1)`) cleanly extracts all 16 mutating-verb rights judgements into `src/vfs/storage/backends/database/judgements.py`, splits `restore_plan` and `destroy_plan` cleanly out of `trash.py`, aligns `chmod_rows` to lock-then-gate, preserves verb answers/statements, meets 100% line coverage on all new/modified `src/` lines, and passes `ruff`, `ty`, `tests/lint/test_code_shape.py`, and `scripts/docs_export.py`.

However, adversarial probing uncovered **two High findings** and **one Medium finding** that block landing:

1. **H1 (`judgements.py:552-558`)**: On 12 of the 16 changing verbs, `admits` runs `execute_read` (`ensure_ready()` + session open) *before* binding `**arguments` — mutating disk (creating and provisioning a fresh SQLite DB across 7 sessions) or opening a session on an initialized DB before raising `TypeError` on unexpected/missing kwargs.
2. **H2 (`tests/support/grants_contract.py:1737, 1888-1914`)**: `test_admits_agrees_with_each_verb_on_rights` leaves `/open_admit` at posture `"read"`, causing `destroy_head_expired_below_open` to short-circuit at `_posture_below_open` and never execute `destroy_plan`'s new `LIMIT 1` self-join query — leaving the only new SQL query in this commit untested on Postgres CI.
3. **M1 (`tests/storage/database/test_judgement_answers.py:114`)**: `_make_expired_head_world` writes the string `"read"` instead of `LEVEL_RANK["read"]` (`2`) into the `SmallInteger` column `vfs_entries.everyone_level`.

Layer map: ladder unchanged, allowlist unchanged.
Size: `judgements.py` 559 lines (new); `backend.py` 1,674 lines (-34 net); `trash.py` 981 lines (+32 net); no module crossed a lint boundary.

---

## Findings

### High

#### H1. `admits` calls `ensure_ready()` and opens DB sessions (provisioning untouched databases) before raising `TypeError` on bad kwargs for 12 of 16 verbs

- **Where:** `src/vfs/storage/backends/database/judgements.py:552-558`
- **What happens:**
  In `admit_op`, `write`, `destroy`, `add_member`, and `remove_member` unpack `**arguments` into their prelude/pure function before `execute_read`, so unexpected or missing keyword arguments raise `TypeError` with zero DB activity. For the remaining **12 verbs** (`edit`, `chmod`, `mkdir`, `mkedge`, `rmedge`, `delete`, `move`, `copy`, `restore`, `grant`, `revoke`, `set_posture`), `admit_op` passes a closure to `execute_read(op, run, Outcome)` (`DatabaseStorage._execute_as`) and only binds `**arguments` inside `run(session)`:
  ```python
  judge = _SESSION_JUDGES[op]

  async def run(session: AsyncSession) -> Outcome:
      judged = await judge(session, host, gate_for, who, **arguments)
      return Outcome(ops=(op,), errors=list(judged.refusals))

  return await execute_read(op, run, Outcome)
  ```
  Consequently:
  1. On an **untouched** `DatabaseStorage(url="sqlite+aiosqlite:///...")`, calling `await storage.admits(op, request_key="k", ...)` on any of those 12 verbs calls `ensure_ready()`, opens 7 sessions, **creates the SQLite file on disk and executes full schema-provisioning DDL**, and only then raises `TypeError` — violating both "writing nothing" and "raises `TypeError`, exactly as calling the storage method would" (spec decision 6).
  2. On an **initialized** storage, every unexpected/missing keyword call (`request_key="k"`, `trash_days=5`, `bogus=1`, or omitted required kwarg) opens 1 DB session before raising `TypeError`.
  3. If `ensure_ready()` fails (e.g. unprovisioned Postgres missing `pgvector` or unreachable server), a programming error (`TypeError`) is silently masked and returned as a refused `Outcome`.
- **Actionable fix:**
  Bind/validate `arguments` against the verb's judgement signature *before* calling `execute_read` (e.g., precompute `_SESSION_SIGNATURES = {op: inspect.signature(fn) for op, fn in _SESSION_JUDGES.items()}` at module import and call `_SESSION_SIGNATURES[op].bind(None, None, None, None, **arguments)` before `execute_read`, and do the same for `judge_destroy` or rely on `destroy_prelude` which already binds `*, path`). Add a test asserting `TypeError` across all 16 verbs opens 0 sessions and does not call `ensure_ready()`.

#### H2. `GrantsContract` leaves `/open_admit` at posture `"read"`, bypassing `destroy_plan`'s new `LIMIT 1` expired-row query on Postgres

- **Where:** `tests/support/grants_contract.py:1737` and `tests/support/grants_contract.py:1888-1914`
- **What happens:**
  Line 1737 (`anon_open`) executes `set_posture(path=Path("/open_admit"), posture="read", authority=ANON)`. At lines 1890-1893, the setup for `destroy_head_expired_below_open` resets `/`, `/eng/admit/open_x`, and `/chain/c/sub` to `"read_write"`, but omits `/open_admit`.
  At line 1914, `vfs_grants` still holds `('/open_admit', 'read')` for `principal_id = '*'`. As a result, `destroy_plan` (`src/vfs/storage/backends/database/trash.py:529-530`) returns `permission_denied` immediately from `_posture_below_open` and **never executes** the new `LIMIT 1` self-join query (`trash.py:533-541`). Because `test_trash.py::test_a_destroy_at_the_head_refuses_before_it_purges` runs only on SQLite, `GrantsContract` is the sole test exercising that query on Postgres CI — meaning the only new SQL query added by this commit is completely unexercised on Postgres.
- **Actionable fix:**
  Add `await storage.set_posture(path=Path("/open_admit"), posture="read_write", authority=SYSTEM)` to `open_all` at `tests/support/grants_contract.py:1890-1894`. To prevent silent regressions into `_posture_below_open`, assert that no everyone posture row is below `"read_write"` (or assert `admits("destroy", path=TRASH_ROOT, authority=ANN).success is True` right before lowering `/exp/m.txt`'s `everyone_level` and backdating `deleted_at`).

---

### Medium

#### M1. `test_judgement_answers.py` writes string `"read"` into the `SmallInteger` column `everyone_level`

- **Where:** `tests/storage/database/test_judgement_answers.py:113-116`
- **What happens:**
  `vfs_entries.everyone_level` is `Column("everyone_level", SmallInteger, nullable=False)` (`src/vfs/models/rows.py:470`), storing integer ranks from `LEVEL_RANK`. `_make_expired_head_world` sets `values["everyone_level"] = "read"` (a `str`). This passes only because `InMemoryStorage` runs on SQLite, whose dynamic typing accepts text in a `SmallInteger` column and evaluates `'read' != 4` as `True`. Compare `tests/storage/database/test_trash.py:258` and `tests/support/grants_contract.py:1911`, both of which use `LEVEL_RANK["read"]`.
- **Actionable fix:**
  Import `LEVEL_RANK` from `vfs.storage.grants` and change line 114 to `values["everyone_level"] = LEVEL_RANK["read"]`.

---

### Low

#### L1. Dead constant, unused baseline helper, and draft comment in `test_judgement_answers.py`

- **Where:**
  - `tests/storage/database/test_judgement_answers.py:42-43`: `_HEAD_NON_SYSTEM_CASES` is defined and never referenced (`lines 283, 287` match the two string names directly).
  - `tests/storage/database/test_judgement_answers.py:126`: draft comment `# Warm cached rights for alice/bob where relevant? Keep fresh per case for exact determinism.`
  - `tests/storage/database/test_judgement_answers.py:260-266`: `collect_baseline()` is uncalled by tests.
- **Actionable fix:** Remove `_HEAD_NON_SYSTEM_CASES` (or use it) and clean up line 126.

#### L2. Redundant O(N) Python passes in `DatabaseStorage.write`

- **Where:** `src/vfs/storage/backends/database/backend.py:771-796`, `src/vfs/storage/backends/database/judgements.py:101, 112, 153`
- **What happens:**
  `DatabaseStorage.write` calls `measured_entries` (which runs `bodiless_refusals`), then `write_prelude` (which runs `bodiless_refusals` a second time and `write_needs`), and then inside `run(session)` calls `judge_write` (which runs `write_needs` a second time). Negligible (~1–2 ms on a 10,000-entry batch) and harmless to correctness, but worth noting if `write` prelude wiring is later tightened.

---

## Probe Evidence & Verification Summary

### 1. Signature & `TypeError` / Session-Opening Probe (all 16 verbs)

- **Signature parity (`inspect.signature`):** Compared all 16 ops across `DatabaseStorage`, `SupportsMutation`/`SupportsModes`/`SupportsGrants`, `judgements._SESSION_JUDGES`/`_PURE_JUDGES`/`judge_destroy`, and `write_prelude`/`destroy_prelude` (excluding `self`, `authority`, `request_key`, and internal parameters). **16/16 exact match** on parameter names, kinds, and defaults.
- **`TypeError` + session/DDL probe (`probe_admits.py`, Probe 1):**
  - Tested `request_key="k"`, `trash_days=5`, `bogus=1`, missing required kwargs, and positional arguments across all 16 verbs.
  - All 16 verbs raised `TypeError`.
  - **Passed (0 sessions, 0 `ensure_ready`, no DB file created):** `write`, `destroy`, `add_member`, `remove_member`.
  - **Failed (H1):** `chmod`, `copy`, `delete`, `edit`, `grant`, `mkdir`, `mkedge`, `move`, `restore`, `revoke`, `rmedge`, `set_posture` each called `ensure_ready()` (1 call), opened **7 sessions**, and **created + provisioned the SQLite file on disk** on an untouched `DatabaseStorage`; on an initialized `InMemoryStorage`, each opened **1 session** before raising `TypeError`.

### 2. Zero-Lock, Zero-Session, and Read-Only SQL Probe (`probe_admits.py`, Probe 2)

- **Zero sessions on non-changing & pure ops:** Verified 0 `session_factory` calls for all non-changing ops in `ALL_OPS - WRITE_GATED_OPS`, `add_member` / `remove_member` (system, named, anonymous; valid and invalid ids), all 5 `write` prelude refusal shapes, and `destroy` bad-address refusals (`/a.txt`, `/`).
- **Zero locks & read-only SQL across all 16 verbs:** Spied on `serialized.serialize`, `modes._lock`, and `rights.bump_revision`, plus SQL statement verbs via `recorded(storage)`.
  - 0 calls to `serialize`, `modes._lock`, or `bump_revision` across all 16 verbs.
  - 0 `INSERT`/`UPDATE`/`DELETE` statements (only `SELECT` and read-only `WITH` CTEs from `newest_deleted`).

### 3. Adversarial Agreement Probe (`probe_admits.py`, Probe 3)

Tested `admits` vs verb execution on the same state across edge cases not covered by the base contract:
- `write`: empty `entries=[]` (denied named, anonymous, `append=True`), bodiless + `append=True` multi-entry precedence, `append=True` on directory, `append=True` with `executable=False`, `if_vids` all-`ABSENT` under `contribute`, mixed directory + `ABSENT` file under `contribute`, directory-only with `ABSENT` under `contribute`. **All agreed.**
- `restore`: trash path vs own path when caller owns an older deleted row beneath a newer unowned deleted row (owner floor), anonymous on trash path under closed and open postures, deleted directory with unwritable child (named & anonymous), member inside deleted tree (own path & trash path), hidden road directory (own path & trash path), empty targets (`path=None, paths=None`). **All agreed.**
- `destroy`: anonymous at `TRASH_ROOT` under closed & open postures, anonymous at trash path under closed & open postures, `TRASH_ROOT` with unexpired non-open member (both pass) vs expired non-open member (both refuse for named & anonymous; system passes). **All agreed.**
- `grant` / `revoke` / `set_posture`: `str` subclasses (including custom `__repr__`) for valid and invalid `principal`/`level`/`posture`, invalid levels (`"admin"`, `"none"`), blank/`"*"` principals, posture holes beneath target (`subtree=True` vs `subtree=False`). **All agreed.**
- `add_member` / `remove_member`: invalid group prefixes, empty group `"group:"`, invalid member `"*"` / `"   "`, `str` subclasses across system / named / anonymous. **All agreed.** (Self-cycle `group:a -> group:a` as system passes `admits` and fails in body with `authority_budget`, matching spec decision 1 as a post-rights body check.)
- `move` / `copy` / `edit` / `chmod` / `delete`: self-move/self-copy (`src == dest`) on writable & read-only sources, multi-pair batches (both ok, one denied), empty targets on `edit`/`chmod`/`delete`. **All agreed.**

### 4. `GrantsContract` Posture Inspection Probe (H2)

Ran `GrantsContract().test_admits_agrees_with_each_verb_on_rights(InMemoryStorage())` and queried `vfs_grants` where `principal_id = '*'`:
```
[('/', 'read_write'), ('/eng/admit/open_x', 'read_write'), ('/open_admit', 'read'), ('/chain', 'read_write'), ('/chain/c/sub', 'read_write')]
```
Confirmed `/open_admit` remains at `'read'`, causing `destroy_plan` to return early at `_posture_below_open` without executing `trash.py:533-541`.

### 5. SQLite Query Plan for `destroy_plan`'s `LIMIT 1` Read

Ran `EXPLAIN QUERY PLAN` on the compiled `below_open` query (`trash.py:533-539`) against SQLite:
```
SEARCH expired_root USING INDEX ix_vfs_entries_deleted_at (deleted_at<?)
SEARCH vfs_entries USING INDEX ix_vfs_entries_trash_root (trash_root_id=?)
```
Uses both existing partial/key indexes with no table scan. Confirmed `vfs_entries.everyone_level` is `SmallInteger, nullable=False` (`src/vfs/models/rows.py:470`), so SQL `!= _OPEN` cannot drop NULLs.

### 6. Coverage, Lint, Types, and Docs Export

- **Line coverage (new/modified `src/` lines):**
  - `src/vfs/storage/backends/database/judgements.py`: **100% (161/161 statements)** across the union of `task-119` (`test_conformance.py`, `test_trash.py`, `test_coherence.py`, `test_ladder.py`, missing only lines 359, 365-366) and `task-142` (`test_rights.py::test_the_trash_view_shows_each_caller_its_own_deleted_rows_against_the_oracle`, covering lines 359, 365-366). Zero dead lines.
  - All new/modified lines in `trash.py` (`restore_plan`, `destroy_plan`, `retention_cutoff`, `restore_rows`, `destroy_rows`, `_purge`), `modes.py`, `writes.py` (`bodiless_refusals`), `rights.py` (`grant_judgement`, `membership_refusal`), `backend.py`, `protocol.py`, `storage/__init__.py`, and `results/__init__.py`: **100% covered**.
- **Static checks:**
  - `uv run ruff check src/ tests/`: 0 errors.
  - `uv run ruff format --check src/ tests/`: 418 files formatted.
  - `uv run ty check src/ tests/`: 0 errors.
- **Suite & docs checks:**
  - `tests/lint/test_code_shape.py`, `tests/results/test_answers.py`, `tests/storage/test_protocol.py`, `tests/base/test_dispatch.py`: 403 passed.
  - `tests/storage/test_conformance.py -k "admits"`: 12 passed.
  - `tests/storage/database/test_authorized.py::test_admits_for_a_write_issues_four_reads`: 1 passed.
  - `tests/storage/database/test_trash.py` (`TestDestroyAndRestoreJudgements`): all 4 new tests passed.
  - `tests/storage/database/test_judgement_answers.py`: both tests passed.
  - `uv run --only-group docs python scripts/docs_export.py --out <scratch>/api.json`: passed (81 names, 565 members; `DatabaseStorage.admits` exported cleanly).
  - Docstrings of `SupportsAdmits` (`protocol.py:645-659`), `DatabaseStorage.admits` (`backend.py:1241-1258`), and `destroy_rows` (`trash.py:557-576`) satisfy every item in spec `## What the docs must say`.

## Disposition

- **H1 — Fixed:** `src/vfs/storage/backends/database/judgements.py` now pre-builds `_ARG_SIGNATURES` (keyword-only parameter signatures for `_SESSION_JUDGES`) and calls `_ARG_SIGNATURES[op].bind(**arguments)` before invoking `execute_read`. Pinned by `tests/storage/database/test_authorized.py::test_admits_bad_arguments_open_no_session_across_all_verbs` across all 16 verbs on an untouched SQLite storage (0 sessions, 0 DB file created).
- **H2 — Fixed:** `tests/support/grants_contract.py` now resets `/open_admit` to `"read_write"` in `open_all` and asserts `(await storage.admits("destroy", path=Path(TRASH_ROOT), authority=ANN)).success is True` before lowering `/exp/m.txt`, proving `destroy_plan`'s `LIMIT 1` query executes on SQLite, `InMemoryStorage`, and Postgres CI.
- **M1 — Fixed:** `tests/storage/database/test_judgement_answers.py` now writes `LEVEL_RANK["read"]` (`2`) into `vfs_entries.everyone_level`.
- **L1 — Fixed:** Removed unused `_HEAD_NON_SYSTEM_CASES`, `collect_baseline()`, and draft comment from `tests/storage/database/test_judgement_answers.py`.
- **L2 — Kept intentionally:** `measured_entries` continues calling `bodiless_refusals` so direct callers and 100% coverage of `writes.py:161-162` stay intact, and `judge_write` keeps `write`'s exact storage parameter signature so `admits` forwards `**arguments` directly without an extra parameter.
