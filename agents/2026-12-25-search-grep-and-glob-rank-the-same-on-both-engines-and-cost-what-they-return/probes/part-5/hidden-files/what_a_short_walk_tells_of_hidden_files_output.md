# What a cut walk tells a partial caller of hidden files

Output of [what_a_short_walk_tells_of_hidden_files.py](what_a_short_walk_tells_of_hidden_files.py) at `0b0dbfda`, run on 2026-12-25. PostgreSQL 16 with pgvector 0.8.0, in two schemas of its own that were dropped. The row cap is planted at 2,000. Rows can differ where both walks filled their window, because each store has a graph of its own.

## no scope, a limit of 100, the first draft

- 3200 hidden: window 1000, rows the walk found [990, 990, 997, 996, 990, 991, 990, 991], rows an exact read then gave [None, None, None, None, None, None, None, None], vector hits [990, 990, 997, 996, 990, 991, 990, 991], cut [True]
- 7000 hidden: window 1000, rows the walk found [956, 957, 943, 926, 929, 941, 962, 965], rows an exact read then gave [None, None, None, None, None, None, None, None], vector hits [956, 957, 943, 926, 929, 941, 962, 965], cut [True]
- hits and cut equal in both stores: 0 of 8
- rows and order equal in both stores: 7 of 8

## no scope, a limit of 100, amended

- 3200 hidden: window 61, rows the walk found [61, 61, 61, 61, 61, 61, 61, 61], rows an exact read then gave [None, None, None, None, None, None, None, None], vector hits [61, 61, 61, 61, 61, 61, 61, 61], cut [True]
- 7000 hidden: window 61, rows the walk found [61, 61, 61, 61, 61, 61, 61, 61], rows an exact read then gave [None, None, None, None, None, None, None, None], vector hits [61, 61, 61, 61, 61, 61, 61, 61], cut [True]
- hits and cut equal in both stores: 8 of 8
- rows and order equal in both stores: 3 of 8

## ext=('md',), 50 readable chunks, a limit of 100, the first draft

- 3200 hidden: window 1000, rows the walk found [50, 49, 50, 49, 49, 47, 50, 49], rows an exact read then gave [None, None, None, None, None, None, None, None], vector hits [50, 49, 50, 49, 49, 47, 50, 49], cut [True]
- 7000 hidden: window 1000, rows the walk found [48, 45, 44, 43, 46, 44, 46, 48], rows an exact read then gave [None, None, None, None, None, None, None, None], vector hits [48, 45, 44, 43, 46, 44, 46, 48], cut [True]
- hits and cut equal in both stores: 0 of 8
- rows and order equal in both stores: 0 of 8

## ext=('md',), 50 readable chunks, a limit of 100, amended

- 3200 hidden: window 61, rows the walk found [38, 27, 40, 32, 42, 32, 37, 38], rows an exact read then gave [50, 50, 50, 50, 50, 50, 50, 50], vector hits [50, 50, 50, 50, 50, 50, 50, 50], cut [False]
- 7000 hidden: window 61, rows the walk found [27, 21, 28, 23, 27, 23, 26, 28], rows an exact read then gave [50, 50, 50, 50, 50, 50, 50, 50], vector hits [50, 50, 50, 50, 50, 50, 50, 50], cut [False]
- hits and cut equal in both stores: 8 of 8
- rows and order equal in both stores: 8 of 8
