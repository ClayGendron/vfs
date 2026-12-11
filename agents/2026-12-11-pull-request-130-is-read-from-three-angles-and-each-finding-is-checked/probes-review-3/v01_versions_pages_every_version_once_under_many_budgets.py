"""G4: page a long `versions` history through the wire projection under several row limits and byte and text budgets.

A page is `fs.versions(path, after=key, limit=L)` projected by `to_call_tool_result` with one budget; the next page
follows the key the projected reply carries (`next_versions` in the structured answer, the `more:` line in the text of
a text-only revision). HOLDS when the pages together list every version of the file exactly once, newest first.
A batch case pages two files: the batch reply, then each file resumed alone by its key or, for a file with no row on
the batch page, from its start.

Run from the pull request worktree: uv run --no-sync python <this file>
"""

import asyncio
import re

from vfs import AsyncVirtualFileSystem, InMemoryStorage
from vfs.authority import Authority
from vfs.mcp.adapter import TEXT_ONLY_REVISIONS, WireBudgets, to_call_tool_result

SYSTEM = Authority.system()
MODERN = "2025-11-25"
TEXT = sorted(TEXT_ONLY_REVISIONS)[-1]
ROW = re.compile(r"^\| (/\S+)\s+\|\s+(\d+) \|", re.M)
MORE = re.compile(r"^more: (/\S+) after=(\S+)$", re.M)
bad = 0


def report(tag: str, ok: bool, detail: str) -> None:
    global bad
    bad += 0 if ok else 1
    print(f"{'HOLDS ' if ok else 'BROKEN'}: {tag}: {detail}")


def page_of(reply, revision: str) -> tuple[list[tuple[str, int]], dict[str, str]]:
    if revision == MODERN:
        sc = reply.structured_content
        return [(r["path"], r["version"]) for r in sc["rows"]], dict(sc.get("next_versions", {}))
    text = reply.content[0].text
    return [(p, int(v)) for p, v in ROW.findall(text)], dict(MORE.findall(text))


async def walk(fs, path: str, limit: int, budgets: WireBudgets, revision: str, after: str | None = None) -> list[int]:
    seen: list[int] = []
    for _ in range(400):
        answer = await fs.versions(path, after=after, limit=limit, authority=SYSTEM)
        rows, keys = page_of(to_call_tool_result(answer, revision=revision, budgets=budgets), revision)
        if not rows and path in keys:
            return [-1]  # a key with no row: no progress
        seen.extend(v for _, v in rows)
        if path not in keys:
            return seen
        after = keys[path]
    return [-2]


async def main() -> None:
    fs = AsyncVirtualFileSystem(storage=InMemoryStorage())
    for n in range(1, 451):
        assert (await fs.write(path="/log.txt", content=f"entry {n}\n", authority=SYSTEM)).success
    for n in range(1, 61):
        assert (await fs.write(path="/b.txt", content=f"b {n}\n", authority=SYSTEM)).success
    budgets = {
        "default": WireBudgets(),
        "payload_bytes=8192": WireBudgets(payload_bytes=8_192),
        "payload_bytes=16384": WireBudgets(payload_bytes=16_384),
        "text=2000": WireBudgets(text=2_000),
        "text=6000": WireBudgets(text=6_000),
    }
    for revision in (MODERN, TEXT):
        for name, budget in budgets.items():
            if revision == TEXT and name.startswith("payload"):
                continue
            for limit in (7, 50, 100, 420, 1000):
                seen = await walk(fs, "/log.txt", limit, budget, revision)
                ok = seen == list(range(450, 0, -1))
                detail = f"{len(seen)} rows, {len(set(seen))} distinct" if seen and seen[0] >= 0 else f"stalled {seen}"
                report(f"rev {revision}, {name}, limit={limit}", ok, detail)
    # A batch page: each file resumed alone from its key, or from its start when the page held none of its rows.
    for name, budget in budgets.items():
        answer = await fs.versions(paths=["/log.txt", "/b.txt"], limit=420, authority=SYSTEM)
        rows, keys = page_of(to_call_tool_result(answer, revision=MODERN, budgets=budget), MODERN)
        ok = True
        detail = []
        for path, total in (("/log.txt", 450), ("/b.txt", 60)):
            mine = [v for p, v in rows if p == path]
            if path in keys:
                mine += await walk(fs, path, 420, budget, MODERN, after=keys[path])
            elif not mine:
                mine = await walk(fs, path, 420, budget, MODERN)
            ok &= mine == list(range(total, 0, -1))
            detail.append(f"{path}: {len(mine)} of {total}, key={'yes' if path in keys else 'no'}")
        report(f"batch, {name}", ok, "; ".join(detail))
    await fs.close()
    print(f"total: {bad} broken")


asyncio.run(main())
