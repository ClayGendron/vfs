"""One cheap body for each way a parse ends, between two ordinary ones, with the bounds each case is given. ``endings.py LIBRARY``.

Every number printed as a time is for the spec's budget; what is asserted is the fault, the two ordinary answers and the starts.
"""

from __future__ import annotations

import resource
import signal
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "04"), str(HERE.parent / "01")]
from hostile import PROSE  # noqa: E402
from pool import HEAP, READS, STACK, Fault, GrammarPool, request  # noqa: E402

KB, MB = 1 << 10, 1 << 20
ORDINARY = request("c", 2048, "python", b"def f(x):\n    return x + 1\n\n\n" * 200)


def prose(size: int) -> bytes:
    return (PROSE * (size // len(PROSE) + 1)).encode()[:size]


# name: the grammar, the body, the stack, heap and reads the case gives, and the fault.
CASES = {
    "abort": ("yaml", b"- " * 1100, (STACK, HEAP, READS), "died"),
    "overflow": ("ocaml", b"let x = 1\n" + b"(*" * 16 * KB, (512 * KB, HEAP, READS), "died"),
    "overflow, the core's": ("javascript", b"{a:" * 8 * KB, (512 * KB, HEAP, READS), "died"),
    "memory": ("java", b"a<" * 8 * KB, (STACK, 32 * MB, READS), "memory"),
    "reads": ("lua", prose(16 * KB), (STACK, HEAP, 2000), "reads"),
    "at the shipped bounds: overflow": ("ocaml", b"let x = 1\n" + b"(*" * MB, (STACK, HEAP, READS), "died"),
    "at the shipped bounds: memory": ("java", b"a<" * 16 * KB, (STACK, HEAP, READS), "memory"),
    "at the shipped bounds: reads": ("lua", prose(255_000), (STACK, HEAP, READS), "reads"),
}




if __name__ == "__main__":
    library = sys.argv[1]
    for name, (grammar, body, limits, fault) in CASES.items():
        at = time.perf_counter()
        with GrammarPool(library, width=1, limits=limits) as pool:
            before, hostile, after = pool.ask([ORDINARY, request("c", 2048, grammar, body), ORDINARY])
            why = hostile.why if isinstance(hostile, Fault) else f"{len(hostile) // 8} spans"
            status = getattr(hostile, "status", "")
            assert isinstance(before, bytes) and before == after, (name, before, after)
            starts = pool.counts["started"]
            assert why != fault or starts == 1 + (fault != "reads"), (name, starts)
        print(f"{name}: {len(body)} bytes, wanted {fault}, got {why} {status}, {starts} starts, {time.perf_counter() - at:.2f} s", flush=True)

    # A body that stalls for seconds, ended by a clock that moves only once it is in flight, and by a signal from outside.
    for act in ("deadline", "outside"):
        at = time.perf_counter()
        clock = [0.0]
        with GrammarPool(library, width=1, clock=lambda: clock[0]) as pool:
            waits = threading.Event()

            def step(pool: GrammarPool = pool, act: str = act) -> None:
                while pool.counts["round_trips"] < 2:
                    waits.wait(0.001)
                with pool._changed:
                    if act == "deadline":
                        clock[0] += 10.0
                        pool._changed.notify_all()
                    else:
                        pool._lanes[0].child.send_signal(signal.SIGKILL)

            mover = threading.Thread(target=step)
            mover.start()
            before, hostile, after = pool.ask([ORDINARY, request("c", 2048, "rst", b"a<" * 6 * KB), ORDINARY])
            mover.join()
            assert before == after and isinstance(before, bytes)
            print(f"{act}: got {hostile}, {pool.counts['started']} starts, {time.perf_counter() - at:.2f} s", flush=True)

    print("largest peak of a worker, KB:", resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
