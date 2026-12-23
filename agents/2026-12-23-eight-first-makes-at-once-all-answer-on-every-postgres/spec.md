# Eight first makes at once all answer on every Postgres

A draft, written on 2026-12-23. It is not reviewed, and nothing is built. It records one failure seen once and what is known of it.

## What was seen

- EXECUTED by CI on pull request #148 at `561f69f5`, job `conformance (postgres 18)`, run 51329791630: `tests/storage/database/test_session_folder_purge.py::test_eight_first_makes_at_once_on_a_fresh_root_all_answer_and_seal_tmp_once[eight-folders-postgres]` failed on its first trial. Seven of the eight calls of `make_session_folder` answered their life. The fifth answered `vfs.conflict`, retryable, with the message `mkdir kept losing to concurrent changes: a posture changed while it ran`. The job's other 1,548 tests passed.
- The same commit passed the test on PostgreSQL 15, 16, 17 and 19. The same test passed on every Postgres leg of `dev` at `29591618` and `87160619`, and of the branches the commit joins, at `24a587ad` and `34f5bc35`.
- READ: the test arrived with #135. Its docstring says it guards a first make that loses the race to seal `/tmp` and answers the conflict it lost, which is the answer seen.
- READ: `with_retry` in `src/vfs/storage/backends/database/core.py` runs a bounded number of attempts with a random sleep that doubles, and a stale snapshot that outlives them is classified a retryable conflict.

## What is not known

- Whether the eight calls can exhaust the attempts by timing alone, or whether one path of the first make does not try again. No probe was run.
- How often it fails. One failure was seen; the job could not be run again from the session that saw it.
- Whether PostgreSQL 18 matters, or only the runner's speed on that leg.

## Choices to confirm

1. **Find the cause first.** Run the test alone some hundreds of times on a Postgres server under load, count the failures and the attempts each call used, and decide from that. This is the side taken.
2. Give the seal of `/tmp` more attempts than an ordinary write, since every first caller of a fresh root meets it at once.
3. Have the loser of the seal read the posture the winner stored and go on, with no attempt spent.

Until it is settled, a red `conformance (postgres N)` leg whose only failure is this test is run again.
