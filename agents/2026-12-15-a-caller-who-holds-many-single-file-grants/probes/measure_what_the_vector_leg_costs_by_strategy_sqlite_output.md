# The vector leg by strategy, sqlite, many_grants_vec_100k


## N = 1000

| variant | ms | statements | binds | SQL bytes | chunks | agrees |
|---|---|---|---|---|---|---|
| clause fan | 3096.1 | 11 | 8106 | 201231 | 100 | True |
| visible join | 82.7 | 1 | 18 | 1406 | 100 | True |
| nearest 100, then filter | 61.6 | 1 | 3 | 364 | 8 admitted | 8 of the exact 100 |
| nearest 1000, then filter | 64.2 | 1 | 3 | 364 | 64 admitted | 64 of the exact 100 |
| nearest 10000, then filter | 87.3 | 1 | 3 | 364 | 100 admitted | 100 of the exact 100 |

## N = 5000

| variant | ms | statements | binds | SQL bytes | chunks | agrees |
|---|---|---|---|---|---|---|
| clause fan | 15291.4 | 52 | 40469 | 1003718 | 100 | True |
| visible join | 107.5 | 1 | 18 | 1406 | 100 | True |
| nearest 100, then filter | 60.8 | 1 | 3 | 364 | 10 admitted | 10 of the exact 100 |
| nearest 1000, then filter | 65.5 | 1 | 3 | 364 | 100 admitted | 100 of the exact 100 |
| nearest 10000, then filter | 88.9 | 1 | 3 | 364 | 100 admitted | 100 of the exact 100 |

## N = 10000

| variant | ms | statements | binds | SQL bytes | chunks | agrees |
|---|---|---|---|---|---|---|
| clause fan | 31534.0 | 104 | 80925 | 2007102 | 100 | True |
| visible join | 128.9 | 1 | 18 | 1406 | 100 | True |
| nearest 100, then filter | 59.6 | 1 | 3 | 364 | 14 admitted | 14 of the exact 100 |
| nearest 1000, then filter | 63.6 | 1 | 3 | 364 | 100 admitted | 100 of the exact 100 |
| nearest 10000, then filter | 86.6 | 1 | 3 | 364 | 100 admitted | 100 of the exact 100 |
