Captured at `0b0dbfda` on 2026-12-25 by `timeout 180 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-7/the_search_notebook_in_public_names.py`.

- written: True 4
- rebuild: True
- type: Ranking ; paths: ['/src/queue.py', '/runbooks/restart.md', '/runbooks/rollback.md']
- fields of a hit: ['path', 'kind', 'content', 'data', 'source', 'render_status', 'content_hash', 'mime_type', 'size_bytes', 'executable', 'version', 'vid', 'created_at', 'updated_at', 'deleted_at', 'range_start', 'range_length', 'range_verified', 'can_read', 'can_write', 'populated', 'score', 'regions', 'region_count']
- region: 1 4 preview 1 4 'def **drain**(**queue**):\n    """Empty **the** **queue** **before** a **restart**."""\n 
- text of the answer:
    /src/queue.py  #1
    /src/queue.py:1-4
    > def **drain**(**queue**):
    >     """Empty **the** **queue** **before** a **restart**."""
    >     while **queue**:
    >         **queue**.pop()
    /runbooks/restart.md  #2
    /runbooks/restart.md:1-4
    > # **Restart** a service
    >
    > **Drain** **the** **queue** **before** **the** **restart**.
    > **The**n **restart** one host at a time.
    /runbooks/rollback.md  #3
    /runbooks/rollback.md:1-4
    > # Roll back a release
    >
    > A rollback restores **the** last good release.
    > **Drain** **the** **queue** first.
- scoped to py: ['/src/queue.py']
- found before a second rebuild: ['/notes/lantern.md', '/runbooks/rollback.md', '/src/queue.py', '/runbooks/restart.md', '/policies/access.md', '/bin/timeout', '/bin/kill', '/bin/trap']
- lexical_stats: None
- across two mounts: ['/src/queue.py', '/docs/queue.md', '/runbooks/restart.md', '/runbooks/rollback.md', '/policies/access.md']
