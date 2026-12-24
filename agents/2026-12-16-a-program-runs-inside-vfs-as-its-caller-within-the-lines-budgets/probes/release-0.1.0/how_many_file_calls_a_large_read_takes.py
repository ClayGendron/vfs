"""How many file calls each program makes to read a large file, and where a count of file calls ends it.

A handle provider in memory serves one file and counts its reads. Each program reads the file to its end, first
with room for every call, then under the two counts a line lowered to 10 verb calls would hand it: 16 and 1,024
file calls for each verb call. The last part reads 200 MiB at 160,000 file calls, 16 times the default 10,000.

Run: WASIVERSE_STORE=... WASIVERSE_CACHE=... python -I <this file>
"""

from __future__ import annotations

import asyncio
from collections import Counter

import wasiverse
from wasiverse import Errno, Mount, Stat

MIB = 1 << 20
LINE = b"0123456789abcde\n" * 65536
PROGRAMS = {
    "awk": ["END{print NR}", "/big"],
    "sed": ["-n", "$p", "/big"],
    "perl": ["-ne", "$n++; END{print $n}", "/big"],
    "md5sum": ["/big"],
    "node": ["-e", "console.log(require('fs').readFileSync('/big').length)"],
    "python": ["-c", "print(sum(1 for _ in open('/big', 'rb')))"],
}


class OneFile:
    def __init__(self, size):
        self.size, self.calls, self.read, self.asked = size, Counter(), 0, Counter()

    def _stat(self, path):
        if path == "/":
            return Stat("dir")
        return Stat("file", size=self.size) if path == "/big" else Errno.ENOENT

    async def stat(self, path):
        self.calls["stat"] += 1
        return self._stat(path)

    async def open(self, path, *args, **kwargs):
        self.calls["open"] += 1
        stat = self._stat(path)
        return stat if isinstance(stat, Errno) else (1, stat)

    async def stat_handle(self, handle):
        self.calls["stat_handle"] += 1
        return Stat("file", size=self.size)

    async def read_at(self, handle, offset, count):
        self.calls["read_at"] += 1
        self.asked[count] += 1
        count = max(0, min(count, self.size - offset, MIB))
        start = offset % MIB
        self.read += count
        return (LINE[start:] + LINE)[:count]

    async def close(self, handle, commit=False):
        self.calls["close"] += 1

    def __getattr__(self, name):
        if name.startswith("_"):
            raise AttributeError(name)

        async def absent(*args, **kwargs):
            self.calls[name] += 1
            return Errno.ENOTSUP

        return absent


async def read(program, size, file_calls):
    source = OneFile(size)
    done = await wasiverse.run_async(
        program,
        PROGRAMS[program],
        mounts=[Mount(source, "/")],
        max_file_calls=file_calls,
        max_fuel=20_000_000_000,
        timeout_s=80,
        max_memory_bytes=512 * MIB,
    )
    return source, done


async def main():
    for program in PROGRAMS:
        source, done = await read(program, 3 * MIB, 1_000_000)
        size, times = source.asked.most_common(1)[0]
        others = source.calls.total() - source.calls["read_at"]
        print(
            f"{program:7} 3 MiB: exit {done.exit_code}, {source.calls['read_at']} reads, {times} of them of {size} bytes, {others} other calls"
        )
    for multiple in (16, 1024):
        for program in ("awk", "sed", "python"):
            source, done = await read(program, 3 * MIB, multiple * 10)
            print(
                f"{program:7} 3 MiB at {multiple} x 10 file calls: exit {done.exit_code}, stopped {done.stopped!r}, read {source.read / MIB:.2f} MiB"
            )
    source, done = await read("sed", 200 * MIB, 160_000)
    print(
        f"sed     200 MiB at 160,000 file calls: exit {done.exit_code}, stopped {done.stopped!r}, read {source.read / MIB:.0f} MiB"
    )


asyncio.run(main())
