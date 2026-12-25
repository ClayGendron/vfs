== sqlite
  a small call: stored in 1 commit; pages 0
  a call of 40 MiB: stored in 3 commits; pages and bytes (40, 41943040)
  read back equal, in 3 statements: True
  the same call again: joined in 0 commits
  plan: 40 pages a waiting job names, 20 orphaned a day ago, 2 written now
  a pass removes 20 in 4 commits; {'DELETE FROM': 4, 'SELECT': 3}
  left: 40 named, 2 young
  the job is finished and names no page; a pass removes 40
  a week later a pass removes 6 rows; pages left 0
  bytes the log takes for the delete of 16 pages of 1048576 bytes: 131296
== postgres
  a small call: stored in 1 commit; pages 0
  a call of 40 MiB: stored in 3 commits; pages and bytes (40, 41943040)
  read back equal, in 3 statements: True
  the same call again: joined in 0 commits
  plan: 40 pages a waiting job names, 20 orphaned a day ago, 2 written now
  a pass removes 20 in 4 commits; {'DELETE FROM': 4, 'SELECT': 3}
  left: 40 named, 2 young
  the job is finished and names no page; a pass removes 40
  a week later a pass removes 6 rows; pages left 0
