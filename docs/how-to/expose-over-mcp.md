<!--
DIÁTAXIS TYPE: How-to guide (task-oriented)
THE RULE: Assume competence. Steps to a goal. No "why" — link to Explanation.
-->

# How to expose VFS over MCP

Install the `mcp` extra alongside `vfs-py`:

```bash
pip install "vfs-py[mcp]"
```

## Build a router from a URL

`router_from_url` builds an `AsyncVirtualFileSystem` from a SQLAlchemy async URL (`sqlite+aiosqlite://...`, `postgresql+asyncpg://...`, or `postgresql+psycopg://...`) with an optional embedder spec (`hash[:dim]`, `model2vec[:model]`, or `openai:<model>[@dim]`):

```python
import asyncio
from vfs.mcp import router_from_url


async def main() -> None:
    fs = router_from_url("sqlite+aiosqlite:///:memory:", embedder="hash:64", posture="read")
    try:
        assert fs.mounts()[0].path == "/"
    finally:
        await fs.close()


asyncio.run(main())
```

## Start from one command with `vfs serve` or `python -m vfs.mcp`

```bash
# Stdio transport (default): requires --as, refuses --as system (exit 64)
# and refuses anonymously writable mounts unless --allow-open is passed (exit 78)
vfs serve --url sqlite+aiosqlite:///workspace.db --transport stdio --as alice --posture read --embedder hash:64
python -m vfs.mcp --url sqlite+aiosqlite:///workspace.db --transport stdio --as alice --posture read
```

### Claude Desktop configuration

```json
{
  "mcpServers": {
    "vfs": {
      "command": "vfs",
      "args": [
        "serve",
        "--url",
        "sqlite+aiosqlite:////path/to/workspace.db",
        "--transport",
        "stdio",
        "--as",
        "alice",
        "--posture",
        "read"
      ]
    }
  }
}
```

### Streamable HTTP with rotating RSA keys

Store database credentials in `VFS_URL` (never on the command line) and `OPENAI_API_KEY` in the environment when using `--embedder openai:...`:

```bash
export VFS_URL="postgresql+asyncpg://vfs:secret@db.internal:5432/vfs"
export VFS_JWT_ISSUER="https://issuer.example"
export VFS_JWT_AUDIENCE="https://files.example/mcp"

vfs serve \
  --transport http \
  --host 127.0.0.1 \
  --port 8000 \
  --public-key k2=/etc/vfs/keys/k2.pem \
  --public-key k1=/etc/vfs/keys/k1.pem \
  --leeway 30
```

HTTP serves `/mcp` (`cli` tool) and `/mcp/verbs` (structured verb tools), plus bounded `resources/read` (`vfs:///{+path}`) on both.

### Shell and index maintenance

`vfs sh` and `vfs rebuild` run on a bare `vfs-py` install without loading the `mcp` extra:

```bash
vfs sh --url sqlite+aiosqlite:///workspace.db --as alice --cwd /notes -c "ls -l"
vfs rebuild --url sqlite+aiosqlite:///workspace.db --embedder hash:64
vfs rebuild --url sqlite+aiosqlite:///workspace.db --embedder hash:64 --refresh
```

## Attest shared room membership over HTTP

A direct HTTP service bearer holding the exact scope `vfs:attest-members` can supply `params._meta["dev.vfs/members"]` on one request to run under the intersection of every listed member's rights and record `provenance="attested"` on file versions. Upgrade all serving replicas before issuing `vfs:attest-members` tokens.
