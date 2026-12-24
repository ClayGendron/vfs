# The vector leg by strategy, postgres, many_grants_vec_100k


## N = 1000

| variant | ms | statements | binds | SQL bytes | chunks | agrees |
|---|---|---|---|---|---|---|
| clause fan | 263.9 | 11 | 8095 | 300877 | 100 | True |
| visible join | 222.7 | 1 | 11 | 1528 | 100 | True |
| nearest 100, then filter (HNSW) | 3.4 | 1 | 3 | 575 | 38 admitted | 38 of the exact 100 |
| nearest 1000, then filter (HNSW) | 17.6 | 1 | 3 | 575 | 64 admitted | 64 of the exact 100 |
| nearest 10000, then filter (HNSW) | 133.6 | 1 | 3 | 575 | 100 admitted | 82 of the exact 100 |

## N = 5000

| variant | ms | statements | binds | SQL bytes | chunks | agrees |
|---|---|---|---|---|---|---|
| clause fan | 1742.7 | 52 | 40417 | 1509929 | 100 | True |
| visible join | 302.2 | 1 | 11 | 1528 | 100 | True |
| nearest 100, then filter (HNSW) | 3.0 | 1 | 3 | 575 | 41 admitted | 41 of the exact 100 |
| nearest 1000, then filter (HNSW) | 24.6 | 1 | 3 | 575 | 100 admitted | 90 of the exact 100 |
| nearest 10000, then filter (HNSW) | 134.4 | 1 | 3 | 575 | 100 admitted | 90 of the exact 100 |
