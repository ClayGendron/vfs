# Vector measurement protocol

**INFERRED.** The provisional bar, chosen before running the queries, is mean recall@10 at least 0.95 in each visibility cell, reporting worst individual query and short windows separately. A returned hidden row is always failure. A pass on a workload cannot certify any individual answer.

**INFERRED.** Use 32 deterministic queries per cell, for 1M and 10M chunks, ten per entry, 0.1%, 1%, 10% and 50% of entries visible. Compare the first ten distinct entries by maximum chunk similarity in the 100-chunk candidate window with the exact ten. Also measure top-ten chunk overlap. Include a wider vector sanity check. Report the engine's plan, distinguish the current two-key partial-caller path from a deliberate approximate walk, and use the same vectors for SQLite's exact scan.

## Fixture and counters

**EXECUTED** · Environment for the measurements was Linux x86-64, Python 3.13, the locked environment at `e1a5c77f`, Postgres 17.12, pgvector 0.8.0, SQLite 3.46.1 with statement scan status, sqlite-vec 0.1.9. The instance had four CPU cores of quota and 16 GiB memory shared with several other experiments. Postgres used 768 MB shared buffers, 4 MB work memory and JIT off. HNSW started with `ef_search=40`, `max_scan_tuples=20000`, `scan_mem_multiplier=1`. The measurements use local connections and a shared machine. Median milliseconds include execution and fetching 0–100 rows into Python on a single connection. Timing excludes query embedding, plan inspection and the other search legs. Different contention and cache states make the medians descriptive only.

**EXECUTED** · [capture.py](capture.py) records the vector statement from a successful two-file VFS search, one subtree grant to a named caller under root posture `none`. [statements.jsonl](statements.jsonl) removes temporary schema prefixes. Each replay binds another vector and substitutes a subtree path throughout the captured parameters, including owner exclusions. Postgres receives literals and a fresh plan, without the driver's prepared-statement cache. This isolates the current SQL from other search costs. [pair.py](pair.py) separately runs full VFS verbs on one mount and compares every field with the original row identities intact. Its Postgres exact control adds zero to the distance solely to prevent an approximate plan and verifies that the graph disappears. The control keeps the original tier field to isolate the plan change.

**EXECUTED** · [build.sql](ddl/build.sql) uses ten normalized eight-dimensional vectors per entry, sampled uniformly in the cube before normalization with a fixed Postgres seed. All entries are live files. [rights.sql](ddl/rights.sql) assigns visibility by the entry integer modulo 1,000 and nested subtrees. Width and integer keys keep ten million actual vectors affordable. These are compact projections with equivalent gates in this fixture, no payload column, one grant, no owner matches and no pending relabel. [copy_sqlite.py](copy_sqlite.py) streams the same Postgres vectors through binary COPY and reverses the component byte order into sqlite-vec's packed float32 format on a little-endian host.

**EXECUTED** · [model.py](model.py) independently regenerated 100,000 vectors using the [notebook generator](../embedding/pipeline.py), revision one, and the local 256-dimensional potion-base-8M model. The first 10,000 stored model vectors matched the checksum from the separate VFS ingest. The aggregate was `md5(string_agg(md5(vector_send(embedding)), '' order by id))`, **4bea4b16428dee7665835d7ba00ff82e** for regenerated IDs 0–9999 and ingest IDs 11–10010, after the seed notebook. The 32 model queries name deterministic report IDs, sections and three topical words. This is a near-duplicate stress test.

**EXECUTED** · [recall.py](recall.py) compares exact Postgres distance ordered by ID at ties with the captured query, a separate single-key walk through HNSW filtering on the equivalent bucket, and two walk controls. `off` disables iterative scanning. `larger` sets work memory to 64 MB, `ef_search` to 200 and `max_scan_tuples` to 500,000 together. This sensitivity test cannot attribute a gain to one setting. Each graph-only experiment checks its query-zero plan for the HNSW index. Each exact reference orders by the distance plus zero and verifies no graph. A short list still has ten in the denominator. The reference takes 100 chunks. No entry owns more than ten chunks, so at least ten distinct entries fit when 100 visible chunks exist. Entry ranking means the best chunk for each entry with ties broken by chunk ID, before fusion, rounding or path sorting.

**EXECUTED** · Query-zero Postgres plans use `EXPLAIN (ANALYZE, BUFFERS, TIMING OFF, FORMAT JSON)`. The output includes executor rows and filter removals multiplied by loops for base relations, with rounding of per-loop averages on Postgres 17. It does not count internal graph distance evaluations, dead tuples, index comparisons or intermediate CTE rows. Shared hit + read blocks include repeated references. SQLite visits are the summed `SQLITE_SCANSTAT_NVISIT` loop counters from [visits.c](../index/visits.c), including CTE scans. A separate instrumented query counts calls into sqlite-vec and checks its result against the untouched statement. The counts are different units on the two engines.

**INFERRED** · A deterministic input does not imply a deterministic HNSW graph. Parallel insertion, index-level randomness, sampled statistics and planner changes can alter a replay. The test checks work and result invariants instead of pinning times or approximate recall to a previous sample.

## Build controls and replication

**EXECUTED** · The original [10M build](ddl/build.sql) used one parallel maintenance worker in addition to its leader, with 2,000 MiB for maintenance. A preliminary diagnostic attempting a filtered distinct count over all ten million rows was canceled because its memory use grew. The loader now checks uniqueness only on the first ten thousand. The read-only diagnostic ran after loading and before starting HNSW. [The matched build](ddl/memory.sql) copies all ten million chunks in ID order into a separate unlogged table, shares the same entries through a view and builds the same graph definition with one backend and 7,500 MiB. Its queries reuse all the exact reference lists because no vector, ID or grant has changed. The [build transcripts](runs/ddl/) retain timings from the individual DDL statements.

**EXECUTED** · [The two statement snapshots](runs/ddl/) came from `pg_stat_statements` immediately after each 10M graph finished. Both returned one call with the same query ID, separate `stats_since` epochs and matching statement durations in the build transcripts. For serial replication, record counters for the named utility command before and after each build. Difference them if the same statistics epoch persists. Retain the new values directly only when that row has one call in the new epoch.

```sql
SELECT now() AS captured, stats_since, calls, queryid, total_exec_time, shared_blks_hit,
       shared_blks_read, shared_blks_dirtied, shared_blks_written, temp_blks_written, wal_bytes, query
FROM pg_stat_statements
WHERE dbid = (SELECT oid FROM pg_database WHERE datname = current_database())
  AND query LIKE 'CREATE INDEX ix_vfs_chunks_embedding ON chunks USING hnsw%';
```

**INFERRED** · The two large constructions differ in concurrency, machine load, maintenance memory and insertion order on the graph. Their duration ratio cannot measure the effect of memory alone. [The smaller alternating experiment](ddl/spill.py) isolates the setting more closely. It uses one backend, warms the same unlogged table for every trial and rolls each graph back inside a savepoint. The statement counters come directly from `pg_stat_statements` for each distinct index creation command. Shared hits count accesses, including revisits, and do not measure disk bytes.

**EXECUTED** · [The fixed-set check](fixed.py) holds the first thousand entry IDs, their 10,000 vectors and the queries constant. Its graph diagnostic adds zero to the owner ID in the filter to allow a distance-driven plan. An indexed owner-range exact query provides the control. The same SQLite file serves both 10M graph comparisons. [The answer example](answer.py) searches for a window that is full and below the declared entry-recall bar, then replays the candidate and reference lists through a scratch response function.

**EXECUTED** · [The frozen grant check](frozen.py) keeps the first 100,000 entries as originally indexed and puts every extra path under the hidden subtree. For the 10M case, it binds the matched Postgres graph and the original SQLite vector file to this separate path projection. It checks the million vectors in the prefix component by component across the two engines, the same prefix digest across scales, and every visible ID and path against the expected grants. It repeats all 32 queries on the captured statement and [the visible-first variant](eligible.py), using the 1M reference on both sides. The larger store uses fresh statistics on the altered entry projection. This isolates read work on a fixed set of eligible rows. It includes the existing graph and fresh statistics as possible sources of plan changes.

**EXECUTED** · [The server plan check](ddl/prepared.py) issued SQL `PREPARE` on the captured statement including its parameter numbers and casts. Each graph, caller and plan-cache policy used a fresh connection. Automatic selection ran 32 queries with the same grant and distinct vectors. The forced custom and generic controls ran query zero each. Counts come from `pg_prepared_statements` before a separate `EXPLAIN ANALYZE EXECUTE` of query zero. This checks server plan choices for this one sequence, without the surrounding asynchronous connection pool.

**EXECUTED** · [The setting sweep](ddl/settings.py) ran all eight combinations of search width, memory and tuple threshold on each of five fixed inputs. [The allocation probe](ddl/contexts.py) then repeated query zero on three of those inputs for each combination. It checked that the cursor plan used HNSW, that each fetched sequence equaled a separate ordinary query, and that the scan context disappeared at close. It sampled the context named `Hnsw scan temporary context` in `pg_backend_memory_contexts` after every one-row fetch, including exhaustion. The maximum is a sampled lower bound on the context's peak. It excludes other contexts and each backend's fixed memory.

**READ** · Source references for the extension correspond to the [Debian 0.8.0-1 source package](https://deb.debian.org/debian/pool/main/p/pgvector/pgvector_0.8.0-1.dsc). **EXECUTED** · Its upstream archive had SHA-256 `867a2c328d4928a5a9d6f052cd3bc78c7d60228a9b914ad32aa3db88e9de27b0`. The only packaging patch disabled native CPU tuning in the Makefile.

## Reproduction

**EXECUTED** · The following commands organize the run shapes as a serial replay. The original builds overlapped. Use a fresh disposable database, with `vector` and `pg_stat_statements` installed (utility tracking enabled), accessible via libpq environment variables and a matching `VFS_TEST_POSTGRES_URL` using the asyncpg driver. Use the project's synced virtual environment. Build the instrumented SQLite shared library as in [the index replay](../index/replay.md) and retain its `LD_LIBRARY_PATH`. Set `MODEL` to the local model directory for `minishlab/potion-base-8M` revision `bf8b056651a2c21b8d2565580b8569da283cab23`. No model API is used.

```bash
set -euo pipefail
export PYTHONPATH=$PWD
cd agents/2026-12-12-reference-scale/vector
out=$(mktemp -d)
uv run --no-sync python capture.py > "$out/statements.jsonl"
diff -u statements.jsonl "$out/statements.jsonl"
psql -X -v ON_ERROR_STOP=1 -v workers=0 -v mem=790MB -v scale=1000000 -v dims=8 -v sandbox=vec1m -f ddl/build.sql
psql -X -v ON_ERROR_STOP=1 -v workers=1 -v mem=2000MB -v scale=10000000 -v dims=8 -v sandbox=vec10m -f ddl/build.sql
for s in vec1m vec10m
do
    PGOPTIONS="-c search_path=$s,public" psql -X -v ON_ERROR_STOP=1 -f ddl/rights.sql
    uv run --no-sync python copy_sqlite.py "$s" "$out/$s.sqlite"
done
uv run --no-sync python recall.py "$out" vec1m exact sqlite > "$out/gold1m.jsonl"
PGOPTIONS="-c max_parallel_workers_per_gather=0" uv run --no-sync python recall.py "$out" vec10m exact sqlite > "$out/gold10m.jsonl"
for size in 1m 10m
do
    uv run --no-sync python recall.py "$out" "vec$size" probe current off larger > "$out/search$size.jsonl"
    uv run --no-sync python eligible.py "$out" "vec$size" > "$out/eligible$size.jsonl"
done
psql -X -v ON_ERROR_STOP=1 -f ddl/memory.sql
for share in 1 10 100 500
do
    cp "$out/vec10m-$share.json" "$out/vecmem-$share.json"
done
uv run --no-sync python recall.py "$out" vecmem probe current off larger > "$out/searchmem.jsonl"
uv run --no-sync python fixed.py "$out" > "$out/fixed.jsonl"
uv run --no-sync python frozen.py "$out" > "$out/frozen.jsonl"
PYTHONPATH=.:$PYTHONPATH uv run --no-sync python ddl/prepared.py "$out" > "$out/prepared.jsonl"
uv run --no-sync python pair.py 500 5000 > "$out/pair-small.jsonl"
uv run --no-sync python pair.py 25000 25000 > "$out/pair-large.jsonl"
uv run --no-sync python pair.py 25000 25000 > "$out/pair-replica.jsonl"
sha256sum "$out/pair-large.jsonl" "$out/pair-replica.jsonl"
OPENBLAS_NUM_THREADS=1 TOKENIZERS_PARALLELISM=false RAYON_NUM_THREADS=1 PYTHONPATH=../embedding:$PYTHONPATH \
    uv run --no-sync python model.py "$MODEL" "$out"
uv run --no-sync python copy_sqlite.py model "$out/model.sqlite"
psql -X -v ON_ERROR_STOP=1 <<'SQL'
SET search_path TO model,public;
SET maintenance_work_mem TO '220MB';
SET max_parallel_maintenance_workers TO 0;
CREATE INDEX ix_vfs_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops);
SQL
uv run --no-sync python recall.py "$out" model exact probe current off larger sqlite > "$out/model.jsonl"
uv run --no-sync python precision.py "$out" > "$out/precision.jsonl"
uv run --no-sync python answer.py "$out" > "$out/answer.jsonl"
uv run --no-sync python ddl/spill.py > "$out/spill.jsonl"
PYTHONPATH=.:$PYTHONPATH uv run --no-sync python ddl/settings.py "$out" > "$out/settings.jsonl"
PYTHONPATH=.:$PYTHONPATH uv run --no-sync python ddl/contexts.py "$out" > "$out/contexts.jsonl"
uv run --no-sync python counts.py "$out" > "$out/grades.tsv"
```
