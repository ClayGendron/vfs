# A lookup of one path, by how the live side is named

The output of [a_path_looked_up_on_a_store_with_no_statistics.py](a_path_looked_up_on_a_store_with_no_statistics.py), run on 2026-12-25 at `0b0dbfda`. Postgres is 16.16. 

| engine | live rows | deleted at the path | statistics | live side named by | caller | rows visited, blocks |
|---|---|---|---|---|---|---|
| pg | 100 | 0 | False | deletion time | system | (102, 6) |
| pg | 100 | 0 | False | deletion time | ann | (102, 7) |
| pg | 100 | 0 | False | generation | system | (102, 4) |
| pg | 100 | 0 | False | generation | ann | (102, 5) |
| pg | 100 | 0 | True | deletion time | system | (102, 4) |
| pg | 100 | 0 | True | deletion time | ann | (102, 5) |
| pg | 100 | 0 | True | generation | system | (102, 4) |
| pg | 100 | 0 | True | generation | ann | (102, 5) |
| pg | 5000 | 0 | False | deletion time | system | (5002, 185) |
| pg | 5000 | 0 | False | deletion time | ann | (5002, 186) |
| pg | 5000 | 0 | False | generation | system | (3, 8) |
| pg | 5000 | 0 | False | generation | ann | (3, 9) |
| pg | 5000 | 0 | True | deletion time | system | (3, 8) |
| pg | 5000 | 0 | True | deletion time | ann | (3, 9) |
| pg | 5000 | 0 | True | generation | system | (3, 8) |
| pg | 5000 | 0 | True | generation | ann | (3, 9) |
| pg | 100 | 3000 | False | deletion time | system | (102, 6) |
| pg | 100 | 3000 | False | deletion time | ann | (102, 7) |
| pg | 100 | 3000 | False | generation | system | (3, 8) |
| pg | 100 | 3000 | False | generation | ann | (3, 9) |
| pg | 100 | 3000 | True | deletion time | system | (3, 5) |
| pg | 100 | 3000 | True | deletion time | ann | (3, 6) |
| pg | 100 | 3000 | True | generation | system | (6, 8) |
| pg | 100 | 3000 | True | generation | ann | (6, 9) |
