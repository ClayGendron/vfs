Captured at `0b0dbfda` on 2026-12-25 by `PYTHONPATH=. timeout 240 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_what_the_pages_block_leaves_and_quiets.py`.

### The levels a run of the page leaves in the process, with the root at DEBUG

- before: 0 of 9 at WARNING, the root at DEBUG; of the client loggers that test_leaks.py reads, 8 of 8 write at DEBUG
- after run_python_fences inside the helper: 0 of 9 at WARNING, the root at DEBUG; 8 of 8 write at DEBUG
- after run_python_fences as it is today: 9 of 9 at WARNING, the root at DEBUG; 1 of 8 write at DEBUG
- the string constants of the block are the nine names: True

### The same calls on both sides of the block

- the nine at DEBUG, sqlalchemy.engine: some records, 2 hold the body
- the nine at DEBUG, aiosqlite: some records, 2 hold the body
- the nine at DEBUG, openai: some records, 1 hold the body
- the nine at DEBUG, httpx: some records, 0 hold the body
- the nine at DEBUG, httpcore: some records, 0 hold the body
- the nine at DEBUG, httpx2: some records, 0 hold the body
- the nine at DEBUG, httpcore2: no records, 0 hold the body
- the nine at DEBUG, mcp: some records, 0 hold the body
- the nine at DEBUG, sse_starlette: some records, 1 hold the body
- after the block: 1 records, 0 hold the body
- after the helper: 0 of 9 at WARNING, the root at DEBUG
