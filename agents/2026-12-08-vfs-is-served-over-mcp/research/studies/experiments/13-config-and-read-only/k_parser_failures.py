"""What tomllib raises for a deeply nested file under the 65,536-byte cap, on the main thread and on worker threads."""
from __future__ import annotations

import sys
import threading
import tomllib
from concurrent.futures import ThreadPoolExecutor

CAP = 65_536


def arrays(depth: int) -> bytes:
    return b"x = " + b"[" * depth + b"]" * depth


def tables(depth: int) -> bytes:
    return b"x = " + b"{a=" * depth + b"1" + b"}" * depth


def dotted(depth: int) -> bytes:
    return b"[" + b".".join([b"a"] * depth) + b"]\n"


def outcome(data: bytes) -> str:
    try:
        tomllib.loads(data.decode("utf-8"))
    except tomllib.TOMLDecodeError:
        return "TOMLDecodeError"
    except Exception as error:  # every other failure is what the bound must catch
        return type(error).__name__
    return "parsed"


def deepest_parsed(build) -> int:
    low, high = 1, 40_000
    while low < high:
        mid = (low + high + 1) // 2
        if len(build(mid)) <= CAP and outcome(build(mid)) == "parsed":
            low = mid
        else:
            high = mid - 1
    return low


def cases() -> list[tuple[str, bytes]]:
    return [
        ("arrays 2,000 deep", arrays(2_000)),
        ("arrays at the cap", arrays((CAP - 4) // 2)),
        ("inline tables 1,000 deep", tables(1_000)),
        ("inline tables at the cap", tables((CAP - 5) // 4)),
        ("dotted header at the cap", dotted((CAP - 3) // 2)),
    ]


def run(label: str) -> None:
    for name, data in cases():
        print(f"  {label:28} {name:28} {len(data):>6} bytes -> {outcome(data)}")


print(f"python {sys.version.split()[0]}, recursion limit {sys.getrecursionlimit()}")
run("main thread")
with ThreadPoolExecutor(1) as pool:
    pool.submit(run, "worker thread, default stack").result()
threading.stack_size(256 * 1024)
with ThreadPoolExecutor(1) as pool:
    pool.submit(run, "worker thread, 256 KiB stack").result()
print(f"  deepest arrays parsed: {deepest_parsed(arrays)}; deepest inline tables parsed: {deepest_parsed(tables)}")
