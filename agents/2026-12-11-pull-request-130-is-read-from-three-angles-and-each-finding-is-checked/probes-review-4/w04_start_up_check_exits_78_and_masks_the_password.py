"""C6: `vfs sh`, `vfs rebuild` and `vfs serve` open the database once at start; a refusal exits 78 in one line, password masked.

Eleven Postgres URLs that cannot be served (refused port, unknown option on asyncpg and psycopg, bad ssl and sslmode,
non-numeric options, an unresolvable host, a missing socket, a broken URL), each under the three commands. No
server is needed: every URL fails before a statement runs. HOLDS when the exit is 78, stderr is one line, and no
form of the password (raw, URL-encoded) appears.
Run from the worktree: uv run --no-sync python <this file>
"""
import io

from vfs import cli

SECRETS = ["s3cr@t", "s3cr%40t", "hunter2", "p%20w", "p w"]
URLS = [
    "postgresql+asyncpg://u:s3cr%40t@127.0.0.1:1/db",
    "postgresql+asyncpg://u:hunter2@127.0.0.1:1/db?ssl=bogus",
    "postgresql+asyncpg://u:hunter2@127.0.0.1:1/db?command_timeout=abc",
    "postgresql+asyncpg://u:hunter2@127.0.0.1:1/db?bogus_opt=1",
    "postgresql+psycopg://u:hunter2@127.0.0.1:1/db?bogus_opt=1",
    "postgresql+psycopg://u:s3cr%40t@127.0.0.1:1/db",
    "postgresql+asyncpg://u:hunter2@[::1:1/db",
    "postgresql+asyncpg://u:p%20w@nonexistent.invalid:5432/db",
    "postgresql+psycopg://u:hunter2@127.0.0.1:1/db?sslmode=bogus",
    "postgresql+asyncpg://u:hunter2@127.0.0.1:1/db?statement_cache_size=x&ssl=require",
    "postgresql+asyncpg://u:hunter2@/db?host=/nonexistent/sock",
]
broken = 0
for url in URLS:
    for argv in (["sh", "--url", url, "-c", "echo hi"], ["rebuild", "--url", url], ["serve", "--url", url, "--as", "alice", "--posture", "read"]):
        out, err = io.StringIO(), io.StringIO()
        code = cli._run(argv, stdout=out, stderr=err, stdin=io.StringIO(""))
        text = err.getvalue() + out.getvalue()
        leaked = [s for s in SECRETS if s in text]
        ok = code == 78 and not leaked and text.count("\n") == 1 and not out.getvalue()
        broken += not ok
        print(f"{'HOLDS ' if ok else 'BROKEN'}: {argv[0]} {url[:60]}: exit {code}, leaked {leaked}: {err.getvalue().strip()[:110]!r}")
print(f"total: {broken} broken")
