# Output of `what_a_grant_waits_for_beside_a_held_delete.py`

Run on 2026-12-25 against `0b0dbfda`, on Postgres 16.16.


## 1. Today, the mount lock

| Call beside the held delete of 200 files under /bulk/a | While held | Its answer in the end |
|---|---|---|
| the posture change at /bulk | returned | ok |
| a grant at /other | returned | ok |
| a posture change at /other | returned | ok |
| a write to /bulk/b/1.txt | returned | ok |

- the held delete: success=True, attempts 1
- the posture row at /bulk while the delete was held: ['read']
- labels under /bulk in the end: {2: 223}; relabels pending: 0

## 2. The locks of this part, and today's relabel step

| Call beside the held delete of 200 files under /bulk/a | While held | Its answer in the end |
|---|---|---|
| the posture change at /bulk | waits | ok |
| a grant at /other | waits | ok |
| a posture change at /other | waits | ok |
| a write to /bulk/b/1.txt | returned | ok |

- the held delete: success=True, attempts 2
- the posture row at /bulk while the delete was held: ['read']
- labels under /bulk in the end: {2: 223}; relabels pending: 0

## 3. The locks of this part, and a relabel step that waits for its rows before it takes the lock on rights

| Call beside the held delete of 200 files under /bulk/a | While held | Its answer in the end |
|---|---|---|
| the posture change at /bulk | waits | ok |
| a grant at /other | returned | ok |
| a posture change at /other | waits | ok |
| a write to /bulk/b/1.txt | returned | ok |

- the held delete: success=True, attempts 1
- the posture row at /bulk while the delete was held: ['read']
- labels under /bulk in the end: {2: 223}; relabels pending: 0
- {'steps begun': 8, 'rows held by the locking reads': 229, 'locking reads': 10}
