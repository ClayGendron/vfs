"""Whether the door's default read length lets a program cut a file by writing back what it read, under its own vid.

Part 13 decision 9: a `read` of n paths with no `length` sends `range=(0, min(READ_WINDOW, DOOR_BODY_BYTES // n))`.
This probe makes the two verb calls a door would make for a program that reads two files and writes the first
back with a line added, guarded by the vid it read, as the outcome's example does for one file.

Run from the repository root:

    timeout 120 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-13-review/review_whether_a_door_reads_default_range_lets_a_guarded_write_cut_a_file.py

It counts bytes; it times nothing.
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority

SYSTEM = Authority.system()
READ_WINDOW = 1 << 20
DOOR_BODY_BYTES = 8 << 20


async def main():
    fs = AsyncVirtualFileSystem()
    big = "x" * 999 + "\n"
    await fs.write(path="/w/a.txt", content=big * 6000, parents=True, authority=SYSTEM)
    await fs.write(path="/w/b.txt", content="small\n", authority=SYSTEM)
    for n in (2, 10):
        paths = ["/w/a.txt", "/w/b.txt"] + [f"/w/pad{i}.txt" for i in range(n - 2)]
        for p in paths[2:]:
            await fs.write(path=p, content="pad\n", authority=SYSTEM)
        length = min(READ_WINDOW, DOOR_BODY_BYTES // n)
        res = await fs.read(paths=paths, range=(0, length), authority=SYSTEM)
        row = next(r for r in res.rows if r.path == "/w/a.txt")
        print(f"n={n} length={length}: success={res.success} errors={[e.kind.value for e in res.errors]} size_bytes={row.size_bytes} range_start={row.range_start} range_length={row.range_length} len(content)={len(row.content)}")
        w = await fs.write(path="/w/a.txt", content=row.content + "done\n", if_vid=row.vid, authority=SYSTEM)
        after = await fs.stat("/w/a.txt", authority=SYSTEM)
        print(f"  guarded write back: success={w.success} status={[c.status for c in w.rows]} size_bytes after={after.rows[0].size_bytes}")
        await fs.write(path="/w/a.txt", content=big * 6000, authority=SYSTEM)


asyncio.run(main())
