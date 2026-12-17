# Spikes for reading a caller's grants through the principal closure

The scripts and SQL here are the ones run on 2026-12-17 to decide [`../specs/grants-read-through-the-closure.md`](../specs/grants-read-through-the-closure.md). They are kept as run, so a count in the spec can be reproduced or challenged. One statement was corrected after the counts were taken: the enumerate legs of `postgres/q2_enumerate.py`, `postgres/q7_vector.py` and `fuzz_against_resolver.py` read each unnested range by its kind, in two legs, and lost rows where a multirange had merged two ranges that touch; each now reads every range in one leg, as the built statement does, and the counts quoted from them were measured on the two legs. They are not tests and no gate runs them.

## What they measure

Every statement is ranked by work, never by seconds. On Postgres the count is blocks touched (shared hit plus read) from `EXPLAIN (ANALYZE, BUFFERS)`, with temporary blocks, the plan's node list, and the bytes of the bound values. On SQLite the count is virtual-machine steps from a progress handler that fires every ten steps, with the text of `EXPLAIN QUERY PLAN`. A time is printed beside some rows as context only.

## The corpora

Both are synthetic and are written into the real tables of schema 42 as the branch head creates them (`mkschema.py`).

- Postgres 16.16, database `rd138_scale`, seeded by `postgres/support/pg_seed.sql`: 1,183,564 entries (1,000,000 org files at depth 5, 2,500 private homes of 40 files, 50,000 public files), one lexical document per file, and 1,037,208 grants over 2,511 principals. `postgres/support/q7_seed_chunks.sql` adds 160,000 chunks with 16-dimension vectors.
- SQLite 3.53.1, seeded by `sqlite/sqlite_seed.py` at about a fifth of that: 326,764 entries and 237,208 grants over 911 principals. One copy has no `sqlite_stat1`; a second copy is the same file after `ANALYZE`.

The callers are the same on both: `c1` to `c10000` hold 1 to 10,000 direct grants; `m{G}_{N}` holds N grants spread over G groups, G from 1 to 200; `nest` holds grants that nest within itself and across its group; `u0010` to `u0012` hold 50, 250 and 1,000 shares inside other callers' homes; 2,000 unrelated principals hold the rest.

## The scripts

| Script | Question it answers |
|---|---|
| `postgres/q1_filter.py` | Filter direction: a probe through the closure per candidate. Rejected. |
| `postgres/q1b_filter_set.py`, `postgres/q1c_filter_vs_base.py` | Filter direction: the caller's set built once as JSON and probed with each candidate's ancestors, against the base's bound pieces. Rejected for its work per candidate. |
| `postgres/q1d_filter_multirange.py`, `postgres/rshape.py` | Filter direction: the caller's grants as one multirange built once per statement. Chosen. |
| `postgres/q2_enumerate.py` | Enumerate direction: entries read from the multirange's ranges, against the base's bound ranges. |
| `postgres/q3_listing.py` | Listing: per-child probes against a first sources-driven statement. Superseded by the next three. |
| `postgres/q3b_listing_one_statement.py` | Listing: one statement that reads the directory and settles the roads of its hidden directories. Chosen. |
| `postgres/q3c_listing_probe_then_branch.py`, `postgres/q3d_listing_read_that_stops.py` | Listing: a second arm for directories whose children are mostly hidden, and two ways to stop reading such a directory early. Measured and not chosen. |
| `postgres/q4_q8_principals_and_index.py`, `postgres/q8b_scattered_heap.py` | The closure joined in SQL against a bound list of principal ids; the grants key with and without `level` carried in it; the cost of a 10,000-grant batch. |
| `postgres/q7_vector.py` | Ranked search's vector leg as one statement through the closure. |
| `postgres/q10_plan_robustness.py` | Each chosen statement with fresh statistics, with none, and with statistics that say every table holds ten rows; under a custom and a generic plan. Its `fenced` rows hold the everyone leg behind a fence per level, a variant measured and not chosen. |
| `postgres/support/` | The seeds, and three probes used while diagnosing: `prof.sql` (where the multirange aggregate spends its time), `skip.sql` (the walk step's plan), `explain_none.py` (a plan with no statistics, not executed). |
| `sqlite/sqlite_spikes.py` | The filter, enumerate and listing statements SQLite can plan one way, each on both copies of the database. |
| `sqlite/sqlite_refine.py` | One probe site against two for the filter; the visible set with and without the collapse of nested grants. |
| `fuzz_against_resolver.py` | The chosen statements of both engines against the shipped pure resolver on random small worlds: 1,000 worlds and 15,782 checks over two seeds, no difference. |
| `baseline_counts.py` | The base's and the stored-rows head's benchmark counts side by side, read from `../results/`. |

## Running one

A spike runs from the repository root with the package's environment and the spike directories on the import path. `RD138_DSN` and `RD138_SERVER` override the server the Postgres scripts use.

```bash
S=agents/2026-12-16-google-drive-scale-performance/spikes
export PYTHONPATH=$S:$S/postgres:$S/postgres/support:$S/sqlite
uv run --no-sync python $S/mkschema.py rd138_scale            # then psql -f $S/postgres/support/pg_seed.sql
uv run --no-sync python $S/postgres/q1d_filter_multirange.py
uv run --no-sync python $S/sqlite/sqlite_spikes.py plain.db analysed.db filter
uv run --no-sync python $S/fuzz_against_resolver.py 400 138
```

The Postgres statements need one type the schema does not hold yet: `CREATE TYPE vfs_path_range AS RANGE (subtype = text, collation = "C")`.

## What the spikes got wrong first

Four mistakes were made and corrected while measuring, and each is a test the build needs.

- A row-value upper bound inside an index read is not a stop for the index. A walk step that found nothing read on to the end of its level: 507 blocks for five empty steps. The step now takes the first live row after its position and tests it against the directory's end itself.
- `owner_id = caller` is null for an entry with no owner, so `NOT shown` was null and hidden directories went uncounted. The comparison is `IS NOT DISTINCT FROM`.
- The root needs its own bounds in three places: its subtree is `('/', '0')`, not `('//', '/0')`; a scope's upper bound is `'0'`, not `'/0'`; and SQLite's ancestor walk never yields `/` itself. The random worlds found all three.
- An aggregate fed unsorted ranges sorts them with the range comparison: 157 ms for 20,000 ranges, 16.6 ms when the input is ordered by lower bound.

## Reading the block counts

`postgres/support/q7_seed_chunks.sql` marks 160,000 entries as chunked, which rewrites those rows and takes the entries out of path order on the heap. Before it runs, 1,000 candidates in path order cost 29 blocks; after it, 1,032. The filter counts recorded before the chunk seed (35 against 29, 524 against 518) and after it (1,038 against 1,032, 10,581 against 10,575) differ by that constant and by nothing else: what the rights term adds is the same 6 blocks. `q1d_filter_multirange.py` keeps the unsorted aggregate it was first written with, so its times for the multirange alone are the unsorted ones; `rshape.py` holds the sorted form every later script uses.
