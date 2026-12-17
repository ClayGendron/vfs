# `tree` and `search` on Postgres cost what they return before the store is analyzed

A draft, written on 2026-12-17 against `dev` at `29591618`. It is not reviewed, and nothing is built. It is work two code reviews of the scale performance changes found on the base as well as on the change, and left (`reviews/2026-12-17-code-review-grants-read-through-the-closure.md`, finding 6, and `reviews/2026-12-17-code-review-path-ordered-search.md`, finding 8, in the work directory `agents/2026-12-16-google-drive-scale-performance/` on the open branches `perf/arch-1-grant-materialization` at `1b55afef` and `perf/google-drive-scale-performance` at `8ec2fb58`).

## The outcome wanted

A `tree` or a `search` by a caller who sees part of the store reads a number of blocks in proportion to its answer on Postgres whether the planner's statistics are absent, fresh or stale, and whether the plan is custom or generic.

How it is seen: a plan test in the manner of the grants read's, on every supported Postgres version, with statistics absent, fresh and stale: no scan of `vfs_entries` or `vfs_chunks` whole, and a block count under a stated bound.

## Builds on

- [`search` on Postgres gives the same top ten before and after the store is analyzed](../2026-12-04-search-on-postgres-answers-the-same-before-and-after-the-store-is-analyzed/spec.md), a draft on `dev`, not built. That spec is about the answer changing; this one is about the cost. Both ask vfs to decide a path the planner now decides.
- The plan tests of the grants read through the closure, on the open branch above (`tests/storage/database/test_grants_read.py`): 36 plan runs across four versions, three table sizes and three states of statistics, with no scan of the grants whole. This spec extends that method to two verbs it did not cover.

## What the code does today

Each was executed by a review on Postgres 16 to 19.

- `tree` by a caller of 1,000 grants over 4,000 files, with no statistics gathered: 9,438,119 blocks on the grants-read head. On its base the same call ran past 90 seconds and was stopped. After `ANALYZE` the call is ordinary.
- A generic plan of `search` reads `vfs_entries` whole in its everyone leg, on the head and on the base.
- On a fresh rebuild before statistics are gathered, a `search` that returns 10 rows read about 37,000 blocks on the path-ordered search head, and about 1,000 after `ANALYZE`. No plan was read.
- vfs issues `ANALYZE` nowhere on the read path, and a new mount, a restored database, or a table that has grown a hundredfold since its last autoanalyze all present the planner with absent or stale statistics.

## The problem

A store is without statistics exactly when it matters to a new deployment: after first touch, after a bulk load, after a restore. The nightly batch writes 1,000,000 files, and autoanalyze runs on its own schedule. A `tree` that reads nine million blocks for 4,000 files there is a call that does not return, on a read verb. The grants read was made safe against this by writing the statement so that each read is driven by a key; these two verbs were not.

## Decisions

1. **The plans are read first.** A probe takes `EXPLAIN (ANALYZE, BUFFERS)` of `tree` and of each leg of `search` for a caller of 1, 250 and 1,000 grants, with statistics absent, fresh and stale, custom and generic, on Postgres 16 to 19, and names the node that reads a table whole. Reason: both findings are block counts; neither review read the `tree` plan or the fresh-rebuild `search` plan.
2. **The statement is rewritten so a key drives each read.** The grants read's remedy is the precedent: each range or point is a row that drives one keyed read, so the planner has no cheaper-looking whole-table plan to choose. No planner setting is added for it and no hint. Reason: a statement whose shape leaves one plan holds on the next server release; a setting holds until it does not.
3. **vfs gathers statistics where it has just changed a table's size by an order of magnitude.** After first touch, after a full index rebuild, and after a batch that multiplies a table's rows by ten or more, the table is analyzed in a transaction of its own, after the commit. Reason: it removes the commonest cause, and it costs one bounded statement per batch or per rebuild. See Choices to confirm.
4. **A generic plan is never served for a statement bound to a caller's rights.** The partial caller's reads already force a custom plan inside their transaction; the probe confirms whether the everyone leg of `search` runs outside that setting, and it is brought inside.

## Cost

Per batch and per corpus for decision 3: one `ANALYZE` of the tables written, sampled, which reads a bounded number of pages whatever the table's size. It takes a lock that leaves reads and writes running. Per verb call for decision 2: nothing added.

## Tests

Written first, each seen failing:

- The plan test of the outcome, for `tree` and for each leg of `search`, on the Postgres conformance legs.
- A counted test that a 10,000-file batch into an empty mount is followed by one `ANALYZE` of each table it wrote, and that a single-file write is followed by none.

## Scope

In: the `tree` statement, the `search` legs' statements on Postgres, the post-commit step of a batch and of a rebuild. Out: the approximate vector index and its answers, which is the spec named under Builds on; SQLite, whose planner was not found to do this.

## Not checked

- The plans themselves: which node reads the table whole in each case.
- Whether SQLite has a counterpart with `sqlite_stat1` absent.
- What `ANALYZE` costs at 10,000,000 entries and 100,000,000 chunks; its sample is bounded, but it was not run.
- Postgres 15.

## Choices to confirm

- **Whether vfs issues `ANALYZE` at all.** Taken: yes, after first touch, a rebuild and a tenfold batch (decision 3), since it is additive and removable. The other option is statements alone (decision 2) and a documentation line telling the host to analyze after a bulk load. Decision 2 is built either way: a statement that needs statistics to be safe is not safe.

## One line

A `tree` over 4,000 files read nine million blocks on a store with no statistics, and a `search` thirty-seven times its analyzed cost; read the plans, write the statements so a key drives each read, and analyze after a load.
