"""Compare Node/EdgeRow field types and JSON dumps from traverse (model_construct vs model_validate)."""
import asyncio, json
from vfs.authority import Authority, Principal
from vfs.models import Edge, Entry
from vfs.paths import Path
from vfs.storage.backends.memory import InMemoryStorage

async def main():
    s = InMemoryStorage(); sysa = Authority.system()
    await s.write(entries=[Entry(path=Path("/d/a.sh"), content="#!/bin/sh\n"), Entry(path=Path("/d/b.md"), content="b")], parents=True, authority=sysa)
    await s.mkedge(edges=[Edge(source=Path("/d/a.sh"), target=Path("/d/b.md"), edge_type="t", weight=0.5, distance=1.0), Edge(source=Path("/d/a.sh"), target=Path("/d"), edge_type="t")], authority=sysa)
    await s.set_posture(path=Path("/"), posture="none", authority=sysa)
    await s.grant(path=Path("/d/b.md"), principal="bob", level="list", authority=sysa)
    await s.grant(path=Path("/d/a.sh"), principal="bob", level="read", authority=sysa)
    for who, a in (("system", sysa), ("bob", Authority.of(Principal("bob")))):
        r = await s.traverse(method="outbound", path=Path("/d/a.sh"), depth=2, authority=a)
        for n in r.nodes:
            d = {k: type(getattr(n, k)).__name__ for k in type(n).model_fields}
            print(who, "NODE", json.dumps(n.model_dump(mode="json"), sort_keys=True, default=str))
            print(who, "TYPES", json.dumps(d, sort_keys=True), "fields_set", sorted(n.model_fields_set))
        for e in r.edges:
            print(who, "EDGE", json.dumps(e.model_dump(mode="json"), sort_keys=True), type(e.source).__name__, sorted(e.model_fields_set))
    await s.close()
asyncio.run(main())
