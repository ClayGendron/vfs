"""How many cores one compile of a stored module of 1 MiB takes, what compiles at once do to each other, and how long a
run of a 1 MiB module holds the interpreter's lock, first compiled and then cached.

Run against the wheel built in wasiverse's own environment (no download; modules assembled by `wasmtime.wat2wasm`):

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 240 uv run --no-sync python <this file>

The module is the part's slowest-to-compile shape per byte of memory, many small functions, at about 1 MiB, the
default the part takes for `module_bytes`. CPU seconds are the process's user and system time from `getrusage`.
Readings are research and bind no test.
"""

import os
import resource
import threading
import time

import wasiverse
from wasmtime import wat2wasm

MIB = 1 << 20


def many_functions(n: int, salt: int) -> bytes:
    body = "".join(f"(func (param i32) (result i32) (i32.add (local.get 0) (i32.const {i + salt})))" for i in range(n))
    return bytes(wat2wasm(f'(module {body} (memory (export "memory") 1) (func (export "_start")))'))


def cpu() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


def run(wasm: bytes) -> None:
    wasiverse.run_wasm(wasm, ["m"], fuel=1_000_000, memory_bytes=256 << 20)


def longest_gap_during(call) -> float:
    gaps = [0.0]
    stop = threading.Event()

    def tick() -> None:
        last = time.perf_counter()
        while not stop.is_set():
            time.sleep(0.001)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    t = threading.Thread(target=tick)
    t.start()
    call()
    stop.set()
    t.join()
    return max(gaps)


print(f"cores {os.cpu_count()}")
N = 55_000
modules = [many_functions(N, salt * 10_000_000) for salt in range(5)]
print(f"module size {len(modules[0]):,} bytes ({len(modules[0]) / MIB:.2f} MiB), {N:,} functions")

print("== A. one compile alone")
c0, w0 = cpu(), time.perf_counter()
gap_first = longest_gap_during(lambda: run(modules[0]))
c1, w1 = cpu(), time.perf_counter()
print(f"  wall {w1 - w0:.2f} s, CPU {c1 - c0:.2f} s, CPU/wall {(c1 - c0) / (w1 - w0):.2f}; longest gap of a ticking thread {gap_first * 1000:.1f} ms")

print("== B. the same bytes again, cached")
gap_cached = longest_gap_during(lambda: run(modules[0]))
print(f"  longest gap of a ticking thread {gap_cached * 1000:.1f} ms")

print("== C. four distinct compiles at once, one thread each")
walls: list[float] = []


def timed(wasm: bytes) -> None:
    s = time.perf_counter()
    run(wasm)
    walls.append(time.perf_counter() - s)


c0, w0 = cpu(), time.perf_counter()
threads = [threading.Thread(target=timed, args=(m,)) for m in modules[1:5]]
for t in threads:
    t.start()
for t in threads:
    t.join()
c1, w1 = cpu(), time.perf_counter()
print(f"  wall of all {w1 - w0:.2f} s, CPU {c1 - c0:.2f} s; each compile's wall {', '.join(f'{x:.2f}' for x in sorted(walls))} s")
print(f"stats {wasiverse.stats()}")
