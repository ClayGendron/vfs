# Measuring a shared database at one million files

READ — [The deployment](../../../AGENTS.md#the-reference-deployment-the-scale-every-idea-is-filtered-through) defines the cadence and volume. The question is whether one database serves reads without waits and whether all writers can make independent progress. The [findings](README.md) label evidence separately from interpretation.

## 1. Reproduction — EXECUTED

The baseline is `e1a5c77ff1d25def1517b4d40378d5058a9a2d26`. All mounts use the same installed native extension from that checkout. A session runs on a private scratch database. The scripts require the project's locked environment with the PostgreSQL extra, SQLite with loadable extension support, and a C compiler with SQLite headers. PostgreSQL needs pgvector installed and permission to set the lock logging options on these connections. `LOAD_URL` is a SQLAlchemy URL. The PostgreSQL driver takes connection details from the normal libpq environment. Run from the repository root with absolute paths to a fresh scratch directory and new database. Data and logs remain private to that directory. Nothing in the live package changes.

```bash
D=agents/2026-12-12-reference-scale/load
out="$scratch/load"
timeout 5 mkdir -p "$out/probes"
export LOAD_WAL="$out/wal.so"
timeout 20 cc -std=c11 -shared -fPIC -O2 -Wall -Wextra -Werror \
  -I"$sqlite_headers" "$D/wal_counter.c" -o "$LOAD_WAL"

# PostgreSQL with pgvector already installed in a fresh scratch database
export LOAD_URL=postgresql+asyncpg:///mix
name=pg
# For the second leg use a fresh local file instead
# export LOAD_URL=sqlite+aiosqlite:///$out/mix.db
# name=sqlite
timeout 1800 uv run --no-sync python "$D/fixture.py" --save "$out/$name-store.json"
timeout 210 uv run --no-sync python "$D/prepare.py" --save "$out/$name-ready.json"

# Optional SQLite stress leg, run before the continuous scheduler
if test "$name" = sqlite; then
  timeout 730 uv run --no-sync python "$D/traffic.py" --barrier --save "$out/sqlite-stress.json"
  timeout 255 uv run --no-sync python "$D/aggregate.py" --refresh --save "$out/probes/sqlite-aggregate.json"
  revision=3
else
  timeout 255 uv run --no-sync python "$D/aggregate.py" --save "$out/probes/pg-aggregate.json"
  revision=0
fi
timeout 730 uv run --no-sync python "$D/traffic.py" --revision "$revision" --save "$out/$name-traffic.json"
timeout 630 uv run --no-sync python "$D/hot.py" --total 320 --tag matrix --save "$out/$name-hot.json"
timeout 390 uv run --no-sync python "$D/stripes.py" --total 160 --tag trial --save "$out/$name-stripes.json"
# Run the full pass in section 7 before checking the scratch results.
# This command checks the saved results from the original runs.
timeout 20 uv run --no-sync python "$D/verify.py"
```

The final command checks the committed [evidence](evidence) without touching the databases. The scratch run prints results and writes JSON at the supplied paths. To check both reruns after both engines finish, set `VFS_LOAD_EVIDENCE="$out"` for the verification command. The timeouts are experiment safety deadlines. The tests check counts, answers and persisted state, with no latency assertions.

## 2. Fixture — EXECUTED

[fixture.py](fixture.py) creates the tables through `DatabaseStorage`. The hot set has 10,000 files in one existing directory, each a different 4,096-byte ASCII body, plus sixteen short files containing a known word in another directory. These files are six components deep. A normal rebuild indexes those files and one three-byte seed file. The cold set comprises 1,000 existing directories of 1,000 files each. SQL clones the seed's measured text metadata and chunk state into fresh identities, with an edge, paths, version header and text for each file. The history subjects are populated in [prepare.py](prepare.py). Twenty real 50,000-file refreshes publish lexical and gram deltas. `ANALYZE` runs before the mix. A final 256 files provide the foreground overwrite sites, then another refresh runs. The checks compare counts for entries, versions, subjects, texts, edges and dirty rows. They also verify sampled file reads. The path mirrors and all normal indexes remain present throughout. SQL seeding bypasses the creation protocol and directory increments for the cold children. No measured write bypasses VFS.

PostgreSQL 17.12 had fsync and synchronous commit enabled. SQLite 3.46.1 used a file, WAL and FULL synchronous mode. Both ran on shared Linux under a four-core CPU quota and 16 GiB memory limit. Other jobs used the machine, including the same PostgreSQL server in separate databases. CPU quota statistics in the records describe the whole cgroup. They do not isolate CPU per operation.

## 3. Traffic — EXECUTED

[traffic.py](traffic.py) uses one foreground process with separate read and write mounts, plus independent processes for ingest and refresh. A clock schedules 20 calls per second, one every 50 ms. Each second contains five single-file writes and fifteen reads. The reads include three lists, two globs and one grep. Nine are point reads except that a lexical search replaces one every thirty seconds starting three seconds into each phase. Three point reads per second hit files in the batch directory. The listings, pattern verbs, lexical searches and other point reads target the sixteen-file directory. The same twenty-slot sequence repeats across controls and treatments. One named principal gets three calls each second. The rest cycle among 999 other identities. The mount posture is read-write for everyone. This exercises named authorization but no private grants, delegated chains, shell or network adapter.

After warm-up the schedule runs for 30 seconds without a batch, then 200 seconds beginning with one 10,000-file overwrite, then another 200 seconds beginning with the next overwrite and `refresh` concurrently, then 30 seconds with no newly scheduled batch. The ingest rate is 50 files/s over those two windows. Each batch arrives as one transaction. A background write or refresh can finish before the next arrival. Clocks begin at the VFS method, with bulk inputs already constructed. No embedder is attached. A lexical-only search emits an informational `vfs.unavailable` record for the absent vector leg. A budget record, wrong result count, incorrect write status or failed call is accounted for separately. The scripts verify every batch row’s returned status, check three final body reads and reconcile the final version count against successful writes.

Latency is completion minus intended arrival, including scheduler delay. Service starts at dispatch. Quantiles use nearest rank. The `work` array reports actual operation intervals and counts calls whose dispatch and completion both fell within each interval. The `phases` array groups latency by scheduled arrival. Its engine counters are sampled at phase transitions, so a late completion can fall in the next window. `after` can still see dirty rows and background work and does not reset the store. Controls and treatments describe successive periods, without randomization or a claim that the batch caused every latency difference.

## 4. Waits and retries — EXECUTED

[meter.py](meter.py) wraps the mount's existing retry callback to count each invocation beyond the first. No retry schedule changes. The script warms the mounts and clears counters before measurement. A forced conflict checks that a real competing writer waits and the point read still returns the previously committed body. The other four read verbs complete under a second held lock. The PostgreSQL lock targets the seed file. SQLite reserves the writer slot. [prepare.py](prepare.py) exercises the same mount and observers as the measured calls.

PostgreSQL sends its own lock notices through asyncpg log listeners on every test connection. The per-session settings are `log_lock_waits=on`, `deadlock_timeout=1ms` and `client_min_messages=log`. Count `acquired` messages and distinct retry scopes, since one statement can queue for a tuple and several transactions. Repeated `still waiting` messages are retained separately. Match statements using backend PID and SQL shape. Native COPY and transaction control are outside the SQLAlchemy statement listener, so precise statement attribution is used for the guarded update only. This method can miss waits shorter than the engine's log interval. It does not count buffer latches, IO waits, connection checkout, or Python scheduling as heavyweight locks.

SQLite loads [wal_counter.c](wal_counter.c) on each benchmark connection. This extension wraps that file's original WAL shared-memory lock callback. It returns the original result and counts lock attempts and `SQLITE_BUSY` responses by role. The first two numbers of each group are attempts and busy returns. A failed attempt can be retried within one driver call. The SQLAlchemy listener also counts successful `BEGIN IMMEDIATE` operations and terminal driver failures. The observer changes neither SQLite's busy timeout nor its busy handler. In the primary run the `other_exclusive` group is split further into checkpoint, recovery and read-mark counters. Those splits overlap their parent group and cannot be added to it. The earlier calibration and stress records have only the parent groups. In the primary SQLite run `sqlite3_trace_v2` marks each `BEGIN IMMEDIATE` start and profile callback, counting a begin once if it received one or more writer-slot busy results. The `vfs_statistics` comment separates internal planner analysis from ordinary attempts. See `engine.py::_analysis_transaction` and `core.py::begin_statement`. A matching SQLAlchemy statement counter verifies the total number of begins.

## 5. Interpreting WAL activity — READ

SQLite 3.46.1, Fossil check-in `c9c2ab54ba1f5f46360f1b4f35d849cd3f08`, [official amalgamation](https://www.sqlite.org/2024/sqlite-amalgamation-3460100.zip), public domain, examined 2026-12-12. In `sqlite3.c` lines 65205–65209 the writer, checkpoint and recovery lock offsets are 0, 1 and 2. Read marks start at offset 3. Lines 68042–68118 show an exclusive read-mark attempt can get busy and the reader can try another mark before using a shared lock. A busy read-mark callback alone does not establish that a reader queued behind a writer.


## 6. Creating siblings — EXECUTED

[hot.py](hot.py) starts 1, 2, 4, 8 or 16 concurrent coroutines in one event loop. Each lane uses a distinct named caller and waits for its one-file create to return before issuing the next. The shared mount, connection pool, transaction policy and retry behavior remain at their normal settings. Each row of the experiment is 320 calls. Half the rows target one existing directory. The other half target one existing directory per caller, in alternating order at successive concurrency levels. Paths differ by an extra component in the separated case. No path repeats, and the script checks the change in durable file count against the total successes. These are short saturation trials on shared hardware. The directory controls test where conflict occurs without isolating every throughput cost.

[stripes.py](stripes.py) tests two interleaved pairs of 160 creates per strategy at each of 8 and 16 callers. The ordering of strategies reverses between the two pairs. Every create targets the same directory and goes through the original VFS method. A temporary in-process replacement of the parent increment path issues one guarded upsert per touched directory into a scratch table keyed by parent id and caller lane. The implementation only covers one existing parent. PostgreSQL locks the matching parent with `FOR SHARE`. SQLite already holds a writer slot. The query checks the id, path and liveness before the increment. After each striped trial, with no clients active, a transaction folds the lane counts into the parent and removes them. Throughput excludes this offline fold. Each trial checks the total directory version increment against durable successes. Independent probes check rejection of an incorrect path, rollback, reader visibility, a blocked parent update, a write naming both a parent and child, and that write racing a prior sibling create.

The conditional-copy check uses a separate fresh database per engine. After setting `LOAD_URL` to the new, empty scratch URL, run this once for each engine. Restore the original fixture URL before the full pass.

```bash
timeout 45 uv run --no-sync python "$D/stripes.py" --stale-proof --tag proof --save "$out/probes/$name-vid.json"
```

## 7. One full pass — READ

[full.py](full.py) calls the current `DatabaseStorage.rebuild()` once, after the hot and striped trials on each engine. The PostgreSQL run starts the foreground and first batch with the rebuild. Another batch is due every 200 seconds while the pass is running. The foreground uses the same schedule from [traffic.py](traffic.py), continuing one search every 30 seconds beyond its usual 460 seconds. It finishes the last second and drains accepted calls. Any batch already running also drains. The interval marked `overlap` counts calls by actual dispatch inside each measured phase, separating those which also completed inside it. Only SQLite runs this full pass without extra clients. Neither run has configured graph measures, embeddings or binary render work. Both take a snapshot after all clients drain, run one quiet refresh, and measure again. A separate read checks the first, middle and last overwritten bodies byte for byte. For each observed combination of chunked, encoded and stamped status in the batch directory, grep for the current edition and lexical search for the word “edition” each use the first path in that group as an exact glob. After the refresh the same paths are checked again. These probes test path inclusion on narrow scopes. One matching path cannot certify rank order. The SQLite `--existing 5` below refers to the body revision left by the stress and primary schedules.

The supervising Linux process samples each worker's RSS every 50 ms. A process at 8 GiB RSS aborts the experiment to protect the shared host. Each phase reports the worker's cumulative high-water mark through the end of that phase. Where sampled, `sampled_kib` gives first, peak and final RSS observed inside the interval. The full-run high-water mark also includes initialization and shutdown, with one per process. It excludes PostgreSQL backends. Phase timings include calls to the named functions. They can exclude setup, commit and cleanup in their callers. The lexical build contains `_fed` and `_drained`. The statement counter counts completed SQLAlchemy cursor invocations including statistics work. Native driver COPY invocations are counted separately. The engine lock notices, successful acquisitions and optional server log are separate observations. A blocker attribution uses the holder in the server's notice when a wait crosses the logging interval. A waiter can subsequently queue behind other transactions.

Run after the matrix in section 1, before checking the new evidence. The PostgreSQL option reads the private server log from its byte offset at the beginning of the run. It expects the prefix `%m [%p] ` and no log rotation during the experiment. Without access to that file remove the option. The driver counters still work.

```bash
if test "$name" = pg; then
  timeout 1900 uv run --no-sync python "$D/full.py" --traffic --settle \
    --pg-log "$private_log" --save "$out/pg-full.json"
else
  timeout 1900 uv run --no-sync python "$D/full.py" --existing 5 --settle --save "$out/sqlite-full.json"
fi
```

The direct client lock counters reset after startup. The server log scan includes the first touches of the worker processes. In the saved PostgreSQL capture the first reconciliation found three server acquisitions on the batch PID, against two during the batch methods. Parsing the same log with the matching PIDs and retaining the message texts revealed the extra advisory lock in the mount's [provisioning pass](../../../src/vfs/storage/backends/database/engine.py). The original aggregate counts were checked against the new parse. [verify.py](verify.py) separates these acquisitions during reconciliation.

A second sampler recorded RSS components on the SQLite rebuild worker beginning during the gram phase. The observation file preserves the samples in order. The aggregate peak uses the kernel high-water mark. The separate samples can differ slightly from it. The following command runs alongside the supervisor, with `pid` set to the rebuild worker.

```bash
timeout 1100 bash -c '
  printf "VmRSS_KiB\tRssAnon_KiB\tRssFile_KiB\tRssShmem_KiB\n"
  while test -f "/proc/$1/status" && grep -aq "load/full.py" "/proc/$1/cmdline"; do
    awk "/^VmRSS:|^RssAnon:|^RssFile:|^RssShmem:/ { f[++n]=\$2 }
         END { if(n==4) printf \"%s\\t%s\\t%s\\t%s\\n\", f[1],f[2],f[3],f[4] }" "/proc/$1/status"
    sleep 0.25
  done' sample "$pid" > "$out/probes/sqlite-rss.tsv"
```

## 8. Stamping the covered rows — EXECUTED

[stamp.py](stamp.py) calls the checkout's [indexing._flip_flags](../../../src/vfs/storage/backends/database/indexing.py) after the quiet refresh. Each trial uses a disjoint consecutive group from the first 65,380 clean cold rows in surrogate id order. All have the same three-byte contents. The assignment sets encoded true and advances a stamp to the next unused epoch. No transaction publishes that stamp. The native full-pass slice width and 256-row input variants run in the order stock, sliced, sliced, stock. The script verifies row counts and checks for surviving stamps. Rollback on PostgreSQL still generates WAL and can leave dead tuples. Use only an expendable mount.

On PostgreSQL the statement listener prefixes the actual bound update with `EXPLAIN (ANALYZE, BUFFERS, WAL, TIMING OFF, FORMAT JSON)`. The root reports the cost including modifications. Its direct child reports the candidate subtree. Buffer hits plus reads count accesses, including repeated accesses to the same page. The script reads `pg_stat_xact_user_tables` within the updating transaction to count physical changes. It records the WAL insert positions around the updates, waits for flush after rollback and uses `pg_get_wal_block_info` with payload display disabled. The query restricts results to the updating transaction, the current database and the entry relation or its indexes, and groups each distinct record by relation, resource manager and record type. A separate check reconciles summed records with EXPLAIN. The cluster used PostgreSQL 17 with full-page writes on. The plan and physical counts are local to that on-disk state.

On SQLite the listener issues `EXPLAIN QUERY PLAN` against the bound statements, executes the original statements, and counts progress callbacks at one VM instruction per callback only inside the updates. These probes measure operation counts. There are no timing conclusions from these instrumented transactions.

Use the same scratch URL and the PostgreSQL database from the full pass. The PostgreSQL probe requires `pg_walinspect` 1.1 and permission to inspect WAL. The SQLite probe requires aiosqlite's progress handler. After both full and stamp legs finish, verify the rerun.

```bash
if test "$name" = pg; then
  timeout 12 psql mix -v ON_ERROR_STOP=1 -c 'CREATE EXTENSION IF NOT EXISTS pg_walinspect'
fi
timeout 220 uv run --no-sync python "$D/stamp.py" --save "$out/probes/$name-stamp.json"
VFS_LOAD_EVIDENCE="$out" timeout 20 uv run --no-sync python "$D/verify.py"
```
