"""How many rows a deep vector window holds in Python, and the bytes of a row. SQLite, and Postgres 16 with `pg`.

The rule of part 7 is patched in memory by `../round-1/the_amended_rule_in_memory.py`. The store is 4,000 one-line
files, and `globs_not` refuses all of them, or all but five. The query's word is in no file, so the word leg holds
nothing. `search._nearest` is wrapped: at each merge it notes the rows handed to it, the rows it kept and the bytes
that Python has taken since the vector leg began. Each search runs twice: once as that rule was patched, where a probe
holds the whole window of the one before it, and once where only the admitted rows of the one before are held.
No clock is read.
"""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
import tracemalloc
from typing import Any

ROUND_1 = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "round-1")
sys.path.insert(0, ROUND_1)
import the_amended_rule_in_memory as rule

from vfs.storage.backends.database import search as sm

ORIGINAL = sm._vector_leg
# The store builder and the callers of round 1's probe, without its own run, which would lower the first window.
BASE: dict[str, Any] = {"__file__": os.path.join(ROUND_1, "what_the_amended_rule_answers.py"), "__name__": "base"}
with open(BASE["__file__"]) as source:
    exec(source.read().replace("\nasyncio.run(main())", ""), BASE)
AS_PATCHED = sm._vector_leg
END = "        window *= PROBE_DEEPEN\n"
assert rule.LEG.count(END) == 1
FILES = 4_000
MERGES: list[str] = []
START = [0]
real_nearest = sm._nearest
LEGS: dict[str, Any] = {}
USED = [""]


def merged(rows: Any, depth: int) -> Any:
    taken = tracemalloc.get_traced_memory()[0] - START[0]
    kept = real_nearest(rows, depth)
    if rows:
        MERGES.append(f"window {depth}: {len(rows)} rows merged, {len(kept)} kept, {taken // len(rows)} bytes a row")
    return kept


async def leg(*args: Any, **named: Any) -> Any:
    START[0] = tracemalloc.get_traced_memory()[0]
    return await LEGS[USED[0]](*args, **named)


def legs() -> None:
    """The leg as round 1 patched it, and the same with the refused rows dropped before a deeper probe."""
    LEGS["the window before is held whole"] = AS_PATCHED
    text = rule.inspect.getsource(ORIGINAL)
    head = text[: text.index("    if narrow:\n")].replace("and len(allow) <= SCOPE_ID_BUDGET", "")
    body = rule.LEG.replace(END, "        ranked = [mapping for mapping in ranked if passes(mapping)]\n" + END)
    code = "from __future__ import annotations\n" + head + body + text[text.index("    hits: dict[EntryId, _Hit] = {}\n") :]
    exec(compile(code, "<admitted rows alone>", "exec"), vars(sm))
    LEGS["the admitted rows alone are held"] = sm._vector_leg


async def main() -> None:
    legs()
    sm._nearest, sm._vector_leg = merged, leg
    files = {f"/x/d{i % 20}/some-folder/a-file-{i}.{'txt' if i % 800 == 7 else 'md'}": f"lamp stone {i}\n" for i in range(FILES)}
    opened = [f"/x/d{i}" for i in range(20)]
    print(f"\n## {'Postgres 16' if 'pg' in sys.argv else 'SQLite'}")
    with tempfile.TemporaryDirectory() as home:
        fs, _, schema = await BASE["store"](home, files, opened, "bob")
        # On Postgres today's code walks for a whole caller, so the exact read is run there for the partial one alone.
        for name, who in (("a whole caller", BASE["SYSTEM"]), ("a caller of 20 grants", BASE["BOB"]))["pg" in sys.argv :]:
            for asked, refused in (("every file refused", ("**/*",)), ("all but five files refused", ("**/*.md",))):
                answers = []
                for used in LEGS:
                    MERGES.clear()
                    USED[0] = used
                    tracemalloc.start()
                    result = await fs.search("zebra", authority=who, globs_not=refused)
                    tracemalloc.stop()
                    answers.append([(row.path, row.score) for row in result.rows])
                    print(f"\n{name}, {asked}, {used}: {len(result.rows)} rows answered\n")
                    print("\n".join(f"- {line}" for line in MERGES))
                print(f"\nThe two answers are equal: {answers[0] == answers[1]}")
        await BASE["drop"](fs, schema)


asyncio.run(main())
