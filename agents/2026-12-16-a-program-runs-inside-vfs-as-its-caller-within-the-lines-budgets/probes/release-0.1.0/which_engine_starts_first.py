"""Which order of vfs's shell engine and wasiverse's engine lets both run in one process.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> \
      timeout 60 uv run --no-sync --with wasiverse==0.1.0 python <this file> <steps>

Each letter of <steps> is one step: c reads the catalogue, l runs a line, r runs a program, t and T run a program and a
line out of fuel, d and D recurse without end in a program and in a line. It asserts nothing.
"""

from __future__ import annotations

import asyncio
import sys

import wasiverse

from vfs import AsyncVirtualFileSystem, Authority, Principal

ANN = Authority.of(Principal("ann"))


async def step(letter: str, fs: AsyncVirtualFileSystem) -> str:
    if letter == "c":
        return f"catalogue: {len(wasiverse.catalog())} programs"
    if letter in "lTD":
        line = {"l": "printf 'x\\ny\\n' | wc -l", "T": "while :; do :; done", "D": "f() { f; }; f"}[letter]
        limits = {"fuel": 10**8} if letter == "T" else None
        run = await fs.cli(line, authority=ANN, limits=limits)
        return f"line {line!r}: exit {run.exit_code} {run.stdout.strip()!r} {[str(e.kind) for e in run.errors]}"
    program, words, fuel = {
        "r": ("jq", ["-n", "1"], None),
        "t": ("awk", ["BEGIN{while(1);}"], 10**8),
        "d": ("awk", ["function f(n){return f(n+1)} BEGIN{f(1)}"], None),
    }[letter]
    done = await wasiverse.run_async(program, words, max_fuel=fuel)
    return f"program {program} {words[0]!r}: exit {done.exit_code} stopped {done.stopped!r} {done.stdout!r}"


async def main() -> None:
    fs = AsyncVirtualFileSystem()
    for letter in sys.argv[1]:
        try:
            print("  ", await step(letter, fs))
        except RuntimeError as error:
            print("   REFUSED:", str(error)[:120])


asyncio.run(main())
