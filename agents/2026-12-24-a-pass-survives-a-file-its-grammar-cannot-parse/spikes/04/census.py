"""56 grammars by the 11 shapes at given sizes through the pool: what stops, dies, or is late, and the time in all.

``census.py LIBRARY READS_CAP DEADLINE WIDTH SIZE..``; a cap of 0 is none. One body at a time a lane.
"""

from __future__ import annotations

import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "01")]

import importlib.util  # noqa: E402

from hostile import KINDS, body  # noqa: E402
from pool import HEAP, STACK, Fault, GrammarPool, request  # noqa: E402

if __name__ == "__main__":
    library, reads, deadline, width, *sizes = sys.argv[1:]
    spec = importlib.util.spec_from_file_location("_native", next(Path(library).glob("_native*")))
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    grammars = [g for g in native.supported_grammars() if g != "terraform"]
    with GrammarPool(library, width=int(width), deadline=float(deadline), limits=(STACK, HEAP, int(reads))) as pool:
        for size in map(int, sizes):
            cells = [(g, k) for k in KINDS for g in grammars]
            before, at = Counter(pool.counts), time.perf_counter()
            answers = pool.ask([request("c", 2048, g, body(k, size)) for g, k in cells])
            took = time.perf_counter() - at
            whys = Counter(a.why if isinstance(a, Fault) else "rows" for a in answers)
            print(size, len(cells), dict(whys), f"{took:.0f} s", dict(pool.counts - before), flush=True)
            for (g, k), a in zip(cells, answers, strict=True):
                if isinstance(a, Fault) and a.why in {"died", "memory", "deadline"}:
                    print("   ", g, k, a.why, a.status)
