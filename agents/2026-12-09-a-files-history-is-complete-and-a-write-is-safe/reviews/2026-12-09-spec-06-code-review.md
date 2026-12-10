# Code Review: Commit 10 (`c802f277`, diff `4d8e4706..c802f277`) — Spec 06 (`accept_body` & `accepted_as_version`)

Reviewed Commit `c802f277` (`4d8e4706..c802f277`) against [06-accept-body.md](../06-accept-body.md), `agents/templates/review.md`, `context/standards/how-we-code.md`, and `AGENTS.md`.

Labels: `EXECUTED` means a command or adversarial probe ran; `READ` means the cited file was inspected; `INFERRED` means reasoning from code/tests.

## Verdict

**Not yet** — 2 High findings (1 live model mirror drift failure and 1 uncovered invalid-param branch in `base.py`), 2 Medium findings (SQLite NUL/BLOB-affinity text bodies poisoning `rebuild()`, and Postgres `convert_to` spelling + commit retry pin), and 1 Low note.

## Findings, most severe first

1. **H1. `VERSION_ROW_MIRROR_OWNERS` omits `accepted_as_version`, breaking the model drift test** (`src/vfs/models/entry.py:786-794`) — `EXECUTED`, `READ`.
   - `tests/models/test_models.py::TestRowMirrors::test_every_mirror_matches_its_owning_model_field_type` failed with extra mirror `'accepted_as_version'`.
   - Fix: add `"accepted_as_version": "accepted_as_version"` to `VERSION_ROW_MIRROR_OWNERS`.

2. **H2. `src/vfs/base.py:1375` (`return refused("accept_body", wrong)`) is uncovered, violating 100% coverage CI** (`src/vfs/base.py:1374-1375`; `tests/test_params.py:307-308`) — `EXECUTED`, `READ`.
   - `sys.monitoring` recorded 0 hits on `base.py:1375` because `tests/test_params.py` lacked invalid-parameter cases for `accept_body`.
   - Fix: add `accept_body-non-str-path` and `accept_body-non-authority` cases to `tests/test_params.py`.

3. **M1. On SQLite, `accept_body` accepts text bodies with NUL bytes or `BLOB` affinity, crashing subsequent `rebuild()` passes** (`src/vfs/storage/backends/database/acceptance.py:198-212,294-301,418-426`) — `EXECUTED`, `READ`.
   - Valid UTF-8 containing `\x00` passes `raw.decode()` and later triggers `pydantic.ValidationError` in `Chunk`; valid UTF-8 stored with SQLite `BLOB` affinity (`typeof(content) == 'blob'`) is masked by `CAST(content AS BLOB)` and later triggers `TypeError` in `code_grams.py`.
   - Fix: treat `"\x00" in text` as unusable text under the same classification ladder as invalid UTF-8, and require `typeof(content) == 'text'` on SQLite in prepare and lock.

4. **M2. Postgres `_lock_body` compiles `convert_to` with a bound `VARCHAR` parameter and untyped return, and commit serialization retry without re-preparation is unpinned** (`src/vfs/storage/backends/database/acceptance.py:297`) — `EXECUTED`, `READ`.
   - Fix: match `slices.py:107` using `func.convert_to(content.c.content, literal_column("'UTF8'"), type_=LargeBinary)`, assert compiled `asyncpg` SQL in `test_integrity.py`, and add a seam test injecting `StaleSnapshot` once during commit beside a rival body edit to verify `ErrorKind.conflict` without re-preparing.

5. **L1. Storage docs prose & fallback-collision note** (`documentation/reference/python-api/storage.md:5`; `src/vfs/storage/backends/database/acceptance.py:341-356`) — `READ`.
   - Mention `SupportsAcceptBody` in prose in `documentation/reference/python-api/storage.md`.
