# Every whole call as one statement, and every page, against the rows the rights admit

The output of [every_whole_call_against_the_rights.py](every_whole_call_against_the_rights.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16. A third of the calls have no limit, and each of those is one statement for each stream. In all 3,177 calls were compared and none differs.

| engine | world | statistics | rights | shape | visible rows | pages compared | pages that differ |
|---|---|---|---|---|---|---|---|
| sqlite | 0 | False | as they stand | pieces sent | [260, 38] | 72 | 0 |
| sqlite | 0 | False | a hole | pieces sent | [225, 4] | 72 | 0 |
| sqlite | 0 | False | sealed | pieces sent | [221, 0] | 54 | 0 |
| sqlite | 0 | False | sealed, one folder joined | pieces sent | [232, 11] | 72 | 0 |
| sqlite | 0 | False | sealed, and widened elsewhere | pieces sent | [221, 0] | 54 | 0 |
| sqlite | 0 | False | widened | pieces sent | [262, 40] | 72 | 0 |
| sqlite | 1 | False | as they stand | pieces sent | [139, 14] | 72 | 0 |
| sqlite | 1 | False | a hole | pieces sent | [139, 14] | 72 | 0 |
| sqlite | 1 | False | sealed | pieces sent | [125, 0] | 54 | 0 |
| sqlite | 1 | False | sealed, one folder joined | pieces sent | [133, 8] | 72 | 0 |
| sqlite | 1 | False | sealed, and widened elsewhere | pieces sent | [125, 0] | 54 | 0 |
| sqlite | 1 | False | widened | pieces sent | [159, 33] | 72 | 0 |
| sqlite | 2 | True | as they stand | pieces sent | [259, 50] | 72 | 0 |
| sqlite | 2 | True | a hole | pieces sent | [218, 10] | 72 | 0 |
| sqlite | 2 | True | sealed | pieces sent | [208, 0] | 54 | 0 |
| sqlite | 2 | True | sealed, one folder joined | pieces sent | [214, 6] | 72 | 0 |
| sqlite | 2 | True | sealed, and widened elsewhere | pieces sent | [224, 50] | 72 | 0 |
| sqlite | 2 | True | widened | pieces sent | [259, 50] | 72 | 0 |
| sqlite | 3 | True | as they stand | pieces sent | [263, 37] | 72 | 0 |
| sqlite | 3 | True | a hole | pieces sent | [247, 22] | 72 | 0 |
| sqlite | 3 | True | sealed | pieces sent | [225, 0] | 54 | 0 |
| sqlite | 3 | True | sealed, one folder joined | pieces sent | [233, 8] | 72 | 0 |
| sqlite | 3 | True | sealed, and widened elsewhere | pieces sent | [225, 0] | 54 | 0 |
| sqlite | 3 | True | widened | pieces sent | [263, 37] | 72 | 0 |
| pg | 0 | False | as they stand | pieces sent | [40, 6] | 72 | 0 |
| pg | 0 | False | a hole | pieces sent | [38, 4] | 72 | 0 |
| pg | 0 | False | sealed | pieces sent | [34, 0] | 54 | 0 |
| pg | 0 | False | sealed, one folder joined | pieces sent | [38, 4] | 72 | 0 |
| pg | 0 | False | sealed, and widened elsewhere | pieces sent | [84, 0] | 54 | 0 |
| pg | 0 | False | widened | pieces sent | [66, 31] | 72 | 0 |
| pg | 1 | False | as they stand | grants read | [249, 35] | 72 | 0 |
| pg | 1 | False | a hole | grants read | [249, 35] | 72 | 0 |
| pg | 1 | False | sealed | grants read | [213, 0] | 54 | 0 |
| pg | 1 | False | sealed, one folder joined | grants read | [216, 3] | 72 | 0 |
| pg | 1 | False | sealed, and widened elsewhere | grants read | [213, 0] | 54 | 0 |
| pg | 1 | False | widened | grants read | [249, 35] | 72 | 0 |
| pg | 2 | True | as they stand | pieces sent | [262, 42] | 72 | 0 |
| pg | 2 | True | a hole | pieces sent | [226, 7] | 72 | 0 |
| pg | 2 | True | sealed | pieces sent | [219, 0] | 54 | 0 |
| pg | 2 | True | sealed, one folder joined | pieces sent | [225, 6] | 72 | 0 |
| pg | 2 | True | sealed, and widened elsewhere | pieces sent | [221, 0] | 54 | 0 |
| pg | 2 | True | widened | pieces sent | [263, 43] | 72 | 0 |
| pg | 3 | True | as they stand | grants read | [126, 39] | 72 | 0 |
| pg | 3 | True | a hole | grants read | [126, 39] | 72 | 0 |
| pg | 3 | True | sealed | grants read | [86, 0] | 54 | 0 |
| pg | 3 | True | sealed, one folder joined | grants read | [87, 1] | 63 | 0 |
| pg | 3 | True | sealed, and widened elsewhere | grants read | [116, 0] | 54 | 0 |
| pg | 3 | True | widened | grants read | [126, 39] | 72 | 0 |
