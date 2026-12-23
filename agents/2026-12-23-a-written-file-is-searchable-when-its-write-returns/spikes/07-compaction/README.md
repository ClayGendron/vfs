# Spikes for study 07: compaction and the batch threshold

Every script drives a real `DatabaseStorage` and vfs's own Rust builders. Run from `/home/user/vfs`. `sqlite` or `pg` names the engine.

1. Build the prototype kernel: `CARGO_TARGET_DIR=<scratch>/target2 cargo build --release --offline --manifest-path <this directory>/mergekit/Cargo.toml`. It uses the standard library only.
2. `common.py` holds the scratch directory, the kernel's path and the Postgres address (`spike_07`, created and dropped by each run). `corpus07.py` builds its text from sources already on the machine and caches it in the scratch directory.
3. Run a script: `uv run --no-sync python <this directory>/exp3_threshold.py sqlite`.

| Script | Question |
|---|---|
| `exp1_refresh.py <engine> N [--bodies-only]` | refresh: stream loose rows, or read bodies again |
| `exp2_live_segments.py <engine>` | query cost against K live segments and L loose files |
| `exp3_threshold.py <engine>` | one write of n files: loose rows or a segment |
| `exp4_rebuild.py <engine> N` | rebuild: extract again, or merge posting rows |
| `exp5_churn.py <engine>` | file growth and build time over repeated epochs, before and after a full vacuum |
| `exp6_forward.py <engine>` | one write of n files as one packed row a file and one a chunk |
| `exp7_block_choice.py sqlite` | where a search spends its time over many segments |
| `exp8_exhaustive.py` | the shipped block choice against reading every block |
| `sim_policy.py` | live segments over a reference day, by fold policy; a count, no database |

`tiers.py` holds the two write paths and `mergekit/` the prototype merge. `show.py <prefix>` prints a result from `raw/`. exp2 and exp7 need about 3 GB of scratch space on SQLite.
