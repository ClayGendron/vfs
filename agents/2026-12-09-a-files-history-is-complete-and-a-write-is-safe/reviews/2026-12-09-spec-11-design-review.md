# Design review: Spec 11 (multi-mount keyed replay and `Edge` finiteness)

Reviewed on 2026-12-09 against branch `a-files-history-is-complete-and-a-write-is-safe`.

## Verdict

Amend before build. The core architecture fits the live tree without schema or protocol changes, and nine concrete spec/test hazards require adjustment before implementation.

## Findings

### High

1. **Existing replay tests construct non-finite `Edge`s in 6 locations.**
   - `tests/support/replay_contract.py:235-240` (`CASES["mkedge-not-finite"]`) and `:310-312` assert `nan`/`inf` on replayed `EdgeChange` across all conformance legs.
   - `tests/storage/database/test_replays.py:558-559` and `:562-563` (`"mkedge inf"`, `"mkedge nan"`, `"rmedge inf"`, `"rmedge nan"`).
   - Removing those 5 cases leaves `same_answer` and 100% coverage of `replays.py` intact because `_built_answers()` (`test_replays.py:595-646`) still exercises `SearchHit(score=math.nan)`, `SearchRegion(score=math.nan)`, and non-finite/signed-zero float payloads.

2. **Global seam rollback injection races under `gather_settled`.**
   - `AsyncVirtualFileSystem.write` dispatches multi-mount slices concurrently (`src/vfs/base.py:2805-2823`), so a global seam counter is non-deterministic as to which mount rolls back. Injecting on `mutate:before-commit` or `mutate:after-commit` (`commits.py:72-79`) triggers `CommitInDoubt` rather than a clean rollback.
   - Deterministically inject on mount 2 only by wrapping `mount_b._replays.kept` once (`monkeypatch.setattr(mount_b._replays, "kept", fail_once)`) raising `OSError` before `commit()`, so SQLAlchemy executes a real `ROLLBACK` on mount 2 alone on both SQLite and Postgres (`LEGS = [pytest.param(None, id="sqlite"), *ENGINE_LEGS]` with `server_storage`).

3. **`README.md` Sybil fences share one namespace in document order.**
   - `conftest.py:1-95` executes all Python fences in `README.md` in one shared namespace (`uv run pytest README.md -p no:cov -n 0`). Placing `"## Sending a call twice"` between Fence 2 (`README.md:41-58`, defining `kernel`) and Fence 3 (`README.md:81-86`, awaiting `kernel.*`) must not overwrite or close `kernel` or collide with `enterprise.db`/`knowledge.db`.

4. **`src/vfs/base.py` line baseline is exact equality (`== 3201`).**
   - `tests/lint/allowlist.py:31` pins `"src/vfs/base.py": 3201` and `size_faults` fails on either growth or shrinkage. Replacing `request key` with ``:term:`request key` `` on `src/vfs/base.py:272` stays at 116 chars and exactly 3,201 lines.

### Medium

5. **`Grants.grants` is a declared field, not a Pydantic extra.**
   - `Grants` (`src/vfs/results/grants.py:89-103`) carries `grants: tuple[Grant, ...] | None = None`; `model_extra` is empty. Key-privacy assertions should compare Bob's keyed refusal directly against Bob's identical keyless refusal (`grants is None`, `not result.model_extra`, zero `vfs.replayed` records).

6. **Unresolved `bool` question and validator placement on `Edge`.**
   - Keep Pydantic's standard float coercion for consistency with all models under `src/vfs/models/` (remove the open question).
   - Use `@field_validator("weight", "distance")` on `Edge` rather than `_validate_shape` so both bad fields report independent validation errors with field `loc`s and `weight: float | None = None` / `distance: float | None = None` annotations stay unchanged for mirror-type drift checks (`tests/models/test_models.py:330-334`).
   - Scalar `mkedge`/`rmedge` take no `weight`/`distance`, so router refusal tests must pass `Edge.model_construct(...)` or `edge.model_copy(update=...)` to exercise `_route_edge_batch`'s re-validation (`src/vfs/base.py:2874-2883`).

7. **`documentation/reference/glossary.json` exists and is strictly validated.**
   - `"Request key"` must sit alphabetically between `"Policy"` and `"Row"` in both `glossary.md` and `glossary.json`. `glossary.md` first paragraph must match `\bRequest key` case-insensitively with any fenced code block line `<= 64` chars; `glossary.json` must use exact keys `term`, `summary` (`<= 25` words, plain text, ending in `.`), and `types: []`. Gate with `scripts/docs.sh check`.

### Low

8. **Backtick syntax in `src/vfs/base.py:272`.**
   - Use single backticks ``:term:`request key` `` matching `scripts/docs_export.py:85`.

9. **Docstring and test placement.**
   - Update `src/vfs/models/edge.py:9-14` docstring to note finiteness; place `Edge` unit tests in existing `tests/models/test_models.py::TestEdge` rather than creating a new test file.
