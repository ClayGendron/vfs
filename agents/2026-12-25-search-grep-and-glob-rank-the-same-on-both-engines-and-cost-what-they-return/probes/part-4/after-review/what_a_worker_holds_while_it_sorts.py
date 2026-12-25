"""How many turns the event loop gets while a worker of the offload pool does each step of a scoring.

No store. The ids are those of round one at its largest for three words over 96 live segments: 8 head blocks
of 128 postings for each word in each segment. The blocks are the 234,375 of three words in one chunk of ten
each, with one posting apiece. The last names a word outside the idfs, so the kernel refuses the call after it
has read every block and before it gives up the interpreter's lock: that call is the reading alone.
A turn is one pass of a coroutine that only yields. The switch interval is set to a microsecond, so a thread that
can be asked for the lock gives it up at nearly every turn: a step that gives it up shows thousands of turns, and
one that keeps it to its end shows only those that fall between the counter's reading and the step. Those do not
grow with the step, so each step is run at its size and at four times it. Reads no clock.
"""

from __future__ import annotations

import asyncio
import random
import sys
from functools import partial

from vfs.models.lexical import BLOCK_SIZE, ScoreBlock, score_blocks
from vfs.offload import call_offloaded, offload_pool
from vfs.storage.backends.database.lexical import HEAD_BLOCKS

CHUNKS = HEAD_BLOCKS * BLOCK_SIZE * 3 * 96
BLOCKS = 3 * 10_000_000 // BLOCK_SIZE


def looped(scored):
    total = 0.0
    for _chunk, score in scored:
        total += score
    return total


def read_alone(blocks):
    try:
        score_blocks(blocks, [1.0], 10.0, 10)
    except ValueError as refused:
        assert "outside idfs" in str(refused)
    else:
        raise AssertionError("the kernel took the call")


async def turns_during(work):
    counted = {"turns": 0, "from": 0, "to": 0}

    def stepped():
        counted["from"] = counted["turns"]
        work()
        counted["to"] = counted["turns"]

    hop = asyncio.ensure_future(call_offloaded(offload_pool(), stepped))
    while not hop.done():
        counted["turns"] += 1
        await asyncio.sleep(0)
    await hop
    return counted["to"] - counted["from"]


async def main():
    sys.setswitchinterval(1e-6)
    draw = random.Random(5)
    print("the middle of nine runs, and the least")
    for times in (1, 4):
        ids = draw.sample(range(100_000_000), CHUNKS * times)
        scored = [(chunk, draw.random()) for chunk in ids]
        score_of = dict(scored)
        blocks = [ScoreBlock(0, 1.0, b"\x02", b"\x01", b"\x0a")] * (BLOCKS * times - 1)
        blocks.append(ScoreBlock(1, 1.0, b"\x02", b"\x01", b"\x0a"))
        print(f"chunks {len(scored):,}; blocks {len(blocks):,}")
        steps = {
            "a Python loop over the chunks": partial(looped, scored),
            "dict(scored)": partial(dict, scored),
            "sorted(score_of)": partial(sorted, score_of),
            "the kernel's reading of the blocks": partial(read_alone, blocks),
        }
        for name, work in steps.items():
            turns = sorted([await turns_during(work) for _ in range(9)])
            print(f"  {name}: {turns[4]:,}, {turns[0]:,}")


asyncio.run(main())
