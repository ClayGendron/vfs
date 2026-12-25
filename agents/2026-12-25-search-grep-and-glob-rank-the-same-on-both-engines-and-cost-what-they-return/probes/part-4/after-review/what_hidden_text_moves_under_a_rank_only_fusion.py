"""Whether the bounds a partial caller's scorer is given can move a fused score, today and with decision 12.

Kernel and fusion: 3,000 made-up queries of four words over 8 visible chunks, each idf from its own count, scored twice with only the stored
maxima changed, as hidden postings in the same blocks change them; the RRF fusion ranks the unrounded scores.
Mount: a hidden file of thirty copies of one word, absent and present; the bounds of the partial caller's lexicon,
and whether each is at least the greatest weight in its block, also over a base whose one file holds no word.
Counts only.
"""

from __future__ import annotations

import asyncio
import random
import tempfile

from the_amended_rules_in_memory import amended, lex, search_module, shipped
from what_a_partial_caller_counts_today import BOB, SYSTEM, seen, share, store, write

from vfs.models.lexical import BM25_K1, ScoreBlock, encode_block, idf, score_blocks, term_weight
from tests.support.oracles.lexical import decode_varints
from vfs.storage.ranking import RRF


def kernel():
    rng = random.Random(11)
    moved = {"today": 0, "decision 12": 0}
    under = 0
    for _ in range(3000):
        places = [sorted(rng.sample(range(1, 9), rng.randint(3, 8))) for _ in range(4)]
        idfs = [idf(len(ids), 8) for ids in places]
        lengths = [rng.randint(5, 6) for _ in range(8)]
        mean = sum(lengths) / 8
        held = []
        for value, ids in zip(idfs, places):
            tfs, dls = [rng.randint(1, 2) for _ in ids], [lengths[i - 1] for i in ids]
            held.append((max(term_weight(tf, dl, mean, value) for tf, dl in zip(tfs, dls)), encode_block(ids, tfs, dls)))
        for rule in moved:
            fused = []
            for _turn in range(2):
                ceiling = [value * (BM25_K1 + 1.0) for value in idfs]
                bounds = ceiling if rule == "decision 12" else [rng.uniform(true, top) for (true, _), top in zip(held, ceiling)]
                under += any(b < true for b, (true, _) in zip(bounds, held))
                ranked = score_blocks([ScoreBlock(t, bounds[t], *blobs) for t, (_, blobs) in enumerate(held)], idfs, mean, 1000)
                fused.append(RRF().fuse({"lexical": dict(ranked)}))
            moved[rule] += fused[0] != fused[1]
    print(f"kernel and fusion, 3000 queries: other fused scores when only the maxima move {moved}; bounds under a weight {under}")


async def lexicon(storage, query):
    got, real = [], search_module.visible_lexicon

    async def spy(*args):
        got.append(await real(*args))
        return got[-1]

    search_module.visible_lexicon = spy
    try:
        await seen(storage, query)
    finally:
        search_module.visible_lexicon = real
    return got[0]


def under_a_weight(found):
    low = 0
    for b in found.blocks:
        weights = [term_weight(tf, dl, found.stats.avg_dl, found.idfs[b.term]) for tf, dl in zip(decode_varints(b.tfs), decode_varints(b.dls))]
        low += b.bound < max(weights)
    return low


async def mount(kind, tmp):
    for name, turn in (("today", shipped), ("amended", amended)):
        bounds = []
        for hidden in (False, True):
            storage, drop = await store(kind, tmp)
            try:
                files = {f"/pub/f{n}.txt": "kestrel " * (n + 1) + "tokens here\n" for n in range(4)}
                await write(storage, files | ({"/hid/h.txt": "kestrel " * 30 + "\n"} if hidden else {}))
                assert (await storage.rebuild()).success
                await share(storage, "/pub")
                turn()
                found = await lexicon(storage, "kestrel tokens")
                bounds.append([round(b.bound, 6) for b in found.blocks])
                low = under_a_weight(found)
            finally:
                shipped()
                await storage.close()
                await drop()
        print(f"{kind}, {name}: bounds without the hidden file {bounds[0]}, with it {bounds[1]}, equal {bounds[0] == bounds[1]}, under a weight {low}")
        storage, drop = await store(kind, tmp)
        try:
            await write(storage, {"/pub/rule.txt": "- - -\n"})
            assert (await storage.rebuild()).success
            await write(storage, {"/pub/short.txt": "kestrel\n", "/pub/long.txt": "kestrel " + "filler " * 200 + "\n"})
            assert (await storage.refresh()).success
            await share(storage, "/pub")
            turn()
            found = await lexicon(storage, "kestrel")
            print(f"{kind}, {name}: over a base of no words, bounds under a weight {under_a_weight(found)} of {len(found.blocks)}")
        finally:
            shipped()
            await storage.close()
            await drop()


async def main():
    kernel()
    with tempfile.TemporaryDirectory() as tmp:
        for kind in ("sqlite", "postgres"):
            await mount(kind, tmp)


asyncio.run(main())
