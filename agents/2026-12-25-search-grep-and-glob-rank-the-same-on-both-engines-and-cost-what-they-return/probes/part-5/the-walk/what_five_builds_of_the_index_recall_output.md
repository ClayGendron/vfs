# What five builds of the index recall

Output of [what_five_builds_of_the_index_recall.py](what_five_builds_of_the_index_recall.py) at `0b0dbfda`, run on 2026-12-25. PostgreSQL 16 with pgvector 0.8.0, in a schema of its own that was dropped.

- 1540 chunks, 40 queries, a window of 100, and the first ten of each answer compared
- build 1, ef_search 40: 378 of 400 of the top tens, 3928 of 4000 of the windows
- build 1, ef_search 100: 396 of 400 of the top tens, 3886 of 4000 of the windows
- build 1, ef_search 200: 400 of 400 of the top tens, 3988 of 4000 of the windows
- build 1, ef_search 400: 400 of 400 of the top tens, 4000 of 4000 of the windows
- build 2, ef_search 40: 374 of 400 of the top tens, 3927 of 4000 of the windows
- build 2, ef_search 100: 397 of 400 of the top tens, 3890 of 4000 of the windows
- build 2, ef_search 200: 400 of 400 of the top tens, 3988 of 4000 of the windows
- build 2, ef_search 400: 400 of 400 of the top tens, 4000 of 4000 of the windows
- build 3, ef_search 40: 375 of 400 of the top tens, 3929 of 4000 of the windows
- build 3, ef_search 100: 396 of 400 of the top tens, 3889 of 4000 of the windows
- build 3, ef_search 200: 400 of 400 of the top tens, 3988 of 4000 of the windows
- build 3, ef_search 400: 400 of 400 of the top tens, 4000 of 4000 of the windows
- build 4, ef_search 40: 375 of 400 of the top tens, 3926 of 4000 of the windows
- build 4, ef_search 100: 396 of 400 of the top tens, 3887 of 4000 of the windows
- build 4, ef_search 200: 400 of 400 of the top tens, 3988 of 4000 of the windows
- build 4, ef_search 400: 400 of 400 of the top tens, 4000 of 4000 of the windows
- build 5, ef_search 40: 375 of 400 of the top tens, 3926 of 4000 of the windows
- build 5, ef_search 100: 396 of 400 of the top tens, 3886 of 4000 of the windows
- build 5, ef_search 200: 400 of 400 of the top tens, 3988 of 4000 of the windows
- build 5, ef_search 400: 400 of 400 of the top tens, 4000 of 4000 of the windows
