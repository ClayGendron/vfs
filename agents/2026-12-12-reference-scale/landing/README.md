# A vector page can use one PostgreSQL update

**INFERRED** · Test a smaller number of engine commands without assuming the same factor of improvement in throughput. Every successful update still builds an index entry and dirties the target page. Keep transaction boundaries, checks on the input, model identity, refusal handling and the guard against replacing an existing vector.

**EXECUTED** · [bulk.py](bulk.py) wraps the [same real VFS producer, local model and refresh](../embedding/pipeline.py). The missing-row selector and page-local cache are enabled in all arms. Only the function storing vectors changes. Each arm creates two batches of 425 fresh ten-cell notebooks to exercise two full embedding pages and two tails of 154. The second producer starts in the first embedding phase. PostgreSQL keeps HNSW online. SQLite uses its ordinary exact vector column. The experiment runs system writes without additional agents reading. The raw result records include a digest over content hashes and stored float32 vectors ordered by hash, including ten seed vectors.

**EXECUTED** · The PostgreSQL prototype creates or reuses a temporary table and clears it each page, then issues binary COPY inside the already active transaction. A row contains a signed 64-bit chunk id and a 256-dimensional pgvector value. The payload uses two big-endian 16-bit fields for dimension and zero, followed by 256 big-endian float32 components. It updates by chunk id only where the target is still NULL. Four COPY calls sent 8,891,084 bytes including framing. Each SQLite statement binds at most 400 id and little-endian vector pairs as a values table for UPDATE FROM. Both verify the entire returned id set. Setup and seeding use the original code. Model stamps and refusals keep the existing implementation. No provider failures or competing edits to the same chunk are present.

**EXECUTED** · [Paired results](trials.jsonl) from the shared host. Counts exclude transaction control and all other work outside storing the vectors. The original uses driver executemany with one single-row update per parameter set. The count for that arm is the number of parameter sets, separately checked against engine statements in [the provider study](../embedding/README.md). The original and changed clocks include issuance and processing results before commit. Total elapsed time includes both file writes, both refreshes and all commits. It excludes digest verification.

| Engine | Method | Vector updates | Other commands for vector staging | Vector writes, s | Total, s | Files/s |
|---|---|---:|---:|---:|---:|---:|
| PostgreSQL | Existing | 8,500 | 0 | 9.050 | 14.068 | 60.4 |
| PostgreSQL | Set update | 4 | 8 DDL + 4 COPY | 7.044 | 12.958 | 65.6 |
| SQLite | Existing | 8,500 | 0 | 0.301 | 4.890 | 173.8 |
| SQLite | Set update | 24 | 0 | 0.193 | 4.346 | 195.6 |

**EXECUTED** · The two rollback arms applied each page under a savepoint, rolled back, required every target to be writable again, then immediately resubmitted it and required zero rows to change. The recorded counts cover only the four successful transfers. The rollback timings include the challenges and are excluded from the comparison. [Count checks](check.py) require all six arms to agree on one digest, the number of stored vectors, page shapes and replay results. An assertion of 50 files/s would be inappropriate in these checks.

**INFERRED** · This establishes a transactional alternative and a reduction in calls on a small fixture. These short bursts cannot establish a sustainable night rate. An index page fault, graph insertion, WAL or host contention can dominate either strategy. An implementation must handle other dimensions, portable float layout, dialect parameter budgets and providers, validation of the bound type, schema and session lifecycle, refusal, and concurrent supersession. Investigate reuse of a session-local staging table and packing off the event loop. Discard a result when the chunk is gone under the guarded write. The experiment asserts complete pages because its two producer sets are disjoint.

## Run on disposable databases

**READ** · Follow [the model setup](../embedding/README.md) first. The derived database, socket and model paths are external. Start at repository root.

```bash
b=agents/2026-12-12-reference-scale
export PYTHONPATH="$b/embedding" RAYON_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
for engine in pg sqlite; do
  for method in rollback original bulk; do
    timeout 300 uv run --no-sync python "$b/landing/bulk.py" "$engine" "$method" --model "$WORK/potion" --files 425
  done
done
uv run --no-sync python "$b/landing/check.py"
```

## A longer test with 120,000 overwrites

**EXECUTED** · [cadence.py](cadence.py) starts on a populated store. The initial rebuild filled 200,010 vectors for two cohorts of 10,000 files and a seed file. Then six revisions per cohort arrived in alternating 10,000-file transactions, one due every 200 seconds. The inputs were generated ten-cell notebooks with distinct model inputs. Every successful commit scheduled a real refresh. The writer and the indexer used separate mounts and tasks on one event loop. The local 256-dimensional model, pending index and page-local cache came from [the provider study](../embedding/README.md). This test used the ordinary per-row vector updates. There were no other VFS callers on the fixture.

**EXECUTED** · Three runs used the same provider, revisions and 12 scheduled arrivals. Each issued 588 provider requests for 1,200,000 embeddings, with zero cache hits, refusals and reported truncations. The post-drain digest over every current content hash and stored float vector matched the two independent stock 20,000-file create runs. The final revision numbers deliberately reproduce those inputs. The digest check covers the final 200,010 retained vectors. Provider and update counters cover the intervening versions. No run ended with a null vector or an unencoded entry. The sum of the lexical document counts still reached **1,400,010** while the mapping and chunk counts both stood at **200,010**.

**EXECUTED** · The elapsed interval begins at the first release and ends at the final refresh. It includes idle time and producer scheduling delay. Durations exclude seeding, verification and any later graph construction. Page computation and vector update times are summed within the interval, with transaction and other work outside those stages. The RSS column includes ingest and inference, measured in the same client as seeding.

| Engine | Elapsed s | Files/s | Page compute s | Vector updates s | Landing pages | Peak KiB |
|---|---:|---:|---:|---:|---:|---:|
| [PostgreSQL live HNSW](cadence.jsonl) | 2,522.47 | 47.57 | 257.37 | 1,755.85 | 299 | 686,312 |
| [PostgreSQL deferred HNSW](deferred.jsonl) | 2,312.10 | 51.90 | 266.02 | 431.72 | 300 | 602,280 |
| [SQLite](cadence.jsonl) | 2,262.56 | 53.04 | 274.87 | 38.64 | 300 | 2,275,152 |

**EXECUTED** · With HNSW live, the second through eleventh pass ended with one later commit queued. The eleventh filled 200,000 missing vectors. The twelfth found none. The final completion trailed the 2,400-second service budget by 122.47 s. With no graph during ingestion, every pass finished before another committed batch entered the queue. The same held on SQLite. The PostgreSQL lock counters recorded zero waits with the live graph and one maintenance wait without it at the one-millisecond logging threshold. SQLite recorded 4,115 busy writer attempts for maintenance and 18 for the producer. Its maintenance connection surfaced three busy errors internally. All calls eventually succeeded.

**EXECUTED** · The live graph grew from 273,137,664 to 1,911,783,424 bytes. Total table and index allocation went from 882,147,328 to 6,044,426,240 bytes. PostgreSQL without a graph went from 597,082,112 to 1,341,169,664 bytes. SQLite's main file went from 552,747,008 to 1,526,185,984. These samples exclude external WAL and include history and obsolete versions. They do not predict steady-state space after vacuum and retirement.

**EXECUTED** · After the deferred run a separate ordinary CREATE INDEX on the quiescent private table built a 273,178,624-byte graph over the 200,010 retained vectors in 40.24 s with 768 MiB maintenance memory and no parallel workers. Adding this time to the measured interval gives **51.01 files/s**. The digest was checked again after construction. Neither workload tested concurrent service on an unpublished graph.

**INFERRED** · The live-graph result fails the stricter target on a short, populated workload even though the two-batch creates passed. These runs occurred at different times on a busy host, with other index builds active. They cannot assign every second of the difference to HNSW. A deferred build over a hundred million vectors is a different operation. Use exact reads where the governance contract requires them. Price any optional graph on its eligible population, construct privately, and test publication, old-reader retention and the extra disk before treating the deferred method as deployable. Ordinary CREATE INDEX on a live relation can block writes.

**READ** · Use the earlier setup with the WAL observation extension built as in [the load study](../load/method.md). The PostgreSQL database named `embed` should be disposable with vector support. The code drops the index only in the new private schema in the deferred arm.

```bash
b=agents/2026-12-12-reference-scale
export PYTHONPATH="$b/embedding" LOAD_WAL="$out/wal.so"
export RAYON_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
for engine in pg sqlite; do
  timeout 5900 uv run --no-sync python "$b/landing/cadence.py" "$engine" --model "$WORK/potion"
done > "$out/cadence.jsonl"
timeout 6400 uv run --no-sync python "$b/landing/cadence.py" pg --model "$WORK/potion" --deferred > "$out/deferred.jsonl"
timeout 30 uv run --no-sync python "$b/landing/check.py"
```
