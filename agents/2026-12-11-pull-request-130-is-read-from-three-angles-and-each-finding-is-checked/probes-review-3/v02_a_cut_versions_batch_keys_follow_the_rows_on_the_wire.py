"""G4 on a batch: a cut `versions(paths=[...])` page must give each file it shows a key behind its last row on the wire.

The wire draws a batch's rows in path order, not in the order the call named the paths. A file that has rows on the
wire and more versions than the page shows must carry a key that resumes just behind its last row there; otherwise a
caller that follows `next_versions` takes the file as complete and never sees its older versions. Run at the default
budgets and at `payload_bytes=8192`, with the paths named in path order and against it.

Run from the pull request worktree: uv run --no-sync python <this file>
"""

import asyncio

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import Authority
from vfs.mcp.adapter import WireBudgets, to_call_tool_result

SYSTEM = Authority.system()
MODERN = "2025-11-25"
bad = 0


def report(tag: str, ok: bool, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"{'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    totals = {"/a.txt": 450, "/z.txt": 450}
    for path, total in totals.items():
        for n in range(1, total + 1):
            assert (await fs.write(path=path, content=f"{n}\n", authority=SYSTEM)).success
    for name, budget in (("default", WireBudgets()), ("payload_bytes=8192", WireBudgets(payload_bytes=8_192))):
        for paths in (["/a.txt", "/z.txt"], ["/z.txt", "/a.txt"]):
            answer = await fs.versions(paths=paths, limit=420, authority=SYSTEM)
            wire = to_call_tool_result(answer, revision=MODERN, budgets=budget).structured_content
            keys = wire.get("next_versions", {})
            for path in paths:
                shown = [row["version"] for row in wire["rows"] if row["path"] == path]
                if not shown:
                    continue
                lowest = shown[-1]
                key = keys.get(path)
                ok = lowest == 1 or (key is not None and key.startswith(f"{lowest}."))
                report(
                    f"{name}, paths={paths}, {path}",
                    ok,
                    f"{len(shown)} rows on the wire, {shown[0]}..{lowest}; key={key}",
                )
    await fs.close()
    print(f"total: {bad} broken")


asyncio.run(main())
