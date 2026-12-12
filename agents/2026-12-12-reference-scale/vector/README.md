# A full vector window can still miss the nearest visible entries

**INFERRED** · Use exact distance over already-visible candidates when hidden rows must have no effect. Use approximate search only for callers allowed to see the entire graph, and mark every such answer approximate. A full result cannot certify recall. The examined exact alternative still pays for visible chunks. Flat cost at a fixed output size remains unproved.

**READ** · Brief 2 asks for recall at ten by visibility and the cost of exact local reads. The [protocol and replay](protocol.md) give the fixtures, commands, plan counters and [recorded runs](runs/). Claims and table labels follow the [study guide](../README.md). Results on synthetic vectors establish algorithm behavior on those distributions. They do not measure relevance to a reader.

## The read to test

**READ** · At `e1a5c77f`, [embed.py](../../../src/vfs/storage/backends/database/embed.py) selects the vector tier by dialect, index eligibility, extension version and scope. [dialects.py](../../../src/vfs/storage/backends/database/dialects.py) requests relaxed iterative scanning. [search.py](../../../src/vfs/storage/backends/database/search.py) asks for at least 100 chunks for a ten-entry answer. With a partial view, [distance.py](../../../src/vfs/storage/backends/database/distance.py) orders by distance **and** chunk ID with a limit. Only the unrestricted wide shape requests ties on the distance and orders them outside. The reported tier describes eligibility. No achieved recall or comparison with exhaustive search is computed. [rows.py](../../../src/vfs/models/rows.py) creates a pgvector HNSW index with default graph parameters where width allows.

**EXECUTED** · [Captured SQL](statements.jsonl) confirms the extra sort key under a named subtree grant. The replay distinguishes a planner-chosen path for this actual statement from a deliberate walk through one global graph with the equivalent membership test as a filter. The exact reference evaluates cosine directly and prevents the graph from serving the order. None of the scored result lists returned a hidden candidate. Every query checked every candidate ID.

**INFERRED** · The predeclared bar is 95% mean entry recall at ten **in each cell**, with chunk recall also reported. For 32 queries this requires at least 304 of 320 entry slots. Missing results count as misses. The measure ends before lexical fusion, score rounding and path ordering. An exact Postgres ranking is the reference for both engines. Native SQLite exactness is checked separately below.

## Adding only hidden neighbors erased the visible answer

**EXECUTED** · [pair.py](pair.py) used the VFS write, grant, rebuild and search verbs in the scratch checkout. One named caller could read `/visible` under a root posture of `none`. All visible files were indexed first. Only then were the files under `/hidden` added and the store rebuilt. The same mount retained the visible rows and the same query. The test compares the complete serialized ranking on each side, keeping every field. A deterministic eight-dimensional test provider makes every hidden document closer to the query than every visible document. There is no lexical match, so the vector leg must supply the hits. The query requests ten entries. No candidate budget was lowered.

| Visible + hidden files | Postgres current | Postgres exact control | SQLite current |
|---|---|---|---|
| [500 + 5,000](runs/pair-small.jsonl) | 10 → 10, identical | 10 → 10, identical | 10 → 10, identical |
| [25,000 + 25,000](runs/pair-large.jsonl) | **10 → 0**, rows and legs differ | 10 → 10, identical | 10 → 10, identical |

**EXECUTED** · The large current Postgres answers both succeeded without any error or warning. The vector candidate count went from 100 to zero. The captured statements used HNSW on both sides in the plan replay. In the small case neither replay used HNSW, even though the tier field read `native_ann`. The exact control changed only the Postgres vector ordering expression, adding zero to prevent the graph serving the distance order. Its plan replay used no HNSW. A second execution on fresh mounts reproduced all three large-pair reports byte for byte. Both report files had SHA-256 `20931e5deb7172a70ff8da4fe767a5369e1268afee85ca0af824826e005ad830`.

**INFERRED** · This falsifies hidden-row independence in an end-to-end case with half the rows visible. The approximate walk can spend its search on a dense hidden neighborhood. A system that admits no hidden hit can still change an answer because hidden candidates used up the walk. The smaller case shows why a paired regression must check the physical plan.

## One million and ten million chunks

**EXECUTED** · The [1M](runs/search1m.jsonl), [10M with a spill](runs/search10m.jsonl) and [10M built in memory](runs/searchmem.jsonl) graphs at eight dimensions passed the 304-hit bar on all four captured cells. [All grades](runs/grades.tsv) include worst-case entry recall per cell and chunk recall. The exhaustive references are [gold1m](runs/gold1m.jsonl) and [gold10m](runs/gold10m.jsonl). The single-key walk has no entry join. Its results isolate graph traversal and rejection of filtered points. The table reports entry hits out of 320, with captured chunk hits after the slash. Counts of fetched chunk tuples are from the first query of the captured statement.

| Chunks | Visible | Plan | Captured entry / chunk hits | Fetched chunks | Walk off | Relaxed walk | Larger walk |
|---:|---:|---|---:|---:|---:|---:|---:|
| 1M | 0.1% | Sort | 320 / 320 | 1,000 | 1 | 315 | 320 |
| 1M | 1% | HNSW | 320 / 320 | 9,553 | 12 | 320 | 320 |
| 1M | 10% | HNSW | 320 / 320 | 1,116 | 106 | 320 | 320 |
| 1M | 50% | HNSW | 320 / 320 | 181 | 320 | 320 | 320 |
| 10M spill | 0.1% | Sort | 320 / 320 | 10,000 | 0 | 312 | 320 |
| 10M spill | 1% | Sort | 320 / 320 | 100,000 | 19 | 320 | 320 |
| 10M spill | 10% | HNSW | 320 / 320 | 975 | 133 | 320 | 320 |
| 10M spill | 50% | HNSW | 320 / 320 | 192 | 320 | 320 |
| 10M in memory | 0.1% | Sort | 320 / 320 | 10,000 | 0 | 313 | 320 |
| 10M in memory | 1% | Sort | 320 / 320 | 100,000 | 19 | 320 | 320 |
| 10M in memory | 10% | HNSW | 320 / 320 | 975 | 133 | 320 | 320 |
| 10M in memory | 50% | HNSW | 320 / 320 | 192 | 320 | 320 | 320 |

**EXECUTED** · At one million chunks and 0.1%, the relaxed walk returned 13 to 29 candidates for a requested 100. It hit all ten distinct entries on 27 queries and nine on five. The first probe read 24 accepted and 20,036 rejected rows. The larger walk filled all windows, but its first probe examined 102,225 rejected rows and recorded 418,945 shared block references. At 1% the captured statement read 9,553 chunks for a 100-chunk window and recorded 61,577 shared block references. Iteration helps fill lists at the price of more hidden work.

**EXECUTED** · At 10M and 0.1%, the relaxed walks returned 9 to 31 of the 100 requested candidates on both graphs. All 32 windows were short on each. The two mean entry recalls of 312/320 and 313/320 passed, while the worst query on each scored 7/10. The first query rejected 20,088 tuples to return 28 on the original and 20,094 to return 30 on the matched graph. On the matched graph the larger walk filled all 32 windows, rejecting 82,644 rows and touching 398,597 shared blocks on the first query. Median time rose from 702 to 3,513 ms. The captured SQL chose the exact plan, took a median 9 ms and touched 5,107 blocks on the first query. At 1% the 10M plan also sorted exact distances, while the 1M query walked the graph.

**INFERRED** · A result on the current statement can reflect an exact sort. The separate walks establish what filtered HNSW itself achieved. “In memory” refers only to graph construction. The index is a normal Postgres relation when queried.

**EXECUTED** · [Prepared-plan controls](runs/controls/prepared.jsonl) reproduced the captured 1M and matched 10M plan families and hit counts. Under automatic plan selection the server made 256 custom plans and zero generic plans across eight connections. When explicitly forced to use a generic plan, the query-zero controls used a parallel sequential scan of the entire chunk table at every visibility. The 10M controls returned all ten neighbors and took 2.44–3.12 s each. With per-loop rounding the scan reported 9,999,999 rows for 10M.

**INFERRED** · A pooled connection can serve a different mix of parameters than the one-caller runs. Retain both plan families as controls and measure actual plan selection. The forced generic result gives a failure mode to monitor. The automatic test did not select it.

## A wider, tightly clustered workload

**EXECUTED** · On the [100,000-chunk model run](runs/model.jsonl), the current partial-caller SQL used a bounded sort of the visible rows at 0.1% and 1%. At 10% and 50%, Postgres 17.12 planned an incremental sort above the HNSW walk. Those two cells returned 100 candidates on **all 64 queries**. In 40 of them, the first ten distinct entries missed at least one true neighbor. No short-window test could detect those misses.

| Visible | Current entry / chunk hits, each of 320 | Worst current entry hits, of 10 | Single-key walk, iteration off | Relaxed walk | Larger walk |
|---:|---:|---:|---:|---:|---:|
| 0.1% | 320 / 320 | 10 | 1 | 129 | 320 |
| 1% | 320 / 320 | 10 | 7 | 283 | 316 |
| 10% | **293 / 310** | 5 | 23 | 293 | **299** |
| 50% | **249 / 263** | 3 | 96 | 249 | **271** |

**EXECUTED** · The three rightmost columns are entry hits. The larger walk increased three settings together. At 0.1% it raised median elapsed time from 330 to 3,649 ms. The first query touched 91,873 shared blocks counting revisits, versus 66 on the current exact plan. At 50% it still missed 49 entry slots. The graph relation alone occupied 136,577,024 bytes at this width.

**INFERRED** · Selectivity alone is a poor routing rule. Neighbors are clustered on this fixture. A caller's overall visibility does not determine the share of the nearest vectors visible to that caller. A setting chosen on short independent vectors should be tested again on the intended embedding distribution.

## What stops the walk

**READ** · In pgvector 0.8.0 [the scan](https://github.com/pgvector/pgvector/blob/v0.8.0/src/hnswscan.c#L232-L273) resumes from discarded neighbors in batches of `ef_search`. Between batches it checks the tuple threshold and the allocated bytes in a temporary context. [The tuple counter](https://github.com/pgvector/pgvector/blob/v0.8.0/src/hnswutils.c#L852-L897) increments for graph elements and previously unseen neighbors. Once either threshold is reached, remaining candidates can still drain. SQL filter removals count rejected rows and can exceed the nominal threshold.

**EXECUTED** · [The eight settings](runs/controls/settings.jsonl) tested all combinations on the same physical indexes. Each result is entry hits out of 320. The first data column is the eight-dimensional million-row run. The other four use the 256-dimensional model. In the first two data columns only the 64 MiB, 500,000-tuple combinations filled all 32 windows. The 10% and 50% model windows were always full.

| Search width | Work MiB | Tuple setting | 1M at 0.1% | Model at 0.1% | Model at 1% | Model at 10% | Model at 50% |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 40 | 4 | 20,000 | 315 | 129 | 283 | 293 | 249 |
| 40 | 4 | 500,000 | 320 | 173 | 301 | 293 | 249 |
| 40 | 64 | 20,000 | 315 | 129 | 283 | 293 | 249 |
| 40 | 64 | 500,000 | 320 | 320 | 316 | 293 | 249 |
| 200 | 4 | 20,000 | 315 | 129 | 283 | 299 | 271 |
| 200 | 4 | 500,000 | 320 | 176 | 301 | 299 | 271 |
| 200 | 64 | 20,000 | 315 | 129 | 283 | 299 | 271 |
| 200 | 64 | 500,000 | 320 | 320 | 316 | 299 | 271 |

**EXECUTED** · [Server memory samples](runs/controls/contexts.jsonl) followed the scan after each fetched row. At 1M, 0.1%, width 40 and the two defaults, query zero returned 24 candidates and reached 3,670,064 allocated bytes. Raising only the tuple setting yielded 30. The observed allocation crossed the 4,194,560-byte threshold on fetch six and reached 4,456,496. Raising memory as well yielded 100, with 29,884,464 bytes observed. In the model's 10% case the same three combinations each reached only 540,720 bytes on query zero.

**INFERRED** · A larger memory setting alone bought no additional hits here. A higher tuple setting helped the sparsest views until allocation constrained the walk. A wider search improved both broad model views but still failed the 304-hit bar. No one setting resolved both sparse filtering and missed neighbors. A per-query memory threshold also has a concurrency cost. Twenty simultaneous scans at the measured 29.9 MB would consume about 598 MB in that context alone.

## Exact SQLite and near ties

**EXECUTED** · The [1M](runs/gold1m.jsonl) and [10M](runs/gold10m.jsonl) runs matched the exhaustive Postgres top ten for both entries and chunks on all 256 eight-dimensional queries. The visits include the visibility check. SQLite chose path-index probes for the owner subexpression, even though there were no owned rows. At 0.1% visibility on the 10M store, the resulting query visited 1,010,000 rows for 10,000 distance calls.

| Visible | SQLite cosine calls, 1M → 10M | Loop visits, 1M → 10M | Median ms, 1M → 10M |
|---:|---:|---:|---:|
| 0.1% | 1,000 → 10,000 | 101,000 → 1,010,000 | 35 → 530 |
| 1% | 10,000 → 100,000 | 110,000 → 1,100,000 | 36 → 414 |
| 10% | 100,000 → 1,000,000 | 200,000 → 2,000,000 | 105 → 1,707 |
| 50% | 500,000 → 5,000,000 | 600,000 → 6,000,000 | 283 → 3,543 |

**INFERRED** · At a fixed vector width the cosine work on this fixture follows the number of visible vectors. The rest of the captured SQLite statement can depend on invisible paths. A fixed visible workload of 10,000 vectors yields 110,000 and 1,010,000 visits at the two sizes. This comparison fixes cardinality only. Ownership skew and statistics can change the plan.

**EXECUTED** · [The independent SQLite check](runs/precision.jsonl) matched every ordered 100-chunk window across 128 model queries, using an arithmetic visibility predicate in place of the captured path predicates. On the same inputs, SQLite and Postgres exhaustive top tens differed on three chunk sets, with one differing entry set. At 10% visibility, query 16, SQLite tied IDs 80896 and 80986 at distance 0.3426478505. Postgres separated them at 0.3426479101 and 0.3426478905. The double-precision check on the same stored floats also preferred 80986. The Rust [cosine referee](../../../src/vfs/models/vector.py) had 318/320 chunk overlap with Postgres at 50%. These are arithmetic differences separate from the losses on graph walks.

**INFERRED** · An exact scan is exhaustive within the engine's arithmetic. Bit-for-bit ranking across engines at near ties needs one specified arithmetic and tie rule, plus a test that runs it at the selection boundary. Re-sorting a truncated candidate list cannot recover a candidate excluded at that boundary.

## What a visible-first read costs

**EXECUTED** · [eligible.py](eligible.py) specialized the disjoint branches described in [ranges.py](../../../src/vfs/storage/backends/database/ranges.py) for a single path grant, one owner check, no pending relabel and no scope filter. It materializes visible IDs, then reads each owner's chunks through the existing index. SQLite pins the branch indexes and loop order. Postgres uses a lateral lookup with `OFFSET 0` and orders by distance plus zero to avoid an approximate walk. The test returns only IDs and distances. [At one million](runs/eligible1m.jsonl) and [ten million](runs/eligible10m.jsonl), it matched the exact ordered 100 IDs on query zero in each of the eight cells per engine. No additional persistent index was built for this query.

| Visible | Postgres base rows, 1M → 10M | SQLite visits, 1M → 10M |
|---:|---:|---:|
| 0.1% | 1,100 → 11,000 | 1,200 → 12,000 |
| 1% | 11,000 → 110,000 | 12,000 → 120,000 |
| 10% | 110,000 → 1,100,000 | 120,000 → 1,200,000 |
| 50% | 550,000 → 5,500,000 | 600,000 → 6,000,000 |

**INFERRED** · Brief 1 pays zero additional index writes per visited file for this alternative. It needs the existing entry and owner indexes plus the usual embeddings. The query pays a materialization and one score per visible vector. The measured counts are consistent with ten vectors and one entry read per visible file, plus a visible-ID scan in SQLite. At 100M chunks and a 50% view the implied scoring work is 50M cosines. A query serving ten results cannot claim output-sized work on that path.

## The same grants and vectors with nine million extra hidden chunks

**EXECUTED** · [The fixed-grant experiment](runs/controls/frozen.jsonl) compared the same visible IDs, paths and embeddings in two stores. The smaller one held 100,000 files. The larger added 900,000 inaccessible files under another root. Each file contributed ten vectors. Every cell ran 32 queries on both the captured statement and the visible-first variant. All 1,024 returned lists shared their respective exact SQLite ordered top ten, checked by digest across each cohort's 32 queries. The table counts base-relation visits from the first Postgres plan and loop visits on SQLite. Each variant executes one SQL statement per vector query.

| Visible files | Captured Postgres, 100k → 1M files | Captured SQLite, 100k → 1M | Visible first, Postgres at both sizes | Visible first, SQLite at both sizes |
|---:|---:|---:|---:|---:|
| 100 | 1,100 → 1,100 | 101,000 → 1,001,000 | 1,100 | 1,200 |
| 1,000 | 18,680 → 11,000 | 110,000 → 1,010,000 | 11,000 | 12,000 |
| 10,000 | 2,229 → 110,000 | 200,000 → 1,100,000 | 110,000 | 120,000 |
| 50,000 | 362 → 3,398 | 600,000 → 1,500,000 | 550,000 | 600,000 |

**EXECUTED** · Postgres switched from HNSW to a sort in the middle two cohorts. In the largest cohort both current plans used HNSW. SQLite added exactly one visit per extra hidden file at each level under the captured plan. The visible-first query's visits stayed flat at fixed visibility, with zero additional persistent indexes. At 50,000 visible files in the smaller store the exact Postgres alternative incurred 550,000 visits instead of the graph query's 362.

**INFERRED** · The alternative removes a dependence on hidden files in this fixture at an explicit cost in visible rows. The projection for the experiment is an input fixture, built only to hold grants fixed. The query can run against existing entry and chunk indexes. The alternative returns only IDs and distances. A full verb would also need to fetch and authorize the selected metadata.

**EXECUTED** · [A separate graph-only control](runs/controls/fixed.jsonl) held the first 10,000 vectors eligible at each scale. The exact owner-range scans read 10,000 rows on each engine at both sizes and agreed on every ordered top ten. A relaxed walk through the smaller graph found 320/320 entries. Both 10M graphs found 315/320. Five of 32 ordered top tens changed from the smaller graph to the original 10M graph. Three changed between the two 10M constructions on identical input data.

**INFERRED** · The graph-only comparison changes graph construction as well as hidden cardinality. It cannot attribute the five changed lists exclusively to hidden additions. Equal aggregate recall can also conceal different misses. The paired VFS test and the fixed-grant work counts remain separate evidence.

## Why graph construction slows down

**EXECUTED** · [Four matched builds](runs/spill.jsonl) used the first 100,000 eight-dimensional vectors on one warm unlogged table, HNSW defaults, one backend, no parallel maintenance workers. [The harness](ddl/spill.py) varied only the maintenance memory setting between builds and rolled the index back after each measurement. Postgres statement counters and graph notices show the change.

| Maintenance MiB | First spill, tuples | Shared block hits | Shared reads | Time, s |
|---:|---:|---:|---:|---:|
| 128 | None | 100,102 | 954 | 29.56 |
| 16 | 22,466 | 149,838,895 | 989 | 91.39 |
| 16 | 22,472 | 149,927,297 | 999 | 91.94 |
| 128 | None | 100,063 | 971 | 25.89 |

**EXECUTED** · Statement-level temporary block writes were zero even on the slow path. Shared hits alone grew by about 1,500 times and mean duration by 3.3 times. The one-million build used 790 MiB and completed without a spill. Its index occupied 334,381,056 bytes. At 10M the two builds produced nearly equal index sizes. Both recorded zero temporary writes. The build that spilled had **753 times** as many shared hits plus reads, counting repeated visits.

| 10M build | Backends | First spill, tuples | Shared hits | Shared reads | Index bytes | Time, s |
|---|---:|---:|---:|---:|---:|---:|
| [2,000 MiB](runs/ddl/build10m.txt), [counts](runs/ddl/stat10m.csv) | 2 | 2,930,731 | 5,764,325,668 | 1,838,832,363 | 3,342,295,040 | 16,271.77 |
| [7,500 MiB](runs/ddl/buildmem.txt), [counts](runs/ddl/statmem.csv) | 1 | None | 9,591,835 | 501,774 | 3,344,384,000 | 4,753.57 |

**INFERRED** · The large builds overlapped under different machine load and used different worker counts. The smaller alternating experiment is the stronger test of changing memory alone. A shared read can be satisfied by the operating system's cache. These counts cannot identify physical disk traffic.

**READ** · In [pgvector's build code](https://github.com/pgvector/pgvector/blob/v0.8.0/src/hnswbuild.c#L492-L534), reaching the graph's memory budget calls `FlushPages`, then switches to `HnswInsertTupleOnDisk` for subsequent tuples.

**INFERRED** · Working through shared relation pages can be costly even if those pages are cached. A temporary-file counter alone would miss this change. Linear extrapolation from the two serial spill points gives about 6.95 GiB per 10M vectors at this width before allowance for other processes and allocation variance. This is an estimate for this index type, width and build mode. Repeat the test per target width and graph configuration. These are offline index builds. Ordinary inserts into an existing graph follow a different path.

## An answer that warns on a miss

**EXECUTED** · [answer.py](answer.py) found a full-window miss on the captured Postgres statement at 10% visibility. For [model query 3](runs/answer.jsonl), entry 9039 was second in the exhaustive ranking and absent from the graph top ten. The [count checks](counts.py) exercise three scratch response shapes on those same candidates.

| Comparison | Returned method | Status | Reported recall | Warning |
|---|---|---|---:|---|
| None | Approximate | `unverified` | Unknown | Nearest entries may be missing. No exact comparison ran. |
| Exact reference available | Approximate | `below_target` | 9/10 | Approximate recall 90% (9/10) fell below 95%. |
| Return that reference | Exact | `recovered` | 10/10 | Approximate recall 90% (9/10) fell below 95%. Exact results returned. |

**INFERRED** · These fields are a research demonstration. Measuring recall for one answer requires an exhaustive result or an independently certified reference. If that work runs, return the exact result. Under a partial view, do not expose a warning triggered by a hidden-dependent graph miss. Avoid the graph in the first place. This example uses the partial fixture only to reproduce the failure.

## Decision and falsification

**INFERRED** · For a governed exact search, resolve the complete visible relation in the same snapshot as the embeddings before ranking. Use the disjoint everyone, grant and owner arms with live relabel handling. Prevent approximate access to the distance ordering and verify the plan. Use the same order for merges, with stable tie keys that hidden inserts cannot renumber. Avoid depending on a planner's estimate of the caller's share. A globally built approximate graph can depend on every hidden point even when filtering rejects all of them.

**INFERRED** · For an explicit approximate mode, the answer should carry a warning that nearest entries may be missing, a method field, and an unverified per-answer recall status. If an exhaustive comparison runs, report the measured hit count and requested count or return the exact answer. Never infer recall from list length. In a view requiring hidden-row independence, select the exact path in advance. Switching according to hidden density or a short graph walk can itself disclose information.

**INFERRED** · Remaining experiments should run the same protocol on production embeddings and grants, including multiple clauses, ownership, relabels, identical documents, skew, concurrent writes and rebuilds. Repeat on the supported Postgres versions with both generic and custom plans, before and after statistics refresh. The compact scales do not exercise the storage width of the full VFS schema. No tested approach establishes constant work in the visible corpus size for general exact nearest-neighbor search.
