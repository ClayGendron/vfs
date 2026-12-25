# What an index walk answers when it stops at one of its caps

Output of [part_5_what_an_index_walk_answers_at_its_caps.py](part_5_what_an_index_walk_answers_at_its_caps.py) at `0b0dbfda`, run on 2026-12-25. PostgreSQL 16 with pgvector 0.8.0, in a schema of its own that was dropped.

- pgvector 0.8.0, 40000 rows; one row is inside the filter and ranks last
- default hnsw.max_scan_tuples: 20000
- default hnsw.scan_mem_multiplier: 1
- default work_mem: 4MB
- default hnsw.ef_search: 40
- cap 20000, work_mem 64MB, window 100: rows=0 removed by the filter=20024 node=Index Scan
- cap 20000, work_mem 64MB, window 400: rows=0 removed by the filter=20024 node=Index Scan
- cap 20000, work_mem 4MB, window 100: rows=0 removed by the filter=20024 node=Index Scan
- cap 20000, work_mem 4MB, window 400: rows=0 removed by the filter=20024 node=Index Scan
- cap 20000, work_mem 64kB, window 100: rows=0 removed by the filter=394 node=Index Scan
- cap 20000, work_mem 64kB, window 400: rows=0 removed by the filter=394 node=Index Scan
- cap 200000, work_mem 64MB, window 100: rows=1 removed by the filter=39999 node=Index Scan
- cap 200000, work_mem 64MB, window 400: rows=1 removed by the filter=39999 node=Index Scan
- cap 200000, work_mem 4MB, window 100: rows=0 removed by the filter=38146 node=Index Scan
- cap 200000, work_mem 4MB, window 400: rows=0 removed by the filter=38146 node=Index Scan
- cap 200000, work_mem 64kB, window 100: rows=0 removed by the filter=394 node=Index Scan
- cap 200000, work_mem 64kB, window 400: rows=0 removed by the filter=394 node=Index Scan
