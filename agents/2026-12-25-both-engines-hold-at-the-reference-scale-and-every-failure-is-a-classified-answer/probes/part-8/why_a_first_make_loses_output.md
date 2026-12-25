# Output of `why_a_first_make_loses.py 30`

Run on 2026-12-25 against `0b0dbfda`, on Postgres 16.16. A transaction is given four attempts at most.

## the tree as it is: 30 trials of 8 calls

- calls refused: 0 of 240
- most attempts one transaction of a call used, by calls: {1: 1, 2: 18, 3: 44, 4: 177}
- posture writes stamped in one trial, by trials: {3: 11, 4: 18, 5: 1}
- why an attempt ran again: {"the engine's 40001 at UPDATE vfs_meta SET": 762, 'a posture changed while it ran': 208}

## a seal that reads the posture under the admin lock: 30 trials of 8 calls

- calls refused: 0 of 240
- most attempts one transaction of a call used, by calls: {1: 19, 2: 39, 3: 75, 4: 107}
- posture writes stamped in one trial, by trials: {1: 30}
- why an attempt ran again: {"the engine's 40001 at UPDATE vfs_meta SET": 549, 'a posture changed while it ran': 36}

## a seal that reads the posture before the admin lock: 30 trials of 8 calls

- calls refused: 0 of 240
- most attempts one transaction of a call used, by calls: {1: 31, 2: 209}
- posture writes stamped in one trial, by trials: {1: 30}
- why an attempt ran again: {"the engine's 40001 at UPDATE vfs_meta SET": 150, 'a posture changed while it ran': 59}
