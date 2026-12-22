"""What one compile of a large module costs, for the two shapes the cost probe found slowest to compile (4.2 MiB
of small functions, and 8 MiB as one function body): peak resident memory of a fresh process and the time to compile, and the resident memory left once
the module is compiled and cached.

Run against the wheel built in wasiverse's own environment:

    cd /home/user/wasi-python && WASIVERSE_ARTIFACTS=/home/user/wasi-python/build/artifacts \
      WASIVERSE_CACHE=/home/user/wasi-python/build/wasiverse-test-cache \
      timeout 600 uv run --no-sync python <this file>

Each shape is compiled in a child process of its own, so its peak is its own. Readings are research and bind
no test.
"""

import subprocess
import sys

CHILD = r"""
import ctypes, resource, sys, time
import wasiverse
from wasmtime import wat2wasm
shape, n = sys.argv[1], int(sys.argv[2])
if shape == "functions":
    body = "".join(f"(func (param i32) (result i32) (i32.add (local.get 0) (i32.const {i})))" for i in range(n))
    text = f'(module {body} (func (export "_start")))'
else:
    body = "(local.set 0 (i32.add (local.get 0) (i32.const 1)))" * n
    text = f'(module (func $big (param i32) {body}) (func (export "_start")))'
wasm = bytes(wat2wasm(text))
del text, body
ctypes.CDLL("libc.so.6").malloc_trim(0)
base = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
started = time.perf_counter()
try:
    wasiverse.run_wasm(wasm, ["m"], fuel=1)
    end = "compiled"
except Exception as exc:
    end = f"raised {type(exc).__name__}: {str(exc)[:200]}"
took = time.perf_counter() - started
peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024
ctypes.CDLL("libc.so.6").malloc_trim(0)
with open("/proc/self/status") as f:
    rss = next(int(l.split()[1]) / 1024 for l in f if l.startswith("VmRSS:"))
print(f"{shape} n={n:,}: {len(wasm):,} bytes ({len(wasm) / (1 << 20):.2f} MiB); {end}; {took:.2f} s; "
      f"peak resident {peak:,.0f} MiB (before the compile {base:,.0f}); resident after, trimmed, {rss:,.0f} MiB")
"""

for shape, n in (("functions", 400_000), ("long", 1_200_000)):
    out = subprocess.run([sys.executable, "-c", CHILD, shape, str(n)], capture_output=True, text=True, timeout=500)
    print(out.stdout.strip() or out.stderr.strip()[-600:])
