"""Run the cells the pipeline and notebook guides are to hold, in order and in one namespace, and print what each shows."""

from __future__ import annotations

import asyncio
import contextlib
import io

PIPELINE = [
    '''
from vfs import Authority, VirtualFileSystem

fs = VirtualFileSystem()
loader = Authority.system()
''',
    '''
from vfs import Entry


def tickets():
    for number in range(2_500):
        yield Entry(
            path=f"/tickets/{number // 100:02}/{number}.md",
            content=f"# Ticket {number}\\n\\nOpened by the export.",
        )
''',
    '''
import time

from itertools import islice


def write_batch(batch, key):
    for wait in (1, 5, 25):
        answer = fs.write(
            entries=batch,
            parents=True,
            request_key=key,
            authority=loader,
        )
        if not any(error.retryable for error in answer.errors):
            break
        time.sleep(wait)
    return answer


source = tickets()
number = 0
while batch := list(islice(source, 1_000)):
    answer = write_batch(batch, f"tickets-2026-12-25-{number}")
    print(answer)
    number += 1
''',
    '''
again = write_batch(batch=list(islice(tickets(), 1_000)), key="tickets-2026-12-25-0")
print([str(error.kind) for error in again.errors], again.success)
''',
    '''
bad = [
    Entry(path="/tickets/new.md", content="A new ticket."),
    Entry(path="/tickets/00", content="This is a folder."),
]
answer = write_batch(bad, "tickets-2026-12-25-bad")
print(answer.errors[0].path, answer.errors[0].kind)
print(fs.stat("/tickets/new.md").success)
''',
]


def run(cells: list[str]) -> None:
    names: dict[str, object] = {}
    for number, cell in enumerate(cells, 1):
        shown = io.StringIO()
        with contextlib.redirect_stdout(shown):
            exec(compile(cell, f"cell {number}", "exec"), names)
        print(f"### Cell {number}\n\n{shown.getvalue()}")


run(PIPELINE)


async def both_faces() -> None:
    from vfs import AsyncVirtualFileSystem, VirtualFileSystem

    plain = VirtualFileSystem()
    plain.write(path="/notes.md", content="Read me.")
    print(plain.read("/notes.md").rows[0].content)
    plain.close()
    fs = AsyncVirtualFileSystem()
    await fs.write(path="/notes.md", content="Read me.")
    print((await fs.read("/notes.md")).rows[0].content)
    await fs.close()


asyncio.run(both_faces())
