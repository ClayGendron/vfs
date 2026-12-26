"""Which mutant-ledger rows name a test that set B takes, and which name a test that no longer exists."""
import ast, pathlib, re, sys
sys.argv=["x"]
import rows
ROOT=rows.ROOT
allnames={}
for p in (ROOT/"tests").rglob("*.py"):
    for n in ast.walk(ast.parse(p.read_text())):
        if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)): allnames.setdefault(n.name,set()).add(str(p.relative_to(ROOT)))
inB={}
for k,r in rows.ROWS.items():
    if rows.RANK[r["conf"]]<=2:
        for b in rows.BOOKS:
            for i in rows.ids_of(r,b):
                inB.setdefault(i.split("[")[0].rsplit("::",1)[1],{}).setdefault(k,[]).append(i)
total={}
for i in [x for b in rows.BOOKS.values() for g in b.values() for x in g]: total.setdefault(i.split("[")[0].rsplit("::",1)[1],[]).append(i)
def main():
    for line in (ROOT/"context/standards/mutant-ledger.md").read_text().splitlines():
        m=re.match(r"\| ([A-Z]+\d+[a-z]?) \|",line)
        if not m: continue
        cells=re.split(r"(?<!\\)\|",line)
        key=m[1]; killers=cells[5]
        names=re.findall(r"\b[Tt]est_?\w+",killers)
        fn=[n for n in names if n.startswith("test_") and not re.search(re.escape(n)+r"\.py",killers)]
        gone=[n for n in fn if n not in allnames]
        cls=[n for n in names if n.startswith("Test") and n not in allnames]
        hit={n:{k:f"{len(v)}/{len(total[n])}" for k,v in inB[n].items()} for n in fn if n in inB}
        src=re.findall(r"src/[\w/]+\.py|crates/[\w/\-]+\.rs",cells[3])
        lost=[s for s in src if not (ROOT/s).exists()]
        retired="retired" in cells[2][:60]
        if gone or cls or hit or lost: print(key,"RETIRED" if retired else "","| HIT",hit,"| GONE",gone,cls,"| NOSRC",lost)
main()
