"""Whether a time limit around a task group is told, when a child of the group fails and the limit fires in one wait.

    PYTHONPATH=.. timeout 60 uv run --no-sync python what_a_limit_around_a_failed_task_group_sees.py
    PYTHONPATH=..:<site-packages of the project> timeout 60 python3.11 what_a_limit_around_a_failed_task_group_sees.py

``plain``, ``today`` and ``owed`` are the three waits of what_two_cancellers_each_see.py, whose code is imported.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import sys

with contextlib.redirect_stdout(io.StringIO()):
    from what_two_cancellers_each_see import attempt, owed, plain, today, turns


async def limited(rule, order):
    landed, fail, notes, held = asyncio.Event(), asyncio.Event(), [], {}

    async def child():
        await fail.wait()
        raise ValueError("a child failed")

    async def body():
        try:
            async with asyncio.timeout(None) as held["limit"]:
                try:
                    async with asyncio.TaskGroup() as group:
                        group.create_task(child())
                        await attempt(rule, landed)
                except* ValueError:
                    notes.append("the group's error")
                await turns(8)
                notes.append("went on inside the limit")
        except TimeoutError:
            notes.append("TimeoutError")

    task = asyncio.ensure_future(body())
    await turns()
    for name in order:
        if name == "group":
            fail.set()
        elif name == "limit":
            with contextlib.suppress(RuntimeError):
                held["limit"].reschedule(asyncio.get_running_loop().time())
        else:
            task.cancel()
        await turns()
    landed.set()
    await asyncio.wait({task}, timeout=5)
    ended = "cancelled" if task.cancelled() else repr(task.exception()) if task.exception() else "returned"
    return [*notes, ended, f"requests left={task.cancelling()}"]


async def main():
    print(f"python {sys.version.split()[0]}")
    for order in (("group", "limit"), ("limit", "group"), ("group", "cancel")):
        print("  then ".join(order))
        for rule in (plain, today, owed):
            print(f"    {rule.__name__:6}", await limited(rule, order))


asyncio.run(main())
