import json, sys
r=json.load(open(sys.argv[1])); v=sys.argv[2]; m=sys.argv[3] if len(sys.argv)>3 else "custom"
for s in r["verbs"][v]["stmts"]:
    p=s.get("raw_"+m)
    if not p: 
        print("summary", s[m].get("blocks")); continue
    def walk(n,d=0):
        b=n.get("Shared Hit Blocks",0)+n.get("Shared Read Blocks",0)
        print("  "*d+f'{n["Node Type"]} {n.get("Relation Name","")} {n.get("Index Name","")} {n.get("Subplan Name","")} {n.get("Parent Relationship","")} loops={n.get("Actual Loops")} rows={n.get("Actual Rows")} blocks={b} {str(n.get("Index Cond",""))[:90]} {str(n.get("Filter",""))[:90]}')
        for c in n.get("Plans",[]): walk(c,d+1)
    walk(p)
