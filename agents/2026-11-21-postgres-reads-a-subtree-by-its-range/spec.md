# Postgres reads a subtree by its range, and searches vectors through its index only where pgvector fills the depth

A draft, written on 2026-11-21 from candidates 1, 2 and 6 of [the drop's research memo](../2026-11-20-vfs-serves-sqlite-and-postgres-only/research.md), and amended on 2026-12-04 after [its review](reviews/2026-12-04-spec-review.md), whose findings it takes. Every claim about the tree was checked on `dev` at `bd9bc4d1`. It serves no roadmap story. Reviewed, fit to build, and built on the branch `postgres-reads-a-subtree-by-its-range`.

## The outcome wanted

A verb that reads a subtree costs what the subtree holds on every Postgres connection, whatever plan the connection has cached. A vector search on Postgres goes through the HNSW index only where pgvector can fill the depth the search asks for; below pgvector 0.8 it is served exactly, returns its whole depth, and the explain export's vector leg reads `native_exact`. A Postgres older than the oldest version the PostgreSQL project supports is refused at first touch with its version named. `NativeEmbeddingConfig` no longer takes `index_method`: the index is always HNSW.

## Builds on

- [vfs serves SQLite and Postgres only](../2026-11-20-vfs-serves-sqlite-and-postgres-only/spec.md), built on `dev`, which leaves SQLite and Postgres as the two tuned engines, and its decision 7, which states that vfs is tested on every Postgres major version the project supports; its memo's experiments X1 and X2.
- `src/vfs/storage/backends/database/ranges.py:252-258`, which already spells a scope as the open range `path > root || '/' AND path < root || '0'`.
- [A directory scope is bounded by its path range](../2026-12-01-a-directory-scope-is-bounded-by-its-path-range/spec.md), a draft, not built, names this spec under its decision 5. This spec lands first, and that one builds on its helper.
- Two open branches build the vector tests the first draft of this spec asked for, and this spec does not rebuild them: `the-vector-leg-reads-its-index-on-every-supported-postgres-version` holds `test_the_vector_statement_reads_the_hnsw_index` in `tests/storage/test_conformance.py`, and `the-hybrid-ranking-pin-on-postgres-does-not-depend-on-an-approximate-index` holds the recall floor `test_the_index_returns_most_of_the_exact_nearest_chunks` there. Neither is a dependency: this spec changes the tier gate in `backend.py` and the index option in the models, and touches neither `search.py` nor `distance.py`.

## Terms

- **Subtree predicate.** A SQL condition that admits the rows strictly beneath a path, the root excluded.
- **Bytewise key order.** An engine compares the path key columns byte by byte: SQLite's `BINARY` collation, and Postgres's `COLLATE "C"`, which vfs pins in DDL (`src/vfs/models/rows.py:170-196`).
- **Generic plan.** The plan Postgres caches for a prepared statement without looking at its bound values; asyncpg prepares every statement, and Postgres switches to the generic plan after five executions when it judges it no worse.

## What the code does today

- `descendant_filter` spells a subtree as `path LIKE :root || '/%' ESCAPE '\'` (`src/vfs/storage/backends/database/descent.py:193-207`), and `subtree_filter` adds the root itself (`descent.py:188-190`).
- Nine sites spell a subtree that way: `tree` (`listings.py:414`), a scope root's clause in the glob and grep fan (`reads.py:669`), the refusal walk's keyset page (`rights.py:834`), the move's two reads (`topology.py:311`, `:386`), the purge (`trash.py:421`), the delete's tombstoning, which binds a pattern per root from `descendant_pattern` and runs as an executemany (`trash.py:563-566`), the posture rows beneath a root on `vfs_grants.path_prefix` (`labels.py:575-586`), and the meta exclusion of every enumeration (`descent.py:229-230`).
- The vector tier is `native_ann` on any pgvector, with the iterative-scan prelude only on 0.8 and later (`backend.py:688-693`).
- `NativeEmbeddingConfig.index_method` takes `"hnsw"` or `"ivfflat"` (`src/vfs/models/vector.py:92`), carried to `VectorType(postgres_index_method=...)` and into the index DDL by an `after_create` event (`rows.py:917-933`).
- No version of the Postgres server is checked; first touch proves pgvector and reads its version (`engine.py:445-500`).

## The problem

### A bound subtree `LIKE` scans all of `vfs_entries` under a generic plan

Run, in experiment X2 on Postgres 17.11 and 18.7, and again on 19.0 for the review. Postgres derives an index condition from `LIKE` only when the pattern is a constant. Under a generic plan the bound `LIKE` is a Seq Scan: on 19.0 it removed 199,904 rows by filter to count 100, where the range was a Bitmap Index Scan with the range as its Index Cond. In X2, vfs's own `tree` statement switched to its generic plan after five executions and stayed switched on that connection, and a keyset page under the same plan read 910,459 buffers for 53 rows, where its range twin read 56. At the reference deployment a switched connection visits 10,000,000 rows for each such call. The delete's tombstoning is the most exposed: its pattern is a bind on every call.

### On pgvector below 0.8, a vector search returns at most 40 chunks

Run, in experiment X1. The depth is at least 100, and `ef_search` stays at its default of 40. pgvector 0.7 has no iterative scan, and vfs serves `native_ann` there with no prelude. Recall@100 is 0.40 unscoped and 0.039 at a 10% scope.

### `index_method="ivfflat"` builds its index on an empty table and never raises `ivfflat.probes`

Read. The index is created at the `after_create` event, before any row exists, so its lists are trained on nothing. Its recall is expected to be near useless, and it was not run.

### A Postgres below the supported window is served without a word

Read. vfs is tested on 15 to 19 and states it, and a server of 14 or older is served the same verbs untested.

## Decisions

1. **A subtree predicate is the bytewise range `path > root || '/' AND path < root || '0'` on both tuned engines, at all nine sites, through one helper in `descent.py`.** It is exact under bytewise key order, because `/` (0x2F) sorts just before `0` (0x30): a path between the two bounds starts with the root followed by `/`, and no other does. The helper `descendants(column, root, profile)` takes any path-valued key column, so `vfs_grants.path_prefix`, also `COLLATE "C"`, takes it too; `descendant_filter` and `subtree_filter` keep their names and call it. The root `/` keeps `path != '/'`. The tombstoning's executemany takes two bound values per root, `b_lo` and `b_hi`, from `descendant_binds(root, profile)`, beside a `bound_descendants(column, profile)` predicate, in place of one pattern; its chunking by the membership budget is unchanged. `ranges.py`'s `_scoped` takes its bounds from the same helper. Precedent: `ranges.py:257`.
2. **The generic floor keeps the escaped `LIKE`, behind one profile fact, `bytewise_keys`.** It is `True` on `SQLITE` and `POSTGRESQL` and `False` on `GENERIC`, because the floor's key columns carry no collation pin (`rows.py:180-183`) and so their order is not known to be bytewise. SQLAlchemy takes no position on it.
3. **`native_ann` is served only on pgvector 0.8 or later; below it the exact tier is served.** Decided 2026-12-04. The first pgvector with an iterative scan, which fills a scoped or deep window past `ef_search`, is 0.8, declared as `PGVECTOR_ANN_VERSION = (0, 8)` beside the prelude in `dialects.py`; the prelude now rides every `native_ann` leg. The option not taken: setting `hnsw.ef_search` to the depth below 0.8. It would keep the index on old pgvector, but a scoped search still starves there, since pgvector filters above the index scan and `ef_search` bounds what the scan returns, so it would need a second rule for scope and a third for `max_scan_tuples`; its cost is that rule set, against an exact scan that at the reference deployment's 100,000,000 chunks is not affordable unscoped, which is why vfs states pgvector 0.8 as its tested floor (`postgres.py:3-6`).
4. **`index_method` is removed, and the index is always HNSW.** Decided 2026-12-04. `NativeEmbeddingConfig.index_method` and `VectorType`'s `postgres_index_method` are removed, so a caller passing either is refused by Python with a `TypeError`. The DDL text is unchanged for every mount that took the default, and `SCHEMA_FORMAT_VERSION` does not move. The option not taken: building the IVFFlat index once data exists and setting `ivfflat.probes` per search. Its cost is an index build outside DDL, a retraining rule as the corpus grows 25% a year, and a probes setting with no measured value, for an index pgvector itself recommends below HNSW for recall.
5. **First touch refuses a Postgres older than the oldest version the PostgreSQL project supports, 15 today.** The profile declares it as `oldest_server: tuple[int, ...] | None`, `(15,)` on `POSTGRESQL` and `None` on `SQLITE` and `GENERIC`. First touch checks out one connection, so that SQLAlchemy's `server_version_info` is set, and compares the two before the vector probe, so a server too old and without pgvector is told its version first. Below the floor it refuses `unavailable`, as a missing pgvector does, with the detail `this postgresql server is version 14.11, older than 15, the oldest vfs supports; the oldest supported version follows the PostgreSQL project's support window`. Nothing is provisioned, and the next call tries first touch again. The floor moves each November with the project's window, by editing the profile. Precedent: the pgvector refusal (`engine.py:473-500`) and decision 7 of the drop spec.

## Cost

- Per verb call: a subtree read on a Postgres connection whose plan went generic falls from a scan of `vfs_entries`, 10,000,000 rows at the reference deployment, to the subtree's own rows. On SQLite the plan is unchanged: both forms seek the path index.
- Per batch: the tombstoning sends two bound values a root where it sent one, inside the same membership-budget chunks; no statement grows with the batch.
- Per glob statement: a scope root clause binds two values for its subtree and three for the meta exclusion, and a pattern arm three for the meta exclusion, so the declared ceilings rise from 5 to 7 (`ROOT_ARM_BINDS`) and from 7 to 8 (`ARM_FIXED_BINDS`) in `reads.py`, and each fan statement carries fewer arms under the same parameter budget. Found in the build: at a budget of 1,000 the old pattern-arm ceiling sent 1,104 binds.
- Per verb call on pgvector below 0.8: an exact scan of the scope in place of an index scan that returned at most 40 chunks.
- Per first touch: one pool checkout before the vector probe, on Postgres alone.

## Left as it is

- A glob's literal prefix (`reads.py:834-835`) and an arm's name prefix (`reads.py:873-874`) keep their bound `LIKE`, and so SQLite keeps `PRAGMA case_sensitive_like`; the prefilter's exposure to a generic plan is [a spec of its own](../2026-12-04-a-globs-literal-prefix-is-read-by-its-range/spec.md).
- A cardinality gate for narrow scopes on the ANN tier waits on a measured threshold.
- `_hole_beneath` (`rights.py`), the grant verbs' read of the everyone rows beneath a path, writes its range by hand on every profile, the generic floor included, where `descendants` would spell the escaped `LIKE`. It is already a range and never a bound pattern, so no cached plan scans at it. Folding it into the helper is one line and one more parameter, and wants a test that reaches the read on the floor's profile first.

## Tests

Each is written and seen failing before its code.

- `tests/storage/database/test_subtree_range.py::TestSubtreePredicate::test_a_tuned_engine_reads_a_subtree_as_its_key_range`: on `SQLITE` and `POSTGRESQL`, the compiled predicate holds `path >` and `path <` with the bounds `root/` and `root0`, and no `LIKE`.
- `tests/storage/database/test_subtree_range.py::TestSubtreePredicate::test_the_generic_floor_keeps_the_escaped_like`: on `GENERIC`, the compiled predicate is the escaped `LIKE`.
- `tests/storage/database/test_subtree_range.py::TestSubtreePredicate::test_the_range_and_the_like_admit_the_same_rows`: on SQLite, over paths holding `%`, `_`, `\`, `-`, `.`, `0`, and non-ASCII names beside the root's own, the range and the `LIKE` admit the same rows for every root, `/` included, and the root's neighbours `/a-b`, `/a.b`, `/a0` are admitted by neither.
- `tests/storage/database/test_subtree_range.py::TestSubtreePredicate::test_a_bound_subtree_takes_two_values_per_root`: the bound twin and its binds admit the same rows as the predicate, on both forms.
- `tests/storage/database/test_subtree_range.py::TestSubtreeVerbs::test_the_verbs_answer_the_same_on_the_floors_like`: on SQLite, `tree`, a scoped `glob`, `move`, `delete`, `restore` and `set_posture` beneath a deeper posture answer the same with `bytewise_keys` true and false, and issue no subtree `LIKE` when it is true.
- `tests/storage/database/test_subtree_range.py::TestPostgresPlan::test_each_subtree_statement_seeks_the_path_range_under_a_generic_plan` (Postgres leg): the statements those verbs send are prepared under `plan_cache_mode = force_generic_plan`, with `enable_seqscan` off so a small store plans as a large one does, and each subtree statement's plan carries the range as an Index Cond; under the `LIKE` none does.
- `tests/storage/database/test_vector_leg.py::TestTiers::test_the_ann_tier_is_inferred_from_configuration`: pgvector 0.7.4 now gives `native_exact` with no prelude; 0.8.1 gives `native_ann` with the prelude.
- `tests/storage/database/test_engine.py::TestServerFloor::test_a_server_older_than_the_oldest_supported_is_refused_at_first_touch`: on SQLite with the profile's `oldest_server` raised past the running version, first touch refuses `unavailable` naming both versions, provisions nothing, and serves once the floor is met.
- `tests/storage/database/test_dialects.py`: `POSTGRESQL.oldest_server == (15,)`, `bytewise_keys` on both tuned engines and off on the floor.
- `tests/models/test_vector.py` and `tests/models/test_rows.py`: `NativeEmbeddingConfig(dimension=8, index_method="hnsw")` raises `TypeError`, and the DDL names `USING hnsw`.
- `tests/storage/database/test_reads.py::TestPatternFan::test_every_pattern_arm_statement_fits_the_budget` and the existing `TestScopeChannel::test_every_scope_statement_fits_the_budget`: the widest fan statement sends exactly the chunk times the declared ceiling, within the budget.
- The test helpers that recognised a subtree by its `LIKE` read the range: `ROOT_CLAUSE` in `tests/support/plan_store.py`, the root-clause filter in `test_reads.py`, the live-read pick in `test_trash.py`, and `carries_rights` in `plan_store.py`, which sets the negated meta range aside before looking for a caller's rights term.
- The HNSW plan test and the recall floor are owned by the two branches named under Builds on.

## Scope

In: `src/vfs/storage/backends/database/descent.py` (the helper), `dialects.py` (`bytewise_keys`, `oldest_server`, `PGVECTOR_ANN_VERSION`), `listings.py`, `reads.py`, `rights.py`, `topology.py`, `trash.py`, `labels.py` and `ranges.py` (the nine sites), `backend.py` (the tier gate), `engine.py` (the server floor), `src/vfs/models/vector.py` and `rows.py` (`index_method`), and the tests above with the helpers that spell a root clause as `LIKE` (`tests/support/plan_store.py`, `tests/support/storage_contract.py`, `tests/storage/database/test_reads.py`, `tests/storage/database/test_trash.py`). Out: `search.py` and `distance.py`, which the open vector-leg branch changes; the glob prefilter, under Left as it is.

## What the docs must say

No page under `documentation/` names `ivfflat` or `index_method`. The docstrings of `descent.py`, `scope_root_arm` in `reads.py`, `DialectProfile`, `_vector_leg_for` and `NativeEmbeddingConfig` change with the code.

## Not checked

- Recall on real embeddings. X1 used synthetic clusters at 128 dimensions.
- Whether `hnsw.max_scan_tuples` cuts a narrow scope short when the planner still chooses HNSW.
- pgvector below 0.8 and Postgres below 15 on a live server: no test server carries either, so both gates are tested with the version set by hand.

## One line

A subtree is read by its key range so no cached plan scans the whole table, vector search on Postgres goes through its index only where pgvector can fill the depth, the index is always HNSW, and a Postgres older than 15 is refused at first touch.
