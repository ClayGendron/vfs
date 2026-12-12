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
