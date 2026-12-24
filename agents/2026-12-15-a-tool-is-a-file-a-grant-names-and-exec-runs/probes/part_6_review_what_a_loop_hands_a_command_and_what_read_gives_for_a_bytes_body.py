"""What `dev` hands a command inside a reading loop, and what `read` and `stat` give for a bytes body.

Run from the repository root:

    uv run --no-sync python agents/2026-12-15-a-tool-is-a-file-a-grant-names-and-exec-runs/probes/part_6_review_what_a_loop_hands_a_command_and_what_read_gives_for_a_bytes_body.py

Written to check two findings of the review of part 6 before the part was changed.
"""

from __future__ import annotations

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal

SYSTEM = Authority.system()
ANN = Authority.of(Principal("ann"))
LINES = (
    "printf 'x\\ny\\n' | while read f; do glob '*.md'; done",
    "printf 'x\\n' | glob '*.md'",
    "glob '*.md' < /a.md",
)
READS: tuple[dict[str, object], ...] = (
    {},
    {"columns": {"content", "data"}},
    {"columns": {"data"}},
    {"range": (0, 4), "columns": {"content"}},
    {"range": (0, 4), "columns": {"content", "data"}},
    {"range": (0, 4), "columns": {"data"}},
)


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/a.md", content="hello\n", authority=SYSTEM)
    await fs.write(path="/t.md", content="héllo world\n", authority=SYSTEM)
    await fs.write(path="/b.bin", data=b"\xff\xfe\x00abcdef", authority=SYSTEM)
    await fs.set_posture("/", "read_write", authority=SYSTEM)

    print("a command that reads no input, in a line:")
    for line in LINES:
        run = await fs.cli(line, authority=ANN)
        print(f"  {line!r} -> status {run.exit_code}, out {run.stdout!r}, err {run.stderr[:38]!r}")

    print("\nread and stat of a text body and a bytes body:")
    for path in ("/t.md", "/b.bin"):
        size = (await fs.stat(path, authority=SYSTEM)).rows[0].size_bytes
        print(f"  stat {path}: size_bytes={size}")
        for asked in READS:
            shown = {key: sorted(value) if isinstance(value, set) else value for key, value in asked.items()}
            answer = await fs.read(path, authority=SYSTEM, **asked)
            row = answer.rows[0] if answer.rows else None
            held = None if row is None else (row.content, row.data)
            print(
                f"  read {path} {shown}: success={answer.success} errors={[e.kind.value for e in answer.errors]} {held}"
            )


asyncio.run(main())
