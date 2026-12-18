"""Which traverse calls reach Visibility.filter_binds/filter_rows with whole rights (rights.py 911/928)."""
import asyncio
from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.database.rights import Visibility

hits = []
orig_b, orig_r = Visibility.filter_binds, Visibility.filter_rows
def fb(self, **k):
    hits.append(("filter_binds", self.rights.whole)); return orig_b(self, **k)
def fr(self, stmt, **k):
    hits.append(("filter_rows", self.rights.whole)); return orig_r(self, stmt, **k)
Visibility.filter_binds, Visibility.filter_rows = fb, fr

async def main():
    s = InMemoryStorage()
    sysa = Authority.system()
    await s.write(entries=[Entry(path=Path(f"/d/f{i}.txt"), content="x") for i in range(3)], parents=True, authority=sysa)
    await s.mkedge(edges=[Edge(source=Path("/d/f0.txt"), target=Path("/d/f1.txt"), edge_type="cites")], authority=sysa)
    await s.grant(path=Path("/"), principal="root_bob", level="list", authority=sysa)
    for who, auth in (("system", sysa), ("root-granted bob", Authority.of(Principal("root_bob")))):
        for depth in (1, None):
            hits.clear()
            r = await s.traverse(method="outbound", path=Path("/d/f0.txt"), depth=depth, authority=auth)
            print(who, "depth", depth, "nodes", len(r.nodes), "whole-rights filter calls:", hits)
    await s.close()
asyncio.run(main())
