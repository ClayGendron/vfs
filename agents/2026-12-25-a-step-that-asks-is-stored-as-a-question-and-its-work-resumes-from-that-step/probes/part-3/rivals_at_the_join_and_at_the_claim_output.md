== sqlite
  a stop, alone: stored ['SELECT vfs_jobs.job_id, vfs_jobs.state,', 'INSERT INTO vfs_jobs', 'INSERT INTO vfs_job_subjects']
  the same stop again: joined ['SELECT vfs_jobs.job_id, vfs_jobs.state,']
  20 equal stops at the insert: {'joined': 19, 'stored': 1} ; ids answered: 1
  20 claims of it at one revision: {'False': 19, 'True': 1}
  the stop made while it is carried on: running
  a second claim inside the lease: False
  20 second claims once the lease has ended: {'False': 19, 'True': 1}
  the first claimer finishes at the revision it held: False
  the second finishes: True
  the same stop after that: stored
  20 equal stops where a lapsed row holds the digest: {'joined': 19, 'stored': 1} ; ids answered: 1
  rows of that digest that wait: 1
  subjects of no job: 0
== postgres
  a stop, alone: stored ['SELECT vfs_p_8ae53a5d.vfs_jobs.job_id, vfs_p_8ae53a5d.vfs_jobs.state,', 'INSERT INTO vfs_p_8ae53a5d.vfs_jobs', 'INSERT INTO vfs_p_8ae53a5d.vfs_job_subjects']
  the same stop again: joined ['SELECT vfs_p_8ae53a5d.vfs_jobs.job_id, vfs_p_8ae53a5d.vfs_jobs.state,']
  20 equal stops at the insert: {'joined': 19, 'stored': 1} ; ids answered: 1
  20 claims of it at one revision: {'False': 19, 'True': 1}
  the stop made while it is carried on: running
  a second claim inside the lease: False
  20 second claims once the lease has ended: {'False': 19, 'True': 1}
  the first claimer finishes at the revision it held: False
  the second finishes: True
  the same stop after that: stored
  20 equal stops where a lapsed row holds the digest: {'joined': 19, 'stored': 1} ; ids answered: 1
  rows of that digest that wait: 1
  subjects of no job: 0
== postgres on psycopg
  a stop, alone: stored ['SELECT vfs_p_698bbb31.vfs_jobs.job_id, vfs_p_698bbb31.vfs_jobs.state,', 'INSERT INTO vfs_p_698bbb31.vfs_jobs', 'INSERT INTO vfs_p_698bbb31.vfs_job_subjects']
  the same stop again: joined ['SELECT vfs_p_698bbb31.vfs_jobs.job_id, vfs_p_698bbb31.vfs_jobs.state,']
  20 equal stops at the insert: {'joined': 19, 'stored': 1} ; ids answered: 1
  20 claims of it at one revision: {'False': 19, 'True': 1}
  the stop made while it is carried on: running
  a second claim inside the lease: False
  20 second claims once the lease has ended: {'False': 19, 'True': 1}
  the first claimer finishes at the revision it held: False
  the second finishes: True
  the same stop after that: stored
  20 equal stops where a lapsed row holds the digest: {'joined': 19, 'stored': 1} ; ids answered: 1
  rows of that digest that wait: 1
  subjects of no job: 0
