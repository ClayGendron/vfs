import json, sys
h=json.load(open(sys.argv[1])); b=json.load(open(sys.argv[2])); n=0
for c in h["callers"]:
    for k in ("glob","glob_a","grep","grep_count","search","tree","trash"):
        hv,bv=h["callers"][c][k],b["callers"][c][k]
        if hv!=bv:
            n+=1; print(c,k,"head-only",sorted(map(str,set(map(tuple,hv[0]) if k=="grep_count" else hv[0])-set(map(tuple,bv[0]) if k=="grep_count" else bv[0]))),"base-only",sorted(map(str,set(map(tuple,bv[0]) if k=="grep_count" else bv[0])-set(map(tuple,hv[0]) if k=="grep_count" else hv[0]))),hv[1],bv[1])
    hs=dict(map(tuple,h["callers"][c]["search_scores"])); bs=dict(map(tuple,b["callers"][c]["search_scores"]))
    d=[(p,hs.get(p),bs.get(p)) for p in set(hs)|set(bs) if abs((hs.get(p) or -9)-(bs.get(p) or -9))>1e-3]
    if d: n+=1; print(c,"scores differ",len(d),d[:3])
    for dd,v in h["callers"][c]["ls"].items():
        if v!=b["callers"][c]["ls"].get(dd): n+=1; print(c,"ls",dd,v,b["callers"][c]["ls"].get(dd))
    if h["callers"][c]["stat"]!=b["callers"][c]["stat"]: n+=1; print(c,"stat")
    if h["callers"][c]["traverse"]!=b["callers"][c]["traverse"]: n+=1; print(c,"traverse")
print("diffs",n, "live", len(h["live"]), len(b["live"]))
