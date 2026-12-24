# The combined write and the lexical shape: spikes

Run from the checkout root with `uv run python <this directory>/<script>`. Scratch data goes to `/tmp/claude-0/s/006390282487/scratchpad/08/` (`SCRATCH` in `data.py`). Every Postgres script drops and creates the database `spike_08` on `localhost:15419`, so only one runs at a time. JSON lands in `results/`.

| Script | Answers | Result |
|---|---|---|
| `data.py` | derives 14,000 files and the edits once; run it first (about a minute, 400 MB) | scratch |
| `run_tier.py sqlite\|postgres [shape ...]` | one write and five kinds of search at 100 to 10,000 pending files | `tier-*.json` |
| `run_concurrency.py [shape ...]` | 1, 8 and 16 Postgres writers, with wait sampling | `concurrency-postgres.json` |
| `run_churn.py sqlite\|postgres [shape ...]` | ten whole rewrites of a file; the reclaim after a fold | `churn-*.json` |
| `run_edits.py sqlite\|postgres [shape ...]`, `run_edits.py derive` | small edits that keep unchanged chunks; the CPU of deriving again | `edits-*.json`, `derive.json` |
| `run_moves.py` | touching kept chunk rows under a vector index, Postgres | `moves.json` |
| `run_twice.py` | a kept chunk id scored twice when two segments hold it | `twice.json` |
| `micro.py`, `run_kernel.py` with `scan.rs` | reading blobs or searching them in the engine; a compiled scan | `micro.json`, `kernel.json` |
| `show.py`, `show_edits.py sqlite\|postgres` | print the results as tables | |

`shapes.py` holds the stored shapes and `kit.py` the databases, with the real tables built by `build_vfs_tables`. The corpus loader is study 02's and the Postgres helper study 03's. The corpus follows what is checked out beside the repository, so another machine gets near figures.

The figures for the `text` and `B` shapes in `tier-*.json` come from a later run than the rest, on the same machine.
