# A first make answers while rivals seal the same root

A draft, written on 2026-12-25. It is not reviewed, and nothing is built. It serves no roadmap story; it records one failure of a test on the pull request that first ran the Postgres legs with four workers.

## The outcome wanted

A session folder's first make on a fresh root answers the life that stands, however many rival first makes run beside it and however slowly the server runs. It answers a conflict only where the storage's retry budget is spent on changes that are not the rivals' own sealing of the same root.

## Builds on

- Session folders, built on `dev`: `make_session_folder`, `_make_folder` and `_seal_tmp` in `src/vfs/storage/backends/database/backend.py`.
- The proof of a label against a posture change, built on `dev`: `watch_postures`, `hold_postures` and `open_relabel` in `src/vfs/storage/backends/database/labels.py`.
- The storage's retry, built on `dev`: four attempts from a base delay of 0.05 s, in `src/vfs/storage/backends/database/core.py`.
- It waits for nothing.

## Terms

- **Mint**: a write that makes rows and reads their labels from the posture rows.
- **Stamp**: the revision of the everyone row, which every posture write moves.
- **Seal**: setting everyone's posture at `/tmp` to `none`, which the first make of a session folder does when it finds no posture there.

## What the code does today

- A first make that finds no posture at `/tmp` writes nothing, then makes `/tmp` and sets the posture there, each in a transaction of its own, then makes its folder.
- Each rival that found no posture does the same. Each rival's `set_posture` opens a relabel, and so moves the stamp, whether or not the posture it writes is the one already there.
- A mint reads the stamp before its first read of the posture rows and again as its last statement. Where the two differ it raises a stale snapshot, and the storage retries it. After four attempts the verb answers a retryable conflict whose message is "mkdir kept losing to concurrent changes: a posture changed while it ran".
- With eight rivals there are up to eight posture writes. A mint whose four attempts each span one of them answers the conflict.

## The facts

- EXECUTED by CI, twice in one run of six legs: on pull request 152, run 51712978454, job 159862187174, `conformance (postgres 19)`, commit `9abdd5ea`, `test_eight_first_makes_at_once_on_a_fresh_root_all_answer_and_seal_tmp_once[eight-folders-postgres]` failed at `tests/storage/database/test_session_folder_purge.py:482` on its first trial. The first of eight answers was the conflict above; the other seven were their lives. The leg ran four test workers against one server, 1,738 tests passed, and the step took 438 s.
- EXECUTED by CI: on the same commit, job 159862187150, `conformance (postgres 15)`, failed the same test with the same answer at the same index on its third trial; 1,738 tests passed and the step took 645 s. No other test failed on either leg.
- EXECUTED by CI: on the same commit the legs for Postgres 16, 17 and 18 and the psycopg leg passed with four workers.
- READ: each engine-leg test has a schema of its own (`tests/support/server_schemas.py`), so no other test wrote a posture row this test reads.
- READ: `set_posture_rows` reaches `open_relabel` on every call that is not refused (`src/vfs/storage/backends/database/rights.py:1803`); no branch returns early for a posture that already stands.
- INFERRED: the conflict came from the rivals' own seals. Four workers load the server, each seal's relabel takes longer, and a mint's attempts then overlap more of them. This was not reproduced: no Postgres server ran on the development machine.
- EXECUTED by [the code review of stage 1](../2026-12-25-a-pull-requests-tests-finish-in-five-minutes/reviews/2026-12-25-code-review-stage-1.md), finding H1: the same test failed once in the 44 earlier failed `Dialect tests` jobs whose failures could be read, from 2026-12-10 to 2026-12-24. Those legs ran one worker, `-n 0`. The weakness is therefore older than the four workers, which make it common.

## Choices this leaves

- **Whether a seal that changes nothing moves the stamp.** A `set_posture` that finds its posture standing could return without opening a relabel, read under the lock a posture write already takes. Rivals would then move the stamp once, and a mint would lose at most one attempt to them. It changes what `set_posture` does for every caller, and the label proof must still hold for it.
- **Whether a first make seals at all once a rival has.** `_seal_tmp` could read the posture again after its `mkdir` and skip its own write. It narrows the window and does not close it.
- **Whether the first make retries its own make.** A make that lost to a posture change, on a root it has just seen sealed, could be tried again by `make_session_folder`. It is the smallest change and leaves the stamp moving.
- **Whether the home's seal has the same shape.** `_seal_home` follows the same steps for `/home`.

## Tests

- A test that counts the stamp's moves across eight rival first makes on a fresh root, on every server leg: one move, by count and no clock.
- A test that holds a mint between its watch and its hold while rivals seal, by a seam, and asserts the life it answers.
- The test that failed, unchanged.

## Not checked

- The cause was read and not reproduced.
- The rate of the failure. It is one in 44 failed jobs with one worker, where the green runs were not counted, and two legs of six in the one run with four.
- Whether a relabel of an unchanged posture has a caller that needs the stamp to move.

## One line

Eight rival first makes each seal the root, each seal shakes every mint, and on a loaded server one make ran out of attempts and answered a conflict.
