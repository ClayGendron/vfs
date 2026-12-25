Captured at `0b0dbfda` on 2026-12-25 by `PYTHONPATH=. timeout 240 uv run python agents/2026-12-25-the-surface-is-written-down-the-docs-run-and-the-release-is-cut/probes/part-9/part_9_which_library_loggers_hold_a_body.py`.

### One text embedded through OpenAI's SDK

- httpcore.connection DEBUG: holds none of them
- httpcore.http11 DEBUG: holds a reply's header
- httpx INFO: holds the URL
- openai._base_client DEBUG: holds a reply's header, the URL, the text

### One read served over HTTP

- aiosqlite DEBUG: holds the body
- httpx2 INFO: holds none of them
- mcp.server.lowlevel.server DEBUG: holds none of them
- mcp.server.runner DEBUG: holds none of them
- mcp.server.streamable_http DEBUG: holds none of them
- mcp.server.streamable_http INFO: holds the session's id
- mcp.server.streamable_http_manager DEBUG: holds none of them
- mcp.server.streamable_http_manager INFO: holds the session's id
- sse_starlette.sse DEBUG: holds the body

