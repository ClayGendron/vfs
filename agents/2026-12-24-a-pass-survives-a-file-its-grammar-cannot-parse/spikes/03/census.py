"""Every grammar by every hostile shape under the final limits, on a 2 MiB stack. ``census.py WORK [SIZE..]``."""

from __future__ import annotations

import json
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from final import options, parse

from hostile import KINDS, body

if __name__ == "__main__":
    work = Path(sys.argv[1])
    probe = str(work / "probe/target/release/grammar-probe")
    named = subprocess.run([probe, "names"], capture_output=True, text=True, check=True).stdout.split()
    grammars = [name for name in named if name not in ("yaml", "terraform")]
    total: Counter[str] = Counter()
    for size in [int(text) for text in sys.argv[2:]] or [2_048, 32_768, 256_000, 2 << 20]:
        for kind in KINDS:
            (work / f"shape-{size}-{kind}").write_bytes(body(kind, size))
        cells = [(g, str(work / f"shape-{size}-{k}")) for g in grammars for k in KINDS]
        with ThreadPoolExecutor(3) as pool:
            rows = list(pool.map(lambda cell: parse(probe, *cell, options(cell[0])), cells))
        (work / f"census-{size}.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        outcomes = Counter(row["outcome"] for row in rows)
        total += outcomes
        first = Counter(row["by"][0] if row["by"] else "scanner" for row in rows if row["outcome"] == "stopped")
        print(size, dict(outcomes), dict(first))
        for field in ("heap", "peak_kb", "merge_depth", "scanner_stack"):
            most = max(rows, key=lambda row: row.get(field, 0))
            print("   most", field, most.get(field), most["grammar"], Path(most["path"]).name)
        reads = [row for row in rows if row["by"][:1] == ["reads"]]
        for row in sorted(reads, key=lambda row: -row["reads"])[:3]:
            print("   reads", row["reads"], row["grammar"], Path(row["path"]).name, row["total_s"])
        for row in sorted(rows, key=lambda row: -row["total_s"])[:5]:
            print("  ", row["grammar"], Path(row["path"]).name, row["outcome"], row["by"], row["total_s"], row.get("said", ""))
    print("in all", sum(total.values()), dict(total))
