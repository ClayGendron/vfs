# Output of what_a_replayed_change_leaves_a_session_held_to.py

Run on 2026-12-25 at `0b0dbfda` with `uv run python what_a_replayed_change_leaves_a_session_held_to.py`.

```text
delete, the replay leaves its stamps: True
   first (made, replayed) (True, False); second (True, True); the next write succeeds: True []; the file: "the session's own"
delete, the replay leaves its stamps: False
   first (made, replayed) (True, False); second (True, True); the next write succeeds: False ['vfs.conflict.changed']; the file: 'three, never shown\n'
move, the replay leaves its stamps: True
   first (made, replayed) (True, False); second (True, True); the next write succeeds: True []; the file: "the session's own"
move, the replay leaves its stamps: False
   first (made, replayed) (True, False); second (True, True); the next write succeeds: False ['vfs.conflict.changed']; the file: 'three, never shown\n'
a delete whose stamps were lost, then a write by the session
   ['vfs.conflict.changed'], and after one read of the path the write succeeds: True
```
