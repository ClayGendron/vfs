"""Compare named one-file SQL with and without the scratch partial index."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path as LocalPath

from model2vec import StaticModel
from pipeline import Meter, mount, notebook, write
from tests.support.statements import recorded

from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path


async def trace(engine: str, meter: Meter, database: str, pending: bool) -> dict[str, list[str]]:
    options = argparse.Namespace(engine=engine, database=database, pending=pending, deferred=False, locks=False)
    async with mount(options, meter) as (db, _conn, schema, _watches):
        await write(db, 0, 1, 0)
        assert (await db.rebuild()).success
        await db._host.settle_statistics()
        statements = recorded(db)
        calls = {}
        for revision, key in enumerate(["create", "overwrite"]):
            entry = Entry(path=Path("/night/new.ipynb"), content=notebook(1, revision))
            statements.clear()
            answer = await db.write(entries=[entry], authority=Authority.of(Principal("writer")))
            assert answer.success, answer.errors
            calls[key] = [s.replace(schema or "<no-schema>", "scratch") for s in statements]
        return calls


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=LocalPath, required=True)
    parser.add_argument("--database", default="embed")
    args = parser.parse_args()
    meter = Meter(StaticModel.from_pretrained(args.model))
    for engine in ("pg", "sqlite"):
        base = await trace(engine, meter, args.database, False)
        changed = await trace(engine, meter, args.database, True)
        assert base == changed
        for key, sql in base.items():
            assert all("vfs_chunks" not in s for s in sql)
            out = {
                "engine": engine,
                "verb": key,
                "sqlalchemy": len(sql),
                "with_partial_index": len(changed[key]),
                "verbs": [s.split()[0] for s in sql],
                "normalized_sql_sha256": hashlib.sha256("\n".join(sql).encode()).hexdigest(),
            }
            sys.stdout.write(json.dumps(out, sort_keys=True) + "\n")


if __name__ == "__main__":
    asyncio.run(main())
