"""Which of a host's calls a line of the shell can reach, as a caller that holds read_write everywhere.

Run from the repository root: uv run --no-sync python <this file>
"""

import asyncio

from vfs import AsyncVirtualFileSystem, Authority, Principal


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/a/note.md", content="x\n", parents=True, authority=Authority.system())
    caller = Authority.on_behalf_of({Principal("grace")}, actor=Principal("local_mcp", kind="service"))
    for line in ("destroy /a/note.md", "set_posture / none", "add_member group:eng grace", "add_mount /m", "grant /a bob manage", "grants /a", "revoke /a bob", "grants /a"):
        run = await fs.cli(line, authority=caller)
        kinds = [str(error.kind) for error in run.errors]
        print(f"{line!r:32} exit {run.exit_code:3} kinds={kinds} stdout={run.stdout.strip()[:90]!r} stderr={run.stderr.strip()[:90]!r}")
    await fs.close()


asyncio.run(main())
