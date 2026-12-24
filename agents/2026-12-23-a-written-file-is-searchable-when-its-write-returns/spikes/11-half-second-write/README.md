# The half-second write: spikes

Run from the checkout root with `uv run python <this directory>/<script>`. Scratch data goes to `/tmp/claude-0/s/006390282487/scratchpad/11/`. Every Postgres script drops and creates the database `spike_11` on `localhost:15419`, so only one runs at a time. JSON lands in `results/`. Nothing under `src/` is edited: `kit.py` wraps the live tree in its own process.

| Script | Answers | Result |
|---|---|---|
| `s1_where_time_goes.py sqlite\|postgres [round trip, ms] [case]` | one write by verb, size and phase, today and with its index rows | `timing/s1_*.json` |
| `s2_fusion_rules.py golden\|corpus` | where a file ranks while its vectors are pending, under each rule | `s2_*.json` |
| `s3_mechanisms.py` | seven mechanisms replayed in virtual time over provider laws, an outage and a refusal | `s3_mechanisms.json` |
| `s4_prototype.py sqlite\|postgres load` | eight writers and four readers on the real tree, with the settler | `s4_load_*.json` |
| `s4_prototype.py sqlite\|postgres races` | ten edits, a rewrite race, a close in an outage, a killed process | `s4_races_*.json` |
| `s5_binaries_and_table.py render` | render time by size, on a thread and in a process | `s5_render.json` |
| `s5_binaries_and_table.py sqlite\|postgres` | the caller's table | `s5_table_*.json` |
| `s6_who_blocks.py sqlite\|postgres` | the same writers alone and beside searches | `s6_*.json` |
| `s7_sqlite_tail.py sqlite\|postgres` | which phase holds a slow write in the load mix | `s7_*.json` |

`kit.py` holds the databases, the write with its index rows, the settle steps and the slow provider. `settler.py` is the prototype owner. `wire.py` is a delaying proxy. The scripts borrow `common.py` and `samples.py` from `06-embed` and `corpus.py` and `meter.py` from `02-baseline`.

`results/busy/` holds the first runs of `s1` and `s4 load`, taken while other work held the machine at a load of 3 to 9 on four cores. The other files were taken later on a quieter machine. `s1` writes to `results/`; its files were moved to `results/timing/` to keep the directory short. The provider's request times are assumed, not measured.
