# Whether the walk's settings hold on a new connection

Output of [whether_settings_hold_on_a_new_connection.py](whether_settings_hold_on_a_new_connection.py) at `0b0dbfda`, run on 2026-12-25. PostgreSQL 16 with pgvector 0.8.0.

- settings of the extension known to a new connection: 0
- known after they are sent: 0
- after the first distance loads the extension: {'hnsw.iterative_scan': 'relaxed_order', 'hnsw.ef_search': '400', 'hnsw.max_scan_tuples': '40000', 'hnsw.scan_mem_multiplier': '5'}
- after the transaction: {'hnsw.iterative_scan': 'off', 'hnsw.ef_search': '40', 'hnsw.max_scan_tuples': '20000', 'hnsw.scan_mem_multiplier': '1'}
