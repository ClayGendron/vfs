# Spec review: Every classified engine failure and every exhausted-retry conflict carries the driver's own error code in `data["vfs.engine_error"]`, read from driver attributes and never from message text

This is a read of [the spec](../spec.md) as committed on `dev` at `bd9bc4d1`, made apart from its drafting, from the spec's path, `AGENTS.md`, the `spec_review` procedure, `documentation/maintainers/how-we-name.md`, the live tree and the diffs of five open branches that change the database backend's classification (`a-commit-whose-connection-drops-answers-in-doubt`, `concurrent-writes-on-postgres-outlive-their-retries`, `a-storage-owns-its-engine-well`, `first-touch-creates-the-mounts-schema-and-names-a-privilege-refusal`, `a-mounts-durability-is-read-from-the-live-connection`). The box was 45 minutes, since the spec touches the storage backend and a caller-visible field; it was not reached. The change is a feature: it touches the engine and adds a caller-visible `data` key, it needs the Postgres leg, and it changes no rights. Each claim is labelled EXECUTED, READ or INFERRED. The probes ran on Python 3.13.18, SQLite 3.53.1, SQLAlchemy 2.0.52 and a Postgres 19 server with asyncpg, in a scratch script outside the tree.

## The author's questions, answered first

1. Which attribute carries the driver's code, by class (EXECUTED). SQLite through aiosqlite: every error SQLAlchemy wraps has `orig` of class `sqlite3.OperationalError` or `sqlite3.IntegrityError` with `sqlite_errorcode` and `sqlite_errorname`: a missing table and a syntax error 1 `SQLITE_ERROR`, a lock collision 5 `SQLITE_BUSY`, a read-only write 8 `SQLITE_READONLY`, a primary-key collision 1555 `SQLITE_CONSTRAINT_PRIMARYKEY`, a file that cannot be opened 14 `SQLITE_CANTOPEN`. Postgres through asyncpg: `orig` is SQLAlchemy's adapter class (`sqlalchemy.dialects.postgresql.asyncpg.Error` and its subclasses) with `sqlstate` and `pgcode` both set to the server's code, and the asyncpg error on `__cause__`: 42P01, 42601, 40P01 and 58030 raised by `RAISE ... USING ERRCODE`, 57014 for a statement timeout.
2. Is the attribute present on every path the classifier sees (EXECUTED). No, and it need not be. A pool timeout is `sqlalchemy.exc.TimeoutError` with no `orig` and no code on either engine. A refused connection on Postgres is a bare `ConnectionRefusedError`, an `OSError`, with no code. A wrong password on Postgres escapes SQLAlchemy unwrapped as `asyncpg.exceptions.InvalidPasswordError`, which carries `sqlstate` 28P01 and is neither a `SQLAlchemyError` nor an `OSError`, so the runners' `except` arms do not catch it (READ, `backend.py:1409`, `engine.py:252`); that is outside this unit and is recorded under Not checked in the spec. A cancelled call is `asyncio.CancelledError`, which no classifier is handed. A server-side cancel is 57014 and carries its code.
3. psycopg (READ). The tree does not serve it: the `postgres` extra is `asyncpg` and `pgvector` (`pyproject.toml:55`), and psycopg is not installed. The `pgcode` reading costs nothing and is already in `_sqlstate_of`, so it stays for a driver on the generic floor.
4. The member names against the tree (READ). `data` keys are snake case; keys vfs declares carry `vfs.` (`vfs.trashed`, `vfs.deleted_at`, `vfs.trash_root` at `kinds.py:21-23`, written by the storage), and free producer keys do not (`retry_after_ms`, `version`, `vid`, `content_hash`). `vfs.engine_error` fits the first group and is the roadmap's word (`context/standards/roadmap.md:199`). The members `dialect`, `sqlstate`, `code` and `name` are each one noun used once; `dialect` is the word the tree uses for the engine's family (`DialectProfile.name`). The naming page asks one noun for one concept (`how-we-name.md:13`): the record's type takes the key's noun, `EngineError`; a `...Error` that is not an exception has precedent in `ResultError`.

## Decisions, one line each

1. The key and its members: holds; the members match the tree's naming (question 4).
2. The attributes read: holds; the probe agrees with the table (question 1); psycopg is not served (question 3).
3. Never the message: holds in intent, and leaves a leak on the generic floor: any five-character `sqlstate` and any `name` string is kept (H2).
4. The record and its reader: holds.
5. The classifier's body moves to `failures.py` for `engine.py`'s size: rests on a tree that is gone; the classifier is `EngineCore.classify_failure` in `core.py` (READ, `core.py:191-215`), `core.py` holds 311 lines and `engine.py` 849, neither at a baseline (H1).
6. `sqlstate_attribute` in `dialects.py`: holds; `dialects.py` holds 940 lines of 1,000 (READ, `wc -l`), and four open branches add 2 to 45 lines to it, so the reader itself does not belong there (H1).
7. The field on every branch: holds.
8. The `StaleSnapshot` branch and one arm a runner: holds, and the `_execute` arm is the same text as `a-commit-whose-connection-drops-answers-in-doubt` writes (READ, its `backend.py` hunk at `:1405`), so that hunk merges as one change; the line numbers are stale (M1).
9. Every other classified engine failure: holds; the kernel store has landed (READ, `src/vfs/kernel_store/store.py:787-803`), and its exhausted arm answers `unavailable`, not `conflict`, which the decision does not name (M2).
10. The retryable link: holds; `is_retryable`'s walk is at `dialects.py:764-781` (READ).
11. The constant in `kinds.py` and the docstring amended: holds; the docstring's "producer keys are unprefixed" (READ, `kinds.py:56-57`) contradicts the trash keys today, and amending it is right.
12. The renderer does not print the field: holds.
13. "The field discloses nothing the message does not already show": the conclusion holds for the field, the argument does not. `detail` carries the driver's own text, which on a missing table names the table and on a constraint failure can name a value, to every caller (INFERRED from `classified`'s docstring, `envelope.py`, and `core.py:206-215`). The field must stand on its own guard, not on the message already leaking (H3).
14. A forced deadlock code by `RAISE ... USING ERRCODE`: holds; asyncpg raises `DeadlockDetectedError` and the adapter carries `sqlstate == "40P01"` (EXECUTED).
15. The in-memory storage unedited: holds (READ, `memory.py`).
16. Equal codes give equal data in one order: holds.
17. No record added: holds.
18. Three readings by class: holds.
19. The seam docstring sentence: holds; `protocol.py` has no fault model on `dev` (READ, grep), so nothing is written there.

## Acceptance criteria, countable as written

1. The reader tests: countable; the "repeated unique key" gives 2067 only for a `UNIQUE` column, and a primary key gives 1555 (EXECUTED); the test must stage a `UNIQUE` column.
2. The classifier tests on SQLite: countable.
3. The Postgres nodes: countable; the leg runs here at `VFS_TEST_POSTGRES_URL` (READ, `tests/conftest.py:250`).
4. The shell-line, three-mount and wire-rollup nodes pin folds the unit does not edit; each holds today with or without the field (L1).
5. "No leak test": not acceptable (H3).

## The diagram and the scope

The spec has no Mermaid block; the change adds one module beside the classifier and no component on an architecture page, so none is owed (INFERRED). The scope is one landing.

## Scale and the production posture

The reader does attribute reads on the failure path only: at most `_UNWIND_DEPTH` links, no statement, no lock, one mapping of four members at most (READ). A batch's failure is one record (READ, the spec's measure). Nothing grows with input.

## Constitution and CLAUDE.md checks

No new primitive: the field rides `ResultError.data` (READ). No numpy, no import below the top, no comment that cites a document. `backend.py` stands at its baseline of 1,565 (READ, `tests/lint/allowlist.py`): every line the build adds there is paid by the two arms it folds into the classifier.

## Premortem

1. A driver on the generic floor sets `sqlstate` or a name to text, and a caller reads a table name in `data`: H2.
2. The build moves the classifier out of `core.py`, and three open branches that edit `classify_failure` and its imports conflict on every line: H1.
3. The kernel store's exhausted arm answers without the field, and K7's "every backend failure" is not met there: M2.

## Findings, most severe first

- **H1.** Decision 5 rests on `engine.py`, which no longer holds the classifier. Fix: `classify_failure` keeps its body in `core.py` and passes the field on each branch; `failures.py` holds only `EngineError`, `engine_error` and the reading by class, so `core.py`, `engine.py` and the kernel store each import one function, and `dialects.py` gains only `sqlstate_attribute` and `retryable_link`.
- **H2.** Decision 3 keeps any five-character string as `sqlstate` and any string as `name`. On the generic floor that admits a driver's text into `data`. Fix: `sqlstate` is kept only as five ASCII characters of digits and capital letters, the SQLSTATE alphabet (ISO/IEC 9075); `name` only as `SQLITE_` followed by capital letters, digits and underscores, which is every value CPython's `sqlite_errorname` gives. Anything else is left out.
- **H3.** Decision 13 argues from `detail`, and the Tests rule out a leak test. Fix: decision 13 stands on the member guard of H2, and a leak test pins it: a failure whose driver message holds a secret-looking value, a table name and a path yields a field that holds none of them, for the system actor, a named caller and anonymous. That `detail` carries the driver's text to every caller is today's behaviour, outside this unit, and is named under Not checked.
- **M1.** Every line number of What the code does today and of decision 8 is stale against `dev` at `bd9bc4d1`. Fix: cite `core.py:191-215`, `backend.py:1404-1411` and `:1555-1562`, `engine.py:248-255`, `:280-287`, `:318-335` and `:773-784`.
- **M2.** Decision 9 names the kernel store conditionally. Fix: name `KernelStore._unavailable`'s stale arm, which keeps its kind `unavailable` and gains the field of the retryable link, and `_classify`'s privilege refusal, which gains the field of the failure.
- **L1.** The tests of folds the unit does not edit (the shell line, the three-mount write and the wire rollup) and the 10,000-entry batch duplicate counts the spec measured on `dev`. Fix: keep the 100-entry batch, and leave the three fold tests out; the fold sites are untouched and the record count is pinned by the batch test.

## Checked and found clean

The driver attributes on both engines and the no-code paths (EXECUTED). The retryable walk and its depth (READ). The `vfs.` key precedent (READ). The in-memory storage's class (READ). Statement and bind budgets: none added. The five open branches: only `a-commit-whose-connection-drops-answers-in-doubt` edits `classify_failure` and the runner arms; `a-storage-owns-its-engine-well` edits `core.py` around it and not in it (READ, both diffs).

## Disposition

H1, H2, H3, M1, M2 and L1 are taken into the spec as written above, on 2026-12-04.

## Verdict

Fit to build, with H1, H2 and H3 taken into the spec.
