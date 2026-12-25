"""Walk the steps of the documents guide on today's tree, and print what each answers.

With the word ``postgres`` it runs on the server of the ground rules, in a schema of its own that it drops.
"""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from tests.support.documents import docx_bytes, encrypted_pdf_bytes, pdf_bytes, pptx_bytes, xlsx_bytes  # noqa: E402
from vfs import AsyncVirtualFileSystem, Entry, InMemoryStorage, PostgresStorage, SQLiteStorage, rendering  # noqa: E402

SERVER = "postgresql+asyncpg://vfs:vfs@localhost:15416/vfs"

FILES = {
    "handbook.pdf": pdf_bytes(["Refunds are paid within thirty days.", None, "Returns are free."]),
    "plan.docx": docx_bytes(["The refund desk opens in March."], title="Plan"),
    "deck.pptx": pptx_bytes([("Refunds", ["Paid in thirty days"]), ("Next", ["Returns"])]),
    "budget.xlsx": xlsx_bytes({"Budget": {"A1": "Refunds", "B1": 1200}, "Notes": {"A1": "none"}}),
}


def show(title: str, *what: object) -> None:
    print(f"\n### {title}\n")
    for one in what:
        print("```text")
        print(one)
        print("```")


def errors(answer: object) -> list[tuple[str, str, str, bool | None]]:
    return [(str(e.kind), str(e.severity), e.message, e.retryable) for e in answer.errors]


async def steps(storage: InMemoryStorage | PostgresStorage) -> None:
    fs = AsyncVirtualFileSystem(storage=storage)
    wrote = await fs.write([Entry(path=f"/reports/{n}", data=d) for n, d in FILES.items()], parents=True)
    show("write", wrote)
    listed = await fs.ls("/reports")
    show("ls prints", listed)
    show("render_status by row", [(r.path, r.source, r.render_status, r.mime_type) for r in listed.rows])
    waiting = await fs.read("/reports/handbook.pdf")
    show("read while pending", waiting, errors(waiting), waiting.rows[0].data is None, waiting.success)
    for verb, answer in (
        ("grep", await fs.grep("Refund", paths=["/reports"])),
        ("search", await fs.search("refunds", paths=["/reports"])),
    ):
        show(f"{verb} while pending", repr(str(answer)), errors(answer), len(answer.rows))
    early = await storage.refresh()
    show("refresh before any rebuild", errors(early))
    built = await storage.rebuild()
    show("rebuild", built, built.rendering)
    for name in FILES:
        show(f"read {name}", await fs.read(f"/reports/{name}"))
    show("grep", await fs.grep("Refund", paths=["/reports"]))
    show("grep -i thirty", await fs.grep("thirty", paths=["/reports"]))
    show("search", await fs.search("refunds", paths=["/reports"]))
    back = await fs.read("/reports/handbook.pdf", columns={"data"})
    show("bytes back equal", back.rows[0].data == FILES["handbook.pdf"], back)
    same = await fs.write(path="/reports/handbook.pdf", data=FILES["handbook.pdf"])
    show("write again", same, (await fs.stat("/reports/handbook.pdf")).rows[0].render_status)
    new = await fs.write(path="/reports/handbook.pdf", data=pdf_bytes(["Refunds take forty days."]))
    show("write new", new, (await fs.stat("/reports/handbook.pdf")).rows[0].render_status)
    show("grep of the replaced file", repr(str(await fs.grep("days", paths=["/reports"]))))
    fresh = await storage.refresh()
    show("refresh", fresh, fresh.rendering, await fs.grep("forty", paths=["/reports"]))
    refused = await fs.edit("/reports/handbook.pdf", "forty", "ten")
    show("edit", refused, errors(refused))
    await fs.write([
        Entry(path="/reports/photo.png", data=b"\x89PNG\r\n\x1a\n" + b"0" * 40),
        Entry(path="/reports/locked.pdf", data=encrypted_pdf_bytes(["x"])),
        Entry(path="/reports/broken.pdf", data=b"%PDF-1.7 nothing"),
        Entry(path="/reports/blank.pdf", data=pdf_bytes([None])),
    ])
    left = await storage.refresh()
    show("refresh with four that have no text", left, left.rendering)
    for name in ("photo.png", "locked.pdf", "broken.pdf", "blank.pdf"):
        answer = await fs.read(f"/reports/{name}")
        show(f"read {name}", answer, errors(answer), (await fs.stat(f"/reports/{name}")).rows[0].render_status)
    first, second = await asyncio.gather(storage.rebuild(), storage.rebuild())
    show("two rebuilds at once", [errors(first), errors(second)])
    await fs.close()


class NoPdf(rendering.PdfRenderer):
    """The PDF renderer as it stands where the ``pdf`` extra is not installed."""

    @property
    def version(self) -> str | None:
        return None


async def without_the_extra(folder: str) -> None:
    storage = SQLiteStorage(path=f"{folder}/a.db", renderers=rendering.RendererRegistry([NoPdf()]))
    fs = AsyncVirtualFileSystem(storage=storage)
    await fs.write(path="/a.pdf", data=FILES["handbook.pdf"])
    await storage.rebuild()
    gone = await fs.read("/a.pdf")
    show("read where the extra is missing", gone, errors(gone))
    await fs.close()
    storage = SQLiteStorage(path=f"{folder}/a.db")
    fs = AsyncVirtualFileSystem(storage=storage)
    kept = await storage.refresh()
    show("refresh once the extra is there", kept.rendering, (await fs.stat("/a.pdf")).rows[0].render_status)
    kept = await storage.rebuild()
    show("rebuild once the extra is there", kept.rendering, (await fs.stat("/a.pdf")).rows[0].render_status)
    await fs.close()


async def on_postgres() -> None:
    schema = f"vfs_p_{uuid4().hex[:8]}"
    engine = create_async_engine(SERVER)
    async with engine.begin() as made:
        await made.execute(text(f"CREATE SCHEMA {schema}"))
    try:
        await steps(PostgresStorage(url=SERVER, schema=schema))
    finally:
        async with engine.begin() as dropped:
            await dropped.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        await engine.dispose()


if sys.argv[1:] == ["postgres"]:
    asyncio.run(on_postgres())
else:
    asyncio.run(steps(InMemoryStorage()))
    with tempfile.TemporaryDirectory() as folder:
        asyncio.run(without_the_extra(folder))
