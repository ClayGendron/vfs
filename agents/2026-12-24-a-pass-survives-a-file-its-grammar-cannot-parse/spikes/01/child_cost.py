"""What a process boundary costs a file: a fresh child each, against one long-lived worker fed over a pipe, against none.

``child_cost.py PROBE FILE GRAMMAR``. Times are indicative; the counts are processes and round trips.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

if __name__ == "__main__":
    probe, path, grammar = sys.argv[1:]
    body = Path(path).read_bytes()
    rounds = 200
    start = time.perf_counter()
    for _ in range(rounds):
        subprocess.run([probe, "one", grammar, path], stdout=subprocess.DEVNULL, check=True, timeout=10)
    fresh = (time.perf_counter() - start) / rounds
    # The body crosses the pipe to `cat` and back: the transport of a worker, without a parser in it.
    worker = subprocess.Popen(["cat"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    assert worker.stdin is not None and worker.stdout is not None
    start = time.perf_counter()
    for _ in range(rounds):
        for at in range(0, len(body), 32_768):
            part = body[at : at + 32_768]
            worker.stdin.write(part)
            left = len(part)
            while left:
                left -= len(worker.stdout.read(left))
    piped = (time.perf_counter() - start) / rounds
    worker.stdin.close()
    worker.wait(timeout=5)
    listed = "".join(f"{grammar}\t{path}\n" for _ in range(rounds))
    done = subprocess.run([probe, "many"], input=listed, capture_output=True, text=True, timeout=60, check=True)
    inside = sum(float(line.split('"parse_s":')[1].split(",")[0]) for line in done.stdout.splitlines()) / rounds
    print(
        f"{len(body)} bytes: fresh child {fresh * 1000:.2f} ms, pipe both ways {piped * 1000:.3f} ms, parse in place {inside * 1000:.3f} ms"
    )
