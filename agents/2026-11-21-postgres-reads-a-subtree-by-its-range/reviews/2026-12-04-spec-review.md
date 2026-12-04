# Spec review: Postgres reads a subtree by its range, and searches vectors through its index

Reviewed: [the spec](../spec.md), at commit `40357af5` as it stands on `dev` at `bd9bc4d1`, SHA-256 beginning `39f978f84935`, by a reader that did not write it. Read with it: [the research memo](../../2026-11-20-vfs-serves-sqlite-and-postgres-only/research.md) sections X1, X2 and candidates 1, 2 and 6, [the drop spec](../../2026-11-20-vfs-serves-sqlite-and-postgres-only/spec.md) decision 7, [the directory-scope draft](../../2026-12-01-a-directory-scope-is-bounded-by-its-path-range/spec.md), [the spec template](../../templates/spec.md), [the review template](../../templates/review.md), [the constitution](../../../context/standards/constitution.md), [AGENTS.md](../../../AGENTS.md), and the live tree at `bd9bc4d1`, read-only. Not read: any summary of the spec, any account of how it was written, any expected verdict; no question was put. Probes run: (1) a search of `src/` for every subtree `LIKE` (`descendant_filter`, `subtree_filter`, `descendant_pattern`, `escape_like`) found nine sites in seven modules, listed under H1; (2) on Postgres 19.0, a temporary table of 200,004 `COLLATE "C"` paths under `force_generic_plan`: the prepared `path LIKE $1` ran a Seq Scan that removed 199,904 rows by filter, and the prepared range `path > $1 AND path < $2` ran a Bitmap Index Scan with the range as its Index Cond; both counted 100 rows, with the decoys `/d0001-x/a`, `/d0001.y/a`, `/d00010/a` and the root `/d0001` excluded; (3) a listing of the open branches of `origin` against `dev` found two that build the spec's vector tests, named under M1. The probe's script and output are under the session's scratch directory, outside the repository. Not reached: Postgres 15 and 16, and pgvector below 0.8, which no test server carries.

Labels: EXECUTED means a command ran for this review; READ means the cited file was read; INFERRED means reasoning.

## Decisions, one line each

1. Decision 1 holds, on X2 and on probe 2 (EXECUTED): the range keeps an Index Cond under a generic plan where the bound `LIKE` does not, and it is exact under bytewise order because `/` (0x2F) and `0` (0x30) are adjacent; `ranges.py:257` already spells a scope this way (READ). Its reach is wider than its Scope says: H1.
2. Decision 2 holds, on X1 (READ): below pgvector 0.8 there is no iterative scan and the window stops at `ef_search`, 40; `backend.py:691-693` serves `native_ann` there today with no prelude (READ).
3. Decision 3 holds, on `rows.py:917-933` (READ): the index is created by an `after_create` event on an empty table, and nothing sets `ivfflat.probes`. What a caller sees is not stated: L1.
4. Decision 4 holds as a direction, on the drop spec's decision 7 (READ), and leaves its refusal undecided: H2.

## Acceptance criteria, countable as written

1. "A Postgres-leg test forces the generic plan and counts the buffers of each subtree statement against the subtree's size": not countable as written; it names no file, no node and no bound, and buffer counts move with page layout. M2.
2. "A plan test shows an Index Scan on `ix_vfs_chunks_embedding` whenever the tier says `native_ann`": countable, and already built on an open branch: M1.
3. "A recall test at fixed seeds ... against the Rust `cosine_topk` referee": countable, and already built on an open branch: M1.
4. "A parity test shows the range and the `LIKE` match the same rows on SQLite": countable in intent; it names no file or node. M2.
5. Decisions 2, 3 and 4 carry no test of their own. M2.

## The tests and the scope

- Diagram: none, and none is owed; the work-directory spec template carries no diagram section (READ, `agents/templates/spec.md`).
- Scope: one pull request; the four decisions are small and each is green alone (INFERRED). The Scope's list of files is short of the sites decision 1 changes: H1.
- Depends on: the drop spec, built on `dev` (READ, `git rev-list` shows `vfs-serves-sqlite-and-postgres-only` holds no commit `dev` lacks). Not named: the directory-scope draft, not built, whose decision 5 asks which of the two lands first (L2); and the two open branches under M1.

## Scale and the production posture

- The range adds no statement and no bind beyond the `LIKE` it replaces: one bound value becomes two. Per verb call, a subtree read on a Postgres connection whose plan went generic falls from a scan of `vfs_entries`, 10,000,000 rows at the reference deployment, to the subtree's own rows (EXECUTED in kind by probe 2, INFERRED at scale).
- The delete's tombstoning runs one `UPDATE` per claimed root, executemany in chunks of the membership budget (READ, `trash.py:540-567`); the range keeps that shape and its bound, two binds a row in place of one.
- Decision 2 moves a search on pgvector below 0.8 from an index scan that returns at most 40 chunks to an exact scan of the scope, per verb call; at the reference deployment's 100,000,000 chunks an exact unscoped scan is not affordable (READ, memo candidate 2). This is the cost of the choice taken, and pgvector 0.8 is what vfs states it is tested on (READ, `postgres.py:3-6`).
- Decision 4 adds no statement: the server version is SQLAlchemy's own fact, read once at first touch (READ, `engine.py:228`).

## Constitution and AGENTS.md checks

- Primitives: Entry and Mount; no sixth thing is added (INFERRED).
- Articles touched: the two engines give the same rows for every subtree predicate (decision 1, pinned by the parity tests of M2); the generic floor keeps its arm (READ, `rows.py:170-183`: the floor's key collation is not pinned).
- Posture: no statement grows with batch size; no numpy; no designed cap; reads take no new lock; a refusal below Postgres 15 is an engine fact, the project's support window, not a vfs scale cap.

## Premortem

- The build changes `descendant_filter` alone, as Scope says, and the delete's tombstoning, whose pattern is always a bind and so the first to go generic, keeps its full scan: H1.
- The build invents the version refusal's kind and message, or runs the check after the pgvector probe so a Postgres 14 without pgvector is told to install pgvector: H2.
- The build rewrites the HNSW plan and recall tests that two open branches already hold, and the second to land conflicts in `tests/storage/test_conformance.py`: M1.

## Findings, most severe first

1. **H1. The Scope names one helper, and decision 1 has nine sites** ([Scope](../spec.md#scope), [The problem](../spec.md#the-problem)): the Scope says "`descent.py`'s `descendant_filter` and its users", but two of the five sites The problem names do not go through it: the delete's tombstoning binds its own pattern from `descendant_pattern` (READ, `trash.py:563-566`), and `_deeper_postures` spells its own `LIKE` on `vfs_grants.path_prefix` (READ, `labels.py:575-586`). Consequence if built: the tombstoning statement, whose pattern is a bind on every call, keeps the full scan under a generic plan. Fix text: "In: `descent.py`'s `descendant_filter` and `subtree_filter`, which become the range through one helper over any bytewise key column, and every site that spells a subtree today: `listings.py:414` (`tree`), `reads.py:669` (a scope root's clause), `rights.py:834` (the refusal walk's keyset page), `topology.py:311` and `:386` (the move's collection), `trash.py:421` (the purge) and `:563` (the tombstoning, as two bound values per root in place of one pattern), `labels.py:583` (`_deeper_postures`, on `vfs_grants.path_prefix`, also `COLLATE "C"`), and the meta exclusion in `liveness_filters`."
2. **H2. Decision 4 leaves its refusal to the build** ([Decisions](../spec.md#decisions)): the error kind, the message, where the floor is declared, where in first touch the check runs, and its test are not stated. Consequence if built: a caller-visible refusal is invented. Fix text: "The profile declares `oldest_server`, the oldest server version vfs serves, `(15,)` on `POSTGRESQL` and `None` elsewhere. First touch compares SQLAlchemy's `server_version_info` with it before the vector probe, so an old server without pgvector is told its version first, and refuses `unavailable`, as a missing pgvector does, with a detail that names the server's version, the oldest supported and that the floor follows the PostgreSQL project's support window. Nothing is provisioned, and the next call tries first touch again."
3. **M1. Two of the spec's tests are built on open branches** ([Tests](../spec.md#tests)): the HNSW plan test and the recall floor against an exact answer are on `the-vector-leg-reads-its-index-on-every-supported-postgres-version` and `the-hybrid-ranking-pin-on-postgres-does-not-depend-on-an-approximate-index` (EXECUTED, `git diff origin/dev...` of each: `test_the_vector_statement_reads_the_hnsw_index`, `test_the_index_returns_most_of_the_exact_nearest_chunks` in `tests/storage/test_conformance.py`). Closes with: the Tests section drops both, names the branches as their owners, and pins decision 2 by its tier gate alone.
4. **M2. No criterion names its test** ([Tests](../spec.md#tests)): the generic-plan test, the parity test and decisions 2 to 4 name no file, node or count. Closes with: each behaviour named as a test by file and node, the Postgres plan test asserting an Index Cond on the path range under `force_generic_plan` rather than a buffer count, and a test that reaches each new branch without a server.
5. **L1. What decision 3 removes** ([Decisions](../spec.md#decisions)): Fix text: "`NativeEmbeddingConfig.index_method` and `VectorType`'s `postgres_index_method` are removed, so a caller passing either is refused by Python with a `TypeError`; the index is always HNSW, its DDL text is unchanged for every mount that took the default, and the schema format version does not move."
6. **L2. The directory-scope draft is not named** ([Builds on](../spec.md#builds-on)): Fix text: "[A directory scope is bounded by its path range](../2026-12-01-a-directory-scope-is-bounded-by-its-path-range/spec.md), a draft, not built, names this spec under its decision 5; this spec lands first, and that one builds on its helper."
7. **L3. `case_sensitive_like` stays, and the glob prefilter keeps a bound `LIKE`** ([Scope](../spec.md#scope)): the memo says the range removes the reliance on `PRAGMA case_sensitive_like`, but the glob prefilter (READ, `reads.py:834-835`) and the arms' name facts (READ, `reads.py:873-874`) keep `LIKE`. Fix text: "Out: a glob's literal prefix and an arm's name prefix keep their bound `LIKE`, and so SQLite keeps `PRAGMA case_sensitive_like`; the prefilter's exposure to a generic plan is a spec of its own."
8. **L4. The tier is visible** ([The outcome wanted](../spec.md#the-outcome-wanted)): `search`'s explain export carries the vector leg's tier (READ, `search.py:497`). Fix text: "Below pgvector 0.8 the explain export's vector leg reads `native_exact`, and the leg returns its whole depth."
9. **L5. Choices to confirm are taken and not recorded as decided**: Fix text: each choice moves under Decisions as decided on 2026-12-04, with the option not taken and its cost.

## Checked and found clean

The problem's two measured defects (EXECUTED for X2 by probe 2; READ for X1); the claim that `ranges.py` already spells a scope as a range (READ, `ranges.py:252-258`); the claim that the path columns are bytewise on both tuned engines (READ, `rows.py:170-196`); that a delete of `/` is refused before the tombstoning, so the range never sees the root (READ, `trash.py:186`); that the vector version is already read at first touch (READ, `engine.py:473-500`); that no page under `documentation/` names `ivfflat` or `index_method` (EXECUTED, a search); the no-open-question rule apart from Choices to confirm (L5).

## Disposition

1. H1: fixed: Scope lists the nine sites and the one helper; decision 1 names them. READ, confirmed.
2. H2: fixed: decision 4 names `oldest_server`, the order before the vector probe, the kind `unavailable` and the detail. READ, confirmed.
3. M1: fixed: Tests names the two branches as owners of the plan and recall tests, and pins decision 2 by its tier gate. READ, confirmed.
4. M2: fixed: Tests names each test by file and node, the Postgres plan test reads the Index Cond under `force_generic_plan`, and each new branch has a test that needs no server. READ, confirmed.
5. L1: fixed: decision 3 carries the fix text. READ, confirmed.
6. L2: fixed: Builds on names the draft and the order. READ, confirmed.
7. L3: fixed: Scope's Out carries the fix text, and a draft spec holds the prefilter. READ, confirmed.
8. L4: fixed: The outcome wanted carries the fix text. READ, confirmed.
9. L5: fixed: decisions 2 and 3 are recorded as decided on 2026-12-04, each with the option not taken and its cost, and Choices to confirm is gone. READ, confirmed.

## Verdict

Not yet: H1, H2, M1, M2. On `40357af5`.

2026-12-04, re-read on the amended draft: Fit to build.
