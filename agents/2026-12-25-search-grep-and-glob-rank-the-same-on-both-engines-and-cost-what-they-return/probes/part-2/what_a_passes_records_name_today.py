"""What the records of rebuild name today: a refused text and drift beneath a hidden folder, and a damaged body."""

from __future__ import annotations

import asyncio
import tempfile

from sqlalchemy import delete, insert, select, text, update
from tests.support.embedding_doubles import InputRefusedError
from ulid import ULID

from vfs import AsyncVirtualFileSystem, Authority, Entry, InMemoryStorage, Principal, SQLiteStorage
from vfs.embedding import HashEmbeddingProvider

SYSTEM, ANN = Authority.system(), Authority.of(Principal("ann"))


class Quoting(HashEmbeddingProvider):
    """Refuses a request that holds the word ZEBRA, and quotes the text in its refusal, as some services do."""

    async def embed_documents(self, texts):  # noqa: ANN001, ANN201
        for item in texts:
            if "ZEBRA" in item:
                error = InputRefusedError(400)
                error.args = (f"input refused near: {item.strip()!r}",)
                raise error
        return await super().embed_documents(texts)


def show(title, records):  # noqa: ANN001, ANN201
    print(f"\n## {title}")
    for e in records:
        print(f"- {e.kind.value} {e.severity.value} path={e.path} source={e.source}")
        print(f"  - message: {e.message}")
        print(f"  - data: {e.data}")


async def refused_and_drifted() -> None:
    kb = InMemoryStorage(embedder=Quoting())
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    await fs.add_mount(kb, "/kb", posture="read_write", authority=SYSTEM)
    await fs.write(
        [Entry(path="/kb/hr/pay.md", content="ZEBRA salary 90000\n"), Entry(path="/kb/open.md", content="plain\n")],
        parents=True,
        authority=SYSTEM,
    )
    await fs.set_posture("/kb/hr", "none", authority=SYSTEM)
    read = await fs.read("/kb/hr/pay.md", authority=ANN)
    print(f"- ann reads /kb/hr/pay.md: {[str(e.kind) for e in read.errors]}")
    t = kb._host.tables
    async with kb._host.engine.begin() as conn:
        victim = (await conn.execute(select(t.entry.c.entry_id).where(t.entry.c.path == "/hr/pay.md"))).scalar_one()
        await conn.execute(delete(t.segments).where(t.segments.c.segment == "hr", t.segments.c.entry_id == victim))
        await conn.execute(delete(t.edges).where(t.edges.c.target_id == victim, t.edges.c.edge_type == "fs"))
        await conn.execute(insert(t.segments), [{"segment": "gone-name", "entry_id": str(ULID())}])
    built = (await kb.rebuild()).with_mount("/kb")
    print(f"- the pass: success={built.success}")
    show("The records of rebuild on a mount at /kb, after with_mount", built.errors)
    asked = await kb.rungs_at(paths=[e.path.without_mount("/kb") for e in built.errors if e.path], authority=ANN)
    print(f"\n- rungs_at for ann at the named paths: {asked.rungs}")
    await fs.close()


async def damaged() -> None:
    with tempfile.TemporaryDirectory() as folder:
        storage = SQLiteStorage(path=f"{folder}/a.db")
        await storage.write(entries=[Entry(path="/secret.md", content="salary 90000\n")], authority=SYSTEM)
        t = storage._host.tables
        async with storage._host.engine.begin() as conn:
            await conn.execute(update(t.content).values(content=text("CAST(x'73616c617279203930303030ff' AS TEXT)")))
        built = await storage.rebuild()
        show("The record of rebuild over a body the driver cannot decode", built.errors)
        await storage.close()


async def damaged_chunk() -> None:
    print("\n## A stored chunk the driver cannot decode, met by the embed step\n")
    with tempfile.TemporaryDirectory() as folder:
        storage = SQLiteStorage(path=f"{folder}/a.db")
        await storage.write(entries=[Entry(path="/secret.md", content="salary 90000\n")], authority=SYSTEM)
        assert (await storage.rebuild()).success
        t = storage._host.tables
        async with storage._host.engine.begin() as conn:
            await conn.execute(update(t.chunks).values(content=text("CAST(x'73616c617279203930303030ff' AS TEXT)")))
        await storage.close()
        storage = SQLiteStorage(path=f"{folder}/a.db", embedder=HashEmbeddingProvider())
        try:
            built = await storage.rebuild()
            print(f"- answered: {[(e.kind.value, e.message) for e in built.errors]}")
        except Exception as exc:  # noqa: BLE001
            print(f"- RAISED {type(exc).__name__}: {str(exc)[:110]}")
        await storage.close()


print("# What a pass's records name today\n\nOutput of this probe at `0b0dbfda`, in memory and on a SQLite file.\n")
asyncio.run(refused_and_drifted())
asyncio.run(damaged())
asyncio.run(damaged_chunk())
