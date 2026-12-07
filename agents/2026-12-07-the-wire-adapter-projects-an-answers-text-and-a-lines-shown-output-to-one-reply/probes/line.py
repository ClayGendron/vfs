"""What a served line answers on the default router today: its verdict, its status and its text, and the verbs it offers.

Run from the worktree: uv run python agents/2026-12-07-the-wire-adapter-projects-an-answers-text-and-a-lines-shown-output-to-one-reply/probes/line.py
"""

import asyncio

from vfs.base import AsyncVirtualFileSystem
from vfs.ops import ALL_OPS, DEVELOPER_OPS


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/notes/a.md", content="alpha\n", parents=True)
    for line in ("false", "grep nomatch /notes/a.md", "cat /notes/a.md", "for x in a; do", "cat /nope"):
        r = await fs.cli(line)
        print(repr(line), type(r).__name__, "success", r.success, "exit", r.exit_code, "statuses", r.statuses, "text", repr(r.to_str()[:80]))
    offered = fs.capabilities()
    eligible = ALL_OPS - DEVELOPER_OPS
    print("capabilities", len(offered), "eligible and offered", len(eligible & offered), "eligible not offered", sorted(eligible - offered))


asyncio.run(main())
