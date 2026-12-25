# What an exact read and a walk touch at 256 and 1,536 numbers

Output of [what_a_wider_vector_reads.py](what_a_wider_vector_reads.py) at `0b0dbfda`, run on 2026-12-25. PostgreSQL 16 with pgvector 0.8.0, in schemas of its own that were dropped. 

- PostgreSQL 16, 10000 rows a width, a text of 700 characters in each row

- 256 numbers: exact 2500 pages
- 256 numbers: walk at ef_search 200, 1941 pages
- 256 numbers: walk at ef_search 400, 3409 pages
- 256 numbers: 256kB ends a walk at ef_search 400 after [2832, 2740, 2797] rows of 10000
- 256 numbers: 512kB ends a walk at ef_search 400 after [2832, 2740, 2797] rows of 10000
- 256 numbers: 1MB ends a walk at ef_search 400 after [4724, 4753, 4638] rows of 10000
- 256 numbers: 2MB ends a walk at ef_search 400 after [10000, 10000, 10000] rows of 10000
- 1536 numbers: exact 31000 pages
- 1536 numbers: walk at ef_search 200, 2262 pages
- 1536 numbers: walk at ef_search 400, 3701 pages
- 1536 numbers: 256kB ends a walk at ef_search 400 after [2397, 3122, 3050] rows of 10000
- 1536 numbers: 512kB ends a walk at ef_search 400 after [2397, 3122, 3050] rows of 10000
- 1536 numbers: 1MB ends a walk at ef_search 400 after [4368, 5124, 4836] rows of 10000
- 1536 numbers: 2MB ends a walk at ef_search 400 after [10000, 10000, 10000] rows of 10000
