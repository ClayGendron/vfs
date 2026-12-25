== sqlite
  ann is shown 5 jobs; the plan:
      SEARCH vfs_job_subjects USING COVERING INDEX ix_vfs_job_subjects_principal (principal_id=? AND lapses_at>?)
      SEARCH vfs_jobs USING INDEX sqlite_autoindex_vfs_jobs_1 (job_id=?)
  a cancel from a turn: ['SEARCH vfs_jobs USING INDEX ix_vfs_jobs_session (session_life=? AND state=? AND turn_number>?)']
  the read of the orphaned pages: ['SEARCH vfs_job_pages USING INDEX ix_vfs_job_pages_written_at (written_at<?)', 'CORRELATED SCALAR SUBQUERY 1', 'SEARCH vfs_jobs USING INDEX sqlite_autoindex_vfs_jobs_1 (job_id=?)']
  a cancel from turn 2 of 3 changes 200 of 300, and from the first 100
  a stop in turn 0 of a live session: stored
  a stop in a turn it does not hold: gone
  12 stops against the rewind of their turn, the turn read in the statement that holds the session:
     (answer, jobs the rewind cancelled): [('gone', 0), ('stored', 1)] ; left waiting under a removed turn: 0
  12 stops against the rewind of their turn, the turn read after the session is held:
     (answer, jobs the rewind cancelled): [('gone', 0)] ; left waiting under a removed turn: 0
== postgres
  ann is shown 5 jobs; the plan:
      Limit (actual rows=5 loops=1)
      ->  Sort (actual rows=5 loops=1)
      Sort Key: vfs_job_subjects.lapses_at, vfs_jobs.job_id COLLATE "C"
      Sort Method: quicksort  Memory: 25kB
      ->  Hash Join (actual rows=5 loops=1)
      Hash Cond: ((vfs_jobs.job_id)::text = (vfs_job_subjects.job_id)::text)
      ->  Seq Scan on vfs_jobs (actual rows=3305 loops=1)
      ->  Hash (actual rows=5 loops=1)
      Buckets: 1024  Batches: 1  Memory Usage: 9kB
      ->  Bitmap Heap Scan on vfs_job_subjects (actual rows=5 loops=1)
      Recheck Cond: (((principal_id)::text = 'ann'::text) AND (lapses_at > '2026-01-08 00:00:01+00'::timestamp with time zone))
      Heap Blocks: exact=1
      ->  Bitmap Index Scan on ix_vfs_job_subjects_principal (actual rows=5 loops=1)
      Index Cond: (((principal_id)::text = 'ann'::text) AND (lapses_at > '2026-01-08 00:00:01+00'::timestamp with time zone))
  a cancel from turn 2 of 3 changes 200 of 300, and from the first 100
  a stop in turn 0 of a live session: stored
  a stop in a turn it does not hold: gone
  12 stops against the rewind of their turn, the turn read in the statement that holds the session:
     (answer, jobs the rewind cancelled): [('gone', 0), ('stored', 0), ('stored', 1)] ; left waiting under a removed turn: 9
  12 stops against the rewind of their turn, the turn read after the session is held:
     (answer, jobs the rewind cancelled): [('gone', 0), ('stored', 1)] ; left waiting under a removed turn: 0
