"""What a line on `dev` prints and answers when a `stat` it asks is refused for a reason other than absence.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-line-reads-a-stat-it-was-refused-as-a-path-that-is-absent/probes/what_a_line_does_with_a_refused_stat.py

The file `/work/f.txt` exists in every case. The first block refuses `stat` for real, by a call entered
with no hop left. The second stands a refusal of each kind in for the answer of `stat`, to show what the
line's host does with it; no storage was made to fail.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal, base
from vfs.result_errors import ErrorKind, classified
from vfs.results import ANSWERS

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
LINES = (
    "cat /work/f.txt",
    "ls /work",
    "[ -f /work/f.txt ]; echo $?",
    "[ -e /work/f.txt ] || echo first-run",
    "test -d /work; echo $?",
    "cd /work",
    "echo x > /work/o.txt",
    "echo /work/*.txt",
)
KINDS = (ErrorKind.unavailable, ErrorKind.timeout, ErrorKind.budget_exhausted, ErrorKind.permission_denied)


def shown(run) -> str:  # noqa: ANN001
    kinds = [f"{error.kind.value}/{error.severity}" for error in run.errors]
    return f"status {run.exit_code}, out {run.stdout!r}, err {run.stderr!r}, {kinds}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    try:
        await fs.mkdir("/work", authority=SYSTEM)
        await fs.write(path="/work/f.txt", content="text\n", authority=SYSTEM)

        print("a line entered with no hop left, so each `stat`, `ls` and `glob` it asks is refused:")
        for line in LINES:
            token = base._hop_budget.set(0)
            try:
                run = await fs.cli(line, authority=ANN)
            finally:
                base._hop_budget.reset(token)
            print(f"  {line}: {shown(run)}")

        print("\na refusal of each kind stood in for the answer of `stat`:")
        real = fs.stat
        for kind in KINDS:

            async def refused(*args, kind=kind, **kwargs):  # noqa: ANN002, ANN003, ANN202
                return ANSWERS["stat"](ops=("stat",), errors=[classified(kind, detail="stood in by the probe")])

            fs.stat = refused  # type: ignore[method-assign]
            try:
                for line in ("[ -f /work/f.txt ]; echo $?", "[ -e /work/f.txt ] || echo first-run", "ls /work/f.txt"):
                    run = await fs.cli(line, authority=ANN)
                    print(f"  {kind.value}, {line}: {shown(run)}")
            finally:
                fs.stat = real  # type: ignore[method-assign]
    finally:
        await fs.close()


asyncio.run(main())
