"""Diff two fuzz result files query by query.  usage: diff.py BASE.jsonl OTHER.jsonl [--show N] [--hub]"""

from __future__ import annotations

import json
import sys
from collections import Counter

sys.argv += []
base_path, other_path = sys.argv[1], sys.argv[2]
show = int(sys.argv[sys.argv.index("--show") + 1]) if "--show" in sys.argv else 5
hub = "densefs" if "--densefs" in sys.argv else ("dense" if "--dense" in sys.argv else ("--hub" in sys.argv))
sys.path.insert(0, __file__.rsplit("/", 1)[0])


def load(p):
    out = {}
    for line in open(p):
        d = json.loads(line)
        out[d["seed"]] = d
    return out


base, other = load(base_path), load(other_path)
cats = Counter()
examples = {}
total = 0
callers = Counter()
for seed in sorted(set(base) & set(other)):
    b, o = base[seed], other[seed]
    if "build_error" in b or "build_error" in o:
        cats["build_error"] += 1
        examples.setdefault("build_error", []).append((seed, b.get("build_error", "")[-300:], o.get("build_error", "")[-300:]))
        continue
    # reconstruct queries
    import importlib.util

    spec = importlib.util.spec_from_file_location("gen", __file__.rsplit("/", 1)[0] + "/gen.py")
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    case = gen.gen_case(seed, hub)
    for i, (rb, ro) in enumerate(zip(b["results"], o["results"])):
        total += 1
        q = case["queries"][i]
        if rb == ro:
            continue
        kinds = []
        if "exception" in rb or "exception" in ro:
            kinds.append("exception")
        else:
            nb = {n[0]: n[1] for n in rb["nodes"]}
            no = {n[0]: n[1] for n in ro["nodes"]}
            if set(nb) != set(no):
                extra = set(no) - set(nb)
                if extra:
                    kinds.append("EXTRA_NODES" + ("_restricted" if q["caller"] != "system" else ""))
                if set(nb) - set(no):
                    kinds.append("missing_nodes")
            elif nb != no:
                kinds.append("depth")
            elif [n[0] for n in rb["nodes"]] != [n[0] for n in ro["nodes"]]:
                kinds.append("order")
            elif rb["nodes"] != ro["nodes"]:
                kinds.append("node_fields")
            eb = {tuple(e[:3]) for e in rb["edges"]}
            eo = {tuple(e[:3]) for e in ro["edges"]}
            if eo - eb:
                kinds.append("EXTRA_EDGES" + ("_restricted" if q["caller"] != "system" else ""))
            if eb - eo:
                kinds.append("missing_edges")
            if eb == eo and rb["edges"] != ro["edges"]:
                kinds.append("edge_order_or_measure")
            if rb["errors"] != ro["errors"]:
                kinds.append("errors")
            if rb["success"] != ro["success"]:
                kinds.append("success")
        for k in kinds:
            cats[k] += 1
            examples.setdefault(k, []).append((seed, i, q, rb, ro))
print("queries compared", total)
print(dict(cats))
for k, exs in examples.items():
    print("=====", k, len(exs))
    for ex in exs[:show]:
        if k == "build_error":
            print(ex)
            continue
        seed, i, q, rb, ro = ex
        print("seed", seed, "q", i, json.dumps(q))
        if "exception" in rb or "exception" in ro:
            print("  base:", rb.get("exception"), " other:", ro.get("exception"))
            continue
        nb = {n[0]: n[1] for n in rb["nodes"]}
        no = {n[0]: n[1] for n in ro["nodes"]}
        print("  nodes base-only:", {p: d for p, d in nb.items() if no.get(p) != d})
        print("  nodes other-only:", {p: d for p, d in no.items() if nb.get(p) != d})
        eb = {tuple(e[:3]) for e in rb["edges"]}
        eo = {tuple(e[:3]) for e in ro["edges"]}
        print("  edges base-only:", sorted(eb - eo)[:8], " other-only:", sorted(eo - eb)[:8])
        if rb["errors"] != ro["errors"]:
            print("  errors base:", rb["errors"], "\n  errors other:", ro["errors"])
