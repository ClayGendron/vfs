# One leaf can be replaced without retokenizing its survivors

**EXECUTED** · This is a scratch codec and storage experiment for the first two questions. The results directory contains line-delimited JSON from both engines. The checkout is `e1a5c77f`. The [strategy](../index-strategy.md) gives the recommendation and its limits.

## What is and is not simulated

**READ** · The production accumulator in [postings.rs](../../../crates/vfs-core/src/postings.rs) accepts folded bytes and emits increasing ids. The [lexical builder](../../../crates/vfs-core/src/lexical.rs) emits 128-posting blocks of chunk ids, term frequencies and lengths. Corpus-dependent weights must be recomputed after any removal or admission that changes their inputs.

**EXECUTED** · [leaf.py](leaf.py) uses those builders through vfs. A leaf holds 1,000 files in these runs. Each file has 4,096 bytes of deliberately repetitive ASCII, broken into ten explicit chunks and keyed by ascending fixture path. Cold input is generated from a SQL id and version, so timings include generation and omit fetching bodies. Each page has one SQL row per gram, one per term (concatenated raw blocks), and a metadata row with ordered ids, versions and ten lengths. The Rust process [fold.rs](fold.rs) discards the replaced ids from the old lists and recodes the union with the new ones. This codec trusts the harness, has a fixed ten-chunk mapping and retains global ids. A production codec needs checked frame lengths, malformed-input refusal, byte slicing and an explicit live map for variable chunk counts. The SQL page number is a location, never an authorization decision.

**EXECUTED** · Cold and fold each use a fresh client. The fold reads the old index, generates new bodies for 9% of files and removes 1%. Every tenth id is either overwritten or removed. The fold includes a clean re-extraction audit of four pages, a digest over every emitted page and a transaction per destination leaf. Source table versions are fixture inputs, left alone. The output is checked against a clean reconstruction from the change rule. Times exclude setup and the final old-table drop. Client peak is Linux process high-water RSS in KiB, including imports. Child high-water is sampled before exit. Database servers are separate. DDL, WAL, indexes and the OS page cache cost space even when builder memory stays fixed.

**EXECUTED** · [day.py](day.py) compares 96 refreshes of one leaf under three schedules. The random seed is 37. Each refresh changes ten sampled ids and also id 1, with removals and returns. The binary schedule folds runs covering the same number of ticks. The rolling schedule rewrites the net delta each time. All generations stay on disk for this comparison. The in-process manifest names the live pages. Every tick actually reads the metadata and four gram and three term keys from SQL. Samples are for ticks 0, 48, 63 and 96. Columns are live runs including base, gram rows, term rows and combined posting bytes without metadata. The peak takes the maximum of each column independently. Serialized bytes include framing. SQL counts include checking reads, the timed loop includes clean checks. Neither measures a user request.

**EXECUTED** · At nine points, three views compare a literal conjunction and the full ordered list of chunk ids and floating-point BM25 scores with one clean native build. The oracle uses the same query routine but independent, fresh posting bytes. It also compares the visible document frequencies and sum of lengths. The query sums current lengths, masks resurrected and superseded ids before counts, and uses the native scorer without early termination. The result does not test hybrid fusion, query deadlines, arbitrary regexes or tie breaking after a physical id remap.

**EXECUTED** · [recover.py](recover.py) ends a separate process after inserting leaf three and before committing its cursor. It challenges a stale fence, checks every restarted page and then holds writes open on one connection while a second reads and a third writes. SQLite busy timeout is zero. PostgreSQL lock timeout is 100 ms for the positive control. Reclamation repeats a real table copy, index and drop six times. DDL milliseconds exclude commit. PostgreSQL sizes include the scratch database and catalogs. SQLite sizes are the main file after checkpoint. [pin.py](pin.py) interleaves a reader and a reclaimer eight times at each of three positions. PostgreSQL key 424242 stands for one uniquely allocated generation. Both actors use transaction-scoped try-locks before accessing that generation. A reader that missed retirement redrives from a fresh snapshot.

**EXECUTED** · [route.py](route.py) uses two endpoints of a path interval and SQL payload seeks. Each triple gives rows returned, scan visits and bytes. PostgreSQL counts the executing scan's output plus scan filters and rechecks, excluding internal B-tree work. SQLite uses the instrumented library described in the index study. The owner case scatters one visible file onto each page. The staged delta experiment uses an existing dirty bit in a narrow fixture and an empty temporary target. Costs exclude preparing the dirty set, vacuum, publication, embeddings and any merge. It isolates the work needed to select the same 2,500 rows and emit three locally numbered leaves. The move and label correction is a separate in-memory check against the vfs rights resolver.

## Reproduce

**READ** · Use the repository's full uv environment and Rust with edition 2024. Use a private disposable PostgreSQL cluster with permission to create databases, never an existing application database. Set the usual libpq environment variables. Set `SCANDIR` to the directory with the instrumented SQLite shared library from the index study. Start at the root with a fresh scratch path. The cold pair needs several gigabytes free. No credentials belong in the output.

```bash
set -eu
p=agents/2026-12-12-reference-scale/passes
out=$(mktemp -d)
bash "$p/bench.sh" "$out"
createdb day
createdb recovery
for db in dbname=day "$out/day.db"; do
  uv run --no-sync python "$p/day.py" "$db" --exe "$out/fold"
done
for db in dbname=recovery "$out/recovery.db"; do
  uv run --no-sync python "$p/recover.py" "$db" --exe "$out/fold"
  uv run --no-sync python "$p/pin.py" "$db"
done
for n in 100000 1000000; do
  uv run --no-sync python "$p/route.py" "dbname=leaf$n"
  LD_LIBRARY_PATH="$SCANDIR:${LD_LIBRARY_PATH:-}" uv run --no-sync python "$p/route.py" "$out/leaf$n.db"
done
```

## Restart with old and new runs

**EXECUTED** · [durable.py](durable.py) persists the missing part of the first replay. Each immutable leaf gets a separate mapping of 64-bit file ids to 32-bit fixture revisions including revision zero for a deletion. A single root names an ordered list of 32-bit page and age pairs. The same transaction writes the postings, map and root. The client disconnects after each publication and reconstructs the current view from SQL. At the largest carry (64), the first connection closes with its transaction open. The next connection checks that neither data nor pointer advanced. This tests rollback on disconnect separately from the process kill in [recover.py](recover.py).

**EXECUTED** · A second oracle reads the generated texts, splits the lowercase alphanumeric words, ignores single-character tokens and computes BM25 with ordinary arithmetic. It checks literal matches, complete ordered chunk ids, scores to relative tolerance 1e-12, document frequencies and total length in three views at twelve pre-publication points, after the final tick, and again after changing the base. The client freezes the 96th root and keeps the next 24 ticks in a separate tree. The stale publication must fail. The new root incorporates the frozen prefix and keeps its suffix. Both base bytes and a subsequent fold of all runs must match fresh extraction. The simulator interleaves publications serially. There is no concurrent reader or writer in this test.

**EXECUTED** · [invalidate.py](invalidate.py) isolates four classes of change and a hard purge in a 10,000-row synthetic schema. It exercises a partial index on dirty entries, a guarded revision change, and a retained coverage record whose parent becomes NULL on physical deletion. This experiment uses small integer ids and changes the storage model. It neither alters nor assumes the production schema. The paired SQLite control switches foreign-key enforcement before opening each transaction.

```bash
createdb durable
createdb invalidate
for db in dbname=durable "$out/durable.db"; do
  uv run --no-sync python "$p/durable.py" "$db" --exe "$out/fold"
done
for db in dbname=invalidate "$out/invalidate.db"; do
  uv run --no-sync python "$p/invalidate.py" "$db"
done
uv run --no-sync python "$p/check.py"
```

## Vocabulary sensitivity

**EXECUTED** · [wide.py](wide.py) changes the generated text and leaf width together, holding the SQL layout and Rust kernels constant. The in-memory controls use 250, 1,000 or 2,000 files per leaf. The second run adds width 500 and replaces the two source arrays with temporary files and disk-resident offset tables. Both modes construct fixture content before timing. No body is fetched for a surviving unmodified file in the fold. A separate comparison reads every output leaf and recomputes it from the source. This last phase includes expensive validation, and its SQL count is cumulative since the start of the fold. The largest client and helper RSS values can occur at different times.

```bash
export PYTHONPATH=context/research/studies/2026-10-31-incremental-index-refresh/experiments/baseline
for mode in width spool; do
  for w in 250 500 1000 2000; do
    flags=()
    if [ "$mode" = spool ]; then flags=(--spool); elif [ "$w" = 500 ]; then continue; fi
    createdb "$mode$w"
    for db in "dbname=$mode$w" "$out/$mode$w.db"; do
      timeout 300 uv run --no-sync python "$p/wide.py" "$db" "$w" --exe "$out/fold" "${flags[@]}"
    done
  done
done
```

## The ten-million-file posting experiment

**EXECUTED** · [estate.py](estate.py) exercises physical tables and publication on the narrow, fixed-width corpus. Its ten million SQL source records contain ids, paths and revisions. Each id generates 4,096 bytes with a deliberately small vocabulary and ten explicit chunk ids. The native gram and lexical builders see 40,960,000,000 bytes and 100 million chunk ids per complete extraction. Nine of each file's ten chunks repeat. The fixture does not approximate natural language diversity or body storage. No file, directory or embedding in the normal schema is implied by this count.

**EXECUTED** · Each of 100 disjoint path groups has 100 leaves and starts with its own indexed base table. After seeding the source, the cold phase creates those tables and persists the index. The fold replaces every tenth file, one million changes total. Unlike the 100k and 1M tests, it retains all ten million files. Each leaf and cursor update commit together. The group switch advances a guarded pointer at leaf 100, then a separate transaction drops the superseded table. The next group reuses the space where the engine permits. Group-level publication is valid on this fixture because changes do not cross a boundary and no concurrent reader consumes mixed groups. A real reader must pin a coherent root across all groups, particularly across changes of path or ownership.

**EXECUTED** · Each output record gives cumulative work, elapsed seconds and a rolling hash through the named group. Each phase checks the last leaf of every group in SQL against a clean re-extraction. Those 100 additional builder calls are in the clock. Group progress also records database size, helper high-water and client high-water. PostgreSQL size includes source, catalog and indexes. SQLite includes freelist pages. Neither size includes a separate WAL. Memory excludes the server and operating system caches. Do not compare the process clock to wall time as a measure of server CPU.

**READ** · [proof.py](proof.py) separately reads each stored folded table, checks row counts and hashes every key and value, including metadata. Its `direct` mode generates the clean final versions from scratch, once, using the production native extractors without reading the older postings, running the fold or loading its masks. The group-by-group digest comparison checks the complete ordered serialization at each boundary. This tests codec equivalence. The independent literal and scoring oracle is the separate smaller durable replay.

**EXECUTED** · [The full comparison](results/checked.jsonl) read all 26,211,850 rows back on both engines and independently extracted all 100,000,000 final chunk documents. All three streams agreed through the last leaf. The terminal SHA-256 over all keys and values, framed in leaf order, was `865b0425c6f814b5eaee9079de14e0970a86381085ef4c15c6579f5c55f61b50`. The verifier checks each group and prints every tenth one. These clocks are outside the build and fold.

```bash
createdb estate
for db in "$out/estate.db" dbname=estate; do
  key=sqlite
  if [ "$db" = dbname=estate ]; then key=pg; fi
  for step in cold folded; do
    flags=()
    if [ "$step" = cold ]; then flags=(--init); fi
    timeout 7200 uv run --no-sync python "$p/estate.py" "$db" "$step" --exe "$out/fold" "${flags[@]}"
  done > "$out/estate-$key.jsonl"
  timeout 900 uv run --no-sync python "$p/proof.py" "$db" "$out/estate-$key.jsonl"
done
timeout 3600 uv run --no-sync python "$p/proof.py" direct "$out/estate-pg.jsonl"
```

## Changes that do not rewrite the body

**EXECUTED** · [membership.py](membership.py) ran paired ordinary and instrumented VFS operations against populated disposable stores. It intercepts assignments to path, owner, everyone level and deletion time to add two columns to the same SQL update. The scratch table has a partial pending index and defaults new entries to pending. Each experiment moves 500 files, moves them back, opens and closes read posture, soft-deletes and restores the subtree, creates one file and rewrites it. Calls use system authority. The [trace](results/membership.jsonl) counts executed adapter statements separately from statistics maintenance. The eight adapter counts in order were 21, 21, 23, 22, 6, 10, 13 and 9 on PostgreSQL and 22, 22, 25, 24, 7, 11, 14 and 12 on SQLite with and without the change. SQLite maintenance counts can vary separately.

**EXECUTED** · The first six transitions each changed every file's membership inputs with **zero** changes to file id or version on both engines. For the first four, all 500 entries stayed chunked and encoded. For delete and restore all 500 were unencoded. The changed assignments invalidated every affected file. Clearing by the preceding generation affected zero, clearing the new generation affected all 500. The hook checks one homogeneous cohort and issues the two simulated publication statements outside the write counter. This does not test a mixed transaction or the latency, storage cost, grant-only changes, owner transfer, or all ways of updating a row.

**READ** · Use a disposable database with schema creation rights. The shared harness uses the project's uv environment and the repository test helpers.

```bash
b=agents/2026-12-12-reference-scale
export PYTHONPATH="$b/reads:." READS_URL="postgresql+asyncpg://$PGUSER@/passes?host=$PGHOST&port=$PGPORT"
timeout 120 uv run --no-sync python "$b/passes/membership.py"
timeout 30 uv run --no-sync python "$b/passes/membership.py" --check
```
