# The scale benchmark: it counts the wire and the work

The harness builds a corpus from a checkout of the Linux kernel tree, runs workloads against any checkout of vfs, writes one result file per head and engine, compares two result files by declared rules, and writes `results.md` from the result files. A count is the gate; a clock is printed beside it and never gates, with one declared exception (the hostile-token check, a ratio of two clocks of one run).

It is working material of this work directory. It is not part of `scripts/ci.sh`, and it is deleted with the directory once the work is released.

## Re-measure one finding in seconds

From this work directory, with the interpreter of the head under test, two commands re-measure the workloads of one finding and compare them with the committed file:

```bash
H=<checkout>/.venv/bin/python
$H -m bench.runner run --engine postgres --scale small --fronts ladder --workloads 'ladder_glob_*_warm' --out /path/to/scratch/glob.json
$H -m bench.runner compare results/<head>_postgres_small.json /path/to/scratch/glob.json --only-common --strict-gate
```

Measured on a 4-core machine at `1bc11eba`: the run took 4.3 s, the six warm glob calls of the ladder on a fresh clone of the snapshot, and the compare 0.8 s, reporting the 167 workloads it skipped and no count moved. `--workloads` is a shell-style pattern on workload names; `--only-common` leaves out the workloads either file lacks.

## The corpus

The corpus is any checkout of the Linux kernel tree, read and never copied into this repository. Its licence is GPL-2.0 with the Linux syscall note; the files become benchmark data only. The result files record the commit it stood at.

```bash
git clone --depth 1 https://github.com/torvalds/linux.git <dir>
```

Every directory comes from the command line or the environment, with no default: `--linux-dir` or `VFS_BENCH_LINUX_DIR`, `--snapshot-dir` or `VFS_BENCH_SNAPSHOT_DIR`, and `--pg-url` or `VFS_BENCH_PG_URL` (a PostgreSQL URL with a role that may create databases). A snapshot directory holds one SQLite file and one manifest per scale and schema version, and PostgreSQL holds one template database `vfs_bench_tpl_<scale>_s<schema>` per scale and schema version. Heads of different schema versions never share a snapshot: in the acceptance run `dev` and `1bc11eba` share schema 41, and `39e0e731` (42), `fc2cb009` (43) and `6f672981` (44) each built their own.

Besides the kernel files, the corpus holds a `/shapes` region of the same size at every scale: a directory of 10,000 children and one of 100; a graph with a hub of 5,000 edges, a cluster of 500 nodes of 20 edges each and one of 2,000 nodes of 50 edges each, a chain 12 deep and a star of 10 edges; a ladder of callers holding 1, 10, 100, 1,000 and 10,000 direct grants; a scattered rung, `scatter5000`, holding every other file of the ladder plus the common directory, 5,000 grants no two of which are adjacent in path order, so no two of its chunk intervals merge; and a group of 20 members holding 1,000 grants through the group, one of whom owns 5 files spread through each of the two directories. Every rung's grants are the ladder's common directory of 10 files plus single files spread through the rest of the ladder, which never merge into fewer ranges; each read verb is aimed at the common directory, so it returns the same answer at every rung. Hostile and control files for the term interner and the pages of the wide vector write are made at run time.

Three fronts measure a search after the day's writes, each on its own clone. `aftersearch_0` runs the partial index pass over the snapshot's unindexed overlay; `aftersearch_overwrite_1000` first rewrites the body of 1,000 team files at their own paths, and `aftersearch_move_1000` first renames 1,000 team files within their own directories. The 1,000 are spread evenly through every team, and no ladder caller sees any of them. Each front's setup runs the pass with the embedder, once, and then the 1- and 1,000-grant rungs each run a lexical, a vector and a hybrid search: the common words alone, words no file holds with the embedder, and the common words with it. Two more fronts measure the same searches beside many delta epochs: `aftersearch_passes_1` and `aftersearch_passes_32` run 1 and 32 partial passes, each over 4 team files of its own, so 1 and 32 delta epochs stand beside the base. Every search answers the same in the five fronts. A shape check bounds its engine work after 1,000 changed files over its work after none at 1.5, and another its work at 32 delta epochs over its work at 1, also at 1.5.

## PostgreSQL

The work inside the server is read from `pg_stat_statements`, which must be preloaded. The runner refuses to start without it and prints these two lines for `postgresql.conf`, after which the server is restarted:

```
shared_preload_libraries = 'pg_stat_statements'
pg_stat_statements.track = top
```

`track = top` is chosen over `all`: a nested statement's blocks are already counted in its top-level statement, so summing under `all` would count them twice, and the runner refuses any other setting. The harness creates the extension in the admin database itself. The counted pass reads `pg_stat_statements_info.dealloc` before and after each call; when it moved, a statement was evicted, the record carries `evicted`, and the gate skips that call's engine counts with a line. Raising `pg_stat_statements.max` above its default of 5,000 makes an eviction rarer.

## Commands

Each command is started from this work directory (the one that holds `bench/`), with the interpreter of the head under test, so the vfs it imports is that head's:

```bash
cd agents/2026-12-16-google-drive-scale-performance
H=<checkout>/.venv/bin/python
$H -m bench.runner build --engine both --scale small           # once per schema version
$H -m bench.runner run --engine postgres --scale small --fronts all --out results/<head>_postgres_small.json
$H -m bench.runner compare results/<below>_postgres_small.json results/<head>_postgres_small.json --strict-gate
$H -m bench.runner report results/*.json --out results.md
```

`build` took 41 to 42 s on SQLite and 148 to 409 s on PostgreSQL at scale `small` on a 4-core machine, the longer times on the heads that materialize rights; the schema-44 build of `6f672981` took 30 s on SQLite and 117 s on PostgreSQL. `run --fronts all` takes the times `results.md` prints per head and engine. `compare` exits 2 when the two files measured different things (another kernel commit, scale, engine or harness version), and 1 under `--strict-gate` when any count regressed past its rule or a shape check got worse than in the baseline, unless the red is accepted in `accepted.py`. A shape check already past its bound in the baseline, and no worse by more than 25%, is printed as `standing` and fails nothing; `run` prints the shape checks of its own file, which fail nothing, with one count line for the checks whose workloads the run left out or that errored, and one for those whose count the engine does not measure. A run stopped by SIGTERM or Ctrl-C drops its cloned database, its work directory and its proxy.

The harness's own checks:

```bash
uv run pytest agents/2026-12-16-google-drive-scale-performance/bench/tests -p no:cacheprovider -n 0
uv run ruff check agents/2026-12-16-google-drive-scale-performance/bench
uv run ruff format --check agents/2026-12-16-google-drive-scale-performance/bench
B=agents/2026-12-16-google-drive-scale-performance
uv run ty check --config "src.include=[\"$B/bench\"]" --config "environment.root=[\"src\", \"$B\"]" $B/bench
```

## The modules

One module per concern: `corpus.py` builds and clones snapshots; `shapes.py` builds the `/shapes` region; `workloads.py` lists the workloads of each front as data; `meter.py` runs the counted pass and the timed pass and holds the instruments and the fingerprint; `latency_proxy.py` is the proxy and its child-process lifecycle; `network.py` holds the profiles and the arithmetic; `gate.py` holds the rules and the shape checks; `accepted.py` the accepted reds; `ledger.py` the complexity ledger; `report.py` writes `results.md`; `runner.py` is the command line.

## What each count means

A workload is run once with every instrument attached (the counted pass) and separately on a storage with none attached (the timed pass). The counted pass is read when the verb returns (`counts`) and again once the storage's background work has settled; the difference is `background`. Work a background task does while the verb is still running lands in `counts`: the split is by time, not by origin, so a count that adds up is gated on the call's total, foreground plus background, and the two fields are kept apart for a person to read.

| Count | Engine | Meaning | Rule |
|---|---|---|---|
| `statements` | both | statements the storage's engine executed, with `BEGIN`, `COMMIT`, `ROLLBACK` and savepoints | any rise |
| `round_trips` | PostgreSQL | client flights during startup and authentication, then one per ReadyForQuery the server sends, read off the wire by the proxy | any rise |
| `connections` | PostgreSQL | connections opened through the proxy | any rise |
| `ramp_round_trips` | PostgreSQL | extra round trips TCP slow start adds to each flight from a cold window of 14,600 bytes | a rise of more than 1 |
| `bytes_sent`, `bytes_received` | both | PostgreSQL: bytes on the wire each way. SQLite: bytes of bound parameters, and of rows the driver buffered | 10% and 1,024 bytes |
| `largest_flight_sent`, `largest_flight_received` | PostgreSQL | the largest flight each way | 10% and 1,024 bytes |
| `blocks` | PostgreSQL | shared blocks hit plus read, summed over the call's statements | 25% and 200 blocks |
| `temp_blocks_written` | PostgreSQL | temporary blocks written: a sort or hash that spilled | any rise from zero |
| `wal_bytes` | PostgreSQL | write-ahead log written | 25% and 16,384 bytes |
| `statistics_statements` | SQLite | statements, within `statements` and the call's total, that vfs's planner-statistics task issued; a field of the record, not of `counts` | when the two records differ, every count that adds up is skipped with one line |
| `engine_rows`, `engine_calls` | PostgreSQL | rows and calls `pg_stat_statements` counted; informational | none |
| `vm_steps` | SQLite | virtual-machine steps, counted every 100 by a progress handler on each connection | 25% and 2,000 steps |
| `rows` | both | rows (or graph nodes) in the verb's answer | any change |
| `fingerprint` | both | SHA-256 of every row and field of the answer, sorted where the verb defines no order; wall-clock fields and generated identifiers left out by name | any change |
| `status` | both | `ok`, `slow` past the workload's deadline, or `error` | `ok` to anything else |

A shape check bounds the ratio of one count between workloads of one file that differ only in something the cost should not follow (`gate.SHAPES`): a wide directory against a narrow one, a hub against a star, a cluster of 2,000 nodes against one of 500, ten times the grants against the rung below, a search after the day's writes against the same search after none, a search beside 32 delta epochs against the same search beside one. Where a larger answer may cost more, the workloads are compared only when they returned the same number of rows, and are otherwise reported `not comparable`; a call past its deadline fails its check. `engine_work` is `blocks` on PostgreSQL and `vm_steps` on SQLite. The one clock is the hostile-token check, `(hostile 4 ÷ hostile 2) ÷ (control 4 ÷ control 2)` on the best of three timed calls, at most 1.5: linear work doubles when its input doubles, and the control's doubling cancels the machine.

## The network model, and what it leaves out

`network.py` turns the counted pass into time on four profiles: `same-zone` (0.5 ms, 10,000 Mbit/s), `cross-zone` (2 ms, 1,000 Mbit/s), `cross-region` (40 ms, 200 Mbit/s) and `internet` (80 ms, 50 Mbit/s), with two TLS round trips per connection. The time is `rtt × (round trips + ramp round trips + 2 × connections) + 8 × bytes ÷ Mbit/s ÷ 1,000` milliseconds. The figures are an assumption, typical of public clouds; no deployment was measured. The model assumes every call starts on a cold congestion window, as an idle pooled connection does after one retransmission timeout, and ignores packet loss, the receiver's window, server think time, and queueing behind other callers.

## Noise the rules do not absorb

Two builds of one corpus are two snapshots, and a search may cost differently on each: pgvector places each node of its HNSW graph at a level it draws at random with no seed, and the same index rebuilt over the same rows took one filtered nearest-neighbour query from 7,642 to 6,763 blocks, each value the same on every repeat. Heads of different schema versions always build their own snapshot. A result file records `snapshot_id`, a hash of the snapshot's manifest; when two compared files differ in it, `compare` and the report print one warning line and mark a blocks or steps regression of a search or grep workload as `different snapshot` instead of failing it. The build ends with `VACUUM (ANALYZE)`, so the planner's row counts and the visibility map no longer depend on when autovacuum last ran.

A driver that pipelines splits its flights by timing. Round trips are counted at ReadyForQuery and do not move, but the ramp and the largest flight follow flights: fifteen identical `executemany` calls of 5,000 rows counted 4 to 7 ramp round trips and a largest client flight of 151,297 to 282,533 bytes. The ramp rule allows a rise of 1, which does not cover that spread; a red ramp or largest flight on a batch write is read with it in mind.

On SQLite a write that crosses a size threshold asks vfs's background planner-statistics task for a pass, and crossings requested while a pass runs coalesce into one more pass, so how many passes a workload of several transactions triggers follows timing. A pass is 6 statements (its `BEGIN` executed and its begin event, two fingerprint reads, the listing, the `COMMIT`), and 7 with about 1.2 million steps when it analyzes a table. Measured at `1bc11eba` with each statement of the task printed: the refresh of two control files, after the hostile refreshes, ran three passes of 7, 6 and 6 statements, where the committed file of harness version 3 held two; the extra 7 statements and 1.2 million steps of the vector page in an earlier re-run match one pass that analyzed a table. Three earlier full runs that logged every transaction retry logged none, so a lock retry is not the cause. The meter counts the statements issued inside that task, read off vfs's `STATISTICS_NAME` on the current task within the SQLAlchemy hooks, as the record's `statistics_statements`, the call's total; `statements` keeps its meaning and includes them. When two records differ in it, `compare` prints one `skipped` line for the workload naming both values (`statistics passes differ: 13 against 19 statements`) and gates none of its counts that add up, engine and wire counts alike; `rows` and `fingerprint` are still gated, no rule is widened, and nothing is subtracted from any count. A record without the field reads as 0. On PostgreSQL vfs runs no such task, and the field is 0. Measured on harness version 4: of `1bc11eba`'s workloads only the two-file control refresh (13 or 19 statistics statements) and the full index rebuild (63) carry the field on SQLite, and two re-runs of `1bc11eba` on each engine, compared with `--strict-gate` against the committed files, exited 0 all four times; one SQLite re-run printed `statistics passes differ: 19 against 13 statements` for the control refresh, and no other count moved on either engine. A search that runs near its wall budget truncates its answer where the clock says: on `dev` the 10,000-grant traverse runs out of budget and returns one row, so its ladder pair reads `not comparable` there. A red on one of those workloads is read with that in mind; the rules were not widened to hide it.

## Not counted

- SQLite has no wire, so it has no round trips, connections or flights; its byte counts are estimates of bound parameters and buffered rows, and rows streamed through a server-side cursor are not counted.
- Rows written are counted on PostgreSQL only (`engine_rows` and `wal_bytes`); on SQLite the group-grant workload is read through `vm_steps` and statements.
- Memory is not counted: neither the rights cache's resident size nor the materialization queue.
- Contention between callers is not measured; the review's scripts under `reviews/repro/` measure it.
- On SQLite `dev` every vector search crashes on a chunk whose embedding has no norm (a Linux file chunk of punctuation only); the harness records those workloads as `error`, the head above fixes it, and the corpus is not edited around it.
