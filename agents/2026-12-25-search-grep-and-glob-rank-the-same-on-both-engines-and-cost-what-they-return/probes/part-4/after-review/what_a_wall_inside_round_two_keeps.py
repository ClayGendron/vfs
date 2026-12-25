"""What a ranked search answers when its wall passes inside round two, and which thread scores.

SQLite in memory, 1,100 files of common words, one head block, 10 later blocks a statement. The clock of
`vfs.deadline` is a number this script moves past the wall as the first statement of round two is sent.
Counts statements and records, and names the threads that score. No clock is read.
"""

from __future__ import annotations

import asyncio
import random
import re
import threading

from sqlalchemy import event
from the_amended_rules_in_memory import amended, lex, search_module, shipped

from vfs import deadline as deadline_module
from vfs.authority import Authority, Principal
from vfs.models import Entry
from vfs.paths import Path
from vfs.results.kinds import ErrorKind
from vfs.storage.backends.memory import InMemoryStorage
from vfs.storage.backends.database.engine import EngineHost

SYSTEM, BOB = Authority.system(), Authority.of(Principal("bob"))
WORDS = ["amber", "birch", "cedar", "delta"]
TAIL = re.compile(r"\(vfs_lex_postings\.epoch, vfs_lex_postings\.term, vfs_lex_postings\.block_no\) IN")


async def asked(storage, label, *, late, who=SYSTEM, **scope):
    now, tails, threads = {"at": 0.0}, [], []

    def record(conn, cursor, statement, parameters, context, many):
        if TAIL.search(statement):
            tails.append(1)
            if late:
                now["at"] = 1e9

    real_clock, real_score, real_leg = deadline_module.monotonic, lex.score_blocks, search_module.score_blocks

    def scored(*args, **kwargs):
        threads.append(threading.current_thread().name.rsplit("_", 1)[0])
        return real_score(*args, **kwargs)

    deadline_module.monotonic = lambda: now["at"]
    lex.score_blocks = search_module.score_blocks = scored
    engine = storage._host.engine.sync_engine
    event.listen(engine, "before_cursor_execute", record)
    try:
        found = await storage.search(query=" ".join(WORDS), limit=5, authority=who, **scope)
    finally:
        event.remove(engine, "before_cursor_execute", record)
        deadline_module.monotonic, lex.score_blocks, search_module.score_blocks = real_clock, real_score, real_leg
    records = [e.message for e in found.errors if e.kind is ErrorKind.truncated]
    print(f"  {label}: statements of round two {len(tails)}, files {len(found.rows)}, threads that scored {threads}")
    for message in records:
        print(f"    record: {message}")


async def main():
    rng = random.Random(5)
    storage = InMemoryStorage()
    files = [Entry(path=Path(f"/a/{n:04}.txt"), content=" ".join(rng.choices([*WORDS, "x1", "x2"], k=rng.randint(4, 30))) + "\n") for n in range(1100)]
    assert (await storage.write(entries=files, parents=True, authority=SYSTEM)).success
    assert (await storage.set_posture(path=Path("/"), posture="none", authority=SYSTEM)).success
    assert (await storage.grant(path=Path("/a"), principal="bob", level="read", authority=SYSTEM)).success
    assert (await storage.rebuild()).success
    lex.HEAD_BLOCKS, budget = 1, EngineHost.membership_budget
    for name, turn in (("today", shipped), ("with decisions 9, 10, 12 and 16", amended)):
        turn()
        print(name)
        EngineHost.membership_budget = property(lambda self: 30)
        try:
            await asked(storage, "whole caller, no wall", late=False)
            await asked(storage, "whole caller, the wall passes in the first statement of round two", late=True)
            await asked(storage, "the same, scoped by a glob", late=True, globs=("/a/00*.txt",))
            await asked(storage, "partial caller, no wall", late=False, who=BOB)
        finally:
            EngineHost.membership_budget = budget
    shipped()
    await storage.close()


asyncio.run(main())
