"""Whether the rule of this part moves a recorded top ten, a recorded baseline, or the two-round fidelity check.

The test harness's own functions run twice on SQLite in memory, as shipped and with `select_blocks` replaced in
memory. Run from the repository's root with PYTHONPATH=. so that `tests` is importable. Counts only.
"""

import asyncio
import json

from round_two_against_every_block import named
from tests.ranking import driver
from tests.ranking.corpora import vfs_native
from tests.ranking.metrics import evaluate
from tests.ranking.pins import TOP10, ordered_top10
from tests.support import lexical_fidelity as fidelity
from vfs.storage.backends.memory import InMemoryStorage

shipped = driver.select_blocks
later = []


def rule(held, cands, scores, theta):
    return named("every other of the segment, margin", held, cands, scores, theta, [0] * len(held))


def counting(select):
    def chosen(held, cands, scores, theta):
        out = select(held, cands, scores, theta)
        later.append((sum(no >= 8 for nos in out for no in nos), sum(len(s.first_ids) - 8 for s in held)))
        return out

    return chosen


async def main():
    storage = InMemoryStorage()
    loaded = await driver.load_corpus(storage, vfs_native())
    recorded = json.loads(TOP10.read_text())
    print("golden set:", len(loaded.corpus.queries), "queries,", len(loaded.path_of), "chunks")
    for label, select in (("shipped", shipped), ("with the rule", rule)):
        driver.select_blocks = counting(select)
        later.clear()
        tops = await ordered_top10(loaded)
        fetched, held = sum(a for a, _ in later), sum(b for _, b in later)
        moved = [q for q in tops if tops[q] != recorded.get(q)]
        numbers = evaluate(loaded.corpus.qrels, await driver.bm25_run(loaded))
        print(f"  {label}: top tens that differ from the recorded {len(moved)}, later blocks {fetched} of {held}, {({k: round(v, 4) for k, v in numbers.items()})}")
    await storage.close()
    for label, select in (("shipped", fidelity.select_blocks), ("with the rule", rule)):
        fidelity.select_blocks = select
        store = InMemoryStorage()
        try:
            await fidelity.assert_two_round_fidelity(store)
            print(f"  fidelity check, {label}: holds")
        except AssertionError as exc:
            import traceback

            print(f"  fidelity check, {label}: fails at", traceback.extract_tb(exc.__traceback__)[-1].line)
        await store.close()


asyncio.run(main())
