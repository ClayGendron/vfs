# What a rebuild leaves for the planner

Output of [what_a_rebuild_leaves_for_the_planner.py](what_a_rebuild_leaves_for_the_planner.py) at `0b0dbfda`, run on 2026-12-25. PostgreSQL 16 with pgvector 0.8.0, in schemas of its own that were dropped. 

- after a rebuild today, the rows the planner knows (-1 is never gathered): vfs_entries -1, vfs_content -1, vfs_fresh -1, vfs_chunks -1, vfs_segments -1, vfs_edges -1, vfs_grams_posting_list -1, vfs_lex_docs -1, vfs_lex_df -1, vfs_lex_postings -1, vfs_signals -1
- after ANALYZE (SKIP_LOCKED) of each, beside an open write and an open read: vfs_entries 310, vfs_content 300, vfs_fresh 0, vfs_chunks 300, vfs_segments 300, vfs_edges 600, vfs_grams_posting_list 651, vfs_lex_docs 300, vfs_lex_df 602, vfs_lex_postings 606, vfs_signals 0
- beside a session that holds the lock ANALYZE takes: it returned and did not wait
- the lock it holds on the table until its transaction ends: ['ShareUpdateExclusiveLock']
- by a role that does not own the table: no error
