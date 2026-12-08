"""Probe J: what the shell's `grant` and `revoke` do for a caller that holds the posture alone.

The stdio caller of a served folder is `local_mcp`, which holds no grant. The
`cli` tool runs shell lines, and the shell has a `grant` program. This asks
whether such a caller can raise itself above a posture the config file sets.

Run from the repository root: uv run python <this file>
"""

from __future__ import annotations

import asyncio
import sqlite3
import tempfile
from pathlib import Path as OsPath

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage
from vfs.authority import Principal
from vfs.ops import GRANT_WRITE_OPS

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))


def grant_rows(database: str) -> list[tuple]:
    with sqlite3.connect(database) as connection:
        return connection.execute("SELECT principal_id, path_prefix, level FROM vfs_grants ORDER BY 2, 1").fetchall()


async def line(fs: AsyncVirtualFileSystem, text: str) -> None:
    ran = await fs.cli(text, authority=LOCAL)
    print(f"  $ {text}\n    exit={ran.exit_code} stdout={ran.stdout!r} stderr={ran.stderr!r}")


async def case(
    title: str,
    postures: dict[str, str],
    lines: list[str],
    *,
    permissions: str = "read_write",
    deny_ops: frozenset[str] = frozenset(),
    then: dict[str, str] | None = None,
    after: tuple[str, ...] = (),
) -> None:
    folder = tempfile.mkdtemp(prefix="probe-j-")
    database = str(OsPath(folder) / "storage.db")
    storage = SQLiteStorage(path=database)
    seed = [
        Entry(path="/policies/passwords.md", content="b\n", kind="file"),
        Entry(path="/runbooks/reset-mfa.md", content="c\n", kind="file"),
    ]
    await storage.write(entries=seed, parents=True, authority=SYSTEM)
    for path, level in postures.items():
        await storage.set_posture(path=path, posture=level, authority=SYSTEM)
    fs = AsyncVirtualFileSystem(storage=storage, permissions=permissions, deny_ops=deny_ops)
    print(f"\n{title}\n  postures: {postures}  mount permissions: {permissions}  masked: {sorted(deny_ops)}")
    for text in lines:
        await line(fs, text)
    for path, level in (then or {}).items():
        await storage.set_posture(path=path, posture=level, authority=SYSTEM)
    if then:
        print(f"  the config narrows: {then}")
    for text in after:
        await line(fs, text)
    print(f"  rows: {grant_rows(database)}")
    await storage.close()


async def main() -> None:
    await case(
        "1. The page's shape: / read_write, /policies read. The caller grants itself at /",
        {"/": "read_write", "/policies": "read"},
        [
            "echo x >> /policies/passwords.md",
            "grant / local_mcp read_write",
            "echo x >> /policies/passwords.md",
            "cat /policies/passwords.md",
        ],
    )
    await case(
        "2. / read_write, /policies none. The caller grants itself at /, then reads what the posture hid",
        {"/": "read_write", "/policies": "none"},
        ["cat /policies/passwords.md", "grant / local_mcp read_write", "cat /policies/passwords.md"],
    )
    await case(
        "3. The tutorial's shape: / read, /runbooks read_write. The caller grants itself where it holds read_write",
        {"/": "read", "/runbooks": "read_write"},
        [
            "grant /runbooks local_mcp read_write",
            "grant / local_mcp read_write",
            "grant /policies local_mcp read_write",
            "echo x >> /policies/passwords.md",
        ],
    )
    await case(
        "4. Shape 1 once more: the grant outlives the posture that allowed it",
        {"/": "read_write", "/policies": "read"},
        ["grant / local_mcp read_write"],
    )
    await case(
        "4b. The tutorial's shape: the caller grants itself under /runbooks, then the file takes /runbooks back",
        {"/": "read", "/runbooks": "read_write"},
        ["grant /runbooks local_mcp read_write"],
        then={"/runbooks": "read"},
        after=("echo x >> /runbooks/reset-mfa.md", "grants /runbooks"),
    )
    await case(
        "4c. The same with the grant-writing verbs masked on the mount",
        {"/": "read", "/runbooks": "read_write"},
        ["grant /runbooks local_mcp read_write", "revoke /runbooks local_mcp", "echo x >> /runbooks/reset-mfa.md"],
        deny_ops=GRANT_WRITE_OPS,
        then={"/runbooks": "read"},
        after=("echo x >> /runbooks/reset-mfa.md", "grants /runbooks"),
    )
    await case(
        "4d. Masked and read-only together",
        {"/": "read_write"},
        ["grant / local_mcp read_write", "echo x >> /runbooks/reset-mfa.md", "cat /runbooks/reset-mfa.md"],
        deny_ops=GRANT_WRITE_OPS,
        permissions="read",
    )
    await case(
        "5. Shape 1 under the read-only map",
        {"/": "read_write", "/policies": "read"},
        ["grant / local_mcp read_write", "echo x >> /policies/passwords.md"],
        permissions="read",
    )


asyncio.run(main())
