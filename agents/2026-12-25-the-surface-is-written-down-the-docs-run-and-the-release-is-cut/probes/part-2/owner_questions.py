"""Ask the vfs on the import path who owns a row, what each read selects, and where an entry's id shows.

Run as it stands it asks the checkout. `with_the_owner_served.py` runs it again over a scratch copy that serves the owner.
The engine is in-memory SQLite, or the Postgres whose URL is in VFS_PROBE_POSTGRES_URL. Prints counts and states.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import secrets

from sqlalchemy import Engine, event, select, text
from sqlalchemy.ext.asyncio import create_async_engine

import vfs
from vfs import AsyncVirtualFileSystem, Authority, InMemoryStorage, Principal
from vfs.models import Edge, Entry
from vfs.models.entry import EntryRow
from vfs.paths import TRASH_ROOT, Path
from vfs.storage.backends.database import topology
from vfs.storage.protocol import ResolvedPair
from vfs.storage.backends.postgres import PostgresStorage

SYSTEM = Authority.system()
ADA = Authority.of(Principal("ada"))
CAROL = Authority.of(Principal("carol"))
URL = os.environ.get("VFS_PROBE_POSTGRES_URL")
SERVED = "owner_id" in EntryRow.model_fields
SEEN: list[str] = []


@event.listens_for(Engine, "before_cursor_execute")
def _seen(_c: object, _cur: object, statement: str, *_rest: object) -> None:
    head = statement.lstrip().upper()
    if not head.startswith(("ANALYZE", "PRAGMA")) and "sqlite_stat1" not in statement and "vfs_statistics" not in statement:
        SEEN.append(statement)


def say(label: str, value: object) -> None:
    print(f"- {label}: {value}")


def owner_of(row: EntryRow) -> str:
    if "owner_id" not in row.populated:
        return "not in the mask"
    return repr(getattr(row, "owner_id", None))


def reads(storage: object, who: Authority, columns: frozenset[str] | None) -> dict[str, object]:
    kw = {"columns": columns, "authority": who}
    return {
        "read": lambda: storage.read(path=Path("/w/carol.md"), **kw),
        "stat": lambda: storage.stat(path=Path("/w/carol.md"), **kw),
        "ls": lambda: storage.ls(path=Path("/w"), **kw),
        "tree": lambda: storage.tree(path=Path("/w"), **kw),
        "glob": lambda: storage.glob(patterns=("/w/*.md",), **kw),
        "grep": lambda: storage.grep(pattern="ship", globs=("/w/*.md",), **kw),
        "search": lambda: storage.search(query="ship", limit=5, globs=("/w/*.md",), **kw),
        "traverse": lambda: storage.traverse(method="outbound", path=Path("/w/nobody.md"), depth=1, **kw),
    }


async def world(storage: object) -> None:
    entries = [
        Entry(path="/w/carol.md", content="ship it\n", owner_id="carol"),
        Entry(path="/w/nobody.md", content="ship too\n"),
        Entry(path="/l/carol.md", content="ship it\n", owner_id="carol"),
        Entry(path="/r/deep/ada.md", content="ship it\n", owner_id="carol"),
    ]
    assert (await storage.write(entries=entries, parents=True, authority=SYSTEM)).success
    edge = Edge(source="/w/nobody.md", target="/w/carol.md", edge_type="cites")
    assert (await storage.mkedge(edges=[edge], authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    for path, level in (("/w", "read_write"), ("/l", "list"), ("/r/deep", "read")):
        assert (await storage.grant(path=Path(path), principal="ada", level=level, authority=SYSTEM)).success
    await storage.rebuild()


async def by_verb(storage: object) -> None:
    print("\n## Each read verb: the owner it reports, its statements, and a column selected twice\n")
    print("| Verb | Caller | columns=None | {owner_id} | {kind} | statements None/owner/kind | labels ending __1 |")
    print("|---|---|---|---|---|---|---|")
    for name in reads(storage, SYSTEM, None):
        for who, called in ((SYSTEM, "system"), (ADA, "ada")):
            told, counts, twice = [], [], 0
            await reads(storage, who, None)[name]()
            for columns in (None, frozenset({"owner_id"}), frozenset({"kind"})):
                SEEN.clear()
                answer = await reads(storage, who, columns)[name]()
                counts.append(len(SEEN))
                twice += sum(1 for one in SEEN if re.search(r"owner_id__\d", one))
                rows = answer.nodes if name == "traverse" else answer.rows
                row = next((r for r in rows if str(r.path) == "/w/carol.md"), None)
                told.append("no row" if row is None else owner_of(row))
            print(f"| {name} | {called} | {' | '.join(told)} | {'/'.join(map(str, counts))} | {twice} |")


async def masks(storage: object) -> None:
    print("\n## Rows that show less\n")
    only = frozenset({"owner_id"})
    for label, path, who in (
        ("a row ada may list", "/l/carol.md", ADA),
        ("a road directory", "/r", ADA),
        ("the trash head", TRASH_ROOT, SYSTEM),
        ("a file no one owns", "/w/nobody.md", ADA),
    ):
        for columns in (None, only):
            answer = await storage.stat(path=Path(path), columns=columns, authority=who)
            row = answer.rows[0] if answer.rows else None
            shown = [str(e.kind) for e in answer.errors] if row is None else f"{owner_of(row)}; {len(row.populated)} in the mask"
            say(f"stat of {label}, columns={'None' if columns is None else sorted(columns)}", shown)
    assert (await storage.write(entries=[Entry(path="/w/gone.md", content="x", owner_id="carol")], authority=SYSTEM)).success
    changed = await storage.delete(path=Path("/w/gone.md"), authority=ADA)
    say("the row of a delete", owner_of(changed.rows[0]))
    trashed = await storage.stat(path=Path(f"{TRASH_ROOT}/w/gone.md"), authority=ADA)
    say("stat of the deleted file in the trash", owner_of(trashed.rows[0]) if trashed.rows else trashed.errors)
    made = await storage.write(entries=[Entry(path="/w/mine.md", content="x")], authority=ADA)
    say("the row of a write", owner_of(made.rows[0]))
    await storage.write(entries=[Entry(path="/w/mine.md", content="y")], authority=ADA)
    listed = await storage.versions(path=Path("/w/mine.md"), authority=ADA)
    say("the first row of versions", owner_of(listed.rows[0]))


async def lost_copy(storage: object, ids: object) -> None:
    print("\n## A copy that loses every attempt\n")
    host = storage._host
    entry = host.tables.entry

    async def rival() -> None:
        # The rival commits on the copy's own session on SQLite, whose one writer admits no second.
        session = CURRENT[-1]
        await session.execute(entry.update().where(entry.c.path == "/w/carol.md").values(version=entry.c.version + 1))

    CURRENT: list[object] = []
    kept = topology._copy_bodies

    async def spied(session: object, *args: object, **kwargs: object) -> object:
        CURRENT.append(session)
        await rival()
        return await kept(session, *args, **kwargs)

    topology._copy_bodies = spied
    try:
        answer = await storage.copy(operations=[_pair("/w/carol.md", "/w/copy.md")], authority=ADA)
    finally:
        topology._copy_bodies = kept
    said = answer.errors[0]
    say("attempts", len(CURRENT))
    say("the refusal", (str(said.kind), said.retryable))
    say("its message holds the id of a stored entry", any(i in said.message for i in await ids()))
    say("its message", re.sub(r"[0-7][0-9A-HJKMNP-TV-Z]{25}", "<26 characters of an id>", said.message))


def _pair(src: str, dest: str) -> object:
    return ResolvedPair(src=Path(src), dest=Path(dest))


async def leaks(fs: AsyncVirtualFileSystem, ids: object) -> None:
    print("\n## Ids in the payload of each routed verb, one success and one refusal, as ada\n")
    a, kw = "/w/carol.md", {"authority": ADA}
    calls = {
        "stat": (fs.stat, (a,), ("/no",)),
        "read": (fs.read, (a,), ("/no",)),
        "ls": (fs.ls, ("/w",), ("/no",)),
        "tree": (fs.tree, ("/w",), ("/no",)),
        "glob": (fs.glob, ("*.md",), ("[",)),
        "grep": (fs.grep, ("ship",), ("(",)),
        "versions": (fs.versions, (a,), ("/no",)),
        "copy": (fs.copy, (a, "/w/c2.md"), (a, "/w/nobody.md")),
        "move": (fs.move, ("/w/c2.md", "/w/c3.md"), ("/no", "/w/x")),
        "mkdir": (fs.mkdir, ("/w/d",), ("/w/d",)),
        "delete": (fs.delete, ("/w/c3.md",), ("/no",)),
        "restore": (fs.restore, ("/w/c3.md",), ("/no",)),
        "chmod": (fs.chmod, (a, True), ("/no", True)),
    }
    found: dict[str, int] = {}
    for name, (verb, good, bad) in calls.items():
        before = await ids()
        texts = []
        for args in (good, bad):
            extra = {"executable": args[1]} if name == "chmod" else {}
            answer = await verb(*(args[:1] if name == "chmod" else args), **extra, **kw)
            texts.append((answer.success, json.dumps(answer.to_payload(), default=str)))
        known = before | await ids()
        found[name] = sum(one in body for one in known for _ok, body in texts)
        print(f"| {name} | {[ok for ok, _ in texts]} | {found[name]} |")
    say("ids found in all", sum(found.values()))


async def fronts(storage: object) -> None:
    print("\n## The router, the shell and MCP\n")
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        child = InMemoryStorage()
        await fs.add_mount(child, "/w/m", authority=SYSTEM)
        assert (await fs.set_posture("/bin", "read", authority=SYSTEM)).success
        for path, owner in (("/w/odd name.md", "Ada Lovelace"), ("/w/dash.md", "-"), ("/w/root.md", "root")):
            assert (await fs.write(entries=[Entry(path=path, content="x", owner_id=owner)], authority=SYSTEM)).success
        for label, call in (
            ("stat", fs.stat("/w/m", authority=SYSTEM)),
            ("ls", fs.ls("/w", authority=SYSTEM)),
            ("tree", fs.tree("/w", authority=SYSTEM)),
            ("glob", fs.glob("/w/*", authority=SYSTEM)),
        ):
            row = next(r for r in (await call).rows if str(r.path) == "/w/m")
            say(f"a mount point by {label}", owner_of(row))
        for path in ("/bin", "/bin/ls", "/dev/null", "/trash", "/tmp", "/mcp", "/home"):
            answer = await fs.stat(path, authority=ADA)
            say(f"stat {path}", owner_of(answer.rows[0]) if answer.rows else [str(e.kind) for e in answer.errors])
        for line in ("ls -l /w", "stat -c %U /w/carol.md", "stat /w/carol.md"):
            ran = await fs.cli(line, authority=ADA)
            say(f"`{line}`", (ran.exit_code, ran.stdout, ran.stderr))
        from vfs.mcp.reply import to_call_tool_result

        listed = await fs.ls("/w", authority=ADA)
        reply = to_call_tool_result(listed, revision="2025-11-25")
        rows = reply.structured_content["rows"] if hasattr(reply, "structured_content") else reply.structuredContent["rows"]
        say("a row of ls over MCP, its keys", sorted(rows[0]))
        say("the owners it names", [row.get("owner_id") for row in rows])
        named = next((row for row in rows if row.get("owner_id")), {})
        lean = {k: v for k, v in named.items() if k != "owner_id"} | {"populated": [n for n in named.get("populated", []) if n != "owner_id"]}
        added = len(json.dumps(named, separators=(",", ":"))) - len(json.dumps(lean, separators=(",", ":")))
        say("bytes the owner adds to one such row, past the id itself", added - len(named["owner_id"]) if named else "no row names one")
        say("the text over MCP", repr(reply.content[0].text[:80]))
        tables = storage._host.tables

        async def ids() -> set[str]:
            async with storage._host.session_factory() as session:
                return {row for row in (await session.execute(select(tables.entry.c.entry_id))).scalars()}

        await lost_copy(storage, ids)
        await leaks(fs, ids)
    finally:
        await fs.close()


async def ten_thousand(storage: object) -> None:
    print("\n## A batch of 10,000 paths, stat as ada\n")
    paths = [Path(f"/w/b/{n:05}.md") for n in range(10_000)]
    assert (await storage.write(entries=[Entry(path=p, content="x", owner_id="carol") for p in paths], parents=True, authority=SYSTEM)).success
    for columns in (None, frozenset({"owner_id"}), frozenset({"kind"})):
        SEEN.clear()
        answer = await storage.stat(paths=paths, columns=columns, authority=ADA)
        owned = sum(1 for r in answer.rows if getattr(r, "owner_id", None) == "carol")
        say(f"columns={None if columns is None else sorted(columns)}", f"{len(SEEN)} statements, {len(answer.rows)} rows, {owned} name carol")


async def main() -> None:
    schema = f"vfs_p_{secrets.token_hex(4)}"
    print(f"# The owner {'served by the scratch copy' if SERVED else 'on dev'}, on {'Postgres' if URL else 'in-memory SQLite'}\n")
    say("the package asked is the checkout's", "/home/user/vfs/src" in vfs.__file__)
    if URL is None:
        storage = InMemoryStorage()
    else:
        admin = create_async_engine(URL)
        async with admin.begin() as conn:
            await conn.execute(text(f'CREATE SCHEMA "{schema}"'))
        storage = PostgresStorage(url=URL, schema=schema)
    try:
        await world(storage)
        await by_verb(storage)
        await masks(storage)
        await ten_thousand(storage)
        await fronts(storage)
    finally:
        if URL is not None:
            async with admin.begin() as conn:
                await conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
            await admin.dispose()


asyncio.run(main())
