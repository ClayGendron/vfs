"""What one call of each door verb holds and answers, with no ceiling and under the door's ceilings.

Asks, of vfs on this branch, SQLite in memory, for each verb the door offers and the three it does not
(`ls`, `copy`, `move`): the peak of Python memory the verb call holds (tracemalloc; SQLite's own C memory
is not counted) and the bytes of its answer as `to_payload(include_bytes=False)` encoded to JSON. "door"
runs the call inside the ceilings part 13 sets around a door verb's task:
`verb_ceilings(read_bytes=8 MiB, edit_bytes=8 MiB, glob_max_count=10,000, search_limit=1,000)` and
`row_ceiling(10,000)`. A: bodies a verb can carry through `columns`; B: `grep`'s lines; C: `read`;
D: `edit` and `write`; E: `delete` with `cascade`, `copy` and `move` of a folder; F: `ls`.

Run from the repository root:

    timeout 900 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-13/part_13_what_each_door_verb_holds_under_the_doors_ceilings.py

It counts bytes, rows and statements; it times nothing.
"""

import asyncio
import contextlib
import json
import tracemalloc

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.deadline import row_ceiling, verb_ceilings

SYSTEM = Authority.system()
MiB = 1 << 20
BODY = 8 * MiB
ROWS = 10_000
LINE = "alpha beta gamma delta needle\n"


@contextlib.contextmanager
def door():
    with row_ceiling(ROWS), verb_ceilings(read_bytes=BODY, edit_bytes=BODY, glob_max_count=ROWS, search_limit=1_000):
        yield


async def fill(fs, root, n, size, one_line=False):
    body = ("needle " + "y" * (size - 8) + "\n") if one_line else LINE * (size // len(LINE))
    for start in range(0, n, 200):
        batch = [Entry(path=f"{root}/f{i:05d}.txt", content=body) for i in range(start, min(n, start + 200))]
        res = await fs.write(batch, parents=True, authority=SYSTEM)
        assert res.success, res.errors[:1]
    return [f"{root}/f{i:05d}.txt" for i in range(n)]


async def measure(label, call, ceiling):
    tracemalloc.start()
    tracemalloc.reset_peak()
    if ceiling:
        with door():
            res = await call()
    else:
        res = await call()
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    text = json.dumps(res.to_payload(include_bytes=False, max_errors=150))
    kinds = sorted({e.kind.value for e in res.errors})
    mode = "door" if ceiling else "none"
    print(f"{label} [{mode}]: success={res.success} rows={len(res.rows)} errors={kinds} peak={peak} answer_json={len(text)}")
    return res


async def main():
    fs = AsyncVirtualFileSystem()
    paths = await fill(fs, "/a", 200, 256 * 1024)
    print(f"stored: 200 files of 262144 bytes, {200 * 256 * 1024} bytes")
    content = frozenset({"path", "content"})

    print("== A. bodies through columns")
    for ceiling in (False, True):
        await measure("stat paths=200 columns=path,content", lambda: fs.stat(paths=paths, columns=content, authority=SYSTEM), ceiling)
        await measure("glob ** columns=path,content", lambda: fs.glob("**", paths=["/a"], kind="file", columns=content, authority=SYSTEM), ceiling)
        await measure("search needle limit=200 columns=path,content", lambda: fs.search("needle", limit=200, columns=content, authority=SYSTEM), ceiling)
        await measure("grep needle columns=path,content", lambda: fs.grep("needle", paths=["/a"], columns=content, authority=SYSTEM), ceiling)

    print("== B. grep's lines, files of one long line")
    fs2 = AsyncVirtualFileSystem()
    await fill(fs2, "/l", 200, 256 * 1024, one_line=True)
    for ceiling in (False, True):
        await measure("grep needle output_mode=lines over 200 one-line files", lambda: fs2.grep("needle", paths=["/l"], authority=SYSTEM), ceiling)

    print("== C. read")
    for ceiling in (False, True):
        await measure("read paths=200 no range", lambda: fs.read(paths=paths, authority=SYSTEM), ceiling)
        await measure("read paths=200 range=(0, 41943)", lambda: fs.read(paths=paths, range=(0, BODY // 200), authority=SYSTEM), ceiling)
    big = await fill(fs, "/big", 1, 6_000_000)
    for ceiling in (False, True):
        res = await measure("read path=6 MB file no range", lambda: fs.read(path=big[0], authority=SYSTEM), ceiling)
        row = res.rows[0] if res.rows else None
        if row is not None:
            print(f"  row: size_bytes={row.size_bytes} range_start={row.range_start} range_length={row.range_length} len(content)={len(row.content or '')}")
    res = await measure("read path=6 MB file range=(0, 1 MiB)", lambda: fs.read(path=big[0], range=(0, MiB), authority=SYSTEM), False)

    print("== D. edit and write")
    for ceiling in (False, True):
        await measure("edit path=6 MB file", lambda: fs.edit(path=big[0], old="needle", new="pin", replace_all=True, authority=SYSTEM), ceiling)
        await measure("edit path=6 MB file back", lambda: fs.edit(path=big[0], old="pin", new="needle", replace_all=True, authority=SYSTEM), ceiling)
    entries = [Entry(path=f"/w/e{i:05d}.txt", content="z" * 4_000) for i in range(250)]
    await measure("write entries=250 of 4000 bytes (one 1 MiB frame)", lambda: fs.write(entries, parents=True, authority=SYSTEM), False)

    print("== E. a folder's tree in one call")
    fs3 = AsyncVirtualFileSystem()
    await fill(fs3, "/t/src", 20_000, 64)
    engine = fs3.mounts()[0].storage.engine.sync_engine
    for label, call in (
        ("copy /t/src -> /t/dst", lambda: fs3.copy("/t/src", "/t/dst", authority=SYSTEM)),
        ("move /t/dst -> /t/moved", lambda: fs3.move("/t/dst", "/t/moved", authority=SYSTEM)),
        ("delete /t/moved cascade", lambda: fs3.delete("/t/moved", cascade=True, authority=SYSTEM)),
    ):
        stmts = []

        def note(*_a, _s=stmts, **_k):
            _s.append(1)

        event.listen(engine, "before_cursor_execute", note)
        try:
            await measure(f"{label} (20,000 files)", call, False)
        except Exception as exc:  # noqa: BLE001
            print(f"{label}: raised {type(exc).__name__} {str(exc)[:160]}")
        event.remove(engine, "before_cursor_execute", note)
        print(f"  statements={len(stmts)}")

    print("== F. ls of a folder of 20,000 files")
    for ceiling in (False, True):
        await measure("ls /t/src", lambda: fs3.ls("/t/src", authority=SYSTEM), ceiling)


asyncio.run(main())
