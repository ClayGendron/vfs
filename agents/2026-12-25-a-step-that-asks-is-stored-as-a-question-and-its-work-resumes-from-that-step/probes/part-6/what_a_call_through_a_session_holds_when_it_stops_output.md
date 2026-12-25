# Output of what_a_call_through_a_session_holds_when_it_stops.py

Run on 2026-12-25 at `0b0dbfda` with `uv run python what_a_call_through_a_session_holds_when_it_stops.py`.

```text
== what _admit holds beside the arguments given, and the same call on a guard made anew
  edit of one: {'if_vid': 'str'}; TypeError: edit() got an unexpected keyword argument 'if_vid'
  edit of several: {'if_vids': 'dict'}; TypeError: edit() got an unexpected keyword argument 'if_vid'
  write of one: {'if_vid': 'str'}; TypeError: write() got an unexpected keyword argument 'if_vids'. Did you mean 'if_vid'?
  write of several: {'if_vids': 'dict'}; TypeError: write() got an unexpected keyword argument 'if_vids'. Did you mean 'if_vid'?
  delete of several: {'if_vids': 'dict'}; TypeError: delete() got an unexpected keyword argument 'if_vids'. Did you mean 'if_vid'?
  move of several: {'if_vids': 'dict'}; TypeError: move() got an unexpected keyword argument 'if_vids'. Did you mean 'if_vid'?
  restore: no vid; TypeError: restore() got an unexpected keyword argument 'if_vid'
  mkdir: no vid; is taken
  read: no vid; is taken
  tree: no vid; AttributeError: 'SessionGuard' object has no attribute 'tree'
  exec: no vid; AttributeError: 'SessionGuard' object has no attribute 'exec'
== a session that read the file again before the answer came
  the guard's own words where the vid it filled is old: vfs.conflict.changed
  the stored call on a guard with write_guard=True: vfs.conflict.changed; 0 call reached _admit
  the stored call on a guard with write_guard=False: vfs.conflict.changed; 1 call reached _admit
== a session removed, and another made under its name
  a change through the old handle succeeds: True ; the lives differ: True ; it is filed under the new one: True
```
