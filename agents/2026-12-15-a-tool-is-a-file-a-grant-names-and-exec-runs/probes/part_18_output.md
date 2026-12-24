# Output of the probe for part 18

Run on 2026-12-15 on the work branch at `edf6924b`, whose `src/` and `crates/` are those of `dev` at `c279eb26`, with `uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_18_what_a_caller_sees_of_its_own_home_and_of_a_file_shared_from_anothers.py`, on Python 3.13 and the default in-memory SQLite storage.

## The rule of part 18, put in place by hand

- mkdir /home as the system: success=True, paths=['/home']
- set_posture /home none: success=True
- grant read_write at /home/ann to ann, where no row is stored: success=True
- grant read_write at /home/ben to ben, where no row is stored: success=True
- grant read_write at /home/cat to cat, where no row is stored: success=True

## Before a home's directory is stored

- ann writes /home/ann/notes.md with no parents: success=False, errors=[('vfs.not_found', '/home', 'Not found')], paths=[]
- ann writes it with parents: success=False, errors=[('vfs.permission_denied', '/home', 'Permission denied')], paths=[]
- ann makes /home/ann herself: success=False, errors=[('vfs.not_found', '/home', 'Not found')], paths=[]
- ann's stat of /home: success=False, errors=[('vfs.not_found', '/home', 'Not found')], paths=[]
- ann's stat of /home/ann: success=False, errors=[('vfs.not_found', '/home', 'Not found')], paths=[]
- the system makes the three homes, each owned by its caller: success=True, paths=['/home/ann', '/home/ben', '/home/cat']

## A caller in its own home, once its directory is stored

- ann writes /home/ann/notes.md with no parents: success=True, paths=['/home/ann/notes.md']
- ann writes four files with parents: success=True, paths=['/home/ann/notes.md', '/home/ann/private.md', '/home/ann/q3/plan.md', '/home/ann/q3/budget.md']
- what the system's stat of /home/ann/q3/plan.md says of its owner: [{}]
- ann writes into /home/ben: success=False, errors=[('vfs.permission_denied', '/home/ben', 'Permission denied')], paths=[]
- ann writes /home/planted.md: success=False, errors=[('vfs.permission_denied', '/home/planted.md', 'Permission denied')], paths=[]
- ann grants ben read at /home/ann/q3/plan.md: success=True, errors=[]
- ann grants herself read at /home/ben: success=False, errors=[('vfs.not_found', 'Not found')]

## What each caller is shown

### ann

- ls /: success=True, paths=['/home']
- ls /home: success=True, paths=['/home/ann']
- ls /home/ann: success=True, paths=['/home/ann/notes.md', '/home/ann/private.md', '/home/ann/q3']
- ls /home/ann/q3: success=True, paths=['/home/ann/q3/budget.md', '/home/ann/q3/plan.md']
- read /home/ann/q3/plan.md: success=True, errors=[]
- read /home/ann/q3/budget.md: success=True, errors=[]
- glob **/*.md with no scope: success=True, paths=['/home/ann/notes.md', '/home/ann/private.md', '/home/ann/q3/budget.md', '/home/ann/q3/plan.md']
- glob /home/*/**: success=True, paths=['/home/ann/notes.md', '/home/ann/private.md', '/home/ann/q3', '/home/ann/q3/budget.md', '/home/ann/q3/plan.md']
- grep launch with no scope: success=True, paths=['/home/ann/private.md', '/home/ann/q3/budget.md', '/home/ann/q3/plan.md']
- search launch with no scope: success=True, paths=['/home/ann/private.md', '/home/ann/q3/budget.md', '/home/ann/q3/plan.md']

### ben

- ls /: success=True, paths=['/home']
- ls /home: success=True, paths=['/home/ann', '/home/ben']
- ls /home/ann: success=True, paths=['/home/ann/q3']
- ls /home/ann/q3: success=True, paths=['/home/ann/q3/plan.md']
- read /home/ann/q3/plan.md: success=True, errors=[]
- read /home/ann/q3/budget.md: success=False, errors=[('vfs.not_found', '/home/ann/q3/budget.md')]
- glob **/*.md with no scope: success=True, paths=['/home/ann/q3/plan.md']
- glob /home/*/**: success=True, paths=['/home/ann/q3', '/home/ann/q3/plan.md']
- grep launch with no scope: success=True, paths=['/home/ann/q3/plan.md']
- search launch with no scope: success=True, paths=['/home/ann/q3/plan.md']

### cat

- ls /: success=True, paths=['/home']
- ls /home: success=True, paths=['/home/cat']
- ls /home/ann: success=False, errors=[('vfs.not_found', '/home/ann', 'Not found')], paths=[]
- ls /home/ann/q3: success=False, errors=[('vfs.not_found', '/home/ann', 'Not found')], paths=[]
- read /home/ann/q3/plan.md: success=False, errors=['vfs.not_found']
- read /home/ann/q3/budget.md: success=False, errors=[('vfs.not_found', '/home/ann')]
- glob **/*.md with no scope: success=True, paths=[]
- glob /home/*/**: success=True, paths=[]
- grep launch with no scope: success=True, paths=[]
- search launch with no scope: success=True, paths=[]

### ann and ben as one set

- ls /: success=True, paths=['/home']
- ls /home: success=True, paths=['/home/ann']
- ls /home/ann: success=True, paths=['/home/ann/q3']
- ls /home/ann/q3: success=True, paths=['/home/ann/q3/plan.md']
- read /home/ann/q3/plan.md: success=True, errors=[]
- read /home/ann/q3/budget.md: success=False, errors=[('vfs.not_found', '/home/ann/q3/budget.md')]
- glob **/*.md with no scope: success=True, paths=['/home/ann/q3/plan.md']
- glob /home/*/**: success=True, paths=['/home/ann/q3', '/home/ann/q3/plan.md']
- grep launch with no scope: success=True, paths=['/home/ann/q3/plan.md']
- search launch with no scope: success=True, paths=['/home/ann/q3/plan.md']

## What a listing costs the caller who was shared one file

- ls /home as ben, warm: 8 statements, transaction control counted: ['BEGIN', 'SELECT', 'WITH']
- ls /home/ann as ben, warm: 6 statements, transaction control counted: ['BEGIN', 'SELECT']
- ls /home/ann/q3 as ben, warm: 6 statements, transaction control counted: ['BEGIN', 'SELECT']
