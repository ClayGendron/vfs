# Multi-mount keyed replay tests, docs, and `Edge` weight/distance finiteness

Drafted on 2026-12-09 on branch `a-files-history-is-complete-and-a-write-is-safe`; amended after [Spec 11 design review](reviews/2026-12-09-spec-11-design-review.md). This is the second small spec of piece 4 in [this work directory](overview.md), combining [multi-mount keyed replay tests & docs](../2026-12-06-a-keyed-batch-across-two-database-mounts-replays-only-the-mount-that-committed/spec.md) with [edge weight/distance finiteness](../2026-12-06-an-edge-weight-or-distance-may-not-be-finite/spec.md).

## The outcome wanted

1. **Per-mount keyed replay proven end-to-end on real database mounts:** A keyed `write` spanning two separate database mounts that commits on mount 1 and rolls back on mount 2, then is resent unchanged, replays mount 1 with one `vfs.replayed` record sourced at mount 1 and runs mount 2 once; a third send returns two `vfs.replayed` records and issues zero mutation statements on either store. A second caller sending the same key on a subtree it may not write gets its ordinary refusal and learns nothing of the first caller's receipt.
2. **Docs for `request_key`:** `README.md` gains an executable `"Sending a call twice"` section demonstrating a keyed `append=True` sent twice landing once with one `vfs.replayed` record; `documentation/reference/glossary.md` and `documentation/reference/glossary.json` gain `"Request key"`, and `AsyncVirtualFileSystem`'s docstring links ``:term:`request key` ``.
3. **Finite `Edge.weight` and `Edge.distance`:** `Edge` (`src/vfs/models/edge.py`) refuses `inf`, `-inf`, and `nan` with `ValidationError` -> `ErrorKind.invalid` for both keyed and keyless `mkedge`/`rmedge` calls so in-process values, SQLite/Postgres storage, and JSON wire payloads are always one identical value.

## Decisions

1. **Multi-mount keyed replay & key-privacy tests:**
   - Add `tests/base/test_dispatch.py::test_a_keyed_batch_replays_only_its_committed_mounts`:
     - Parametrized over `LEGS = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]` (`tests/support/server_schemas.py`), using two separate file-backed SQLite stores for `[sqlite]` and two isolated `server_storage(env_var)` schemas for `[postgres]`.
     - Deterministically injects one rollback on mount 2 alone during the first keyed two-mount `write` under a named caller (`ALICE`) by wrapping `mount_b._replays.kept` once via `monkeypatch.setattr` to raise `OSError("injected rollback")` right before `commit()` (avoiding both `gather_settled` ordering races and `CommitInDoubt` on commit seams). SQLAlchemy executes a real `ROLLBACK` on mount 2 only, leaving mount 1 committed and returning `ErrorKind.unavailable` sourced at mount 2.
     - Second identical send: mount 1 returns its exact first answer + one `vfs.replayed` record sourced at mount 1; mount 2 commits once; total committed changes = 1 per mount.
     - Third identical send: returns two `vfs.replayed` records (one per mount); statement listeners (`recorded(mount_a)` / `recorded(mount_b)`) record zero mutation statements (`stmts.mutations() == []`) and only `SELECT` statements (`counted(stmts) == ["SELECT"]`).
     - Keyed `grant` at a child mount sent twice returns the identical rebased `Grants.grants` tuple (preserving the original `granted_at` timestamp and rebased `path_prefix`).
   - Add `tests/base/test_authority.py::test_a_key_discloses_no_other_callers_receipt`:
     - `ALICE` commits a keyed `write` and a keyed `grant` on `/team/file.txt` where `BOB` holds `none`.
     - `BOB` sends the same calls with the same `request_key` and without a `request_key`: both refusals match in error kind, path, and message, with zero rows (`grants is None` and `not result.model_extra` for `grant`), and zero `vfs.replayed` records.

2. **Documentation for `request_key`:**
   - `README.md`: Add `"## Sending a call twice"` right after `"## The verb surface"`, with a runnable Python fenced block compatible with `conftest.py`'s shared Sybil namespace (reusing `kernel` on a separate path such as `"/enterprise/audit.log"` without overwriting or closing `kernel` or colliding with existing fixtures). The block shows a named caller sending `write(..., append=True, request_key=...)` twice, reading one appended tail, and observing one `ErrorKind.replayed` record on the second answer.
   - `documentation/reference/glossary.md` & `documentation/reference/glossary.json`: Add `"Request key"` alphabetically between `"Policy"` and `"Row"` in both files. In `glossary.md`, open the first paragraph mentioning `Request key`, cross-link related glossary terms via `[term](#anchor)`, and keep any fenced code block lines `<= 64` characters. In `glossary.json`, provide exact keys `term`, `summary` (`<= 25` words, plain text, ending in `.`), and `"types": []`.
   - `src/vfs/base.py:272`: Replace `request key` with ``:term:`request key` `` in `AsyncVirtualFileSystem`'s docstring (116 chars, keeping `src/vfs/base.py` at its exact `MODULE_LINE_BASELINE` of 3,201 lines).

3. **Refuse non-finite `weight` and `distance` on `Edge` (`src/vfs/models/edge.py`):**
   - Add `@field_validator("weight", "distance")` on `Edge`: when `value is not None and not math.isfinite(value)`, raise `ValueError(f"{info.field_name} must be finite, got {value}")`.
   - Keep Pydantic's standard float validation (consistent with all other models in `src/vfs/models/`) and preserve `weight: float | None = None` / `distance: float | None = None` annotations so `EDGE_ROW_MIRROR_OWNERS` mirror-type checks stay intact.
   - Update `Edge`'s docstring (`src/vfs/models/edge.py:9-14`) to state that `weight` and `distance`, when given, must be finite floats.
   - Remove the 5 non-finite `Edge` replay cases in `tests/support/replay_contract.py:235-240, 310-312` (`CASES["mkedge-not-finite"]`) and `tests/storage/database/test_replays.py:558-559, 562-563` (`"mkedge inf"`, `"mkedge nan"`, `"rmedge inf"`, `"rmedge nan"`), while keeping `same_answer` and `_built_answers()` non-finite float coverage intact.

## Cost

- **Runtime:** One `math.isfinite` check per non-null `weight`/`distance` at `Edge` construction — negligible nanoseconds, zero SQL or lock changes.

## Tests

- `tests/base/test_dispatch.py::test_a_keyed_batch_replays_only_its_committed_mounts`
- `tests/base/test_authority.py::test_a_key_discloses_no_other_callers_receipt`
- `tests/models/test_models.py::TestEdge`: `Edge(weight=inf/-inf/nan)` and `Edge(distance=inf/-inf/nan)` raise `ValidationError` (and both fields fail independently when both are non-finite); finite values (`0.0`, `-0.0`, `0.5`, `2.0`, `None`) pass.
- `tests/base/test_dispatch.py` & `tests/storage/database/test_edges.py`: `fs.mkedge` and `fs.rmedge` (keyless and keyed) passed bypassed `Edge.model_construct(...)` / `model_copy(update=...)` refuse non-finite values with `ErrorKind.invalid` and touch no storage; finite values round-trip across SQLite and JSON identically.
- `uv run pytest README.md -p no:cov -n 0`, `scripts/docs.sh check`, `tests/scripts/test_docs_export.py`, and `tests/lint/test_code_shape.py`.

## Scope

- **In:** `src/vfs/models/edge.py`, `src/vfs/base.py` (line 272 docstring `:term:` mark only), `README.md`, `documentation/reference/glossary.md`, `documentation/reference/glossary.json`, and the tests above (including removing the 5 obsolete non-finite `Edge` cases in `replay_contract.py` and `test_replays.py`).
- **Out:** `REPLAY` table (Spec 10) and append/edit hardening (Spec 12).

## One line

Multi-mount keyed replays are pinned end-to-end and documented with a runnable README example and glossary entry, and `Edge` refuses non-finite `weight` and `distance` values consistently across every store and JSON boundary.
