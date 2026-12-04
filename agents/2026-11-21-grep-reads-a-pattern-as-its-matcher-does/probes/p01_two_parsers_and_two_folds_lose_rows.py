"""Do the two lost-match defects of the grep spec still reproduce on dev? SQLite, rebuilt store."""
from __future__ import annotations

import asyncio
import os
import sys
import warnings

from vfs import AsyncVirtualFileSystem, DatabaseStorage
from vfs.models import Observation
from vfs.models.code_grams import build_code_gram_query, fold_content

DB = sys.argv[1]
FILES = {
    "/u/inode.c": "x = inode->i_count;\n",
    "/u/kmalloc.c": "p = kmalloc(1);\n",
    "/u/xby.txt": "xby\n",
    "/u/bx.txt": "bx marker\n",
    "/u/rams_upper.txt": "Ɤabc marker\n",
    "/u/rams_lower.txt": "ɤabc marker\n",
    "/u/lambda_upper.txt": "Ƛqrs marker\n",
    "/u/garay_upper.txt": "\U00010d50\U00010d51\U00010d52 marker\n",
    "/u/plain.txt": "nothing here\n",
}
CASES = [
    ("[[:alpha:]]_count", "sensitive"),
    ("\\<i_count", "sensitive"),
    ("\\<kmalloc", "sensitive"),
    ("i_count\\>", "sensitive"),
    ("\\b{start}i_count", "sensitive"),
    ("x[a[bc]]y", "sensitive"),
    ("[a-c&&b]x mar", "sensitive"),
    ("\\p{L}_count", "sensitive"),
    ("ɤabc", "smart"),
    ("ƛqrs", "smart"),
    ("\U00010d70\U00010d71\U00010d72", "insensitive"),
    ("Ɤabc", "insensitive"),
]


async def main() -> None:
    for suffix in ("", "-wal", "-shm"):
        if os.path.exists(DB + suffix):
            os.remove(DB + suffix)
    storage = DatabaseStorage(url=f"sqlite+aiosqlite:///{DB}")
    fs = AsyncVirtualFileSystem(storage=storage)
    try:
        for path, body in FILES.items():
            r = await fs.write(path=path, content=body, parents=True)
            assert r.success, r.errors
        rb = await storage.rebuild()
        print("rebuild success", rb.success)
        observations = [Observation(path=p, kind="file") for p in FILES]
        lost_total = 0
        for pattern, case_mode in CASES:
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                ladder = await fs.grep(pattern, paths=("/u",), case_mode=case_mode, output_mode="files")
                hand = await fs.grep(pattern, observations=observations, case_mode=case_mode, output_mode="files")
                try:
                    plan = build_code_gram_query(pattern)
                    plan_s = f"any={plan.is_any()}"
                except Exception as exc:  # noqa: BLE001
                    plan_s = f"error {type(exc).__name__}"
            lrows = sorted(str(o.path) for o in ladder.observations)
            hrows = sorted(str(o.path) for o in hand.observations)
            lost = sorted(set(hrows) - set(lrows))
            lost_total += bool(lost)
            print(f"{pattern!r} case={case_mode} plan {plan_s} warnings={[str(w.message)[:40] for w in caught]}")
            print(f"   ladder  {lrows} errors={[(e.kind, e.message[:90]) for e in ladder.errors]}")
            print(f"   in hand {hrows} errors={[(e.kind, e.message[:90]) for e in hand.errors]}")
            print(f"   LOST BY THE LADDER: {lost}")
        print("patterns that lost a row:", lost_total, "of", len(CASES))
        print("fold", [(c, fold_content(c)) for c in "ƛƛɤ"], sys.version.split()[0])
    finally:
        await fs.close()


asyncio.run(main())
