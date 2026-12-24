"""s4's twenty-writer scenarios again, each landing recording the vector space before it shares the meta row (see s10).

    uv run python s11_twenty_writers.py sqlite|postgres
"""

from __future__ import annotations

import asyncio
import sys

import s4_embed_placement as s4
from common import save
from s10_first_landings import claim

plain = s4.land


async def claimed(storage, pairs) -> None:
    await claim(storage)
    await plain(storage, pairs)


async def main() -> None:
    engine, out = sys.argv[1], {}
    s4.land = claimed
    for place in ("before", "after", "shared"):
        out[f"{place} 200ms together=20"] = await s4.scenario(engine, place, 0.2, 0, writes=40, together=20)
    save(f"s11_twenty_writers_{engine}", out)


if __name__ == "__main__":
    asyncio.run(main())
