"""What a bytes file answers a ranged `read`, as the amended door sends it, before and after `rebuild`.

Run from the repository root:

    timeout 90 uv run --no-sync python agents/2026-12-16-a-program-runs-inside-vfs-as-its-caller-within-the-lines-budgets/probes/part-13-review/review_r2_what_a_bytes_file_answers_a_ranged_read.py

It prints rows and errors; it times nothing.
"""

import asyncio
import os

from vfs import AsyncVirtualFileSystem, Authority

S = Authority.system()


def show(label, res):
    p = res.to_payload(include_bytes=False)
    rows = [{k: v for k, v in row.items() if k in ("source", "render_status", "size_bytes", "range_start", "range_length", "vid", "content")} for row in p["rows"]]
    print(label, res.success, [(e["kind"], e["message"][:80]) for e in p["errors"]], rows)


async def main():
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/w/s.bin", data=b"\xff\x00" + os.urandom(1000), parents=True, authority=S)
    show("pending, no range:", await fs.read(paths=["/w/s.bin"], authority=S))
    show("pending, range (0, 8 MiB):", await fs.read(paths=["/w/s.bin"], range=(0, 8 << 20), authority=S))
    await fs.mounts()[0].storage.rebuild()
    show("after rebuild, range (0, 8 MiB):", await fs.read(paths=["/w/s.bin"], range=(0, 8 << 20), authority=S))


asyncio.run(main())
