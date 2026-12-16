# What a body run by `exec` can see and what its own calls are shown as: the output

Run on 2026-12-15 on the work branch at `e33b6af1`, which holds `dev` at `29591618`, on Python 3.13, after the probe was changed to the names that commit has: `current_session` where `c279eb26` had `current_session_id`, and a session made by `await fs.session("s1", authority=ANN)`. The run at `f07600f3`, on `dev` at `c279eb26`, printed the same lines but that it printed `current_session_id` and the bare id `'s1'` where this prints the session's label. Run by [the probe](part_7_what_a_body_run_by_exec_can_see_and_what_its_own_calls_are_shown_as.py), on the default in-memory file system with a storage that serves `exec` mounted at `/legacy`.

## A direct call of `exec` as ann, with `cwd` `/work`

- the answer: success=True, exit_code=0, stdout='cwd=/work\n'
- inside exec, on the loop: call bound=True, parent set=False, session of the call=None, current_session=None, via=None, inner holds the file system=False, hop budget=None
- a write made from the body as the caller: success=True
- a verb called from the body: its row is bound, and its parent is the exec's row: [(True, True)]
- inside a thread started with a copy of the context: call bound=True, parent set=False, session of the call=None, current_session=None, via=None, inner holds the file system=False, hop budget=None
- a blocking wait on the loop from that thread: success=True
- inside a thread started with no copy of the context: call bound=False, parent set=False, session of the call=None, current_session=None, via=None, inner holds the file system=False, hop budget=None
- what the policy was shown, in order:
  - exec at /legacy/paint, via=None, parent set=False
  - write at /work/from-the-body.txt, via=None, parent set=True
  - stat at /work, via=None, parent set=True
  - stat at /work, via=None, parent set=True

## The same call through a session of ann's, id `s1`

- the answer: success=True, exit_code=0
- inside exec, on the loop: call bound=True, parent set=False, session of the call='s1', current_session=SessionLabel(owner_id='ann', id='s1', turn_id=None, turn_number=0), via=None, inner holds the file system=False, hop budget=None
- a write made from the body as the caller: success=True
- a verb called from the body: its row is bound, and its parent is the exec's row: [(True, True)]
- inside a thread started with a copy of the context: call bound=True, parent set=False, session of the call='s1', current_session=SessionLabel(owner_id='ann', id='s1', turn_id=None, turn_number=0), via=None, inner holds the file system=False, hop budget=None
- a blocking wait on the loop from that thread: success=True
- inside a thread started with no copy of the context: call bound=False, parent set=False, session of the call=None, current_session=None, via=None, inner holds the file system=False, hop budget=None

## What a relative path is for a verb, with no directory to resolve it from

- stat `from-the-body.txt`: success=False, kinds=['vfs.not_found'], rows=[]
- stat `./from-the-body.txt`: success=False, kinds=['vfs.not_found'], rows=[]
- stat `work/from-the-body.txt`: success=True, kinds=[], rows=['/work/from-the-body.txt']
- `Path('/work') / 'report.md'`: /work/report.md
