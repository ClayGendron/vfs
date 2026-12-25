"""What ``exec`` answers when an argument holds an unpaired surrogate, and whether the mounted runner was called.

    timeout 200 uv run python what_a_surrogate_in_an_exec_answers.py
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[4]))

from tests.support.base_doubles import RunnerStorage
from vfs import AsyncVirtualFileSystem
from vfs.authority import Authority

BAD = "a\ud800"
CALLS = {
    "path": {"path": f"/run/{BAD}"},
    "args": {"args": [BAD]},
    "arguments, a value": {"arguments": {"a": BAD}},
    "arguments, a name": {"arguments": {BAD: 1}},
    "cwd": {"cwd": f"/{BAD}"},
    "env, a name": {"env": {BAD: "1"}},
    "env, a value": {"env": {"A": BAD}},
}


async def main() -> None:
    runner = RunnerStorage()
    fs = AsyncVirtualFileSystem()
    await fs.add_mount(runner, "/run", authority=Authority.system())
    for what, given in CALLS.items():
        runner.calls.clear()
        try:
            answer = await fs.exec(**{"path": "/run/tool", **given}, authority=Authority.system())
            said = "served" if not answer.errors else f"{answer.errors[0].kind} {ascii(answer.errors[0].message)}"
        except Exception as exc:
            said = f"RAISED {type(exc).__name__}: {ascii(str(exc))}"
        print(f"{what}: {said}; the runner was called: {any(op == 'exec' for op, _ in runner.calls)}")
    await fs.close()


asyncio.run(main())
