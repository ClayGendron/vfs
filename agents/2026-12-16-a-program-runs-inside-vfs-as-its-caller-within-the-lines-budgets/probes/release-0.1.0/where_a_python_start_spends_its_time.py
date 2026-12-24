"""Where a `python3` start spends its time, and how much of the image a run changes.

    timeout 110 <python with wasiverse 0.1.0> -I <this file> <store> <cache> <image file>

It asserts nothing. Linux alone: it counts page faults and maps memory copy-on-write.
"""

from __future__ import annotations

import mmap
import os
import resource
import sys
import tempfile
import time
import zlib
from pathlib import Path

from wasiverse import Snapshot, Wasiverse

W = Wasiverse(sys.argv[1], cache_dir=sys.argv[2])
IMAGE = Snapshot.load(sys.argv[3])
PAGE = 4096
GROUP_BY = """
import pandas as pd, io
d = pd.read_csv(io.StringIO('r,t\\n' + 'e,1\\nw,2\\n' * 5000))
print(d.groupby('r').t.sum().to_dict())
"""


def show(label: str, work, times: int = 15) -> None:
    work()
    seen = []
    for _ in range(times):
        before, start = resource.getrusage(resource.RUSAGE_SELF).ru_minflt, time.perf_counter()
        work()
        spent = (time.perf_counter() - start) * 1000
        seen.append((spent, resource.getrusage(resource.RUSAGE_SELF).ru_minflt - before))
    seen.sort()
    middle, faults = seen[times // 2]
    print(f"{label}: {middle:.1f} ms ({seen[0][0]:.1f} to {seen[-1][0]:.1f}), {faults} page faults")


def read_by(work) -> int:
    def total() -> int:
        return int(Path("/proc/self/io").read_text().split()[1])

    before = total()
    work()
    return total() - before


def memory_of(file: str) -> bytes:
    """The memory in a saved snapshot: two header lines, then one zlib stream."""
    body = Path(file).read_bytes()
    after_magic = body.index(b"\n") + 1
    return zlib.decompress(body[body.index(b"\n", after_magic) + 1 :])


def changed(base: bytes, code: str) -> list[int]:
    with tempfile.TemporaryDirectory() as folder, W.open_session("python", snapshot=IMAGE) as session:
        session.run(code)
        session.snapshot().save(f"{folder}/after")
        after = memory_of(f"{folder}/after")
    return [i for i in range(0, len(base), PAGE) if base[i : i + PAGE] != after[i : i + PAGE]]


def map_and_write(handle: int, size: int, pages: list[int]) -> None:
    mapped = mmap.mmap(handle, size, flags=mmap.MAP_PRIVATE, prot=mmap.PROT_READ | mmap.PROT_WRITE)
    for page in pages:
        mapped[page] = 1
    mapped.close()


def main() -> None:
    def plain() -> None:
        W.run("python3", ["-c", "print(1)"])

    def fork() -> None:
        W.run("python3", ["-c", "print(1)"], snapshot=IMAGE)

    base = memory_of(sys.argv[3])
    print(f"the image: {len(base)} bytes, {len(base) // PAGE} pages")
    show("print(1), no image", plain)
    show("print(1), a fork of the image", fork)
    show("one copy of the image's bytes into fresh memory", lambda: bytearray(base), 5)
    print(f"bytes read from files by one run: {read_by(plain)} with no image, {read_by(fork)} with it")
    with W.open_session("python", snapshot=IMAGE) as session:
        show("print(1), a turn of an open session", lambda: session.run("print(1)"))
    handle = os.memfd_create("image")
    os.write(handle, base)
    for label, code in (("print(1)", "print(1)"), ("a pandas group-by of 10,000 rows", GROUP_BY)):
        pages = changed(base, code)
        print(f"{label}: changed {len(pages)} pages, {len(pages) * PAGE / 2**20:.1f} MiB")
        show("  map the image copy-on-write and write those pages", lambda p=pages: map_and_write(handle, len(base), p))


main()
