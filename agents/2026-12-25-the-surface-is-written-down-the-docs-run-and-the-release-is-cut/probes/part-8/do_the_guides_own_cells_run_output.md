Captured at `0b0dbfda` on 2026-12-25 by `timeout 280 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-8/do_the_guides_own_cells_run.py`, on the in-memory storage.

### Cell 1


### Cell 2


### Cell 3

write success: 1000 files (1000 created)
write success: 1000 files (1000 created)
write success: 500 files (500 created)

### Cell 4

['vfs.replayed'] True

### Cell 5

/tickets/00 vfs.wrong_kind
False

Read me.
Read me.
### On standard error

/home/user/vfs/agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-8/do_the_guides_own_cells_run.py:86: RuntimeWarning: VirtualFileSystem.write called on a thread whose event loop is running; the call blocks that loop until it returns. In a notebook cell that is expected and this is the one notice; inside async code use AsyncVirtualFileSystem.
  plain.write(path="/notes.md", content="Read me.")
