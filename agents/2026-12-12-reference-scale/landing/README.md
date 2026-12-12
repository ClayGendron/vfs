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
