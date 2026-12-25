# Every page of the prototype against the rows the caller may list

The output of [the_page_returns_the_rows_of_the_whole_set.py](the_page_returns_the_rows_of_the_whole_set.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16. One line a random tree. The last lines are the verbs of `dev`.

| engine | world | statistics | shape | visible rows | pages compared | pages that differ |
|---|---|---|---|---|---|---|
| sqlite | 0 | False | pieces sent | [260, 38, 42] | 216 | 0 |
| sqlite | 1 | False | pieces sent | [84, 14, 8] | 216 | 0 |
| sqlite | 2 | False | pieces sent | [264, 41, 43] | 216 | 0 |
| sqlite | 3 | True | pieces sent | [268, 61, 35] | 216 | 0 |
| sqlite | 4 | True | pieces sent | [264, 32, 42] | 216 | 0 |
| sqlite | 5 | True | pieces sent | [94, 7, 12] | 216 | 0 |
| pg | 0 | False | pieces sent | [50, 5, 8] | 216 | 0 |
| pg | 1 | False | grants read | [130, 13, 7] | 216 | 0 |
| pg | 2 | False | pieces sent | [212, 34, 33] | 216 | 0 |
| pg | 3 | True | grants read | [272, 31, 51] | 216 | 0 |
| pg | 4 | True | pieces sent | [250, 33, 42] | 216 | 0 |
| pg | 5 | True | grants read | [159, 15, 11] | 216 | 0 |

tree / max_depth = None shows ['/h', '/h/x', '/h/x/y', '/h/x/y/f.txt']


tree / max_depth = 1 shows []


tree / max_depth = 2 shows []


tree / max_depth = 3 shows ['/h', '/h/x', '/h/x/y']


ls / shows ['/h']

