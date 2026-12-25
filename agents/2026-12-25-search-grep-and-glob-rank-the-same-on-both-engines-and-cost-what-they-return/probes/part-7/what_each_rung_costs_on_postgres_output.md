# What each rung costs on Postgres 16

Output of [what_each_rung_costs_on_postgres.py](what_each_rung_costs_on_postgres.py) at `0b0dbfda`, run on 2026-12-25.

| Files in the scope | Rung | Depths | Ranks resolved | Statements | Pages touched |
|---|---|---|---|---|---|
| 10,000 of 20,000 | narrow | [1000] | 1,000 | 12 | 11,114 |
| 10,000 of 20,000 | wide | [1000] | 1,000 | 11 | 3,879 |
| 2,000 of 20,000 | narrow | [1000] | 1,000 | 12 | 11,475 |
| 2,000 of 20,000 | wide | [1000] | 1,000 | 11 | 3,881 |
| 200 of 20,000 | narrow | [1000] | 200 | 12 | 2,937 |
| 200 of 20,000 | wide | [1000] | 1,000 | 11 | 3,875 |
| 20 of 20,000 | narrow | [1000] | 20 | 12 | 435 |
| 20 of 20,000 | wide | [1000, 4000, 16000] | 16,000 | 17 | 11,327 |
