# Replaying the index probes

**EXECUTED** · Linux x86-64, CPython 3.13.5, the locked project environment and release Rust extension at `e1a5c77f`, Postgres 17.12 with pgvector 0.8.0, SQLite 3.46.1 with scan counters. SQLite was compiled with a 250,000-variable ceiling. Production membership and parameter budgets were unchanged. All probes ran on a shared four-core quota and 16 GiB memory. Elapsed times describe this run only. Each process uses one fresh file or unique Postgres schema for its case. Exceptional test stops at a seam unwind normally. Killing the process can leave a temporary schema.

**READ** · The historic generator is [corpus.py](../../../context/research/studies/2026-10-31-incremental-index-refresh/experiments/baseline/corpus.py). This harness imports it unchanged. [baseline.py](baseline.py) uses the historical ten grep patterns with the current result envelope. The `short` profile uses one short ASCII line per file and a configured PageRank signal. The `wide` profile uses seeded Markdown and a default ranker. Both stream ordinary writes in groups of 2,000. No remote provider is called.

## Counters

**EXECUTED** · The adapter count includes cursor executions through SQLAlchemy, one per execution or executemany call, including explicit transaction commands. The SQLite planner step has its own counter based on [the existing predicate](../../../tests/support/statements.py). The Postgres adapter count includes the `SELECT 1` prologue. Binary COPY calls are counted separately by wrapping the driver method. A COPY call can carry many rows. This is a count of calls into the driver. It excludes driver-internal protocol messages. Measurement queries for Postgres counters run outside the metered operation. SQLite PROFILE counts can include individual executions within one executemany and extra engine operations. Returned posting bytes are binary column lengths, excluding tuple headers, keys and wire framing. The clock exits on verb return. SQLite planner work settles before counting stops. Phase durations are inclusive. Lexical feed and drain nest under lexical build. Graph collection nests under signals.

**EXECUTED** · Process peak RSS comes from Linux `ru_maxrss` in KiB. It includes setup and prior phases but excludes the server. Separate `side_entry_peak_kib` pairs sample resident pages at each side phase’s entry and then approximately every 10 ms through exit using `/proc/self/statm`. Peaks are lower bounds. They include allocator retention and can miss transients. A flat sample cannot establish zero allocation.

**READ** · The short-body harness also records fill time and allocated space. This observation was added after the first 100,000-file SQLite run. A second SQLite run measures space. Postgres sums `pg_total_relation_size` over ordinary tables in the isolated schema, including their indexes and TOAST. SQLite samples main and WAL file lengths. These samples omit intermediate peaks and the cluster’s shared Postgres WAL.

**READ** · [SQLite statement scan status](https://sqlite.org/c3ref/stmt_scanstatus.html) and [query loops](https://sqlite.org/c3ref/c_scanstat_est.html), read 2026-12-12, define the counter names used in [visits.c](visits.c). The probe loads the SQLite library built below as an external dependency. No upstream source is vendored.

**EXECUTED** · The [Postgres](evidence/postgres/counters.jsonl) and [SQLite](evidence/sqlite/counters.jsonl) calibrations repeat a missing key, a primary-key hit and an unindexed predicate returning 333 rows out of 1,000. After warming the connection, Postgres recorded 0, 1 and 1,000 visits. SQLite recorded 1, 2 and 1,001 across the connection operations. Both trials agreed. After subtracting the missing-key control the two engines counted the same incremental work. The main tables keep the raw counts. An absent field in a sparse counter record means zero.

## Commands

**EXECUTED** · The following commands reproduce the build and run shapes from the checkout root. Set `PGHOST`, `PGPORT` and `PGUSER` for a disposable local cluster with an empty `idx` database and the vector extension already installed. The scratch role needs permission to create schemas and call `pg_stat_force_next_flush()`. Installer prerequisites follow [AGENTS.md](../../../AGENTS.md). Use a separate temporary directory on a volume with room for the stores and write-ahead logs.

```bash
set -euo pipefail
idx=agents/2026-12-12-reference-scale/index
export PYTHONPATH=.:context/research/studies/2026-10-31-incremental-index-refresh/experiments/baseline
scratch=$(mktemp -d)
out=$scratch/output
mkdir -p "$scratch/lib" "$out/sqlite" "$out/postgres"
curl -fsSL https://www.sqlite.org/2024/sqlite-amalgamation-3460100.zip -o "$scratch/amalg.zip"
echo "77823cb110929c2bcb0f5d48e4833b5c59a8a6e40cdea3936b99e199dbbe5784  $scratch/amalg.zip" | sha256sum -c -
unzip -q "$scratch/amalg.zip" -d "$scratch"
c=$scratch/sqlite-amalgamation-3460100
gcc -O2 -std=c11 -fPIC -shared -DSQLITE_ENABLE_STMT_SCANSTATUS -DSQLITE_MAX_VARIABLE_NUMBER=250000 \
  -I"$c" "$c/sqlite3.c" "$idx/visits.c" -Wl,-soname,libsqlite3.so.0 \
  -o "$scratch/lib/libsqlite3.so.0" -lm -ldl -lpthread
export LD_LIBRARY_PATH=$scratch/lib:${LD_LIBRARY_PATH:-}
export TMPDIR=$scratch
for engine in sqlite postgres
do
    run_case() {
        file=$1
        shift
        timeout 3600 uv run --no-sync python "$idx/baseline.py" "$engine" "$@" >"$out/$engine/$file.jsonl"
    }
    run_case counters counters
    run_case inversion inversion
    timeout 300 uv run --no-sync python "$idx/retired.py" "$engine" >"$out/$engine/retired.jsonl"
    run_case fanout fanout
    timeout 300 uv run --no-sync python "$idx/boundaries.py" "$engine" >"$out/$engine/boundaries.jsonl"
    for n in 100000 1000000
    do
        run_case refresh$n refresh "$n"
        mode=paged
        if [ "$engine" = postgres ] && [ "$n" = 100000 ]
        then
            mode=plans
            run_case trace$n trace "$n"
        fi
        run_case paged$n "$mode" "$n"
    done
    run_case wide10000 wide 10000
    run_case short100000 short 100000
    if [ "$engine" = sqlite ]
    then
        run_case short100000-space short 100000
    fi
    for n in 10000 50000
    do
        timeout 600 uv run --no-sync python "$idx/builder.py" "$engine" "$n" >"$out/$engine/builder$n.jsonl"
    done
done
uv run --no-sync python "$idx/counts.py" "$out"
```

**INFERRED** · `counts.py` checks the observed regression and work invariants. A future fix can intentionally change those observations. Omit the output argument to check the committed evidence directly. A shell timeout is a harness safety measure and establishes no product limit.

**EXECUTED** · The recorded 10,000-file Postgres case used a shared 600-second outer timeout across both engines. That watchdog stopped the process inside the final fold. [recovery.py](recovery.py) reopened the surviving generated schema. It ran as `recovery.py inspect SCHEMA`, then `recovery.py retry SCHEMA` after the lease expired. Both operations attempt a real rebuild in the disposable schema. Each invocation used a fresh interpreter. The outputs are `early.jsonl` and `retry.jsonl`. This event does not need to recur for the replay commands to work. If the fold completes, the checks use its output in `wide10000.jsonl`. The separate `boundaries.py` probe deterministically injects exceptions on both engines.
