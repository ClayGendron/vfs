# What makes the tests themselves cheaper: the scripts, the patches and their figures

Throwaway measurement for [study 02](../../studies/02-cheaper-tests-halve-the-postgres-legs-and-save-a-seventh-of-the-python-legs.md). Nothing here is part of the package. The raw recordings are not kept; the tables under `results/` are.

`$S` is this directory, and `$OUT` is a scratch directory outside the repository. `run.sh <name> <deadline> <pytest arguments>` runs pytest with the recorders and adds a line to `$OUT/runs.txt`. `NOCOST=1` leaves the ledger out. The trial plugins are found when `$S/trials` is copied to `$OUT/trials`. `every_nth.py` and `phase_recorder.py` are in `spikes/01`.

| Figure | Command | Result |
|---|---|---|
| Every run: wall, server and client processor, outcome | `run.sh` | `results/runs.txt` |
| Phases, fixtures, the thirty longest tests | `python tables.py $OUT/<run>/phases` | `results/tables-*.txt` |
| What the time is spent on; the buckets overlap | `run.sh <run>`, then `python ledger.py $OUT/<run>/ledger` | `results/ledger-*.txt` |
| Collector time, memory, live objects | `GCWATCH_DIR=<folder> NOCOST=1 run.sh <run> 2400 -n logical -p gcwatch` | `results/collector.txt` |
| Price of each way to make and drop a schema | `uv run --no-sync python pgmicro.py` | `results/postgres-prices.txt` |
| Round trip by address | `uv run --no-sync python roundtrip.py` | `results/postgres-prices.txt` |
| The start of a run with no bytecode | `cold_start.sh $OUT` | `results/cold-start.txt` |
| What one write and one read send | `uv run --no-sync python trace.py`, `onewrite.py` | in the study |
| The wait of each call beside a held writer | `uv run --no-sync python readwait.py`, or `-p who_waits` | in the study |
| Ten thousand tools added one by one | `uv run --no-sync python addtool.py` | in the study |
| One test many times | `REPEAT=400 pytest -n 12 -p repeat <test>` | in the study |

The patches under `patches/` stack in the order of their numbers over `cffd8588`: `for p in patches/*.patch; do git apply $p; done` at the root. Each keeps every test and every assertion.

| Patch | What it does |
|---|---|
| `1-batched-seeds.patch` | Seeds four test files' worlds by batch, and runs one file's cases once for its two tests |
| `2-heap-set-aside.patch` | Sets what collection made aside from the garbage collector, and makes a full pass ten times rarer |
| `3-schema-names-kept.patch` | Uses a dropped schema's name again, and makes and drops schemas on one kept connection |
| `4-tables-replayed.patch` | Compiles a family of tables once a process, then sends the recorded text |
| `5-statements-shared.patch` | One cache of compiled statements for every engine of a process |
| `6-start-wait-named.patch` | Two tests name the wait that the suite otherwise leaves unbounded |

Reading `runs.txt`:

- The machine was restarted twice, and one boot ran about 1.5 times as fast as another. Compare runs of one boot only. First boot: from `pg-base` to `sq-base-cov`. Second: `sq-patched-no5` to `pg-base2`. Third: `pg9-r1-base` onwards.
- Runs that end in 0.1 to 1.3 s with `rc=3` or `rc=4` failed to load a plugin. The first `pg9-c-replay` and the first `pg-all` are red from faults of the trial plugins, since repaired. `sq-patched` is red from faults of patch 4, since repaired.
- `sq-base` and `sq-patched` hold two failures of `TestWhereAnAttemptRuns` that the ledger causes. They pass without it.
- `pg9-j-all-settings` shows no server time, because the figure was read from the other container.
- The plugins `t_*.py` are the first form of patches 2 to 5. The `pg-patched` and `sq-patched` runs used an earlier form of patches 2 and 4.
