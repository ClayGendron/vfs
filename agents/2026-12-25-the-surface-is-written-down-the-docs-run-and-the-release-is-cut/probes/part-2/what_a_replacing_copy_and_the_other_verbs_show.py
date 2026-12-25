"""Ask which of an agent's verbs show an entry's id: the three copies that lose every attempt, then all 23 verbs.

    uv run python what_a_replacing_copy_and_the_other_verbs_show.py            # the checkout
    uv run python what_a_replacing_copy_and_the_other_verbs_show.py --amended  # a scratch copy with the three new messages

In-memory SQLite, or the Postgres whose URL is in VFS_PROBE_POSTGRES_URL. An id is looked for in its 26 characters
and as a uuid. The scratch copy is removed and the checkout is not touched. Prints counts and states.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path as FilePath

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine
from ulid import ULID

import vfs
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal
from vfs.models import Entry
from vfs.ops import AGENT_OPS
from vfs.paths import Path
from vfs.storage.backends.database import topology
from vfs.storage.backends.postgres import PostgresStorage
from vfs.storage.protocol import ResolvedPair

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
URL = os.environ.get("VFS_PROBE_POSTGRES_URL")
MESSAGES = [
    ('f"a rival write changed {row.entry_id} under the copy"', '"a rival write changed a file under the copy"'),
    ('f"a rival write changed {src_id} under the replacing copy"',
     '"a rival write changed the source under the replacing copy"'),
    ('f"a rival write changed {occ_id} under the replacing copy"',
     '"a rival write changed the destination under the replacing copy"'),
]


def amended() -> int:
    """Run this file again over a copy of the package that holds the three new messages."""
    root = next(p for p in FilePath(__file__).resolve().parents if (p / "pyproject.toml").exists())
    with tempfile.TemporaryDirectory() as scratch:
        copy = FilePath(scratch) / "vfs"
        shutil.copytree(root / "src/vfs", copy, ignore=shutil.ignore_patterns("__pycache__"))
        name = copy / "storage/backends/database/topology.py"
        source = name.read_text()
        for old, new in MESSAGES:
            assert source.count(old) == 1, old
            source = source.replace(old, new)
        name.write_text(source)
        env = os.environ | {"PYTHONPATH": scratch, "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run([sys.executable, __file__], cwd=root, env=env, check=False, timeout=900).returncode


def shown(ids: set[str], body: str) -> int:
    lowered = body.lower()
    return sum(one in body or str(ULID.from_str(one).to_uuid()) in lowered for one in ids)


async def stored(storage: object) -> set[str]:
    entry = storage._host.tables.entry
    async with storage._host.session_factory() as session:
        return {str(one) for one in (await session.execute(select(entry.c.entry_id))).scalars()}


async def losing(storage: object, label: str, pair: tuple[str, str], *, replace: bool, bumped: str) -> None:
    """Copy *pair* while *bumped* gains a version on the copy's own session before each guarded read of it."""
    entry = storage._host.tables.entry
    name = "_read_guarded_body" if replace else "_copy_bodies"
    kept, tries = getattr(topology, name), 0
    async with storage._host.session_factory() as session:
        found = select(entry.c.entry_id).where(entry.c.path == bumped)
        target = str((await session.execute(found)).scalar_one())

    async def spied(session: object, tables: object, profile: object, third: object, *rest: object, **kw: object) -> object:
        nonlocal tries
        if not replace or str(third) == target:
            tries += 1
            stmt = entry.update().where(entry.c.path == bumped).values(version=entry.c.version + 1)
            await session.execute(stmt)
        return await kept(session, tables, profile, third, *rest, **kw)

    setattr(topology, name, spied)
    try:
        operation = ResolvedPair(src=Path(pair[0]), dest=Path(pair[1]))
        answer = await storage.copy(operations=[operation], replace=replace, authority=ADA)
    finally:
        setattr(topology, name, kept)
    [error] = answer.errors
    body = json.dumps(answer.to_payload(), default=str)
    said = re.sub(r"[0-7][0-9A-HJKMNP-TV-Z]{25}", "<26 characters>", error.message)
    path = any(one in error.message for one in pair)
    print(f"| {label} | {tries} | {error.kind.value}, retryable={error.retryable} "
          f"| {shown(await stored(storage), body)} | {path} | {said} |")


async def verbs(fs: AsyncVirtualFileSystem, storage: object) -> None:
    a, b, kw = "/w/a.md", "/w/b.md", {"authority": ADA}
    edge = {"source": a, "target": b, "edge_type": "cites"}
    calls = {
        "chmod": (lambda: fs.chmod(a, executable=True, **kw), lambda: fs.chmod("/no", executable=True, **kw)),
        "copy": (lambda: fs.copy(a, "/w/c.md", **kw), lambda: fs.copy(a, b, **kw)),
        "edit": (lambda: fs.edit(a, "ship", "send", **kw), lambda: fs.edit(a, "absent", "x", **kw)),
        "exec": (lambda: fs.exec("/bin/wc", ["-w"], stdin=b"one two\n", **kw), lambda: fs.exec("/no", **kw)),
        "glob": (lambda: fs.glob("/w/*.md", **kw), lambda: fs.glob(7, **kw)),
        "grant": (lambda: fs.grant("/w", "bob", "read", **kw), lambda: fs.grant(7, "bob", "read", **kw)),
        "grants": (lambda: fs.grants("/w", **kw), lambda: fs.grants(7, **kw)),
        "grep": (lambda: fs.grep("ship", **kw), lambda: fs.grep("(", **kw)),
        "ls": (lambda: fs.ls("/w", **kw), lambda: fs.ls("/no", **kw)),
        "mkdir": (lambda: fs.mkdir("/w/d", **kw), lambda: fs.mkdir("/w/d", **kw)),
        "mkedge": (lambda: fs.mkedge(**edge, **kw), lambda: fs.mkedge(**(edge | {"target": "/no"}), **kw)),
        "move": (lambda: fs.move("/w/c.md", "/w/e.md", **kw), lambda: fs.move("/no", "/w/x", **kw)),
        "delete": (lambda: fs.delete("/w/e.md", **kw), lambda: fs.delete("/no", **kw)),
        "restore": (lambda: fs.restore("/w/e.md", **kw), lambda: fs.restore("/no", **kw)),
        "read": (lambda: fs.read(a, **kw), lambda: fs.read("/no", **kw)),
        "revoke": (lambda: fs.revoke("/w", "bob", **kw), lambda: fs.revoke(7, "bob", **kw)),
        "search": (lambda: fs.search("ship", **kw), lambda: fs.search("", **kw)),
        "stat": (lambda: fs.stat(a, **kw), lambda: fs.stat("/no", **kw)),
        "traverse": (lambda: fs.traverse("outbound", a, **kw), lambda: fs.traverse("outbound", 7, **kw)),
        "tree": (lambda: fs.tree("/w", **kw), lambda: fs.tree("/no", **kw)),
        "versions": (lambda: fs.versions(a, **kw), lambda: fs.versions("/no", **kw)),
        "rmedge": (lambda: fs.rmedge(**edge, **kw), lambda: fs.rmedge(**(edge | {"edge_type": "fs"}), **kw)),
        "write": (lambda: fs.write(path="/w/n.md", content="x", **kw), lambda: fs.write(path="/no/n.md", content="x", **kw)),
    }
    print("\n## Every verb of AGENT_OPS, one plain call and one meant to be refused, as ada\n")
    print(f"- the table names each of the {len(AGENT_OPS)} and no other: {set(calls) == AGENT_OPS}\n")
    print("| Verb | The plain call | The other call | Its first kind | Ids in both payloads |\n|---|---|---|---|---|")
    total = 0
    for name, pair in calls.items():
        ids, answers = await stored(storage), []
        for call in pair:
            answers.append(await call())
        ids |= await stored(storage)
        found = sum(shown(ids, json.dumps(one.to_payload(), default=str)) for one in answers)
        total += found
        kind = answers[1].errors[0].kind.value if answers[1].errors else "none"
        words = ["success" if one.success else "refused" for one in answers]
        print(f"| {name} | {words[0]} | {words[1]} | {kind} | {found} |")
    print(f"\n- ids found in all: {total}")


async def main() -> None:
    checkout = "/home/user/vfs/src" in vfs.__file__
    print(f"# Ids shown by {'dev' if checkout else 'the scratch copy with three new messages'}, "
          f"on {'Postgres' if URL else 'in-memory SQLite'}\n")
    schema = f"vfs_p_{secrets.token_hex(4)}"
    admin = create_async_engine(URL) if URL else None
    if admin is not None:
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    storage = PostgresStorage(url=URL, schema=schema) if URL else InMemoryStorage()
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        files = {"/w/a.md": "ship a\n", "/w/b.md": "ship b\n", "/w/same.md": "ship a\n"}
        entries = [Entry(path=path, content=body) for path, body in files.items()]
        assert (await fs.write(entries, parents=True, authority=SYSTEM)).success
        assert (await fs.grant("/w", "ada", "read_write", authority=SYSTEM)).success
        assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
        print("## A copy that loses every attempt\n")
        print("| Copy, and what the rival changes | Tries | The refusal | Ids in it | A path in it | Its message |")
        print("|---|---|---|---|---|---|")
        await losing(storage, "to a new path, the source", ("/w/a.md", "/w/new.md"), replace=False, bumped="/w/a.md")
        await losing(storage, "replacing, the source", ("/w/a.md", "/w/b.md"), replace=True, bumped="/w/a.md")
        await losing(storage, "replacing, the destination", ("/w/a.md", "/w/same.md"), replace=True, bumped="/w/same.md")
        await verbs(fs, storage)
    finally:
        await fs.close()
        if admin is not None:
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()


if "--amended" in sys.argv:
    sys.exit(amended())
asyncio.run(main())
