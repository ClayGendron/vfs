# A caller with whole read rights on Postgres is never served a generic plan

A draft, written on 2026-12-18 against the rebuilt traversal change at `fced7269`. It is not reviewed, and nothing is built. It is finding 1 of [the code review of that change](../2026-12-16-google-drive-scale-performance/reviews/2026-12-18-code-review-rebuilt-traversal.md), which recorded it and did not act on it. The change under review did not cause the fault and did not move it: its base gives the same figures. `dev` at `29591618` forces a custom plan for no caller, so by reading it is open to the same fault for every caller; it was not measured there.

## The outcome wanted

A read on Postgres costs the same on the sixth call of a connection as on the first, for every caller. The planner settings that hold this for a caller with grants hold it for the system actor and for a caller who may read everything.

How it is seen: the same one-hop traversal from a much-linked node, run eight times on one connection by the system actor, reads the same number of blocks each time, counted from `pg_stat_statements` and asserted by a test.

## Terms

- **Custom plan**: a plan Postgres makes for one execution, with the bound values known.
- **Generic plan**: a plan Postgres makes once for a prepared statement, with the bound values unknown, and reuses. After five executions of a prepared statement Postgres switches to it when its estimated cost is no higher than the average of the custom plans.
- **Whole read rights**: the system actor, or a caller holding read at `/`. No visibility predicate is added to such a caller's statements.

## What the code does today

READ at `fced7269`; the last bullet says what `dev` held at `29591618`.

- `dialects.py:575`: the Postgres profile declares `range_settings`, one statement that sets `jit` off and `plan_cache_mode` to `force_custom_plan` for the transaction.
- `rights.py`: `Visibility.prepare` issues the profile's `range_settings` in the session's transaction.
- `backend.py`, in the read path's `run`: `if resolution.at("read").whole and not stamps: return await build(session, None)`. A caller with whole read rights returns before a view is made, so `prepare` is never called and neither setting is issued.
- The docstring of `range_settings` (`dialects.py:241-249`) gives the reason for the settings as the range join of a partial caller. It names no other statement.
- On `dev` at `29591618` the profile's `range_settings` is `SET LOCAL jit = off` alone. `plan_cache_mode` is set nowhere under `src/`; the change that forces the custom plan is the first of the stack the reviewed change stands on.

EXECUTED on Postgres 16, the review's store ([generic.py](../2026-12-16-google-drive-scale-performance/reviews/repro/rev139c/generic.py), [generic.txt](../2026-12-16-google-drive-scale-performance/reviews/repro/rev139c/generic.txt)), blocks read per call on one connection, in call order:

| Sequence | Caller | Calls 1 to 5 | Call 6 | Calls 7 and 8 |
|---|---|---|---|---|
| eight `outbound` hops from the hub | system actor | 7,668 then 7,655 | 401,575 | 401,575 |
| eight `outbound` hops from the hub | caller with 250 grants | 7,685 then 7,662 | 7,662 | 7,662 |
| six hops from a leaf, then two from the hub | system actor | 19 then 6 | 6 | 7,655 |

The base of the change under review gives the same figures. The sixth call of the system actor reads 52 times the blocks of the fifth. The caller with grants is held at the custom plan by the setting and does not move.

## The problem

The system actor runs the index passes and the batches, and a caller holding read at `/` is the plain case of a small deployment. Both keep connections open through a pool, so the sixth execution of a statement on a connection is the ordinary case, not a rare one. A statement whose generic plan is worse than its custom plans then costs many times more on every later call, on that connection only, which makes the fault look like noise. One statement is measured above; no other statement has been measured, and every read verb of a whole-rights caller takes the same path.

## Decisions

1. **The statements at risk are listed before a mechanism is chosen.** Each read verb is run eight times on one connection by the system actor, on a store with statistics and on one without, and the blocks of each call are recorded. Reason: one statement is known; a mechanism sized to one statement and a mechanism sized to every read differ.
2. **The setting is issued where the caller's kind does not decide it.** Two places are open and the choice is under Choices to confirm: in the transaction of every read, whole rights or not; or once per connection, when the pool opens it.
3. **The docstring of `range_settings` states what the settings now cover.** If they cover every read, the field's name changes with it.

## Tests

Written first, each seen failing:

- A counted test on every Postgres leg: one `outbound` hop from a node with many edges, eight times on one connection by the system actor, reads on call eight no more blocks than on call two. The count comes from `pg_stat_statements` or from `EXPLAIN (ANALYZE, BUFFERS)`, never from a clock.
- The same for each statement decision 1 finds at risk.
- A counted test that a whole-rights read sends no more round trips than today, if the per-connection choice is taken, or exactly one more, if the per-transaction choice is taken.

## Scope

In: where the Postgres planner settings are issued, the profile field and its docstring, the tests above. Out: SQLite, which has no generic plan; the statements themselves; the server-side statement cache of the driver.

## Not checked

- Why the generic plan of the hub hop is worse: the plan was not read. The custom plans were read in the review and use the edge index.
- Postgres 15, 17, 18 and 19. The measurement is on 16 only.
- Whether JIT costs a whole-rights caller anything. The setting turns it off for partial callers because of a misestimate in the range join, which a whole-rights caller's statements do not contain.
- A transaction pooler in front of Postgres. A per-connection setting is not safe behind one: finding 3 of [the first review of the stack](../2026-12-16-google-drive-scale-performance/reviews/2026-12-16-code-review.md) measured such settings reaching other clients through a pooler. Whether vfs serves a pooler or refuses one is not decided.

## Choices to confirm

- **Per transaction or per connection.** Per transaction is the mechanism that exists: one more round trip on each whole-rights read, about 150,000 a day at the reference deployment, and it is safe behind a transaction pooler. Per connection costs nothing per call and is wrong behind a transaction pooler unless vfs refuses to run behind one. Recommended: per transaction, sent in the same round trip as the first statement where the driver allows it, and measured before it is taken.
- **Whether `jit` is turned off for a whole-rights caller too.** Recommended: leave it as the server has it until a measurement shows a cost.

## One line

The planner setting that keeps a partial caller's reads on a custom plan is never issued for the system actor or a caller who may read everything, and one measured statement reads 52 times the blocks from its sixth call on.
