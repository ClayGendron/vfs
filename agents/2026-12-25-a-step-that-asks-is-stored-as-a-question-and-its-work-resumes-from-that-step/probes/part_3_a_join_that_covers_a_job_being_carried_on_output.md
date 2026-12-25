== sqlite, index over interrupted only
  first call stores its job: 1 row(s)
  the same call while it waits: 0 row(s)
  the job is claimed: 1 row(s)
  the same call while it is carried on: 1 row(s)
  the claimed job stops again: a constraint error
  the same call once the job has lapsed: 0 row(s)
  the lapsed row removed: 1 row(s) ; the insert made once more: 1 row(s)
  rows at the end: 1
== postgres, index over interrupted only
  first call stores its job: 1 row(s)
  the same call while it waits: 0 row(s)
  the job is claimed: 1 row(s)
  the same call while it is carried on: 1 row(s)
  the claimed job stops again: a constraint error
  the same call once the job has lapsed: 0 row(s)
  the lapsed row removed: 1 row(s) ; the insert made once more: 1 row(s)
  rows at the end: 1
== sqlite, index over interrupted or running
  first call stores its job: 1 row(s)
  the same call while it waits: 0 row(s)
  the job is claimed: 1 row(s)
  the same call while it is carried on: 0 row(s)
  the claimed job stops again: 1 row(s)
  the same call once the job has lapsed: 0 row(s)
  the lapsed row removed: 1 row(s) ; the insert made once more: 1 row(s)
  rows at the end: 1
== postgres, index over interrupted or running
  first call stores its job: 1 row(s)
  the same call while it waits: 0 row(s)
  the job is claimed: 1 row(s)
  the same call while it is carried on: 0 row(s)
  the claimed job stops again: 1 row(s)
  the same call once the job has lapsed: 0 row(s)
  the lapsed row removed: 1 row(s) ; the insert made once more: 1 row(s)
  rows at the end: 1
