# Code review of the rebuilt traversal change: fewer statements, the same answers, and it lands

Written on 2026-12-18. It covers `perf/arch-2-recursive-cte-traverse` as rebuilt after [the review of the one-hop statement](2026-12-17-code-review-one-hop-traversal.md), between its base `e10c263e` (the grants read through the closure) and `687c3837`, and the fixes made after the review, to `c8b68965`. Against the base the reviewed head changes one file under `src` (`traverse.py`, 161 lines added, 53 removed) and two under `tests` (149 added), and leaves `SCHEMA_FORMAT_VERSION` at 42. Every finding below was executed on SQLite and on PostgreSQL 16 with pgvector 0.8.1 unless it says READING; the plans were also read on PostgreSQL 17, 18 and 19. The machine had 4 cores and 15 GiB and ran nothing else. The scripts and their outputs are under [repro/rev139c/](repro/rev139c/).

## What was reviewed

The one-hop statement and its covering indexes are gone: against the base, the branch's first commit of the rebuild leaves `src`, `crates` and `tests` unchanged. The rebuild then changes the level-by-level walk in two places and adds nothing beside it.

- **A hop sends both directions at once.** A `neighborhood` walk sent one statement for the outbound edges of a frontier chunk and one for the inbound. It now sends them as two arms of one `UNION ALL`. The frontier's share of the bind budget is halved for it, and the generic floor keeps one statement a direction.
- **The fetch of the edges among the nodes shown asks for less.** The hops of a walk already return every selected edge of every node they expand. The fetch that follows the walk therefore asks only for edges that leave a node the walk did not expand, and it names both ends in SQL where both lists fit the bind budget. On the base it asked for every edge of every node shown and discarded the rest in Python.

Not built, and recorded in the spec as not built: the cut at `limit` inside the last hop's statement, and a cheaper hop from a much-linked node.

## Verdict

**Lands.**

- **Security.** No leak was found. A judge written apart from the change's own tests compared 2,100 random calls on SQLite, 2,100 on PostgreSQL 16 and 300 on the generic floor with the base and with its own reading of the rights: every method, `meet` with and without `minimal`, depths 1 to 4 and none, limits of 1, 2, 10, 128 and none, 1 to 300 roots, bind budgets forced to 3, 5, 9 and 40, ten kinds of caller. 0 differences from the base, 0 from the judge.
- **Correctness.** The answer is the base's on every call compared, in every field and in order. 720 walks cut by a deadline were each marked cut, and none returned an edge the full walk does not.
- **Scale.** Statements, round trips and bytes received fall or hold on every call measured; blocks fall or hold on all but two of the 108 calls measured, which rise by 4; three one-direction rows of the benchmark rise by 36 to 132 (finding 6). No plan changes scan, on PostgreSQL 16 to 19, with statistics gathered and absent. The worst hop binds 32,742 values against caps of 32,766 and 32,767.
- **Design.** The change is 108 net lines in one file, adds no table, index, cache or schema version, and removes work the base did twice. It is the smaller of the two designs tried and the one that holds on a remote server.

## Findings

1. **Major, on the base as well: a caller with whole read rights on PostgreSQL is served a generic plan from its sixth call on a connection.** `backend.py`, the read path's `run`. EXECUTED, [repro/rev139c/generic.py](repro/rev139c/generic.py), [generic.txt](repro/rev139c/generic.txt). The system actor, or a caller holding read at `/`, returns before a view is made, so the planner setting `View.prepare` issues for a partial caller is never issued. Eight `outbound` hops from the node of 100,000 edges on one connection read 7,655 blocks on calls two to five and 401,575 from call six on. The base gives the same figures. Not caused by the change and not fixed by it: the repair is a new mechanism. Written as a spec, [a caller with whole read rights on Postgres is never served a generic plan](../../2026-12-18-a-caller-with-whole-read-rights-on-postgres-is-never-served-a-generic-plan/spec.md).
2. **Minor: a one-direction walk sends the kept set twice.** The fetch after the walk names the unexpanded nodes as the near end and every kept node as the far end. At the hub with a limit of 16,000, bytes sent rise from 352,269 to 704,269; bytes received and blocks are equal. Accepted: the far list is what makes the single statement return only what is shown, and the bytes received it saves are larger on every call measured.
3. **Minor, fixed: two guards no test held.** EXECUTED, [repro/rev139c/mutate.py](repro/rev139c/mutate.py), [mutants.txt](repro/rev139c/mutants.txt). Of 13 mutants, 9 were killed by the tree's tests. Two survivors were real gaps: the generic floor's guard in `arms_together` removed, and the type list left out of the sum that decides the single fetch statement. Each now has a test that fails against its mutant (`test_the_generic_floor_sends_one_hop_statement_per_direction_per_clause` and `test_the_induced_fetch_counts_its_type_list_against_the_binds` in `tests/storage/database/test_traverse.py`; [fix_mutate.py](repro/rev139c/fix_mutate.py), [fix_mutants.txt](repro/rev139c/fix_mutants.txt)). The other two survivors change no answer: the Python check against the kept set (finding 5), and marking a frontier expanded before its hop, which differs only after a deadline has already cut the walk.
4. **Minor, fixed: the `hop` docstring overstated.** It said a level is one round trip. A level is one statement per frontier chunk, and a road probe may follow. The sentence is corrected.
5. **A question, answered in a comment: the Python check against the kept set.** On the single statement SQL has already filtered both ends, so the check changes no answer there. On the chunked statements it judges the far end. It stays, with a comment that says which.

6. **Minor, found in the benchmark after the review: naming both ends costs blocks on small lists on PostgreSQL 16.** EXECUTED, [repro/rev139c/induced_probe.py](repro/rev139c/induced_probe.py), [induced_probe_chain_pg16.txt](repro/rev139c/induced_probe_chain_pg16.txt), [induced_sweep.py](repro/rev139c/induced_sweep.py), [induced_sweep_pg16.txt](repro/rev139c/induced_sweep_pg16.txt). Three one-direction rows of the benchmark read more blocks at the head, each under the gate's floor of 200: `traverse_outbound_d3_gdrive_250` 596 to 728, `traverse_outbound_d3_gdrive_1000` 575 to 693, `graph_chain_walk_d12` 94 to 130. The whole rise is the fetch after the walk. With one near id and 13 far ids the planner takes the unique index on `(source_id, target_id, edge_type)` and descends it once per pair, 39 blocks, where the base's statement descends the forward index once, 3 blocks. The planner prices a descent near nothing and a heap row at a random page, so it takes the pairs only while they are few. A sweep of 1 to 127 near ids against 2 to 512 far ids over nodes of one edge each, the worst case for the filter since it saves nothing there: 13 times the blocks at 1 against 13, at most 2 times from 4 near ids up, equal once the far list reaches 128. Accepted: the cost is tens to a few hundred cached index pages, and the filter is what keeps a much-linked neighbour's edges off the wire (79,675 bytes to 559 at a leaf). The accepted entry for `traverse_outbound_d3_gdrive_1000` bounded its blocks at 635, a tenth above the 575 of `fb642216`; the row now reads 693, which this comparison does not gate because its base already reads 575, and a comparison with the first change's result file `7e3d8c75` (356) does. The entry's bound is therefore 765, a tenth above 693. In that comparison `traverse_outbound_d3_gdrive_250` (401 to 596 to 728) and `traverse_outbound_d3_gdrive_50` (365 to 464 to 570) also regress, by the same two causes: each change alone stays under the floor of 200 and the two together pass it. They are not entered: whether to accept them waits for a ruling, and until it comes that comparison fails on PostgreSQL for these two rows. A bound a tenth above each would be 805 and 630. Not measured on PostgreSQL 17 to 19, whose release notes describe a more efficient index scan for a list of values.

## Before and after

PostgreSQL 16, 108 calls (three callers, four seeds, three methods, depths 1 to 3), every answer equal. Totals: statements 550 to 455, round trips 766 to 671, bytes received 277.3 MB to 221.2 MB, blocks 304,971 to 284,917, bytes sent 225,421 to 254,771. Figures in [base_pg16.tsv](repro/rev139c/base_pg16.tsv) and [head_pg16.tsv](repro/rev139c/head_pg16.tsv).

| Call | Base: statements, round trips, bytes received, blocks | Head |
|---|---|---|
| leaf, `neighborhood`, depth 1, system | 5, 7, 79,675, 34 | 3, 5, 559, 18 |
| 10 neighbours, `neighborhood`, depth 2, system | 7, 9, 7,988,791, 1,563 | 4, 6, 8,988, 230 |
| leaf, `neighborhood`, depth 3, 250 grants | 11, 13, 7,904,570, 5,444 | 7, 9, 3,675, 4,125 |
| hub, `outbound`, depth 1, system | 3, 5, 27,900,312, 7,655 | the same; bytes sent 3,088 to 5,904 |

Blocks rose on two calls, each by 4: `outbound` at depth 1 from the node of 10 neighbours, by the callers of 250 and of 10,000 grants (58 to 62 and 167 to 171).

SQLite, the same 108 calls ([base_sqlite.tsv](repro/rev139c/base_sqlite.tsv), [head_sqlite.tsv](repro/rev139c/head_sqlite.tsv)): statements 478 to 383, rows returned 1,502,316 to 792,876, bytes returned 423.8 MB to 321.4 MB, virtual-machine steps 341 million to 285 million.

## The strict gate

Against the base's result file `fb642216`, with the fixed head's result `08047ac4` (the last commit that changes code; both ran on snapshot `1dea69c28dbde8d5`), `compare --strict-gate` exits 0 on SQLite and 1 on PostgreSQL, on 11 lines. Each is the largest single flight of a `neighborhood` or `meet` row.

| Row | Largest flight, bytes | Round trips | Bytes received | Modelled time, cross-region |
|---|---|---|---|---|
| `graph_meet_4_seeds_cluster` | received 25,051 to 47,052 | 9 to 7 | 51,199 to 48,111 | 402.1 to 362.0 ms |
| `graph_meet_4_seeds_cluster_large` | received 57,070 to 113,270 | 9 to 7 | 120,743 to 114,353 | 444.9 to 404.6 ms |
| `graph_neighborhood_d2_l10_cluster`, and `d6` | received 11,907 to 13,776 | 9 to 7 | 37,540 to 14,517 | 361.6 to 280.6 ms |
| `graph_neighborhood_d2_l128_cluster`, and `d6` | received 263,752 to 522,253; sent 1,818 to 3,578 | 11 to 8 | 748,515 to 553,404 | 590.2 to 502.4 ms |
| `graph_neighborhood_d2_l128_hub`, and `d6` | sent 2,852 to 5,646 | 9 to 7 | 1,348,863 to 1,340,429 | 654.2 to 573.9 ms |
| `traverse_neighborhood_d2_gdrive_1000` | received 6,671 to 13,230 | 12 to 9 | 21,876 to 17,928 | 481.0 to 360.8 ms |

The cause is the change's purpose: the two statements of a level, and their rows, now travel as one flight. On every one of these rows the round trips, the bytes received and the modelled network time fall, on all four network profiles. The extra round trips a large flight costs while the connection's window opens rise by 1 on four rows (the two `meet` rows and the two `l128_cluster` rows) and are inside the modelled times above. Over the 18 `traverse` and `graph` rows both files hold, the modelled cross-region time falls from 8,814 ms to 7,793 ms.

The 11 lines were accepted on review on 2026-12-18 as entries of `bench/accepted.py`, each bounded about a tenth above the value measured at `08047ac4`; with them the gate exits 0 on both engines. The rule itself, the largest flight gating where the round trips fell, is left as it is and is a decision of the benchmark's spec.

## Checks that found nothing

- **Binds.** [binds.py](repro/rev139c/binds.py), [binds.txt](repro/rev139c/binds.txt). Every shape of hop and of the fetch after the walk, with 0 and 5 edge types, at a full chunk: the worst statement binds 32,742 values on each engine, under SQLite's 32,766 and asyncpg's 32,767.
- **Deadlines.** [cuts.py](repro/rev139c/cuts.py), [cuts.txt](repro/rev139c/cuts.txt). 720 walks cut after each statement in turn: each is marked cut, and none returns a node or an edge the full walk does not.
- **Plans.** [plans.py](repro/rev139c/plans.py), [plans_nostats.txt](repro/rev139c/plans_nostats.txt), [plans_sqlite.py](repro/rev139c/plans_sqlite.py), [plans_sqlite.txt](repro/rev139c/plans_sqlite.txt). On PostgreSQL 16, 17, 18 and 19, with statistics and without, each arm of the two-arm hop takes the scan the base's statement for that direction takes; blocks are equal in 11 of 12 cases a version and 3 higher in the twelfth; nothing is spilled to disk that was not; no new whole-table read. On SQLite each arm uses the index its statement used.
- **The generic floor.** [judge_generic.py](repro/rev139c/judge_generic.py). 300 calls on a profile with no range source: the base's statements, the base's answers.
- **Lint and types.** `ruff check`, `ruff format --check` and `ty check` clean on the changed files.

## Found on the base as well

- Finding 1 above.
- Two tests fail when coverage is asked for one module only, on base and head alike: `tests/storage/database/test_embed.py::TestEmbedDialectPaths::test_a_page_of_vectors_binds_one_vector_to_a_row`, both `pgvector` cases ([cov_run1.txt](repro/rev139c/cov_run1.txt), [cov_run2.txt](repro/rev139c/cov_run2.txt)). They pass under the gate's whole-package coverage. Held by a spec, [the vector page tests pass under coverage of one module](../../2026-12-19-the-vector-page-tests-pass-under-coverage-of-one-module/spec.md).

## Not run

The whole suite, `scripts/ci.sh` and `scripts/docs.sh check`: the pull request's CI is the gate on this machine. PostgreSQL 15 by hand; CI runs it. The judge did not run on PostgreSQL 17 to 19; the tree's traversal tests did.
