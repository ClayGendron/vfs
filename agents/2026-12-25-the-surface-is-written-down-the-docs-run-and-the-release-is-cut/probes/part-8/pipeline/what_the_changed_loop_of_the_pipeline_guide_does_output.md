Captured at `0b0dbfda` on 2026-12-25 by `timeout 400 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-8/pipeline/what_the_changed_loop_of_the_pipeline_guide_does.py`, on the in-memory storage.

widest line of a cell: 61

## The page as written

cell 1:

cell 2:

cell 3:

cell 4:
write success: 1000 files (1000 created)
write success: 1000 files (1000 created)
write success: 500 files (500 created)

cell 5:
['vfs.replayed']
True

cell 6:
/tickets/00 vfs.wrong_kind
False


## Every send is refused

raised RuntimeError: write errors:
  ERROR: Unavailable — Retry shortly; the resource is temporarily unavailable. (retry: transient)
keys sent: ['tickets-2026-12-25-0', 'tickets-2026-12-25-0', 'tickets-2026-12-25-0', 'tickets-2026-12-25-0']
waits asked for: [1, 5, 25]
files stored: 0

## The first send lands and its reply is lost

write errors:
  INFO mount /: Replayed — This is the answer kept from the first time this call was sent with this key; nothing ran again. (retry: never)

write success: 1000 files (1000 created)
write success: 1000 files (1000 created)
write success: 500 files (500 created)

keys sent: ['tickets-2026-12-25-0', 'tickets-2026-12-25-0', 'tickets-2026-12-25-1', 'tickets-2026-12-25-2']
waits asked for: [1]
files stored: 2500

## The second batch is refused every time

raised RuntimeError: write errors:
  ERROR: Unavailable — Retry shortly; the resource is temporarily unavailable. (retry: transient)
keys sent: ['tickets-2026-12-25-0', 'tickets-2026-12-25-1', 'tickets-2026-12-25-1', 'tickets-2026-12-25-1', 'tickets-2026-12-25-1']
waits asked for: [1, 5, 25]
files stored: 1000
