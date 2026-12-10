# Probe outputs at `dev` commit `4cfbc4a`

All probes were executed against `/home/antigravity/ClayGendron/vfs` on branch `specs/policy-part-1-and-mcp-serving` (`4cfbc4a`) using `uv run python` (CPython 3.13.18 in `.venv`).

## 1. Environment, `pyproject.toml`, live signatures, and layer ladder (`probe_env_and_tree.py`)

Command: `timeout 30 env PYTHONPATH=. uv run python agents/2026-12-10-vfs-serve-and-router-from-url-start-a-server-from-one-command/probes/probe_env_and_tree.py`

Observed facts:

- **Core dependencies (`pyproject.toml:34-42`):** `pydantic>=2.0`, `sqlalchemy[asyncio]>=2.0`, `aiosqlite>=0.20`, `unidiff>=0.7`, `pyyaml>=6.0.3`, `python-ulid>=3.1.0`, `sqlite-vec>=0.1.6`. Neither `click` nor `typer` is in core dependencies or optional extras.
- **`[project.scripts]`:** absent (`None`).
- **Installed packages in `.venv`:** `mcp_types`, `jwt`, `openai`, `model2vec`, `asyncpg`, `psycopg`, `click` (transitive only via `huggingface_hub`, `httpx`, `scipy` — verified via `importlib.metadata.distributions()`). Not installed: `typer`, `mcp`, `uvicorn`, `starlette`.
- **Live constructor signatures:**
  - `SQLiteStorage(self, *, path: str | os.PathLike[str], engine_arguments=None, schema=None, name='database', description=None, trash_days=90, replay_hours=24, grep_wall_seconds=10.0, search_wall_seconds=10.0, glob_wall_seconds=10.0, embedder=None, native_embedding=None, embed_concurrency=4, embed_timeout_seconds=120.0, ranker=None, renderers=None, render_limits=None, posture='read_write')`
  - `PostgresStorage(self, *, url: str | URL, ..., schema=None, ..., embedder=None, ..., posture='read_write')`
  - `DatabaseStorage(self, *, url: str | URL, ..., schema=None, ..., embedder=None, ..., posture='read_write')`
  - `InMemoryStorage(self, *, name='memory', description='In-memory storage', trash_days=90, replay_hours=24, grep_wall_seconds=10.0, glob_wall_seconds=10.0, embedder=None)` — note: defaults `embedder` to `HashEmbeddingProvider()` and exposes neither `posture` nor `engine_arguments`.
  - `AsyncVirtualFileSystem(self, *, name=None, title=None, description=None, storage=None, permissions='read_write', deny_ops=(), no_overlay=False, hop_budget=16, close_timeout=10.0, rerankers=(BM25Rerank(),), default_authority=None, shell_budgets=None)` — exposes neither `workdir`, `verifier`, `rebuild`, nor `refresh`.
  - `VirtualFileSystem` — synchronous thread-owning facade with identical `__init__` parameters; incompatible with `serve()`, which requires `AsyncVirtualFileSystem`.
  - `HashEmbeddingProvider(self, dimension: int = 64, *, executor=None)` (note: class name is `HashEmbeddingProvider`, not `HashingEmbeddingProvider`).
  - `Model2VecEmbeddingProvider(self, model=None, *, model_name='minishlab/potion-base-8M', executor=None)`.
  - `OpenAIEmbeddingProvider(self, client, model='text-embedding-3-small', dimensions=None)`.
  - `LangChainEmbeddingProvider(self, embeddings, *, model_id: str, dimension=None)`.
- **Index maintenance methods:** `AsyncVirtualFileSystem` has neither `rebuild` nor `refresh` (`False`, `False`); `DatabaseStorage.rebuild(self) -> Maintenance` and `DatabaseStorage.refresh(self) -> Maintenance` implement `SupportsRebuild`.
- **`AsyncVirtualFileSystem.cli` with `Authority.system()`:** returns `Run(success=False, exit_code=2, errors=[(ErrorKind.invalid, "Invalid: a line never runs as the system actor; name the caller's authority")])`. With `Authority.anonymous()`: `success=True, exit_code=0, stdout='hi\n'`.
- **Layer ladder simulation (`tests/lint/test_code_shape.py`):** placing `("vfs.url",)` below `("vfs.mcp",)`, `("vfs.cli",)` above `("vfs.mcp",)`, and `("vfs.mcp.__main__",)` above `("vfs.cli",)` (all below `("vfs",)`) produced:
  - `shape_faults: []`
  - `ladder_faults: []` (with unchanged `UPWARD_IMPORT_ALLOWANCE`)
  - `adapter_boundary_faults: []` (importing storages via `vfs.storage.backends`, never `vfs.storage.backends.database`)
- **Stderr logging default:** `logging.lastResort` is `<_StderrHandler <stderr> (WARNING)>` with `stream is sys.stderr` and level `30`, so warnings from `vfs.mcp` and `vfs.storage.backends.database.engine` route to `stderr` without calling `logging.basicConfig` (which `tests/lint/test_code_shape.py:719-720` forbids under `src/vfs/`).

## 2. SQLAlchemy URL parsing, password masking, storage construction, and embedder specs (`probe_url_and_embedders.py`)

Command: `timeout 30 env PYTHONPATH=. uv run python agents/2026-12-10-vfs-serve-and-router-from-url-start-a-server-from-one-command/probes/probe_url_and_embedders.py`

Observed facts:

- **`make_url` driver/backend parsing and masking:**
  - `sqlite+aiosqlite:///relative.db` -> `backend='sqlite', driver='aiosqlite', db='relative.db', query={}`
  - `sqlite+aiosqlite:////tmp/abs.db` -> `backend='sqlite', driver='aiosqlite', db='/tmp/abs.db', query={}`
  - `sqlite+aiosqlite:///:memory:` -> `backend='sqlite', driver='aiosqlite', db=':memory:', query={}`
  - `sqlite+aiosqlite://` -> `backend='sqlite', driver='aiosqlite', db=None, query={}`
  - `sqlite+aiosqlite:///file::memory:?uri=true` -> `backend='sqlite', driver='aiosqlite', db='file::memory:', query={'uri': 'true'}`
  - `sqlite+aiosqlite:///x.db?timeout=30` -> `backend='sqlite', driver='aiosqlite', db='x.db', query={'timeout': '30'}`
  - `sqlite:///sync.db` -> `backend='sqlite', driver='pysqlite'` (sync!)
  - `postgresql+asyncpg://app:s3cr3t_pw@db.example.com:5432/vfs` -> `backend='postgresql', driver='asyncpg'`, `render_as_string(hide_password=True)` masks password to `app:***@db.example.com:5432/vfs`.
  - `postgresql+psycopg://app:s3cr3t_pw@db.example.com/vfs` -> `backend='postgresql', driver='psycopg'`, masked `app:***@db.example.com/vfs`.
  - `postgresql://app:s3cr3t_pw@db.example.com/vfs` -> `backend='postgresql', driver='psycopg2'` (sync!).
  - `not_a_url_with_s3cr3t_pw` -> `ArgumentError('Could not parse SQLAlchemy URL from given URL string')` (`leaks_secret=False`).
  - `postgresql+asyncpg://app:s3cr3t_pw@db:badport/vfs` -> `ValueError("invalid literal for int() with base 10: 'badport'")` (`leaks_secret=False`).
- **Storage construction:**
  - `DatabaseStorage` constructed cleanly with zero I/O on `sqlite+aiosqlite` (file, `:memory:`, empty, URI query), `postgresql+asyncpg`, and `postgresql+psycopg`, all resolving tuned profiles (`search` in `capabilities()`).
  - Bare `sqlite:///...` raised `InvalidRequestError: The asyncio extension requires an async driver to be used. The loaded 'pysqlite' is not async.`
  - Bare `postgresql://...` raised `ModuleNotFoundError: No module named 'psycopg2'`.
  - `PostgresStorage` accepted both `postgresql+asyncpg://` and `postgresql+psycopg://` with `schema='vfs'`.
  - `SQLiteStorage(path=..., posture='none')` constructed cleanly; `InMemoryStorage()` injected `HashEmbeddingProvider` automatically.
- **Embedder spec parsing and `model_id` parity:**
  - `hash` -> `hash/blake2b-tokens-bigrams@64` (equals `HashEmbeddingProvider().model_id`).
  - `hash:128` -> `hash/blake2b-tokens-bigrams@128` (equals `HashEmbeddingProvider(128).model_id`).
  - `openai:text-embedding-3-small@1024` without `OPENAI_API_KEY` -> `ValueError("openai embedder requires the OPENAI_API_KEY environment variable")`.
  - `openai:text-embedding-3-small@1024` with `OPENAI_API_KEY` -> `openai/text-embedding-3-small@1024` (equals `OpenAIEmbeddingProvider(client, "text-embedding-3-small", dimensions=1024).model_id`).
  - `openai:text-embedding-3-small` with `OPENAI_API_KEY` -> `openai/text-embedding-3-small@1536` (equals `OpenAIEmbeddingProvider(client, "text-embedding-3-small").model_id`).
  - Malformed specs (`""`, `"unknown:x"`, `"hash:0"`, `"hash:-5"`, `"hash:abc"`, `"openai:"`, `"openai:@1024"`, `"openai:text-embedding-3-small@bad"`, `"openai:text-embedding-3-small@0"`) all raised `ValueError` naming the issue and valid schemes.

## 3. CLI prototype, exit codes, import isolation, and lifecycle (`probe_cli_prototype.py`)

Command: `timeout 30 env PYTHONPATH=. uv run python agents/2026-12-10-vfs-serve-and-router-from-url-start-a-server-from-one-command/probes/probe_cli_prototype.py`

Observed facts:

- **Import isolation (fresh subprocess with `mcp`, `mcp_types`, `jwt`, `starlette`, `uvicorn`, `vfs.mcp` poisoned to `None`):** importing `vfs`, `sqlalchemy.engine.make_url`, and `vfs.storage.backends` loaded `[]` (zero MCP/JWT/ASGI modules).
- **End-to-end `router_from_url` + `sh` + `rebuild` on a real SQLite file:**
  - Seed write succeeded and closed cleanly with zero `ResourceWarning`.
  - `sh` one-shot (`cat hello.md`, `cwd=/notes`, `--as alice`): `code=0, stdout='hello world\n', stderr=''`.
  - `sh --as system`: `code=64 (EX_USAGE), stdout='', stderr='vfs sh: --as system is refused: serving and shell commands never run as the system actor'`.
  - `sh` REPL (`ls /notes`, `cat /notes/hello.md`, `exit`): `code=0, stdout='hello.md\nhello world\n', stderr=''`.
  - `rebuild`: `code=0, stdout='rebuilt', stderr=''`.
- **Startup refusals:**
  - `serve --as system` rejected with exit `64` (`EX_USAGE`) and `serve_calls=0`.
  - Seeded SQLite DB (default `posture='read_write'`) showed open row `('/', 'read_write')`, refusing without `--allow-open` with exit `78` (`EX_CONFIG`) and `serve_calls=0`.
- **Password masking on invalid URL:** `router_from_url("postgresql+asyncpg://admin:Sup3rS3cr3t!@db:notaport/vfs")` raised `ValueError('invalid database URL')` with `leaks_secret=False`.
- **Parser error exit code:** `_CliParser` overriding `argparse.ArgumentParser.error` exited `64` (`EX_USAGE`) to `stderr` with zero bytes written to `stdout`.
