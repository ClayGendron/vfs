"""Probe: what the routed verb `run` keeps of a storage's answer, and what it answers where nobody serves it.

Run from the root of a checkout, so that the test doubles under ``tests/`` import:
``uv run python <absolute path of this file>``.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path as FsPath
from typing import Any

sys.path.insert(0, str(FsPath.cwd()))

from tests.support.base_doubles import RunnerStorage  # noqa: E402

from vfs import AsyncVirtualFileSystem  # noqa: E402
from vfs.models.entry import Observation  # noqa: E402
from vfs.results.envelope import Result  # noqa: E402


class Streams(Result):
    """A result with two streams and a status, as a storage would answer `exec`."""

    ops: tuple[str, ...] = ("run",)
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0


class StreamingRunner(RunnerStorage):
    """The test double that serves `run`, answering with streams."""

    async def run(self, *, path: Any = None, arguments: Any = None, authority: Any = None, **kwargs: Any) -> Result:
        return Streams(observations=[Observation(path=path, kind="file")], stdout="out\n", stderr="err\n", exit_code=3)


async def main() -> None:
    plain = AsyncVirtualFileSystem()
    for sent in ("/tool", "tool", "/.vfs/bin/x"):
        answer = await plain.run(sent)
        print("default root", repr(sent), type(answer).__name__, [(e.kind.value, str(e.path)) for e in answer.errors])

    answer = Streams(stdout="o", exit_code=3)
    print("with_mount('/m'):", type(answer.with_mount("/m")).__name__, "extras:", answer.with_mount("/m").model_extra)
    print("with_mount('/'):", type(answer.with_mount("/")).__name__)
    print("model_copy:", type(answer.model_copy(update={"errors": []})).__name__)

    fs = AsyncVirtualFileSystem()
    await fs.add_mount(StreamingRunner(), "/tools")
    routed = await fs.run("/tools/x")
    print("routed:", type(routed).__name__, routed.paths, "stdout kept:", getattr(routed, "stdout", None))
    relative = await fs.run("tools/x")
    print("relative path:", relative.success, relative.paths)
    await fs.close()
    await plain.close()


asyncio.run(main())
