# An invisible link can reverse the first visible result

**EXECUTED** · [Complete answer comparisons](visibility.jsonl) ran through `DatabaseStorage` at `e1a5c77f`. A named caller can read only `/shown`. Three files under it contain the same word, “marker”. A search for that word returns a, b, c. A second clean rebuild leaves every field alone. The only addition is a hidden Markdown document, `/hidden/deep/d.md`, linking to c. The document contains no query term. Another rebuild and the same search give the following results on **both** PostgreSQL 17 and SQLite.

| Ranker setting | Before | After | Changed fields of the result object |
|---|---|---|---|
| Default, no signal | a b c | a b c | None |
| InDegree, PageRank or Katz, each tested separately | a b c | c a b | errors, rows, legs |
| PathShape | a b c | a b c | errors, rows, legs |

**EXECUTED** · The three graph measures changed the normalized scores in returned order from (1, 1, 1) to (1, 0, 0). This does not require a smaller query budget. The depth measure left the order and normalized scores unchanged but failed the field comparison. Each setting used its own new store, preserving the identity of the visible files within that comparison.

**READ** · [signals.py](../../../src/vfs/storage/backends/database/signals.py) reads the live graph and stores one value per file and configured measure. [search.py](../../../src/vfs/storage/backends/database/search.py) applies those factors after fusion. Filtering the finalists cannot undo a change to the scores caused by another file. Signal generation and diagnostics themselves are observables.

**INFERRED** · A partial view must never consume a corpus-global influence score or its diagnostics as if they belonged to that view. An exact signal requires the graph induced by the authorized entries, including visible edges only, and its own normalization. Sharing requires proof of the same visibility, graph and parameter versions. The no-signal control prices a different ranking contract. Silently substituting it would change configured behavior. This is a release decision even if every posting cut is fixed.

## A bounded alternative for the full pass

**EXECUTED** · [stream.py](stream.py) constructs temporary SQL tables for a depth-six tree, ten files per group, a root and four common ancestors. The comparison uses the production `path_segments` function, an ordered child range on each mirror and the index for uncovered directory flags. Each 2,000-id interval has its own consistent transaction. The fixture deliberately omits one term, misparents one edge, adds a segment and an edge beyond the last entry and unsets one directory flag. All six instrumented runs found all five faults. Counts measure detection. Applying repairs and guarding a live rename are separate work.

**EXECUTED** · [stream.jsonl](stream.jsonl) includes the comparison and a graph export followed by three external computations. Durations are seconds. RSS is peak client KiB at the end of the comparison. The comparison excludes SQL fixture creation. The two clocks were taken under substantially different CPU contention, with a low-priority client for the million-file sweep. Do not derive a growth exponent from them.

| Engine | Files | Node, segment, tree rows | SQL calls including transactions | Comparison | Client KiB | Export | Degree | PageRank | Katz |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| PG | 100,000 | 110,005 / 540,006 / 110,005 | 284 | 4.12 | 102,420 | 0.40 | 0.03 | 2.04 | 2.46 |
| PG | 1,000,000 | 1,100,005 / 5,400,006 / 1,100,005 | 2,759 | 134.15 | 102,680 | 6.58 | 0.10 | 8.80 | 6.44 |
| SQLite | 100,000 | 110,005 / 540,006 / 110,005 | 284 | 5.66 | 105,588 | 0.39 | 0.08 | 1.80 | 2.12 |
| SQLite | 1,000,000 | 1,100,005 / 5,400,006 / 1,100,005 | 2,759 | 16.62 | 110,364 | 1.19 | 0.19 | 12.63 | 15.60 |

**EXECUTED** · The fixture has one outgoing reference per file, uneven incoming counts and no directory references. [spill.rs](spill.rs) consumes pairs in target then source order. It stores the previous scores in a file, reads a source score by offset, streams the next iteration to a second file and renames it. Directory smoothing uses a sequential file of ten-file groups, a reversed mean and another forward pass. The process holds one group plus I/O buffers. It ran the shipped defaults of 20 iterations, damping 0.85 or attenuation 0.1, and smoothing 0.2. At 10,000 files every file value of each measure matched [the native kernel](../../../crates/vfs-core/src/signals.rs) exactly on both exports. At 100,000 and 1,000,000, each output digest agreed across engines. The worker peaked below 1,400 KiB in the larger runs. Filesystem cache and database memory are separate. This measures scratch-file computation through scaled values. It omits inserting the final signal rows.

**INFERRED** · This is evidence for streaming, with important restrictions. For arbitrary graphs, store ordered edge ids and out-degrees, handle dangling files, iterate by target preserving the existing accumulation order within each target, and spill parent means by depth and child order. Test cycles, zero-degree files, very high degree, deep mixed trees, floating-point ties and checkpoint restart against the native kernel before enabling that path. A page implementation must spill large drift sets and resume within a high-degree key, since a dense numeric interval or one huge node alone gives no byte bound. Each application must verify the path or parent again in a short transaction. The small planted faults here fit the in-memory report. No result here certifies arbitrary-graph parity or a live repair deadline.

## Replay

**READ** · Use an empty scratch PostgreSQL database with pgvector and an asyncpg URL in `READS_URL`. The libpq variables must select the same server. SQLite uses temporary tables. Start at the repository root in the locked uv environment. The oracle is separate from the two memory measurements.

```bash
set -eu
b=agents/2026-12-12-reference-scale
tmp=$(mktemp -d)
rustc --edition 2024 -O "$b/side/spill.rs" -o "$tmp/spill"
PYTHONPATH="$b/reads" uv run --no-sync python "$b/side/visibility.py"
for target in dbname=passes "$tmp/side.db"; do
  for n in 10000 100000 1000000; do
    flag=()
    if [ "$n" = 10000 ]; then flag=(--check); fi
    PYTHONPATH="$b/passes" uv run --no-sync python "$b/side/stream.py" "$target" "$n" --exe "$tmp/spill" "${flag[@]}"
  done
done
```
