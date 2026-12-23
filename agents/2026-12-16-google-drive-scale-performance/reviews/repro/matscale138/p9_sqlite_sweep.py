"""P9: SQLite sweep of 733k stale rows (120 callers x 1 stale stamp) inside one writer transaction, with a concurrent writer."""
import asyncio, os, sys, time, subprocess, json, sqlite3
sys.path.insert(0, os.path.dirname(__file__))
from vfs.storage.backends.sqlite import SQLiteStorage
from vfs.storage.backends.database.rights_materialization import sweep_stale_caller_spans
HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "p2.db")
c = sqlite3.connect(DB)
c.execute("DELETE FROM vfs_rights_spans WHERE stamp < 0"); 
for t in ("vfs_rights_spans", "vfs_rights_roads", "vfs_rights_span_state"):
    cols = [r[1] for r in c.execute(f"PRAGMA table_info({t})")]
    sel = ", ".join("stamp - 1000000" if x == "stamp" else x for x in cols)
    c.execute(f"INSERT OR IGNORE INTO {t} ({', '.join(cols)}) SELECT {sel} FROM {t} WHERE stamp > 0")
c.commit()
print({t: c.execute(f"select count(*) from {t}").fetchone()[0] for t in ("vfs_rights_spans", "vfs_rights_roads", "vfs_rights_span_state")})
c.close()
async def main():
    st = SQLiteStorage(path=DB)
    await st._host.ensure_ready()
    proc = subprocess.Popen([sys.executable, os.path.join(HERE, "_writer.py"), "10", "sweep", "1"], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    await asyncio.sleep(1.5)
    async with st._host.session_factory() as s:
        await s.connection(execution_options={"vfs_writer": True})
        t = time.perf_counter(); n = await sweep_stale_caller_spans(s, st._host.tables); await s.commit(); el = time.perf_counter()-t
    print(f"sweep removed {n} state rows; writer txn {el*1000:.0f}ms")
    out, err = proc.communicate(timeout=60)
    print("writer during sweep:", out.strip() or err[-600:])
    await st.close()
asyncio.run(main())
