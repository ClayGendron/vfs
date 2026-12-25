# Output of what_a_replayed_create_leaves_a_session_held_to.py

Run on 2026-12-25 at `0b0dbfda` with `uv run python what_a_replayed_create_leaves_a_session_held_to.py`. The warnings on the default authority are left out.

```text
write
   stamps left: none: made True, kept True; the next write succeeds: True []; the file: "the session's own"
   stamps left: all: made True, kept True; the next write succeeds: False ['vfs.conflict.changed']; the file: 'by another, never shown\n'
   stamps left: only those with a vid: made True, kept True; the next write succeeds: False ['vfs.conflict.changed']; the file: 'by another, never shown\n'
write, the session was shown that nothing was there
   stamps left: none: made True, kept True; the next write succeeds: True []; the file: "the session's own"
   stamps left: all: made True, kept True; the next write succeeds: False ['vfs.conflict.changed']; the file: 'by another, never shown\n'
   stamps left: only those with a vid: made True, kept True; the next write succeeds: False ['vfs.conflict.changed']; the file: 'by another, never shown\n'
copy
   stamps left: none: made True, kept True; the next write succeeds: True []; the file: "the session's own"
   stamps left: all: made True, kept True; the next write succeeds: False ['vfs.conflict.changed']; the file: 'by another, never shown\n'
   stamps left: only those with a vid: made True, kept True; the next write succeeds: False ['vfs.conflict.changed']; the file: 'by another, never shown\n'
move
   stamps left: none: made True, kept True; the next write succeeds: True []; the file: "the session's own"
   stamps left: all: made True, kept True; the next write succeeds: False ['vfs.conflict.changed']; the file: 'by another, never shown\n'
   stamps left: only those with a vid: made True, kept True; the next write succeeds: False ['vfs.conflict.changed']; the file: 'by another, never shown\n'
delete
   stamps left: none: made True, kept True; the next write succeeds: False ['vfs.conflict.changed']; the file: 'by another, never shown\n'
   stamps left: all: made True, kept True; the next write succeeds: True []; the file: "the session's own"
   stamps left: only those with a vid: made True, kept True; the next write succeeds: False ['vfs.conflict.changed']; the file: 'by another, never shown\n'
```
