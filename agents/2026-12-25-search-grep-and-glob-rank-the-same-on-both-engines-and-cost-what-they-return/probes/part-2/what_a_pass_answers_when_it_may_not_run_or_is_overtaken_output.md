# What a pass answers when it may not run, and what the question of rights costs

Output of this probe at `0b0dbfda`.

## A pass on a SQLite file

- refresh before any rebuild: success=False [('vfs.unavailable', False, 'Unavailable: no index is published yet; run rebuild')]
- the pass that holds the lease: success=True []
- a rival pass meanwhile: success=False [('vfs.conflict', True, 'Conflict: an index run is already running (lease heartbeat 0s ago); retry after it finishes')]
- a write meanwhile: success=True []
- a pass the close overtook: success=False [('vfs.unavailable.backend', False, 'Backend unavailable: the storage is closed; its host starts it again with first_touch()')]

## The question of rights, SQLite

- rungs_at over 1 paths: 3 statements, 1 answered
- rungs_at over 100 paths: 3 statements, 100 answered
- rungs_at over 4096 paths: 3 statements, 4096 answered
- rungs_at for the system actor: 0 statements

## The question of rights, Postgres 16.16

- rungs_at over 1 paths: 2 statements, 1 answered
- rungs_at over 100 paths: 2 statements, 100 answered
- rungs_at over 4096 paths: 2 statements, 4096 answered
- rungs_at for the system actor: 0 statements

## The sync face

- the pass sent to the sync face's own loop, in memory: success=True []
