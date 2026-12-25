# What an index walk recalls and reads beside an exact sort

Output of [what_a_walk_costs_and_recalls.py](what_a_walk_costs_and_recalls.py) at `0b0dbfda`, run on 2026-12-25. PostgreSQL 16 with pgvector 0.8.0, in schemas of its own that were dropped. Pages are buffers hit or read.

- PostgreSQL 16, 20 golden queries, a window of 100 chunks

## 2500 chunks, before ANALYZE

- exact: 394 pages a query, chunks read by ['Seq Scan']
- walk, ef_search 200: 2563 pages a query, by ['hnsw']; of the exact top ten 200 of 200, of the window 1991 of 2000, the ordered ten equal on 20 of 20

## 2500 chunks, after ANALYZE

- exact: 394 pages a query, chunks read by ['Seq Scan']
- walk, ef_search 40: 2116 pages a query, by ['hnsw']; of the exact top ten 188 of 200, of the window 1950 of 2000, the ordered ten equal on 12 of 20
- walk, ef_search 100: 2563 pages a query, by ['hnsw']; of the exact top ten 198 of 200, of the window 1916 of 2000, the ordered ten equal on 18 of 20
- walk, ef_search 200: 2563 pages a query, by ['hnsw']; of the exact top ten 200 of 200, of the window 1991 of 2000, the ordered ten equal on 20 of 20
- walk, ef_search 400: 3148 pages a query, by ['hnsw']; of the exact top ten 200 of 200, of the window 1999 of 2000, the ordered ten equal on 20 of 20

## 10000 chunks, before ANALYZE

- exact: 1555 pages a query, chunks read by ['Seq Scan']
- walk, ef_search 200: 3944 pages a query, by ['hnsw']; of the exact top ten 194 of 200, of the window 1921 of 2000, the ordered ten equal on 16 of 20

## 10000 chunks, after ANALYZE

- exact: 1555 pages a query, chunks read by ['Seq Scan']
- walk, ef_search 40: 2854 pages a query, by ['hnsw']; of the exact top ten 157 of 200, of the window 1812 of 2000, the ordered ten equal on 2 of 20
- walk, ef_search 100: 3945 pages a query, by ['hnsw']; of the exact top ten 191 of 200, of the window 1741 of 2000, the ordered ten equal on 14 of 20
- walk, ef_search 200: 3944 pages a query, by ['hnsw']; of the exact top ten 194 of 200, of the window 1921 of 2000, the ordered ten equal on 16 of 20
- walk, ef_search 400: 5943 pages a query, by ['hnsw']; of the exact top ten 198 of 200, of the window 1981 of 2000, the ordered ten equal on 18 of 20

The rows a walk visits under a filter, ef_search 200, 200,000 rows and 64 MB allowed:

- a random half (5054): mean 196 rows, most 211, fewest answered 100; 5111 pages against 1555 exact; 197 of 200
- a random tenth (979): mean 1039 rows, most 1181, fewest answered 100; 13413 pages against 1555 exact; 198 of 200
- a random hundredth (105): mean 9478 rows, most 9814, fewest answered 100; 57549 pages against 413 exact; 200 of 200
- a random thousandth (11): mean 10000 rows, most 10000, fewest answered 11; 30155 pages against 131 exact; 200 of 200
- the passages of two documents, about a hundredth (102): mean 9600 rows, most 9997, fewest answered 100; 58148 pages against 387 exact; 200 of 200
- the passages of twenty documents, about a tenth (1022): mean 1066 rows, most 1474, fewest answered 100; 13505 pages against 1521 exact; 200 of 200

Where the memory stops a walk that nothing satisfies, 1,000,000 rows allowed:

- 4 MB: [10000, 10000, 10000] rows visited of 10000
- 8 MB: [10000, 10000, 10000] rows visited of 10000
- 16 MB: [10000, 10000, 10000] rows visited of 10000

## 40000 chunks, before ANALYZE

- exact: 6088 pages a query, chunks read by ['Seq Scan']
- walk, ef_search 200: 4233 pages a query, by ['hnsw']; of the exact top ten 191 of 200, of the window 1752 of 2000, the ordered ten equal on 14 of 20

## 40000 chunks, after ANALYZE

- exact: 6842 pages a query, chunks read by ['Seq Scan']
- walk, ef_search 40: 2897 pages a query, by ['hnsw']; of the exact top ten 141 of 200, of the window 1572 of 2000, the ordered ten equal on 4 of 20
- walk, ef_search 100: 4236 pages a query, by ['hnsw']; of the exact top ten 182 of 200, of the window 1507 of 2000, the ordered ten equal on 10 of 20
- walk, ef_search 200: 4233 pages a query, by ['hnsw']; of the exact top ten 191 of 200, of the window 1752 of 2000, the ordered ten equal on 14 of 20
- walk, ef_search 400: 7221 pages a query, by ['hnsw']; of the exact top ten 196 of 200, of the window 1914 of 2000, the ordered ten equal on 16 of 20

The rows a walk visits under a filter, ef_search 200, 200,000 rows and 64 MB allowed:

- a random half (19992): mean 201 rows, most 218, fewest answered 100; 6255 pages against 6088 exact; 194 of 200
- a random tenth (4008): mean 1015 rows, most 1128, fewest answered 100; 18921 pages against 6088 exact; 194 of 200
- a random hundredth (439): mean 9010 rows, most 10163, fewest answered 100; 81004 pages against 1583 exact; 200 of 200
- a random thousandth (40): mean 40000 rows, most 40000, fewest answered 40; 240078 pages against 386 exact; 200 of 200
- the passages of two documents, about a hundredth (410): mean 10336 rows, most 14333, fewest answered 100; 88416 pages against 1496 exact; 200 of 200
- the passages of twenty documents, about a tenth (4294): mean 1112 rows, most 1745, fewest answered 100; 19868 pages against 6088 exact; 194 of 200

Where the memory stops a walk that nothing satisfies, 1,000,000 rows allowed:

- 4 MB: [21110, 21167, 21517] rows visited of 40000
- 8 MB: [40000, 40000, 40000] rows visited of 40000
- 16 MB: [40000, 40000, 40000] rows visited of 40000

## 100000 chunks, before ANALYZE

- exact: 15107 pages a query, chunks read by ['Seq Scan']
- walk, ef_search 200: 3833 pages a query, by ['hnsw']; of the exact top ten 193 of 200, of the window 1634 of 2000, the ordered ten equal on 15 of 20

## 100000 chunks, after ANALYZE

- exact: 16717 pages a query, chunks read by ['Seq Scan']
- walk, ef_search 40: 2664 pages a query, by ['hnsw']; of the exact top ten 118 of 200, of the window 1413 of 2000, the ordered ten equal on 2 of 20
- walk, ef_search 100: 3840 pages a query, by ['hnsw']; of the exact top ten 168 of 200, of the window 1343 of 2000, the ordered ten equal on 8 of 20
- walk, ef_search 200: 3833 pages a query, by ['hnsw']; of the exact top ten 193 of 200, of the window 1634 of 2000, the ordered ten equal on 15 of 20
- walk, ef_search 400: 6652 pages a query, by ['hnsw']; of the exact top ten 198 of 200, of the window 1825 of 2000, the ordered ten equal on 18 of 20

The rows a walk visits under a filter, ef_search 200, 200,000 rows and 64 MB allowed:

- a random half (50186): mean 200 rows, most 224, fewest answered 100; 5850 pages against 16715 exact; 183 of 200
- a random tenth (10094): mean 995 rows, most 1215, fewest answered 100; 19814 pages against 15207 exact; 182 of 200
- a random hundredth (1078): mean 8952 rows, most 10868, fewest answered 100; 111731 pages against 4956 exact; 198 of 200
- a random thousandth (107): mean 92617 rows, most 97095, fewest answered 100; 655970 pages against 1072 exact; 200 of 200
- the passages of two documents, about a hundredth (1056): mean 11773 rows, most 20188, fewest answered 100; 135439 pages against 4868 exact; 193 of 200
- the passages of twenty documents, about a tenth (10681): mean 1332 rows, most 2355, fewest answered 100; 24748 pages against 15207 exact; 181 of 200

Where the memory stops a walk that nothing satisfies, 1,000,000 rows allowed:

- 4 MB: [20393, 21532, 20865] rows visited of 100000
- 8 MB: [43408, 42700, 42676] rows visited of 100000
- 16 MB: [100000, 100000, 100000] rows visited of 100000
