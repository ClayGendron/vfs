"""The slowest ordinary files on four lanes while other processes take the cores. ``loaded.py LIBRARY CORPUS BURNERS..``."""

import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pool import GrammarPool, request  # noqa: E402

library, corpus, *burners = sys.argv[1:]
slow = []
for line in Path(corpus).read_text().splitlines():
    grammar, path = line.split("\t")
    if grammar == "julia" and Path(path).exists() and 30_000 < Path(path).stat().st_size < 90_000:
        slow.append(request("c", 2048, grammar, Path(path).read_bytes().decode("utf-8", "replace").encode()))
for count in map(int, burners):
    burning = [subprocess.Popen([sys.executable, "-c", "while True: pass"]) for _ in range(count)]
    try:
        with GrammarPool(library, width=4, deadline=120.0) as pool:
            pool.ask(slow * 4)
            print(f"{count} burners on the cores: slowest of {len(slow) * 4} parses {max(pool.seconds)}, {dict(pool.counts)}", flush=True)
    finally:
        for process in burning:
            process.kill()
            process.wait()
