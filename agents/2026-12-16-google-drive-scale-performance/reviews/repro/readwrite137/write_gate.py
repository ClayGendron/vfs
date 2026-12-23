"""Write-gate matrix: does every write the dev gate refused still refuse after PR 137 skips posture reads?

usage: write_gate.py <url>   (run in each checkout, diff the output)
"""

import asyncio
import sys

from vfs import DatabaseStorage, Entry
from vfs.authority import Authority, Principal
from vfs.paths import Path

URL = sys.argv[1]


def show(label, res):
    rows = sorted((str(r.path), r.status) for r in res.rows)
    errs = sorted((str(e.path), str(e.kind)) for e in res.errors)
    print(f"{label:55s} ok={res.success} rows={rows} errs={errs}")


async def main():
    system, anon = Authority.system(), Authority.anonymous()
    bob = Authority.of(Principal("bob"))
    storage = DatabaseStorage(url=URL)
    try:
        seed = [Entry(path=Path(p), content="seed") for p in (
            "/g/a.txt", "/g/sub/b.txt", "/sec/s.txt", "/sec/hole/inner.txt", "/pubw/p.txt", "/pubr/r.txt",
            "/g/closed/c.txt", "/mix/d1/x.txt")]
        assert (await storage.write(entries=seed, parents=True, authority=system)).success
        for path, posture in (("/", "none"), ("/pubw", "read_write"), ("/pubr", "read"), ("/g/closed", "none"),
                              ("/pubw/narrow", "list")):
            r = await storage.set_posture(path=Path(path), posture=posture, authority=system)
            print("posture", path, posture, r.success, [str(e.kind) for e in r.errors])
        for path, level in (("/g", "read_write"), ("/sec/hole/inner.txt", "read_write"), ("/mix/d1", "add")):
            r = await storage.grant(path=Path(path), principal="bob", level=level, authority=system)
            print("grant", path, level, r.success)
        cases = [
            ("bob create covered", bob, [Entry(path=Path("/g/new.txt"), content="x")], {}),
            ("bob create covered deep parents", bob, [Entry(path=Path("/g/n1/n2/n3.txt"), content="x")], {"parents": True}),
            ("bob create under posture-none subdir of grant", bob, [Entry(path=Path("/g/closed/new.txt"), content="x")], {}),
            ("bob overwrite in posture-none subdir of grant", bob, [Entry(path=Path("/g/closed/c.txt"), content="y")], {}),
            ("bob create via posture rw", bob, [Entry(path=Path("/pubw/new.txt"), content="x")], {}),
            ("bob create via posture rw, parents", bob, [Entry(path=Path("/pubw/q/new.txt"), content="x")], {"parents": True}),
            ("bob create in narrowed posture", bob, [Entry(path=Path("/pubw/narrow/new.txt"), content="x")], {"parents": True}),
            ("bob create in read posture", bob, [Entry(path=Path("/pubr/new.txt"), content="x")], {}),
            ("bob create in sec", bob, [Entry(path=Path("/sec/new.txt"), content="x")], {}),
            ("bob create sibling of child grant", bob, [Entry(path=Path("/sec/hole/sib.txt"), content="x")], {}),
            ("bob overwrite child grant", bob, [Entry(path=Path("/sec/hole/inner.txt"), content="y")], {}),
            ("bob create beneath file grant", bob, [Entry(path=Path("/sec/hole/inner.txt/x"), content="y")], {"parents": True}),
            ("bob overwrite sec", bob, [Entry(path=Path("/sec/s.txt"), content="y")], {}),
            ("bob create /newtop parents", bob, [Entry(path=Path("/newtop/x.txt"), content="x")], {"parents": True}),
            ("bob add-level create", bob, [Entry(path=Path("/mix/d1/new.txt"), content="x")], {}),
            ("bob add-level overwrite others", bob, [Entry(path=Path("/mix/d1/x.txt"), content="y")], {}),
            ("bob add-level create new dir", bob, [Entry(path=Path("/mix/d1/z/new.txt"), content="x")], {"parents": True}),
            ("bob mixed batch", bob, [Entry(path=Path("/g/m1.txt"), content="x"), Entry(path=Path("/sec/m2.txt"), content="x"),
                                      Entry(path=Path("/pubw/m3.txt"), content="x")], {}),
            ("anon create posture rw", anon, [Entry(path=Path("/pubw/anon.txt"), content="x")], {}),
            ("anon create posture read", anon, [Entry(path=Path("/pubr/anon.txt"), content="x")], {}),
            ("anon create in narrow", anon, [Entry(path=Path("/pubw/narrow/anon.txt"), content="x")], {"parents": True}),
            ("anon create /g", anon, [Entry(path=Path("/g/anon.txt"), content="x")], {}),
        ]
        for label, who, ents, kw in cases:
            show(label, await storage.write(entries=ents, authority=who, **kw))
        for label, who, src, dst in (
                                                ("bob mkdir sec", bob, None, "/sec/newdir"),
            ("bob mkdir g", bob, None, "/g/newdir"),
        ):
            if src is None:
                show(label, await storage.mkdir(path=Path(dst), authority=who))
            elif "copy" in label:
                show(label, await storage.copy(src=Path(src), dest=Path(dst), authority=who))
            else:
                show(label, await storage.move(src=Path(src), dest=Path(dst), authority=who))
    finally:
        await storage.close()


asyncio.run(main())
