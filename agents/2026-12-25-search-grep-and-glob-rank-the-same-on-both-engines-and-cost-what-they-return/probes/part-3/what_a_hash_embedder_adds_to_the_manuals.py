"""Tool manuals of a connected server ranked with the hash embedder: today, and with the leg held to the words leg."""

from __future__ import annotations

import asyncio

from vfs import manual_search as ms
from vfs.embedding import HashEmbeddingProvider
from vfs.paths import Path

MANUALS = {
    "/mcp/maps/geocode": "geocode - find the coordinates of a street address\n",
    "/mcp/maps/route": "route - plan a drive between two places\n",
    "/mcp/mail/send": "send - send an email to a person\n",
    "/mcp/bank/refund": "refund - return a payment to a customer\n",
}
REAL = ms.fuse_legs


async def main() -> None:
    provider = HashEmbeddingProvider()
    index = ms.build_term_index(tuple(map(Path, MANUALS)), tuple(map(ms.manual_facts, MANUALS.values())))
    vectors = ms.ManualVectors(provider)
    texts = {fact.key: ms.region_text(text) for fact, text in zip(index.facts, MANUALS.values(), strict=True)}
    vectors.want(lambda: texts)
    await vectors.settled()
    part = ms.ManualPart(index, dict.fromkeys(range(len(MANUALS)), True), vectors, dict)
    for rule in ("today", "decided"):
        ms.fuse_legs = REAL if rule == "today" else held
        for query in ("street address", "zebra quagga"):
            search = ms.HeadSearch(query, 10, False, None, ms.QueryVector(provider, query))
            ranked = await ms.rank_parts([part], search)
            print(f"- {rule}, {query!r}: {[(str(row.path), row.score) for row in ranked.rows]}")


def held(words, vectors):
    return REAL(words, None if vectors is None else {doc: score for doc, score in vectors.items() if doc in words})


asyncio.run(main())
