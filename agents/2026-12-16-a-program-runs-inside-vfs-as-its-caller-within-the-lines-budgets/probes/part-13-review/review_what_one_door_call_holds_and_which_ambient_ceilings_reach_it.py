"""What one verb call a door would make holds in the host, and which of the tree's ambient ceilings change it.

Asks, of vfs on this branch (no program runs; wasiverse is not installed here):
A. how the peak of Python memory a batch `edit(paths=...)` holds grows with the paths and their size,
   with no ceiling and under `verb_ceilings(edit_bytes=...)`;
B. what a `grep` that names `content` in `columns` returns, in JSON bytes, with no ceiling and under
   `verb_ceilings(read_bytes=...)`, the ceiling MCP's verb and line tools bind;
C. what `search(limit=2000)` and a batch `read` answer under MCP's own `wire_ceilings()` and
   `row_ceiling(WIRE_LIST_ROWS)`, which a door call inherits when its `exec` came through MCP;
D. what one `delete(cascade=True)` of a folder changes, counted in rows and statements.

Run from the repository root:

    timeout 600 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-13-review/review_what_one_door_call_holds_and_which_ambient_ceilings_reach_it.py

It counts bytes, rows and statements; it times nothing.
"""

import asyncio
import json
import tracemalloc

from sqlalchemy import event

from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.deadline import row_ceiling, verb_ceilings
from vfs.mcp.verb_tool import WIRE_LIST_ROWS, wire_ceilings

SYSTEM = Authority.system()


async def fill(fs, root, n, size):
    line = "alpha beta gamma delta needle\n"
    body = line * (size // len(line))
    for start in range(0, n, 500):
        batch = [Entry(path=f"{root}/f{i:05d}.txt", content=body) for i in range(start, min(n, start + 500))]
        res = await fs.write(batch, parents=True, authority=SYSTEM)
        assert res.success, res.errors[:1]
    return [f"{root}/f{i:05d}.txt" for i in range(n)]


async def edit_peak(n, size, ceiling=None):
    fs = AsyncVirtualFileSystem()
    paths = await fill(fs, f"/e{n}_{size}", n, size)
    tracemalloc.start()
    tracemalloc.reset_peak()
    if ceiling is None:
        res = await fs.edit(paths=paths, old="needle", new="pin", replace_all=True, authority=SYSTEM)
    else:
        with verb_ceilings(edit_bytes=ceiling):
            res = await fs.edit(paths=paths, old="needle", new="pin", replace_all=True, authority=SYSTEM)
    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()
    kinds = sorted({e.kind.value for e in res.errors})
    return res.success, len(res.rows), kinds, peak


async def main():
    print("== A. peak Python memory of one batch edit, by paths and size")
    for n, size in ((50, 65_536), (100, 65_536), (200, 65_536), (100, 262_144)):
        ok, rows, kinds, peak = await edit_peak(n, size)
        print(f"edit paths={n} size={size}: success={ok} rows={rows} errors={kinds} stored={n * size} peak={peak} peak/stored={peak / (n * size):.2f}")
    ok, rows, kinds, peak = await edit_peak(100, 262_144, ceiling=4 << 20)
    print(f"edit paths=100 size=262144 under edit_bytes=4 MiB: success={ok} rows={rows} errors={kinds} peak={peak}")

    print("\n== B. grep naming content in columns")
    fs = AsyncVirtualFileSystem()
    await fill(fs, "/g", 200, 65_536)
    cols = frozenset({"path", "content"})
    res = await fs.grep("needle", paths=["/g"], columns=cols, authority=SYSTEM)
    text = json.dumps(res.to_payload(include_bytes=False, max_errors=150))
    print(f"no ceiling: success={res.success} rows={len(res.rows)} json_bytes={len(text)} stored={200 * 65_536}")
    with verb_ceilings(read_bytes=1 << 20):
        res = await fs.grep("needle", paths=["/g"], columns=cols, authority=SYSTEM)
    text = json.dumps(res.to_payload(include_bytes=False, max_errors=150))
    print(f"read_bytes=1 MiB: success={res.success} rows={len(res.rows)} json_bytes={len(text)} warnings={sorted({e.kind.value for e in res.errors})}")

    print("\n== C. under MCP's wire ceilings, as an exec through MCP carries them")
    res = await fs.search("needle", limit=2000, authority=SYSTEM)
    print(f"search limit=2000, no ceiling: success={res.success} errors={[e.kind.value for e in res.errors][:2]}")
    with row_ceiling(WIRE_LIST_ROWS), wire_ceilings():
        res = await fs.search("needle", limit=2000, authority=SYSTEM)
        print(f"search limit=2000, wire ceilings: success={res.success} errors={[(e.kind.value, e.message) for e in res.errors][:1]}")
        paths = [f"/g/f{i:05d}.txt" for i in range(200)]
        res = await fs.read(paths=paths, range=(0, 41_943), authority=SYSTEM)
        print(f"read 200 paths range 41943 bytes each (8 MiB), wire ceilings: success={res.success} rows={len(res.rows)} errors={sorted({e.kind.value for e in res.errors})}")
    res = await fs.read(paths=paths, range=(0, 41_943), authority=SYSTEM)
    print(f"read 200 paths range 41943 bytes each, no ceiling: success={res.success} rows={len(res.rows)} errors={sorted({e.kind.value for e in res.errors})}")

    print("\n== D. one delete of a folder with cascade")
    fs = AsyncVirtualFileSystem()
    await fill(fs, "/d/tree/a", 1500, 64)
    await fill(fs, "/d/tree/b", 1500, 64)
    stmts = []

    def note(*_a, **_k):
        stmts.append(1)

    engine = fs.mounts()[0].storage.engine.sync_engine
    event.listen(engine, "before_cursor_execute", note)
    res = await fs.delete("/d/tree", cascade=True, authority=SYSTEM)
    event.remove(engine, "before_cursor_execute", note)
    left = await fs.glob("**", paths=["/d"], kind="file", authority=SYSTEM)
    print(f"delete /d/tree cascade: success={res.success} change_rows={len(res.rows)} files_left={len(left.rows)} statements={len(stmts)}")


asyncio.run(main())
