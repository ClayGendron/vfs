"""Payload keys by answer type, a refused argument's text, and the JSON encoder cost of one page."""

from __future__ import annotations

import asyncio
import cProfile
import json
import pstats

from vfs import AsyncVirtualFileSystem
from vfs.models import Entry
from vfs.results import ANSWERS, ErrorKind, classified, refused


def compact(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


async def main():
    fs = AsyncVirtualFileSystem()
    await fs.write([Entry(path=f"/d/f-{i:04d}.md", content=f"alpha beta {i}\n") for i in range(1_000)], parents=True)
    await fs.mkedge(source="/d/f-0000.md", target="/d/f-0001.md", edge_type="cites")
    calls = {
        "read": fs.read("/d/f-0000.md"), "stat": fs.stat("/d/f-0000.md"), "ls": fs.ls("/d", limit=2),
        "tree": fs.tree("/", limit=2), "glob": fs.glob("**/*.md", limit=2), "grep": fs.grep("alpha", max_count=2),
        "search": fs.search("alpha", limit=2), "traverse": fs.traverse("neighbors", path="/d/f-0000.md"),
        "write": fs.write(path="/d/new.md", content="n"), "edit": fs.edit("/d/new.md", "n", "m"),
        "mkdir": fs.mkdir("/e"), "move": fs.move("/d/new.md", "/e/new.md"), "copy": fs.copy("/e/new.md", "/e/two.md"),
        "delete": fs.delete("/e/two.md"), "restore": fs.restore("/e/two.md"),
        "chmod": fs.chmod("/e/new.md", executable=True),
        "mkedge": fs.mkedge(source="/d/f-0002.md", target="/d/f-0003.md", edge_type="cites"),
        "rmedge": fs.rmedge(source="/d/f-0002.md", target="/d/f-0003.md", edge_type="cites"),
        "exec": fs.exec("/d/f-0000.md"),
    }
    for op, call in calls.items():
        try:
            got = await call
        except Exception as exc:  # noqa: BLE001
            print(f"{op:9} raised {type(exc).__name__}: {str(exc)[:140]}")
            continue
        payload = got.to_payload(max_errors=100)
        lists = {k: len(v) for k, v in payload.items() if isinstance(v, list)}
        print(f"{op:9} {ANSWERS[op].__name__ if hasattr(ANSWERS[op], '__name__') else ANSWERS[op]!s:22} "
              f"success={payload['success']} keys={sorted(payload)} lists={lists} bytes={len(compact(payload).encode())}")
    bad = refused("read", classified(ErrorKind.invalid, detail='unknown argument "file_path"; the arguments are path, paths, columns and range'))
    print("refused text:", repr(bad.to_str()))
    print("refused payload:", compact(bad.to_payload()))
    page = await fs.ls("/d", limit=1_000)
    payload = page.to_payload(max_errors=100)
    profile = cProfile.Profile()
    profile.enable()
    sizes = [len(compact(row).encode()) for row in payload["rows"]]
    profile.disable()
    stats = pstats.Stats(profile)
    print("sizing 1,000 rows: json.dumps calls", sum(1 for _ in sizes), "| bytes", sum(sizes), "| profiled calls",
          stats.total_calls)
    profile = cProfile.Profile()
    profile.enable()
    page.to_payload(max_errors=100)
    profile.disable()
    print("to_payload of 1,000 rows: profiled calls", pstats.Stats(profile).total_calls)


asyncio.run(main())
