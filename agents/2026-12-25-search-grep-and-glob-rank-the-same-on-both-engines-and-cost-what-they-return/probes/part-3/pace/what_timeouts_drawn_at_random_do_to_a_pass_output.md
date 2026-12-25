Captured 2026-12-25 on `0b0dbfda` by `uv run python -u probes/part-3/pace/what_timeouts_drawn_at_random_do_to_a_pass.py`.

## 409,600 chunks, cap 256, four at once, pages of 4,096, 8 seeds; the canary is drawn as any request is

| One request in | Runs ended early | Ended by a single text | Ended by the canary | Chunks embedded, each run |
|---|---|---|---|---|
| 100 | 8 of 8 | 7 | 1 | 20,021, 48,714, 60,544, 61,583, 62,844, 86,454, 124,178, 190,817 |
| 200 | 5 of 8 | 4 | 1 | 62,999, 157,313, 275,837, 282,253, 407,296, 409,600, 409,600, 409,600 |
| 400 | 0 of 8 | 0 | 0 | 409,600, 409,600, 409,600, 409,600, 409,600, 409,600, 409,600, 409,600 |
| 1,000 | 0 of 8 | 0 | 0 | 409,600, 409,600, 409,600, 409,600, 409,600, 409,600, 409,600, 409,600 |

## 409,600 chunks, cap 256, four at once, pages of 4,096, 8 seeds; the canary is always answered

| One request in | Runs ended early | Ended by a single text | Ended by the canary | Chunks embedded, each run |
|---|---|---|---|---|
| 100 | 8 of 8 | 8 | 0 | 18,333, 49,807, 62,539, 67,003, 67,684, 89,167, 123,674, 195,488 |
| 200 | 4 of 8 | 4 | 0 | 67,158, 159,544, 267,894, 286,684, 409,600, 409,600, 409,600, 409,600 |
| 400 | 0 of 8 | 0 | 0 | 409,600, 409,600, 409,600, 409,600, 409,600, 409,600, 409,600, 409,600 |
| 1,000 | 0 of 8 | 0 | 0 | 409,600, 409,600, 409,600, 409,600, 409,600, 409,600, 409,600, 409,600 |

## 4,096,000 chunks, cap 256, four at once, pages of 4,096, 8 seeds; the canary is always answered

| One request in | Runs ended early | Ended by a single text | Ended by the canary | Chunks embedded, each run |
|---|---|---|---|---|
| 400 | 4 of 8 | 4 | 0 | 1,825,702, 2,953,707, 3,868,478, 3,950,343, 4,096,000, 4,096,000, 4,096,000, 4,096,000 |
| 1,000 | 0 of 8 | 0 | 0 | 4,096,000, 4,096,000, 4,096,000, 4,096,000, 4,096,000, 4,096,000, 4,096,000, 4,096,000 |
