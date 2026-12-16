# The scale benchmark: it counts the wire and the work

The harness builds a corpus from a checkout of the Linux kernel tree, runs workloads against any checkout of vfs, writes one result file per head and engine, compares two result files by declared rules, and writes `results.md` from the result files. A count is the gate; a clock is printed beside it and never gates, with one declared exception (the hostile-token check, a ratio of two clocks of one run).

It is working material of this work directory. It is not part of `scripts/ci.sh`, and it is deleted with the directory once the work is released.

## The corpus

The corpus is any checkout of the Linux kernel tree, read and never copied into this repository. Its licence is GPL-2.0 with the Linux syscall note; the files become benchmark data only. The result files record the commit it stood at.

```bash
git clone --depth 1 https://github.com/torvalds/linux.git <dir>
```

Every directory comes from the command line or the environment, with no default: `--linux-dir` or `VFS_BENCH_LINUX_DIR`, `--snapshot-dir` or `VFS_BENCH_SNAPSHOT_DIR`, and `--pg-url` or `VFS_BENCH_PG_URL` (a PostgreSQL URL with a role that may create databases). A snapshot directory holds one SQLite file and one manifest per scale and schema version, and PostgreSQL holds one template database `vfs_bench_tpl_<scale>_s<schema>` per scale and schema version. Heads of different schema versions never share a snapshot: in the acceptance run `dev` and `1bc11eba` share schema 41, and `39e0e731` (42) and `fc2cb009` (43) each built their own.

Besides the kernel files, the corpus holds a `/shapes` region of the same size at every scale: a directory of 10,000 children and one of 100; a graph with a hub of 5,000 edges, a cluster of 500 nodes of 20 edges each, a chain 12 deep and a star of 10 edges; a ladder of callers holding 1, 8, 9, 32, 33, 100, 1,000 and 10,000 direct grants on files that never merge into fewer ranges; and a group of 20 members holding 1,000 grants through the group, one of whom owns 5 files spread through each of the two directories. Hostile and control files for the term interner and the pages of the wide vector write are made at run time.

## PostgreSQL

The work inside the server is read from `pg_stat_statements`, which must be preloaded. The runner refuses to start without it and prints these two lines for `postgresql.conf`, after which the server is restarted:

```
shared_preload_libraries = 'pg_stat_statements'
pg_stat_statements.track = top
```

`track = top` is chosen over `all`: a nested statement's blocks are already counted in its top-level statement, so summing under `all` would count them twice. The harness creates the extension in the admin database itself.

## Commands

Each command is started from this work directory (the one that holds `bench/`), with the interpreter of the head under test, so the vfs it imports is that head's:

```bash
cd agents/2026-12-16-google-drive-scale-performance
H=<checkout>/.venv/bin/python
$H -m bench.runner build --engine both --scale small           # once per schema version
$H -m bench.runner run --engine postgres --scale small --fronts all --out results/<head>_postgres_small.json
$H -m bench.runner compare results/<below>_postgres_small.json results/<head>_postgres_small.json --strict-gate
$H -m bench.runner report results/*.json --out results.md
$H -m bench.latency_proxy --upstream-port 5432 --delay-ms 20   # a person's proxy with a real delay; nothing uses it
```

`build` took 30 to 62 s on SQLite and 135 to 363 s on PostgreSQL at scale `small` on a 4-core machine, the longer times on the heads that materialize rights. `run --fronts all` takes the times `results.md` prints per head and engine. `compare` exits 2 when the two files measured different things (another kernel commit, scale, engine or harness version), and 1 under `--strict-gate` when any count regressed past its rule or any shape check of the current file failed, unless the red is accepted in `accepted.py`.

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
| `round_trips` | PostgreSQL | client flights that follow a server flight, read off the wire by the proxy | any rise |
| `connections` | PostgreSQL | connections opened through the proxy | any rise |
| `ramp_round_trips` | PostgreSQL | extra round trips TCP slow start adds to each flight from a cold window of 14,600 bytes | any rise |
| `bytes_sent`, `bytes_received` | both | PostgreSQL: bytes on the wire each way. SQLite: bytes of bound parameters, and of rows the driver buffered | 10% and 1,024 bytes |
| `largest_flight_sent`, `largest_flight_received` | PostgreSQL | the largest flight each way | 10% and 1,024 bytes |
| `blocks` | PostgreSQL | shared blocks hit plus read, summed over the call's statements | 25% and 200 blocks |
| `temp_blocks_written` | PostgreSQL | temporary blocks written: a sort or hash that spilled | any rise from zero |
| `wal_bytes` | PostgreSQL | write-ahead log written | 25% and 16,384 bytes |
| `engine_rows`, `engine_calls` | PostgreSQL | rows and calls `pg_stat_statements` counted; informational | none |
| `vm_steps` | SQLite | virtual-machine steps, counted every 100 by a progress handler on each connection | 25% and 2,000 steps |
| `rows` | both | rows (or graph nodes) in the verb's answer | any change |
| `fingerprint` | both | SHA-256 of every row and field of the answer, sorted where the verb defines no order; wall-clock fields and generated identifiers left out by name | any change |
| `status` | both | `ok`, `slow` past the workload's deadline, or `error` | `ok` to anything else |

A shape check needs no baseline: it bounds the ratio of one count between two workloads of one file that differ only in something the cost should not follow (`gate.SHAPES`). `engine_work` is `blocks` on PostgreSQL and `vm_steps` on SQLite; `best_ms` is the best of three timed calls.

## The network model, and what it leaves out

`network.py` turns the counted pass into time on four profiles: `same-zone` (0.5 ms, 10,000 Mbit/s), `cross-zone` (2 ms, 1,000 Mbit/s), `cross-region` (40 ms, 200 Mbit/s) and `internet` (80 ms, 50 Mbit/s), with two TLS round trips per connection. The time is `rtt × (round trips + ramp round trips + 2 × connections) + 8 × bytes ÷ Mbit/s ÷ 1,000` milliseconds. The figures are an assumption, typical of public clouds; no deployment was measured. The model assumes every call starts on a cold congestion window, as an idle pooled connection does after one retransmission timeout, and ignores packet loss, the receiver's window, server think time, and queueing behind other callers.

## Noise the rules do not absorb

Two complete runs of one head agree on every count of every read workload, on both engines. Write and maintenance workloads start a background planner-statistics pass whose amount depends on timing, so between two identical runs of `1bc11eba` on PostgreSQL the batch writes and the 200-file refresh each moved one round trip, the 4-file hostile refresh moved 28% of its blocks, and the vector page moved nine round trips. A search that runs near its wall budget truncates its answer where the clock says: the 10,000-grant lexical search on SQLite `dev` changed its statements and fingerprint between two runs. A red on one of those workloads is read with that in mind; the rules were not widened to hide it.

## Not counted

- SQLite has no wire, so it has no round trips, connections or flights; its byte counts are estimates of bound parameters and buffered rows, and rows streamed through a server-side cursor are not counted.
- Rows written are counted on PostgreSQL only (`engine_rows` and `wal_bytes`); on SQLite the group-grant workload is read through `vm_steps` and statements.
- Memory is not counted: neither the rights cache's resident size nor the materialization queue.
- Contention between callers is not measured; the review's scripts under `reviews/repro/` measure it.
- On SQLite `dev` every vector search crashes on a chunk whose embedding has no norm (a Linux file chunk of punctuation only); the harness records those workloads as `error`, the head above fixes it, and the corpus is not edited around it.
