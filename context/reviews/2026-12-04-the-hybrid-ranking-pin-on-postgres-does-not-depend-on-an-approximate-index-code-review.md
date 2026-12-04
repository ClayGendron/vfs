# Code review of The hybrid ranking pin on Postgres does not depend on an approximate index

The reviewer is an agent (Claude, model `claude-opus-5-5`), a fresh sub-agent of the author's session; not the author: it wrote no line of the change, its spec, its tests or its commit messages, and it was given the range and the spec, not the author's summary. The spec is [the hybrid-ranking-pin spec](../../agents/2026-12-04-the-hybrid-ranking-pin-on-postgres-does-not-depend-on-an-approximate-index/spec.md), with its probe `probe.py` beside it; no spec review exists for it. The range is `8eb140cd..4700a01c`, three commits, on the branch `the-hybrid-ranking-pin-on-postgres-does-not-depend-on-an-approximate-index`, and the worktree was clean at the branch tip `29dd3c13`, one commit past `4700a01c` that adds only a spec under `agents/` and is not reviewed here. Re-run: `tests/storage/test_conformance.py -k "RankingPin or HnswRecall"` on Postgres 19 with pgvector (3 passed); `TestPostgresRankingPin` five times in a row (2 passed each time); the analyzed pin three times on the fixture as it stood at `9fb8e996` (failed each time); `TestPostgresHnswRecall` seven times with its count printed; `tests/ranking/test_harness.py -k Determinism` (8 passed, the SQLite, in-memory and SQLite-plus-Postgres merge pins); `ruff check`, `ruff format --check` and `ty check` on the two touched test files (zero); five mutants; the scratch probe `narrow.py`. `scripts/ci.sh` and the whole suite were not run, by the brief. Method: one reviewer, lenses in order. Box: 25 minutes, set by the brief; the review finished inside it. EXECUTED means the reviewer ran it; READ means the reviewer read the file cited; INFERRED means the reviewer's reasoning.

## Scope

- `9fb8e996` The Postgres hybrid pin is asked again once the store is analyzed, and fails there
- `427e4adc` The Postgres hybrid pin reads an exact vector leg, and the HNSW index's recall is pinned as a floor
- `4700a01c` The ranking pin spec records what was measured on Postgres 19 and what was built, beside its probe
- `git diff --stat 8eb140cd..4700a01c`: 4 files, 228 insertions, 18 deletions: `tests/ranking/pins.py` (+9), `tests/storage/test_conformance.py` (+60, -7), the spec (+46, -11) and `probe.py` (+113). No file under `src/` is touched (EXECUTED).
- No drift: `git status --porcelain` was empty before and after the review; each mutant was restored from a backup copy in the scratchpad and the tree checked clean (EXECUTED).

## Acceptance criteria against evidence

- "The hybrid pin passes on every run, analyzed or not, on each supported Postgres version. Run 20 times each way on Postgres 19; the other versions are left to CI's matrix." Met on Postgres 19, EXECUTED: `tests/storage/test_conformance.py::TestPostgresRankingPin::test_ordered_top10_matches_the_pin` and `::test_ordered_top10_matches_the_pin_with_statistics` passed five times in a row each, beside the author's 20; the analyzed node failed three times in three on the fixture of `9fb8e996`, with q16, q27 and q39 differing, so it can go red. Postgres 15 to 18 were not run here and are left to CI's matrix, as the criterion says; the setting is core Postgres (INFERRED).
- "A recall test: over the golden queries, the HNSW leg's top ten shares at least 340 of 400 chunks with the exact leg's top ten." Met, EXECUTED: `tests/storage/test_conformance.py::TestPostgresHnswRecall::test_the_index_returns_most_of_the_exact_nearest_chunks` passes, and counted 374, 374, 374, 375, 375, 376 and 376 over seven fresh graphs; it went red when the index was dropped (the plan check) and when the index read returned five rows (200) or ran at `hnsw.ef_search = 10` with no iteration (257). Its exact side is not proved exact by the test (L2).
- The outcome, "gives the same answer on every run of the same tree": met on Postgres 19 for the two states the run can be in, fresh and analyzed, EXECUTED as above.

## Findings, most severe first

- L1 (contract, decay) The analyzed pin's docstring describes the path the fix removed, `tests/storage/test_conformance.py:529`: "Guards: the pin read through the HNSW index the planner picks once the store is analyzed." Since `427e4adc` the pin's storage has index scans off, so the pin is never read through the HNSW index (EXECUTED: `narrow.py` in mode `whole` shows no scan of `ix_vfs_chunks_embedding` during the pin's reads). Fix text: `"""Guards: the pin holds once the store is analyzed, the state autovacuum reaches on its own timer."""`.
- L2 (tests, gap) The recall test proves its index side went through the HNSW index but never proves its exact side did not, `tests/storage/test_conformance.py:561`-`563`. EXECUTED: with the exact side's `SET LOCAL enable_indexscan = off` replaced by `SET LOCAL enable_seqscan = off`, both sides read the index, the count is 400 of 400, and the test passes without noticing that it compared the index with itself. Exactness holds today only by construction (pgvector's HNSW index has no bitmap scan, as the `EXACT_VECTOR_SCAN` docstring says; INFERRED). Fix text: after line 562 add `plan = " ".join(row[0] for row in (await conn.execute(text("EXPLAIN " + nearest), bound)).all())` and `assert HNSW_INDEX not in plan, plan`, before `exact = ...`.
- L3 (contract, question) `EXACT_VECTOR_SCAN` turns index scans off for every statement on the pin's connections, not for the vector statement alone, `tests/ranking/pins.py:39`, so the analyzed pin no longer reads the lexical, hydration and entry statements by the plans CI reached once autovacuum ran, which spec decision 4 names as the state being asked again. EXECUTED (`narrow.py`, analyzed store, scans counted from `pg_stat_user_indexes` over the read phase): as built, `ix_vfs_entries_entry_id` was scanned 2,249 times; under the whole-connection setting 48 times; with the setting applied to the vector statement alone, 64 and 68. The pinned answer is the same every way: the lexical pin held in all four runs, and the hybrid pin held under both the whole-connection and the vector-only setting and differed in q16, q27 and q39 with neither. So the whole-connection setting changes no answer today, and it does stop the pin from exercising the non-vector plans of an analyzed store, which the fixture of `9fb8e996` did exercise and which passed there. Fix text: in `tests/ranking/pins.py` replace `EXACT_VECTOR_SCAN` with a function `exact_vector_scan(storage: DatabaseStorage) -> None` whose docstring says "Answer the vector statement alone by an exact scan; every other statement keeps the planner's path." and whose body registers on `storage._host.engine.sync_engine` a `before_cursor_execute` listener that runs `cursor.execute("SET LOCAL enable_indexscan = off")` when `"<=>" in statement` (with `from sqlalchemy import event` at the top); in `_ranking_pin` build the storage without `engine_arguments` and call `exact_vector_scan(storage)` before `assert_top10_pin`. That form was run (EXECUTED, two runs, hybrid and lexical pins held after `ANALYZE`). If the whole-connection form is kept, the docstring of `EXACT_VECTOR_SCAN` instead says that every statement on the pin's storage runs without plain index scans, and decision 4 of the spec says the analyzed pin reads the analyzed store with that setting.

## Lenses

### Contract

Register: the spec's outcome, decisions 1 to 4, As built, Tests, Scope and Not checked; the docstrings of `EXACT_VECTOR_SCAN`, `_ranking_pin`, `_hnsw_recall`, `HNSW_RECALL_FLOOR` and the analyzed test; the three commit subjects (READ).

Checked and clean: no file under `src/` changes, as the spec says (EXECUTED); `EXACT_VECTOR_SCAN` passes through `merge_engine_arguments` untouched, as `connect_args` is merged key by key and `server_settings` is not a key vfs requires (READ `src/vfs/storage/backends/database/drivers.py:110`); the product's vector leg still runs with its `relaxed_order` prelude under the pin, so the SQL text and fusion are the product's and only the access path differs (READ `src/vfs/storage/backends/database/backend.py:688`-`693`); `_hnsw_recall`'s query vector is `unit_vector(provider.embed_query(query))`, the product's own (READ `backend.py`'s `_embed_query`); the floor of 340 is 85% of 400 and below every measured build (EXECUTED: 374 to 376 here); the spec's claim that `9fb8e996` failed on the old storage at `tests/ranking/pins.py:87` with q16, q27 and q39 (EXECUTED, three of three). Two docstrings drift (L1, L3).

Not reached: the CI logs of run 47264099415; Postgres 15 to 18.

### Scale

The diff adds no statement to the product and touches no builder, profile or schema. The recall test issues three statements per golden query, 120 in all, on a 400-document corpus; nothing grows with a batch (READ). Ledger: clean; nothing at production scale is touched.

### Tests

Mutants, each applied to `tests/storage/test_conformance.py` from a backup and restored from it (EXECUTED): (1) the pin's fixture reverted to the storage of `9fb8e996`: the analyzed pin failed three of three, killed; (2) the HNSW index dropped after the load: the plan assertion failed, killed; (3) the index side reading five rows: 200 < 340, killed; (4) the exact side forced through the index: 400, survived (L2); (5) the index side at `hnsw.ef_search = 10` with no iterative scan: 257 < 340, killed. The plan check reads `EXPLAIN` of the same text and binds in the same transaction as the counted read; a generic plan chosen for the executed prepared statement could in principle differ, but with sequential scans disabled the only ordered path left is the HNSW index (INFERRED). The floor's margin, 34 chunks under the lowest of twelve builds measured between the spec and this review, makes a chance failure unlikely; the review measured no build below 374 (EXECUTED).

Ledger: the two spec Tests bullets trace to the three nodes; the analyzed pin goes red on the old fixture; the recall floor goes red on a dropped index, on short answers and on a weak search. Not reached: a mutant of fusion order itself under the exact leg, which predates this change.

### Ownership

Layer map: no module of `src/vfs` touched; ladder unchanged.

Size: no module of `src/vfs` touched; `tests/storage/test_conformance.py` 599 to 652 and `tests/ranking/pins.py` 106 to 115; allowlist unchanged.

`EXACT_VECTOR_SCAN` sits in `tests/ranking/pins.py` beside the other pin constants, the owner of what a pin reads; `HNSW_INDEX` repeats the name created in `src/vfs/models/rows.py:930` as a literal, which is acceptable for a test that asserts on plan text (READ). Ledger: clean.

### Adversarial

Attacks run (EXECUTED): the old fixture against the analyzed pin (red, as claimed); the new fixture five times (green); the narrow, vector-only setting against the whole-connection one with index scans counted (same answer, different non-vector plans, L3); the recall floor under four mutants (above). Ledger: no wrong answer found; the change's claims hold on Postgres 19. Not reached: other Postgres versions; a run concurrent with autovacuum on a loaded server.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundaries touched: none. The change is test code: it reads a test database URL from the environment and builds SQL from a table name the storage itself reports, with the query vector bound as a parameter (READ). Blocks read: Obvious things. Records: none.

## Standards checks

- *Tests first*: reproduced: the analyzed pin on the fixture of `9fb8e996` failed three times in three, and passed five times in five on `4700a01c` (EXECUTED).
- *The constitution* (`context/standards/constitution.md`): no article is touched; the change is test-only and composes no primitive (READ).
- *The production posture* (`AGENTS.md`): both engines still pinned (the SQLite and in-memory hybrid pins passed, EXECUTED); no statement grows with batch size; no scale cap; no numpy.
- *The patterns standard* (`context/standards/how-we-code.md`): counts, never clocks: the recall test asserts a count of shared chunks and no test reads a clock (READ).
- *Tooling*: `ruff check`, `ruff format --check` and `ty check` at zero on both touched files (EXECUTED); no `assert` in `src/`; imports at the top of both files; no added inline comment; no spec number in a docstring (READ).

## Disposition

- L1: fixed as written. The analyzed test's docstring says what it guards now.
- L2: fixed as written. The recall test reads the exact side's plan and asserts the HNSW index is not in it.
- L3: the alternative is taken. The whole-connection setting stays, and its docstring and the spec now say that every statement on the pin's storage runs without plain index scans, which changes plans and no answer. The narrower listener was not taken because it picks the vector statement out by its text.

## Verdict

Lands: nothing High or Medium stands; the pin now holds on a fresh and an analyzed store on Postgres 19, the new analyzed test goes red on the old fixture, and the three Lows are a stale docstring, an unproved exact side in the recall test and a setting wider than the vector leg that changes no answer.
