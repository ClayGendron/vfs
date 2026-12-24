"""Whether two probe builds cut ordinary files alike. ``compare.py A.jsonl B.jsonl``, both from ``probe many``."""

from __future__ import annotations

import json
import sys


def read(path: str) -> dict[str, dict]:
    rows = (line.rstrip("\n").split("\t", 1) for line in open(path, encoding="utf-8"))
    return {f"{json.loads(text)['grammar']}:{name}": json.loads(text) for text, name in rows}


if __name__ == "__main__":
    first, second = read(sys.argv[1]), read(sys.argv[2])
    both = first.keys() & second.keys()
    differ = [
        name
        for name in both
        if (first[name]["cuts"], first[name]["parsed"]) != (second[name]["cuts"], second[name]["parsed"])
    ]
    calls = sum(first[name]["calls"] != second[name]["calls"] for name in both)
    print(f"files {len(both)}, cut differently {len(differ)}, callback counts differ {calls}")
    for name in sorted(differ)[:20]:
        print("  ", name, first[name]["spans"], second[name]["spans"], first[name]["parsed"], second[name]["parsed"])
