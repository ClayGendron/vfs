"""Probe F: the other mechanism weighed for --read-only, a mask of the changing verbs on the root mount.

Run from the repository root: uv run python <this file>
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile

sys.path.insert(0, ".")

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage  # noqa: E402
from vfs.authority import Principal  # noqa: E402
from vfs.ops import WRITE_GATED_OPS  # noqa: E402

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))


async def main() -> None:
    folder = tempfile.mkdtemp(prefix="probe-f-")
    storage = SQLiteStorage(path=os.path.join(folder, "s.db"))
    await storage.write(entries=[Entry(path="/policies/mfa.md", content="a\n", kind="file")], parents=True, authority=SYSTEM)
    for label, arguments in (
        ("deny_ops alone", {"deny_ops": WRITE_GATED_OPS}),
        ("permissions='read' alone", {"permissions": "read"}),
        ("both", {"deny_ops": WRITE_GATED_OPS, "permissions": "read"}),
    ):
        fs = AsyncVirtualFileSystem(storage=storage, **arguments)
        print(f"\n{label}")
        print("  capabilities:", sorted(fs.capabilities()))
        wrote = await fs.write(path="/policies/mfa.md", content="b\n", authority=LOCAL)
        print("  write:", [(e.kind.value, e.message) for e in wrote.errors])
        granted = await fs.grant("/policies", "ada", "read", authority=SYSTEM)
        print("  grant as system:", [(e.kind.value, e.message) for e in granted.errors])
        for line in ("echo x >> /policies/mfa.md", "rm /policies/mfa.md", "grant /policies ada read", "mkdir /made"):
            ran = await fs.cli(line, authority=LOCAL)
            print(f"  $ {line} -> exit={ran.exit_code} stderr={ran.stderr!r} isfailed={not ran.success}")
        # A file system does not own a storage it is one of three on here; detach without closing it.
        fs._mounts.clear()
    await storage.close()


asyncio.run(main())
