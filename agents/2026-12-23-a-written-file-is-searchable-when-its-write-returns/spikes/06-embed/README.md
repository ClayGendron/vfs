# Spikes of study 06: render, chunk and embed on the write

Run from the repository root. `<engine>` is `sqlite` or `postgres`. Postgres runs drop and make the database `spike_06` on `localhost:15419`, so run one at a time. SQLite files go to `SPIKE_SCRATCH` and are removed.

    uv run python agents/2026-12-23-a-written-file-is-searchable-when-its-write-returns/spikes/06-embed/<script> <engine>

| Script | Question |
|---|---|
| `s1_chunk_cpu.py` (no engine) | CPU of the split, the gates and link extraction |
| `s2_chunk_rows.py` | statements, WAL and time of a write with its chunk rows, with and without links |
| `s3_vector_insert.py`, optional dimension | cost of landing vectors, with and without the HNSW index |
| `s4_embed_placement.py` | embedding before the commit, after it, later, or through one shared filler |
| `s5_rewrites.py` | fifty edits of one file: ids, dead rows, embeddings asked for |
| `s6_render.py` (no engine) | render CPU, and what waits behind a render |
| `s7_latency.py`, optional `batch` | the latency table |
| `s8_who_fills.py` | whether refresh finds vectors a write left behind |
| `s9_providers.py` (no engine) | requests, tokens and local speed for 10,000 files |
| `s10_first_landings.py` | the deadlock in s4's first-landing order |
| `s11_twenty_writers.py` | s4's twenty-writer rows with that order corrected |

`common.py` holds the prototype, which patches the write door in its own process and edits nothing under `src/`. `samples.py` makes the documents. The corpus comes from `../02-baseline/corpus.py`. Raw output is in `results/`, by engine.

The Postgres row "after 200ms together=20" of s4 is spoiled by the prototype's deadlock. Use s11 for it.
