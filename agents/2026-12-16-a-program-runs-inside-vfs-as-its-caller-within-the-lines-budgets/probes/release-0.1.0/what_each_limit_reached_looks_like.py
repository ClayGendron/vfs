"""What wasiverse 0.1.0 reports for each limit a run reaches, and how standard input is handed over.

    WASIVERSE_STORE=<store> WASIVERSE_CACHE=<cache> timeout 100 <python with wasiverse 0.1.0> -I <this file>

It asserts nothing.
"""

from __future__ import annotations

import asyncio
import resource
import time

import wasiverse
from wasiverse import Completed, Mount, OutputChunk, Stat

MIB = 1 << 20


class Flat:
    """A path provider of files `a` and `b`, two bytes each, that counts its calls."""

    def __init__(self) -> None:
        self.calls = 0

    async def stat(self, path: str) -> Stat:
        self.calls += 1
        return Stat("dir") if path == "/" else Stat("file", size=2)

    async def list(self, path: str) -> list[tuple[str, str]]:
        self.calls += 1
        return [("a", "file"), ("b", "file")]

    async def read(self, path: str) -> bytes:
        self.calls += 1
        return b"x\n"


def told(name: str, done: Completed, extra: str = "") -> None:
    first = done.stderr.decode(errors="replace").strip().splitlines()[-1:] or [""]
    print(
        f"{name}: exit {done.exit_code}, stopped {done.stopped!r}, truncated {done.truncated}, "
        f"stdout {len(done.stdout):,}, stderr {len(done.stderr):,} {first[0][:90]!r}, "
        f"fuel_used {'None' if done.fuel_used is None else 'a count'}, peak {done.peak_memory_bytes / MIB:.0f} MiB{extra}"
    )


async def limits() -> None:
    loop = 'BEGIN{print "before"; while (1) i++}'
    told("fuel, a tight loop", await wasiverse.run_async("awk", [loop], max_fuel=200_000_000))
    told("fuel of 0", await wasiverse.run_async("awk", [loop], max_fuel=0))
    told("time, a tight loop", await wasiverse.run_async("awk", [loop], timeout_s=0.5))
    grow = 'print "before\\n"; my $x = "x" x (400 << 20); print "after\\n"'
    told(
        "memory, perl asks 400 MiB at 256", await wasiverse.run_async("perl", ["-e", grow], max_memory_bytes=256 * MIB)
    )
    told("memory, awk starts at 64 KiB", await wasiverse.run_async("awk", [loop], max_memory_bytes=1 << 16))
    files = Flat()
    done = await wasiverse.run_async(
        "awk", ['BEGIN{print "before"; while (1) {getline x < "/a"; close("/a")}}'],
        mounts=[Mount(files, "/")], max_file_calls=20,
    )  # fmt: skip
    told("file calls, 20", done, f", provider calls {files.calls}, recorded {sum(done.files.calls.values())}")
    opens = 'for my $i (1..40) { open($h[$i], "<", "/a") or do { print "open $i: $!\\n"; exit 0 } }'
    told(
        "open files, 8",
        done := await wasiverse.run_async("perl", ["-e", opens], mounts=[Mount(Flat(), "/")], max_open_files=8),
    )
    print(f"  it printed {done.stdout!r}")


async def output() -> None:
    both = 'BEGIN{for (i = 0; i < 60; i++) {print "123456789"; print "123456789" > "/dev/stderr"}; exit 3}'
    chunks: list[OutputChunk] = []
    done = await wasiverse.run_async("awk", [both], max_output_bytes=1000, on_output=chunks.append)
    told("output, 600 bytes to each stream at 1,000", done, f", chunks {len(chunks)}")
    chunks.clear()
    done = await wasiverse.run_async("awk", [both], max_output_bytes=100, on_output=chunks.append)
    told(
        "output, 600 bytes to each stream at 100",
        done,
        f", chunks {[(c.stream, len(c.data), c.truncated) for c in chunks]}",
    )
    chunks.clear()
    done = await wasiverse.run_async("awk", [both], max_output_bytes=600, on_output=chunks.append)
    told("output, 600 bytes to each stream at 600", done, f", any chunk truncated: {any(c.truncated for c in chunks)}")
    chunks.clear()
    forever = 'BEGIN{while (1) print "0123456789012345678901234567890"}'
    started = time.perf_counter()
    done = await wasiverse.run_async("awk", [forever], max_output_bytes=MIB, timeout_s=1, on_output=chunks.append)
    told(
        "output forever at 1 MiB, time 1 s",
        done,
        f", {time.perf_counter() - started:.1f} s, largest chunk {max(len(c.data) for c in chunks):,}, kept by on_output {sum(len(c.data) for c in chunks):,}",
    )
    chunks.clear()
    done = await wasiverse.run_async(
        "awk", ['BEGIN{print "before"; while (1) i++}'], max_fuel=200_000_000, on_output=chunks.append
    )
    print(f"  a run stopped by fuel: on_output had {b''.join(c.data for c in chunks)!r}, Completed {done.stdout!r}")


async def stdin() -> None:
    for size in (0, 16 * MIB, 64 * MIB):
        before = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
        body = b"x" * size
        done = await wasiverse.run_async("jq", ["-Rs", "utf8bytelength"], stdin=body, max_memory_bytes=4 << 30)
        after = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
        print(
            f"stdin of {size:,}: jq printed {done.stdout!r}, exit {done.exit_code}; process peak {before} to {after} MiB"
        )
    print(f"stdin None: {(await wasiverse.run_async('jq', ['-Rs', 'utf8bytelength'])).stdout!r}")
    try:
        await wasiverse.run_async("jq", ["-Rs", "utf8bytelength"], stdin="text")  # type: ignore[arg-type]
    except TypeError as error:
        print(f"stdin of text: TypeError, {error}")


async def largest_figures() -> None:
    top = 2**64 - 1
    for name, value in (
        ("max_fuel", top), ("max_output_bytes", top), ("max_file_calls", top), ("max_file_calls", 16 * top),
        ("max_open_files", 1024), ("timeout_s", top / 1000), ("timeout_s", 0), ("max_memory_bytes", 4 << 30), ("max_memory_bytes", (4 << 30) + 1),
        ("max_memory_bytes", 0),
    ):  # fmt: skip
        try:
            done = await wasiverse.run_async("awk", ["BEGIN{print 1}"], **{name: value})
            print(f"{name}={value}: exit {done.exit_code}, stopped {done.stopped!r}")
        except Exception as error:
            print(f"{name}={value}: {type(error).__name__}, {str(error)[:140]}")


async def main() -> None:
    await limits()
    await output()
    await stdin()
    await largest_figures()


asyncio.run(main())
