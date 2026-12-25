# Output of what_ends_the_jobs_of_a_removed_session.py

Run on 2026-12-25 at `0b0dbfda` with `uv run python what_ends_the_jobs_of_a_removed_session.py`.

```text
== sqlite
  the cancel for 256 lives with 768 waiting jobs: ['UPDATE vfs_jobs SET', 'UPDATE vfs_job_subjects SET']; 768 jobs cancelled, 768 rows of people moved
  24 stops against a removal that cancels in its close: answers ['gone', 'stored']; left waiting under a removed session: 0
  24 stops against a removal that cancels in its free: answers ['gone']; left waiting under a removed session: 0
== postgres
  the cancel for 256 lives with 768 waiting jobs: ['UPDATE vfs_jobs SET', 'UPDATE vfs_job_subjects SET']; 768 jobs cancelled, 768 rows of people moved
  24 stops against a removal that cancels in its close: answers ['gone', 'stored']; left waiting under a removed session: 12
  24 stops against a removal that cancels in its free: answers ['gone', 'stored']; left waiting under a removed session: 0
```
