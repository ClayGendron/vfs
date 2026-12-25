Captured at `0b0dbfda` on 2026-12-25 by `timeout 280 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-7/round-1/what_two_older_pages_say_that_no_page_does.py`.

- pages of `documentation/` that hold 'directories leading to': 1; 'asyncpg' beside 'loop' on one line: 0
- `ls /` for ann shows {'path': '/eng', 'kind': 'directory', 'populated': "frozenset({'path', 'kind'})"}
- `ls /eng` for ann shows {'path': '/eng/specs', 'kind': 'directory', 'source': 'text', 'version': '1', 'vid': 'c5d6113470fda37dc5e5', 'created_at': '2026-12-25 03:51:58.078548', 'updated_at': '2026-12-25 03:51:58.078548', 'populated': "frozenset({'deleted_at', 'path', 'vid', 'source', 'mime_type', 'render_status', 'kind', 'version', 'updated_at', 'created_at', 'executable', 'content_hash', 'size_bytes'})"}
- a write of `/eng/new.md` by ann answers ['vfs.permission_denied']
- `ls /eng` with no name answers ['vfs.unauthenticated']
- one storage on Postgres, written through the asynchronous face: success True
- the same storage, read through the plain face, raises RuntimeError: Task ... attached to a different loop
- a storage of its own, read through the plain face: success True
