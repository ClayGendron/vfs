import json, random
from sqlalchemy import select
from sqlalchemy.dialects import postgresql, sqlite
from vfs.models.rows import build_vfs_tables
from vfs.storage.backends.database.dialects import POSTGRESQL, SQLITE
from vfs.storage.backends.database.ranges import row_visible
from vfs.storage.grants import OwnerArm, Rights, cover_all
rng = random.Random(0)
t = build_vfs_tables().entry if hasattr(build_vfs_tables(), "entry") else None
def path():
    return "/" + "/".join("".join(rng.choice("abcdefghij") for _ in range(9)) for _ in range(6))  # depth 6, 61 bytes
for n in (50, 1000, 10000):
    prefixes = sorted({path() for _ in range(n)})
    r = Rights("read", cover_all(prefixes), (OwnerArm("bob", ("/",)),))
    for prof, dia in ((POSTGRESQL, postgresql.asyncpg.dialect()), (SQLITE, sqlite.dialect())):
        pred, binds = row_visible(t, r.span_pieces(), r.owner_road_pieces(), r.hole_pieces(), r.need, prof, include_directories=True)
        c = select(t.c.path).where(pred).compile(dialect=dia)
        size = 0
        for v in c.params.values():
            size += sum(len(x.encode()) + 4 for x in v) if isinstance(v, list) else len(str(v).encode())
        print(prof.name, n, "grants: bind values", len(c.params), "payload bytes", size, "declared binds", binds)
