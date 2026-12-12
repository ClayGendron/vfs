# Prior art: single-command MCP launchers, Python CLI design, exit codes, and URL dispatch

Surveyed on 2026-12-10 to inform Milestone 1.6 (`vfs serve`, `python -m vfs.mcp`, and `router_from_url`, roadmap story M2 / D24).

## 1. Single-command MCP launchers and host configurations

MCP clients launch local stdio servers by spawning one command with fixed argv and environment variables, and connect to remote Streamable HTTP servers by URL:

- **Claude Desktop (`claude_desktop_config.json`)** configures `mcpServers.<name>` with `{"command": "vfs", "args": ["serve", "--url", "sqlite+aiosqlite:///...", "--transport", "stdio", "--as", "me"], "env": {"OPENAI_API_KEY": "..."}}` (or `"command": "uvx", "args": ["--from", "vfs-py[mcp]", "vfs", "serve", ...]` / `"command": "python", "args": ["-m", "vfs.mcp", ...]`).
- **OpenAI Codex CLI (`~/.codex/config.toml`)** uses `[mcp_servers.<name>]` with `command`, `args`, and `env` for stdio, or `url` + `bearer_token_env_var` for Streamable HTTP.
- **Cursor (`.cursor/mcp.json`)** uses the same `mcpServers` JSON structure (`command`, `args`, `env`) for stdio and `url` + `headers` for Streamable HTTP.
- **LangGraph (`langchain-mcp-adapters`)** spawns stdio servers via `StdioServerParameters(command=..., args=..., env=...)` and connects to HTTP servers via `{"transport": "streamable_http", "url": "http://127.0.0.1:8000/mcp", "headers": {"Authorization": "Bearer ..."}}`.

Two entry points serve all four hosts: a `[project.scripts]` console script (`vfs = "vfs.cli:main"`) for direct PATH and `uvx` invocation, and `python -m vfs.mcp` (`src/vfs/mcp/__main__.py`) for virtual environments where the interpreter is pinned explicitly (common in Claude Desktop and systemd units where `PATH` does not include `.venv/bin`). Shipping `python -m vfs.mcp` as a thin wrapper forwarding to `vfs.cli` (`serve`) avoids flag drift between the two entry points.

## 2. Stdio stdout hygiene

Every revision of the Model Context Protocol stdio transport (`2024-11-05` through `2026-07-28`) specifies that:

- The server reads newline-delimited JSON-RPC 2.0 messages from `stdin` and writes **only** newline-delimited JSON-RPC 2.0 messages to `stdout`.
- Messages MUST NOT contain embedded newlines, and the server MUST NOT write anything to `stdout` that is not a valid MCP message (no startup banner, no `print()`, no log lines, no stack traces).
- Diagnostic output, startup refusals, warnings, and logs go exclusively to `stderr`.

Reference servers (`modelcontextprotocol/servers`, `mcp-server-sqlite`, `mcp-server-fetch`, `fastmcp`) enforce this by directing all CLI error text and logging to `sys.stderr`. In `vfs`, this aligns with two existing repo invariants: ruff rule `T20` (`pyproject.toml:124`) and `tests/lint/test_code_shape.py:704-721` ban every call to `print()` and every root-logger configuration under `src/vfs/`, while Python's `logging.lastResort` handler already routes `WARNING` and above to `sys.stderr` (`probes/output.md` §1).

## 3. CLI parsing: stdlib `argparse` vs `click` / `typer`

| Criterion | stdlib `argparse` | `click` | `typer` |
|---|---|---|---|
| Added core dependency | None | Adds `click` to core wheel | Adds `typer`, `click`, `typing-extensions` |
| Works without `[mcp]` extra | Always | Only if promoted to core | Only if promoted to core |
| Exit code control | Subclass `error()` -> `64` (`EX_USAGE`) | Defaults to `2`; requires custom `UsageError` override | Same as `click` |
| Startup latency | ~1–2 ms | ~15–25 ms | ~40–60 ms |
| Subcommands (`serve`, `sh`, `rebuild`) | Native `add_subparsers` | Native `@click.group` | Native `Typer()` |
| Stream injection for unit tests | Native (no globals patched) | `CliRunner` (mutates `sys.stdout`/`stderr`) | `CliRunner` |

`pyproject.toml:34-42` carries seven core dependencies and intentionally excludes `click` and `typer` (`probes/output.md` §1 verified `click` is present in `.venv` solely as a transitive dependency of optional/dev packages `huggingface_hub`, `httpx`, and `scipy`). Because M2 criterion 4 requires `vfs --help`, `vfs sh`, and `vfs rebuild` to work on a bare `vfs-py` install with zero optional extras, stdlib `argparse` is the right choice: zero new dependencies, minimal startup overhead for `vfs sh -c`, full control over `EX_USAGE = 64` and `stderr` routing, and easy in-process testing without global stdio patching.

## 4. Exit codes (`sysexits.h`)

BSD `sysexits.h` (adopted by Sendmail, Postfix, OpenSSH tools, and Python's `os` module on POSIX) separates operator invocation errors from environment/configuration refusals:

- `0` (`EX_OK`): normal completion (including `--help`, `--version`, clean `SIGINT`/`SIGTERM` shutdown of `serve`, clean `rebuild`, and exit-0 `sh`).
- `64` (`EX_USAGE`): command-line syntax or usage error — bad flags, missing required arguments, invalid flag combinations (e.g. HTTP-only flags on `--transport stdio`, or `--as` on `--transport http`), invalid `--cwd`, invalid `--as` principal, and `--as system`.
- `78` (`EX_CONFIG`): configuration or environment refusal — starting `vfs serve` against an open mount without `--allow-open`, missing optional extra (`vfs-py[mcp]`, `vfs-py[postgres]`, `vfs-py[openai]`, `vfs-py[embed-local]`), invalid database URL or sync driver, malformed `--embedder` spec or missing `OPENAI_API_KEY`, unreadable or invalid JWT public key file / `PyJWTVerifier` config, or a root storage that does not support `rebuild`.
- `1`: operational/runtime failure (e.g., `rebuild` returning `success=False`, startup storage inspection `RuntimeError` such as unreachable DB).
- For `vfs sh`: exits with the executed shell line's `Run.exit_code` (`0`, `1`, `2`, `124`, `127`, `137`, etc.) after arguments and router construction succeed; exits `64` or `78` on pre-execution usage or configuration errors.

Because `os.EX_USAGE` and `os.EX_CONFIG` are not defined on Windows, defining `EX_OK: Final = 0`, `EX_USAGE: Final = 64`, and `EX_CONFIG: Final = 78` directly as integer constants guarantees cross-platform behavior. Overriding `argparse.ArgumentParser.error()` to write to `stderr` and raise `SystemExit(EX_USAGE)` eliminates `argparse`'s default exit code `2` so every CLI usage failure reports `64` consistently.

## 5. Secret and credential hygiene in CLIs

Production CLIs (`psql`, `alembic`, `uvicorn`, `aws`, `kubectl`, `gh`) follow four rules to avoid leaking secrets into `ps`, shell history, error traces, or logs:

1. **Environment variables for connection strings and API keys.** Accept `VFS_URL` (beside `--url`) so Postgres passwords never have to appear in argv/`ps`, and resolve `OPENAI_API_KEY` solely from the environment (matching roadmap E3 criterion 2) with no `--openai-api-key` CLI flag.
2. **Files (never inline blobs) for cryptographic keys.** `--public-key PATH` (or `KID=PATH`) and `VFS_JWT_PUBLIC_KEY_FILE` read PEM bytes from disk; inline PEM text is never accepted on the command line, and key bytes are never echoed on parse failure (matching `PyJWTVerifier`'s existing invariant at `src/vfs/mcp/auth.py:145-156`).
3. **Never echo raw database URLs in exceptions or stderr.** SQLAlchemy's `URL.render_as_string(hide_password=True)` replaces passwords with `***`, and `src/vfs/storage/backends/database/drivers.py:104-106` already omits the URL from dialect errors. Wrapping `make_url(...)` failures with `raise ValueError("invalid database URL") from None` guarantees no malformed URL containing a password escapes via `ArgumentError` or chained tracebacks (`probes/output.md` §2–§3).
4. **Never pass `default_authority=Authority.system()` to a serving router.** `vfs serve --as system` and `vfs sh --as system` are refused immediately at argument validation (`EX_USAGE = 64`) before touching storage or `serve()`.

## 6. SQLAlchemy URL parsing and storage dispatch

SQLAlchemy 2.0's `sqlalchemy.engine.make_url` parses `URL` and `str` inputs cleanly without importing drivers or opening connections (`probes/output.md` §2):

- `url.get_backend_name()` returns the canonical dialect (`"sqlite"`, `"postgresql"`, etc.).
- `url.get_driver_name()` returns the resolved DBAPI driver (`"aiosqlite"` vs default sync `"pysqlite"` for SQLite; `"asyncpg"` or `"psycopg"` vs default sync `"psycopg2"` for PostgreSQL).
- `DatabaseStorage(url=...)` calls `create_async_engine`, which requires an async driver: passing bare `sqlite:///x.db` raises `InvalidRequestError` ("loaded 'pysqlite' is not async") and bare `postgresql://...` raises `ModuleNotFoundError: No module named 'psycopg2'` (`probes/output.md` §2). Validating the async driver up front in `router_from_url` turns both into clear, password-free `ValueError` messages naming `sqlite+aiosqlite://`, `postgresql+asyncpg://`, and `postgresql+psycopg://`.
- For SQLite URLs carrying query parameters (such as `?timeout=30` or `?uri=true&mode=ro`) or in-memory spellings (`:memory:`, empty database, `file::memory:?uri=true`), `DatabaseStorage(url=parsed, ...)` preserves query options, honors `embedder=None` and `posture=`, and applies SQLite's `StaticPool` single-connection policy automatically (`src/vfs/storage/backends/database/drivers.py:172-177`, `src/vfs/storage/backends/sqlite.py:8-9`). For plain file SQLite URLs with no query options, `SQLiteStorage(path=parsed.database, ...)` constructs the exact named backend.
- For PostgreSQL async URLs (`postgresql+asyncpg://...`, `postgresql+psycopg://...`), `PostgresStorage(url=parsed, schema=schema, ...)` enforces the Postgres dialect and handles schema provisioning.
- For any other SQLAlchemy dialect, `DatabaseStorage(url=parsed, ...)` falls onto the `GENERIC` floor (logging its one warning and withholding `search`, per `AGENTS.md`).
