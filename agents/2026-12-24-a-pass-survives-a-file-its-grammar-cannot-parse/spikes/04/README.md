# The worker spike behind study 02

These sources produced the figures [study 02](../../studies/02-a-worker-process-contains-every-fault-found-with-no-patch-and-costs-ten-milliseconds-a-death.md) marks EXECUTED. They are a spike and not a design to copy: the pool keeps a list of times that only the study needs, and the limits are arguments.

## The parts

- `worker.rs`, `crate.patch`: the worker's loop in the crate, its heap count and its read count, and the few lines that call it. `grammar-worker.rs` is the same loop as a program of its own.
- `pool.py`: the host's side. It starts the workers, sends one body a round trip, keeps the deadline and checks each answer.
- `build.sh CHECKOUT OUT`: copies the crates of CHECKOUT to OUT, adds the worker and builds `OUT/lib/_native.abi3.so`. About six minutes. Nothing in CHECKOUT is changed.
- `../01/hostile.py` holds the shapes the scripts share.

`LIB` below is `OUT/lib`. `CORPUS` is a list of `grammar<TAB>path` lines made by `../01/corpus.py`.

## Which command gives which figure

| Figure in the study | Command |
|---|---|
| The hostile set, its starts and its culprits (section 8) | `python3 hostile_set.py LIB`; about 90 seconds; Linux, for `prlimit` |
| Thirteen behaviours of the pool, by counts and an injected clock (sections 3 to 6) | `python3 faults.py LIB` |
| What fails when a guard is taken out (sections 3 to 6) | `python3 mutants.py LIB` |
| 40,104 and 1,225 ordinary files cut the same, and the slowest (sections 5 and 7) | `python3 ordinary.py LIB CORPUS` |
| The census with the read limit and without (section 5) | `python3 census.py LIB 524288 30 3 2048 32768 256000`, then with `0` for `524288` |
| The census at the chosen limits (section 8) | `python3 census.py LIB 524288 10 3 2048 32768 256000 2097152`; about ten minutes |
| Starts, a death, round trips, bytes, memory (section 7) | `python3 costs.py LIB CORPUS CHECKOUT OUT/tree/target/release/grammar-worker` |
| A rebuild over a hostile corpus in vfs (section 8) | `CHECKOUT/.venv/bin/python whole_pass.py LIB` |
| The references of 1,558 Markdown files and the imports of 1,553 Python files, equal; for [the spec](../../spec.md) | `python3 refs.py LIB CORPUS` |
| The slowest ordinary files with other processes on the cores; for the spec's deadline | `python3 loaded.py LIB CORPUS 0 4 8 16` |
| A file split again under an unchanged fingerprint leaves the index naming chunks that are gone; for the spec's plain stamp | in CHECKOUT, `PYTHONPATH=. .venv/bin/python restamp.py`, with its path |
| A write that waits for a split on SQLite (section 1) | `CHECKOUT/.venv/bin/python writer.py` |
| The first start of the shell's module (section 10) | `CHECKOUT/.venv/bin/python shell_compile.py` |

## What will differ

Counts repeat exactly. Times follow the load of a shared four-core machine. The order in which lanes take bodies differs from run to run, so with several lanes the number of starts has a range, which `faults.py` states. In the census of the shapes, YAML's run of `"- "` is the one body that dies of the scanner's fault; the overflows are in `hostile_set.py`.

A hostile body runs only in a worker, which ends itself past 256 MB of the parser's heap. The census and `ordinary.py` set no limit of the operating system beside it.
