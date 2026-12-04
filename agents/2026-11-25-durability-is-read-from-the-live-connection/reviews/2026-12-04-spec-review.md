# Spec review: A mount's durability trait comes from one probe of the engine's own setting at first touch, and an in-memory store declares none

This review was made by an autonomous agent session that did not write [the spec](../spec.md); the same session amends the spec in answer, so the Disposition and the re-signature below are by that session, not by a second reader. The spec was written against `27f3d24d` and was read as committed on `dev` at `bd9bc4d1`. The reviewer was given the spec's path and the live tree, and no author's summary, transcript, reasoning or expected verdict. Probes re-run: `git grep` for `durab`, `synchronous`, `in_memory` and `atomic_unit` under `src/vfs` on `bd9bc4d1` (no probe of the engine setting exists, the only durability lines are `backend.py:272-274`, and `atomic_unit` is absent, so neither this unit nor unit 179-3 is built); `wc -l` of `engine.py` (849), `backend.py` (1,565), `dialects.py` (940) and `tests/lint/allowlist.py` (no `engine.py` entry); `SHOW synchronous_commit` on the Postgres 19 server at `localhost:54320` (answers `on`). The box was 20 minutes and the review finished inside it. Labels: EXECUTED means it was run; READ means the file cited was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1 holds: READ, `TRAIT_VALUES["durability"]` is `{"full", "relaxed"}` (`src/vfs/storage/protocol.py:101`) and the `SupportsTraits` docstring names the durability tier without saying what it means (`protocol.py:529`).
2. Decision 2 holds: READ, `VectorFunction` is a `NamedTuple` beside which a second one fits (`dialects.py:88-104`); EXECUTED, `dialects.py` is 940 lines, so the type, the field, a paragraph and two values stay under the ceiling of 1,000.
3. Decision 3 holds: READ, `_statistics_schema()` gives the quoted schema (`engine.py:594-597`) and the attached-schema shape is tested at `tests/storage/database/test_engine.py:82-98`.
4. Decision 4 holds: INFERRED from PostgreSQL's documentation as cited; EXECUTED, `SHOW synchronous_commit` answers the canonical `on` on Postgres 19.
5. Decision 5 holds: READ, `GENERIC` declares no probe of any kind (`dialects.py:455-460`).
6. Decision 6 holds: READ, `_first_touch` reads `in_memory` before the vector probe (`engine.py:447-449`), and only where `statistics_listing` is declared, which is SQLite alone, so Postgres leaves `in_memory` at `None` and is probed.
7. Decision 7 holds after amendment: its session shape for Postgres ("closes with a rollback") was not what the vector probe it cites does; finding L2.
8. Decision 8 holds: READ, `_probe_vector_function` reads a driver error exactly so (`engine.py:490-497`).
9. Decision 9 holds: the change is caller-visible, and nothing under `src/vfs` reads `durability` (READ, `src/vfs/cursor.py:131`, `src/vfs/preconditions.py:113` read other keys).
10. Decision 10 holds: INFERRED, a `Literal` pinned to the vocabulary by a test.
11. Decision 11 does not hold as written: its reason for moving `_read_in_memory` is a line budget that no longer exists; finding M2.
12. Decision 12 holds in shape, with stale numbers; finding M1.
13. Decision 13 holds: READ, a checkout listener added after construction runs after vfs's (`core.py:282-291`); INFERRED, a connect listener's `SET` is per connection and changes no server setting.
14. Decision 14 holds: READ, the test it deletes is at `test_engine.py:152-162` and patches the profile with no first touch.

## Acceptance criteria, countable as written

1. The dialects row names each profile's exact `DurabilityProbe`: countable.
2. The vocabulary pin, `get_args(Durability)` against `TRAIT_VALUES`: countable.
3. The four `probe_durability` stub tests (retryable, invalidated, permanent, outside both sets) and the no-probe test counting 0 sessions: countable.
4. Absent before first touch, `full` after: countable.
5. The four SQLite settings giving `relaxed`, `relaxed`, `full`, `full`: countable.
6. The attached-schema test, which an unqualified probe fails: countable.
7. One probe statement across first touch, a write, a read, an `ls` and a second first touch, counted by a statement recorder on both engines: countable, and no clock.
8. The five Postgres values: countable, on the Postgres leg.
9. The refused mount, the refused probe statement and the profile with no probe: countable; the refused-mount test patches `engine_module.profile_for`, which no longer exists as the patch point; finding M3.
10. The in-memory test over two stores, counting 0 probe statements: countable.

## The diagram and the scope

- The diagram: the spec has no Architecture section and no diagram; the change adds one profile field, one module and one attribute inside the database backend and redraws no architecture page, so no diagram is required (INFERRED).
- The scope: one landing, green at its end; no cut is needed, so no remainder spec is written.
- The dependencies: the profiles split and the trait vocabulary, built; the engine-core split and the vid stack, built on `bd9bc4d1` though the spec names the stack as open (finding M1); unit 179-3, written and not built, named by both specs.

## Scale and the production posture

- One statement per storage at first touch, none per verb call, file write, index visit or batch: READ in the Cost section, and pinned by criterion 7 as a count.
- No statement grows with input: no `IN` list, no bind, no row loop (INFERRED).
- Locks: `SHOW` and `PRAGMA synchronous` read connection state and take no lock, and the probe runs after the topology serialization point's commit, so no read waits on it (INFERRED from `engine.py:502-544`).

## Constitution and CLAUDE.md checks

- The spec composes the Mount primitive's declared traits and adds no first-class thing (INFERRED).
- No numpy, no designed cap, imports at the top, `assert` unused, count never clock, no document cited in code: INFERRED from the Design.

## Premortem

1. The build moves `_read_in_memory` and collides with the open branches that edit `engine.py`: finding M2.
2. A test patches a seam that moved and passes vacuously or fails to import: finding M3.
3. The Postgres connect listener's `SET` is reset at pool checkin and the trait reads `on`: checked and found clean, since SQLAlchemy's asyncpg reset on return is a rollback, which keeps a session `SET`; the build's Postgres leg runs it.

## Findings, most severe first

- M1. Every line number and count the spec cites is of `27f3d24d` and is false on `bd9bc4d1`: `backend.py` is held at 1,565, not 1,509; `engine.py` holds 849 lines with no entry, not 1,008 held; the vid stack and the engine-core split have landed. Built as written, decision 12's baseline figure and decision 11's reason would be wrong. Evidence that closes it: every citation trued to `bd9bc4d1`.
- M2. Decision 11 moves `_read_in_memory` to a new module for a line budget that no longer binds, and the same read decides the statistics listener's removal (`engine.py:450-452`), so it is not durability's alone; the move widens an edit to a file other open branches touch. Evidence that closes it: the decision keeps `_read_in_memory` on `EngineHost`, with the option not taken recorded.
- M3. The refused-mount test patches `engine_module.profile_for`; on `bd9bc4d1` `profile_for` is called in `core.py` and tests patch `core_module.profile_for` (`test_engine.py:178`). Evidence that closes it: the test names `core_module.profile_for`.
- L1. The Not checked section says the Postgres leg was not run and names `scripts/ci.sh` as unrun; fix text: "At writing, the Postgres leg was not run; the build runs it on Postgres 19 and its result is recorded with the build, not here."
- L2. Decision 7 says the Postgres session "closes with a rollback" in its own transaction while it cites the vector probe, which opens its session with `vfs_no_begin` on every engine; fix text: "It runs on a session of its own opened with `vfs_no_begin`, exactly as `_read_in_memory` and the vector probe open theirs (`engine.py:490-491`): outside a transaction on SQLite, and on Postgres in the driver's implicit transaction, which the session's close rolls back."
- L3. The "Choices to confirm" heading opens a list awaiting an answer that no one can give; fix text: rename it "Choices taken", state the rule each choice was taken on, and name the option not taken in each.

## Checked and found clean

- The probe's placement after `_verify_or_provision` holds no lock and serves only a mount that serves (READ, `engine.py:453-458`).
- The in-memory skip covers the shared-cache URL (READ, `tests/storage/database/test_statistics.py:515-521`).
- `dialects.py` takes the new type and field under its ceiling (EXECUTED, `wc -l`).
- No other open branch of `origin` carries this work (EXECUTED, `git branch -r` holds no name with `durab`).

## Disposition

- M1: fixed: every citation in the spec is trued to `bd9bc4d1`, and decision 12 sets the baseline to the count the build measures. READ, confirmed.
- M2: fixed: decision 11 keeps `_read_in_memory` on `EngineHost`; Choices taken 3 records the option not taken. READ, confirmed.
- M3: fixed: the refused-mount test names `core_module.profile_for`. READ, confirmed.
- L1: fixed with the fix text. READ, confirmed.
- L2: fixed with the fix text, and Choices taken 4 records the option not taken. READ, confirmed.
- L3: fixed: the heading is "Choices taken" with the rule and each option not taken. READ, confirmed.

## Verdict

Not yet: M1, M2, M3.

2026-12-04, re-read on the amended draft over `bd9bc4d1`: Fit to build.
