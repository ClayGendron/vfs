"""The distinct-trigram distribution of real files, by population and by body size. Writes results/distribution.json."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path

from corpus import MAX_DISTINCT_GRAMS, all_grams, read_all

POINTS = (10, 25, 50, 75, 90, 95, 99)


def spread(values: list[int]) -> dict[str, float]:
    ordered = sorted(values)
    at = {f"p{p}": ordered[min(len(ordered) - 1, len(ordered) * p // 100)] for p in POINTS}
    return {"n": len(ordered), "mean": round(sum(ordered) / len(ordered)), **at, "max": ordered[-1]}


def main() -> None:
    names, bodies, skipped = read_all()
    sizes = [len(b.encode()) for b in bodies]
    grams = all_grams(bodies)
    counts = [len(g) for g in grams]
    out = {"skipped": skipped, "bytes": spread(sizes), "distinct_grams": spread(counts)}
    out["over_cap"] = sum(c > MAX_DISTINCT_GRAMS for c in counts)
    bands = [(0, 1024), (1024, 3072), (3072, 5120), (5120, 10240), (10240, 32768), (32768, 1 << 20)]
    out["by_size"] = {
        f"{lo}-{hi}": spread([c for c, s in zip(counts, sizes, strict=True) if lo <= s < hi]) for lo, hi in bands
    }
    kinds: dict[str, list[int]] = {}
    for name, c, s in zip(names, counts, sizes, strict=True):
        if 3072 <= s < 5120:
            kinds.setdefault("prose" if name.endswith((".md", ".txt", ".rst", ".sgml")) else "code", []).append(c)
    out["at_4KB"] = {k: spread(v) for k, v in kinds.items()}
    df: Counter[int] = Counter()
    for i, g in enumerate(grams):
        df.update(g)
        if i + 1 in (100, 1000, 2500, 10000, 25000):
            out.setdefault("vocabulary", {})[i + 1] = {"grams": len(df), "pairs": sum(df.values())}
    Path(__file__).parent.joinpath("results/distribution.json").write_text(json.dumps(out, indent=1) + "\n")
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
