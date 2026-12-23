import sqlite3, struct, sqlite_vec, math
c = sqlite3.connect(":memory:"); c.enable_load_extension(True); sqlite_vec.load(c)
def pk(v): return struct.pack(f"{len(v)}f", *v)
for name, a, b in [("zero row", [0,0,0,0], [1,0,0,0]), ("zero query", [1,0,0,0], [0,0,0,0]),
                   ("nan row", [float('nan'),0,0,0], [1,0,0,0]), ("dim mismatch", [1,0,0], [1,0,0,0])]:
    try:
        print(name, c.execute("select vec_distance_cosine(?, ?)", (pk(a), pk(b))).fetchone())
    except Exception as e:
        print(name, "ERROR", type(e).__name__, e)
c.execute("create table t(id int, e blob)")
c.executemany("insert into t values (?,?)", [(1, pk([0,0,0,0])), (2, pk([1,0,0,0])), (3, pk([0,1,0,0])), (4, pk([float('nan'),0,0,0]))])
print("order asc:", c.execute("select id, vec_distance_cosine(e, ?) d from t order by d, id", (pk([1,0.1,0,0]),)).fetchall())
print("order nulls last:", c.execute("select id, vec_distance_cosine(e, ?) d from t order by d nulls last, id", (pk([1,0.1,0,0]),)).fetchall())
