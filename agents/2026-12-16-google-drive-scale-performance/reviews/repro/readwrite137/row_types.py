"""Check that rows built by model_construct carry the types model_validate would have given, across verbs.

usage: row_types.py <url>
"""

import asyncio
import sys
from datetime import datetime

from vfs import AsyncVirtualFileSystem, DatabaseStorage, Entry
from vfs.models import EntryRow
from vfs.paths import Path

URL = sys.argv[1]

PDFISH = b"%PDF-1.4\n" + bytes(range(256)) * 4


def check(label, row):
    problems = []
    if not isinstance(row.path, Path):
        problems.append(f"path {type(row.path)}")
    for name in ("content",):
        v = getattr(row, name)
        if v is not None and not isinstance(v, str):
            problems.append(f"{name} {type(v).__name__}")
    if row.data is not None and not isinstance(row.data, bytes):
        problems.append(f"data {type(row.data).__name__}")
    for name in ("created_at", "updated_at", "deleted_at"):
        v = getattr(row, name)
        if v is not None and not isinstance(v, datetime):
            problems.append(f"{name} {type(v).__name__}")
    for name in ("size_bytes", "version"):
        v = getattr(row, name)
        if v is not None and (not isinstance(v, int) or isinstance(v, bool)):
            problems.append(f"{name} {type(v).__name__}")
    if row.executable is not None and not isinstance(row.executable, bool):
        problems.append(f"executable {type(row.executable).__name__}={row.executable!r}")
    try:
        again = type(row).model_validate(row.model_dump())
        if again != row:
            diff = {k for k in type(row).model_fields if getattr(again, k) != getattr(row, k)}
            problems.append(f"revalidated row differs in {sorted(diff)}")
    except Exception as exc:  # noqa: BLE001
        problems.append(f"revalidate raised {type(exc).__name__}: {exc}")
    try:
        row.model_dump_json()
    except Exception as exc:  # noqa: BLE001
        problems.append(f"json raised {type(exc).__name__}")
    print(("OK  " if not problems else "BAD ") + label, row.path, problems)


async def main():
    storage = DatabaseStorage(url=URL)
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        await fs.write(entries=[
            Entry(path=Path("/t/a.txt"), content="hello\nworld"),
            Entry(path=Path("/t/empty.txt"), content=""),
            Entry(path=Path("/t/run.sh"), content="echo", executable=True),
            Entry(path=Path("/t/b.pdf"), data=PDFISH),
            Entry(path=Path("/t/u.txt"), content="héllo ✓"),
        ], parents=True)
        await fs.mkdir("/t/sub")
        for label, call in (
            ("read", lambda: fs.read(paths=[Path("/t/a.txt"), Path("/t/empty.txt"), Path("/t/run.sh"), Path("/t/u.txt"), Path("/t/b.pdf")])),
            ("read-data", lambda: fs.read(path="/t/b.pdf", columns=frozenset({"data", "content", "source", "size_bytes"}))),
            ("stat", lambda: fs.stat(paths=[Path("/t/a.txt"), Path("/t/sub"), Path("/t"), Path("/t/b.pdf"), Path("/t/run.sh")])),
            ("ls", lambda: fs.ls("/t")),
            ("glob", lambda: fs.glob("/t/*")),
            ("write", lambda: fs.write(path="/t/a.txt", content="again")),
            ("write-bytes", lambda: fs.write(entries=[Entry(path=Path("/t/b.pdf"), data=PDFISH + b"x")])),
        ):
            res = await call()
            for e in res.errors:
                print("   err", label, str(e)[:160])
            for row in res.rows:
                check(label, row)
    finally:
        await fs.close()


asyncio.run(main())
