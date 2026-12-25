# What a search answers before and after ANALYZE, on dev and by the prototype

Output of [what_the_product_answers_around_an_analyze.py](what_the_product_answers_around_an_analyze.py) at `0b0dbfda`, run on 2026-12-25. PostgreSQL 16 with pgvector 0.8.0, in schemas of its own that were dropped. The golden corpus is 1,540 chunks. The server's autovacuum was on, so a line that says before ANALYZE may follow a gathering of its own.


## golden

- before ANALYZE: chunks read by Index Scan ix_vfs_chunks_embedding
- before ANALYZE, by the distance plus zero: Seq Scan
- after ANALYZE: chunks read by Index Scan ix_vfs_chunks_embedding
- after ANALYZE, by the distance plus zero: Seq Scan
- before ANALYZE: 0 of 40 differ from the recorded pin
- before ANALYZE, a new connection for each query: 3 of 40 differ from the recorded pin
- exact, before ANALYZE: 0 of 40 differ from the recorded pin
- after ANALYZE: 3 of 40 differ from the recorded pin
- after ANALYZE, a new connection for each query: 3 of 40 differ from the recorded pin
- exact, after ANALYZE: 0 of 40 differ from the recorded pin
- the ANALYZE moved the ordered top ten of 3 of 40 on `dev` ['q16', 'q27', 'q39']
- the walk at ef_search 40 against the recorded pin: 3 moved ['q16', 'q27', 'q39'], nDCG@10 0.7470
- the walk at ef_search 100 against the recorded pin: 6 moved ['q11', 'q15', 'q16', 'q27', 'q38', 'q39'], nDCG@10 0.7470
- the walk at ef_search 200 against the recorded pin: 0 moved [], nDCG@10 0.7470
- the walk at ef_search 400 against the recorded pin: 0 moved [], nDCG@10 0.7470
- the walk at ef_search 1000 against the recorded pin: 0 moved [], nDCG@10 0.7470

## partial

- before ANALYZE, 50 grants (half): today 1 statements, 6572 pages, by ['Bitmap Heap Scan']; the walk 1, 1792 pages, by ['Index Scan ix_vfs_chunks_embedding']; same top ten: True; plus zero 1, 6572 pages, same top ten: True
- before ANALYZE, 1 grants (one): today 1 statements, 8366 pages, by ['Bitmap Heap Scan']; the walk 1, 2627 pages, by ['Index Scan ix_vfs_chunks_embedding']; same top ten: True; plus zero 1, 8366 pages, same top ten: True
- before ANALYZE, 1500 grants (many): today 16 statements, 8072 pages, by ['Index Scan ix_vfs_chunks_entry_id', 'Seq Scan']; the walk 1, 2702 pages, by ['Index Scan ix_vfs_chunks_embedding']; same top ten: True; plus zero 16, 8072 pages, same top ten: True
- after ANALYZE, 50 grants (half): today 1 statements, 569 pages, by ['Seq Scan']; the walk 1, 2689 pages, by ['Index Scan ix_vfs_chunks_embedding']; same top ten: True; plus zero 1, 569 pages, same top ten: True
- after ANALYZE, 1 grants (one): today 1 statements, 102 pages, by ['Index Scan ix_vfs_chunks_entry_id']; the walk 1, 2020 pages, by ['Index Scan ix_vfs_chunks_embedding']; same top ten: True; plus zero 1, 102 pages, same top ten: True
- after ANALYZE, 1500 grants (many): today 16 statements, 8072 pages, by ['Index Scan ix_vfs_chunks_entry_id', 'Seq Scan']; the walk 1, 2702 pages, by ['Index Scan ix_vfs_chunks_embedding']; same top ten: True; plus zero 16, 8072 pages, same top ten: True
- a narrow scope, by the distance plus zero: Seq Scan
- enable_sort and the memory multiple while a walk runs, then enable_sort after it: ['off', '5', 'on']
