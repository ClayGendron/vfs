# The rights cache is bounded by what it weighs

A draft, written on 2026-12-17 against `dev` at `29591618`. It is not reviewed, and nothing is built. It is a finding of the code review of the scale performance changes (`reviews/2026-12-16-code-review.md`, first change, finding 8, and `reviews/2026-12-17-code-review-repair-of-the-first-change.md`, "Left as questions", in the work directory `agents/2026-12-16-google-drive-scale-performance/` on the open branch `perf/google-drive-scale-performance` at `8ec2fb58`), which recorded it and did not act on it.

## The outcome wanted

The number of callers whose resolved rights a mount remembers is known and stated for an ordinary caller and for a heavy one, the two bounds of the cache agree with each other, and a host can size the cache for its callers.

How it is seen: the docstring of the cache's byte budget states how many callers of 1,000 grants it holds, a counted test pins that figure, and the budget is a host setting.

## Terms

- **Rights cache.** Per mount, the resolved authority of each subject set seen, kept so a warm call does not resolve its rights again. It has two bounds: a number of entries and a number of bytes, the bytes counted by a function `weight`.
- **Cold resolution.** What a call pays when its caller is not in the cache: the statements that read the caller's groups, grants and postures.

## What the code does today

- On `dev` at `29591618` the cache holds at most 1,024 entries and 64 MiB (`src/vfs/storage/backends/database/rights.py:156-159`).
- The first scale performance change raises the entry bound to 16,384 and leaves the bytes at 64 MiB (`rights.py:204-207` on `perf/arch-1-grant-materialization` at `1b55afef`). Its docstring says the entry bound binds first for ordinary callers and the byte budget for heavy ones.
- Executed by the review (`reviews/repro/rights137/weigh_all.py`): the 64 MiB hold 22 to 48 callers of 1,000 grants. The review also found `weight` under-counts by about 1.23 times.
- The first call on a new connection on Postgres is 20 round trips after the grants read through the closure (`bench/accepted.py`, the reason of the `fresh_*` entries, on the same branch); a warm `stat` by a partial caller is 3 statements (`reviews/2026-12-17-code-review-repair-of-the-first-change.md`). How many of the 20 are the cold resolution and how many the connection's own was not separated.

## The problem

The reference deployment has 1,000 people and the agents acting for them, and the top 1% of identities issue 10 to 20% of the calls. If a heavy caller is one of 1,000 grants, the cache holds fewer than fifty of them, and the rest resolve cold on every call: more statements and more round trips on the calls that are most frequent. Raising the entry bound sixteenfold changed nothing for them, because the bytes fill first. How many callers are heavy is an assumption of the reference deployment, so the bound is a host's to set, and its default is to be reasoned and stated.

## Decisions

1. **The cache is measured before it is changed.** A probe resolves callers of 1, 10, 100, 1,000 and 10,000 grants, through groups and directly, and records for each what one entry weighs by `weight` and what it holds by a tracing allocator. It is run on the head of the grants read through the closure, where a Postgres caller of more than 8 pieces is no longer sent its grants: whether the resolved pieces are still held whole in the cache there decides the size of the problem. Reason: the 22 to 48 figure was measured before that change.
2. **`weight` counts what is held.** Where the probe confirms the under-count, `weight` is corrected, and a test holds it within 10% of the traced size at each rung.
3. **The byte budget is a host setting with a stated default.** The default is sized so that the callers of the reference deployment's peak are warm: the arithmetic is written in the docstring from the probe's figures. The entry bound stays as the guard for ordinary callers.
4. **What an entry holds is reduced only if the probe shows a caller's pieces are held more than once.** The docstring says rungs share pieces; the probe confirms or refutes it across callers who share groups. Sharing across callers of one group is a second step, specified only if the figures call for it.

## Cost

Per mount: the byte budget, a constant a host sets. Per verb call: nothing added; a warm call reads the cache as today.

## Tests

Written first, each seen failing:

- A counted test: with the default budget, N callers of 1,000 grants resolved in turn are all warm on a second pass, N being the docstring's figure; one more evicts the oldest. Counted by cold resolutions, never by time.
- The 10% test of decision 2.

## Scope

In: the cache's bounds, `weight`, one host setting, the docstrings. Out: the cold resolution's own statements; a cache shared between host processes.

## Not checked

- The cache's resident size; the review measured `weight` and the count of callers held, not the process.
- Whether the figure of 22 to 48 still holds after the grants read through the closure.
- How many heavy callers a real deployment has; the reference deployment's share of files under grants and its number of groups are assumptions.

## Choices to confirm

- **The default budget.** Taken: sized from the probe for the reference deployment's peak, and stated. The other option is to leave 64 MiB and only document what it holds. A larger default is additive and a host can lower it.

## One line

The rights cache holds 16,384 entries by count and fewer than fifty heavy callers by bytes; measure what an entry weighs after the closure read, correct the weight, and make the byte budget a stated host setting.
