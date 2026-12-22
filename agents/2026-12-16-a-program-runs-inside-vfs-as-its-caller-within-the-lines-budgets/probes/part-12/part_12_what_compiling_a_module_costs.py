"""What compiling a stored module costs in `run_wasm`: time and resident memory, first run and again, for real
modules of wasiverse's catalogue and for synthetic modules shaped to be slow to compile; and what the compiled
cache keeps.

Run against the wheel built in wasiverse's own environment, one module size class at a time:

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 900 uv run --no-sync python <this file>

Each module is run once with no mount and `fuel` 1, which is enough to compile and instantiate it, and again
with the same bytes. A run that fails is shown by its exception; only the compile is measured. The machine is
four cores and 16 GB. Clock and memory readings are research and bind no test; the counts of `compiled` are
the facts a test can hold.
"""

import gc
import os
import time

import wasiverse
from wasmtime import wat2wasm

REAL = [
    ("utils", "/home/user/wasi-python/guests/utils/target/wasm32-wasip1/release/wasiverse-utils.wasm"),
    ("jq", "/home/user/wasi-python/build/guests/jq.wasm"),
    ("perl", "/home/user/wasi-python/build/guests/perl.wasm"),
    ("python", "/home/user/wasi-python/build/artifacts/python.wasm"),
]


def rss_mib() -> float:
    with open("/proc/self/status") as f:
        for line in f:
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    return 0.0


def many_functions(n: int) -> bytes:
    body = "".join(f"(func $f{i} (param i32) (result i32) (i32.add (local.get 0) (i32.const {i})))" for i in range(n))
    return bytes(wat2wasm(f'(module {body} (func (export "_start")))'))


def one_long_function(n: int) -> bytes:
    body = "(local.set 0 (i32.add (local.get 0) (i32.const 1)))" * n
    return bytes(wat2wasm(f'(module (func $big (param i32) {body}) (func (export "_start")))'))


def nested_blocks(n: int) -> bytes:
    return bytes(wat2wasm(f'(module (func $deep {"(block " * n}{")" * n}) (func (export "_start")))'))


def wide_br_table(n: int) -> bytes:
    targets = " ".join("0" for _ in range(n))
    return bytes(wat2wasm(f'(module (func $t (param i32) (block (br_table {targets} 0 (local.get 0)))) (func (export "_start")))'))


def many_locals(n: int) -> bytes:
    sets = "".join(f"(local.set {i} (i32.const {i}))" for i in range(n))
    return bytes(wat2wasm(f'(module (func $l (local {"i32 " * n}) {sets}) (func (export "_start")))'))


def measure(name: str, wasm: bytes) -> None:
    gc.collect()
    before_rss = rss_mib()
    compiled = wasiverse.stats()["compiled"]
    lines = []
    for attempt in ("first", "again"):
        started = time.perf_counter()
        try:
            done = wasiverse.run_wasm(wasm, ["m"], fuel=1)
            end = f"exit {done.exit_code} trapped {done.trapped!r}"
        except Exception as exc:  # noqa: BLE001 - the probe shows every exception
            end = f"raised {type(exc).__name__}: {str(exc)[:160]!r}"
        lines.append(f"{attempt} {time.perf_counter() - started:7.2f} s ({end})")
    gc.collect()
    print(f"--- {name}: {len(wasm):,} bytes")
    for line in lines:
        print(f"    {line}")
    print(f"    compiled +{wasiverse.stats()['compiled'] - compiled}; resident {before_rss:,.0f} -> {rss_mib():,.0f} MiB")


print(f"cores {os.cpu_count()}; resident at start {rss_mib():,.0f} MiB")
measure("many functions, 20,000", many_functions(20_000))
measure("many functions, 80,000", many_functions(80_000))
measure("one long function, 100,000 statements", one_long_function(100_000))
measure("one long function, 400,000 statements", one_long_function(400_000))
measure("nested blocks, 10,000 deep", nested_blocks(10_000))
measure("br_table of 1,000,000 targets", wide_br_table(1_000_000))
measure("50,000 locals each set once", many_locals(50_000))
for name, path in REAL:
    with open(path, "rb") as f:
        measure(f"{name} (catalogue module)", f.read())
print("stats at end:", wasiverse.stats())
