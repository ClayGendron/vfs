"""What fuel wasiverse's sed spends on piped input, against part 5's figures for a run: fuel 20,000,000,000,
module memory 256 MiB, input 16 MiB. Run from /home/user/wasi-python with `uv run --no-sync python`, after
the build probe. Input is text lines of 64 bytes, as a log or a source file; each script is one an agent
types. It counts fuel. Its last line reads a clock once, as research for the plan's place arithmetic;
no test reads a clock.
"""
import asyncio, os, pathlib

SCRATCH = pathlib.Path("/tmp/claude-0/s/996450330415/scratchpad")
os.environ["WASIVERSE_ARTIFACTS"] = str(SCRATCH / "sedart")
os.environ["WASIVERSE_CACHE"] = "/home/user/wasi-python/build/wasiverse-test-cache"
import wasiverse

LINE = b"2026-12-17 INFO request id=12345 path=/work/a.txt TODO fix it\n"
LINE = LINE + b"." * (64 - len(LINE) - 1) + b"\n" if len(LINE) < 64 else LINE[:63] + b"\n"
FUEL, MEMORY = 20_000_000_000, 256 << 20


async def main():
    for mib in (1, 4, 16):
        body = LINE * ((mib << 20) // len(LINE))
        for script in (["s/TODO/FIXME/"], ["-n", "/id=1234/p"], ["s/[0-9]/N/g"], ["-E", "s/(a|b)+/X/g"]):
            d = await wasiverse.run_async(script, program="sed", stdin=body, fuel=FUEL, memory_bytes=MEMORY,
                                          output_bytes=32 << 20, deadline_s=600)
            per = d.fuel_used / (len(body) / (1 << 20)) if d.fuel_used else 0
            print(f"{mib:>2} MiB {' '.join(script):<22} exit {d.exit_code} trapped {d.trapped!r} "
                  f"fuel {d.fuel_used:>14,} ({per:,.0f} a MiB) out {len(d.stdout):,}")


    import time
    small = b"one\ntwo\nthree\n"
    await wasiverse.run_async(["-n", "2p"], program="sed", stdin=small)
    t0 = time.perf_counter()
    for _ in range(50):
        d = await wasiverse.run_async(["-n", "2p"], program="sed", stdin=small)
    each = (time.perf_counter() - t0) / 50
    print(f"warm `sed -n 2p` over 14 bytes: fuel {d.fuel_used:,}, about {each * 1000:.1f} ms of wall time a run, "
          f"stats {wasiverse.stats()}")


asyncio.run(main())
