"""Print the study's Markdown tables from the JSON results: ``uv run python tables.py``."""

from __future__ import annotations

import json
import pathlib
import statistics

HERE = pathlib.Path(__file__).parent
PHASES = {
    "chunk_dirty": "chunk", "build_epoch": "grams", "build_delta": "grams", "build_lexical_epoch": "lexical",
    "build_lexical_delta": "lexical", "publish_epoch": "publish", "publish_delta": "publish",
    "reclaim_epochs": "reclaim", "collect_segment_drift": "drift", "collect_edge_drift": "drift",
    "collect_flag_drift": "drift", "_embed_step": "embed",
}  # fmt: skip
ASKED = ("grep word", "grep phrase", "search word", "search phrase", "search passage",
         "lexical word", "lexical phrase", "lexical passage")  # fmt: skip


def load(name):
    path = HERE / name
    return json.loads(path.read_text()) if path.exists() else None


def line(*cells):
    print("| " + " | ".join(str(c) for c in cells) + " |")


def head(*cells):
    line(*cells)
    line(*("---" for _ in cells))


def writes(engine, data):
    print(f"\n### Writes, {engine}\n")
    head("call", "body KB a file", "statements", "rows a file", "WAL KB a call", "WAL KB a file", "ms a call", "ms a file")
    groups = {}
    for row in data["writes"]:
        groups.setdefault((row["label"], row["files"]), []).append(row)
    for (label, files), rows in groups.items():
        mid = {k: statistics.median(r[k] for r in rows) for k in ("statements", "rows_written", "seconds", "body_bytes")}
        wal = statistics.median(r["wal"]["wal_bytes"] for r in rows)
        line(f"{label}, {files:,}", f"{mid['body_bytes'] / files / 1024:.1f}", f"{mid['statements']:g}",
             f"{mid['rows_written'] / files:.1f}", f"{wal / 1024:,.0f}", f"{wal / files / 1024:.1f}",
             f"{mid['seconds'] * 1000:,.0f}", f"{mid['seconds'] * 1000 / files:.2f}")  # fmt: skip


def passes(engine, data):
    print(f"\n### Passes, {engine}\n")
    names = ("chunk", "grams", "lexical", "publish", "reclaim", "drift", "embed")
    head("pass", "dirty", "statements", "rows written", "WAL MB", "s", *(f"{n} s / stmts" for n in names))
    for row in data["refreshes"]:
        spent = {n: [0.0, 0] for n in names}
        for phase, cost in row.get("phases", {}).items():
            if phase in PHASES:
                spent[PHASES[phase]][0] += cost["seconds"]
                spent[PHASES[phase]][1] += cost["statements"]
        line(f"{row['verb']}, {row['label']}", f"{row['dirty']:,}", f"{row['statements']:,}", f"{row['rows_written']:,}",
             f"{row['wal']['wal_bytes'] / 1e6:,.1f}", f"{row['seconds']:.1f}",
             *(f"{s:.1f} / {n}" for s, n in spent.values()))  # fmt: skip


def levels(engine, data):
    print(f"\n### Reads as the dirty count grows, {engine}\n")
    names = list(data["levels"][0]["cost"])
    head("state", "dirty", *(f"{n}: stmts / rows / MB / s" for n in names))
    for row in data["levels"]:
        line(row["label"], f"{row['dirty']:,}", *(
            f"{c['statements']} / {c['rows_read']:,} / {c['text_bytes_read'] / 1e6:.1f} / {c['seconds']:.2f}"
            for c in row["cost"].values()))  # fmt: skip
    print(f"\n### Found or not, {engine}: rank in ten, or (rank in a thousand), or no\n")
    head("state", "probe", *ASKED, "vector leg", "warnings")
    for row in data["levels"]:
        for probe, asks in row["probes"].items():
            cells = [a["rank"] or (f"({a['rank_in_1000']})" if a["rank_in_1000"] else "no") for a in asks]
            cells = ["yes" if n < 2 and c != "no" else c for n, c in enumerate(cells)]
            warned = sorted({r.split(" {")[0][:110] for a in asks for r in a["records"] if "no embedding" not in r})
            line(row["label"], probe, *cells, asks[4]["in_vector_leg"], "; ".join(warned) or "none")


def main():
    for engine in ("sqlite", "postgres"):
        if data := load(f"gap-{engine}.json"):
            writes(engine, data)
            passes(engine, data)
            levels(engine, data)
            print(data.get("sizes"))
    if data := load("distributions.json"):
        print("\n### Derived material\n")
        head("measure", "p10", "median", "p90", "p99", "max", "mean")
        for name, m in data["measures"].items():
            line(name, *(f"{m[k]:,}" for k in ("p10", "p50", "p90", "p99", "max", "mean")))
    if data := load("kernels.json"):
        print("\n### One file at a time\n", data["overheads"], "\n")
        head("kernel", "µs at 3 to 5 KB", "median file", "p90 file", "µs a KB over all")
        for name, m in data["single"].items():
            line(name, m["us_at_4kb"], m["us_per_file"]["p50"], m["us_per_file"]["p90"], m["us_total_per_kb"])
        print("\n### Batches: CPU µs a file, and wall µs a file\n")
        sizes = list(data["batches"])
        head("kernel", *(f"{int(s):,} files" for s in sizes))
        for name in data["single"]:
            line(name, *(f"{data['batches'][s][name]['cpu_us_per_file']:,} / {data['batches'][s][name]['wall_us_per_file']:,}" for s in sizes))
    print(load("rowsize.json"))


main()
