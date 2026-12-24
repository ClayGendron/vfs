# Lexical fresh-tier spikes

Run from the checkout root with `uv run python <this directory>/<script>`. `/tmp/claude-0/s/006390282487/scratchpad/04/` must exist (`SCRATCH` in `common.py`), and the Postgres runs need a database `spike_04` on `localhost:15419`. Every script writes its JSON to `raw/`.

| Script | Answers | Raw |
|---|---|---|
| `distribution.py` | chunks, tokens and distinct terms per chunk and per file | `distribution.json` |
| `storage.py sqlite\|postgres [shape ...]` | rows, bytes, WAL and query cost of each stored shape | `storage_*.json` |
| `churn.py sqlite\|postgres` | ten rewrites of one file, WAL after a checkpoint, chunk id to entry | `churn_*.json` |
| `ranking.py`, `ranking.py small` | each statistics rule against a full rebuild | `ranking.json`, `ranking_small.json` |
| `pruning.py` | round two when statistics move or a fresh tier joins, replayed | `pruning.json` |
| `round_two.py` | the shipped round two against every block, on a live mount | `round_two.json` |
| `ghosts.py` | a superseded body in a partial caller's statistics, and the statements of a search | `ghosts.json` |

`common.py` holds the corpus (every tracked text file of the sibling checkouts, each distinct body once, 256 KB at most), `shapes.py` the tables, `kit.py` the databases. The corpus follows what is checked out beside the repository, so another machine gets near figures, not equal ones.

Three limits of the recorded runs. Postgres shapes keyed by term or by body stop at 10,000 files. The SQLite `body` shape stops at 10,000: its run reached its time limit at 25,000, and its figures were read back from the run's log. `ranking.py small` was killed for memory at 20 times the base, so it holds 1 and 5 times.

The corpus commits: postgres 0035d01, sqlite 27b37bc, paradedb 1757e2b, tantivy 472077a, zoekt 5405482, pg_textsearch 794a198, pgvector 097668d, VectorChord-bm25 14fc2a3, sqlite-vec 04d28bd, and this repository at 71acdba8 when the first script ran. Its branch gained commits while the later ones ran, so file counts differ slightly between them. They were read as text only; no code was copied.
