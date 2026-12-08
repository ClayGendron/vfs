"""Probe B: what the root mount's permission map `read` refuses, to whom, and what still writes.

Run from the repository root: uv run python <this file>
"""

from __future__ import annotations

import asyncio
import sqlite3
import sys
import tempfile
from pathlib import Path as OsPath

sys.path.insert(0, ".")

from vfs import AsyncVirtualFileSystem, Authority, Entry, SQLiteStorage  # noqa: E402
from vfs.authority import Principal  # noqa: E402
from vfs.ops import ALL_OPS, WRITE_GATED_OPS  # noqa: E402
from vfs.paths import Path  # noqa: E402

SYSTEM = Authority.system()
LOCAL = Authority.of(Principal("local_mcp", kind="service"))
ANON = Authority.anonymous()


def kinds(outcome) -> str:
    found = [f"{e.kind.value}:{e.message}" for e in outcome.errors]
    return f"success={outcome.success} {found}"


def rows(database: str, sql: str) -> list[tuple]:
    with sqlite3.connect(database) as connection:
        return connection.execute(sql).fetchall()


async def changing_calls(fs: AsyncVirtualFileSystem, who: Authority) -> dict[str, str]:
    """One call of every write-gated verb, each at a path it could act on."""
    out: dict[str, str] = {}
    out["write"] = kinds(await fs.write(path="/policies/new.md", content="n\n", authority=who))
    out["write over"] = kinds(await fs.write(path="/policies/mfa.md", content="n\n", authority=who))
    out["write append"] = kinds(await fs.write(path="/policies/mfa.md", content="n\n", append=True, authority=who))
    out["edit"] = kinds(await fs.edit(path="/policies/mfa.md", old="a", new="b", authority=who))
    out["mkdir"] = kinds(await fs.mkdir("/made", authority=who))
    out["delete"] = kinds(await fs.delete(path="/policies/mfa.md", authority=who))
    out["restore"] = kinds(await fs.restore(path="/.vfs/trash/gone.md", authority=who))
    out["destroy"] = kinds(await fs.destroy("/.vfs/trash", authority=who))
    out["destroy one"] = kinds(await fs.destroy("/.vfs/trash/gone.md", authority=who))
    out["move"] = kinds(await fs.move(src="/policies/mfa.md", dest="/policies/moved.md", authority=who))
    out["copy"] = kinds(await fs.copy(src="/policies/mfa.md", dest="/policies/copied.md", authority=who))
    out["chmod"] = kinds(await fs.chmod(path="/policies/mfa.md", executable=True, authority=who))
    out["mkedge"] = kinds(await fs.mkedge(source="/policies/mfa.md", target="/runbooks/reset-mfa.md", edge_type="cites", authority=who))
    out["rmedge"] = kinds(await fs.rmedge(source="/policies/mfa.md", target="/runbooks/reset-mfa.md", edge_type="cites", authority=who))
    out["grant"] = kinds(await fs.grant("/policies", "ada", "read_write", authority=who))
    out["revoke"] = kinds(await fs.revoke("/policies", "ada", authority=who))
    out["set_posture"] = kinds(await fs.set_posture("/", "read_write", authority=who))
    out["add_member"] = kinds(await fs.add_member("group:eng", "ada", authority=who))
    out["remove_member"] = kinds(await fs.remove_member("group:eng", "ada", authority=who))
    return out


async def main() -> None:
    folder = tempfile.mkdtemp(prefix="probe-b-")
    database = str(OsPath(folder) / "storage.db")
    storage = SQLiteStorage(path=database)
    seed = [
        Entry(path="/policies/mfa.md", content="a policy text\n", kind="file"),
        Entry(path="/policies/passwords.md", content="b\n", kind="file"),
        Entry(path="/runbooks/reset-mfa.md", content="c\n", kind="file"),
        Entry(path="/gone.md", content="g\n", kind="file"),
    ]
    await storage.write(entries=seed, parents=True, authority=SYSTEM)
    await storage.delete(paths=[Path("/gone.md")], authority=SYSTEM)
    fs = AsyncVirtualFileSystem(storage=storage, permissions="read")
    print("WRITE_GATED_OPS:", sorted(WRITE_GATED_OPS))
    print("not gated:", sorted(ALL_OPS - WRITE_GATED_OPS))
    print("stored posture at /:", rows(database, "SELECT principal_id, path_prefix, level FROM vfs_grants"))
    print("the storage declares:", sorted(storage.capabilities()))
    print("the file system declares the same under the map:", sorted(fs.capabilities()) == sorted(storage.capabilities()))
    print("exec declared:", "exec" in storage.capabilities())

    before = rows(database, "SELECT path, version, content_hash, executable, deleted_at IS NOT NULL FROM vfs_entries ORDER BY path, id")
    grants_before = rows(database, "SELECT * FROM vfs_grants")
    for name, who in (("local_mcp", LOCAL), ("anonymous", ANON), ("system", SYSTEM)):
        print(f"\n1. Every write-gated verb through the file system as {name}, root permissions='read'")
        for verb, answer in (await changing_calls(fs, who)).items():
            print(f"  {verb}: {answer}")
    after = rows(database, "SELECT path, version, content_hash, executable, deleted_at IS NOT NULL FROM vfs_entries ORDER BY path, id")
    print("\n  entries unchanged:", before == after, " grants unchanged:", grants_before == rows(database, "SELECT * FROM vfs_grants"))

    print("\n2. Reads still answer")
    print("  read:", kinds(await fs.read("/policies/mfa.md", authority=LOCAL)))
    print("  grep:", kinds(await fs.grep("policy text", authority=LOCAL)))
    print("  grants:", kinds(await fs.grants("/", authority=LOCAL)))
    print("  ls:", kinds(await fs.ls(path="/", authority=LOCAL)))

    print("\n3. Shell lines as local_mcp")
    lines = [
        "echo 'Passphrases are allowed.' >> /policies/passwords.md",
        "echo x > /policies/new.md",
        "rm /policies/mfa.md",
        "mv /policies/mfa.md /policies/moved.md",
        "cp /policies/mfa.md /policies/copied.md",
        "mkdir /made",
        "touch /policies/touched.md",
        "chmod +x /policies/mfa.md",
        "sed -i s/a/b/ /policies/mfa.md",
        "edit /policies/mfa.md a b",
        "grant /policies ada read_write",
        "revoke /policies ada",
        "mkedge -t cites /policies/mfa.md /runbooks/reset-mfa.md",
        "cat /policies/mfa.md",
        "grants /",
    ]
    for line in lines:
        ran = await fs.cli(line, authority=LOCAL)
        print(f"  $ {line}\n    exit={ran.exit_code} success={ran.success} stdout={ran.stdout!r} stderr={ran.stderr!r}")
        print(f"    errors={[(e.kind.value, e.severity.value) for e in ran.errors]}")
    print("  entries unchanged:", before == rows(database, "SELECT path, version, content_hash, executable, deleted_at IS NOT NULL FROM vfs_entries ORDER BY path, id"))

    print("\n4. A direct storage call does not pass the mount's permission map: the pass still writes")
    direct = await storage.write(entries=[Entry(path="/policies/from-disk.md", content="d\n", kind="file")], parents=True, authority=SYSTEM)
    print("  storage.write as system:", kinds(direct))
    gone = await storage.delete(paths=[Path("/policies/from-disk.md")], cascade=True, authority=SYSTEM)
    print("  storage.delete as system:", kinds(gone))
    posture = await storage.set_posture(path=Path("/runbooks"), posture="read_write", authority=SYSTEM)
    print("  storage.set_posture as system:", kinds(posture))
    print("  write to /runbooks through the file system as local_mcp, stored posture read_write:",
          kinds(await fs.write(path="/runbooks/reset-mfa.md", content="x\n", authority=LOCAL)))

    print("\n5. The map can be put on and taken off a running file system")
    open_fs = AsyncVirtualFileSystem(storage=SQLiteStorage(path=str(OsPath(folder) / "second.db")))
    print("  before:", kinds(await open_fs.write(path="/a.md", content="a\n", authority=LOCAL)))
    await open_fs.update_mount("/", permissions="read", authority=SYSTEM)
    print("  after update_mount('/', permissions='read'):", kinds(await open_fs.write(path="/a.md", content="b\n", authority=LOCAL)))
    try:
        await open_fs.update_mount("/", permissions="read_write", authority=LOCAL)
        print("  local_mcp loosened the map: allowed")
    except Exception as exc:  # noqa: BLE001
        print("  local_mcp loosening the map:", type(exc).__name__, exc)
    await open_fs.close()
    await fs.close()


asyncio.run(main())
