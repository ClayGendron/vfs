# Code review of the repair of the first change: it lands, with five small fixes made after it and four questions left

Written on 2026-12-17. It covers the repair of `perf/google-drive-scale-performance` between `1bc11eba` and `4b112b94` (22 files under `src`, `crates` and `tests`, 452 lines added and 599 removed), which answers the "First change" section of [the 2026-12-16 review](2026-12-16-code-review.md), and it judges the change as it would now land on `dev`. Every figure below was executed on SQLite and on PostgreSQL 16.16 with pgvector 0.8.1, on copies of the schema 41 snapshot at scale `small` (about 40,500 entries and 56,171 chunks), with synthetic callers of up to 100,000 grants. The scripts are in [repro/rev137b](repro/rev137b).

## Verdict

- **Security.** No leak was found. Two corpora that differ only in files and edges a caller cannot see gave identical rows, scores, errors and warnings for hybrid and lexical search, grep, paged glob, `ls`, traverse and `stat`, on both engines.
- **Correctness.** No wrong answer was found. Where the repaired head answers differently from `dev`, `dev` had stopped at its wall and returned less.
- **Scale.** Nothing measured is worse than `dev`. The repair removed the sort that spilled and the statement that carried a whole page of vectors. It also gave back part of the gain the change had made for callers with many grants, most of it to one avoidable cost in application code.
- **Design.** The repair is a subtraction: 147 fewer lines than the change it repairs. One switch it added reads an engine fact off a field that declares something else.

It lands. The small fixes the review asked for are in, listed under "Fixed on the branch".

## The findings of the first review, as they stand

| Finding of 2026-12-16 | Status | The count that shows it |
|---|---|---|
| Ranked search scans every chunk and spills its sort | fixed | PostgreSQL, vector search at 1,000 grants: no sequential scan of chunks and 0 temp blocks, where the change wrote 2,202 |
| The term interner's hash can be steered | fixed | the standard keyed hash is back; 20,000 chosen tokens fill more than 10,000 of 65,536 buckets where they had filled 32 |
| Planner settings live on the connection | fixed | one pooled connection reads `jit = on` and `plan_cache_mode = auto` after a partial `stat`, a `grep`, a system call, an error and a rollback; a warm partial `stat` is 3 statements where `dev` sends 4 |
| The visible-set statement picks the wrong index | fixed by returning to the statement `dev` had | the repair measured the count statement at 800,000 entries at 65,595 buffers where the change read 5,516,414; the review did not measure it again |
| Statements grow with grants and candidates | partly | search candidates travel in slices of the budget again and glob no longer sends the grant list (622 bytes sent where the change sent 49,166); grep, the search scan and traverse still carry the grant list in one statement, on purpose |
| SQLite glob with a literal prefix walks the directory | fixed | 700 VM steps where the change took 60,800 |
| A page of vectors is one statement | fixed | largest message 9.8 MB where the change sent 26.0 MB; 0 temp blocks where it wrote 3,179 |
| The rights cache counts entries while bytes fill first | not changed | the entry cap of 16,384 is pinned by a test that holds 2,500 callers; the byte weight still under-counts by about 1.23 times |
| The lexical statistics read lost its parallel plan | returned to the statement `dev` had | not measured again at 2,200,000 rows |
| ULID decoder accepts a wrong width | fixed | a stored value of 0, 15, 17 or 32 bytes is refused |
| Nearest-neighbour prelude with no effect | removed | |
| Body-join guard switches off at 256 covered targets | not changed | removing it would send hidden bodies' bytes over the wire |
| Scan page of 256 rows raised to 1,024 | not changed | a full rebuild on PostgreSQL is 444 round trips where `dev` takes 1,659; four times the rows are held per fetch |
| The pin in `test_statistics.py` was loosened | not restored | restoring `dev`'s statement made a grep by a caller of 10,000 grants 53 statements where it is 11, and SQLite returned nothing at its wall |

## What the repair gave back

The change had made ranked search much cheaper for a caller with many grants, by one statement that also sorted every chunk. The repair returned to the statements `dev` sends. The spill is gone and part of the gain went with it.

| PostgreSQL, warm, one search | `dev` | the change | the repair |
|---|---|---|---|
| Vector, 1,000 grants: statements / bytes sent / temp blocks | 34 / 851 KB / 0 | 17 / 204 KB / 2,202 | 29 / 597 KB / 0 |
| Vector, 10,000 grants: statements / temp blocks | stopped at its wall | 17 / 2,659 | 122 / 0 |
| Lexical, 1,000 grants: statements / bytes sent | 22 / 559 KB | 15 / 170 KB | 17 / 306 KB |
| Hybrid, caller of the 1,000-user corpus: statements | 31 | 17 | 27 |

On SQLite a lexical search by a caller of one grant takes 913,700 VM steps, as on `dev`, where the change took 55,400.

## Findings

Severity is `critical` for a leak, corruption or wrong results, `major` for a broken contract or a failure at the reference deployment, `minor` otherwise. Each finding was reproduced before it was kept.

### 1. The clause fan is built in application code on every search and thrown away (major, scale; in `dev` already, returned by the repair)

`_visible_corpus` in `lexical.py` asks the view for its visibility clauses on every call. Where the dialect joins a range list, which is both engines, it then reads the visible set and never reads the clauses. The PostgreSQL vector leg builds them a second time. The view does not keep them. At 10,000 grants on PostgreSQL the clause expressions take 3.8 s of a 4.2 s lexical search and 6.8 s of an 11 s hybrid search, about 160,000 SQLAlchemy operator calls, on the event loop; the engine's work for the 104 vector statements is 220 ms. The cost is about 0.4 ms of processor time per grant per search. Evidence: `prof_search.py`.

### 2. The vector statement's shape is chosen by a field that declares something else (minor, design and tests; added by the repair)

`_vector_leg` joins the visible set once where the profile has a `range_fence`, and otherwise sends one statement per visibility clause. `range_fence` declares the prefix of a common table expression. PostgreSQL has none because the lexical join plans better without it, and the vector leg inherits that as if it were a fact about vector search. A mutant that makes PostgreSQL join the visible set, the shape that spills, passes all four conformance tests named for the bounded sort. Both shapes return the same 100 chunk and distance pairs at 10,000 grants. On PostgreSQL the fan is 1 statement at 1 grant, 11 at 1,000, 104 at 10,000 and about 340 at 33,000: about one statement per 96 grants, as on `dev`. Evidence: `vecrows.py`, the mutant `M6`.

### 3. On SQLite the visible-corpus aggregate reads every doc row of the epoch on every partial search (minor, scale; in `dev` already, fixed by the change, returned by the repair)

`docs.join(visible)` plans as a search of `vfs_lex_docs` by epoch with a probe of the visible set: 908,000 VM steps at 1 grant and 964,000 at 1,000, for 56,171 rows. The change had driven the join from the visible set. Evidence: `sqlite_agg_eqp.py`.

### 4. The planner-settings test cannot see session scope (minor, tests; added by the repair)

A mutant that sends `set_config(..., false)` passes `test_the_range_settings_hold_in_the_partial_read_and_leave_the_connection_as_found`, because the read transaction rolls back and a rollback undoes a session-level setting too. Nothing leaks today. The test would not catch a caller that commits. Evidence: `settings_leak.py`, the mutant `M1`.

## What was measured and found to be no defect

- **The partial index pass reads twice the blocks on PostgreSQL.** `control_refresh_2` reads 2,443,850 blocks where the change read 1,178,527, with the same 65 statements. One statement, the read of the base epoch's document frequencies for the pass's terms, runs 15 times a pass. With the planner settings on every connection the change ran it under a custom plan, which scans the whole epoch of `vfs_lex_df` (10,296 blocks for 5,000 terms, 325,248 rows filtered away). Under the default it takes the generic plan after five executions, an index probe per term (about 3 blocks a term). The probe is in proportion to the terms the pass touched; the scan is in proportion to the base vocabulary, which at the reference deployment is far larger than a pass's terms. The count is a product of a small base epoch. Forcing a custom plan would move the number and not the cost. Evidence: `refresh_blocks.py`.
- **Answers that differ from `dev`.** A traverse by a caller of 10,000 grants returns 3 rows where `dev` returns 2 with a truncation error: `dev` stopped at its wall. The fingerprints of the 10,000-grant searches vary with the wall in the same way.
- **The grant list bound whole into grep, the search scan and traverse.** No statement failed at 33,000 or 100,000 grants on either engine; an array or a JSON list is one parameter, and no statement took more than 25. Grep at 100,000 grants is 10 statements and 7.0 MB sent on PostgreSQL. On `dev` the same grep at 10,000 grants is 52 statements and 5.6 MB, and at 33,000 grants it returns nothing at its wall.
- **Glob judged in application code.** A caller who sees 5 of 10,000 children takes 10 statements on PostgreSQL where `dev` takes 11, and rows match `dev` for 17 edge patterns and 4 callers.
- **Candidate slices.** The visible chunks are a set union of membership statements with no limit inside a slice, so the merge is exact; 100,000 candidates are 4 statements at a budget of 32,668.

## Fixed on the branch

Five small changes followed the review, each with a test seen failing first, to `7e3d8c75`: 13 source lines in two files, and tests.

- **The clause fan is built only where a leg reads it, once per view** (finding 1). A lexical search builds it no times where it built it once; a hybrid search on PostgreSQL builds it once where it built it twice. Profiled calls of a lexical search at 10,000 grants fell from 5,630,293 to 403,763 on PostgreSQL and from 5,296,835 to 70,319 on SQLite. Statements and bytes sent are unchanged.
- **The visible-corpus aggregate is driven from the visible set on SQLite** (finding 3). A lexical search by a caller of one grant takes 250,900 VM steps where the repair took 913,700; PostgreSQL keeps its plan and its counts.
- **That join is held to the docs' entry index by the SQLite profile's index hint.** The first run of the whole suite showed why: on a connection that had not yet loaded the statistics, SQLite kept the visible set outside and read the whole epoch of docs for each visible entry, and the plan test failed four runs in six. With the hint the plan is the same with and without statistics, at 200 and at 5,000 files, and the test passed twelve runs in twelve. The result files of `7e3d8c75` were measured before the hint, with the statistics loaded, on the plan the hint now holds.
- **The planner-settings test commits its probe** (finding 4), so the session-scope mutant fails.
- **The vector statement's shape is pinned on both engines** (the tests half of finding 2): one statement that joins the fenced visible set on SQLite, one statement per visibility clause and none that reads the visible set on PostgreSQL. The mutant that joins the visible set on PostgreSQL fails. The switch itself stands; see the first question below.
- **The pin in `test_statistics.py` is tightened to the present shape**: the caller's own row predicate appears exactly once in each overlay statement. The wider index set stays, because the change seeks a direct-child glob's children through `ix_vfs_entries_live_children` on purpose.

| One warm search, statements / median ms | `dev` | the change | the repair | after these fixes |
|---|---|---|---|---|
| PostgreSQL lexical, 1,000 grants | 22 / 1,311 | 15 / 54 | 17 / 180 | 17 / 95 |
| PostgreSQL lexical, 10,000 grants | 15 / 10,508, stopped at its wall | 15 / 178 | 17 / 2,007 | 17 / 316 |
| PostgreSQL vector, 1,000 grants | 34 / 1,691 | 17 / 109 | 29 / 628 | 29 / 665 |
| PostgreSQL vector, 10,000 grants | stopped at its wall | 17 / 239 | 122 / 6,697 | 122 / 6,229 |
| SQLite lexical, 1 grant, VM steps | 913,500 | 55,400 | 913,700 | 250,900 |
| SQLite lexical, 10,000 grants, VM steps | 5,572,200 | 609,300 | 1,577,700 | 955,000 |

The milliseconds are medians of three runs on one machine with the database beside the client; they show direction and gate nothing.

Against `dev` the benchmark's gate still prints lines for this head, and each was read:

- **The 10,000-grant rungs of search and traverse** differ in rows, bytes received and fingerprint because `dev` stopped at its wall there. The vector rung's 122 statements are the clause fan of the first question below.
- **The partial index pass's blocks** are the generic plan described above.
- **A full rebuild's largest flights** (2.4 MB received on `dev`, 9.7 MB here) follow the scan page of 1,024 rows, which also takes the rebuild from 1,659 round trips to 444.
- **Ratio checks** (`hub_neighborhood`, `wide_ls_member`, the search ladders at 1,000 against 100 grants, and on SQLite at 10,000 against 1,000) worsened as ratios while every count under them fell: the small case fell further than the large one. On SQLite the aggregate that scanned the whole epoch cost the same at every rung and hid the part that follows what the caller sees.

## Left as questions

Each is a choice about design and is written as a spec of its own before it is built.

- **One vector statement on both engines.** Five single-statement shapes were tried on PostgreSQL at 1,000 and 10,000 grants. Four of them (the visible set fenced, unfenced, the candidates fenced, an `OFFSET 0` subquery) scan every chunk and write 1,800 to 2,700 temp blocks. One holds: the visible set driving a `LATERAL` subquery per entry, with 0 temp blocks, no scan of chunks and the same rows, at 20,560 buffers for 1,000 grants (the fan: 11 statements, 13,472 buffers) and 103,038 for 10,000 (the fan: 104 statements, 94,851 buffers). It would remove the fan and the switch of finding 2, and a vector search would no longer send more statements as a caller's grants grow. It pins a join order with a planner fence, and it was measured on PostgreSQL 16 alone. Evidence: `variants.py`.
- **Where a caller's grant set lives.** The grant list still travels with every statement of grep, the search scan and traverse (about 330 KB a statement at 10,000 grants), and the PostgreSQL visible set scans `vfs_entries` sequentially at 10,000 point grants, on `dev` as well.
- **The rights cache's bound.** 22 to 48 callers of 1,000 grants fill the 64 MiB byte budget while the entry cap is 16,384.
- **The Rust worker pool.** The index build takes every core of the machine.

## Not checked

A mutant of the Rust hasher; the memory of a page of vectors; the resident size of the rights cache; SQLite VM steps for the glob edge patterns; coverage; PostgreSQL versions other than 16.
