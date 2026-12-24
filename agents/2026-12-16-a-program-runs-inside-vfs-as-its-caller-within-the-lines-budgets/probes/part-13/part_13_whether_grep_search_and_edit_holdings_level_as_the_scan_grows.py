"""Whether what `grep`, `search` and `edit` hold levels off as the scan or the file grows.

Asks, of vfs on this branch, SQLite in memory, Python's memory by `tracemalloc` (SQLite's own not counted):
A. `search` and `grep` by output mode over 50 MiB with a match on every line; B. `search` (limit 10) and
`grep` in `files` mode and in `lines` with `max_count` 1, over 25 and 100 MiB, then `edit` of one 20 MB
file with and without `edit_bytes` 8 MiB, and ranged `read`s under `read_bytes`; C. `search` three times
and `grep` `files` over 200 MiB, to see whether the first search pays a build the next do not.

Run from the repository root:

    timeout 900 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-13/part_13_whether_grep_search_and_edit_holdings_level_as_the_scan_grows.py

It counts bytes and rows; it times nothing.
"""

import asyncio
import json
import tracemalloc

from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.deadline import verb_ceilings

S = Authority.system()
LINE = "alpha beta gamma delta needle\n"

# --- A ---
async def m_a(label, call):
    tracemalloc.start(); tracemalloc.reset_peak()
    res = await call()
    _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
    t = json.dumps(res.to_payload(include_bytes=False, max_errors=150))
    print(label, res.success, len(res.rows), sorted({e.kind.value for e in res.errors}), "peak", peak, "json", len(t))
    return res
async def main_a():
    fs = AsyncVirtualFileSystem()
    body = LINE * (262144 // len(LINE))
    for s in range(0, 200, 100):
        await fs.write([Entry(path=f"/a/f{i:05d}.txt", content=body) for i in range(s, s+100)], parents=True, authority=S)
    await m_a("search limit=200 default columns", lambda: fs.search("needle", limit=200, authority=S))
    await m_a("search limit=10", lambda: fs.search("needle", limit=10, authority=S))
    await m_a("grep lines default columns", lambda: fs.grep("needle", paths=["/a"], authority=S))
    await m_a("grep lines max_count=10", lambda: fs.grep("needle", paths=["/a"], max_count=10, authority=S))
    await m_a("grep files", lambda: fs.grep("needle", paths=["/a"], output_mode="files", authority=S))
    await m_a("grep count", lambda: fs.grep("needle", paths=["/a"], output_mode="count", authority=S))
    r = await m_a("grep files columns content", lambda: fs.grep("needle", paths=["/a"], output_mode="files", columns=frozenset({"path","content"}), authority=S))
    print("grep files row keys", sorted(r.rows[0].to_payload().keys()) if hasattr(r.rows[0], "to_payload") else type(r.rows[0]))
    r = await m_a("grep lines columns content", lambda: fs.grep("needle", paths=["/a"], max_count=1, columns=frozenset({"path","content","vid"}), authority=S))
    row = r.rows[0]
    print("grep content row: len(content)", len(row.content or ""), "vid", getattr(row, "vid", None), "size", getattr(row, "size_bytes", None))

# --- B ---
async def m_b(label, call, ceil=False):
    tracemalloc.start(); tracemalloc.reset_peak()
    if ceil:
        with verb_ceilings(read_bytes=8<<20, edit_bytes=8<<20):
            res = await call()
    else:
        res = await call()
    _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
    t = json.dumps(res.to_payload(include_bytes=False, max_errors=150))
    print(label, res.success, len(res.rows), [(e.kind.value, e.message[:90]) for e in res.errors][:2], "peak", peak, "json", len(t))
    return res
async def fill_b(fs, root, n, size):
    body = LINE * (size // len(LINE))
    for s in range(0, n, 100):
        await fs.write([Entry(path=f"{root}/f{i:05d}.txt", content=body) for i in range(s, min(n, s+100))], parents=True, authority=S)
async def main_b():
    for n in (100, 400):
        fs = AsyncVirtualFileSystem()
        await fill_b(fs, "/a", n, 262144)
        print("stored", n*262144)
        await m_b(f"search limit=10 n={n}", lambda: fs.search("needle", limit=10, authority=S))
        await m_b(f"grep files n={n}", lambda: fs.grep("needle", paths=["/a"], output_mode="files", authority=S))
        await m_b(f"grep lines max_count=1 n={n}", lambda: fs.grep("needle", paths=["/a"], max_count=1, authority=S))
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/b/six.txt", content=LINE * 200_000, parents=True, authority=S)
    await fs.write(path="/b/twenty.txt", content="x"*20_000_000 + "\nneedle\n", parents=True, authority=S)
    await m_b("edit 6 MB one replacement", lambda: fs.edit(path="/b/six.txt", old="alpha beta gamma delta needle\nalpha", new="ALPHA", authority=S))
    await m_b("edit 20 MB one replacement", lambda: fs.edit(path="/b/twenty.txt", old="needle", new="pin", authority=S))
    await m_b("edit 20 MB under edit_bytes 8 MiB", lambda: fs.edit(path="/b/twenty.txt", old="pin", new="needle", authority=S), True)
    await m_b("read 20 MB range (0, 8 MiB) under read_bytes", lambda: fs.read(path="/b/twenty.txt", range=(0, 8<<20), authority=S), True)
    await m_b("read [20 MB, 6 MB] no range under read_bytes", lambda: fs.read(paths=["/b/twenty.txt", "/b/six.txt"], authority=S), True)
    r = await m_b("read [6 MB, 20 MB] range (0, 8 MiB) under read_bytes", lambda: fs.read(paths=["/b/six.txt", "/b/twenty.txt"], range=(0, 8<<20), authority=S), True)
    for row in r.rows:
        print("  ", row.path, row.size_bytes, row.range_start, row.range_length, len(row.content or ""), row.vid)

# --- C ---
async def m_c(label, call):
    tracemalloc.start(); tracemalloc.reset_peak()
    res = await call()
    _, peak = tracemalloc.get_traced_memory(); tracemalloc.stop()
    print(label, res.success, len(res.rows), "peak", peak)
async def main_c():
    fs = AsyncVirtualFileSystem()
    body = LINE * (262144 // len(LINE))
    for s in range(0, 800, 100):
        await fs.write([Entry(path=f"/a/f{i:05d}.txt", content=body) for i in range(s, s+100)], parents=True, authority=S)
    print("stored", 800*262144)
    await m_c("search 1st", lambda: fs.search("needle", limit=10, authority=S))
    await m_c("search 2nd", lambda: fs.search("needle", limit=10, authority=S))
    await m_c("search 3rd other word", lambda: fs.search("gamma", limit=10, authority=S))
    await m_c("grep files 800", lambda: fs.grep("needle", paths=["/a"], output_mode="files", authority=S))

async def main():
    print("== A"); await main_a()
    print("== B"); await main_b()
    print("== C"); await main_c()


asyncio.run(main())
