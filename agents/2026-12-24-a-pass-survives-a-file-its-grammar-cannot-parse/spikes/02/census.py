"""Every grammar against every hostile shape under the final limits. ``census.py WORK [SIZE..]``.

One child a parse, with 4 GB and 40 s, three at a time. Writes ``WORK/census-SIZE.jsonl`` and prints a summary.
"""

from __future__ import annotations

import json
import resource
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from final import COUNTS, options, share
from hostile import KINDS, body


def _bound() -> None:
    resource.setrlimit(resource.RLIMIT_AS, (4 << 30, 4 << 30))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))


def one(probe: str, grammar: str, kind: str, path: Path) -> dict:
    command = [probe, "one", grammar, str(path), *options(grammar)]
    row = {"grammar": grammar, "kind": kind, "by": [], "total_s": 0.0}
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=40, preexec_fn=_bound)
    except subprocess.TimeoutExpired:
        return row | {"outcome": "deadline", "total_s": 40.0}
    if done.returncode:
        return row | {"outcome": "died", "said": done.stderr[-200:]}
    row |= json.loads(done.stdout)
    row["outcome"] = "ok" if row["parsed"] else "stopped"
    if not row["parsed"]:
        row["by"] = [name for name in COUNTS if share(row, name) > 1]
    return row


if __name__ == "__main__":
    work = Path(sys.argv[1])
    probe = str(work / "probe/target/release/grammar-probe")
    named = subprocess.run([probe, "names"], capture_output=True, text=True, check=True).stdout.split()
    grammars = [name for name in named if name not in ("yaml", "terraform")]
    total: Counter[str] = Counter()
    for size in [int(text) for text in sys.argv[2:]] or [2_048, 32_768, 256_000, 2 << 20]:
        shapes = {kind: work / f"shape-{size}-{kind}" for kind in KINDS}
        for kind, path in shapes.items():
            path.write_bytes(body(kind, size))
        with ThreadPoolExecutor(3) as pool:
            rows = list(pool.map(lambda c: one(probe, *c, shapes[c[1]]), [(g, k) for g in grammars for k in KINDS]))
        (work / f"census-{size}.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        outcomes = Counter(row["outcome"] for row in rows)
        total += outcomes
        print(size, dict(outcomes), dict(Counter(row["by"][0] for row in rows if row["by"])))
        print("   most: heap", max(r.get("heap", 0) for r in rows), "process KB", max(r.get("peak_kb", 0) for r in rows))
        for row in sorted(rows, key=lambda r: -r["total_s"])[:4]:
            print("  ", row["grammar"], row["kind"], row["outcome"], row["by"], row["total_s"])
        for path in shapes.values():
            path.unlink()
    print("in all", sum(total.values()), dict(total))
