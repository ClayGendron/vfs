## The shipped compile, per N

| N | compile ms | pieces ms | weight ms | weight bytes | tracemalloc bytes | span points | span opens | owner points | owner opens | admits µs |
|---|---|---|---|---|---|---|---|---|---|---|
| 10 | 0.06 | 0.01 | 0.07 | 16718 | 7776 | 11 | 11 | 12 | 23 | 0.33 |
| 100 | 0.34 | 0.08 | 0.36 | 122940 | 43374 | 101 | 101 | 102 | 203 | 0.38 |
| 1000 | 4.04 | 0.98 | 3.71 | 1185316 | 693562 | 1001 | 1001 | 1002 | 2003 | 0.46 |
| 5000 | 23.90 | 5.07 | 19.43 | 5905586 | 3786034 | 5001 | 5001 | 5002 | 10003 | 0.50 |
| 10000 | 51.07 | 10.71 | 39.71 | 11805956 | 7455554 | 10001 | 10001 | 10002 | 20003 | 0.50 |
| 50000 | 361.18 | 67.71 | 213.39 | 59009137 | 36653142 | 50001 | 50001 | 50002 | 100003 | 0.54 |

## Prototypes beside the shipped compile, per N (ms, median of 5)

| N | full recompile + pieces | incremental add + pieces | exact-file pieces count | exact-file compile + pieces | owner arm pieces, shipped | owner arm pieces, without complement |
|---|---|---|---|---|---|---|
| 10 | 0.06 | 0.02 | 12 (shipped 22) | 0.01 | 35 | 0 (one owner_id term) |
| 100 | 0.35 | 0.10 | 102 (shipped 202) | 0.06 | 305 | 0 (one owner_id term) |
| 1000 | 4.54 | 1.21 | 1002 (shipped 2002) | 0.67 | 3005 | 0 (one owner_id term) |
| 5000 | 24.57 | 6.68 | 5002 (shipped 10002) | 4.87 | 15005 | 0 (one owner_id term) |
| 10000 | 53.92 | 14.99 | 10002 (shipped 20002) | 10.60 | 30005 | 0 (one owner_id term) |
| 50000 | 362.60 | 91.97 | 50002 (shipped 100002) | 91.12 | 150005 | 0 (one owner_id term) |

## The cache: how many callers the shipped budget holds

- entry ceiling 1024, byte budget 67108864 bytes
- N=10: one caller weighs 16718 bytes; the budget holds 1024 such callers; 1,000 such callers would weigh 16 MiB
- N=100: one caller weighs 122940 bytes; the budget holds 545 such callers; 1,000 such callers would weigh 117 MiB
- N=1000: one caller weighs 1185316 bytes; the budget holds 56 such callers; 1,000 such callers would weigh 1130 MiB
- N=5000: one caller weighs 5905586 bytes; the budget holds 11 such callers; 1,000 such callers would weigh 5632 MiB
- N=10000: one caller weighs 11805956 bytes; the budget holds 5 such callers; 1,000 such callers would weigh 11259 MiB
- N=50000: one caller weighs 59009137 bytes; the budget holds 1 such callers; 1,000 such callers would weigh 56275 MiB

## Hit rate of 1000 callers through the shipped RightsCache, 200000 calls, top 1% issue ~15%

- every caller at N=10 (16718 bytes): hit rate 99.5%, entries held at the end 1000
- every caller at N=100 (122940 bytes): hit rate 61.2%, entries held at the end 545
- every caller at N=1000 (1185316 bytes): hit rate 14.0%, entries held at the end 56
- every caller at N=5000 (5905586 bytes): hit rate 3.4%, entries held at the end 11
- every caller at N=10000 (11805956 bytes): hit rate 1.6%, entries held at the end 5
- every caller at N=50000 (59009137 bytes): hit rate 0.3%, entries held at the end 1

## Coalescing: shared files with a shared neighbour in path order and no unshared file between

- N=10: 0 adjacent pairs (0.0% of the points could merge); the shares sit in 10 distinct directories
- N=100: 0 adjacent pairs (0.0% of the points could merge); the shares sit in 100 distinct directories
- N=1000: 0 adjacent pairs (0.0% of the points could merge); the shares sit in 982 distinct directories
- N=5000: 19 adjacent pairs (0.4% of the points could merge); the shares sit in 4600 distinct directories
- N=10000: 103 adjacent pairs (1.0% of the points could merge); the shares sit in 8532 distinct directories
- N=50000: 2535 adjacent pairs (5.1% of the points could merge); the shares sit in 24535 distinct directories
