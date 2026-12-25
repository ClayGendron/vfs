# Output of `what_a_stopped_thing_holds_back.py`

Run on 2026-12-25 at `0b0dbfda` with `PYTHONPATH=. uv run --no-sync python`, Python 3.13.

```text
== today: an edge at a connected server's tool, which a policy denies
  vfs.permission_denied.policy; rows of the tool's anchor before 0, after 1
== a stopped thing, the check in `_admit` alone
  mkedge at a tool: vfs.unavailable; statements 3; bodies run []; admitted []
  rmedge at a tool: vfs.unavailable; statements 2; bodies run []; admitted []
  traverse from a connected tool: vfs.unavailable; statements 2; bodies run []; admitted []
  exec of a connected tool: succeeded; statements 2; bodies run []; admitted []
  exec of a tool: vfs.unavailable; statements 2; bodies run []; admitted []
  exec of a shipped word: vfs.unavailable; statements 2; bodies run []; admitted []
  cli of a builtin: succeeded; statements 2; bodies run []; admitted []
  clean: 30 of 37
== the check in `_admit` and `_exec_core`, as first written
  mkedge at a tool: vfs.unavailable; statements 3; bodies run []; admitted []
  rmedge at a tool: vfs.unavailable; statements 2; bodies run []; admitted []
  traverse from a connected tool: vfs.unavailable; statements 2; bodies run []; admitted []
  cli of a builtin: succeeded; statements 2; bodies run []; admitted []
  clean: 33 of 37
== the check in `cli`, in the walk and in the batch of edges too
  clean: 37 of 37
== two writes at once beneath one thing; the second waits in its policy while the first stops
  the check made first only: the thing stopped True; the waiting write answered success; its file is there True
  the check made first and last: the thing stopped True; the waiting write answered vfs.unavailable; its file is there False
== a tool no policy is typed for, whose entry is being read when the thing stops
  count, the check made first only: bodies run ['count']; success
  count, the check made just before the body too: bodies run []; vfs.unavailable
  plain, the check made first only: bodies run ['plain']; success
  plain, the check made just before the body too: bodies run []; vfs.unavailable
== a change made beside the one that asks, while its preview is read
  refusal() read once: the other write True; the thing stopped True; the asking write answered vfs.unavailable
  refusal() read a second time: the other write True; the thing stopped False; the asking write answered vfs.permission_denied.policy
```
