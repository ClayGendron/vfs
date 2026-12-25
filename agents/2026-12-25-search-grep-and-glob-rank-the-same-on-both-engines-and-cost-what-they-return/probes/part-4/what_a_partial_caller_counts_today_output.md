# Output of `what_a_partial_caller_counts_today.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run python agents/2026-12-25-search-grep-and-glob-rank-the-same-on-both-engines-and-cost-what-they-return/probes/part-4/what_a_partial_caller_counts_today.py`.

```text

sqlite
  bob, granted after the rewrite, reads version 1: ['falcon launch plan\n'] []
  before a pass:        {'n_docs': 3, 'avg_dl': 3.333333, 'df': {'falcon': 2, 'other': 1}, 'rows': [('/pub/other.txt', 1.0)]}
  before, with the term: {'n_docs': 1, 'avg_dl': 3.0, 'df': {'other': 1}, 'rows': [('/pub/other.txt', 1.0)]}
  the new text, with it: {'n_docs': 1, 'avg_dl': 3.0, 'df': {}, 'rows': [('/pub/plan.txt', 1.0)]}
  after a pass:         {'n_docs': 3, 'avg_dl': 5.333333, 'df': {'falcon': 1, 'other': 1}, 'rows': [('/pub/other.txt', 1.0)]}
  hidden half absent and present answer alike: True {'n_docs': 40, 'avg_dl': 4.475, 'df': {'lantern': 40, 'harbour': 26}}
  refresh on a base of no words: True  greatest bound 0.470004  greatest true weight 0.787296

floor
  bob, granted after the rewrite, reads version 1: ['falcon launch plan\n'] []
  before a pass:        {'n_docs': 3, 'avg_dl': 3.333333, 'df': {'falcon': 2, 'other': 1}, 'rows': [('/pub/other.txt', 1.0)]}
  before, with the term: {'n_docs': 1, 'avg_dl': 3.0, 'df': {'other': 1}, 'rows': [('/pub/other.txt', 1.0)]}
  the new text, with it: {'n_docs': 1, 'avg_dl': 3.0, 'df': {}, 'rows': [('/pub/plan.txt', 1.0)]}
  after a pass:         {'n_docs': 3, 'avg_dl': 5.333333, 'df': {'falcon': 1, 'other': 1}, 'rows': [('/pub/other.txt', 1.0)]}
  hidden half absent and present answer alike: True {'n_docs': 40, 'avg_dl': 4.475, 'df': {'lantern': 40, 'harbour': 26}}
  refresh on a base of no words: True  greatest bound 0.470004  greatest true weight 0.787296

postgres
  bob, granted after the rewrite, reads version 1: ['falcon launch plan\n'] []
  before a pass:        {'n_docs': 3, 'avg_dl': 3.333333, 'df': {'falcon': 2, 'other': 1}, 'rows': [('/pub/other.txt', 1.0)]}
  before, with the term: {'n_docs': 1, 'avg_dl': 3.0, 'df': {'other': 1}, 'rows': [('/pub/other.txt', 1.0)]}
  the new text, with it: {'n_docs': 1, 'avg_dl': 3.0, 'df': {}, 'rows': [('/pub/plan.txt', 1.0)]}
  after a pass:         {'n_docs': 3, 'avg_dl': 5.333333, 'df': {'falcon': 1, 'other': 1}, 'rows': [('/pub/other.txt', 1.0)]}
  hidden half absent and present answer alike: True {'n_docs': 40, 'avg_dl': 4.475, 'df': {'lantern': 40, 'harbour': 26}}
  refresh on a base of no words: True  greatest bound 0.470004  greatest true weight 0.787296

plans on sqlite, 6,060 files, bob reads 60, planner statistics gathered
  today: 14 statements for the partial caller, 14 for the scoped whole caller
    corpus:
       MATERIALIZE visible
       COMPOUND QUERY
       LEFT-MOST SUBQUERY
       SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level>?)
       UNION ALL
       SCAN pts VIRTUAL TABLE INDEX 1:
       SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path=?)
       UNION ALL
       SCAN rng VIRTUAL TABLE INDEX 1:
       SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path>? AND path<?)
       UNION ALL
       SCAN pts VIRTUAL TABLE INDEX 1:
       SEARCH vfs_entries USING INDEX ix_vfs_entries_owner_id (owner_id=? AND path=?)
       UNION ALL
       SCAN rng VIRTUAL TABLE INDEX 1:
       SEARCH vfs_entries USING INDEX ix_vfs_entries_owner_id (owner_id=? AND path>? AND path<?)
       SCAN visible
       SEARCH vfs_lex_docs USING INDEX ix_vfs_lex_docs_entry (epoch=? AND entry_id=?)
    chunks:
       SEARCH vfs_lex_docs USING PRIMARY KEY (epoch=? AND chunk_id=?)
       SEARCH vfs_entries USING INDEX ix_vfs_entries_entry_id (entry_id=?)
    scoped:
       SEARCH vfs_entries USING INTEGER PRIMARY KEY (rowid=?)
       SEARCH vfs_lex_docs USING COVERING INDEX ix_vfs_lex_docs_entry (epoch=? AND entry_id=?)
  with the term: 14 statements for the partial caller, 14 for the scoped whole caller
    corpus:
       MATERIALIZE visible
       COMPOUND QUERY
       LEFT-MOST SUBQUERY
       SEARCH vfs_entries USING INDEX ix_vfs_entries_everyone_path (everyone_level>?)
       UNION ALL
       SCAN pts VIRTUAL TABLE INDEX 1:
       SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path=?)
       UNION ALL
       SCAN rng VIRTUAL TABLE INDEX 1:
       SEARCH vfs_entries USING INDEX sqlite_autoindex_vfs_entries_1 (path>? AND path<?)
       UNION ALL
       SCAN pts VIRTUAL TABLE INDEX 1:
       SEARCH vfs_entries USING INDEX ix_vfs_entries_owner_id (owner_id=? AND path=?)
       UNION ALL
       SCAN rng VIRTUAL TABLE INDEX 1:
       SEARCH vfs_entries USING INDEX ix_vfs_entries_owner_id (owner_id=? AND path>? AND path<?)
       SCAN visible
       SEARCH vfs_entries USING INDEX ix_vfs_entries_entry_id (entry_id=?)
       SEARCH vfs_lex_docs USING INDEX ix_vfs_lex_docs_entry (epoch=? AND entry_id=?)
    chunks:
       SEARCH vfs_lex_docs USING PRIMARY KEY (epoch=? AND chunk_id=?)
       SEARCH vfs_entries USING INDEX ix_vfs_entries_entry_id (entry_id=?)
    scoped:
       SEARCH vfs_entries USING INTEGER PRIMARY KEY (rowid=?)
       SEARCH vfs_lex_docs USING COVERING INDEX ix_vfs_lex_docs_entry (epoch=? AND entry_id=?)

plans on postgres, 6,060 files, bob reads 60, planner statistics gathered
  today: 14 statements for the partial caller, 13 for the scoped whole caller
    corpus:
       Aggregate (actual rows=1 loops=1)
         ->  Hash Join (actual rows=60 loops=1)
               Hash Cond: (vfs_entries.entry_id = vfs_lex_docs.entry_id)
               ->  Append (actual rows=61 loops=1)
                     ->  Index Scan using ix_vfs_entries_everyone_path on vfs_entries (actual rows=0 loops=1)
                           Index Cond: (everyone_level >= '2'::smallint)
                     ->  Nested Loop (actual rows=1 loops=1)
                           ->  Function Scan on unnest anon_1 (actual rows=1 loops=1)
                           ->  Index Scan using uq_vfs_entries_path_generation on vfs_entries vfs_entries_1 (actual rows=1 loops=1)
                                 Index Cond: ((path)::text = (anon_1.value)::text)
                                 Filter: (everyone_level < '2'::smallint)
                     ->  Nested Loop (actual rows=60 loops=1)
                           ->  Function Scan on anon_2 (actual rows=1 loops=1)
                           ->  Bitmap Heap Scan on vfs_entries vfs_entries_2 (actual rows=60 loops=1)
                                 Recheck Cond: (((path)::text > (anon_2.lo)::text) AND ((path)::text < (anon_2.hi)::text))
                                 Filter: (everyone_level < '2'::smallint)
                                 Heap Blocks: exact=8
                                 ->  Bitmap Index Scan on uq_vfs_entries_path_generation (actual rows=121 loops=1)
                                       Index Cond: (((path)::text > (anon_2.lo)::text) AND ((path)::text < (anon_2.hi)::text))
                     ->  Nested Loop (actual rows=0 loops=1)
                           Join Filter: ((anon_3.value)::text = (vfs_entries_3.path)::text)
                           ->  Index Scan using ix_vfs_entries_owner_id on vfs_entries vfs_entries_3 (actual rows=0 loops=1)
                                 Index Cond: ((owner_id)::text = 'bob'::text)
                                 Filter: (everyone_level < '2'::smallint)
                           ->  Function Scan on unnest anon_3 (never executed)
                     ->  Nested Loop (actual rows=0 loops=1)
                           Join Filter: (((vfs_entries_4.path)::text > (anon_4.lo)::text) AND ((vfs_entries_4.path)::text < (anon_4.hi)::text))
                           ->  Index Scan using ix_vfs_entries_owner_id on vfs_entries vfs_entries_4 (actual rows=0 loops=1)
                                 Index Cond: ((owner_id)::text = 'bob'::text)
                                 Filter: (everyone_level < '2'::smallint)
                           ->  Function Scan on anon_4 (never executed)
               ->  Hash (actual rows=6060 loops=1)
                     Buckets: 8192  Batches: 1  Memory Usage: 372kB
                     ->  Seq Scan on vfs_lex_docs (actual rows=6060 loops=1)
                           Filter: (epoch = 1)
    chunks:
       Hash Join (actual rows=6060 loops=1)
         Hash Cond: (vfs_lex_docs.entry_id = vfs_entries.entry_id)
         ->  Seq Scan on vfs_lex_docs (actual rows=6060 loops=1)
               Filter: ((epoch = 1) AND (chunk_id = ANY (' ...'::bigint[])))
         ->  Hash (actual rows=6112 loops=1)
               Buckets: 8192  Batches: 1  Memory Usage: 445kB
               ->  Seq Scan on vfs_entries (actual rows=6112 loops=1)
    scoped:
       Hash Join (actual rows=60 loops=1)
         Hash Cond: (vfs_lex_docs.entry_id = vfs_entries.entry_id)
         ->  Seq Scan on vfs_lex_docs (actual rows=6060 loops=1)
               Filter: (epoch = 1)
         ->  Hash (actual rows=60 loops=1)
               Buckets: 1024  Batches: 1  Memory Usage: 11kB
               ->  Bitmap Heap Scan on vfs_entries (actual rows=60 loops=1)
                     Recheck Cond: (id = ANY (' ...'::bigint[]))
                     Heap Blocks: exact=8
                     ->  Bitmap Index Scan on vfs_entries_pkey (actual rows=121 loops=1)
                           Index Cond: (id = ANY (' ...'::bigint[]))
  with the term: 14 statements for the partial caller, 13 for the scoped whole caller
    corpus:
       Aggregate (actual rows=1 loops=1)
         ->  Nested Loop (actual rows=59 loops=1)
               Join Filter: (vfs_entries_1.entry_id = vfs_entries.entry_id)
               ->  Hash Join (actual rows=60 loops=1)
                     Hash Cond: (vfs_entries_1.entry_id = vfs_lex_docs.entry_id)
                     ->  Append (actual rows=61 loops=1)
                           ->  Index Scan using ix_vfs_entries_everyone_path on vfs_entries vfs_entries_1 (actual rows=0 loops=1)
                                 Index Cond: (everyone_level >= '2'::smallint)
                           ->  Nested Loop (actual rows=1 loops=1)
                                 ->  Function Scan on unnest anon_1 (actual rows=1 loops=1)
                                 ->  Index Scan using uq_vfs_entries_path_generation on vfs_entries vfs_entries_2 (actual rows=1 loops=1)
                                       Index Cond: ((path)::text = (anon_1.value)::text)
                                       Filter: (everyone_level < '2'::smallint)
                           ->  Nested Loop (actual rows=60 loops=1)
                                 ->  Function Scan on anon_2 (actual rows=1 loops=1)
                                 ->  Bitmap Heap Scan on vfs_entries vfs_entries_3 (actual rows=60 loops=1)
                                       Recheck Cond: (((path)::text > (anon_2.lo)::text) AND ((path)::text < (anon_2.hi)::text))
                                       Filter: (everyone_level < '2'::smallint)
                                       Heap Blocks: exact=8
                                       ->  Bitmap Index Scan on uq_vfs_entries_path_generation (actual rows=121 loops=1)
                                             Index Cond: (((path)::text > (anon_2.lo)::text) AND ((path)::text < (anon_2.hi)::text))
                           ->  Nested Loop (actual rows=0 loops=1)
                                 Join Filter: ((anon_3.value)::text = (vfs_entries_4.path)::text)
                                 ->  Index Scan using ix_vfs_entries_owner_id on vfs_entries vfs_entries_4 (actual rows=0 loops=1)
                                       Index Cond: ((owner_id)::text = 'bob'::text)
                                       Filter: (everyone_level < '2'::smallint)
                                 ->  Function Scan on unnest anon_3 (never executed)
                           ->  Nested Loop (actual rows=0 loops=1)
                                 Join Filter: (((vfs_entries_5.path)::text > (anon_4.lo)::text) AND ((vfs_entries_5.path)::text < (anon_4.hi)::text))
                                 ->  Index Scan using ix_vfs_entries_owner_id on vfs_entries vfs_entries_5 (actual rows=0 loops=1)
                                       Index Cond: ((owner_id)::text = 'bob'::text)
                                       Filter: (everyone_level < '2'::smallint)
                                 ->  Function Scan on anon_4 (never executed)
                     ->  Hash (actual rows=6060 loops=1)
                           Buckets: 8192  Batches: 1  Memory Usage: 372kB
                           ->  Seq Scan on vfs_lex_docs (actual rows=6060 loops=1)
                                 Filter: (epoch = 1)
               ->  Index Scan using ix_vfs_entries_entry_id on vfs_entries (actual rows=1 loops=60)
                     Index Cond: (entry_id = vfs_lex_docs.entry_id)
                     Filter: encoded
                     Rows Removed by Filter: 0
    chunks:
       Hash Join (actual rows=6039 loops=1)
         Hash Cond: (vfs_lex_docs.entry_id = vfs_entries.entry_id)
         ->  Seq Scan on vfs_lex_docs (actual rows=6060 loops=1)
               Filter: ((epoch = 1) AND (chunk_id = ANY (' ...'::bigint[])))
         ->  Hash (actual rows=6091 loops=1)
               Buckets: 8192  Batches: 1  Memory Usage: 444kB
               ->  Seq Scan on vfs_entries (actual rows=6091 loops=1)
                     Filter: encoded
                     Rows Removed by Filter: 21
    scoped:
       Hash Join (actual rows=59 loops=1)
         Hash Cond: (vfs_lex_docs.entry_id = vfs_entries.entry_id)
         ->  Seq Scan on vfs_lex_docs (actual rows=6060 loops=1)
               Filter: (epoch = 1)
         ->  Hash (actual rows=59 loops=1)
               Buckets: 1024  Batches: 1  Memory Usage: 11kB
               ->  Bitmap Heap Scan on vfs_entries (actual rows=59 loops=1)
                     Recheck Cond: (id = ANY (' ...'::bigint[]))
                     Filter: encoded
                     Rows Removed by Filter: 1
                     Heap Blocks: exact=8
                     ->  Bitmap Index Scan on vfs_entries_pkey (actual rows=121 loops=1)
                           Index Cond: (id = ANY (' ...'::bigint[]))
```
