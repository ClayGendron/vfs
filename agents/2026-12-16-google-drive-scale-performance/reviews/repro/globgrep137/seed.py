"""Seed: small dirs /g/gNNNNN with one file each, posture none, grants for bob50/bob1000. Usage: seed.py <url> <ndirs>."""

import asyncio
import sys
import time

from vfs.authority import Authority
from vfs.models import Entry
from vfs.paths import Path
from vfs.storage.backends.database import DatabaseStorage

SYSTEM = Authority.system()


async def main(url: str, ndirs: int) -> None:
    s = DatabaseStorage(url=url)
    try:
        t = time.time()
        base = [Entry(path=Path(p), content="lantern seed\n") for p in ("/w/seed.md", "/t/seed.md", "/deep/seed.md")]
        assert (await s.write(entries=base, parents=True, authority=SYSTEM)).success
        for lo in range(0, ndirs, 5000):
            batch = [Entry(path=Path(f"/g/g{n:05}/f.md"), content=f"lantern g{n} zqxrare{n % 997}\n") for n in range(lo, min(ndirs, lo + 5000))]
            r = await s.write(entries=batch, parents=True, authority=SYSTEM)
            assert r.success, r.errors[:2]
        print("wrote", time.time() - t)
        assert (await s.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
        t = time.time()
        for n in range(1000):
            names = ["bob1000"] + (["bob50"] if n % 20 == 0 else [])
            for who in names:
                g = await s.grant(path=Path(f"/g/g{n * (ndirs // 1000):05}"), principal=who, level="read", authority=SYSTEM)
                assert g.success, g.errors
        # three file grants inside the wide directory, made before the bulk rows exist
        for n in (17, 50_000, 99_999):
            assert (await s.write(entries=[Entry(path=Path(f"/w/f{n:06}.md"), content="lantern w\n")], authority=SYSTEM)).success
            for who in ("bob50", "bob1000"):
                assert (await s.grant(path=Path(f"/w/f{n:06}.md"), principal=who, level="read", authority=SYSTEM)).success
        print("granted", time.time() - t)
        assert (await s.rebuild()).success
        print("rebuilt")
    finally:
        await s.close()


asyncio.run(main(sys.argv[1], int(sys.argv[2])))
