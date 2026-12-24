"""Prints the formats run as a table and writes results/formats.json, sizes.json and widths.json, which the study quotes.

    uv run --no-sync python show.py [tier size]      # default 25000
"""

from __future__ import annotations

import json
import sys
from collections import defaultdict

from data import RESULTS, SCRATCH, TIERS, WEIGHTS, load


def others(members: dict[str, list[int]]) -> None:
    """The size rule's runs and the widths run, each cut to its mean over the mix."""

    def mix(cells: list, pick) -> float:
        return round(sum(WEIGHTS[c] * sum(pick(cells[p]) for p in mine) / len(mine) for c, mine in members.items()), 2)

    sizes: dict = {}
    for run, at in (("sizes", -1), ("refused", 0)):
        for line in SCRATCH.joinpath(f"{run}.jsonl").open():
            r = json.loads(line)
            sizes.setdefault(run, {})[r["format"]] = {
                "stored": sum(r["stored"][at]), "largest": r["largest"], "gram_fpr": r["gram_fpr"],
                "mix_false": mix(r["cells"], lambda c: c[at][1]), "mix_false_bytes": round(mix(r["cells"], lambda c: c[at][2])),
            }  # fmt: skip
    RESULTS.joinpath("sizes.json").write_text(json.dumps(sizes) + "\n")
    widths = []
    for line in SCRATCH.joinpath("widths.jsonl").open():
        r = json.loads(line)
        widths.append({k: r[k] for k in ("format", "pick", "width")} | {
            "mix_false": mix(r["cells"], lambda c: c[0]), "trigrams_tested_a_row": round(mix(r["cells"], lambda c: c[1] / TIERS[-1]), 2),
            "terms": mix(r["cells"], lambda c: c[2]),
        })  # fmt: skip
    RESULTS.joinpath("widths.json").write_text(json.dumps(widths, indent=0) + "\n")


def main() -> None:
    data = load()
    kept = [data["patterns"][i] for i in data["kept"]]
    hits = [data["hits"][i] for i in data["kept"]]
    sizes = [len(t.encode()) for _, _, t in data["tier"]]
    members = defaultdict(list)
    for i, p in enumerate(kept):
        members[p["class"]].append(i)
    out: dict = {"classes": {}, "formats": {}}
    rows = [json.loads(line) for line in SCRATCH.joinpath("formats.jsonl").open()]
    exact = next(r for r in rows if r["format"] == "exact-forward")["cells"]
    for cls, mine in members.items():
        out["classes"][cls] = {
            t: {
                "patterns": len(mine),
                "matches": round(sum(sum(hits[p][:t]) for p in mine) / len(mine), 2),
                "exact_candidates": round(sum(exact[p][at][0] for p in mine) / len(mine), 2),
            }
            for at, t in enumerate(TIERS)
        }
    for r in rows:
        one = {k: r[k] for k in ("largest", "gram_fpr", "gram_theory", "bits_set", "bits_ideal")}
        one["stored_a_file"] = round(sum(r["stored"][-1]) / TIERS[-1], 1)
        one["tiers"] = {}
        for at, t in enumerate(TIERS):
            by = {}
            for cls, mine in members.items():
                mean = [sum(r["cells"][p][at][j] for p in mine) / len(mine) for j in range(5)]
                by[cls] = {"false": round(mean[1], 2), "false_bytes": round(mean[2]), "given": round(mean[3], 2), "naive": round(mean[4], 2)}
            mix = sum(WEIGHTS[c] * by[c]["false_bytes"] for c in by)
            one["tiers"][t] = {
                "stored": sum(r["stored"][at]), "classes": by, "mix_false": round(sum(WEIGHTS[c] * by[c]["false"] for c in by), 2),
                "mix_false_bytes": round(mix), "mix_total": round(mix + sum(r["stored"][at])),
                "worst_total": round(max(b["false_bytes"] for b in by.values()) + sum(r["stored"][at])),
                "worst_class": max(by, key=lambda c: by[c]["false_bytes"]),
            }  # fmt: skip
        out["formats"][r["format"]] = one
    out["body_bytes"] = {t: sum(sizes[:t]) for t in TIERS}
    RESULTS.joinpath("formats.json").write_text(json.dumps(out) + "\n")
    others(members)
    tier = int(sys.argv[1]) if len(sys.argv) > 1 else TIERS[-1]
    print("tier", tier, "body MB", out["body_bytes"][tier] / 1e6)
    for cls, row in out["classes"].items():
        print(f"{cls:12}", row[tier])
    order = sorted(out["formats"].items(), key=lambda kv: kv[1]["stored_a_file"])
    print(f"{'format':42}{'B/file':>8}{'max':>8}{'fpr':>8}{'theory':>8}" + "".join(f"{c[:7]:>8}" for c in members) + f"{'mix':>8}{'mixMB':>7}{'totMB':>7}{'worst':>7}")
    for name, f in order:
        t = f["tiers"][tier]
        print(
            f"{name:42}{f['stored_a_file']:8.0f}{f['largest']:8}{f['gram_fpr']:8.4f}{f['gram_theory']:8.4f}"
            + "".join(f"{t['classes'][c]['false']:8.0f}" for c in members)
            + f"{t['mix_false']:8.0f}{t['mix_false_bytes'] / 1e6:7.1f}{t['mix_total'] / 1e6:7.1f}{t['worst_total'] / 1e6:7.1f}"
        )


if __name__ == "__main__":
    main()
