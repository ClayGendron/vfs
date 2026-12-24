"""What wasiverse's compiled cache for stored modules holds in memory when a caller stores many distinct modules,
and how long a run of a module already compiled holds the interpreter's lock (which stalls every other thread
of the process, the file system's event loop among them).

Run against the wheel built in wasiverse's own environment:

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 600 uv run --no-sync python <this file>

Part A compiles twelve distinct modules of 20,000 small functions each (384,189 bytes apiece, differing in one
constant) and prints resident memory after each, the allocator trimmed. Part B runs a module twice, then, on the
second (cached) run, a thread that wakes every millisecond records the longest gap between its wakes. Clock and
memory readings are research and bind no test.
"""

import ctypes
import threading
import time

import wasiverse
from wasmtime import wat2wasm

LIBC = ctypes.CDLL("libc.so.6")


def rss_mib() -> float:
    LIBC.malloc_trim(0)
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    return 0.0


def many_functions(n: int, salt: int) -> bytes:
    body = "".join(f"(func (param i32) (result i32) (i32.add (local.get 0) (i32.const {i + salt})))" for i in range(n))
    return bytes(wat2wasm(f'(module {body} (func (export "_start")))'))


print("== A. distinct modules, each 20,000 functions")
start = rss_mib()
print(f"resident at start {start:,.0f} MiB")
weight = 0
for salt in range(12):
    wasm = many_functions(20_000, salt * 1_000_000)
    weight += len(wasm)
    wasiverse.run_wasm(wasm, ["m"], fuel=1)
    print(f"  after module {salt + 1:2d}: source weight {weight / (1 << 20):6.1f} MiB, resident {rss_mib():7,.0f} MiB, compiled {wasiverse.stats()['compiled']}")


def longest_gap_during(call) -> tuple[float, float]:
    gaps = [0.0]
    stop = threading.Event()

    def tick():
        last = time.perf_counter()
        while not stop.is_set():
            time.sleep(0.001)
            now = time.perf_counter()
            gaps[0] = max(gaps[0], now - last)
            last = now

    ticker = threading.Thread(target=tick)
    ticker.start()
    started = time.perf_counter()
    try:
        call()
    except Exception:  # noqa: BLE001, S110 - only the gap is measured
        pass
    took = time.perf_counter() - started
    stop.set()
    ticker.join()
    return took, gaps[0]


print("== B. the longest stall of another thread during a run of a module already compiled")
for name, path in (
    ("jq", "/home/user/wasi-python/build/guests/jq.wasm"),
    ("perl", "/home/user/wasi-python/build/guests/perl.wasm"),
    ("python", "/home/user/wasi-python/build/artifacts/python.wasm"),
):
    with open(path, "rb") as f:
        wasm = f.read()
    try:
        wasiverse.run_wasm(wasm, ["m"], fuel=1)
    except Exception:  # noqa: BLE001, S110 - perl and python import the host door, refused after the compile
        pass
    took, gap = longest_gap_during(lambda w=wasm: wasiverse.run_wasm(w, ["m"], fuel=1))
    print(f"  {name}: {len(wasm):,} bytes; cached run {took:.3f} s; longest gap of the other thread {gap * 1000:.1f} ms")
print("stats at end:", wasiverse.stats())
