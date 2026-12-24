"""Who can read the temporary file of a `sed -i` over a file that is closed to the readers of its folder.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 60 uv run --no-sync python <this file>

The files of the run are part 4's prototype. The caller ann may write everything; bob may read the folder and not
one file in it. It asserts nothing and prints what it saw.
"""

from __future__ import annotations

import asyncio
import sys

from sed_moved_to_wasiverse_in_this_process import ANN, RUNS, SYSTEM, file_system

from vfs import Authority, Principal

BOB = Authority.of(Principal("bob"))


async def main() -> None:
    fs = file_system()
    await fs.write(path="/w/open", content="open\n", parents=True, authority=SYSTEM)
    await fs.write(path="/w/closed", content="secret one\n", authority=SYSTEM)
    await fs.set_posture("/w", "read", authority=SYSTEM)
    await fs.set_posture("/w/closed", "none", authority=SYSTEM)
    await fs.grant("/", "ann", "read_write", authority=SYSTEM)

    async def bob(label: str) -> None:
        for path in ("/w/closed", "/w/.!42!closed", "/trash/w/.!42!closed", "/trash/w/sedtmp"):
            read = await fs.read(path, authority=BOB)
            print(f"   {label}: bob reads {path}: {read.rows[0].content if read.success else [str(e.kind) for e in read.errors]!r}")
        print(f"   {label}: bob lists /trash/w: {[str(p) for p in (await fs.ls('/trash/w', authority=BOB)).paths]}")

    await bob("before")
    run = await fs.cli("sed -i s/one/two/ closed; cat closed", authority=ANN, cwd="/w")
    print(f"   ann edits: {run.exit_code} {run.stdout!r} {run.stderr!r}, {[v[0] for v in RUNS[-1]['verbs']]}")
    await bob("after")
    await fs.close()


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
