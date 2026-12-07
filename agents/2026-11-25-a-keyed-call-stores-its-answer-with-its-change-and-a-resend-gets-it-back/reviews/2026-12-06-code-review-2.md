# Code review of A keyed call stores its answer with its change, and a resend gets that answer back, second read

This is a second, narrow reading by one that did not write the change and was given no account of how it was revised. The contract is [the spec](../spec.md), with its fix-pass section, and [the first code review](2026-12-06-code-review.md), which ended "Does not land yet" on H1 (a concurrent resend applied its change twice on psycopg) and M1 (the engine cases ran on asyncpg alone). The whole change is `git diff 6854cb86..70e7955f -- src tests documentation`; the revision read here is `be0e1e08..70e7955f`, 3 commits, on branch `a-keyed-call-stores-its-answer-with-its-change-and-a-resend-gets-it-back`. The tree was clean at `70e7955f` before and after; every mutant was applied with the edit tool to a file copied to the scratchpad first, restored from that copy and compared byte for byte. The branch holds 86 commits `origin/dev` does not, and `origin/dev` holds none the branch does not (EXECUTED). What was run, against one Postgres 19 container with pgvector on host port 55434: an exactly-once harness of 9,600 trials (below); a probe of every statement whose result decides a branch, on SQLite, asyncpg and psycopg; the psycopg leg's 14 replay and in-doubt cases and the 26 `ReplayContract` cases there, all passed; the touched database, model, result and lint test files on SQLite, asyncpg and psycopg together, 608 passed; eleven mutants; `ruff check`, `ruff format --check` and `ty check` over the 28 changed files, all at zero. Not run: the whole suite, `scripts/ci.sh`, `scripts/docs.sh check`, Postgres 15 to 18. The method is one reading of the revision, each item of the brief in turn, each finding put through an attempt to refute it. EXECUTED means run; READ means the file cited was read; INFERRED means reasoned.

## Scope

- `1ab64a63 The replay cases run on psycopg as well as asyncpg, and a held send is released however a test ends`
- `4121ce8f A claim is proven by the row it returns, so a second send never runs its change again on psycopg`
- `70e7955f The stored-answer spec records the fix pass after its code review`
- `git diff --stat be0e1e08..70e7955f`: `replays.py` (+24 −11), `backend.py` (+9 −8), `failures.py` (+10 −1), `rights.py` (+3 −1), `tests/lint/allowlist.py` (two entries raised by one line each), `test_replays.py` (+225 −27), `replay_contract.py` (+17 −8), `server_schemas.py` (+6), `test_commits.py` (+4 −2), the spec (+15).
- Code the revision did not touch is not read again; the first review's lenses stand for it.

## Acceptance criteria against evidence

- The criteria the first review found met stay met: the touched test files passed on SQLite, asyncpg and psycopg (608 passed, EXECUTED), and the replay contract passed on psycopg (26 passed, EXECUTED).
- `test_two_sends_of_one_key_at_once_apply_once`, which the first review found NOT met on psycopg: met, EXECUTED, `[psycopg-first-commits]`, `[psycopg-first-fails]` and `[psycopg-expired-head]` pass. With `be0e1e08`'s `replays.py` written over the file, `[psycopg-first-commits]` fails and the other 13 psycopg cases pass (EXECUTED), so the leg goes red on H1.
- Exactly once on every driver, widened by the harness `once.py` in the session scratchpad's `keyed-cr2/` folder: met, EXECUTED, 0 trials of 9,600 landed other than once (below).

## Findings, most severe first

- **L1** (tests, minor) The Postgres claim double checks the setting's restore by its prefix only: `tests/storage/database/test_replays.py:1271`. A mutant that puts the prior `lock_timeout` back with `set_config('lock_timeout', :prior, false)`, at session scope, survives every replay test on both drivers (EXECUTED). It is equivalent today: the claim is its transaction's first statement, so the value read is never a transaction-local one, and writing it back session-wide changes nothing (INFERRED from `replays.py:337-352` and decision 7). Fix text: `assert restore == "SELECT set_config('lock_timeout', %(prior)s, true)" and session.parameters[3] == {"prior": "5s"}`, or the same with the Postgres dialect's bind spelling as compiled.
- **L2** (contract, minor) Decision 7 still says a claim that "touches no row" lost: `spec.md:73`. The code now decides by the rows `RETURNING request_id` gives back (`replays.py:326-335`, `:414-420`), and the fix-pass section says so, but the decision itself reads as the rowcount rule H1 removed. Fix text, in decision 7: "Each statement ends in `RETURNING request_id`; one that returns no row means another send of the same key got there first."
- **L3** (contract, minor) `_claimed`'s docstring names the wrong half of the driver difference: `replays.py:417-418` says psycopg reports -1 "for an insert whatever it did". With the `RETURNING` the claim now carries, psycopg reports 1 and 0 correctly and SQLite reports -1 for every one of these statements; without `RETURNING`, psycopg reports -1 (EXECUTED, `decides.py`). Fix text: "Counted from the rows returned, never a rowcount, which no driver reports alike here: SQLite gives -1 under `RETURNING`, psycopg -1 for an insert without it."

## Lenses

### Contract

Read: the revision's diff whole, the spec's fix-pass section against it, and decision 7. The claim, insert and renewal alike, ends in `RETURNING request_id` and `_claimed` counts rows (READ, `replays.py:326-335`, `:420`). `write` tests its pre-measure refusal with `is not None` and the later `_keyed` result is narrowed by an `assert` (READ, `backend.py:767-787`). `plain` has one home in `failures.py`, used by `replays.py`, `rights.py:1483` and `failures.py`'s own `_plain_text` (READ). The fix-pass section's account of each first-review finding matches the code: H1 fixed, M1 fixed (14 psycopg ids, the same 14 collected here), L1 fixed (below), L2 fixed (READ, EXECUTED). Its claims about the reclaim's rowcount hold (item 2 below). Ledger, clean: no behaviour of the first review's surface changed except the claim's reading and the write's refusal order; the documentation check is unchanged from the first review, and the revision needs no new docstring, page or term. Found: L2, L3.

### Scale

The revision adds no statement: the claim's `RETURNING` carries one 64-character key back, and the reclaim keeps its rowcount rather than return up to 5,000 keys a chunk (READ). Item 2, every statement whose result decides a branch, each run on SQLite, asyncpg and psycopg (EXECUTED, `decides.py`):

- The lookup `SELECT` (`replays.py:284-294`): reads rows returned; a head with its pages, a head with none, and no head read alike on all three.
- `SELECT current_setting('lock_timeout')` (`:340`): reads a scalar, Postgres only; decides nothing but the value put back.
- The claim `INSERT ... ON CONFLICT DO NOTHING RETURNING request_id` (`:326-330`): reads rows returned; won 1 and lost 0 on all three. Its rowcount beside it: SQLite -1 and -1, asyncpg 1 and 0, psycopg 1 and 0. Without `RETURNING`, the pre-fix form: SQLite 1 and 0, asyncpg 1 and 0, psycopg -1 and -1.
- The renewal `UPDATE ... RETURNING request_id` (`:335`): reads rows returned; matched 1 and unmatched 0 on all three; rowcount beside it SQLite -1 and -1, the two Postgres drivers 1 and 0.
- The real `claim()`: won answers `None` and lost raises `StaleSnapshot` on all three.
- The `55P03` branch (`:344-348`): reads the driver error's SQLSTATE through `sqlstate_attribute`; `test_a_second_send_waits_its_bound_then_answers_conflict` passes on asyncpg and psycopg (EXECUTED).
- The reclaim `DELETE` of heads and of unnamed pages (`:404`): reads rowcount; 3 and 4 over rows, 0 and 0 over none, on all three. SQLAlchemy reads an `UPDATE` or `DELETE` rowcount before it closes the cursor, which is why psycopg is right here and was wrong for the `INSERT` (EXECUTED; INFERRED for the reason). Were it -1, `while removed >= REPLAY_RECLAIM_ROWS` ends after one chunk a phase: the pass removes at most 5,000 heads and 5,000 pages and leaves the rest for the next pass; it never loops or deletes a live row. A mutant forcing -1 fails `test_the_retention_pass_removes_expired_answers_in_chunks` on SQLite, asyncpg and psycopg and `test_the_retention_pass_skips_a_head_a_renewal_holds` on both drivers (EXECUTED).

Ledger, clean: no decision of the change rests on a rowcount that differs between drivers. Not reached: Postgres 15 to 18.

### Tests

Item 4, the cases the revision added, each under a mutant (EXECUTED, restored from scratch copies):

- `test_a_claim_on_postgres_is_bounded_proven_by_its_row_and_puts_the_setting_back[insert]`, `[renewal]`: lost claim read as won (`touched < 0`) killed; the restore written session-wide survived (L1).
- `test_a_claim_on_postgres_that_waits_out_its_bound_answers_a_retryable_conflict`: a statement run after the `55P03` killed.
- `test_a_lookup_on_postgres_reads_at_the_profiles_isolation`: the lookup's pin dropped killed; the lookup read at the writer's options killed.
- `test_a_claim_that_answers_ends_the_call_with_its_answer` (the claim double on SQLite): the claim's answer dropped in `_mutate` killed (the body ran).
- `test_a_write_whose_key_is_refused_measures_nothing`: the walrus truthiness bug put back killed (the `assert` trips); the refusal moved after measurement killed (`measured == [1, 1, 1]`).
- `ReplayContract::test_a_storage_that_keeps_no_answers_refuses_a_key`, widened to every verb: `rmedge` dropping its key killed on SQLite.
- `DRIVER_LEGS`: `be0e1e08`'s claim fails `test_two_sends_of_one_key_at_once_apply_once[psycopg-first-commits]` (EXECUTED).

Each double asserts behaviour (the statement shape, the answer, the rows that decide), not only that a line ran. A `_claimed` that reads rowcount under the new `RETURNING` survives the harness on psycopg (EXECUTED, 40 trials, none landed twice), so it is an equivalent mutant on the two Postgres drivers; on SQLite it reads -1 and would take every lost claim as won, which `test_two_sends_of_one_key_at_once_apply_once[sqlite-*]` would catch (INFERRED from the probe's -1).

Item 6, the held-send release: an assertion made to fail on purpose while the first send was held at `replay:after-claim` and the second waited, in each case of `test_two_sends_of_one_key_at_once_apply_once` on all three legs, and while a 1,000-file keyed batch was held in `test_a_claim_holds_only_its_own_key` on both drivers: 11 failed in 19 seconds, the longest 3.9 seconds, no `test-hangs/` dump, no schema left on the server (EXECUTED). Under the first review's M14, `SKIP LOCKED` dropped, `test_the_retention_pass_skips_a_head_a_renewal_holds` now fails on its 30-second deadline in 34 seconds a driver, where it ran into pytest's 600 seconds (EXECUTED). The first review's L1 is closed.

Item 5, CI's psycopg leg: `.github/workflows/test-dialects.yml:62-68,116` runs a `driver: psycopg` row on Postgres 19 that sets only `VFS_TEST_POSTGRES_PSYCOPG_URL` and runs `pytest -m postgres_psycopg`; `tests/conftest.py:251-279` deselects a marked item only when its URL is unset (READ). `pytest --collect-only -m postgres_psycopg -q` with that variable selects 14 ids of `test_replays.py` and `test_commits.py`: the damaged answer, the unkept answer, the three two-sends cases, the bound, the other claim error, both lock-wait cases, the hit beside a held writer, the claim holding its own key, both retention cases and the in-doubt case; and the 26 `ReplayContract` cases of `test_conformance.py` (EXECUTED). All ran there and passed (EXECUTED).

Ledger, found: L1.

### Ownership

Layer map: `vfs.storage.backends.database.replays`, `backend`, `failures` and `rights` on rung 9; adds `vfs.storage.backends.database.failures` to rung 9 through `replays.py`, `backend.py` and `rights.py`, each within the rung; ladder unchanged.

Size: `src/vfs/storage/backends/database/backend.py` 1,664 to 1,665, `failures.py` 113 to 121, `replays.py` 705 to 707, `rights.py` 1,538 to 1,539; allowlist changed: `src/vfs/storage/backends/database/backend.py` raised from 1,664 to 1,665, `src/vfs/storage/backends/database/rights.py` raised from 1,538 to 1,539.

Each raise is one import line of `plain` (READ). `failures.py` is a fit home: it already held the same rule for a driver's code, and it sits beneath the three users without a new edge. Ledger, clean; `_plain_text`'s own `isinstance` before `plain` repeats `plain`'s, harmless.

### Adversarial

Item 1, exactly once on every driver, `once.py`: four handles on one mount (SQLite file or Postgres schema), each send on its own handle and pool; a random wait of up to 12 ms, seven times in ten, at `replay:before-writer`, `replay:before-claim`, `replay:after-claim`, `write:before-apply`, `transfer:post-snapshot`, `grants:before-write`, `mutate:before-commit` and `mutate:after-commit`, and up to 4 ms before each send. Four changes: an append, a create, a `move` and a `grant`; two and then four sends of one key at once; four variants: plain, the first send to reach its commit failing with `OSError` at `mutate:before-commit` (rolled back), the same with `StaleSnapshot` (rerun), and an expired head renewed (the clock set one second past a kept answer's expiry on every handle, the world put back so the change can land again). 100 trials of each, 3,200 an engine, 9,600 in all. Counted per trial: distinct answer ids gained in the page table (the change's committed transactions), heads gained, each caller's answer (fresh, replayed, or its error), the change in the world (tails in the file, the created file's version, the source and destination of the move, the grant rows), and a further send, which must be a replay. Result (EXECUTED): 0 trials of 9,600 landed other than once. On each engine: plain, 800 fresh and 1,600 replayed; rerun, 800 fresh and 1,600 replayed; renewed, 800 fresh and 1,600 replayed; rolled back, 800 fresh, 800 replayed and 800 answered `vfs.unavailable.in_doubt`, the failed sender. No caller was answered `conflict`; every further send was a replay. The harness reaches the race: run against `be0e1e08`'s `replays.py` on psycopg, 10 trials a case, the plain append landed twice in 10 of 10 trials at two sends and four times in 10 of 10 at four, the rerun append in 17 of 20, and a plain or rerun `move` answered its losers `vfs.not_found` in 38 of 40; the renewal cases were right there too, since the `UPDATE`'s rowcount is read eagerly (EXECUTED).

Item 3, a `Result` tested by truthiness, over `git diff a8861e6e..70e7955f -- src`, both changes: every `if`, walrus, `or` and `and` added was read. A `Result` or a value that can be one is tested with `is not None` (`base.py`'s six `replay_refusal` call sites, `_gate_params`'s callers, `replays.py:266`, `backend.py:767`, `:1650`) or `isinstance` (each verb's `_keyed`, `lookup`'s answer); `kept` and `reclaim` test `.success` by name; the remaining truthiness tests are on lists (`gate.targets`, `checks.subtrees`, `rows`), a dict (`op_execution_options`) and bools (READ). None can take the wrong branch. `assert not isinstance(keyed, Result)` at `backend.py:787` only narrows: `prepare` repeats `refusal` on the same key and authority, `keeps` rests on `hours` and the profile, both fixed at construction, and the router has already refused a non-`Authority` with `invalid` (READ, `replays.py:247-260`, `engine.py:220-222`, `params.py:671-673`). The other `assert` the changes add, `base.py`'s `authority is None or isinstance(authority, Authority)`, follows `param_violation`, which refuses any other type first (EXECUTED: a `str` authority answers `invalid`). Eleven write key paths (malformed, empty, non-`str`, anonymous, a storage keeping none, first send, resend, the system actor, keyed append and its resend, an invalid append) and a `str` authority through the router answered the same under `python -O` as without it, line for line (EXECUTED, `optimize.py`).

Item 7, what the revision broke or weakened: nothing found. The `RETURNING` forms run on SQLite, which the backend already requires for `writes.py`'s guarded writes; the `55P03` path still returns before `_claimed`'s count is read; a lost claim still raises before the setting is put back, and the rollback undoes the `SET LOCAL` (READ). Ledger, clean.

## Security

Method: `.claude/skills/security-audit/SKILL.md` in guidance mode, no run folder. Boundary the revision touches: two concurrent sends of one key against one change (business logic race, sink the claim). Blocks read in `ATTACK-CLASSES.md`: Business logic. Records: rejected, a double application by a concurrent resend on any of the three drivers, since the claim now decides by rows returned and 9,600 trials landed each change once (EXECUTED). The first review's other records stand; the revision touches no other boundary.

## Standards checks

- *Tests first*: reproduced for H1: `be0e1e08`'s `replays.py` written over the file fails `test_two_sends_of_one_key_at_once_apply_once[psycopg-first-commits]`, restored from the scratch copy, tree clean (EXECUTED).
- *The constitution*: unchanged from the first review; the revision changes how the claim is verified, not what is composed (READ).
- *The production posture*: both engines and both Postgres drivers served alike; no statement grows with the batch; no scale cap; no numpy (READ, EXECUTED).
- *The patterns standard*: the claim now follows `serialized.py`'s "rowcount where sane, RETURNING where modeled" on the `RETURNING` side, as `writes.py`'s directory insert does (READ).
- *Tooling*: `ruff check`, `ruff format --check` and `ty check` at zero over the 28 changed files (EXECUTED); the one `assert` added narrows only and `python -O` changes no behaviour (EXECUTED); imports at the top; no spec number in a comment or docstring (READ).

## Disposition

Awaits one line per finding, L1, L2 and L3; each is a Low and lands without a round.

## Verdict

Lands: H1 and M1 are closed, a concurrent resend lands its change exactly once on SQLite, asyncpg and psycopg in 9,600 trials, no decision rests on a driver's rowcount, the psycopg leg selects and passes every concurrency, lock-wait, retention and in-doubt case, and a held send no longer outlives a failed test; three Lows remain, each with its fix text.
