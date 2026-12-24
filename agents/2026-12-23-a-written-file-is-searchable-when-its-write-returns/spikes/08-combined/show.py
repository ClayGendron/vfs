"""Prints the tier results as compact tables.

    uv run python show.py
"""

from __future__ import annotations

import json

from data import RESULTS

KINDS = ("rare-1", "common-1", "one-rare-3", "common-3", "mixed-8")


def main() -> None:
    for engine in ("postgres", "sqlite"):
        report = json.loads((RESULTS / f"tier-{engine}.json").read_text())
        report.pop("queries")
        print(f"\n{engine}, one-file writes: rows, binds, WAL KB (without images), ms p50 / p95 | after a checkpoint")
        for stop in ("100", "1000", "2500", "10000"):
            for size in ("median", "mean"):
                for label, run in report.items():
                    w = run[stop]["write"]
                    c, a = w[size], w.get("after_checkpoint", {"wal": 0, "ms": 0})
                    print(
                        f"{stop:>6} {size:6} {label:11} st {c['statements']:.0f} rows {c['rows']:6.1f} binds {c['binds']:5}"
                        f" wal {c['wal'] / 1e3:7.1f} ({(c['wal'] - c['wal_images']) / 1e3:6.1f}) ms {c['ms_p50']:6.2f} / {c['ms_p95']:6.2f}"
                        f" | {w['wal_mean_of_140_after_checkpoint'] / 1e3:6.0f} | {a['wal'] / 1e3:6.0f} KB {a['ms']:.2f} ms"
                        f" {run[stop].get('sustained', '')}"
                    )
        print(f"\n{engine}, search ms (fetch) and KB read")
        for stop in ("100", "500", "1000", "2500", "10000"):
            for label, run in report.items():
                if "search" in run[stop]:
                    s = run[stop]["search"]
                    cells = "  ".join(f"{s[k]['total']:7.1f} ({s[k]['fetch']:5.1f}) {s[k]['bytes'] / 1e3:7.0f}K" for k in KINDS)
                    size = sum(v for k, v in run[stop]["size"].items() if k != "vfs_chunks") / 1e6
                    print(f"{stop:>6} {label:8} {cells}  gram {run[stop]['gram_nominate_ms']} size {size:.0f} MB")


if __name__ == "__main__":
    main()
