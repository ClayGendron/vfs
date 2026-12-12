# An embedding page can keep up while the database falls behind

**READ.** The 2026-12-12 brief asks whether one million files can be refreshed overnight alongside ingest. The working target is 50 files/s including ten vectors per file. Source baseline `e1a5c77f`. This study covers the local provider, the path to committed vectors and conflicting updates. EXECUTED marks observations, READ identifies code or documentation, and INFERRED marks estimates or design choices.

**EXECUTED.** With the prototype below, two 10,000-file creates including all 200,000 embeddings passed the 50 files/s target on both engines in one short run. Another PostgreSQL run under heavier contention failed to drain in 1,120 seconds. After an outage the standard refresh skipped the missing vectors on both engines.

**INFERRED.** Require a measured rate of *committed, current* vectors. Provider throughput omits writes, posting builds, per-vector updates, the approximate nearest-neighbor graph (HNSW) and contention. Keep a durable list of missing vectors and bound the in-memory vector cache by page. Neither change makes graph maintenance free.

## 1. The workload and the counter locations

**EXECUTED.** [pipeline.py](pipeline.py) drives real `DatabaseStorage.write`, `rebuild` and `refresh`. The base has one seed file with ten vectors. Each synthetic notebook has ten Markdown cells, 4,501 ASCII bytes per file and 412 bytes per cell. The text rotates a narrow vocabulary and carries a file number, cell and revision. Every measured change replaces all ten cell hashes except the deliberate duplicate test. These are distinct inputs with little semantic variety. There is no remote inference or account traffic.

**EXECUTED.** [cases.jsonl](cases.jsonl) records one process per case. The clock includes input construction, committed producer calls, refresh and final drain. It excludes the seed, preloading and indexing old versions in overwrite tests, verification and the optional deferred graph build reported separately. In two-batch runs, the second producer starts when the first refresh enters its embedding step. This is a back-to-back burst with an explicit overlap window, without arrival pacing. All calls run as system. The process peak includes startup and the initial load. Stage clocks are nested. In particular `_embed_step` includes `embed_page` and `write_vectors`, and the latter excludes the transaction commit.

**EXECUTED.** The host exposes AMD EPYC 9V74, four CPU equivalents and 16 GiB shared with other database studies. Python 3.13.5, SQLAlchemy 2.0.52, asyncpg 0.31.0, PostgreSQL 17.12 with pgvector 0.8.0 and SQLite 3.46.1 with sqlite-vec 0.1.9. CPU contention varies during a run. Timing differences between successive processes cannot identify a causal speedup.

## 2. Isolate the provider

**EXECUTED.** [kernel.py](kernel.py) times the actual `embed_page` over 20,000 distinct chunks with no stored vectors. The [result](observations/kernel.json) includes conversion to Python floats, unit normalization, the page’s hash table and routing outputs to rows. With one concurrent request it returned 844 vectors/s in 23.70 s, consuming 3.86 process CPU seconds. With four allowed it returned 1,040/s in 19.23 s, consuming 3.57 CPU seconds. The packed vector digests match. Both used ten requests. A 4,096-row page has only two full 2,048-input calls. Four slots cannot make four such calls concurrent.

**EXECUTED.** The model tokenizer counted 1,133,530 tokens, at most 58 per cell. The VFS meter reported 2,060,000. In a separate sentinel pair with 851 tokens and different final words, VFS reported zero truncations and stored identical model outputs in memory. Calling the same model with `max_length=None` produced distinct outputs.

**READ.** [The local adapter](../../../src/vfs/embedding/model2vec.py) uses `StaticModel.encode` with defaults. The installed [model2vec 0.9.0](https://pypi.org/project/model2vec/0.9.0/) implementation in `model2vec/model.py` defaults to 512 tokens and also applies an early character cut. [The provider protocol](../../../src/vfs/embedding/provider.py) uses a character estimate and declares no local input cap. [The embedding code](../../../src/vfs/storage/backends/database/embed.py) counts truncation performed by VFS itself.

**INFERRED.** A shared CPU can meet 500/s on these short inputs at the provider seam. At that rate, requests filled to 2,048 need at least 14.65 calls/min and the observed meter implies 3.09 million estimated tokens/min. Actual token requirements depend on model and input. No hosted quota, network behavior, six-hour sustainability or long-document semantic fidelity follows. A model or truncation change requires a distinct vector identity and revalidation against a clean build.

## 3. What survives an outage

**EXECUTED.** In each engine a 500-file refresh lost the provider after exactly 4,096 answers had committed. The call returned success with a warning and counted 904 NULLs. With the provider healthy, the next refresh filled zero and the following rebuild filled 904. With `--pending`, the next refresh filled 904 and the following rebuild filled zero. A second control repeated one of ten cells across 500 files. Each engine embedded 4,501 texts and reused 499 vectors across two pages with zero NULLs. The controls do not inject a process crash.

**READ.** [The coordinator](../../../src/vfs/storage/backends/database/maintenance.py) normally feeds refresh the chunk IDs from the entries split in this pass. Previously failed rows of unchanged entries are absent. Rebuild can already page live, unrefused NULLs by chunk ID. The `known` dictionary of hash-to-vector mappings is outside the page loop. Each committed page can lend vectors through [cached_vectors](../../../src/vfs/storage/backends/database/embed.py).

**EXECUTED.** The scratch prototype adds `CREATE INDEX missing ON vfs_chunks(id) WHERE embedding IS NULL`. Only inside the benchmark process it routes refresh to that existing rebuild selector for a pre-stamped, unchanged provider, and clears `known` after computing each page. The page result still owns the vectors through commit. Standard and prototype stored byte-identical SHA-256 digests over sorted chunk hashes and packed float32 vectors for 1,000 overwrites, across engines. No source or file-write function changed.

**EXECUTED.** On a 5,000-vector pass the observed cache held 5,000 vectors in standard mode and at most 4,096 in the prototype. One measured 256-component Python list plus its floats occupied 8,344 bytes. [probe.py](probe.py) runs the exact empty repair selector after `ANALYZE`. For 5,010 rows the SQLite progress callback counted 15,064 virtual machine instructions in the standard schema and 42 with the partial index. PostgreSQL filtered 5,010 chunk rows in a sequential scan (1,360 shared block accesses), versus zero in an index scan (378 accesses). Block accesses include hits.

**INFERRED.** With all distinct content, 100,000 live vectors in this Python representation cost about 834 MB for lists and floats alone, versus about 34 MB for 4,096. A million-file catch-up could retain 83.44 GB in ten million vectors before dictionary, hashes, IDs or index structures. A page-sized map bounds only that component. PostgreSQL can still inspect dead tuples and both engines can repeatedly encounter outstanding refusals. A durable queue needs success, refusal keyed by model and input policy, supersession and retry states. A stale identity must still route to controlled migration. This spike has no concurrent model swap and is insufficient for such a migration.

**EXECUTED.** [pin.py](pin.py) compared a first named create then an overwrite in one existing directory, after rebuilding a seed file. The [recorded SQL](observations/pin.jsonl) matches statement for statement after normalizing the scratch schema name. PostgreSQL issued 23 then 15 SQLAlchemy cursor calls and SQLite 24 then 18, identical with and without the partial index. These include transaction control at the cursor, exclude statistics and miss raw driver COPY operations. No cursor statement named `vfs_chunks`. This is a comparison of write shapes. It does not prove equal latency or count server executions.

## 4. Readers and writers at commit

**EXECUTED.** [race.py](race.py) paused actual phase functions after their SQL, before commit. In each window a separate mount read the changed body. Another mount attempted a single overwrite of either the changed file or its neighbor. Release followed the first engine wait event or completion. Every read returned the expected current body before release. After one additional refresh all twenty current chunk bodies and packed vectors matched fresh computation in every trial. Corresponding digests matched across engines. The [observations](race.jsonl) count waits under a deliberately widened window, without estimating their production frequency.

**EXECUTED.** Each cell below counts blocked overwrites out of two attempts, changed then adjacent. The two files both belong to the full build.

| Pass | Stage | PostgreSQL | SQLite WAL |
|---|---|---:|---:|
| Refresh | Chunk replacement | 1, changed | 2 |
| Refresh | Delta build | 0 | 2 |
| Refresh | Delta publication | 1, changed | 2 |
| Refresh | Vector updates | 0 | 2 |
| Rebuild | Chunk replacement | 1, changed | 2 |
| Rebuild | Epoch build | 0 | 2 |
| Rebuild | Epoch publication | 2 | 2 |
| Rebuild | Epoch reclamation | 0 | 2 |
| Rebuild | Vector updates | 0 | 2 |

**EXECUTED.** [waits.py](waits.py) counts PostgreSQL lock-wait notices with a one-millisecond deadlock check threshold, and busy responses to exclusive offset-zero or shared WAL locks via [the SQLite counter](../load/wal_counter.c). PostgreSQL recorded five blocked writes of 18 and no read waits. SQLite recorded 108 busy attempts across all 18 writes and no read waits. Busy attempts are retries inside engine locking, distinct from blocked calls. These observations cover a system read and an overwrite, outside pool saturation.

**READ.** [Publication](../../../src/vfs/storage/backends/database/indexing.py) stamps every covered entry in a full epoch, while a delta stamps only its posted entries and flips kept ones. The chunking transaction changes entries before replacing derived rows. The vector-only update writes chunk rows.

**INFERRED.** The no-writer-wait requirement fails for the current two passes, even with two files. Moving repeated derived writes off the shared entry row merits testing. WAL permits concurrent readers but still serializes writers.

## 5. Two consecutive batches of overwrites

**EXECUTED.** Both batches changed 500 existing files. In all five cases, the second write completed inside the first refresh. The two passes sent 4,120,000 source bytes, returned 10,000 distinct requested embeddings in six provider calls, and handed 10,000 parameter sets to four bulk update calls. No vector was missing. Each case produced the same digest `2ae4d55b…5322`, including the unchanged seed. These timings were recorded under heavy contention.

| Engine and selector | Total s | Files/s | Page compute s | Write vectors s | Producer / maintenance wait events |
|---|---:|---:|---:|---:|---:|
| SQLite standard | 41.10 | 24.33 | 11.98 | 1.72 | 0 / 4 |
| SQLite pending | 23.20 | 43.11 | 9.74 | 1.74 | 0 / 5 |
| PostgreSQL standard | 93.77 | 10.66 | 9.74 | 59.40 | 0 / 0 |
| PostgreSQL pending | 83.08 | 12.04 | 7.48 | 54.51 | 0 / 0 |
| PostgreSQL pending, graph deferred | 31.36 + 7.86 | 25.49 including build | 6.98 | 8.96 | 0 / 0 |

**EXECUTED.** The deferred case omitted HNSW through the preload and updates, then built it on the private mount after timing ingestion. Its raw `files_per_s` field excludes that build. On a 10,010-chunk store the pending index read 1,491 shared blocks to return no rows. A manual `VACUUM (ANALYZE)` reduced that to two in the direct-update run, but left 1,488 in the deferred run. With no partial index PostgreSQL filtered all 10,010 rows and used 5,432 shared block accesses. SQLite went from 30,064 to 42 instructions.

**INFERRED.** The PostgreSQL write stage deserves its own throughput gate. Charging all deferred build time here still improves this sample. A private, unpublished graph is a useful candidate to test against one mutable global graph. Rebuilding the global graph after every batch would scale with the corpus. These runs have no simultaneous search during deferred construction, and variation in other workload means the table cannot establish an improvement factor. A logical queue of zero does not guarantee a cheap physical scan.

## 6. A larger burst under contention

**EXECUTED.** [sample.py](sample.py) took [live samples](observations/stress.jsonl) of a standard PostgreSQL run creating two batches of 10,000 files. At a process age of 749.26 s, 100,010 vectors were committed including ten seed vectors. The second batch was already chunking. PostgreSQL recorded 100,010 individual UPDATE executions, 420.75 s of execution in those updates and 1,066,643,354 bytes of write-ahead log attributed to them. HNSW consumed 136,577,024 bytes. The Python process had used 72.96 CPU seconds with a 1,455,848 KiB peak. The clocks include startup. Server statement counters include in-flight work and use a separate sample from the committed-row count.

**INFERRED.** At that snapshot, write-ahead logging for vector updates alone averaged about 10.7 kB per vector. Applying the sample mechanically to ten million vectors gives about 107 GB. Checkpoints, page reuse, graph size and data distribution make this a sensitivity estimate. It excludes the file write and posting build.

**EXECUTED.** A 1,120 s external guard stopped the shared-host burst during the second refresh. [The immediate retry](observations/crash.jsonl) found 200,010 chunks, 190,122 committed vectors and no dirty files. There were 191,883 engine vector UPDATEs, each reporting one row, leaving 1,761 executions without a committed vector. The other 8,127 missing rows were still ahead. The database reported 614.23 s executing those updates, about 1.73 GB of attributed log traffic and a conflict on retry while the existing lease was held. The failed burst measures one contention profile. It cannot establish a capacity ceiling.

**READ.** The [lease](../../../src/vfs/storage/backends/database/maintenance.py) normally expires after five minutes without a heartbeat. Publication precedes embedding in a refresh.

**EXECUTED.** At the post-expiry retry the standard refresh succeeded with no warnings or provider calls. Its lease was released. The store still had 9,888 NULLs. The earlier paired outage tests reproduced this failure mode on both engines without a process kill.

**EXECUTED.** On that same interrupted store, the pending prototype created the partial index and refreshed in 25.86 s including 21.53 s writing vectors. Five requests recovered exactly the 9,888 missing rows. The next independent check recomputed all 9,888 vectors from their stored text in batches of 512. Every float32 byte agreed with the database wire representation. The check was outside the timer. This result covers one real process interruption on PostgreSQL and complements the paired provider-failure tests.

## 7. Repeat beside a vector index build

**EXECUTED.** During the second series fewer studies were running, but PostgreSQL was still building an unrelated graph. The [provider repeat](observations/second-kernel.json) produced the same digest at 1,687 and 2,167 vectors/s with one and four allowed calls respectively. Process CPU was 3.68 and 3.70 s. Identical output and similar CPU consumption accompanied very different wall times.

**EXECUTED.** For two 500-file overwrites, setup covers model loading, opening two mounts, writing old bodies and building the seed index. Active time covers both producers and refreshes with the same overlap as before. The deferred row includes 2.09 s to build the graph after the 11.12 s ingestion interval. WAL bytes cover only PostgreSQL vector UPDATEs and omit the deferred build. SQLite busy counts are attempts by maintenance. Producers reported zero waits in all seven runs, and all stored digests matched the first series.

| Engine | Trial | Setup s | Active s | Files/s | Page compute s | Write vectors s | UPDATE WAL MB | Busy |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| PostgreSQL | Standard 1 | 28.76 | 26.25 | 38.09 | 3.13 | 14.27 | 81.13 | 0 |
| PostgreSQL | Standard 2 | 17.76 | 19.80 | 50.50 | 2.39 | 11.40 | 47.46 | 0 |
| PostgreSQL | Pending | 16.53 | 17.11 | 58.45 | 2.15 | 10.63 | 48.06 | 0 |
| PostgreSQL | Pending, deferred | 11.05 | 13.21 | 75.70 | 2.42 | 3.10 | 20.63 | 0 |
| SQLite | Standard 1 | 9.71 | 7.81 | 127.98 | 2.48 | 0.31 | — | 10 |
| SQLite | Standard 2 | 7.23 | 6.06 | 165.13 | 2.23 | 0.27 | — | 3 |
| SQLite | Pending | 6.84 | 5.56 | 180.00 | 2.02 | 0.34 | — | 3 |

**EXECUTED.** Each PostgreSQL trial issued 10,000 engine UPDATEs for 10,000 vectors. On the pending path updating with a live graph took 8.43 s of engine execution. Updating before graph creation took 0.46 s. The four client calls separately include vector serialization and driver cost. Both controls used the same provider and fixture, without a search workload.

**INFERRED.** The PostgreSQL standard path crosses the threshold in opposite directions even for this one small input shape. A rate obtained without measuring the graph would misprice the work. Variation in repeated standard runs is larger than the apparent benefit of changing the selector. The selector is justified by recovery and cache retention.

## 8. Twenty thousand creates with repair enabled

**EXECUTED.** The `burst-pending` pair in [cases.jsonl](cases.jsonl) started with a one-file index on each engine. PostgreSQL kept the HNSW index live. The second 10,000-file write started during the embedding step of the first refresh and finished before that refresh returned. Each engine committed all 200,000 new vectors. The two final digests including the seed matched at `9a4ca5b8…c380`. There were 98 provider calls, 82.4 MB of input text, 20.6 million estimated tokens, 50 pages, 50 bulk update calls and 4,096 vectors at peak in the cache. No requests failed.

**EXECUTED.** Rates use active time. The second write overlaps the first refresh, so its time is already included. CPU covers the benchmark process including SQLite or the PostgreSQL client. The PostgreSQL server runs separately. Peak resident memory is the benchmark process through ingestion, before digesting the vectors.

| Engine | Setup s | Active s | Files/s | Vectors/s | Write 1 / 2 s | Refresh 1 / 2 s | CPU s | Peak KiB |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| PostgreSQL | 0.97 | 326.01 | 61.35 | 613.48 | 8.40 / 9.91 | 189.97 / 127.61 | 98.73 | 554,196 |
| SQLite | 1.51 | 104.64 | 191.13 | 1,911.29 | 9.40 / 8.46 | 53.29 / 41.91 | 79.71 | 1,315,048 |

**EXECUTED.** PostgreSQL spent 33.27 s in page computation and 206.53 s in vector writes. The server executed 200,000 vector UPDATEs in 163.17 s, accounting for 998,936,654 bytes of write-ahead log. The graph occupied 273,137,664 bytes. Neither producer nor maintenance observed a lock wait notice. After drain, the empty selector still touched 14,844 shared blocks through the partial index. After a manual vacuum it touched six.

**EXECUTED.** SQLite spent 43.92 s in page computation and 6.49 s in vector writes. The producer had zero busy responses. The maintenance mount recorded 351 busy attempts on the writer lock, six on other exclusive locks and none on shared locks. One `SQLITE_BUSY` reached SQLAlchemy. Neither public refresh returned an error. Empty selection took 42 virtual machine instructions.

**INFERRED.** This passes a two-batch throughput check for creates with a real local provider. Sustained capacity with an already large graph remains open. Multiplying the PostgreSQL burst by 50 gives 4.53 hours and about 50 GB of write-ahead log from vector updates alone. The earlier interrupted run implies more than 100 GB from its first batch. Differing background activity, graph growth, checkpoints, short repetitive inputs and the absence of simultaneous user reads preclude a six-hour guarantee. The SQLite result also shows that a bounded vector cache alone gives no process-wide memory guarantee.

### Two 10,000-file creates through the original selector

**EXECUTED.** A further `live-standard` repeat ran after the million-file rebuilds had finished. Another database was still building a vector index and a SQLite process was compacting postings. The one-file seed, bodies, provider and progress assertions are the same as in the previous pair. The stock selector and cache remained in place. Both producers completed their second write inside the first refresh. Each engine committed 200,000 new vectors in 50 pages and 98 requests, with the same float digest as the repair prototype.

| Engine | Active seconds | Files/s | Refresh seconds | Vector write seconds | Peak cached vectors | Peak KiB |
|---|---:|---:|---|---:|---:|---:|
| PostgreSQL | 289.55 | 69.07 | 142.64 / 139.32 | 199.22 | 100,000 | 1,537,848 |
| SQLite | 96.09 | 208.13 | 46.59 / 41.55 | 5.69 | 100,000 | 2,074,132 |

**EXECUTED.** PostgreSQL recorded zero producer or maintenance wait notices and 1,039,740,440 WAL bytes for vector updates. SQLite saw 241 busy writer-slot callbacks for maintenance and 22 for the producer. Neither arm failed. These clocks include file creation and drain, and exclude setup and checking.

**INFERRED.** The current pass can meet the short-burst rate. A higher or lower elapsed time across these separate windows cannot isolate the effect of the repair selector. The more durable reason to change it is the reproducible lost work after failure. The high-water cache count also gives a direct measure of avoidable retention.

## Reproduction

**READ.** The project commands are in [AGENTS.md](../../../AGENTS.md). The published [model metadata](https://huggingface.co/minishlab/potion-base-8M/tree/bf8b056651a2c21b8d2565580b8569da283cab23) lists MIT. The weights were loaded locally. The model, data stores and compiled counters do not ship here.

**EXECUTED.** Commands below use a private writable work directory outside the checkout and a local test role in a fresh database named `embed` with `vector` and `pg_stat_statements` installed. The latter needs preloading for the live sampler. Set `PGHOST`, `PGPORT` and `PGUSER` for asyncpg. The role can create schemas and set lock logging. The runner creates and drops only its own random schema or temporary SQLite file. A killed process can leave a test schema behind. The timeouts are hang guards, never throughput assertions.

```bash
d=agents/2026-12-12-reference-scale/embedding
export RAYON_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
export LOAD_WAL="$WORK/wal_counter.so"
timeout 20 cc -std=c11 -O2 -shared -fPIC -I"$SQLITE_HEADER_DIR" "$d/../load/wal_counter.c" -o "$LOAD_WAL"
model="$WORK/potion"
mkdir -p "$model"
revision=bf8b056651a2c21b8d2565580b8569da283cab23
for file in config.json tokenizer.json model.safetensors
do
    timeout 90 curl -fsSL "https://huggingface.co/minishlab/potion-base-8M/resolve/$revision/$file" -o "$model/$file"
done
timeout 100 uv run --no-sync python "$d/kernel.py" "$model"
PYTHONPATH=. timeout 90 uv run --no-sync python "$d/pin.py" --model "$model"
for engine in pg sqlite
do
    timeout 300 uv run --no-sync python "$d/race.py" "$engine" --model "$model"
    for selection in "" "--pending"
    do
        timeout 150 uv run --no-sync python "$d/pipeline.py" "$engine" --model "$model" --outage $selection
        timeout 400 uv run --no-sync python "$d/pipeline.py" "$engine" --model "$model" --batches 2 --overwrite --locks $selection
    done
    timeout 150 uv run --no-sync python "$d/pipeline.py" "$engine" --model "$model" --twins --pending
done
timeout 400 uv run --no-sync python "$d/pipeline.py" pg --model "$model" --batches 2 --overwrite --locks --pending --deferred
timeout 60 uv run --no-sync pytest --noconftest -o addopts= -q "$d/test_counts.py"
```

**EXECUTED.** Weight SHA-256 `f65d0f325faadc1e121c319e2faa41170d3fa07d8c89abd48ca5358d9a223de2`. For the larger case the pipeline options were `pg --files 10000 --batches 2`. Adding `--progress` emits the PID, random schema and pass records on stderr. In a second shell `timeout 1200 uv run --no-sync python "$d/sample.py" PID SCHEMA` emits Linux and PostgreSQL counters until the pipeline exits. The first run was observed after it had started, so its snapshots start partway through the first batch. CPU reporting was added to the pipeline during the series. Older records omit that field.

**EXECUTED.** For a stopped standard run, [resume.py](resume.py) takes the private schema from the progress line. It checks the original database, mounts it with the same local model and retries refresh. Use `timeout 120 uv run --no-sync python "$d/resume.py" SCHEMA --model "$model"` before and after lease expiry. The `--pending` variant creates the partial index once in that scratch schema and retries with the prototype. It is intended solely for the disposable study fixture.

**EXECUTED.** [night.sh](night.sh) runs measured pairs sequentially in independent processes. It emits progress on stderr into per-engine logs. Only if both runs return every vector and both digests agree does it emit the combined `night.jsonl` in its printed output directory. Cases include a `trial` name. Use the same paths and counter as above. In all paired tests `--locks` adds distinct warm producer and maintenance mounts, `--profile` reports deltas from PostgreSQL statement statistics and `--progress` logs completion of each pass.

```bash
export WORK LOAD_WAL
timeout 900 bash "$d/night.sh" lighter-standard --files 500 --overwrite
timeout 900 bash "$d/night.sh" lighter-standard-replicate --files 500 --overwrite
timeout 900 bash "$d/night.sh" lighter-pending --files 500 --overwrite --pending
timeout 400 uv run --no-sync python "$d/pipeline.py" pg --model "$model" --locks --profile \
    --files 500 --batches 2 --overwrite --pending --deferred --trial lighter-deferred
timeout 3100 bash "$d/night.sh" burst-pending --pending
timeout 3900 bash "$d/night.sh" live-standard
```

## What this does not settle

**INFERRED.** To establish the production rate, repeat with the deployed provider and approved quota using sampled cell and token lengths, 100 real 10,000-file overwrite calls, existing 100-million-vector index, realistic deletions and concurrent foreground reads. Track confirmed current vectors rather than answered requests. Include a long-lived old snapshot, refusal-heavy inputs, deletes and a model change. Measure six-hour lag, graph recall during repair and stale-answer metadata separately.

**INFERRED.** The local model clears the short-text target by itself. Durability, database contention and a complete vector backlog remain part of the acceptance test.
