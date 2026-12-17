"""Hammer the PR139 statement cache from threads (shared Table family): does FIFO eviction race?"""
import sys, threading
from tests.support.vids import TEST_MINT
from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database import traverse as tm
from vfs.storage.backends.database.dialects import PROFILES

sys.setswitchinterval(1e-6)
tables = build_vfs_tables()
site = tm.Site(tables, PROFILES["sqlite"], 32668, TEST_MINT)
errors = []
def work(tid):
    for i in range(400):
        req = tm.GraphRequest("outbound", 2, (f"t{tid}_{i}",), (), False, None, frozenset({"path", "kind"}))
        try:
            tm._cached_cte_exec(site, req, ["0" * 26], None, 2048)
        except Exception as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
ts = [threading.Thread(target=work, args=(t,)) for t in range(8)]
[t.start() for t in ts]; [t.join() for t in ts]
print("errors", len(errors), sorted(set(errors))[:5])
print("bucket size", len(tables.entry.info[tm._CTE_STMT_CACHE_KEY]))
