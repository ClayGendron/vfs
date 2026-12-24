# The measured baseline: how to run it

Every command runs from this directory. The study that reads the results is [../../studies/02-baseline.md](../../studies/02-baseline.md).

- `corpus.py` holds the corpus every script reads: `corpus(count, seed=0)` yields `(path, text)`, the same files whatever the count. Run alone, it prints the size distribution. Other studies may import it; its interface is fixed.
- `meter.py` counts a call's statements, rows, text bytes, write-ahead log and seconds, split by maintenance phase.
- `gap.py <sqlite|postgres> <scratch directory> [base files]` builds a store, measures writes, refreshes and rebuilds, then asks for just-written files at each dirty count. It writes `gap-<engine>.json` after every step and takes 20 to 40 minutes on a shared machine. A fourth argument of any value makes a short run, which writes `gap-<engine>-short.json`; the study's round-trip counts for `executemany` come from one, since the kept full runs came before that counter. The kept SQLite run asked at 25,000 and 25,001 written files where the script now asks at 24,999 and 25,000. The Postgres run needs an empty database `spike_02` on `localhost:15419`.
- `kernels.py [files]` times the Rust kernels and measures the derived material. It writes `kernels.json` and `distributions.json`.
- `rowsize.py <scratch directory>` measures the disk bytes of one loose row on both engines. It writes `rowsize.json`.
- `budget_check.py` shows that a grep whose index side fills the shared budget never reads the files awaiting the index.
- `tables.py` prints the study's tables from the JSON files.

`distributions.json` is the file studies 03, 04 and 07 read: per measure, the count, p10, p50, p90, p99, maximum and mean.
