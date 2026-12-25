"""An ordinary corpus through the pool against the same bodies in process: equal rows, or the difference.

``ordinary.py LIBRARY CORPUS [EVERY] [READS_CAP]``; CORPUS holds ``grammar<TAB>path`` lines. It also times slices of 256.
"""

from __future__ import annotations

import importlib.util
import sys
import time
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pool import HEAP, READS, STACK, Fault, GrammarPool, request, spans  # noqa: E402

if __name__ == "__main__":
    library, corpus, *rest = sys.argv[1:]
    every = int(rest[0]) if rest else 1
    cap = int(rest[1]) if len(rest) > 1 else READS
    spec = importlib.util.spec_from_file_location("_native", next(Path(library).glob("_native*")))
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    lines = Path(corpus).read_text().splitlines()[::every]
    slowest: list[tuple[float, int]] = []
    seen, whys, taken = 0, Counter(), Counter()
    with GrammarPool(library, limits=(STACK, HEAP, cap)) as pool:
        for first in range(0, len(lines), 256):
            items = []
            for line in lines[first : first + 256]:
                grammar, _, path = line.partition("\t")
                if Path(path).exists():
                    items.append((Path(path).read_bytes().decode("utf-8", "replace").encode(), grammar, path))
            at = time.perf_counter()
            inside = native.chunk_spans([(b, g) for b, g, _ in items], chunk_size=2048)
            mid = time.perf_counter()
            answers = pool.ask([request("c", 2048, g, b) for b, g, _ in items])
            rows = [a if isinstance(a, Fault) else spans(a, len(b)) for a, (b, *_) in zip(answers, items, strict=True)]
            for longest, size in sorted(pool.seconds, reverse=True)[:3]:
                slowest.append((round(longest, 2), size))
            pool.seconds.clear()
            taken["in process"] += mid - at
            taken["workers"] += time.perf_counter() - mid
            seen += len(items)
            for mine, theirs, (b, g, path) in zip(rows, inside, items, strict=True):
                if mine != theirs:
                    whys[mine.why if isinstance(mine, Fault) else "different"] += 1
                    print("   ", g, len(b), path, mine if isinstance(mine, Fault) else "different", flush=True)
        print(seen, "files", dict(whys), {k: round(v, 1) for k, v in taken.items()}, dict(pool.counts))
        print("slowest bodies, seconds and bytes:", sorted(slowest, reverse=True)[:12])
