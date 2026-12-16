import json, collections
cos = ["dev", "137", "138", "139"]
data = {}
for co in cos:
    for l in open(f"m_10_{co}.jsonl"):
        d = json.loads(l); data[(co, d["verb"], d["caller"])] = d
keys = []
for (co, v, c) in data:
    if (v, c) not in keys: keys.append((v, c))
print(f"{'verb':10} {'caller':7} | " + " | ".join(f"{co:>15}" for co in cos) + " | flags")
for v, c in keys:
    cells = []; rts = []
    for co in cos:
        d = data.get((co, v, c))
        if not d: cells.append(" " * 15); rts.append(None); continue
        w = d["warm"]; cells.append(f"{w['rt']:4}rt {w['ms']:7.0f}ms"); rts.append(w["rt"])
    flags = [f"{cos[i]}>{cos[i-1]}" for i in range(1, 4) if rts[i] is not None and rts[i-1] is not None and rts[i] > rts[i-1]]
    print(f"{v:10} {c:7} | " + " | ".join(cells) + " | " + ",".join(flags))
print()
print("cold round trips (fresh host, includes connect):")
for v, c in keys:
    print(f"{v:10} {c:7} | " + " | ".join(f"{data[(co,v,c)]['cold']['rt']:5}" if (co,v,c) in data else "     " for co in cos))
print()
print("warm bytes c2s / s2c:")
for v, c in keys:
    print(f"{v:10} {c:7} | " + " | ".join(f"{data[(co,v,c)]['warm']['c2s']:>9}/{data[(co,v,c)]['warm']['s2c']:<9}" if (co,v,c) in data else "  " for co in cos))
