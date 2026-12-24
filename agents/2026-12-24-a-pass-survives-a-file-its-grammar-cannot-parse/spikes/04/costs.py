"""What the workers cost: starts, a restart, round trips and bytes of a slice, idle memory. ``costs.py LIBRARY CORPUS WORKTREE [HELPER]``.

Times are indicative, the middle of several runs on a shared machine; the counts are exact.
"""

from __future__ import annotations

import importlib.util
import random
import statistics
import struct
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "01")]
from pool import BOOTSTRAP, HEAP, READS, STACK, GrammarPool, interpreter, request, spans  # noqa: E402

library, corpus, worktree, *helper = sys.argv[1:]
LIMITS = [str(n) for n in (STACK, HEAP, READS)]


def first_answer(command: list[str], frame: bytes = b"", cwd: str | None = None) -> float:
    """Milliseconds from the start of *command* to its hello, or to its first answer when *frame* is given."""
    at = time.perf_counter()
    child = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0, cwd=cwd)
    child.stdout.read(8)
    if frame:
        child.stdin.write(frame)
        child.stdout.read(4)
    took = (time.perf_counter() - at) * 1000
    child.kill()
    child.wait()
    child.stdin.close()
    child.stdout.close()
    return took


def middle(command: list[str], frame: bytes = b"", cwd: str | None = None) -> str:
    runs = [first_answer(command, frame, cwd) for _ in range(21)]
    return f"{statistics.median(runs):.1f} ms (from {min(runs):.1f} to {max(runs):.1f})"


def memory(pid: int) -> dict[str, int]:
    rows = Path(f"/proc/{pid}/smaps_rollup").read_text().splitlines()[1:]
    kept = {r.split(":")[0]: int(r.split()[1]) // 1024 for r in rows}
    return {"rss MB": kept["Rss"], "private MB": kept["Private_Dirty"] + kept["Private_Clean"], "dirty MB": kept["Private_Dirty"]}


python = interpreter()
hello = "import sys,struct;sys.stdout.buffer.write(struct.pack('<II',4,25));sys.stdout.flush();sys.stdin.read()"
whole = str(Path(worktree, ".venv/bin/python"))
print("bare interpreter, -I -S       ", middle([python, "-I", "-S", "-c", hello]))
print("worker, the extension alone   ", middle([python, "-I", "-S", "-c", BOOTSTRAP, library, *LIMITS]))
print("worker, `import vfs.native`   ", middle([whole, "-c", "import vfs.native;" + hello]))
if helper:
    print("native helper                 ", middle([helper[0], *LIMITS]))
small = request("c", 2048, "json", b'{"a": 1}')
print("worker, to its first answer   ", middle([python, "-I", "-S", "-c", BOOTSTRAP, library, *LIMITS], small))

spec = importlib.util.spec_from_file_location("_native", next(Path(library).glob("_native*")))
native = importlib.util.module_from_spec(spec)
spec.loader.exec_module(native)
lines = [line.split("\t") for line in Path(corpus).read_text().splitlines()]
random.Random(4).shuffle(lines)
# A slice as the pass cuts it: files in turn until 256 or 1 MB of text.
slices: list[list[tuple[bytes, str]]] = [[]]
size = 0
for grammar, path in lines:
    if grammar == "yaml" or not Path(path).exists():
        continue
    text = Path(path).read_bytes().decode("utf-8", "replace").encode()
    if slices[-1] and (size + len(text) > 1 << 20 or len(slices[-1]) == 256):
        if len(slices) == 40:
            break
        slices.append([])
        size = 0
    slices[-1].append((text, grammar))
    size += len(text)
# And 256 bodies of about 4 KB, the slice the entry count cuts.
even = [(b[:4096].decode("utf-8", "ignore").encode(), g) for part in slices for b, g in part][:256]
for label, parts in (("40 slices cut at 1 MB", slices), ("20 slices of 256 bodies of 4 KB", [even] * 20)):
    bodies = [body for part in parts for body in part]
    native.chunk_spans(bodies[:64], chunk_size=2048)
    at = time.perf_counter()
    inside = [native.chunk_spans(part, chunk_size=2048) for part in parts]
    here = time.perf_counter() - at
    for width in (1, 4):
        with GrammarPool(library, width=width) as pool:
            pool.ask([small] * width * 4)
            pool.counts.clear()
            at = time.perf_counter()
            answers = [pool.ask([request("c", 2048, g, b) for b, g in part]) for part in parts]
            there = time.perf_counter() - at
            rows = [[spans(a, len(b)) for a, (b, _) in zip(got, part)] for got, part in zip(answers, parts)]
            assert rows == inside
            c = pool.counts
            print(
                f"{label}: {len(bodies)} files, width {width}: {c['round_trips']} round trips, {c['bytes_out']} bytes out, "
                f"{c['bytes_in']} in; {there:.2f} s against {here:.2f} s in process"
            )
with GrammarPool(library, width=1) as pool:
    pool.ask([request("p", 0, "", b"")] * 2000)
    at = time.perf_counter()
    pool.ask([request("p", 0, "", b"")] * 20000)
    print(f"an empty round trip: {(time.perf_counter() - at) / 20000 * 1e6:.0f} us")
    print("idle, nothing parsed:", memory(pool._lanes[0].child.pid))
    names = native.supported_grammars()
    pool.ask([request("c", 16, g, b"x = 1\ny = 2\n" * 8) for g in names if g != "yaml"])
    print(f"idle, {len(names) - 1} grammars used:", memory(pool._lanes[0].child.pid))
    pool.ask([request("c", 2048, g, b) for part in slices for b, g in part])
    print("idle, after 40 MB of ordinary files:", memory(pool._lanes[0].child.pid))
kill = request("c", 2048, "yaml", b"- " * 1100)
with GrammarPool(library, width=1) as pool:
    pool.ask([small])
    at = time.perf_counter()
    pool.ask([small, kill] * 100)
    print(f"a death and a restart: {(time.perf_counter() - at) * 10:.1f} ms, {pool.counts['started']} starts for 100 deaths")
