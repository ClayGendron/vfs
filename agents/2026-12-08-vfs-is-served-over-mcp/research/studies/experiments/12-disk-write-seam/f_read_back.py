"""Probe F: what a read-back of rows answers: text, bytes, a missing path, a deleted path.

Run: uv run python f_read_back.py > f_read_back.out
"""
import asyncio, tempfile, os
from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.sqlite import SQLiteStorage
S = Authority.system()
async def main():
    with tempfile.TemporaryDirectory() as tmp:
        st = SQLiteStorage(path=os.path.join(tmp, "s.db"))
        await st.write(entries=[Entry(path="/t.txt", content="héllo\r\n"), Entry(path="/b.bin", data=b"\x00\x01\xff", kind="file"), Entry(path="/x.sh", content="#!/bin/sh\n", executable=True)], authority=S)
        r = await st.read(paths=[Path("/t.txt"), Path("/b.bin"), Path("/gone.txt"), Path("/x.sh")], authority=S)
        for row in r.rows:
            print(row.path, sorted(row.populated), repr(row.content)[:40], repr(row.data), row.executable, row.source if "source" in row.populated else None)
        print("errors", [(str(e.kind), str(e.path), e.severity.value) for e in r.errors], "success", r.success)
        r = await st.read(paths=[Path("/b.bin")], columns=frozenset({"data", "content_hash", "kind", "executable"}), authority=S)
        print("columns=data:", [(row.path, sorted(row.populated), row.data) for row in r.rows], [str(e.kind) for e in r.errors])
        r = await st.read(paths=[Path("/t.txt"), Path("/b.bin"), Path("/x.sh"), Path("/gone.txt")], columns=frozenset({"content", "data", "content_hash", "kind", "executable"}), authority=S)
        print("one read, both body columns:", [(str(row.path), row.kind, repr(row.content), row.data, row.executable, row.content_hash[:8]) for row in r.rows], [(str(e.kind), str(e.path), e.severity.value) for e in r.errors], "success", r.success)
        r = await st.stat(paths=[Path("/t.txt"), Path("/gone.txt")], authority=S)
        print("stat", [(str(row.path), row.kind, row.size_bytes) for row in r.rows], [(str(e.kind), str(e.path), e.severity.value) for e in r.errors], r.success)
        await st.delete(path=Path("/t.txt"), authority=S)
        r = await st.stat(paths=[Path("/t.txt")], authority=S)
        print("stat of a deleted path", len(r.rows), [(str(e.kind), e.data) for e in r.errors])
        await st.close()
asyncio.run(main())
