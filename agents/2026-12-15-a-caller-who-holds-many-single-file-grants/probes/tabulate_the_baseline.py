"""Turn one engine's baseline JSON (written by the measurement script) into the Markdown tables research.md quotes.

    uv run --no-sync python agents/2026-12-15-a-caller-who-holds-many-single-file-grants/probes/tabulate_the_baseline.py <path to baseline_<engine>_<name>.json>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main(path: str) -> None:
    found = json.loads(Path(path).read_text())
    by_n = found["by_n"]
    ns = list(by_n)
    labels = list(by_n[ns[0]]["calls"])
    print(f"# Baseline, {found['engine']}, {found['name']}, shared file {found['shared']}\n")
    print("Cells: cold ms / warm ms, then statements and bind values of one cold run; `!` marks a refusal or truncation.\n")
    print("| call | " + " | ".join(f"N={n}" for n in ns) + " |")
    print("|---|" + "---|" * len(ns))
    for label in labels:
        cells = []
        for n in ns:
            cold, warm = by_n[n]["calls"][label]["cold"], by_n[n]["calls"][label]["warm"]
            flag = " !" + ",".join(warm["errors"]) if warm["errors"] else ""
            cells.append(f"{cold['ms']} / {warm['ms']} ({cold['statements']} st, {cold['binds']} b){flag}")
        print(f"| {label} | " + " | ".join(cells) + " |")
    print("\n## Rows answered (warm run)\n")
    print("| call | " + " | ".join(f"N={n}" for n in ns) + " |")
    print("|---|" + "---|" * len(ns))
    for label in labels:
        print(f"| {label} | " + " | ".join(str(by_n[n]["calls"][label]["warm"]["rows"]) for n in ns) + " |")
    print("\n## Inner timers of one cold run: compile ms / road ms\n")
    print("| call | " + " | ".join(f"N={n}" for n in ns) + " |")
    print("|---|" + "---|" * len(ns))
    for label in labels:
        cells = [f"{by_n[n]['calls'][label]['cold']['compile_ms']} / {by_n[n]['calls'][label]['cold']['road_ms']}" for n in ns]
        print(f"| {label} | " + " | ".join(cells) + " |")
    print("\n## Bind bytes and SQL text bytes of one cold run\n")
    print("| call | " + " | ".join(f"N={n}" for n in ns) + " |")
    print("|---|" + "---|" * len(ns))
    for label in labels:
        cells = [f"{by_n[n]['calls'][label]['cold']['bind_bytes']} / {by_n[n]['calls'][label]['cold']['sql_bytes']}" for n in ns]
        print(f"| {label} | " + " | ".join(cells) + " |")
    print("\n## One rights change\n")
    print("| N | grant ms | next stat ms (compile ms) | revoke ms | next stat ms (compile ms) | cache weight bytes |")
    print("|---|---|---|---|---|---|")
    for n in ns:
        row = by_n[n]
        print(f"| {n} | {row['grant one more']['ms']} | {row['stat after the grant']['ms']} ({row['stat after the grant']['compile_ms']}) | "
              f"{row['revoke it']['ms']} | {row['stat after the revoke']['ms']} ({row['stat after the revoke']['compile_ms']}) | "
              f"{row['cache_weight_bytes']} |")


if __name__ == "__main__":
    main(sys.argv[1])
