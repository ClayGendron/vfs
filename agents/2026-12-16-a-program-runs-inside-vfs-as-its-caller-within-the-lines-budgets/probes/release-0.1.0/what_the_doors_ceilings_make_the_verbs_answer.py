"""What the verbs answer inside the ceilings a door would set, and what a program meets that was not given the door.

Asks: what `glob`, `grep`, `stat`, `read` and `edit` answer at and past a door's bounds and what each holds in Python's
memory; that a tighter ceiling already set binds; what `if_vid="absent"` does; whether a program's `read` of a file past the body bound can be told from a whole
one; and what `from host import tools` and its two kin say in a run that was handed no tools.

Run from the repository root: PYTHON_IMAGE=<image file> uv run --no-sync --with wasiverse==0.1.0 python <this file>.
It prints, and asserts nothing.
"""

from __future__ import annotations

import asyncio
import json
import os
import tracemalloc
from typing import Any

import wasiverse
from wasiverse import Snapshot

from vfs import AsyncVirtualFileSystem, Authority, Entry
from vfs.deadline import verb_ceilings

SYSTEM = Authority.system()
BODY = 4 << 20


def told(answer: Any) -> str:
    facts = [(str(e.kind), str(e.severity), e.message[:110]) for e in answer.errors]
    return (
        f"success {answer.success}, {len(answer.rows)} rows, next_after {getattr(answer, 'next_after', None)}, {facts}"
    )


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    many = [Entry(path=f"/many/f{i:05d}.txt", content="needle\n") for i in range(10_001)]
    print("write of 10,001 entries", (await fs.write(many, parents=True, authority=SYSTEM)).success)
    for name, size in (("big", 20_000_000), ("six", 6_000_000), ("three", 3_000_000), ("exact", BODY), ("empty", 0)):
        await fs.write(path=f"/b/{name}.txt", content="a" * size, parents=True, authority=SYSTEM)
    ceilings = {"read_bytes": BODY, "edit_bytes": BODY}
    with verb_ceilings(**ceilings):
        print("## inside the door's ceilings")
        print("glob limit=1000 ", told(await fs.glob("**/*.txt", paths=["/many"], limit=1_000, authority=SYSTEM)))
        print("glob limit=20000", told(await fs.glob("**/*.txt", paths=["/many"], limit=20_000, authority=SYSTEM)))
        print("grep files      ", told(await fs.grep("needle", paths=["/many"], output_mode="files", authority=SYSTEM)))
        print("stat of 10,001  ", told(await fs.stat(paths=[str(e.path) for e in many], authority=SYSTEM)))
        for name in ("big", "six", "three", "exact", "empty"):
            answer = await fs.read(path=f"/b/{name}.txt", range=(0, BODY), authority=SYSTEM)
            row = answer.to_payload()["rows"][0]
            print(
                f"read {name}: size {row['size_bytes']}, range {row.get('range_start')} + {row.get('range_length')}, vid {'vid' in row}"
            )
        answer = await fs.read(
            paths=[f"/b/{n}.txt" for n in ("three", "exact", "empty")], range=(0, BODY), authority=SYSTEM
        )
        print("read of three    ", [str(r.path) for r in answer.rows], told(answer))
        await fs.write(path="/b/line.txt", content="one\n" + "a" * (BODY - 100), authority=SYSTEM)
        for name, call in (
            ("read of 4 MiB", lambda: fs.read(path="/b/exact.txt", range=(0, BODY), authority=SYSTEM)),
            ("edit of a file of 4 MiB", lambda: fs.edit("/b/line.txt", "one", "two", authority=SYSTEM)),
            ("edit whose result is over", lambda: fs.edit("/b/line.txt", "two", "t" * 200, authority=SYSTEM)),
            ("glob of 10,000 rows", lambda: fs.glob("**/*.txt", paths=["/many"], limit=10_000, authority=SYSTEM)),
        ):
            tracemalloc.start()
            answer = await call()
            size = len(json.dumps(answer.to_payload()))
            print(f"{name}: held {tracemalloc.get_traced_memory()[1]:,} bytes, its JSON {size:,}; {told(answer)}")
            tracemalloc.stop()
        with verb_ceilings(read_bytes=100):
            print(
                "a tighter ceiling already set: read of two ",
                told(await fs.read(paths=["/b/three.txt", "/b/exact.txt"], authority=SYSTEM)),
            )
    with verb_ceilings(read_bytes=100):
        with verb_ceilings(read_bytes=BODY):
            print(
                "the same, the door's set inside it: ",
                told(await fs.read(paths=["/b/three.txt", "/b/exact.txt"], authority=SYSTEM)),
            )
    print("## if_vid='absent'")
    print("a new path   ", told(await fs.write(path="/b/new.txt", content="1", if_vid="absent", authority=SYSTEM)))
    print("a file there ", told(await fs.write(path="/b/new.txt", content="2", if_vid="absent", authority=SYSTEM)))
    print("## a run handed no tools")
    image = Snapshot.load(os.environ["PYTHON_IMAGE"])
    for word, words, kw in (
        ("python3", ["-c", "from host import tools"], {"snapshot": image, "max_memory_bytes": 512 << 20}),
        ("node", ["-e", 'require("wasiverse:host").tools.search({ query: "a" })'], {}),
        ("perl", ["-e", 'use Host::Tools; Host::Tools->search(query => "a")'], {}),
    ):
        done = await wasiverse.run_async(word, words, **kw)
        print(f"{word}: exit {done.exit_code} {done.stderr.decode().strip().splitlines()[-1]!r}")
    print("the door's programs:", [p.name for p in wasiverse.catalog() if p.tools])


asyncio.run(main())
