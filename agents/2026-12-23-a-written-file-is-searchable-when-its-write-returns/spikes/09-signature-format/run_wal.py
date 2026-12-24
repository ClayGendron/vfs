"""What the signature adds to one write's log on Postgres, row by row, over writes that logged no full page image.

    uv run --no-sync python run_wal.py

A page image swallows the row it carries, and any session's checkpoint brings images back, so those writes are left out.
"""

from __future__ import annotations

import asyncio
import json
import statistics

from data import RESULTS
from kit import Tier, engines
from signature import FORMS, tag

WRITES = 200


async def main() -> None:
    tier, db, out = Tier(), await engines.Pg.open(), {}
    middle = [i for i in range(25_000) if 3_500 <= tier.sizes[i] <= 5_000][:WRITES]
    try:
        for form in (None, *FORMS):
            here = out[form or "words alone, no bits"] = {}
            for kind, some in (("median file", middle), ("any file", list(range(WRITES)))):
                await db.run("DROP TABLE IF EXISTS fresh")
                await db.run("CREATE TABLE fresh (entry BIGINT PRIMARY KEY, stamp BIGINT NOT NULL, tag BIGINT NOT NULL, bits BYTEA NOT NULL, words BYTEA NOT NULL)")
                await db.run("ALTER TABLE fresh ALTER bits SET STORAGE MAIN")
                clean, size = [], []
                for i in some:
                    bits = tier.bits(i, i + 1, FORMS[form])[0] if form else b""
                    before, images = await db.log_mark()
                    await db.db.execute("INSERT INTO fresh VALUES ($1, 1, $2, $3, $4)", i, tag(), bits, tier.words[i])
                    after, images_after = await db.log_mark()
                    size.append(len(bits))
                    if images_after == images:
                        clean.append(after - before)
                here[kind] = {"WAL": round(statistics.mean(clean)), "writes counted": len(clean), "bits": round(statistics.mean(size)), "words": round(statistics.mean(len(tier.words[i]) for i in some))}  # fmt: skip
            print(form, here, flush=True)
        RESULTS.joinpath("wal-postgres.json").write_text(json.dumps(out, indent=1) + "\n")
    finally:
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
