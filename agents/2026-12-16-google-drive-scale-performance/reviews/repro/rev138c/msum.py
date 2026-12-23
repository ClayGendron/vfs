import json, glob, sys
for f in sorted(glob.glob(sys.argv[1] if len(sys.argv)>1 else "m_*.json")):
    r = json.load(open(f))
    bad = []
    tot = {}
    for v, x in r["verbs"].items():
        for i, s in enumerate(x["stmts"]):
            for m in ("custom", "generic"):
                y = s.get(m, {})
                if "error" in y: bad.append(f"{v}#{i}/{m} ERROR {y['error'][:80]}"); continue
                seq = [q for q in y["seq"] if q[0] in ("vfs_grants", "vfs_entries")]
                if seq or y["temp"] or y["subplans_on_grants"]:
                    bad.append(f"{v}#{i}/{m} seq={seq} temp={y['temp']} subplan_grants={y['subplans_on_grants']}")
                tot.setdefault((v, m), 0); tot[(v, m)] += y["blocks"]
    print(f.split("/")[-1], r.get("server","?")[:5], "grants", r.get("grants_rows"), "mine", r.get("mine"),
          "blocks", {f"{v}/{m[0]}": b for (v, m), b in tot.items()})
    for b in bad: print("   BAD", b)
