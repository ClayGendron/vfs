"""Whether a login role that is not a superuser may end a backend of its own with ``pg_terminate_backend``.

Run from the repository root with the leg's URL set:

    VFS_TEST_POSTGRES_URL=postgresql+asyncpg://... uv run python agents/2026-11-25-a-commit-whose-connection-drops-answers-in-doubt/probes/postgres_terminate_as_a_plain_role.py

Test 17 ends the writer's backend from a second connection made with the leg's own URL, so the role
that ends it is the role that owns it. The leg's role is a superuser. This probe makes a login role
``vfs_t_doubt`` with ``NOSUPERUSER`` and no membership in ``pg_signal_backend``, opens two sessions
as it, and from the first calls ``pg_terminate_backend(<the second's pid>, 5000)``. It prints the
role's attributes, what the call returned, whether the second session's next statement fails, and,
for contrast, what the same call answers for a backend of the superuser that made the role. The role
is dropped at the end, after its sessions are closed.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import sys
from urllib.parse import urlsplit, urlunsplit

import asyncpg

ROLE = "vfs_t_doubt"


async def main() -> int:
    url = os.environ.get("VFS_TEST_POSTGRES_URL")
    if not url:
        print("VFS_TEST_POSTGRES_URL is unset")
        return 2
    admin_dsn = url.replace("postgresql+asyncpg://", "postgresql://", 1)
    parts = urlsplit(admin_dsn)
    password = secrets.token_hex(16)
    plain_dsn = urlunsplit(parts._replace(netloc=f"{ROLE}:{password}@{parts.hostname}:{parts.port}"))
    admin = await asyncpg.connect(admin_dsn)
    print("server:", await admin.fetchval("SHOW server_version"))
    await admin.execute(f"DROP ROLE IF EXISTS {ROLE}")
    await admin.execute(f"CREATE ROLE {ROLE} LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB PASSWORD '{password}'")
    try:
        attributes = await admin.fetchrow(
            "SELECT rolsuper, pg_has_role($1, 'pg_signal_backend', 'MEMBER') AS signal FROM pg_roles WHERE rolname = $1",
            ROLE,
        )
        print("role:", ROLE, "superuser:", attributes["rolsuper"], "member of pg_signal_backend:", attributes["signal"])
        first = await asyncpg.connect(plain_dsn)
        second = await asyncpg.connect(plain_dsn)
        try:
            pid = await second.fetchval("SELECT pg_backend_pid()")
            print("as", await first.fetchval("SELECT current_user"), "ending own backend", pid)
            try:
                ended = await first.fetchval("SELECT pg_terminate_backend($1, 5000)", pid)
                print("pg_terminate_backend returned:", ended)
            except asyncpg.PostgresError as exc:
                print("pg_terminate_backend raised:", type(exc).__name__, exc.sqlstate, exc)
            try:
                await second.fetchval("SELECT 1")
                print("the ended session's next statement: succeeded")
            except Exception as exc:
                print("the ended session's next statement raised:", type(exc).__name__, exc)
            alive = await admin.fetchval("SELECT count(*) FROM pg_stat_activity WHERE pid = $1", pid)
            print("backends left with that pid:", alive)
            superuser_pid = await admin.fetchval("SELECT pg_backend_pid()")
            try:
                ended = await first.fetchval("SELECT pg_terminate_backend($1, 5000)", superuser_pid)
                print("ending a superuser's backend returned:", ended)
            except asyncpg.PostgresError as exc:
                print("ending a superuser's backend raised:", type(exc).__name__, exc.sqlstate, exc)
        finally:
            await first.close()
            if not second.is_closed():
                second.terminate()
    finally:
        await admin.execute("SELECT pg_terminate_backend(pid, 5000) FROM pg_stat_activity WHERE usename = $1", ROLE)
        await admin.execute(f"DROP ROLE IF EXISTS {ROLE}")
        print(
            "role left after the drop:", await admin.fetchval("SELECT count(*) FROM pg_roles WHERE rolname = $1", ROLE)
        )
        await admin.close()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
