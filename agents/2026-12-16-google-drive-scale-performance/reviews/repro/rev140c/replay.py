import json, sqlite3, sys, shutil
d = sys.argv[1]
s = json.load(open(f"{d}/stmts.json"))
shutil.copy(f"{d}/cap_copy.sqlite", f"{d}/r_{sys.version_info[1]}.sqlite")
c = sqlite3.connect(f"{d}/r_{sys.version_info[1]}.sqlite")
print("sqlite", sqlite3.sqlite_version)
for i in (5, 9, 10, 11):
    q, p = s[i]
    try:
        rows = c.execute(q, p).fetchall()
        steps = None
        plan = c.execute("EXPLAIN QUERY PLAN " + q, p).fetchall()
        print(i, "rows", len(rows), "hash", __import__("hashlib").md5(repr(sorted(map(repr, rows))).encode()).hexdigest()[:8], "tempbtrees", sum('TEMP B-TREE' in r[-1] for r in plan), "materialize", sum('MATERIALIZE' in r[-1] for r in plan), "scans", [r[-1] for r in plan if r[-1].startswith('SCAN')][:6])
        if i == 5: print("   sample", sorted(rows)[:4])
    except Exception as e:
        print(i, "ERR", e)
