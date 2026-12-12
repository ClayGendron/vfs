# A day of changes, including a six-hour burst

**READ** · The [strategy](../index-strategy.md) separates time-based amplification from total work per query. [The smaller tests](../passes/README.md) include replacement, deletion, retries, loss of a worker, stale publication, several scopes and a later full fold. This study stresses **disjoint** writes and page boundaries. A carry means that the new tick replaces itself and preceding runs of the same duration by a single sorted run. The newest published state at tick 63 therefore has six runs of ages 32, 16, 8, 4, 2 and 1. At tick 64 those six feed one new run along with the new changes.

## What ran

**EXECUTED** · [night.py](night.py) runs the 96 ticks back to back. No time elapses between ticks by design except processing and verification. Forty-five thousand bands each cover 222 consecutive positions in a namespace of 9,990,000 possible paths. One file in each band changes per night tick. In other ticks only every eighteenth band receives a file. The id is 222 times the zero-based band plus the one-based tick, so changes are disjoint and densely interleaved by path. The burst is 24 ticks of 45,000 files. The other 72 bring 2,500 each, deliberately applying the working-hours rate to every remaining quarter hour. This is **1,260,000 changes** and 12,600,000 new chunk ids, above the reference day. Unchanged files are not stored in this test. The [full sweep](../passes/README.md#the-ten-million-file-posting-experiment) measures the base separately.

**EXECUTED** · Each new document goes through the [same native extraction](../passes/leaf.py) as the base test. The generator alternates revisions by tick. Each output leaf covers the largest consecutive span of whole bands with at most 1,000 changed files. Boundaries differ across runs. Each cursor fetches one earlier leaf at a time, selects the current range and feeds the [two-way codec](../passes/fold.rs). A shared input can be decoded many times even when SQL fetches it only once. The first counter of interest is the sum of prior file records fetched. The second counts the file records submitted in old leaves to the decoder, including the portion discarded outside the current output range. These counters exclude decoding intermediate outputs, posting list lengths and engine-internal work.

**EXECUTED** · A tick creates a table and term index. It writes every output leaf and its checkpoint atomically. A conditional root update publishes the run before older tables are dropped. The timed interval includes the source generator, builder, merger, digest, ordinal assertions, SQL writes, checkpoints, publication and drops. The workload is serial with no concurrent reader of this database. No actual provider, dirty queue, base lookup, commit race, compaction lease, reader pin or per-user routing is in this clock. SQL counts cover calls by this harness, including transaction control and binary COPY. Measurements ran at lowered OS priority alongside changing host load. Neither the database file size after a tick nor the helper and client high-water marks include server memory, the separate WAL or the full overlap before retirement.

**EXECUTED** · Validation follows the timed work. Every tick re-extracts the first and last output leaves from clean text and compares all keys and values after SQL readback. At tick 96 it re-extracts the two entire surviving runs. All input ranges are checked against the expected id and revision sequence during construction. Each engine records a digest per complete tick for comparison. The narrow price fetches four gram and three lexical keys in the leaf containing the central band of **each delta**. The broad price sums those keys on all delta leaves. Actual SQL aggregation checks the totals at 11 ticks including both sides of the largest carry. These are raw posting costs. They exclude base postings, masks, fences, security, snippets, chunk lookups, metadata and overflow splitting.

## Changing the merge primitive

**READ** · [replay.py](replay.py) recreates the six prior inputs to tick 64 of the late burst straight from their final text and verifies each against its recorded digest. It runs the original slicing code, then the [partitioner](partition.rs) twice, then the original again. Both consume the same committed inputs. The same SQL writer commits each new leaf, re-reads all keys and checks the complete digest after the clock stops. The comparison times table filling and checkpointing with a fresh helper, excluding DDL, switching the root and retirement. The CPU measures are cumulative processing seconds of the Python process and its separate Rust helper. Neither includes the database server.

**READ** · The partitioner receives sorted page ends. A Python cursor submits a prior leaf once, just before its first possible destination. The helper decodes the list once, cuts its sorted ids at destination boundaries, holds fragments for later destinations and emits the next complete leaf. Ten adjacent ids identify each fixture file's chunks. The helper records the maximum number of admitted file records held at once, including the output being assembled. The run samples its Linux peak resident size after the first and every fiftieth output including the last. The client peak includes input preparation and prior arms.

## Results

**EXECUTED** · Both engines matched on all 192 corresponding tick digests and all posting prices. At each final boundary 1,331 stored leaves with 12,600,000 chunks matched independent re-extraction, including all gram and term lists and lengths. The two schedules change the input set and the revision of individual files, so only like schedules should agree. The following clocks use the two-way slicer. The last column sums client and helper peak resident KiB. Peak times are single ticks, outside verification.

| Engine and first burst tick | Total s | Burst s | Peak in burst s | Peak all day s | SQL calls | Peak KiB |
|---|---:|---:|---:|---:|---:|---:|
| [PostgreSQL 1](pg-1.jsonl) | 1,119.07 | 669.64 | 155.70 | 177.88 | 29,134 | 176,116 |
| [PostgreSQL 41](pg-41.jsonl) | 737.78 | 526.07 | 215.49 | 215.49 | 20,554 | 178,748 |
| [SQLite 1](sqlite-1.jsonl) | 887.73 | 425.28 | 126.44 | 219.25 | 92,233 | 202,152 |
| [SQLite 41](sqlite-41.jsonl) | 1,030.90 | 951.94 | 547.30 | 547.30 | 66,294 | 196,172 |

**EXECUTED** · The two schedules have different carry costs even with the same number of fresh files. In the first, the largest carry during the burst rewrites 720,000 records. In the second, the last burst tick combines 1,080,000 night arrivals with 100,000 already present in the daytime deltas. A later carry at tick 64 also rewrites 1,180,000 in the first schedule, but the bulk arrives early enough to be rewritten more often over the rest of the day.

| First burst tick | Writes during burst | Writes all day | Old records fetched | Old records submitted for decoding | Output leaves | Framed bytes |
|---|---:|---:|---:|---:|---:|---:|
| 1 | 3,060,000 | 5,850,000 | 4,590,000 | 23,450,800 | 5,959 | 1,790,100,246 |
| 41 | 3,540,000 | 4,150,000 | 2,890,000 | 14,822,656 | 4,243 | 1,285,588,803 |

**EXECUTED** · On both schedules the single-band probes peaked at 24 gram and 18 term rows from the deltas. The broad probe peaked at 5,324 and 3,993. The largest broad payloads across either schedule were 5,451,015 gram bytes and 43,101,992 term bytes. Peaks may occur on different ticks. Costs for unchanged data must be added. A run count alone is a poor upper bound on query cost.

**EXECUTED** · The isolated [replay](replay.jsonl) consumed 1,137 prior leaves plus 45,000 new files. Repeated slicing submitted 8,489,296 prior records in 8,506 calls to the helper. Partitioning submitted 1,135,000 once in 1,250 calls. It held at most 6,508 file records. All eight arms wrote the same 2,597,210 keys in 1,250 leaves and met the same full digest on readback. Each arm used 6,137 SQL calls on PostgreSQL or 18,635 on SQLite. CPU is the sum of Python and helper seconds, before database CPU. The two numbers in each cell are the two repetitions in chronological order.

| Engine and method | Elapsed s | CPU s | Helper peak KiB |
|---|---:|---:|---:|
| PostgreSQL slice | 300.50 / 224.51 | 143.80 / 152.39 | 3,560 / 3,548 |
| PostgreSQL partition | 87.66 / 121.82 | 50.37 / 54.63 | 24,984 / 24,968 |
| SQLite slice | 241.78 / 245.11 | 179.77 / 177.27 | 3,536 / 3,564 |
| SQLite partition | 133.25 / 90.50 | 77.79 / 71.62 | 24,984 / 25,112 |

**INFERRED** · Schedule around the largest overlapping carry as well as total amplification. Prefer one decode per prior leaf with destination routing. Reserve space for one pending leaf per input and a destination, counting postings as well as records. Term diversity, multiple versions of a file and variable chunk counts all change this bound. Keep the pending destinations bounded by bytes and spill when needed. This prototype holds a complete array of end keys and assumes disjoint inputs. The general version needs paged boundaries and the winning-revision checks from the smaller protocol. Crash recovery must reseek any partially consumed input that could still contribute to the next leaf.

## Reproduce

**READ** · Start in the checkout with a fresh scratch directory, Rust supporting edition 2024, the locked uv environment and libpq set to a disposable PostgreSQL cluster. Use distinct empty database names. The day commands generate candidate replacements for the stored logs. The replay verifies against the committed day digests. The default count commands verify the committed results. The live experiments used lowered process priorities and independent clients.

```bash
b=agents/2026-12-12-reference-scale
p="$b/carries"
export PYTHONPATH="$b/passes"
timeout 60 rustc --edition 2024 -O "$b/passes/fold.rs" -o "$out/fold"
timeout 60 rustc --edition 2024 -O "$p/partition.rs" -o "$out/partition"
for first in 41 1; do
  createdb "carryday$first"
  timeout 3200 nice -n 15 uv run --no-sync python "$p/night.py" "dbname=carryday$first" \
    --start "$first" --exe "$out/fold" > "$out/pg-$first.jsonl"
  timeout 3200 nice -n 15 uv run --no-sync python "$p/night.py" "$out/carryday$first.db" \
    --start "$first" --exe "$out/fold" > "$out/sqlite-$first.jsonl"
done
createdb fold_replay
for target in dbname=fold_replay "$out/replay.db"; do
  timeout 2400 nice -n 8 uv run --no-sync python "$p/replay.py" "$target" \
    --exe "$out/fold" --route "$out/partition"
done > "$out/replay.jsonl"
timeout 20 uv run --no-sync python "$p/check.py"
timeout 20 uv run --no-sync python "$p/replay.py" --check
```
