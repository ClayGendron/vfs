"""Print the plan text of one candidate statement as the planner sees it with no statistics (no execution)."""

from __future__ import annotations

import sys

from pgx import connect, run
from q10_plan_robustness import FORGET
from q2_enumerate import CANDIDATE
from rshape import LEVELS


async def main() -> None:
    conn = await connect()
    tx = conn.transaction()
    await tx.start()
    for edit in FORGET:
        await conn.execute(edit)
    rows = await conn.fetch("EXPLAIN " + CANDIDATE, sys.argv[1], LEVELS)
    await tx.rollback()
    print("\n".join(r[0][:230] for r in rows))
    await conn.close()


run(main)
