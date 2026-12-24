"""What each program answers when it calls itself without end, under the fuel and memory vfs hands it.

Run: WASIVERSE_STORE=... WASIVERSE_CACHE=... python -I <this file>
"""

from __future__ import annotations

import asyncio

import wasiverse

CASES = {
    "awk": ["function f(n){return f(n+1)+1} BEGIN{f(1)}"],
    "jq": ["-n", "def f: 1+f; f"],
    "perl": ["-e", 'my $r = "(" x 200000 . "a" . ")" x 200000; "a" =~ /$r/; print 2'],
    "node": ["-e", "function f(){return f()+1}; f()"],
    "python": ["-c", "def f(): return f() + 1\nf()"],
}


async def main():
    for program, words in CASES.items():
        done = await wasiverse.run_async(
            program, words, max_fuel=20_000_000_000, max_memory_bytes=512 << 20, timeout_s=30
        )
        last = done.stderr.decode(errors="replace").strip().splitlines()[-1:]
        print(f"{program:7} exit {done.exit_code}, stopped {done.stopped!r}, last line {last}")


asyncio.run(main())
