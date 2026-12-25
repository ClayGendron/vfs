# `ls` over the road walks: whole indexes, and indexes split by side

The output of [the_road_walks_read_the_live_half.py](the_road_walks_read_the_live_half.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16. 

| deleted rows a home | statistics | schema and walk | rows shown | statements | entry rows visited, blocks |
|---|---|---|---|---|---|
| 0 | False | whole, as on dev | 2 | 5 | (525, 1214) |
| 0 | False | live halves | 2 | 5 | (2078, 3950) |

   the same rows: True ['/h/u030', '/h/u040']

| 0 | True | whole, as on dev | 2 | 5 | (400, 240) |
|---|---|---|---|---|---|
| 0 | True | live halves | 2 | 5 | (400, 240) |

   the same rows: True ['/h/u030', '/h/u040']

| 40 | False | whole, as on dev | 2 | 5 | (583, 1513) |
|---|---|---|---|---|---|
| 40 | False | live halves | 2 | 5 | (2078, 3892) |

   the same rows: True ['/h/u030', '/h/u040']

| 40 | True | whole, as on dev | 2 | 5 | (253, 894) |
|---|---|---|---|---|---|
| 40 | True | live halves | 2 | 5 | (72, 350) |

   the same rows: True ['/h/u030', '/h/u040']

