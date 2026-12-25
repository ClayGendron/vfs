Captured at `0b0dbfda` on 2026-12-25 by `timeout 200 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-8/what_a_notebook_and_a_pipeline_meet.py`, and then with the word `postgres`.

## A cell, whose loop is running

- plain face, two calls, warnings heard: [('RuntimeWarning', 'VirtualFileSystem.write called on a thread whose event loop is running; the call blocks that loop until it returns. In a notebook cell that is expected and this is the one notice; inside async code use AsyncVirtualFileSystem.')]
- `await` on the plain face: TypeError: object Rows[EntryRow] can't be used in 'await' expression
- plain face after close: Backend unavailable: the filesystem is closed
- async face with `await`: write success: 1 file
- `asyncio.run` in a cell: RuntimeError: asyncio.run() cannot be called from a running event loop
- async face with no `await`: coroutine

## One async file system under two loops, in memory

- first `asyncio.run`: True
- second `asyncio.run` on the same file system: served, "success=False errors=[('vfs.unavailable', 'Unavailable: read failed: no such table: vfs_entries')]"

## One async file system under two loops, on a SQLite file

- first `asyncio.run`: True
- second `asyncio.run` on the same file system: served, 'success=True errors=[]'

## A pipeline

- batch 0 of 1,000 from a generator: write success: 1000 files (1000 created) (statements 30)
- batch 1 of 1,000 from a generator: write success: 1000 files (1000 created) (statements 32)
- a batch of 10, statements: 24
- the same batch and key again: (True, [('vfs.replayed', 'info')], 1)
- another batch under that key: (False, [('vfs.invalid', 'Invalid: request_key was sent before with other arguments, and a key names one call')])
- a key with no caller named: (False, [('vfs.invalid', 'Invalid: write request_key needs a named caller: the anonymous caller is shared by everyone')])
- one bad entry: (False, [('/tickets/2026', 'vfs.wrong_kind', False)], False)
- the same bodies with no key: write success: 10 files (10 unchanged)

## One async file system under two loops, on Postgres

- first `asyncio.run`: True
- second `asyncio.run` on the same file system: cb() at /usr/local/lib/python3.13/asyncio/base_events.py:181]> got Future <Future pending cb=[BaseProtocol._on_waiter_completed()]> attached to a different loop
