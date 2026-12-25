# A named caller's `tree` on Postgres with and without statistics

The output of [a_store_with_no_statistics_and_many_grants.py](a_store_with_no_statistics_and_many_grants.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16. 

| folders | grants | statistics | call | rows | dev: statements, (rows visited, blocks) | decided: (rows visited, blocks) | same rows |
|---|---|---|---|---|---|---|---|
| 60 | 1 | False | whole | 5 | 5, (270603, 116573) | (606, 253) | True |
| 60 | 1 | False | limit=100 | 5 | 5, (270603, 116573) | (306, 144) | True |
| 120 | 1 | False | whole | 5 | 5, (1081203, 465336) | (1206, 527) | True |
| 120 | 1 | False | limit=100 | 5 | 5, (1081203, 465336) | (606, 281) | True |
| 240 | 1 | False | whole | 5 | 5, (4322403, 1852256) | (2406, 1043) | True |
| 240 | 1 | False | limit=100 | 5 | 5, (4322403, 1852256) | (1206, 539) | True |
| 240 | 20 | False | whole | 100 | 5, (1539604, 766386) | (1280, 648) | True |
| 240 | 20 | False | limit=100 | 100 | 5, (1539604, 766386) | (80, 144) | True |
| 240 | 200 | False | whole | 1000 | 5, (2402403, 2087459) | (2000, 1754) | True |
| 240 | 200 | False | limit=100 | 100 | 6, (202586, 174737) | (800, 1250) | True |
| 240 | 1 | True | whole | 5 | 5, (1214, 59) | (5, 10) | True |
| 240 | 1 | True | limit=100 | 5 | 5, (1214, 59) | (5, 18) | True |
| 240 | 20 | True | whole | 100 | 5, (2566, 208) | (80, 129) | True |
| 240 | 20 | True | limit=100 | 100 | 5, (2566, 208) | (80, 141) | True |
| 240 | 200 | True | whole | 1000 | 5, (2805, 1284) | (800, 1239) | True |
| 240 | 200 | True | limit=100 | 100 | 6, (2805, 1286) | (800, 1247) | True |
