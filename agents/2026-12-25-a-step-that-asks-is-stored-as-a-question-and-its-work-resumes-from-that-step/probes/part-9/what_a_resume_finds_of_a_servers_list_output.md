# Output of `what_a_resume_finds_of_a_servers_list.py`

Run on 2026-12-25 at `0b0dbfda` with `uv run --no-sync python`, Python 3.13.

```text
== as today
  unchanged, connected, a walk due; exec as today: ok; lists 1, calls 1, claim rows 1
  another description, connected, a walk due; exec as today: vfs.conflict: Conflict: the tool changed while the call was prepared; read its manual again; lists 1, calls 0, claim rows 0
  gone, connected, a walk due; exec as today: vfs.not_found: Not found: tool not found; lists 1, calls 0, claim rows 0
  unchanged, connection lost; exec as today: ok; lists 1, calls 1, claim rows 1
  another description, connection lost; exec as today: vfs.conflict: Conflict: the tool changed while the call was prepared; read its manual again; lists 1, calls 0, claim rows 0
  gone, connection lost; exec as today: vfs.not_found: Not found: tool not found; lists 1, calls 0, claim rows 0
== ensure_fresh_snapshot
  unchanged, connected, a walk due; ensure_fresh_snapshot first: ok, the tool in the list then: the same; lists 1, calls 0
  another description, connected, a walk due; ensure_fresh_snapshot first: ok, the tool in the list then: another; lists 1, calls 0
  gone, connected, a walk due; ensure_fresh_snapshot first: ok, the tool in the list then: gone; lists 1, calls 0
  unchanged, connection lost; ensure_fresh_snapshot first: ok, the tool in the list then: the same; lists 0, calls 0
  another description, connection lost; ensure_fresh_snapshot first: ok, the tool in the list then: the same; lists 0, calls 0
  gone, connection lost; ensure_fresh_snapshot first: ok, the tool in the list then: the same; lists 0, calls 0
== ensure_current
  unchanged, connected, a walk due; ensure_current first: ok, the tool in the list then: the same; lists 1, calls 0
  another description, connected, a walk due; ensure_current first: ok, the tool in the list then: another; lists 1, calls 0
  gone, connected, a walk due; ensure_current first: ok, the tool in the list then: gone; lists 1, calls 0
  unchanged, connection lost; ensure_current first: ok, the tool in the list then: the same; lists 1, calls 0
  another description, connection lost; ensure_current first: ok, the tool in the list then: another; lists 1, calls 0
  gone, connection lost; ensure_current first: ok, the tool in the list then: gone; lists 1, calls 0
```
