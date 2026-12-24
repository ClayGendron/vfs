# Spike 05: the state machine and its interleavings

The study is `studies/05-concurrency-and-state.md`. Every command runs from the checkout's root, with `S` set to this directory. No file imports vfs except `costs.py`, which reads the entries table's shape from `vfs.models.rows`.

| Command | What it does | Took |
|---|---|---|
| `uv run python $S/explore.py mutants` | turns each rule of the design off, one at a time, and prints the shortest counterexample of each | 5 s |
| `uv run python $S/explore.py exhaustive [words]` | every interleaving of the small configurations, a kill at any step in two of them | about 11 min |
| `uv run python $S/explore.py random 300000 [seed]` | seeded random schedules of 6 to 16 calls on 1 to 3 files | about 10 min |
| `uv run python $S/hazards_pg.py` | seven dangerous interleavings staged on Postgres with two or three connections | 2 s |
| `uv run python $S/stress.py postgres 6000 5` | the protocol in SQL, eight threads, every reader checks the invariant; five seeds | about 2 min |
| `uv run python $S/stress.py sqlite 6000 5` | the same on SQLite in WAL mode | 20 s |
| `uv run python $S/stress.py sqlite 1500 3 unguarded` | the mutant whose flip has no guard; it must print VIOLATED | 3 s |
| `uv run python $S/costs.py` | what each lock is held over, in rows and WAL bytes, and the BM25 bound under another mean length | 1 min |

The Postgres scripts need the database `spike_05` on `localhost:15419`: `CREATE DATABASE spike_05`, and `DROP DATABASE spike_05` after.

`model.py` holds the state and the steps. One step is one transaction, or one statement of a read-committed reader. The study's section 9 says which step is which statement.
