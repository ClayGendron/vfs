"""Capture each SELECT a verb issues and re-run it under EXPLAIN on the same engine."""
import time
from sqlalchemy import event, text

class Capture:
    def __init__(self, storage):
        self.eng = storage._host.engine.sync_engine
        self.stmts = []
    def __enter__(self):
        event.listen(self.eng, "before_cursor_execute", self._b)
        return self
    def __exit__(self, *a):
        event.remove(self.eng, "before_cursor_execute", self._b)
    def _b(self, conn, cur, statement, params, ctx, many):
        if statement.lstrip().upper().startswith(("SELECT", "WITH")) and "pg_catalog" not in statement:
            self.stmts.append((statement, params))

async def explain_all(storage, cap, pg: bool, show_plan_for=None, top=3):
    out = []
    async with storage._host.engine.connect() as conn:
        raw = await conn.get_raw_connection()
        drv = raw.driver_connection
        for sql, params in cap.stmts:
            if pg:
                plan = await drv.fetch("EXPLAIN (ANALYZE, BUFFERS, FORMAT TEXT) " + sql, *params)
                lines = [r[0] for r in plan]
            else:
                cur = await drv.execute("EXPLAIN QUERY PLAN " + sql, params)
                lines = [" ".join(str(x) for x in r) for r in await cur.fetchall()]
            exec_ms = 0.0
            for l in lines:
                if "Execution Time" in l:
                    exec_ms = float(l.split(":")[1].split()[0])
            out.append((exec_ms, sql, lines))
    return out
