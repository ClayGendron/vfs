# Two batches that bump the same parent directories take the parents' row locks in path order, so they cannot deadlock on them

A draft, written on 2026-12-04 from a note the review of `agents/2026-11-21-concurrent-writes-on-postgres-outlive-their-retries/spec.md` recorded as not a finding of that spec (`reviews/2026-12-04-spec-review.md`, "Checked and found clean"). It was checked against the branch `concurrent-writes-on-postgres-outlive-their-retries` at `57d25f98`. It is not reviewed, nothing is measured, and nothing is built.

## The outcome wanted

On Postgres, two batches started together that each create files under the same set of existing parent directories, listed in different orders, both commit with no deadlock (`40P01`) and no retry.

## Builds on

- The write path's ordering rule, `_apply` in `src/vfs/storage/backends/database/writes.py:531-532`: every pass walks the staged rows in path order, "so two batches that touch the same rows take their locks in the same order and cannot deadlock".
- The set-based parent bump, `_bump_by_values` and `_bump_values_stmt` (`writes.py:1286-1321`): one guarded `UPDATE ... FROM (VALUES ...)` per chunk of `(entry_id, path)` pairs.
- `agents/2026-11-21-concurrent-writes-on-postgres-outlive-their-retries/spec.md`, which runs the file-write verbs at `READ COMMITTED` on Postgres, where a bump waits for a rival's row lock instead of failing at once.

## What the code does today

- The bump's row locks are taken in whatever order the planner joins the `VALUES` rows to the entry table, not in the order the pairs are listed, so the path-order rule does not reach it. READ.
- Two batches that each bump many of the same parents can therefore lock them in opposite orders and deadlock; the engine detects it after `deadlock_timeout` (1 s by default) and fails one side `40P01`, which `with_retry` restarts like `40001` (`dialects.py:328`). This holds at `REPEATABLE READ` and at `READ COMMITTED` alike. INFERRED, NOT MEASURED.
- Every create queued behind the deadlocked row pays the detection delay. At the reference deployment's nightly batch, 100 batches in six hours, the exposure is batches that share parents and run at once. NOT MEASURED.

## The problem

The ordering rule that keeps batches deadlock-free covers the inserts and the guarded updates but not the parent bump, which is the one statement every create issues against a shared row.

## Decisions

1. **Measure first.** A probe starts two and then eight batches of 10,000 creates spread over the same 1,000 existing directories, each batch listing them in a different order, on Postgres 19, and counts `40P01` losses through the retry spy probe 01 of the concurrent-writes spec uses. NOT RUN.
2. **If the probe counts any deadlock, the bump locks its parents in path order before it updates them.** The candidate is one `SELECT ... FOR NO KEY UPDATE` over the same pairs ordered by path, chunked by the same budget, ahead of the `VALUES` update; the alternative is ordering the join with a `MATERIALIZED` CTE whose rows carry an ordinal, which Postgres does not promise to honour. The choice is left to the probe.

## Choices to confirm

1. Whether an added locking read per bump chunk, about one statement per 10,000-file batch, is worth paying on every create to remove a deadlock the engine already detects and retries. Recommended: only if decision 1's probe counts deadlocks at the reference deployment's batch shape.

## One line

The parent bump locks rows in the `VALUES` join's order rather than path order, so two batches that bump many of the same directories can deadlock at either isolation; measure it, and lock in path order if it happens.
