"""The whole hostile set of ``../04/hostile_set.py`` through the changed answer: no sound answer refused, and the largest peak of a worker.

``hostile_places.py LIBRARY``; about 90 seconds. It is a script and not a test of the suite for that reason.
"""

from __future__ import annotations

import importlib.util
import resource
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent / "04"), str(HERE.parent / "01")]
from hostile_set import ORDINARY, SET  # noqa: E402
from pool import Fault, GrammarPool, request  # noqa: E402

if __name__ == "__main__":
    library = sys.argv[1]
    spec = importlib.util.spec_from_file_location("_native", next(Path(library).glob("_native*")))
    native = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(native)
    whys, peak = Counter(), 0
    with GrammarPool(library, width=1) as pool:
        plain = pool.ask([request("c", 2048, "python", ORDINARY)])[0]
        for name, (op, grammar, text) in SET.items():
            if op == "i":
                continue
            answer, after = pool.ask([request(op, 2048, grammar, text), request("c", 2048, "python", ORDINARY)])
            assert after == plain, name
            whys[answer.why if isinstance(answer, Fault) else "rows"] += 1
            if not isinstance(answer, Fault):
                cut = native.cut_spans(text, answer) if op == "c" else native.cut_references(text, answer)
                assert cut is not None, (name, "a sound answer was refused")
            now = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
            if now > peak:
                peak = now
                print(f"{name}: largest peak so far {peak} KB", flush=True)
        print(dict(whys), dict(pool.counts))
    print("largest peak of a worker, KB:", resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
