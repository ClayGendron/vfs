# One page of `tree`: the verb on `dev` and the decided read

The output of [a_page_costs_what_it_returns.py](a_page_costs_what_it_returns.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16. Work is steps of SQLite's virtual machine, to the nearest 20, or on Postgres the entry rows visited and the blocks touched. The work of `dev` is the whole call's, its lookups of the caller and the folder included. The decided work is the page's statements alone. The rows of the prototype are compared with the rows of the verb.

| engine | posture | statistics | grown | caller | call | rows | dev: statements, work | decided: work | same rows |
|---|---|---|---|---|---|---|---|---|---|
| sqlite | none | False | files 100 | system | tree /p | 10 | 3, (840,) | (320,) | True |
| sqlite | none | False | files 100 | system | tree / | 10 | 3, (660,) | (320,) | True |
| sqlite | none | False | files 100 | system | tree /p max_depth=1 | 10 | 3, (1800,) | (540,) | True |
| sqlite | none | False | files 100 | system | tree / max_depth=2 | 10 | 3, (1660,) | (880,) | True |
| sqlite | none | False | files 100 | ann | tree /p | 10 | 5, (16200,) | (320,) | True |
| sqlite | none | False | files 100 | ann | tree / | 10 | 5, (16320,) | (1580,) | True |
| sqlite | none | False | files 100 | ann | tree /p max_depth=1 | 10 | 5, (26340,) | (540,) | True |
| sqlite | none | False | files 100 | ann | tree / max_depth=2 | 10 | 5, (17300,) | (3240,) | True |
| sqlite | none | False | files 3000 | system | tree /p | 10 | 3, (13560,) | (320,) | True |
| sqlite | none | False | files 3000 | system | tree / | 10 | 3, (700,) | (320,) | True |
| sqlite | none | False | files 3000 | system | tree /p max_depth=1 | 10 | 3, (14500,) | (540,) | True |
| sqlite | none | False | files 3000 | system | tree / max_depth=2 | 10 | 3, (1700,) | (880,) | True |
| sqlite | none | False | files 3000 | ann | tree /p | 10 | 5, (176020,) | (320,) | True |
| sqlite | none | False | files 3000 | ann | tree / | 10 | 5, (163380,) | (1580,) | True |
| sqlite | none | False | files 3000 | ann | tree /p max_depth=1 | 10 | 5, (284160,) | (540,) | True |
| sqlite | none | False | files 3000 | ann | tree / max_depth=2 | 10 | 5, (164380,) | (38040,) | True |
| sqlite | none | False | deleted 3000 | system | tree /p | 10 | 3, (25560,) | (320,) | True |
| sqlite | none | False | deleted 3000 | system | tree / | 10 | 3, (720,) | (320,) | True |
| sqlite | none | False | deleted 3000 | system | tree /p max_depth=1 | 10 | 3, (26520,) | (540,) | True |
| sqlite | none | False | deleted 3000 | system | tree / max_depth=2 | 10 | 3, (1700,) | (880,) | True |
| sqlite | none | False | deleted 3000 | ann | tree /p | 10 | 5, (341020,) | (320,) | True |
| sqlite | none | False | deleted 3000 | ann | tree / | 10 | 5, (316400,) | (1580,) | True |
| sqlite | none | False | deleted 3000 | ann | tree /p max_depth=1 | 10 | 5, (551180,) | (540,) | True |
| sqlite | none | False | deleted 3000 | ann | tree / max_depth=2 | 10 | 5, (317400,) | (3240,) | True |
| sqlite | none | False | below 3000 | system | tree /p | 10 | 3, (880,) | (320,) | True |
| sqlite | none | False | below 3000 | system | tree / | 10 | 3, (700,) | (320,) | True |
| sqlite | none | False | below 3000 | system | tree /p max_depth=1 | 10 | 3, (49020,) | (540,) | True |
| sqlite | none | False | below 3000 | system | tree / max_depth=2 | 10 | 3, (51840,) | (880,) | True |
| sqlite | none | False | below 3000 | ann | tree /p | 10 | 5, (175540,) | (320,) | True |
| sqlite | none | False | below 3000 | ann | tree / | 10 | 5, (175640,) | (1580,) | True |
| sqlite | none | False | below 3000 | ann | tree /p max_depth=1 | 10 | 5, (344980,) | (540,) | True |
| sqlite | none | False | below 3000 | ann | tree / max_depth=2 | 10 | 5, (226780,) | (3240,) | True |
| sqlite | none | True | files 100 | system | tree /p | 10 | 3, (1320,) | (320,) | True |
| sqlite | none | True | files 100 | system | tree / | 10 | 3, (740,) | (320,) | True |
| sqlite | none | True | files 100 | system | tree /p max_depth=1 | 10 | 3, (1860,) | (540,) | True |
| sqlite | none | True | files 100 | system | tree / max_depth=2 | 10 | 3, (1720,) | (880,) | True |
| sqlite | none | True | files 100 | ann | tree /p | 10 | 5, (8120,) | (320,) | True |
| sqlite | none | True | files 100 | ann | tree / | 10 | 5, (8340,) | (1580,) | True |
| sqlite | none | True | files 100 | ann | tree /p max_depth=1 | 10 | 5, (9060,) | (540,) | True |
| sqlite | none | True | files 100 | ann | tree / max_depth=2 | 10 | 5, (9320,) | (3320,) | True |
| sqlite | none | True | files 3000 | system | tree /p | 10 | 3, (1320,) | (320,) | True |
| sqlite | none | True | files 3000 | system | tree / | 10 | 3, (740,) | (320,) | True |
| sqlite | none | True | files 3000 | system | tree /p max_depth=1 | 10 | 3, (1860,) | (540,) | True |
| sqlite | none | True | files 3000 | system | tree / max_depth=2 | 10 | 3, (1720,) | (880,) | True |
| sqlite | none | True | files 3000 | ann | tree /p | 10 | 5, (77720,) | (320,) | True |
| sqlite | none | True | files 3000 | ann | tree / | 10 | 5, (77940,) | (1580,) | True |
| sqlite | none | True | files 3000 | ann | tree /p max_depth=1 | 10 | 5, (78660,) | (540,) | True |
| sqlite | none | True | files 3000 | ann | tree / max_depth=2 | 10 | 5, (78920,) | (38120,) | True |
| sqlite | none | True | deleted 3000 | system | tree /p | 10 | 3, (1320,) | (320,) | True |
| sqlite | none | True | deleted 3000 | system | tree / | 10 | 3, (740,) | (320,) | True |
| sqlite | none | True | deleted 3000 | system | tree /p max_depth=1 | 10 | 3, (1860,) | (540,) | True |
| sqlite | none | True | deleted 3000 | system | tree / max_depth=2 | 10 | 3, (1720,) | (880,) | True |
| sqlite | none | True | deleted 3000 | ann | tree /p | 10 | 5, (149720,) | (320,) | True |
| sqlite | none | True | deleted 3000 | ann | tree / | 10 | 5, (149940,) | (1580,) | True |
| sqlite | none | True | deleted 3000 | ann | tree /p max_depth=1 | 10 | 5, (150660,) | (540,) | True |
| sqlite | none | True | deleted 3000 | ann | tree / max_depth=2 | 10 | 5, (150920,) | (3320,) | True |
| sqlite | none | True | below 3000 | system | tree /p | 10 | 3, (1320,) | (320,) | True |
| sqlite | none | True | below 3000 | system | tree / | 10 | 3, (740,) | (320,) | True |
| sqlite | none | True | below 3000 | system | tree /p max_depth=1 | 10 | 3, (49060,) | (540,) | True |
| sqlite | none | True | below 3000 | system | tree / max_depth=2 | 10 | 3, (51860,) | (880,) | True |
| sqlite | none | True | below 3000 | ann | tree /p | 10 | 5, (78920,) | (320,) | True |
| sqlite | none | True | below 3000 | ann | tree / | 10 | 5, (79140,) | (1580,) | True |
| sqlite | none | True | below 3000 | ann | tree /p max_depth=1 | 10 | 5, (127060,) | (540,) | True |
| sqlite | none | True | below 3000 | ann | tree / max_depth=2 | 10 | 5, (130260,) | (3320,) | True |
| sqlite | read | False | files 100 | system | tree /p | 10 | 3, (860,) | (320,) | True |
| sqlite | read | False | files 100 | system | tree / | 10 | 3, (720,) | (320,) | True |
| sqlite | read | False | files 100 | system | tree /p max_depth=1 | 10 | 3, (1840,) | (540,) | True |
| sqlite | read | False | files 100 | system | tree / max_depth=2 | 10 | 3, (1720,) | (880,) | True |
| sqlite | read | False | files 100 | ann | tree /p | 10 | 5, (6500,) | (320,) | True |
| sqlite | read | False | files 100 | ann | tree / | 10 | 5, (6620,) | (2200,) | True |
| sqlite | read | False | files 100 | ann | tree /p max_depth=1 | 10 | 5, (16660,) | (540,) | True |
| sqlite | read | False | files 100 | ann | tree / max_depth=2 | 10 | 5, (7620,) | (2060,) | True |
| sqlite | read | False | files 3000 | system | tree /p | 10 | 3, (860,) | (320,) | True |
| sqlite | read | False | files 3000 | system | tree / | 10 | 3, (700,) | (320,) | True |
| sqlite | read | False | files 3000 | system | tree /p max_depth=1 | 10 | 3, (1820,) | (540,) | True |
| sqlite | read | False | files 3000 | system | tree / max_depth=2 | 10 | 3, (1720,) | (880,) | True |
| sqlite | read | False | files 3000 | ann | tree /p | 10 | 5, (52880,) | (320,) | True |
| sqlite | read | False | files 3000 | ann | tree / | 10 | 5, (53020,) | (2200,) | True |
| sqlite | read | False | files 3000 | ann | tree /p max_depth=1 | 10 | 5, (161640,) | (540,) | True |
| sqlite | read | False | files 3000 | ann | tree / max_depth=2 | 10 | 5, (54020,) | (2060,) | True |
| sqlite | read | False | deleted 3000 | system | tree /p | 10 | 3, (860,) | (320,) | True |
| sqlite | read | False | deleted 3000 | system | tree / | 10 | 3, (700,) | (320,) | True |
| sqlite | read | False | deleted 3000 | system | tree /p max_depth=1 | 10 | 3, (1820,) | (540,) | True |
| sqlite | read | False | deleted 3000 | system | tree / max_depth=2 | 10 | 3, (1720,) | (880,) | True |
| sqlite | read | False | deleted 3000 | ann | tree /p | 10 | 5, (100880,) | (320,) | True |
| sqlite | read | False | deleted 3000 | ann | tree / | 10 | 5, (101020,) | (2200,) | True |
| sqlite | read | False | deleted 3000 | ann | tree /p max_depth=1 | 10 | 5, (335240,) | (540,) | True |
| sqlite | read | False | deleted 3000 | ann | tree / max_depth=2 | 10 | 5, (102020,) | (2060,) | True |
| sqlite | read | False | below 3000 | system | tree /p | 10 | 3, (13740,) | (320,) | True |
| sqlite | read | False | below 3000 | system | tree / | 10 | 3, (700,) | (320,) | True |
| sqlite | read | False | below 3000 | system | tree /p max_depth=1 | 10 | 3, (61900,) | (540,) | True |
| sqlite | read | False | below 3000 | system | tree / max_depth=2 | 10 | 3, (51860,) | (880,) | True |
| sqlite | read | False | below 3000 | ann | tree /p | 10 | 5, (178760,) | (320,) | True |
| sqlite | read | False | below 3000 | ann | tree / | 10 | 5, (165960,) | (2200,) | True |
| sqlite | read | False | below 3000 | ann | tree /p max_depth=1 | 10 | 5, (335820,) | (540,) | True |
| sqlite | read | False | below 3000 | ann | tree / max_depth=2 | 10 | 5, (217120,) | (2060,) | True |
| sqlite | read | True | files 100 | system | tree /p | 10 | 3, (1320,) | (320,) | True |
| sqlite | read | True | files 100 | system | tree / | 10 | 3, (740,) | (320,) | True |
| sqlite | read | True | files 100 | system | tree /p max_depth=1 | 10 | 3, (1860,) | (540,) | True |
| sqlite | read | True | files 100 | system | tree / max_depth=2 | 10 | 3, (1720,) | (880,) | True |
| sqlite | read | True | files 100 | ann | tree /p | 10 | 5, (8120,) | (320,) | True |
| sqlite | read | True | files 100 | ann | tree / | 10 | 5, (8340,) | (2200,) | True |
| sqlite | read | True | files 100 | ann | tree /p max_depth=1 | 10 | 5, (9060,) | (540,) | True |
| sqlite | read | True | files 100 | ann | tree / max_depth=2 | 10 | 5, (9320,) | (2140,) | True |
| sqlite | read | True | files 3000 | system | tree /p | 10 | 3, (1320,) | (320,) | True |
| sqlite | read | True | files 3000 | system | tree / | 10 | 3, (740,) | (320,) | True |
| sqlite | read | True | files 3000 | system | tree /p max_depth=1 | 10 | 3, (1860,) | (540,) | True |
| sqlite | read | True | files 3000 | system | tree / max_depth=2 | 10 | 3, (1720,) | (880,) | True |
| sqlite | read | True | files 3000 | ann | tree /p | 10 | 5, (77720,) | (320,) | True |
| sqlite | read | True | files 3000 | ann | tree / | 10 | 5, (77940,) | (2200,) | True |
| sqlite | read | True | files 3000 | ann | tree /p max_depth=1 | 10 | 5, (78660,) | (540,) | True |
| sqlite | read | True | files 3000 | ann | tree / max_depth=2 | 10 | 5, (78920,) | (2140,) | True |
| sqlite | read | True | deleted 3000 | system | tree /p | 10 | 3, (1320,) | (320,) | True |
| sqlite | read | True | deleted 3000 | system | tree / | 10 | 3, (740,) | (320,) | True |
| sqlite | read | True | deleted 3000 | system | tree /p max_depth=1 | 10 | 3, (1860,) | (540,) | True |
| sqlite | read | True | deleted 3000 | system | tree / max_depth=2 | 10 | 3, (1720,) | (880,) | True |
| sqlite | read | True | deleted 3000 | ann | tree /p | 10 | 5, (149720,) | (320,) | True |
| sqlite | read | True | deleted 3000 | ann | tree / | 10 | 5, (149940,) | (2200,) | True |
| sqlite | read | True | deleted 3000 | ann | tree /p max_depth=1 | 10 | 5, (150660,) | (540,) | True |
| sqlite | read | True | deleted 3000 | ann | tree / max_depth=2 | 10 | 5, (150920,) | (2140,) | True |
| sqlite | read | True | below 3000 | system | tree /p | 10 | 3, (1320,) | (320,) | True |
| sqlite | read | True | below 3000 | system | tree / | 10 | 3, (740,) | (320,) | True |
| sqlite | read | True | below 3000 | system | tree /p max_depth=1 | 10 | 3, (49060,) | (540,) | True |
| sqlite | read | True | below 3000 | system | tree / max_depth=2 | 10 | 3, (51860,) | (880,) | True |
| sqlite | read | True | below 3000 | ann | tree /p | 10 | 5, (78920,) | (320,) | True |
| sqlite | read | True | below 3000 | ann | tree / | 10 | 5, (79140,) | (2200,) | True |
| sqlite | read | True | below 3000 | ann | tree /p max_depth=1 | 10 | 5, (127060,) | (540,) | True |
| sqlite | read | True | below 3000 | ann | tree / max_depth=2 | 10 | 5, (130280,) | (2140,) | True |

| engine | posture | statistics | grown | caller | call | rows | dev: statements, work | decided: work | same rows |
|---|---|---|---|---|---|---|---|---|---|
| pg | none | False | files 100 | system | tree /p | 10 | 2, (188, 110) | (11, 3) | True |
| pg | none | False | files 100 | system | tree / | 10 | 2, (12, 5) | (11, 3) | True |
| pg | none | False | files 100 | system | tree /p max_depth=1 | 10 | 2, (241, 112) | (12, 4) | True |
| pg | none | False | files 100 | system | tree / max_depth=2 | 10 | 2, (65, 7) | (23, 6) | True |
| pg | none | False | files 100 | ann | tree /p | 10 | 5, (6534, 451) | (11, 3) | True |
| pg | none | False | files 100 | ann | tree / | 10 | 5, (7220, 449) | (199, 25) | True |
| pg | none | False | files 100 | ann | tree /p max_depth=1 | 10 | 5, (6741, 459) | (12, 4) | True |
| pg | none | False | files 100 | ann | tree / max_depth=2 | 10 | 5, (7427, 457) | (956, 63) | True |
| pg | none | False | files 3000 | system | tree /p | 10 | 2, (3088, 122) | (11, 4) | True |
| pg | none | False | files 3000 | system | tree / | 10 | 2, (3088, 122) | (11, 4) | True |
| pg | none | False | files 3000 | system | tree /p max_depth=1 | 10 | 2, (3141, 124) | (12, 6) | True |
| pg | none | False | files 3000 | system | tree / max_depth=2 | 10 | 2, (3141, 124) | (23, 9) | True |
| pg | none | False | files 3000 | ann | tree /p | 10 | 5, (108101, 4071) | (11, 4) | True |
| pg | none | False | files 3000 | ann | tree / | 10 | 5, (109205, 4207) | (3099, 138) | True |
| pg | none | False | files 3000 | ann | tree /p max_depth=1 | 10 | 5, (108308, 4080) | (12, 6) | True |
| pg | none | False | files 3000 | ann | tree / max_depth=2 | 10 | 5, (109412, 4216) | (9072, 347) | True |
| pg | none | False | deleted 3000 | system | tree /p | 10 | 2, (188, 110) | (11, 3) | True |
| pg | none | False | deleted 3000 | system | tree / | 10 | 2, (12, 5) | (11, 3) | True |
| pg | none | False | deleted 3000 | system | tree /p max_depth=1 | 10 | 2, (241, 112) | (12, 4) | True |
| pg | none | False | deleted 3000 | system | tree / max_depth=2 | 10 | 2, (65, 7) | (23, 6) | True |
| pg | none | False | deleted 3000 | ann | tree /p | 10 | 5, (257132, 10666) | (11, 3) | True |
| pg | none | False | deleted 3000 | ann | tree / | 10 | 5, (258060, 10717) | (199, 121) | True |
| pg | none | False | deleted 3000 | ann | tree /p max_depth=1 | 10 | 5, (263235, 10924) | (12, 4) | True |
| pg | none | False | deleted 3000 | ann | tree / max_depth=2 | 10 | 5, (264163, 10975) | (956, 255) | True |
| pg | none | False | below 3000 | system | tree /p | 10 | 2, (3138, 318) | (11, 4) | True |
| pg | none | False | below 3000 | system | tree / | 10 | 2, (12, 25) | (11, 4) | True |
| pg | none | False | below 3000 | system | tree /p max_depth=1 | 10 | 2, (6141, 439) | (12, 6) | True |
| pg | none | False | below 3000 | system | tree / max_depth=2 | 10 | 2, (3015, 146) | (23, 9) | True |
| pg | none | False | below 3000 | ann | tree /p | 10 | 5, (106680, 4925) | (11, 4) | True |
| pg | none | False | below 3000 | ann | tree / | 10 | 5, (104658, 4716) | (3149, 156) | True |
| pg | none | False | below 3000 | ann | tree /p max_depth=1 | 10 | 5, (112785, 5178) | (12, 6) | True |
| pg | none | False | below 3000 | ann | tree / max_depth=2 | 10 | 5, (110763, 4969) | (24868, 1067) | True |
| pg | none | True | files 100 | system | tree /p | 10 | 2, (13, 6) | (11, 3) | True |
| pg | none | True | files 100 | system | tree / | 10 | 2, (12, 5) | (11, 3) | True |
| pg | none | True | files 100 | system | tree /p max_depth=1 | 10 | 2, (66, 8) | (12, 4) | True |
| pg | none | True | files 100 | system | tree / max_depth=2 | 10 | 2, (65, 7) | (23, 6) | True |
| pg | none | True | files 100 | ann | tree /p | 10 | 5, (1345, 48) | (11, 3) | True |
| pg | none | True | files 100 | ann | tree / | 10 | 5, (1081, 44) | (23, 17) | True |
| pg | none | True | files 100 | ann | tree /p max_depth=1 | 10 | 5, (1345, 48) | (12, 4) | True |
| pg | none | True | files 100 | ann | tree / max_depth=2 | 10 | 5, (1347, 50) | (251, 24) | True |
| pg | none | True | files 3000 | system | tree /p | 10 | 2, (13, 9) | (11, 4) | True |
| pg | none | True | files 3000 | system | tree / | 10 | 2, (12, 7) | (11, 4) | True |
| pg | none | True | files 3000 | system | tree /p max_depth=1 | 10 | 2, (66, 11) | (12, 6) | True |
| pg | none | True | files 3000 | system | tree / max_depth=2 | 10 | 2, (65, 9) | (23, 9) | True |
| pg | none | True | files 3000 | ann | tree /p | 10 | 5, (9491, 230) | (11, 4) | True |
| pg | none | True | files 3000 | ann | tree / | 10 | 5, (9512, 235) | (23, 26) | True |
| pg | none | True | files 3000 | ann | tree /p max_depth=1 | 10 | 5, (9491, 230) | (12, 6) | True |
| pg | none | True | files 3000 | ann | tree / max_depth=2 | 10 | 5, (9512, 235) | (3050, 134) | True |
| pg | none | True | deleted 3000 | system | tree /p | 10 | 2, (13, 6) | (11, 3) | True |
| pg | none | True | deleted 3000 | system | tree / | 10 | 2, (12, 5) | (11, 3) | True |
| pg | none | True | deleted 3000 | system | tree /p max_depth=1 | 10 | 2, (66, 8) | (12, 4) | True |
| pg | none | True | deleted 3000 | system | tree / max_depth=2 | 10 | 2, (65, 7) | (23, 6) | True |
| pg | none | True | deleted 3000 | ann | tree /p | 10 | 5, (18645, 485) | (11, 3) | True |
| pg | none | True | deleted 3000 | ann | tree / | 10 | 5, (18667, 492) | (23, 17) | True |
| pg | none | True | deleted 3000 | ann | tree /p max_depth=1 | 10 | 5, (18645, 485) | (12, 4) | True |
| pg | none | True | deleted 3000 | ann | tree / max_depth=2 | 10 | 5, (18667, 492) | (414, 38) | True |
| pg | none | True | below 3000 | system | tree /p | 10 | 2, (13, 9) | (11, 4) | True |
| pg | none | True | below 3000 | system | tree / | 10 | 2, (12, 7) | (11, 4) | True |
| pg | none | True | below 3000 | system | tree /p max_depth=1 | 10 | 2, (3016, 130) | (12, 6) | True |
| pg | none | True | below 3000 | system | tree / max_depth=2 | 10 | 2, (3015, 128) | (23, 9) | True |
| pg | none | True | below 3000 | ann | tree /p | 10 | 5, (9641, 258) | (11, 4) | True |
| pg | none | True | below 3000 | ann | tree / | 10 | 5, (9662, 262) | (23, 25) | True |
| pg | none | True | below 3000 | ann | tree /p max_depth=1 | 10 | 5, (9641, 258) | (12, 6) | True |
| pg | none | True | below 3000 | ann | tree / max_depth=2 | 10 | 5, (9662, 262) | (178, 29) | True |
| pg | read | False | files 100 | system | tree /p | 10 | 2, (188, 110) | (11, 3) | True |
| pg | read | False | files 100 | system | tree / | 10 | 2, (12, 5) | (11, 3) | True |
| pg | read | False | files 100 | system | tree /p max_depth=1 | 10 | 2, (241, 112) | (12, 4) | True |
| pg | read | False | files 100 | system | tree / max_depth=2 | 10 | 2, (65, 7) | (23, 6) | True |
| pg | read | False | files 100 | ann | tree /p | 10 | 5, (3740, 327) | (11, 3) | True |
| pg | read | False | files 100 | ann | tree / | 10 | 5, (4386, 302) | (221, 27) | True |
| pg | read | False | files 100 | ann | tree /p max_depth=1 | 10 | 5, (3947, 335) | (12, 4) | True |
| pg | read | False | files 100 | ann | tree / max_depth=2 | 10 | 5, (4593, 310) | (845, 58) | True |
| pg | read | False | files 3000 | system | tree /p | 10 | 2, (3088, 219) | (11, 4) | True |
| pg | read | False | files 3000 | system | tree / | 10 | 2, (12, 7) | (11, 4) | True |
| pg | read | False | files 3000 | system | tree /p max_depth=1 | 10 | 2, (3141, 221) | (12, 6) | True |
| pg | read | False | files 3000 | system | tree / max_depth=2 | 10 | 2, (65, 9) | (23, 9) | True |
| pg | read | False | files 3000 | ann | tree /p | 10 | 5, (98716, 3818) | (11, 4) | True |
| pg | read | False | files 3000 | ann | tree / | 10 | 5, (96700, 3736) | (3121, 140) | True |
| pg | read | False | files 3000 | ann | tree /p max_depth=1 | 10 | 5, (98923, 3827) | (12, 6) | True |
| pg | read | False | files 3000 | ann | tree / max_depth=2 | 10 | 5, (96907, 3745) | (6062, 240) | True |
| pg | read | False | deleted 3000 | system | tree /p | 10 | 2, (188, 110) | (11, 3) | True |
| pg | read | False | deleted 3000 | system | tree / | 10 | 2, (12, 5) | (11, 3) | True |
| pg | read | False | deleted 3000 | system | tree /p max_depth=1 | 10 | 2, (241, 112) | (12, 4) | True |
| pg | read | False | deleted 3000 | system | tree / max_depth=2 | 10 | 2, (65, 7) | (23, 6) | True |
| pg | read | False | deleted 3000 | ann | tree /p | 10 | 5, (244824, 10138) | (11, 3) | True |
| pg | read | False | deleted 3000 | ann | tree / | 10 | 5, (245697, 10183) | (221, 27) | True |
| pg | read | False | deleted 3000 | ann | tree /p max_depth=1 | 10 | 5, (250927, 10396) | (12, 4) | True |
| pg | read | False | deleted 3000 | ann | tree / max_depth=2 | 10 | 5, (251811, 10441) | (410, 33) | True |
| pg | read | False | below 3000 | system | tree /p | 10 | 2, (3138, 318) | (11, 4) | True |
| pg | read | False | below 3000 | system | tree / | 10 | 2, (12, 25) | (11, 4) | True |
| pg | read | False | below 3000 | system | tree /p max_depth=1 | 10 | 2, (6141, 439) | (12, 6) | True |
| pg | read | False | below 3000 | system | tree / max_depth=2 | 10 | 2, (3015, 146) | (23, 9) | True |
| pg | read | False | below 3000 | ann | tree /p | 10 | 5, (100272, 4645) | (11, 4) | True |
| pg | read | False | below 3000 | ann | tree / | 10 | 5, (98206, 4432) | (3171, 158) | True |
| pg | read | False | below 3000 | ann | tree /p max_depth=1 | 10 | 5, (106377, 4898) | (12, 6) | True |
| pg | read | False | below 3000 | ann | tree / max_depth=2 | 10 | 5, (104311, 4685) | (179, 30) | True |
| pg | read | True | files 100 | system | tree /p | 10 | 2, (13, 6) | (11, 3) | True |
| pg | read | True | files 100 | system | tree / | 10 | 2, (12, 5) | (11, 3) | True |
| pg | read | True | files 100 | system | tree /p max_depth=1 | 10 | 2, (66, 8) | (12, 4) | True |
| pg | read | True | files 100 | system | tree / max_depth=2 | 10 | 2, (65, 7) | (23, 6) | True |
| pg | read | True | files 100 | ann | tree /p | 10 | 5, (290, 21) | (11, 3) | True |
| pg | read | True | files 100 | ann | tree / | 10 | 5, (369, 25) | (45, 16) | True |
| pg | read | True | files 100 | ann | tree /p max_depth=1 | 10 | 5, (343, 23) | (12, 4) | True |
| pg | read | True | files 100 | ann | tree / max_depth=2 | 10 | 5, (422, 27) | (142, 21) | True |
| pg | read | True | files 3000 | system | tree /p | 10 | 2, (13, 11) | (11, 4) | True |
| pg | read | True | files 3000 | system | tree / | 10 | 2, (12, 8) | (11, 4) | True |
| pg | read | True | files 3000 | system | tree /p max_depth=1 | 10 | 2, (66, 13) | (12, 6) | True |
| pg | read | True | files 3000 | system | tree / max_depth=2 | 10 | 2, (65, 10) | (23, 9) | True |
| pg | read | True | files 3000 | ann | tree /p | 10 | 5, (3190, 120) | (11, 4) | True |
| pg | read | True | files 3000 | ann | tree / | 10 | 5, (6377, 217) | (45, 26) | True |
| pg | read | True | files 3000 | ann | tree /p max_depth=1 | 10 | 5, (6356, 213) | (12, 6) | True |
| pg | read | True | files 3000 | ann | tree / max_depth=2 | 10 | 5, (6377, 217) | (40, 31) | True |
| pg | read | True | deleted 3000 | system | tree /p | 10 | 2, (13, 6) | (11, 3) | True |
| pg | read | True | deleted 3000 | system | tree / | 10 | 2, (12, 5) | (11, 3) | True |
| pg | read | True | deleted 3000 | system | tree /p max_depth=1 | 10 | 2, (66, 8) | (12, 4) | True |
| pg | read | True | deleted 3000 | system | tree / max_depth=2 | 10 | 2, (65, 7) | (23, 6) | True |
| pg | read | True | deleted 3000 | ann | tree /p | 10 | 5, (6333, 228) | (11, 3) | True |
| pg | read | True | deleted 3000 | ann | tree / | 10 | 5, (6375, 236) | (64, 16) | True |
| pg | read | True | deleted 3000 | ann | tree /p max_depth=1 | 10 | 5, (6333, 228) | (12, 4) | True |
| pg | read | True | deleted 3000 | ann | tree / max_depth=2 | 10 | 5, (6375, 236) | (323, 34) | True |
| pg | read | True | below 3000 | system | tree /p | 10 | 2, (13, 9) | (11, 4) | True |
| pg | read | True | below 3000 | system | tree / | 10 | 2, (12, 7) | (11, 4) | True |
| pg | read | True | below 3000 | system | tree /p max_depth=1 | 10 | 2, (3016, 130) | (12, 6) | True |
| pg | read | True | below 3000 | system | tree / max_depth=2 | 10 | 2, (3015, 128) | (23, 9) | True |
| pg | read | True | below 3000 | ann | tree /p | 10 | 5, (3240, 123) | (11, 4) | True |
| pg | read | True | below 3000 | ann | tree / | 10 | 5, (3261, 127) | (45, 27) | True |
| pg | read | True | below 3000 | ann | tree /p max_depth=1 | 10 | 5, (6456, 221) | (12, 6) | True |
| pg | read | True | below 3000 | ann | tree / max_depth=2 | 10 | 5, (6477, 225) | (69, 26) | True |
