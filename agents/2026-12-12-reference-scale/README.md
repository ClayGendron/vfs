# Does vfs hold at the reference scale?

**INFERRED** · **The current system does not meet the three contracts.** Freshness can change ranking. Hidden rows can change the visible answer. One PostgreSQL database served the measured mix, but a shared parent serialized sibling creates. The most urgent design change is to give each reader one correct view of live, authorized versions before counting, pruning or scoring. A faster build of stale statistics would keep returning the wrong winner.

**READ** · The [reference](../../AGENTS.md) has ten million files, about a hundred million chunks and a thousand people with agents. The night asks for a million files in six hours, with a working test of 50 files/s and ten embeddings per file. PostgreSQL is the server and SQLite the local engine.

**EXECUTED** · All committed work is under this directory on a research branch based on `dev` at `e1a5c77ff1d25def1517b4d40378d5058a9a2d26`, one commit after the brief's `85936954`. The [intervening change](https://github.com/ClayGendron/vfs/commit/e1a5c77ff1d25def1517b4d40378d5058a9a2d26) added policy and serving behavior. All implemented alternatives run against disposable stores or as in-process research hooks. Shipping sources and tests are unchanged.

## Read the three decisions

1. **INFERRED** · [Index maintenance](index-strategy.md). Refresh dirty revisions and retire superseded slots together. Use binary merges to limit the increase in work over the day. Fold compatible postings in restartable leaves, preserve later writes and audit derived state. Reserve retokenization for incompatible or missing inputs. Keep embedding debt independently recoverable.
2. **INFERRED** · [Visibility and recall](visibility.md). Resolve membership and observable planning decisions in the authorized view. Read visible chunks first for selective exact work. Global vector graphs and graph priors cannot supply the strong hidden-row contract on partial views. Exact scoring scales with the visible data.
3. **INFERRED** · [One database under traffic](concurrency.md). Reduce transaction prologues and shorten critical sections. Keep version and authorization proofs. An attempted counter change removed waits and then accepted a stale conditional copy. Its replacement must change reads and mutation guards together.

## What was measured

**EXECUTED** · The measurements below have different scopes. A real VFS call exercises the code paths with the specified settings. An isolated kernel, shadow schema or replay of captured SQL establishes only that part's behavior. All experiments used generated data. Clocks came from a shared Linux host with four CPU equivalents and 16 GiB of RAM. Population, contention and physical plans affect those clocks. Regression assertions use counts, result fields and digests.

| Question | Observation | Evidence |
|---|---|---|
| Can refresh change rank? | Both engines rank b, c, a after a five-file change and a, b, c after a clean build. A deletion-only rebuild can keep counting eight documents when only three remain. | [Actual baselines](index/README.md) |
| Does 2,500-file work stay flat? | Statement counts alone miss a whole-table PostgreSQL publication scan. Smaller updates remove it on the fixture. Visits still differ at 100k and 1M. | [Scale probes](index/README.md#3-the-same-statements-can-visit-a-different-number-of-rows) |
| Can time-based amplification be reduced? | Four gram keys peaked at 388 posting rows with 96 deltas and 28 under binary merging on one leaf. A day with 1.26 million changes matched all 1,331 final leaves to clean extraction on each of two schedules per engine. | [Posting protocol](passes/README.md) and [96 ticks](carries/README.md) |
| How costly is the existing full pass? | Actual million-file VFS rebuilds took 350.13 s on PostgreSQL with traffic and 171.03 s on SQLite without external traffic. Both used a largely three-byte cold population, about one chunk per file and no provider. | [Work by phase](load/rebuild.md) |
| Can a body-free fold match clean postings at reference cardinality? | Both engines compacted 10 million synthetic files with 100 million chunk ids after one million replacements. Every stored leaf matched a new extraction from final text. The generator is highly repetitive. | [10,000 leaves](index-strategy.md#at-ten-million-files-and-one-hundred-million-chunk-ids) |
| Can a hidden edit change statistics without changing hits? | After a soft deletion, rewriting an inaccessible file and rebuilding changed all four accepted named search scopes on both engines. | [Lifecycle races](side/membership.md) |
| Are the side passes safe? | A missing mirror and a concurrent parent purge allowed a repair to recreate a dangling edge. A hidden link changed a visible ranking. | [Repair](side/endpoint.md) and [signals](side/README.md) |
| Can the embedding path keep up? | The stock two-batch creates passed. Twelve paced overwrite batches with pending repair reached **47.57 files/s** with live PostgreSQL HNSW and 53.04 on SQLite. Deferring the small graph achieved 51.01 including its build. The repair prototype also recovered 9,888 missed vectors after interruption. | [Provider and pipeline](embedding/README.md) and [vector writes](landing/README.md) |
| Are read costs independent of hidden rows? | Only point read was flat from 100k to 1M files at fixed visibility. A fixed 100-visible cohort needed 18,520,297 PostgreSQL visits for one scoped search at 1M files. | [Full matrices](reads/README.md) |
| Does filtering preserve nearest neighbors? | With 25,000 visible files, adding 25,000 closer hidden vectors changed ten PostgreSQL results to zero without a warning. Exhaustive controls kept all fields. | [Vector runs](vector/README.md) |
| Does the planner protect recall? | The captured query reached 320/320 per cell on the 1M and both 10M eight-dimensional graphs. A 256-dimensional local model at 100k fell to 249/320 at 50% visibility despite full windows. | [Recall and plans](visibility.md#a-filtered-graph-can-lose-all-ten-answers) |
| Does a mixed workload complete? | Each engine completed 6,900 reads and 2,300 foreground writes alongside two 10,000-file batches. At 16 PostgreSQL callers, 311/320 sibling creates queued. | [Traffic](load/README.md) |
| Can the load and the model run together? | With 1,021,273 initial vectors and exact reads, both engines cleared the two refresh windows. Repeating with an overlapping rebuild left 10,000 later notebook revisions pending on both. SQLite rejected 64 foreground writes. | [Combined runs](landing/mix/README.md) |
| What serializes calls? | Forced wait probes on PostgreSQL 15 through 19 verified 23 dependencies on each of five server versions. All 1,575 PostgreSQL and 315 SQLite held-section read controls completed. | [Inventory and statement ledger](locks/README.md) |

**INFERRED** · Passing a burst, a fixture or an exact sample cannot certify a deployment. No measurement combines ten million realistic files, a populated hundred-million-vector graph, six hours of writes, real access skew, foreground traffic and the production provider. No new user-facing size limit follows from a slow result.

## How to read the evidence

**READ** · EXECUTED means an observation from a run. READ means a cited source, contract or code path. INFERRED means a design choice, extrapolation or conclusion. A label on a paragraph covers the following table. A label on a heading applies to its section unless superseded. The experiment notes link to replay commands, inputs and raw observations. Run live commands only in fresh disposable stores. They create, alter and drop their own fixtures.

**READ** · From the checkout root with the locked project environment installed, run `uv run --no-sync python agents/2026-12-12-reference-scale/check.py` to validate the committed counts, result digests and local links. The [checker](check.py) needs no provider, database or network. The study-specific instructions cover rerunning the live workloads. Exact timing and queue lengths can change on replay.
