# The overlay scan by strategy, sqlite, many_grants_1m

- marked 1980 corpus files as awaiting the index; 2118 live rows await it in all

## N = 1000

| variant | ms | statements | binds | bind bytes | SQL bytes | rows | agrees |
|---|---|---|---|---|---|---|---|
| shipped | 351.83 | 5 | 8118 | 187313 | 199499 | 141 | True |
| python filter | 11.67 | 1 | 9 | 50 | 458 | 141 | True |
| visible join | 197.71 | 1 | 21 | 225019 | 1303 | 141 | True |

## N = 10000

| variant | ms | statements | binds | bind bytes | SQL bytes | rows | agrees |
|---|---|---|---|---|---|---|---|
| shipped | 5921.33 | 42 | 80991 | 1870023 | 1988296 | 160 | True |
| python filter | 13.51 | 1 | 9 | 50 | 458 | 160 | True |
| visible join | 259.09 | 1 | 21 | 2246259 | 1303 | 160 | True |

## N = 50000

| variant | ms | statements | binds | bind bytes | SQL bytes | rows | agrees |
|---|---|---|---|---|---|---|---|
| shipped | 28599.29 | 206 | 404867 | 9348919 | 9938300 | 250 | True |
| python filter | 14.45 | 1 | 9 | 50 | 458 | 250 | True |
| visible join | 487.85 | 1 | 21 | 11229755 | 1303 | 250 | True |
