  names after stops that give none, review, spend and review, none: [(), ('review',), ('review', 'spend'), ('review', 'spend')]
== sqlite
  a list is paged by one, and the second job finishes after the first page; the walk gives: ['first', 'third, which only waits']
  one person twice in an authority, ids as they stand: KernelStoreUnavailable
  one person twice in an authority, ids each once: stored; claimed: True
  the upsert of a claim with the id twice: ValueError
  a finish between the read of a lapsed row and its delete, guarded by the revision: False; finish stored: True; rows deleted: 1; the job: no row, with 1 row(s) of people
  a finish between the read of a lapsed row and its delete, guarded by the revision: True; finish stored: True; rows deleted: 0; the job: finished, with 1 row(s) of people
== postgres
  a list is paged by one, and the second job finishes after the first page; the walk gives: ['first', 'third, which only waits']
  one person twice in an authority, ids as they stand: KernelStoreUnavailable
  one person twice in an authority, ids each once: stored; claimed: True
  the upsert of a claim with the id twice: ValueError
  a finish between the read of a lapsed row and its delete, guarded by the revision: False; finish stored: True; rows deleted: 1; the job: no row, with 1 row(s) of people
  a finish between the read of a lapsed row and its delete, guarded by the revision: True; finish stored: True; rows deleted: 0; the job: finished, with 1 row(s) of people
  a finish not yet committed meets a chunk of the pass, its people standing; the chunk waited: True; finish stored: True; the chunk removed 0; the job: finished, with 1 row(s) of people
  a finish not yet committed meets a chunk of the pass, its people gone already; the chunk waited: True; finish stored: True; the chunk removed 0; the job: finished, with 1 row(s) of people
